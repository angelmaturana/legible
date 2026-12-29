"""Guided legal-review inventory for a Legible static-site project.

This module reports source-code indicators and configuration availability only. It is
not a legal-compliance checker and cannot observe runtime, hosting, server logs or
provider-side processing.
"""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
import json
import re

from common import read_text, srcset_urls
from reporting import OK, Report, REPORT_BANNER, WARN

# The three legal page kinds. A page declares its kind with `legal_page: <kind>` in its front matter, so it can live
# at any route (`/aviso-legal/`, `/privacidad/`...). One page can hold several texts and declare every kind, separated
# by commas. A kind no page declares falls back to the folder of the same name, which keeps projects written before
# `legal_page` existed working unchanged.
LEGAL_PAGES = {
    'legal-notice': 'Legal notice',
    'privacy-policy': 'Privacy policy',
    'cookie-policy': 'Cookie policy',
}
LEGAL_IDENTITY_FIELDS = ('legal_name', 'legal_tax_id', 'legal_address', 'legal_jurisdiction')
CONTACT_FIELDS = ('contact_email', 'phone_e164', 'whatsapp_e164')
SAMPLE_VALUES = {
    'legal_name': 'Your legal name',
    'legal_tax_id': 'Your registration number',
    'legal_address': 'Your registered address',
    'legal_jurisdiction': 'Your jurisdiction',
    'contact_email': 'hello@example.com',
    'phone_e164': '+15550100',
}
LEGAL_REVIEW_STATES = {'pending', 'owner-reviewed', 'professional-reviewed', 'not-applicable'}
SCAN_SUFFIXES = {'.html', '.htm', '.js', '.mjs', '.cjs', '.css', '.json', '.xml', '.txt', '.svg'}

# Provider and feature indicators. Matches are deliberately labelled as indicators,
# not proof that a provider actually receives personal data.
PROVIDERS = (
    ('analytics', 'Google Analytics', re.compile(
        r'google-analytics\.com|googletagmanager\.com/gtag/js|\bgtag\s*\(\s*[\'\"]config', re.I)),
    ('analytics', 'Microsoft Clarity', re.compile(r'clarity\.ms|clarity\s*\(', re.I)),
    ('analytics', 'Hotjar', re.compile(r'hotjar\.com|static\.hotjar\.com', re.I)),
    ('analytics', 'Matomo', re.compile(r'matomo\.js|matomo\.php', re.I)),
    ('analytics', 'Plausible Analytics', re.compile(r'plausible\.io/js', re.I)),
    ('analytics', 'PostHog', re.compile(r'\.posthog\.com|posthog\.js', re.I)),
    ('tag-manager', 'Google Tag Manager', re.compile(
        r'googletagmanager\.com/gtm\.js|\bGTM-[A-Z0-9]{4,}\b', re.I)),
    ('maps', 'Google Maps', re.compile(
        r'maps\.googleapis\.com|google\.[^/\s\"\']+/maps/embed|maps\.google\.[^/\s\"\']+', re.I)),
    ('video', 'YouTube embed', re.compile(r'youtube(?:-nocookie)?\.com/embed', re.I)),
    ('video', 'Vimeo embed', re.compile(r'player\.vimeo\.com/video', re.I)),
    ('advertising', 'Meta Pixel', re.compile(r'connect\.facebook\.net|\bfbq\s*\(', re.I)),
    ('advertising', 'Google Ads / DoubleClick', re.compile(
        r'googleadservices\.com|doubleclick\.net|googlesyndication\.com', re.I)),
    ('forms', 'Formspree', re.compile(r'formspree\.io', re.I)),
    ('forms', 'Typeform', re.compile(r'typeform\.com', re.I)),
    ('forms', 'Jotform', re.compile(r'jotform\.com', re.I)),
    ('forms', 'HubSpot forms', re.compile(r'hsforms\.com|hsforms\.net|hubspot\.com/forms', re.I)),
    ('forms', 'Microsoft Forms', re.compile(r'forms\.office\.com', re.I)),
    ('forms', 'Wufoo', re.compile(r'wufoo\.com', re.I)),
    ('email-marketing', 'Mailchimp', re.compile(r'mailchimp\.com|list-manage\.com', re.I)),
    ('email-marketing', 'Brevo / Sendinblue', re.compile(r'brevo\.com|sendinblue\.com', re.I)),
    ('email-marketing', 'MailerLite', re.compile(r'mailer lite|mailerlite\.com', re.I)),
    ('email-marketing', 'SendGrid', re.compile(r'sendgrid\.net|sendgrid\.com', re.I)),
    ('email-marketing', 'Klaviyo', re.compile(r'klaviyo\.com', re.I)),
    ('payments', 'Stripe', re.compile(r'stripe\.com|js\.stripe\.com', re.I)),
    ('payments', 'PayPal', re.compile(r'paypal\.com|paypalobjects\.com', re.I)),
    ('payments', 'Shopify checkout', re.compile(r'checkout\.shopify\.com|cdn\.shopify\.com', re.I)),
    ('chat', 'Intercom', re.compile(r'intercom\.io|intercomcdn\.com', re.I)),
    ('chat', 'Crisp', re.compile(r'client\.crisp\.chat|crisp\.chat', re.I)),
    ('chat', 'Tawk.to', re.compile(r'tawk\.to', re.I)),
    ('consent-management', 'Cookiebot', re.compile(r'cookiebot\.com|consent\.cookiebot', re.I)),
    ('consent-management', 'OneTrust', re.compile(r'onetrust\.com|cookielaw\.org', re.I)),
    ('consent-management', 'Usercentrics', re.compile(r'usercentrics\.eu|usercentrics\.com', re.I)),
    ('consent-management', 'CookieYes', re.compile(r'cookieyes\.com', re.I)),
)


class _MarkupSignals(HTMLParser):
    """Collect forms and externally loaded resources from HTML/SVG source."""

    def __init__(self, path, site_host):
        super().__init__(convert_charrefs=True)
        self.path = path
        self.site_host = site_host
        self.forms = 0
        self.resources = []  # (kind, host)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        tag = tag.lower()
        if tag == 'form':
            self.forms += 1
            self._resource('form action', attrs.get('action'))
        elif tag == 'script':
            self._resource('script', attrs.get('src'))
        elif tag == 'iframe':
            self._resource('iframe', attrs.get('src'))
        elif tag == 'link':
            rel = (attrs.get('rel') or '').lower().split()
            if 'stylesheet' in rel or 'preconnect' in rel or 'dns-prefetch' in rel:
                self._resource('stylesheet/connection', attrs.get('href'))
        elif tag in ('img', 'source', 'video', 'audio', 'track'):
            self._resource('media', attrs.get('src'))
            for url in srcset_urls(attrs.get('srcset')):
                self._resource('responsive media', url)
        elif tag in ('embed', 'object'):
            self._resource('embedded object', attrs.get('src') or attrs.get('data'))
        elif tag == 'image':
            self._resource('svg image', attrs.get('href') or attrs.get('xlink:href'))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def _resource(self, kind, value):
        if not value:
            return
        raw = value.strip()
        if raw.startswith('//'):
            parsed = urlsplit('https:' + raw)
        else:
            parsed = urlsplit(raw)
        host = (parsed.hostname or '').lower().rstrip('.')
        if parsed.scheme in ('http', 'https') and host and host != self.site_host:
            self.resources.append((kind, host))


def _front_matter(text):
    """Read the small key/value front matter used by pages without importing the build engine."""
    if not text.startswith('---'):
        return {}
    end = text.find('\n---', 3)
    if end < 0:
        return {}
    result = {}
    for line in text[3:end].splitlines():
        match = re.match(r'^\s*([A-Za-z0-9_-]+)\s*:\s*(.*?)\s*$', line)
        if match:
            value = match.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            result[match.group(1)] = value
    return result


def _is_published(front):
    return str(front.get('publish', 'true')).strip().lower() not in ('false', '"false"', "'false'")


def _project_host(site_url):
    try:
        return (urlsplit(str(site_url or '')).hostname or '').lower().rstrip('.')
    except ValueError:
        return ''


def _source_files(root):
    """Yield source files that can affect the visitor-facing site, excluding legal template copy."""
    root = Path(root)
    pages = root / 'src' / 'pages'
    if pages.is_dir():
        for path in sorted(pages.rglob('*.html')):
            rel = path.relative_to(pages)
            text = read_text(path)
            if not _is_published(_front_matter(text)):
                continue
            # Unpublished legal-template prose is not evidence of installed services.
            # Once a legal page is published, scan it like every other public page.
            yield path
    for folder in ('partials', 'css'):
        base = root / 'src' / folder
        if base.is_dir():
            for path in sorted(base.rglob('*')):
                if path.is_file() and path.suffix.lower() in SCAN_SUFFIXES:
                    yield path
    for rel in ('src/layout.html',):
        path = root / rel
        if path.is_file():
            yield path
    static = root / 'src' / 'static'
    if static.is_dir():
        for path in sorted(static.rglob('*')):
            if path.is_file() and path.suffix.lower() in SCAN_SUFFIXES:
                yield path


def _clean_for_scan(text):
    # Comments and JSON-LD policy descriptions are not active integrations.
    text = re.sub(r'<!--.*?-->', ' ', text, flags=re.S)
    text = re.sub(r'<script\b[^>]*type=[\'"]application/ld\+json[\'"][^>]*>.*?</script>',
                  ' ', text, flags=re.I | re.S)

    # A plain anchor is only a link the visitor chooses to follow. Its URL must not
    # be mistaken for an embedded provider integration (e.g. a PayPal checkout link).
    def clean_anchor(match):
        tag = match.group(0)
        return re.sub(r'\s+href\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s>]+)', ' href=""',
                      tag, count=1, flags=re.I)

    return re.sub(r'<a\b[^>]*>', clean_anchor, text, flags=re.I)


def detect_integrations(root):
    """Return source indicators grouped by feature/provider with files and safe evidence labels."""
    root = Path(root)
    try:
        config = json.loads(read_text(root / 'src' / 'data' / 'site.json'))
    except (OSError, ValueError):
        config = {}
    site_host = _project_host(config.get('site_url', '')) if isinstance(config, dict) else ''
    grouped = {}

    def add(key, category, label, file, evidence):
        item = grouped.setdefault(key, {'category': category, 'label': label, 'files': set(), 'evidence': set()})
        item['files'].add(str(file.relative_to(root)))
        item['evidence'].add(evidence)

    for path in _source_files(root):
        try:
            original = read_text(path)
        except (OSError, UnicodeError):
            continue
        text = _clean_for_scan(original)
        rel = path.relative_to(root)
        for category, label, pattern in PROVIDERS:
            if pattern.search(text):
                add((category, label), category, label, path, 'provider code or URL indicator')

        if re.search(r'\bdocument\s*\.\s*cookie\b|\blocalStorage\b|\bsessionStorage\b|\bindexedDB\b', text, re.I):
            add(('browser-storage', 'Browser storage / cookie API'), 'browser-storage',
                'Browser storage / cookie API', path, 'cookie or browser-storage API reference')
        if re.search(r'<\s*form\b', text, re.I):
            add(('form', 'HTML form'), 'forms', 'HTML form', path, 'HTML form element')

        if path.suffix.lower() in ('.html', '.svg', '.xml'):
            parser = _MarkupSignals(rel, site_host)
            try:
                parser.feed(text)
            except Exception:
                parser = None
            if parser:
                if parser.forms:
                    add(('form', 'HTML form'), 'forms', 'HTML form', path,
                        f'{parser.forms} form element(s) detected')
                for kind, host in parser.resources:
                    add(('external-resource', kind, host), 'third-party-resource',
                        f'External {kind}: {host}', path, f'{kind} loads from a different host')
        if path.suffix.lower() in ('.js', '.mjs', '.cjs'):
            network_patterns = (
                ('fetch', re.compile(r'\bfetch\s*\(\s*[\'\"](https?://[^\'\"]+)', re.I)),
                ('XMLHttpRequest', re.compile(
                    r'\.open\s*\(\s*[\'\"](?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)[\'\"]\s*,\s*[\'\"](https?://[^\'\"]+)', re.I)),
                ('sendBeacon', re.compile(r'\bsendBeacon\s*\(\s*[\'\"](https?://[^\'\"]+)', re.I)),
                ('WebSocket', re.compile(r'\bnew\s+WebSocket\s*\(\s*[\'\"](wss?://[^\'\"]+)', re.I)),
                ('axios', re.compile(
                    r'\baxios(?:\.(?:get|post|put|patch|delete))?\s*\(\s*[\'\"](https?://[^\'\"]+)', re.I)),
            )
            for kind, pattern in network_patterns:
                for raw_url in pattern.findall(text):
                    host = (urlsplit(raw_url).hostname or '').lower().rstrip('.')
                    if host and host != site_host:
                        add(('external-resource', 'network request', host), 'third-party-resource',
                            f'External network request: {host}', path,
                            f'{kind} references a different host')
        if path.suffix.lower() == '.css':
            for raw_url in re.findall(r'url\(\s*[\'\"]?(https?://[^)\s\'\"]+)', text, re.I):
                host = (urlsplit(raw_url).hostname or '').lower().rstrip('.')
                if host and host != site_host:
                    add(('external-resource', 'CSS asset', host), 'third-party-resource',
                        f'External CSS asset: {host}', path, 'CSS url() loads from a different host')
            for raw_url in re.findall(r'@import\s+(?:url\()?\s*[\'\"](https?://[^\'\"]+)', text, re.I):
                host = (urlsplit(raw_url).hostname or '').lower().rstrip('.')
                if host and host != site_host:
                    add(('external-resource', 'CSS import', host), 'third-party-resource',
                        f'External CSS import: {host}', path, 'CSS @import loads from a different host')

    output = []
    for item in grouped.values():
        output.append({**item, 'files': sorted(item['files']), 'evidence': sorted(item['evidence'])})
    return sorted(output, key=lambda x: (x['category'], x['label']))


REVIEWED_OR_NOT_APPLICABLE = {'owner-reviewed', 'professional-reviewed', 'not-applicable'}
EU_COUNTRIES = frozenset('AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK'.split())
# Where a country has a well-known rule, one sentence pointing to it. Information, never a legal opinion.
IDENTITY_NOTES = {
    'ES': 'In Spain, the LSSI (Ley 34/2002, article 10) asks a website that offers goods or services for the '
          'name or company name, the tax identification number (NIF), an address and a contact email.',
}
EU_NOTE = ('In the EU, the e-Commerce Directive (2000/31/EC, article 5) asks an information-society service for '
           'its name, geographic address, email and, where they apply, its registration and VAT numbers.')


def identity_notice(config, data_level, pages=()):
    """A one-time reminder when the publisher's legal identity is incomplete, or None.

    Many jurisdictions ask a business website to say who is behind it. The reminder never blocks and never says
    the rule applies: it names what is usually asked for and, for a known country, where the rule is.
    It disappears once the owner has decided: the legal notice is reviewed or recorded as not applicable. The
    shipped Legible website (a software project) is left out."""
    if data_level == 'full' or str(config.get('site_name', '')).strip() == 'Legible':
        return None
    if any(page.get('kind') == 'legal-notice' and page.get('review') in REVIEWED_OR_NOT_APPLICABLE for page in pages):
        return None
    country = str(config.get('country_code') or '').strip().upper()
    note = IDENTITY_NOTES.get(country) or (EU_NOTE if country in EU_COUNTRIES else '')
    message = (f'Publisher identity data is {data_level}: many jurisdictions ask a business website for the legal '
               'name or company name and a tax or registration number, not only a trade name and a phone.')
    return {'file': 'src/data/site.json', 'message': message + (f' {note}' if note else ''),
            'action': 'Ask the owner whether the rule applies and, if so, add legal_name, legal_tax_id, '
                      'legal_address and legal_jurisdiction. This is information, not legal advice.'}


# site.json keys whose value sends visitors to a channel that a third party runs.
THIRD_PARTY_ROUTES = ('booking_url', 'order_url', 'registration_url', 'demo_url')


def third_party_channels(config, pages, root):
    """Contact or booking channels run by third parties that the site publishes, and whether the privacy policy
    names each one. WhatsApp is named by "WhatsApp"; an external route by its host name."""
    channels = []
    if str(config.get('whatsapp_e164') or '').strip():
        channels.append(('WhatsApp', 'WhatsApp', 'whatsapp_e164'))
    for key in THIRD_PARTY_ROUTES:
        value = str(config.get(key) or '').strip()
        host = urlsplit(value).hostname if value.startswith('https://') else None
        if host:
            channels.append((host, host.removeprefix('www.'), key))
    privacy_text = ''
    for page in pages:
        if page.get('kind') == 'privacy-policy' and page.get('exists'):
            try:
                # A pending [CONFIRM: ...] instruction is not a disclosure, even when it names the channel.
                privacy_text += re.sub(r'\[CONFIRM:[^\]]*\]', ' ', read_text(Path(root) / page['file'])).lower()
            except OSError:
                pass
    return [{'label': label, 'source': key, 'named_in_privacy_policy': needle.lower() in privacy_text}
            for label, needle, key in channels]


def legal_inventory(root):
    """Build a structured, non-legal inventory suitable for CLI display or later readiness integration."""
    root = Path(root)
    config_path = root / 'src' / 'data' / 'site.json'
    try:
        config = json.loads(read_text(config_path))
    except FileNotFoundError:
        config = {}
    except (OSError, ValueError) as exc:
        raise ValueError(f'could not read src/data/site.json: {exc}') from exc
    if not isinstance(config, dict):
        raise ValueError('src/data/site.json must contain a JSON object')

    identity = {}
    for key in (*LEGAL_IDENTITY_FIELDS, *CONTACT_FIELDS):
        value = str(config.get(key) or '').strip()
        if not value:
            state = 'missing'
        elif value == SAMPLE_VALUES.get(key):
            state = 'example value'
        else:
            state = 'configured; owner confirmation still required'
        identity[key] = state

    full = all(identity[key] == 'configured; owner confirmation still required' for key in LEGAL_IDENTITY_FIELDS)
    minimal = (identity['legal_name'] == 'configured; owner confirmation still required'
               and any(identity[key] == 'configured; owner confirmation still required' for key in CONTACT_FIELDS))
    data_level = 'full' if full else ('minimal' if minimal else 'pending')

    pages = _legal_pages(root)

    integrations = detect_integrations(root)
    return {
        'legal_data_level': data_level,
        'identity': identity,
        'identity_notice': identity_notice(config, data_level, pages),
        'channels': third_party_channels(config, pages, root),
        'pages': pages,
        'integrations': integrations,
        'limitations': [
            'A source scan cannot prove that no cookies, tracking or personal-data processing occur at runtime.',
            'Hosting, server logs, email providers, backups, DNS/CDN, security services and processor agreements may not be visible in source files.',
            'An external link does not by itself prove that the linked provider receives data while the page is viewed.',
            'The inventory is not legal advice, a compliance opinion or a guarantee that every applicable disclosure has been identified.',
        ],
    }


def _legal_page_entry(root, path, kind, front):
    review = front.get('legal_review') or 'not recorded'
    published = _is_published(front)
    if kind not in LEGAL_PAGES:
        review_state = (f'invalid status: unknown legal_page "{kind}"; '
                        f'use one of {", ".join(LEGAL_PAGES)}')
    elif review not in (*LEGAL_REVIEW_STATES, 'not recorded'):
        review_state = f'invalid status: {review}'
    elif published and review == 'not-applicable':
        review_state = 'invalid status: publicly published but marked not-applicable'
    else:
        review_state = review
    return {'kind': kind, 'slug': path.parent.relative_to(root / 'src' / 'pages').as_posix(),
            'label': LEGAL_PAGES.get(kind, f'Legal page "{kind}"'), 'exists': True, 'published': published,
            'review': review_state, 'file': path.relative_to(root).as_posix()}


def _declared_kinds(front):
    """The kinds of a `legal_page` value: one, or several separated by commas, without repeats."""
    kinds = (kind.strip() for kind in str(front.get('legal_page', '')).split(','))
    return list(dict.fromkeys(kind for kind in kinds if kind))


def _legal_pages(root):
    """One entry per legal page kind, in LEGAL_PAGES order: the pages that declare it with `legal_page`, else the
    page in the folder of the same name, else a 'missing page' entry. Pages with an unknown `legal_page` follow.
    A page that declares several kinds has one entry for each, all with the same file."""
    pages_dir = root / 'src' / 'pages'
    declared = {}
    if pages_dir.is_dir():
        for path in sorted(pages_dir.rglob('index.html')):
            front = _front_matter(read_text(path))
            for kind in _declared_kinds(front):
                declared.setdefault(kind, []).append((path, front))
    pages = []
    for kind, label in LEGAL_PAGES.items():
        if kind in declared:
            pages.extend(_legal_page_entry(root, path, kind, front) for path, front in declared[kind])
            continue
        path = pages_dir / kind / 'index.html'
        if path.is_file():
            pages.append(_legal_page_entry(root, path, kind, _front_matter(read_text(path))))
        else:
            pages.append({'kind': kind, 'slug': kind, 'label': label, 'exists': False, 'published': False,
                          'review': 'missing page',
                          'file': f'src/pages/{kind}/index.html (or any page with legal_page: {kind})'})
    for kind in sorted(set(declared) - set(LEGAL_PAGES)):
        pages.extend(_legal_page_entry(root, path, kind, front) for path, front in declared[kind])
    return pages


def page_status(page):
    """Column 0 of a legal page: OK once a person decided about it."""
    return OK if page['review'] in ('owner-reviewed', 'professional-reviewed', 'not-applicable') else WARN


def format_legal_report(inventory):
    from io import StringIO

    output = StringIO()
    report = Report(stream=output)
    report.title(REPORT_BANNER)
    report.section('LEGAL REVIEW INVENTORY')
    report.row('Scope', 'Technical inventory only — not legal advice or a compliance verdict.')
    report.row('Legal data', f"{inventory['legal_data_level'].upper()} (how much is filled in, not which details are legally required)")
    for channel in inventory.get('channels', []):
        named = 'named in the privacy policy' if channel['named_in_privacy_policy'] else 'NOT named in the privacy policy'
        report.row('Third-party channel', f"{channel['label']} ({channel['source']}): {named}")
    report.section('OWNER / CONTROLLER INFORMATION')
    for key, state in inventory['identity'].items():
        report.row(key, state)
    report.section('LEGAL PAGES')
    for page in inventory['pages']:
        publication = 'PUBLIC' if page['published'] else 'EXCLUDED FROM BUILD' if page['exists'] else 'MISSING'
        action = ''
        if page['exists'] and (page['review'] in ('pending', 'not recorded', 'missing page') or page['review'].startswith('invalid status:')):
            action = 'Confirm applicability, complete from real practices and review before publication.'
        elif page['exists'] and page['review'] == 'not-applicable':
            action = 'Owner has marked this disclosure as not applicable; retain the decision for human review.'
        elif page['exists'] and page['review'] == 'owner-reviewed':
            action = 'Owner review recorded; this is not a legal-professional review.'
        report.row(page['label'], f'{publication}, review: {page["review"]} ({page["file"]})'
                   + (f'. {action}' if action else ''), page_status(page))
    report.section('SOURCE INDICATORS (PUBLISHED PAGES AND SHARED ASSETS)')
    if inventory['integrations']:
        for item in inventory['integrations']:
            report.row(item['category'], f"{item['label']} ({', '.join(item['files'])})")
        report.row('Action', 'For each one, confirm what data is collected, who receives it, purpose, retention, cookies/storage and any transfers.')
    else:
        report.row('Detected', 'No source indicators for the tracked features/providers were detected. '
                   'This is not proof that none are used; check deployed behaviour and service providers.')
    report.section('LIMITATIONS')
    report.rows('Scope', inventory['limitations'])
    report.section('OWNER CONFIRMATIONS STILL REQUIRED')
    report.rows('To confirm', (
            'Identify the real controller/publisher and the applicable legal form and jurisdiction.',
            'Document actual purposes, data categories, collection sources, legal bases, recipients/processors and retention.',
            'Check forms, cookies, analytics, embeds, advertising, external tools and server-side services.',
            'Verify international transfers, contact routes, rights handling and any sector-specific requirements.',
            'Decide which legal pages apply; publish only pages completed from confirmed facts.',
            'Obtain qualified legal review where the situation or applicable law requires it.'))
    report.section('REVIEW STATES')
    report.row('Where', 'Set legal_review in the front matter of the page: pending | owner-reviewed | professional-reviewed | not-applicable.')
    report.row('Meaning', 'A review marker records a human decision; it does not certify legal compliance.')
    report.result('INVENTORY ONLY, no compliance verdict')
    return output.getvalue()


def legal_review_report(root):
    """Return the inventory and its readable report."""
    inventory = legal_inventory(root)
    return inventory, format_legal_report(inventory)
