#!/usr/bin/env python3
"""Site validator and unified project-readiness report for Legible.

Usage:
    python3 legible/check_site.py                 # checks dist/
    python3 legible/check_site.py --dir .dev-dist # another folder
    python3 legible/check_site.py --strict        # warnings also fail
    python3 legible/check_site.py --prelaunch     # publication-only audit
    python3 legible/check_site.py --readiness     # build and produce the unified readiness report

The readiness workflow builds the source once and reuses the validator API for its unified report.
Exit code: 0 = OK (or development-only --allow-not-ready), 1 = blocking/technical failure.
"""
import argparse
import difflib
import hashlib
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from functools import partial
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


sys.dont_write_bytecode = True  # importing this module must not leave legible/__pycache__/
from common import (BuildError, env_enabled, fail, get_git_info, load_site_config, read_text, resolve_site_url,
                    srcset_urls, tolerant_console)
from reporting import KO, OK, Report, REPORT_BANNER, WARN
import accessibility
import business
import layouts
import legal_review
import page_load

REPO = Path(__file__).resolve().parent.parent
OUT_DEFAULT = REPO / 'dist'

# Thresholds (adjustable)
TITLE_MAX = 60
TITLE_MIN = 20
DESC_MIN = 70
DESC_MAX = 160
ALT_MAX = 125
MIN_WORDS_INDEXABLE = 250
# The home page of a small business is a cover (what, where, when, how to get in touch), not an article: asking it for
# 250 words would mean padding it. Every other indexable page keeps the full minimum.
MIN_WORDS_HOME = 120
MIN_CONTEXTUAL_INLINKS = 1  # inbound links from the <main> of other pages

OG_IMAGE_MIN_WIDTH = 1200
OG_IMAGE_RATIO = 1200 / 630  # the 1.91:1 that social networks crop to
OG_IMAGE_RATIO_TOLERANCE = 0.05

REQUIRED_FILES = ['index.html', '404.html', 'sitemap.xml', 'robots.txt']
RECOMMENDED_FILES = ['llms.txt']
VOID = {'meta', 'link', 'img', 'br', 'hr', 'input', 'source', 'base', 'col', 'area', 'wbr', 'embed', 'track', 'param'}

# Valid twitter:card values (the 4 official ones)
TWITTER_CARDS = {'summary', 'summary_large_image', 'app', 'player'}


# --------------------------------------------------------------------------- parsing

class PageParser(HTMLParser):
    """Extract from a page everything the rules need."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lang = None
        self.title = ''
        self.metas = {}            # name|property -> content
        self.canonical = None
        self.links = []            # (href, in_main, kind)
        self.a_meta = []           # dicts: href, target, rel, in_main
        self.resources = []        # (url, kind) for link/script/img/source
        self.ids = set()
        self.h = []                # (level, text)
        self.imgs = []
        self.ld_raw = []
        self._ld_cache = None      # (blocks, parsed) of `load_ld`
        self.aria_current = 0
        self.main_text = []
        self.all_text = []
        self.faq = []              # (question, answer) visible in <details>
        self._stack = []
        self._in_title = False
        self._in_script = None
        self._in_style = False
        self._cur_h = None
        self._in_main = 0
        self._details = []         # stack of dicts {'q': str, 'a': [..], 'in_summary': bool}

    # -- JSON-LD, parsed once
    def load_ld(self):
        """Parse every JSON-LD block ONCE: [(data, None) | (None, error), ...]. Cached; redone only if `ld_raw` changes."""
        blocks = tuple(self.ld_raw)
        if self._ld_cache is None or self._ld_cache[0] != blocks:
            self._ld_cache = (blocks, [_parse_ld(raw) for raw in blocks])
        return self._ld_cache[1]

    @property
    def ld_docs(self):
        return self.load_ld()

    # -- start tags: common attributes, then one method per tag (see _START)
    _START = {'title': '_start_title', 'meta': '_start_meta', 'link': '_start_link', 'script': '_start_script',
              'style': '_start_style', 'main': '_start_main', 'a': '_start_a', 'img': '_start_img',
              'source': '_start_source', 'details': '_start_details', 'summary': '_start_summary'}
    # -- end tags (headings are handled before the table)
    _END = {'title': '_end_title', 'script': '_end_script', 'style': '_end_style', 'main': '_end_main',
            'summary': '_end_summary', 'details': '_end_details'}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'html':
            self.lang = a.get('lang')
        if 'id' in a:
            self.ids.add(a['id'])
        if 'aria-current' in a:
            self.aria_current += 1
        if re.fullmatch(r'h[1-6]', tag):
            self._cur_h = [int(tag[1]), '']
        elif tag in self._START:
            getattr(self, self._START[tag])(a)
        if tag not in VOID:
            self._stack.append(tag)

    def _start_title(self, a):
        self._in_title = True

    def _start_meta(self, a):
        key = a.get('name') or a.get('property')
        if key:
            self.metas[key] = a.get('content', '')

    def _start_link(self, a):
        rel = (a.get('rel') or '').lower()
        if rel == 'canonical':
            self.canonical = a.get('href')
        if a.get('href'):
            self.resources.append((a['href'], 'link:' + rel))

    def _start_script(self, a):
        if a.get('type') == 'application/ld+json':
            self._in_script = 'ld'
            self.ld_raw.append('')
        else:
            self._in_script = 'js'
        if a.get('src'):
            self.resources.append((a['src'], 'script'))

    def _start_style(self, a):
        self._in_style = True

    def _start_main(self, a):
        self._in_main += 1

    def _start_a(self, a):
        if a.get('href') is not None:
            self.links.append((a['href'], self._in_main > 0, 'a'))
            self.a_meta.append({
                'href': a['href'],
                'target': a.get('target'),
                'rel': a.get('rel') or '',
                'in_main': self._in_main > 0,
            })

    def _start_img(self, a):
        self.imgs.append(a)
        self._start_source(a)

    def _start_source(self, a):
        if a.get('src'):
            self.resources.append((a['src'], 'img'))
        self.resources.extend((url, 'img') for url in srcset_urls(a.get('srcset')))

    def _start_details(self, a):
        self._details.append({'q': '', 'a': [], 'in_summary': False})

    def _start_summary(self, a):
        if self._details:
            self._details[-1]['in_summary'] = True

    def handle_endtag(self, tag):
        if re.fullmatch(r'h[1-6]', tag):
            self._end_heading()
        elif tag in self._END:
            getattr(self, self._END[tag])()
        if tag in self._stack:
            # closes up to the tag (tolerant of badly nested HTML)
            while self._stack and self._stack.pop() != tag:
                pass

    def _end_title(self):
        self._in_title = False

    def _end_script(self):
        self._in_script = None

    def _end_style(self):
        self._in_style = False

    def _end_main(self):
        self._in_main = max(0, self._in_main - 1)

    def _end_heading(self):
        if self._cur_h:
            self._cur_h[1] = re.sub(r'\s+', ' ', self._cur_h[1]).strip()
            self.h.append(tuple(self._cur_h))
            self._cur_h = None

    def _end_summary(self):
        if self._details:
            self._details[-1]['in_summary'] = False

    def _end_details(self):
        if self._details:
            d = self._details.pop()
            self.faq.append((re.sub(r'\s+', ' ', d['q']).strip(),
                             re.sub(r'\s+', ' ', ' '.join(d['a'])).strip()))

    def handle_data(self, data):
        if self._in_script == 'ld':
            self.ld_raw[-1] += data
            return
        if self._in_script or self._in_style:
            return
        if self._in_title:
            self.title += data
        if self._cur_h is not None:
            self._cur_h[1] += data
        if self._details:
            d = self._details[-1]
            if d['in_summary']:
                d['q'] += data
            else:
                d['a'].append(data)
        self.all_text.append(data)
        if self._in_main:
            self.main_text.append(data)


_TAG_OPEN = re.compile(r'<([A-Za-z][A-Za-z0-9-]*)')
_INNER_TAG = re.compile(r'<[A-Za-z/!?]')


def _comment_end(text: str, start: int):
    """None when `start` is outside an HTML comment; else the index after its closing `-->` (-1 if it never closes)."""
    comment = text.rfind('<!--', 0, start)
    if comment == -1 or text.find('-->', comment, start) != -1:
        return None
    end = text.find('-->', start)
    return -1 if end == -1 else end + 3


def _tag_end(text: str, m) -> int:
    """Index of the `>` that closes the start tag matched by `m`, read respecting quotes; len(text) if it never closes."""
    n, i, quote = len(text), m.end(), None
    while i < n:
        c = text[i]
        if quote:
            if c == quote:
                quote = None
        elif c in '"\'':
            quote = c
        elif c == '>':
            break
        if i > m.end() and c == '<' and _INNER_TAG.match(text, i):
            return n
        i += 1
    return i


def find_broken_markup(text: str):
    """Describe the first broken tag of a page's raw HTML, or return None.

    A missing quote or `>` makes the parser swallow the rest of the page, and the validator then reports symptoms
    ("0 <h1>", "no JSON-LD", "anchor #main not found", "0 words") that never name the cause. Two kinds of fault
    are looked for: a start tag whose attribute quote is not closed (read respecting quotes, it reaches the end
    of the file or runs into another tag) and a `<script>` or `<style>` with no closing tag. Comments and the
    bodies of scripts and styles are skipped. Line numbers refer to the file as built (a minified file has one)."""
    pos = 0
    while True:
        m = _TAG_OPEN.search(text, pos)
        if not m:
            return None
        skip = _comment_end(text, m.start())
        if skip == -1:
            return None
        if skip is not None:
            pos = skip
            continue
        name, i = m.group(1).lower(), _tag_end(text, m)
        line = text.count('\n', 0, m.start()) + 1
        snippet = re.sub(r'\s+', ' ', text[m.start():m.start() + 60]).strip()
        if i >= len(text):
            return (f'broken markup at line {line}: the tag <{name}> never closes (an attribute quote or the ">" '
                    f'is missing): {snippet}')
        if name in ('script', 'style'):
            close = re.compile(r'</' + name + r'\s*>', re.I).search(text, i)
            if not close:
                return f'broken markup at line {line}: <{name}> has no closing </{name}>'
            pos = close.end()
        else:
            pos = i + 1


def _parse_ld(raw):
    """One JSON-LD block -> (data, None), or (None, error) when it is not valid JSON."""
    try:
        return json.loads(raw), None
    except ValueError as e:
        return None, e


def parse_page(path: Path) -> PageParser:
    p = PageParser()
    p.feed(path.read_text(encoding='utf-8'))
    p.close()
    p.load_ld()
    return p


def _get(node, *keys):
    """Walk nested dict keys; None when a level is missing or explicitly null ."""
    for key in keys:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def norm(text: str) -> str:
    return re.sub(r'\s+', ' ', text or '').strip()


# --------------------------------------------------------------------------- utilities

def page_url(rel_file: str, site_url: str) -> str:
    """index.html -> /, x/index.html -> /x/, 404.html -> /404.html"""
    if rel_file.endswith('index.html'):
        rel = '/' + rel_file[:-len('index.html')]
    else:
        rel = '/' + rel_file
    return site_url + rel


def is_indexable(parser: PageParser) -> bool:
    return 'noindex' not in parser.metas.get('robots', '').lower()


def resolve_internal(url: str, out: Path, site_url: str):
    """Return (file_path | None, fragment, error | None) for an internal URL."""
    if url.startswith(site_url):
        url = url[len(site_url):] or '/'
    parts = urlsplit(url)
    path, frag = unquote(parts.path), parts.fragment  # the file of /a%20b.jpg is "a b.jpg"
    if not path:
        return None, frag, None  # same-page anchor only
    rel = path.lstrip('/')
    if path.endswith('/'):
        target = out / rel / 'index.html'
    else:
        target = out / rel
        if target.is_dir():
            return None, frag, f'missing trailing slash in {path}'
    return target, frag, None


# --------------------------------------------------------------------------- per-page rules

SAMPLE_DOMAINS = ('example.com', 'example.org', 'example.net')


def _is_sample_url(url, own_host):
    try:
        parts = urlsplit(str(url).strip())
        host = (parts.hostname or '').lower()
    except ValueError:
        return False
    if parts.scheme not in ('http', 'https') or not host or host == own_host:
        return False
    return any(host == d or host.endswith('.' + d) for d in SAMPLE_DOMAINS)


def sample_domain_urls(p: PageParser, site_url: str):
    """URLs of the page that point to example.com, example.org or example.net (or a subdomain): in links,
    resources, canonical, og:url, og:image and the `url` and `@id` of the JSON-LD. Never the visible text, never
    `mailto:` or `tel:` (not http), and never the site's own domain."""
    own = (urlsplit(site_url).hostname or '').lower()
    candidates = [h for h, _, _ in p.links] + [u for u, _ in p.resources]
    candidates += [p.canonical or '', p.metas.get('og:url', ''), p.metas.get('og:image', '')]
    for data, error in p.ld_docs:
        if error is not None:
            continue
        for node in walk_nodes(data):
            candidates += [v for k, v in node.items() if k in ('url', '@id') and isinstance(v, str)]
    found = []
    for url in candidates:
        if _is_sample_url(url, own) and url not in found:
            found.append(url)
    return found


# --------------------------------------------------------------------------- context and collector

class Findings:
    """Collects the findings of a run as (file, message) pairs. Wraps existing lists when it is given them."""

    def __init__(self, errors=None, warnings=None):
        self.errors = [] if errors is None else errors
        self.warnings = [] if warnings is None else warnings

    def error(self, file, msg):
        self.errors.append((file, msg))

    def warn(self, file, msg):
        self.warnings.append((file, msg))

    def as_tuple(self):
        return self.errors, self.warnings


@dataclass
class PageCtx:
    """Everything one page rule needs; `E`/`W` record a finding for this page."""
    rel_file: str
    p: PageParser
    out: Path
    site_url: str
    url: str
    title: str
    desc: str
    indexable: bool
    is404: bool
    findings: Findings
    min_words: int = MIN_WORDS_INDEXABLE

    def E(self, msg):
        self.findings.error(self.rel_file, msg)

    def W(self, msg):
        self.findings.warn(self.rel_file, msg)


# --------------------------------------------------------------------------- page rules
# One function per topic. The order of PAGE_RULES is the order of the messages.

def _head_lang_viewport(ctx):
    E, W, p = ctx.E, ctx.W, ctx.p
    if not p.lang:
        E('<html> without lang attribute')
    elif not re.fullmatch(r'[a-z]{2,3}(-[A-Za-z0-9]{2,8})*', p.lang):
        W(f'unusual lang value: {p.lang!r}')
    if 'viewport' not in p.metas:
        E('missing <meta name="viewport">')
    else:
        vp = p.metas['viewport'].lower().replace(' ', '')
        if 'width=device-width' not in vp:
            W('viewport without width=device-width')


def _head_title(ctx):
    E, W, title = ctx.E, ctx.W, ctx.title
    if not title:
        E('missing <title>')
    elif ctx.indexable:
        if len(title) > TITLE_MAX:
            W(f'title of {len(title)} characters (> {TITLE_MAX})')
        if len(title) < TITLE_MIN:
            W(f'title too short ({len(title)} characters)')


def _head_description(ctx):
    E, W, desc = ctx.E, ctx.W, ctx.desc
    if not desc:
        E('missing meta description')
    elif ctx.indexable:
        if len(desc) > DESC_MAX:
            W(f'description of {len(desc)} characters (> {DESC_MAX})')
        if len(desc) < DESC_MIN:
            W(f'description too short ({len(desc)} characters)')


def rules_head(ctx):
    _head_lang_viewport(ctx)
    _head_title(ctx)
    _head_description(ctx)
    if 'robots' not in ctx.p.metas:
        ctx.E('missing <meta name="robots">')


def rules_canonical(ctx):
    E, p, url = ctx.E, ctx.p, ctx.url
    if ctx.is404:
        if p.canonical or 'og:url' in p.metas:
            E('the 404 page must not have canonical or og:url')
    elif ctx.indexable:
        if not p.canonical:
            E('indexable page without canonical')
        elif p.canonical != url:
            E(f'canonical {p.canonical} does not match the expected URL {url}')
    if p.canonical and not p.canonical.startswith('https://'):
        E(f'canonical without HTTPS: {p.canonical}')
    if p.canonical and p.metas.get('og:url') and p.metas['og:url'] != p.canonical:
        E('og:url differs from canonical')


def _social_tags(ctx):
    W, p = ctx.W, ctx.p
    common_og = (
        'og:title', 'og:description', 'og:image', 'og:type', 'og:site_name', 'og:locale',
        'twitter:card', 'twitter:title', 'twitter:description', 'twitter:image',
    )
    for key in common_og:
        if key not in p.metas:
            W(f'missing {key}')
    if not ctx.is404 and 'og:url' not in p.metas:
        W('missing og:url')
    if p.metas.get('og:title') and norm(p.metas['og:title']) != ctx.title:
        W('og:title differs from <title>')
    if 'og:locale' in p.metas and not re.fullmatch(r'[a-z]{2,3}_[A-Z]{2}', p.metas['og:locale']):
        W(f'unusual og:locale format: {p.metas["og:locale"]}')
    if 'twitter:card' in p.metas and p.metas['twitter:card'] not in TWITTER_CARDS:
        W(f'unrecognised twitter:card: {p.metas["twitter:card"]}')


def _og_image_size(ctx):
    W, p = ctx.W, ctx.p
    if ctx.rel_file == 'index.html' and 'og:image:width' in p.metas:  # the layout is shared: reported once
        try:
            og_w, og_h = int(p.metas['og:image:width']), int(p.metas.get('og:image:height', ''))
        except ValueError:
            og_w = og_h = 0
        if og_w <= 0 or og_h <= 0:
            W('og:image:width and og:image:height are not numbers: the engine could not read the size of '
              'og-image.jpg (see the build warning)')
        elif og_w < OG_IMAGE_MIN_WIDTH or abs(og_w / og_h - OG_IMAGE_RATIO) > OG_IMAGE_RATIO_TOLERANCE:
            W(f'og:image is {og_w}x{og_h}: use at least {OG_IMAGE_MIN_WIDTH} px wide and a 1.91:1 ratio (1200x630)')


def _og_image_exists(ctx):
    og_img = ctx.p.metas.get('og:image', '')
    if og_img.startswith(ctx.site_url):
        t, _, _ = resolve_internal(og_img, ctx.out, ctx.site_url)
        if t is not None and not t.exists():
            ctx.E(f'og:image does not exist in the output: {og_img}')


def rules_social(ctx):
    E, W, p = ctx.E, ctx.W, ctx.p
    _social_tags(ctx)
    og_img = p.metas.get('og:image', '')
    if og_img and not og_img.startswith('https://'):
        E(f'og:image without HTTPS: {og_img}')
    if og_img and 'og:image:alt' not in p.metas:
        W('og:image without og:image:alt')
    _og_image_size(ctx)
    og_url = p.metas.get('og:url', '')
    if og_url and not og_url.startswith('https://'):
        E(f'og:url without HTTPS: {og_url}')
    _og_image_exists(ctx)


def rules_headings(ctx):
    E, W, p = ctx.E, ctx.W, ctx.p
    h1s = [t for lvl, t in p.h if lvl == 1]
    if len(h1s) != 1:
        E(f'expected 1 <h1>, found {len(h1s)}')
    if p.h and p.h[0][0] != 1:
        W(f'the first heading is h{p.h[0][0]} ("{p.h[0][1][:40]}"), expected h1')
    prev = 0
    for lvl, t in p.h:
        if prev and lvl > prev + 1:
            W(f'heading level skipped h{prev} → h{lvl} ("{t[:40]}")')
        prev = lvl
    for lvl, t in p.h:
        if not t:
            E(f'empty h{lvl} heading')


def rules_images(ctx):
    E, W = ctx.E, ctx.W
    for img in ctx.p.imgs:
        src = img.get('src', '?')
        if not img.get('src') and not img.get('srcset'):
            W('<img> without src or srcset')
        if 'alt' not in img:
            E(f'<img> without alt: {src}')
        elif len(img['alt']) > ALT_MAX:
            W(f'alt of {len(img["alt"])} characters (> {ALT_MAX}): {src}')
        if not img.get('width') or not img.get('height'):
            W(f'<img> without width/height (CLS risk): {src}')


def rules_link_safety(ctx):
    # links with target="_blank" must carry rel="noopener"/"noreferrer"
    for meta in ctx.p.a_meta:
        if meta['target'] == '_blank':
            rel = (meta['rel'] or '').lower()
            if 'noopener' not in rel and 'noreferrer' not in rel:
                ctx.W(f'<a target="_blank"> without rel="noopener"/"noreferrer": {meta["href"][:60]}')


def rules_sample_domains(ctx):
    # URLs on a sample domain (a copied example that was never replaced)
    sample_urls = sample_domain_urls(ctx.p, ctx.site_url)
    if sample_urls:
        more = f' and {len(sample_urls) - 3} more' if len(sample_urls) > 3 else ''
        ctx.W('URL on a sample domain (example.com, example.org or example.net): ' + ', '.join(sample_urls[:3]) + more +
              '; use the real address or remove the link')


def rules_aria(ctx):
    if ctx.p.aria_current > 1:
        ctx.E(f'{ctx.p.aria_current} elements with aria-current')


def rules_leftovers(ctx):
    # template leftovers / markers
    p = ctx.p
    text = ' '.join(p.all_text)
    if '{{' in text or '{{' in str(p.canonical or '') or '{{' in ctx.title:
        ctx.E('unrendered {{...}} marker')
    if pending_notes(text, p.lang):
        ctx.W('contains TODO or [CONFIRM')


def rules_content(ctx):
    if ctx.indexable and not ctx.is404:
        words = len(norm(' '.join(ctx.p.main_text)).split())
        if words < ctx.min_words:
            ctx.W(f'thin content: {words} words in <main> (< {ctx.min_words})')


def walk_nodes(obj):
    """Iterate over all nested dicts of a JSON structure."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk_nodes(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_nodes(v)


_JSON_KINDS = {type(None): 'null', list: 'a list', str: 'text', bool: 'a boolean', int: 'a number', float: 'a number',
               dict: 'an object'}


def _json_kind(value):
    return _JSON_KINDS.get(type(value), type(value).__name__)


def _as_text(value):
    """`value` when it is text, else None: JSON-LD fields that must be text may come as numbers, lists or objects."""
    return value if isinstance(value, str) else None


def _ld_nodes(data, problems=None):
    """The nodes (dicts) of one JSON-LD document: `@graph` items, or the document itself. What is not an object
    (a root that is a list or null, a `@graph` item that is text...) is dropped and described in `problems`."""
    if not isinstance(data, dict):
        if problems is not None:
            problems.append(f'the root is {_json_kind(data)}, expected an object')
        return []
    graph = data.get('@graph') or [data]
    if not isinstance(graph, list):
        graph = [graph]
    nodes = [n for n in graph if isinstance(n, dict)]
    if problems is not None:
        problems += [f'@graph item is not an object: {json.dumps(n)[:40]}' for n in graph if not isinstance(n, dict)]
    return nodes


def _faq_questions(node, problems=None):
    """The questions (dicts) of a FAQPage: `mainEntity` must be a list of objects; what is not is described in `problems`."""
    entity = node.get('mainEntity')
    if not entity:
        return []
    if not isinstance(entity, list):
        if problems is not None:
            problems.append(f'FAQPage.mainEntity is {_json_kind(entity)}, expected a list')
        return []
    if problems is not None:
        problems += [f'FAQPage.mainEntity item is not an object: {json.dumps(q)[:40]}' for q in entity if not isinstance(q, dict)]
    return [q for q in entity if isinstance(q, dict)]


PAGE_TYPES = ('WebPage', 'CollectionPage', 'AboutPage', 'ContactPage')
SCHEMA_CONTEXTS = ('https://schema.org', 'https://schema.org/', 'http://schema.org', 'http://schema.org/')


def _bad_id(ctx, value):
    ctx.E(f'JSON-LD with an unexpected shape: @id is not text: {json.dumps(value)[:40]}')


def _ld_register_ids(ctx, nodes, defined):
    """Record the `@id` of each node in `defined`; a repeated one is an error, one that is not text a shape error."""
    for n in nodes:
        nid = n.get('@id')
        if not nid:
            continue
        if _as_text(nid) is None:
            _bad_id(ctx, nid)
            continue
        if nid in defined:
            ctx.E(f'duplicate @id on the page: {nid}')
        defined[nid] = n


def _ld_ref_ids(ctx, nodes):
    """The `@id` of every reference (a dict that contains only `@id`); one that is not text is a shape error."""
    refs = []
    for sub in walk_nodes(nodes):
        if set(sub.keys()) == {'@id'}:
            if _as_text(sub['@id']) is None:
                _bad_id(ctx, sub['@id'])
            else:
                refs.append(sub['@id'])
    return refs


def _ld_collect(ctx):
    """Read every JSON-LD block: syntax, @context, shape and duplicate ids.
    Returns (defined @ids, @id references, all nodes)."""
    defined, refs, graph_nodes = {}, [], []
    for data, error in ctx.p.ld_docs:
        if error is not None:
            ctx.E(f'invalid JSON-LD: {error}')
            continue
        if isinstance(data, dict) and data.get('@context') not in SCHEMA_CONTEXTS:
            ctx.E('JSON-LD without schema.org @context')
        problems = []
        nodes = _ld_nodes(data, problems)
        for detail in problems:
            ctx.E(f'JSON-LD with an unexpected shape: {detail}')
        graph_nodes.extend(nodes)
        _ld_register_ids(ctx, nodes, defined)
        refs.extend(_ld_ref_ids(ctx, nodes))
    return defined, refs, graph_nodes


def _ld_references(ctx, defined, refs):
    for r in refs:
        if r not in defined:
            ctx.E(f'undefined @id reference on the page: {r}')


def _ld_required_nodes(ctx, graph_nodes):
    """An indexable page needs the main node and a WebSite node."""
    # @type is a text or a list of texts (["Restaurant", "LocalBusiness"]): normalise before comparing
    types = set()
    for n in graph_nodes:
        t = n.get('@type')
        types.update(x for x in (t if isinstance(t, list) else [t]) if isinstance(x, str))
    main_id = (ctx.site_url + '/#business') if ctx.site_url is not None else None
    if not any(isinstance(n.get('@id'), str) and
               (n['@id'] == main_id if main_id else n['@id'].endswith('/#business')) for n in graph_nodes):
        ctx.E(f'missing main node (@id {main_id or "<site_url>/#business"}) in the JSON-LD')
    if 'WebSite' not in types:
        ctx.E('missing WebSite node in the JSON-LD')


def _ld_page_node(ctx, n, t):
    """WebPage and its subtypes: url, name and dateModified must agree with the page."""
    if n.get('url') != ctx.url:
        ctx.E(f'{t}.url ({n.get("url")}) differs from the page URL ({ctx.url})')
    name = n.get('name')
    if name and _as_text(name) is None:
        ctx.W(f'name is not text: {name}')
    elif name and norm(name) != ctx.title:
        ctx.W(f'{t}.name differs from <title>')
    dm = n.get('dateModified')
    if dm and _as_text(dm) is None:
        ctx.W(f'dateModified is not text: {dm}')
    elif dm and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', dm):
        ctx.W(f'dateModified in non-ISO format: {dm}')


def _ld_question(ctx, q):
    """One Question of a FAQPage: @type, text name and an Answer with text."""
    if q.get('@type') != 'Question':
        ctx.W(f'FAQPage.mainEntity with @type {q.get("@type")!r}, expected "Question"')
    name = q.get('name')
    if name is not None and _as_text(name) is None:
        ctx.W(f'FAQPage Question name is not text: {name}')
    ans = q.get('acceptedAnswer')
    ans = ans if isinstance(ans, dict) else {}
    if ans.get('@type') != 'Answer':
        ctx.W(f'FAQPage Question "{norm(_as_text(name) or "")[:40]}" without acceptedAnswer @type="Answer"')
    text = ans.get('text')
    if text is not None and _as_text(text) is None:
        ctx.W(f'FAQPage Answer text is not text: {text}')


def _ld_faq(ctx, n):
    """FAQPage: mainEntity must be a list of Question with an Answer."""
    if not n.get('mainEntity'):
        ctx.E('FAQPage without mainEntity')
        return
    faq_problems = []
    for q in _faq_questions(n, faq_problems):
        _ld_question(ctx, q)
    for detail in faq_problems:
        ctx.E(f'JSON-LD with an unexpected shape: {detail}')


def _ld_check_type(ctx, t):
    """`@type` is text or a list of texts (["Restaurant", "LocalBusiness"]); anything else is odd. Absent is fine."""
    if t is None or isinstance(t, str):
        return
    if not (isinstance(t, list) and all(isinstance(x, str) for x in t)):
        ctx.W(f'JSON-LD @type is not text or a list of texts: {json.dumps(t)[:40]}')


def _ld_structure(ctx):
    """The JSON-LD of the page: presence, ids, required nodes, page nodes and FAQ."""
    if not ctx.p.ld_raw:
        if ctx.indexable and not ctx.is404:
            ctx.E('indexable page without JSON-LD')
        return
    defined, refs, graph_nodes = _ld_collect(ctx)
    _ld_references(ctx, defined, refs)
    if ctx.indexable:
        _ld_required_nodes(ctx, graph_nodes)
    for n in graph_nodes:
        t = n.get('@type')
        _ld_check_type(ctx, t)
        if t in PAGE_TYPES:
            _ld_page_node(ctx, n, t)
        if t == 'FAQPage':
            _ld_faq(ctx, n)


def _faq_texts(q):
    """(question, answer) of a Question as normalised texts; None when one of them is present but not text
    (`_ld_question` already warns about it)."""
    name, text = q.get('name'), _get(q, 'acceptedAnswer', 'text')
    if any(v is not None and _as_text(v) is None for v in (name, text)):
        return None
    return norm(name or ''), norm(text or '')


def _ld_faq_visible(ctx):
    """JSON-LD FAQs must match the visible questions."""
    schema_faq = []
    for data, error in ctx.p.ld_docs:
        if error is not None:
            continue
        for n in _ld_nodes(data):
            if n.get('@type') == 'FAQPage':
                schema_faq += [t for t in map(_faq_texts, _faq_questions(n)) if t is not None]
    visible = dict(ctx.p.faq)
    for q, a in schema_faq:
        if q not in visible:
            ctx.E(f'JSON-LD FAQ not visible on the page: "{q[:60]}"')
        elif visible[q] != a:
            ctx.E(f'FAQ answer differs between JSON-LD and visible text: "{q[:60]}"')


def rules_jsonld(ctx):
    _ld_structure(ctx)
    _ld_faq_visible(ctx)


def _faq_matches_schema(rel_file, p, errors, warnings):
    """FAQ check outside `check_page` (same argument order as the page checks)."""
    ctx = PageCtx(rel_file=rel_file, p=p, out=None, site_url=None, url='', title='', desc='',
                  indexable=False, is404=False, findings=Findings(errors, warnings))
    _ld_faq_visible(ctx)


def check_faq_matches_schema(rel_file, p, warnings, errors):
    """Public entry point; keeps the original argument order (warnings, errors)."""
    _faq_matches_schema(rel_file, p, errors, warnings)


PAGE_RULES = (
    rules_head, rules_canonical, rules_social, rules_headings, rules_images,
    rules_link_safety, rules_sample_domains, rules_aria, rules_leftovers, rules_content, rules_jsonld,
)


def min_words_for(rel_file: str, min_words_by_path=None) -> int:
    """The word minimum of a page: the value of the longest `min_words_by_path` prefix that matches its path
    (`{"/listings/": 60}` covers /listings/x/), or the one of the validator (MIN_WORDS_HOME for the home page) when none does."""
    path = page_url(rel_file, '')
    default = MIN_WORDS_HOME if rel_file == 'index.html' else MIN_WORDS_INDEXABLE
    if min_words_problems(min_words_by_path):  # the validator reports them as errors of site.json
        return default
    matches = [k for k in (min_words_by_path or {}) if path.startswith(k)]
    return min_words_by_path[max(matches, key=len)] if matches else default


def min_words_problems(min_words_by_path):
    """What is wrong with the `min_words_by_path` of site.json (empty list = fine). The keys are path prefixes
    that start and end with "/" (not the home page) and the values whole numbers from 0 to MIN_WORDS_INDEXABLE."""
    if min_words_by_path is None:
        return []
    if not isinstance(min_words_by_path, dict):
        return ['"min_words_by_path" must be an object such as {"/listings/": 60}']
    problems = []
    for prefix, value in min_words_by_path.items():
        if not (prefix.startswith('/') and prefix.endswith('/') and len(prefix) > 1):
            problems.append(f'"min_words_by_path": {prefix!r} must be a path that starts and ends with "/", not "/"')
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MIN_WORDS_INDEXABLE:
            problems.append(f'"min_words_by_path": the value of {prefix!r} must be a whole number from 0 to '
                            f'{MIN_WORDS_INDEXABLE}')
    return problems


def check_page(rel_file, p: PageParser, out: Path, site_url: str, errors, warnings, min_words_by_path=None):
    ctx = PageCtx(
        rel_file=rel_file, p=p, out=out, site_url=site_url,
        url=page_url(rel_file, site_url), title=norm(p.title),
        desc=norm(p.metas.get('description', '')), indexable=is_indexable(p),
        is404=rel_file == '404.html', findings=Findings(errors, warnings),
        min_words=min_words_for(rel_file, min_words_by_path),
    )
    for rule in PAGE_RULES:
        rule(ctx)


# --------------------------------------------------------------------------- site rules

_MAILTO_RE = re.compile(r'mailto:[^@\s]+@[^@\s]+\.[^@\s?]+(\?.*)?')
_TEL_RE = re.compile(r'tel:\+?[\d\s().-]{6,}')


def _classify_href(href: str, site_url: str) -> str:
    """Label an href: empty, mailto, tel, own_http, external, protocol_relative, fragment, relative or internal."""
    if not href:
        return 'empty'
    if href.startswith('mailto:'):
        return 'mailto'
    if href.startswith('tel:'):
        return 'tel'
    own_http = 'http://' + site_url.split('://', 1)[1]
    if href.startswith(own_http) and href[len(own_http):len(own_http) + 1] in ('', '/', '?', '#'):
        return 'own_http'
    if href.startswith(('http://', 'https://')) and not href.startswith(site_url):
        return 'external'
    if href.startswith('//'):
        return 'protocol_relative'
    if href.startswith('#'):
        return 'fragment'
    if not (href.startswith('/') or href.startswith(site_url)):
        return 'relative'
    return 'internal'


def _check_mailto(href, E):
    if not _MAILTO_RE.fullmatch(href):
        E(f'malformed mailto: {href[:60]}')


def _check_tel(href, E):
    if not _TEL_RE.fullmatch(href):
        E(f'malformed tel: {href}')


def _check_external(href, W):
    if href.startswith('http://'):
        W(f'external link without HTTPS: {href[:60]}')


def _check_fragment(href, p, E):
    frag = href[1:]
    if frag and frag not in p.ids:
        E(f'anchor not found on the same page: {href}')


def _check_internal(href, pages, out: Path, site_url: str, E):
    """Check an internal link (file and anchor). Returns the target's key in `pages` when it exists, else None."""
    target, frag, err = resolve_internal(href, out, site_url)
    if err:
        E(err)
        return None
    if target is None or not target.exists():
        E(f'broken internal link: {href}')
        return None
    key = target.relative_to(out).as_posix()
    if frag:
        tp = pages.get(key)
        if tp is not None and frag not in tp.ids:
            E(f'anchor not found: {href}')
    return key


# The validator reads the finished page, where the marker is gone: it names the usual cause without affirming it.
EMPTY_HREF = ('link with empty href; if it is the WhatsApp link ({{whatsapp_link}}), the number is missing: '
              'write it in "whatsapp_e164" of src/data/site.json or remove the link')


def _check_href(href, p, pages, out: Path, site_url: str, E, W):
    """Check one link by kind. Returns the target page key for a valid internal link, else None."""
    kind = _classify_href(href, site_url)
    if kind == 'empty':
        E(EMPTY_HREF)
    elif kind == 'mailto':
        _check_mailto(href, E)
    elif kind == 'tel':
        _check_tel(href, E)
    elif kind == 'own_http':
        E(f'internal link with http instead of https: {href}')
    elif kind == 'external':
        _check_external(href, W)
    elif kind == 'fragment':
        _check_fragment(href, p, E)
    elif kind == 'relative':
        W(f'relative link (an absolute path is better): {href[:60]}')
    elif kind == 'internal':
        return _check_internal(href, pages, out, site_url, E)
    return None


def _check_resources(p, out: Path, site_url: str, E):
    """Internal resources (stylesheets, icons, ...) must exist in the output."""
    for url, kind in p.resources:
        if url.startswith(('data:', 'http://', 'https://')) and not url.startswith(site_url):
            continue
        target, _, err = resolve_internal(url, out, site_url)
        if err:
            continue
        if target is not None and not target.exists():
            E(f'missing resource ({kind}): {url}')


def _orphans(pages, inlinks, warnings):
    """Indexable pages without inbound contextual links."""
    for rel_file, p in pages.items():
        if rel_file in ('404.html', 'index.html') or not is_indexable(p):
            continue
        if len(inlinks[rel_file]) < MIN_CONTEXTUAL_INLINKS:
            warnings.append((rel_file, 'no inbound contextual links from other pages (menu/footer only)'))


def check_links(pages, out: Path, site_url: str, errors, warnings):
    """Internal links and resources: file and anchor existence."""
    findings = Findings(errors, warnings)
    inlinks = {rel: set() for rel in pages}
    for rel_file, p in pages.items():
        E, W = partial(findings.error, rel_file), partial(findings.warn, rel_file)
        for href, in_main, _kind in p.links:
            key = _check_href(href.strip(), p, pages, out, site_url, E, W)
            if key in inlinks and key != rel_file and in_main:
                inlinks[key].add(rel_file)
        _check_resources(p, out, site_url, E)
    _orphans(pages, inlinks, warnings)


def check_duplicates(pages, errors):
    seen_t, seen_d = {}, {}
    for rel_file, p in sorted(pages.items()):
        if not is_indexable(p) or rel_file == '404.html':
            continue
        t, d = norm(p.title), norm(p.metas.get('description', ''))
        if t in seen_t:
            errors.append((rel_file, f'title duplicated with {seen_t[t]}'))
        seen_t[t] = rel_file
        if d in seen_d:
            errors.append((rel_file, f'description duplicated with {seen_d[d]}'))
        seen_d[d] = rel_file


def _read_sitemap(sm: Path, errors):
    """Parse sitemap.xml; returns its root element, or None (with an error recorded) when it is invalid."""
    try:
        return ET.fromstring(sm.read_text(encoding='utf-8'))
    except ET.ParseError as e:
        errors.append(('sitemap.xml', f'invalid XML: {e}'))
        return None


def _check_sitemap_entry(loc, lm, out: Path, site_url: str, errors, warnings):
    if not loc.startswith(site_url + '/'):
        errors.append(('sitemap.xml', f'URL outside the domain: {loc}'))
        return
    target, _, err = resolve_internal(loc, out, site_url)
    if err or target is None or not target.exists():
        errors.append(('sitemap.xml', f'sitemap URL without a generated page: {loc}'))
    if lm and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', lm):
        warnings.append(('sitemap.xml', f'lastmod in non-ISO format: {loc} → {lm}'))


def _check_sitemap_entries(root, out: Path, site_url: str, errors, warnings):
    """Per-URL checks. Returns ({loc: True}, {loc: lastmod}) for the coverage checks."""
    ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
    in_sitemap, lastmods = {}, {}
    for u in root.findall('s:url', ns):
        loc = (u.findtext('s:loc', default='', namespaces=ns) or '').strip()
        lm = (u.findtext('s:lastmod', default='', namespaces=ns) or '').strip()
        if loc in in_sitemap:
            errors.append(('sitemap.xml', f'duplicate URL: {loc}'))
        in_sitemap[loc] = True
        lastmods[loc] = lm
        _check_sitemap_entry(loc, lm, out, site_url, errors, warnings)
    return in_sitemap, lastmods


def _check_sitemap_coverage(pages, in_sitemap, site_url: str, errors):
    """Indexable pages must be listed and nothing else. Returns {url: parser} of the indexable pages."""
    indexable = {page_url(rel, site_url): p for rel, p in pages.items()
                 if is_indexable(p) and rel != '404.html'}
    for u in sorted(set(indexable) - set(in_sitemap)):
        errors.append(('sitemap.xml', f'indexable page missing from the sitemap: {u}'))
    for u in sorted(set(in_sitemap) - set(indexable)):
        if u.startswith(site_url + '/'):
            errors.append(('sitemap.xml', f'the sitemap includes a noindex or non-existent page: {u}'))
    return indexable


def _check_lastmod_vs_jsonld(indexable, lastmods, warnings):
    """lastmod <-> JSON-LD dateModified consistency."""
    for u, p in indexable.items():
        for data, error in p.ld_docs:
            if error is not None:
                continue
            for n in _ld_nodes(data):
                dm = _as_text(n.get('dateModified'))
                if dm and lastmods.get(u) and dm != lastmods[u]:
                    warnings.append(('sitemap.xml', f'lastmod {lastmods[u]} ≠ dateModified {dm} in {u}'))


def check_sitemap(pages, out: Path, site_url: str, errors, warnings):
    sm = out / 'sitemap.xml'
    if not sm.exists():
        return
    root = _read_sitemap(sm, errors)
    if root is None:
        return
    in_sitemap, lastmods = _check_sitemap_entries(root, out, site_url, errors, warnings)
    indexable = _check_sitemap_coverage(pages, in_sitemap, site_url, errors)
    _check_lastmod_vs_jsonld(indexable, lastmods, warnings)


def check_robots(out: Path, site_url: str, errors, warnings):
    rb = out / 'robots.txt'
    if not rb.exists():
        return
    text = rb.read_text(encoding='utf-8')
    if not re.search(r'^\s*Sitemap:\s*' + re.escape(site_url) + r'/sitemap\.xml\s*$', text, re.M | re.I):
        warnings.append(('robots.txt', f'does not declare "Sitemap: {site_url}/sitemap.xml"'))
    current_all = False
    for line in text.splitlines():
        line = line.split('#')[0].strip()
        if re.match(r'user-agent:\s*\*$', line, re.I):
            current_all = True
        elif re.match(r'user-agent:', line, re.I):
            current_all = False
        elif current_all and re.fullmatch(r'disallow:\s*/', line, re.I):
            errors.append(('robots.txt', 'Disallow: / for all crawlers (blocks the whole site)'))


# --------------------------------------------------------------------------- API

def _check_required_files(out, errors, warnings):
    for req in REQUIRED_FILES:
        if not (out / req).exists():
            errors.append((req, 'required file missing'))
    for rec in RECOMMENDED_FILES:
        if not (out / rec).exists():
            warnings.append((rec, 'recommended file missing'))


def _load_pages(out, files, errors):
    """Parse every page: `{relative path: PageParser}`. A page that cannot be read goes to `errors`."""
    pages = {}
    for f in files:
        rel = str(f.relative_to(out)).replace('\\', '/')
        try:
            pages[rel] = parse_page(f)
        except (OSError, UnicodeError, ValueError) as e:
            errors.append((rel, f'could not read/parse: {e}'))
    return pages


def _check_one_page(rel, p, out, site_url, errors, warnings, min_words_by_path=None):
    page_errors = []
    check_page(rel, p, out, site_url, page_errors, warnings, min_words_by_path)
    if page_errors:
        # Only a page that already fails gets the cause (the other messages stay): this never changes which
        # sites build, and a tag that merely looks odd but breaks nothing is not reported.
        try:
            cause = find_broken_markup((out / rel).read_text(encoding='utf-8'))
        except (OSError, UnicodeError):
            cause = None
        if cause:
            errors.append((rel, cause))
    errors.extend(page_errors)


def run_checks_detailed(out_dir, site_url=None, min_words_by_path=None):
    """Return validator results split into SEO/integrity and accessibility without rerunning checks.

    The legacy ``run_checks`` tuple API remains stable for the build and existing callers. Phase 5 uses this
    richer result so it can report SEO and accessibility separately while invoking each validator only once.
    `min_words_by_path` lowers the word minimum of the pages under some paths (`min_words_by_path` of site.json).
    """
    if site_url is None:
        site_url = resolve_site_url(load_site_config(REPO))
    out = Path(out_dir)
    errors, warnings = [], []
    accessibility_errors, accessibility_review_notes = [], []

    problems = min_words_problems(min_words_by_path)
    if problems or not out.is_dir():
        errors.extend(('src/data/site.json', msg) for msg in problems)
        if not problems:
            errors.append((str(out), 'the output folder does not exist: build first'))
        return {
            'errors': errors, 'warnings': warnings,
            'seo_errors': list(errors), 'seo_warnings': [],
            'accessibility_errors': [], 'accessibility_review_notes': [],
        }
    files = sorted(out.rglob('*.html'))
    # Preserve the validator's empty-build contract: without any generated page there is no
    # site artifact to inspect, so report the primary failure without a cascade of missing files.
    if not files:
        errors.append((str(out), 'no .html page found: the build is empty'))
        return {
            'errors': errors, 'warnings': warnings,
            'seo_errors': list(errors), 'seo_warnings': [],
            'accessibility_errors': [], 'accessibility_review_notes': [],
        }

    _check_required_files(out, errors, warnings)

    # Audit the generated stylesheet, not only the source tokens. Keep its blocking errors and
    # non-blocking visual-review notes separate for the unified readiness report.
    css_file = out / 'css' / 'site.css'
    if not css_file.is_file():
        accessibility_errors.append(('css/site.css',
                                      'generated stylesheet is missing; colour accessibility cannot be checked'))
    else:
        try:
            css_text = read_text(css_file)
            accessibility_report = accessibility.audit_stylesheet(css_text, source='css/site.css')
            accessibility_errors.extend(('css/site.css', issue.render() if hasattr(issue, 'render') else str(issue))
                                         for issue in accessibility_report.errors)
            accessibility_review_notes.extend(str(note) for note in accessibility_report.review_notes)
        except (OSError, UnicodeError) as exc:
            accessibility_errors.append(('css/site.css',
                                          f'could not read generated stylesheet for accessibility audit: {exc}'))

    errors.extend(accessibility_errors)
    pages = _load_pages(out, files, errors)
    for rel, page in pages.items():
        _check_one_page(rel, page, out, site_url, errors, warnings, min_words_by_path)
    check_duplicates(pages, errors)
    check_links(pages, out, site_url, errors, warnings)
    check_sitemap(pages, out, site_url, errors, warnings)
    check_robots(out, site_url, errors, warnings)

    seo_errors = [item for item in errors if item not in accessibility_errors]
    return {
        'errors': errors,
        'warnings': warnings,
        'seo_errors': seo_errors,
        'seo_warnings': list(warnings),
        'accessibility_errors': accessibility_errors,
        'accessibility_review_notes': accessibility_review_notes,
    }


def run_checks(out_dir, site_url=None, min_words_by_path=None):
    """Return the stable legacy (errors, warnings) validator tuple."""
    result = run_checks_detailed(out_dir, site_url, min_words_by_path)
    return result['errors'], result['warnings']


# --------------------------------------------------------------------------- --prelaunch

# `site.json` key -> the canonical example value shipped by the starter project. Tests keep this table aligned
# with the template; classification and release effects are defined by `prelaunch_severity()`.
SAMPLE_VALUES = {
    'site_url': 'https://YOUR-DOMAIN.com',
    'site_name': 'Your Business',
    'site_description': 'One sentence about what the site is and who it is for.',
    'contact_email': 'hello@example.com',
    'phone_e164': '+15550100',
    'city': 'Your City',
    'region': 'Your Region',
    'country_code': 'XX',
    'legal_name': 'Your legal name',
    'legal_tax_id': 'Your registration number',
    'legal_address': 'Your registered address',
    'legal_jurisdiction': 'Your jurisdiction',
}
_NOT_VISIBLE = re.compile(r'<!--.*?-->|<script\b.*?</script>|<style\b.*?</style>', re.DOTALL | re.IGNORECASE)
_PENDING_TEXT = re.compile(r'\bTODO\b|\[CONFIRM')
# In Spanish "TODO" is also an ordinary word ("TODO INCLUIDO"): there it counts only written as a note.
_PENDING_TEXT_ES = re.compile(r'(?<=\[)TODO\b|\bTODO(?=\s*[:(])|\[CONFIRM')
_HTML_LANG = re.compile(r'<html\b[^>]*\blang="([^"]*)"', re.IGNORECASE)


def pending_notes(text, lang):
    """The notes to the author left in a visible text: `TODO` and `[CONFIRM`."""
    spanish = (lang or '').lower().split('-')[0] == 'es'
    return (_PENDING_TEXT_ES if spanish else _PENDING_TEXT).findall(text)


def _main_entity_type(root):
    """Return the Schema.org type of the project's main entity, if it can be read."""
    try:
        nodes = json.loads(read_text(Path(root) / 'src' / 'data' / 'entity.json'))
    except (OSError, ValueError):
        return ''
    if not isinstance(nodes, list):
        return ''
    for node in nodes:
        if isinstance(node, dict) and str(node.get('@id', '')).endswith('/#business'):
            value = node.get('@type', '')
            return value[0] if isinstance(value, list) and value else str(value)
    return ''


def _prelaunch_mode(config, url_given):
    """The publication gate of a starter project: no domain yet, or a domain but still noindex."""
    if config.get('project_mode', 'production') != 'starter':
        return []
    if not (config.get('site_url') or url_given):
        return [('src/data/site.json',
                 'the public domain is not configured; local preview uses the reserved .invalid origin',
                 'set the real HTTPS site_url and switch project_mode to "production" before deployment')]
    return [('src/data/site.json',
             'project_mode is still "starter"; public pages remain noindex',
             'after confirming the domain and release content, switch project_mode to "production"')]


def _prelaunch_identity(config, url_given):
    """These define the public identity and cannot be published as starter values."""
    found = []
    for key in ('site_url', 'site_name', 'site_description'):
        if key == 'site_url' and url_given:
            continue
        sample = SAMPLE_VALUES[key]
        value = config.get(key)
        if value == sample:
            found.append(('src/data/site.json', f'"{key}" still has the example value "{sample}"',
                          f'write the real value of "{key}"'))
        elif (key == 'site_name' or (key == 'site_description' and key in config)) and not str(value or '').strip():
            found.append(('src/data/site.json', f'"{key}" is missing or empty',
                          f'provide a real value for "{key}"'))
    return found


def _prelaunch_contact(root, config):
    """A configured channel must be real. Blank optional channels are fine; sample values are not."""
    contact_keys = [key for key in ('contact_email', 'phone_e164') if config.get(key) == SAMPLE_VALUES[key]]
    has_contact = any(str(config.get(key) or '').strip() and config.get(key) != SAMPLE_VALUES.get(key)
                      for key in ('contact_email', 'phone_e164', 'whatsapp_e164'))
    if contact_keys:
        labels = ' and '.join(f'"{key}"' for key in contact_keys)
        return [('src/data/site.json', f'{labels} still contain example contact values',
                 'replace each published sample contact with a real value, or leave that channel empty')]
    if str(config.get('phone_e164') or '').strip() and 'whatsapp_e164' not in config:
        # Before 2.0.0 the phone also published WhatsApp; now each channel has its own key.
        return [('src/data/site.json', '"phone_e164" no longer publishes a WhatsApp button; the site shows only the phone',
                 'if the number has WhatsApp, add "whatsapp_e164" with it; if not, add "whatsapp_e164": "" to confirm')]
    if not has_contact and _main_entity_type(root) not in ('SoftwareApplication', 'SoftwareSourceCode'):
        return [('src/data/site.json',
                 "no real email or phone is configured; confirm that the project's primary conversion route is real and available",
                 "confirm the applicable conversion route (for example an existing booking, demo, repository, registration or external order page); add a contact method only when it is part of the project's goal")]
    return []


# Domains that can never be a real site or mailbox (RFC 2606 and RFC 6761): a value on one of them is test data.
RESERVED_DOMAINS = ('example.com', 'example.org', 'example.net')
RESERVED_TLDS = ('example', 'test', 'invalid', 'localhost')


def is_reserved_host(host):
    host = str(host or '').lower().rstrip('.')
    return bool(host) and (host.rsplit('.', 1)[-1] in RESERVED_TLDS
                           or any(host == d or host.endswith('.' + d) for d in RESERVED_DOMAINS))


def _prelaunch_phone_prefix(config):
    """The links always put a `+` before the digits, so a number without its country code calls another country."""
    keys = [key for key in ('phone_e164', 'whatsapp_e164')
            if re.search(r'\d', str(config.get(key) or '')) and '+' not in str(config[key])
            and not str(config[key]).strip().startswith('https://')]
    if not keys:
        return []
    labels = ' and '.join(f'"{key}" ({config[key]})' for key in keys)
    return [('src/data/site.json', f'phone number without "+" and country code: {labels}',
             'write it in international format, for example "+34600111222"; if the country code is there, add only the "+"')]


def _prelaunch_reserved(config, site_url_override=None):
    """`site_url` and `contact_email` on a reserved domain: test data that would ship as the real address. The
    starter's own sample values have their own findings; an empty site_url (the preview origin) is not checked."""
    found = []
    url = site_url_override or os.environ.get('SITE_URL') or str(config.get('site_url') or '')
    if url and url != SAMPLE_VALUES['site_url'] and is_reserved_host(urlsplit(url.strip()).hostname):
        found.append(('src/data/site.json', f'"site_url" is on a reserved test domain ({url}), which can never be '
                      'the real address of the site', 'write the real domain in site_url (or SITE_URL)'))
    email = str(config.get('contact_email') or '').strip()
    if email and email != SAMPLE_VALUES['contact_email'] and is_reserved_host(email.rpartition('@')[2]):
        found.append(('src/data/site.json', f'"contact_email" is on a reserved test domain ({email}), so no '
                      'message can reach it', "write the owner's real email, or leave contact_email empty"))
    return found


def _prelaunch_site_json(root, url_given, site_url_override=None):
    """Return source-level findings, grouping fields that belong to one business decision."""
    config = load_site_config(root)
    found = _prelaunch_mode(config, url_given) + _prelaunch_identity(config, url_given) + _prelaunch_contact(root, config)
    found += _prelaunch_phone_prefix(config) + _prelaunch_reserved(config, site_url_override)
    # Location is conditional: only the business owner can determine whether a physical location applies.
    location_keys = [key for key in ('city', 'region', 'country_code') if config.get(key) == SAMPLE_VALUES[key]]
    if location_keys:
        labels = ', '.join(f'"{key}"' for key in location_keys)
        found.append(('src/data/site.json', f'location field(s) {labels} still contain example values',
                      'confirm whether the business has a public location; complete applicable fields or remove unused values'))

    # Legal identity depends on the legal form, jurisdiction and activity; never invent it to silence the audit.
    legal_keys = [key for key in ('legal_name', 'legal_tax_id', 'legal_address', 'legal_jurisdiction')
                  if config.get(key) == SAMPLE_VALUES[key]]
    if legal_keys:
        labels = ', '.join(f'"{key}"' for key in legal_keys)
        found.append(('src/data/site.json', f'legal field(s) {labels} still contain example values',
                      'confirm which legal details apply and complete them; do not invent or publish sample legal data'))
    return found


def _prelaunch_entity_name(out):
    """The main entity of the published JSON-LD must have a name: a Person or a business without one is not
    shown by search engines. Read from the built home page, whatever template wrote entity.json."""
    home = Path(out) / 'index.html' if out is not None else None
    if home is None or not home.is_file():
        return []
    for data, error in parse_page(home).ld_docs:
        if error is not None:
            continue
        for node in walk_nodes(data):
            # A reference ({"@id": ...} in `publisher`, `about`) is not the node itself.
            if ('@type' in node and str(node.get('@id', '')).endswith('/#business')
                    and not str(node.get('name') or '').strip()):
                return [('src/data/entity.json', 'the main entity (#business) has no "name" in the published JSON-LD',
                         'write the real name of the business or person in entity.json (or legal_name in site.json)')]
    return []


def _prelaunch_thin(root, config, out):
    """In `starter` every page carries noindex, so the validator's thin-content warning (indexable pages only)
    would appear only in production. List here, as a content task, each page that production will index and
    that has fewer than MIN_WORDS_INDEXABLE words in <main>, so a one-page site learns it during the preview."""
    if config.get('project_mode') != 'starter' or out is None or not Path(out).is_dir():
        return []
    found = []
    pages_root = Path(root) / 'src' / 'pages'
    for page in sorted(pages_root.rglob('*.html')):
        rel = page.relative_to(pages_root)
        front = legal_review._front_matter(read_text(page))
        if rel.name == '404.html' or not legal_review._is_published(front) or 'noindex' in front.get('robots', ''):
            continue
        built = Path(out) / rel
        if not built.is_file():
            continue
        words = len(norm(' '.join(parse_page(built).main_text)).split())
        minimum = min_words_for(rel.as_posix(), config.get('min_words_by_path'))
        if words < minimum:
            found.append((page.relative_to(root).as_posix(),
                          f'thin content: {words} words in <main> (< {minimum}); production will index '
                          'this page and the validator will warn',
                          'add useful, confirmed content, or set robots: noindex in its front matter'))
    return found


# A photograph nobody has replaced yet: the social image used as a picture, or the alt text of a catalogue stand-in.
_STAND_IN = re.compile(r'<img\b(?=[^<>]*(?:\bsrc="/images/og-image\.jpg"|\balt="(?:Stand-in image|Imagen provisional)))[^<>]*>')
_SAMPLE_PHONE = re.compile(r'\b900 000 000\b')
# A dish of the menu at the sample price. Only a dish: anywhere else "0,00 €" can be a real fee or an explanation.
_SAMPLE_DISH = re.compile(r'<(\w+)\b[^<>]*\bclass="(?:[^"]*\s)?ho-dish[\s"][^<>]*>(?:(?!</\1>).)*?'
                          r'(?<![\d.,])0,00(?:\s|&nbsp;)?(?:€|&euro;)', re.DOTALL)
# What another finding reports already (data-sample on the dish or on its price), and comments.
_MARKED_DISH = re.compile(r'<!--.*?-->|<li\b[^<>]*\sdata-sample\b.*?</li>|<[a-z][^<>]*\sdata-sample\b[^<>]*>[^<]*',
                          re.DOTALL)


def _sample_names(source):
    """' (for example "900 000 000", "Days and times")': what the marked samples say, so the author knows what to ask."""
    texts = []
    for text in re.findall(r'<[a-z][^<>]*\sdata-sample\b[^<>]*>([^<]+)', source):
        text = ' '.join(html.unescape(text).split())
        if text and text not in texts:
            texts.append(text)
    more = f' and {len(texts) - 5} more' if len(texts) > 5 else ''
    return ': ' + ', '.join(f'"{text}"' for text in texts[:5]) + more if texts else ''


def _prelaunch_pages(root, out=None):
    """Find sample-copy pages and distinguish public pages from source-only references.

    If the built output is available, a source page absent from it is optional. If publication status
    cannot be checked, fail closed and keep the sample page blocking until a build is available.
    """
    found = []
    root = Path(root)
    pages_root = root / 'src' / 'pages'
    output_ready = out is not None and Path(out).is_dir()
    for page in sorted(pages_root.rglob('*.html')):
        source = read_text(page)
        sample_facts = len(re.findall(r'<[a-z][^<>]*\sdata-sample\b', source))
        stand_ins = len(_STAND_IN.findall(source))
        phone = _SAMPLE_PHONE.search(re.sub(r'<[a-z][^<>]*\sdata-sample\b[^<>]*>[^<]*', '', source))
        dishes = len(_SAMPLE_DISH.findall(_MARKED_DISH.sub('', source)))
        if not ('<!-- SAMPLE COPY' in source or sample_facts or stand_ins or phone or dishes):
            continue
        rel = str(page.relative_to(root))
        output_rel = page.relative_to(pages_root)
        public_page = output_ready and (Path(out) / output_rel).is_file()
        if output_ready and not public_page:
            found.append((rel, 'the page still contains sample copy but is excluded from the built output',
                          'keep it in source as a reusable reference or remove it when no longer needed'))
            continue
        if sample_facts:
            found.append((rel, f'{sample_facts} element(s) still marked data-sample: their value is a sample, not a fact'
                               + _sample_names(source),
                          'write the confirmed fact and delete the attribute, or take the element out'))
        if stand_ins:
            found.append((rel, f'{stand_ins} stand-in photograph(s): the social image, or an alt text that says it is '
                               'provisional, shown as a picture of the business',
                          'put a real photograph with its own alt text and dimensions, or take the picture out'))
        if phone:
            found.append((rel, 'the page shows the sample phone 900 000 000 as if it were real',
                          'write the owner\'s number with a tel: link, or take the element out'))
        if dishes:
            found.append((rel, f'{dishes} dish(es) at the sample price "0,00 €" shown as if it were real',
                          'write the confirmed price, or take the dish out'))
        if '<!-- SAMPLE COPY' in source:
            found.append((rel, 'the page still contains the <!-- SAMPLE COPY --> comment and is included in the built output',
                          'replace the sample text with real content and delete the comment, or exclude the page from publication'))
    return found


# What the build reads from the front matter of a page, and legal_page and legal_review of the legal pages.
FRONT_MATTER_KEYS = ('title', 'description', 'publish', 'updated', 'robots', 'canonical', 'active', 'legal_page',
                     'legal_review')
_UNKNOWN_KEY = 'unknown front matter key:'


def _prelaunch_front_matter(root, out):
    """Keys of public pages that look like a misspelt one, such as `publsh: false`, which publishes a draft. A key of
    the owner's own is legitimate: only a near miss of a key the page does not have counts, and for `publish` only
    with the value `false` (`published: 2026-01-01` is a date, not a switch, and `true` changes nothing)."""
    pages_root = Path(root) / 'src' / 'pages'
    found = []
    for page in sorted(pages_root.rglob('*.html')):
        if not (Path(out) / page.relative_to(pages_root)).is_file():
            continue
        front = legal_review._front_matter(read_text(page))
        missing = [key for key in FRONT_MATTER_KEYS if key not in front]
        for key, value in front.items():
            near = [] if key in FRONT_MATTER_KEYS else difflib.get_close_matches(key.lower(), missing, n=1, cutoff=0.8)
            if near and (near[0] != 'publish' or value.lower() == 'false'):
                found.append((str(page.relative_to(root)),
                              f'{_UNKNOWN_KEY} "{key}" is ignored, so the page is built as if the line were not there'
                              + (' and is public' if near[0] == 'publish' else ''),
                              f'write "{near[0]}" if that is what you meant, or rename the key'))
    return found


def _prelaunch_opening_week(root, config, out):
    """The days that `{{opening_week}}` shows as closed on a public page although nobody has said so."""
    if config.get('opening_hours_closed') is True:
        return []
    pages_root, days = Path(root) / 'src' / 'pages', None
    found = []
    for page in sorted(pages_root.rglob('*.html')):
        if '{{opening_week}}' not in read_text(page) or not (Path(out) / page.relative_to(pages_root)).is_file():
            continue
        if days is None:
            days = business.closed_days(business.read_opening_hours(config))
        if days:
            names = ', '.join(business.DAY_NAMES['en'][day] for day in days)
            found.append((str(page.relative_to(root)),
                          f'the day sign shows as closed the days without opening hours ({names}), and nobody has confirmed it',
                          'add their hours to opening_hours in src/data/site.json, or set "opening_hours_closed": true'))
    return found


def _publishes_country(path, sample):
    """Whether the JSON-LD of a built page has `sample` as its `addressCountry` (a code or a Country with a name)."""
    for data, error in parse_page(path).ld_docs:
        if error is not None:
            continue
        for node in walk_nodes(data):
            country = node.get('addressCountry')
            if sample in (country, _get(country, 'name')):
                return True
    return False


def _sample_keys_in(path, text):
    """The `site.json` keys whose example value is in one built file.

    The example country, "XX", is also ordinary text ("siglo XX", "talla XXL"): only `addressCountry` counts.
    """
    keys = [key for key, sample in SAMPLE_VALUES.items() if key != 'country_code' and sample in text]
    if path.suffix == '.html' and _publishes_country(path, SAMPLE_VALUES['country_code']):
        keys.append('country_code')
    return keys


def _prelaunch_output(out):
    found = []
    where = {}  # one source key -> every generated file still containing its canonical example value
    for path in sorted(p for p in out.rglob('*') if p.is_file() and p.suffix in ('.html', '.txt', '.xml')):
        text = read_text(path)
        rel = str(path.relative_to(out))
        for key in _sample_keys_in(path, text):
            where.setdefault((key, SAMPLE_VALUES[key]), []).append(rel)
        if path.suffix == '.html':
            visible = re.sub(r'<[^>]+>', ' ', _NOT_VISIBLE.sub(' ', text))
            lang = _HTML_LANG.search(text)
            for match in sorted(set(pending_notes(visible, lang.group(1) if lang else ''))):
                where.setdefault(('visible:' + match, match), []).append(rel)
    for (key, sample), files in where.items():
        more = f' and {len(files) - 3} more' if len(files) > 3 else ''
        locations = f'in {", ".join(files[:3])}{more}'
        if key == 'site_url':
            message = f'the output contains "YOUR-DOMAIN" ({locations})'
        elif key == 'site_name':
            message = f'the output contains "Your Business" ({locations})'
        elif key.startswith('visible:'):
            message = f'the visible text contains "{sample}" ({locations})'
        else:
            message = f'the output contains the example value for "{key}" ({locations})'
        action = 'fix the source value in src/ and rebuild'
        found.append((str(out.name) + '/', message, action, key))
    return found


FAVICON_SIZES = {16, 32, 48}
TOUCH_ICON_SIZE = (180, 180)


def _ico_sizes(data):
    """The square sizes in an ICO file's directory, or None if it is not an ICO."""
    if len(data) < 6 or data[:4] != b'\x00\x00\x01\x00':
        return None
    count = int.from_bytes(data[4:6], 'little')
    sizes = set()
    for index in range(count):
        entry = data[6 + 16 * index: 22 + 16 * index]
        if len(entry) < 16:
            return None
        width, height = entry[0] or 256, entry[1] or 256
        if width == height:
            sizes.add(width)
    return sizes


def _png_size(data):
    if len(data) < 24 or data[:8] != b'\x89PNG\r\n\x1a\n' or data[12:16] != b'IHDR':
        return None
    return int.from_bytes(data[16:20], 'big'), int.from_bytes(data[20:24], 'big')


def _prelaunch_brand(root):
    """Brand files of the wrong size, and a provisional logo still in place. Conditional: they do not break the
    site, but each one shows in a browser tab, a phone's home screen or the header."""
    images = Path(root) / 'src' / 'static'
    found = []
    favicon = images / 'favicon.ico'
    if favicon.is_file():
        sizes = _ico_sizes(favicon.read_bytes())
        missing = sorted(FAVICON_SIZES - (sizes or set()))
        if sizes is None or missing:
            found.append(('src/static/favicon.ico', 'brand file size: the favicon should hold 16, 32 and 48 px images'
                          + (f' (missing {", ".join(map(str, missing))})' if sizes is not None else ' (not an ICO file)'),
                          'make a multi-size ICO from the logo (see "Starter brand asset contract" in DOCUMENTATION.md)'))
    touch = images / 'images' / 'apple-touch-icon.png'
    if touch.is_file():
        size = _png_size(touch.read_bytes())
        if size != TOUCH_ICON_SIZE:
            shown = f'{size[0]}x{size[1]}' if size else 'not a PNG'
            found.append(('src/static/images/apple-touch-icon.png',
                          f'brand file size: the touch icon is {shown}, not 180x180',
                          'save a 180x180 PNG of the logo on a solid background'))
    logo = images / 'images' / 'logo.svg'
    if logo.is_file() and 'legible:provisional-logo' in read_text(logo):
        found.append(('src/static/images/logo.svg', 'is a provisional logo made by design.py logo',
                      "replace it with the owner's own logo, or confirm with the owner that this wordmark is the logo"))
    return found


BASE_FINGERPRINTS = Path(__file__).resolve().parent / 'resources' / 'base' / 'fingerprints.json'


def load_base_fingerprints(path=BASE_FINGERPRINTS):
    """The text and brand files of the shipped Legible website (see resources/base/fingerprints.json)."""
    data = json.loads(read_text(path))
    return list(data['phrases']) + list(data.get('legacy_phrases', [])), dict(data['brand_files'])


def _prelaunch_base_residue(root, config, out):
    """What a site adapted from the shipped base still publishes of the Legible website.

    Text is found by whole sentences and titles of the base, never by the word "legible" alone (an ordinary
    word in Spanish and English copy). Brand files are found by their exact bytes. The Legible website itself
    (site_name "Legible") is the base, so it has nothing to report."""
    if str(config.get('site_name', '')).strip() == 'Legible':
        return []
    root = Path(root)
    try:
        phrases, brand_files = load_base_fingerprints()
    except (OSError, ValueError, KeyError):
        return []
    found = []
    for rel, digest in sorted(brand_files.items()):
        path = root / rel
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            found.append((rel, 'is still the file shipped with the Legible website (base residue)',
                          "replace it with the owner's own brand file of the same name and size"))
    if out is not None and Path(out).is_dir():
        for path in sorted(p for p in Path(out).rglob('*') if p.is_file() and p.suffix in ('.html', '.txt', '.xml')):
            text = read_text(path)
            hits = [phrase for phrase in phrases if phrase in text]
            if hits:
                shown = '; '.join(f'"{hit}"' for hit in hits[:2]) + (f' and {len(hits) - 2} more' if len(hits) > 2 else '')
                found.append((f'{Path(out).name}/{path.relative_to(out)}',
                              f'contains text of the Legible website (base residue): {shown}',
                              "rewrite or remove it in src/ (page, llms.txt or entity.json) and rebuild"))
    return found


def _prelaunch_page_load(root, out, site_url_override=None):
    """Heavy images, scripts and external hosts of the built site. A missing or wrong site_url is another finding's
    job: here it only means that no host is the site's own."""
    config, site_url = {}, ''
    try:
        config = load_site_config(root)
        site_url = resolve_site_url(config, site_url_override)
    except BuildError:
        pass
    return page_load.findings(root, out, site_url, config)


_WORKERS_DEV_OFF = 'workers_dev = false turns off the address of the site: '


def _prelaunch_workers_dev(root, site_url_override=None):
    """A site whose address is its *.workers.dev one, with that address turned off in wrangler.toml."""
    path = Path(root) / 'wrangler.toml'
    if not path.is_file():
        return []
    top_level = re.split(r'(?m)^[ \t]*\[', read_text(path), maxsplit=1)[0]  # the key of the default environment
    if not re.search(r'(?m)^[ \t]*workers_dev[ \t]*=[ \t]*false\b', top_level):
        return []
    try:
        host = urlsplit(resolve_site_url(load_site_config(root), site_url_override)).hostname or ''
    except (BuildError, ValueError):
        return []  # a missing or wrong site_url is another finding's job
    if not host.endswith('.workers.dev'):
        return []
    return [('wrangler.toml', f'{_WORKERS_DEV_OFF}{host} will not answer once deployed on Cloudflare',
             'set workers_dev = true, or connect a domain of your own in Cloudflare and use it as site_url')]


def _prelaunch_stylesheet(root):
    """What the contrast audit cannot see in the source stylesheet. A missing one already stops the build."""
    css_file = Path(root) / 'src' / 'css' / 'site.css'
    return accessibility.stylesheet_findings(read_text(css_file)) if css_file.is_file() else []


def prelaunch_severity(finding):
    """Classify a finding without changing the stable public (file, message, action) tuple shape."""
    file, message, _action = finding
    if 'excluded from the built output' in message:
        return 'optional'
    if message.startswith(('thin content:', _UNKNOWN_KEY, _WORKERS_DEV_OFF)):
        return 'conditional'
    if message.startswith((*page_load.PREFIXES, *accessibility.PREFIXES)):
        return 'conditional'
    if message.startswith('brand file size:') or 'is a provisional logo made by design.py logo' in message:
        return 'conditional'
    if file == 'src/data/site.json' and ('no real email or phone is configured' in message
                                         or 'no longer publishes a WhatsApp button' in message
                                         or message.startswith('phone number without "+"')):
        return 'conditional'
    if file == 'src/data/site.json' and ('location field(s)' in message or 'legal field(s)' in message):
        # A sample value that is rendered in the public output is fictitious public content, not merely a
        # question of applicability. It must be removed before publication.
        return 'blocking' if 'generated occurrences:' in message else 'conditional'
    return 'blocking'


# Backwards-compatible alias; new orchestrators should use the public name.
_prelaunch_severity = prelaunch_severity


# Which source-level finding a generated occurrence of a sample value belongs to: the marker key, and the text
# that identifies its finding about src/data/site.json.
_SOURCE_FINDING_MARKS = {
    'site_url': '"site_url"', 'site_name': '"site_name"', 'site_description': '"site_description"',
    'contact_email': 'contact', 'phone_e164': 'contact',
    'city': 'location field(s)', 'region': 'location field(s)', 'country_code': 'location field(s)',
    'legal_name': 'legal field(s)', 'legal_tax_id': 'legal field(s)', 'legal_address': 'legal field(s)',
    'legal_jurisdiction': 'legal field(s)',
}


def _source_finding_index(found, key):
    """Index of the last site.json finding that a generated occurrence of `key` belongs to, or None."""
    mark = _SOURCE_FINDING_MARKS.get(key)
    source = None
    for index, (file, finding, _action) in enumerate(found):
        if mark is not None and file == 'src/data/site.json' and mark in finding:
            source = index
    return source


def _incomplete_output_finding(out):
    """A finding when `out` is not a complete built site, otherwise None."""
    if not out.is_dir():
        message = 'the built folder does not exist, so generated output could not be audited'
    elif not (out / 'index.html').is_file():
        message = 'the built folder does not contain index.html, so it is not a complete site output'
    else:
        return None
    return (str(out), message, 'run python3 legible/check_site.py --readiness to rebuild and recheck')


def prelaunch_findings(root, out, site_url_override=None):
    """Return unique `(file, finding, action)` items for the prepublication audit.

    Repeated occurrences of a source placeholder in generated pages are attached to the source finding rather
    than counted as separate problems. A URL supplied by `--site-url` or `SITE_URL` replaces site.json's URL.
    """
    root, out = Path(root), Path(out)
    url_given = bool(site_url_override or os.environ.get('SITE_URL'))
    found = _prelaunch_site_json(root, url_given, site_url_override) + _prelaunch_pages(root, out) + _prelaunch_brand(root)
    found += _prelaunch_stylesheet(root) + _prelaunch_workers_dev(root, site_url_override)
    incomplete = _incomplete_output_finding(out)
    if incomplete:
        found.append(incomplete)
        return found + _prelaunch_base_residue(root, load_site_config(root), None)
    found += _prelaunch_base_residue(root, load_site_config(root), out)
    found += _prelaunch_thin(root, load_site_config(root), out)
    found += _prelaunch_front_matter(root, out)
    found += _prelaunch_opening_week(root, load_site_config(root), out)
    found += _prelaunch_entity_name(out)
    found += _prelaunch_page_load(root, out, site_url_override)

    # Generated occurrences are evidence for their source-level task, not additional tasks.
    for output_file, message, action, key in _prelaunch_output(out):
        source = _source_finding_index(found, key)
        if source is None:
            found.append((output_file, message, action))
        else:
            file, finding, source_action = found[source]
            found[source] = (file, finding + '; generated occurrences: ' + message, source_action)
    return found


def prelaunch_summary(findings):
    """Summarise publication readiness; conditional review never behaves as a blocking exit gate."""
    groups = {'blocking': [], 'conditional': [], 'optional': []}
    for finding in findings:
        groups[prelaunch_severity(finding)].append(finding)
    if groups['blocking']:
        status = 'NOT READY'
    elif groups['conditional']:
        status = 'READY WITH REVIEW'
    else:
        status = 'READY'
    return {'status': status, 'groups': groups,
            'counts': {name: len(items) for name, items in groups.items()}}


def print_prelaunch_report(findings):
    summary = prelaunch_summary(findings)
    report = Report()
    report.title(REPORT_BANNER)
    report.section('PREPUBLICATION AUDIT')
    report.row('Tasks', f'{summary["counts"]["blocking"]} blocking, {summary["counts"]["conditional"]} conditional, '
                        f'{summary["counts"]["optional"]} optional ({len(findings)} in total)')
    if findings:
        report.row('Counting', 'Each task is one thing to change in the source, even if it shows on several pages.')
    if summary['status'] == 'NOT READY':
        report.row('Next step', 'Resolve the blocking tasks, rebuild, and run the audit again.')
    elif summary['status'] == 'READY WITH REVIEW':
        report.row('Next step', 'No publication blockers remain. Conditional items need an owner decision; they do not fail this audit.')
    elif summary['counts']['optional']:
        report.row('Next step', 'None. The optional reference content stays outside the published output.')
    else:
        report.row('Next step', 'None. No tasks remain.')
    labels = (('blocking', KO, 'BLOCKING — must fix before publication'),
              ('conditional', WARN, 'CONDITIONAL — confirm applicability or conversion route'),
              ('optional', '', 'OPTIONAL — reusable source content excluded from publication'))
    for severity, status, label in labels:
        items = summary['groups'][severity]
        if items:
            report.section(f'{label} ({len(items)})')
            report.tasks(items, status)

    report.result(f'PREPUBLICATION AUDIT: {summary["status"]}',
                  {'READY': OK, 'READY WITH REVIEW': WARN}.get(summary['status'], KO))


def print_check_report(success, errors, warnings, n_pages, check_time, git_branch, git_commit, out_dir, strict):
    report = Report()
    report.title(REPORT_BANNER)
    report.section('CHECK REPORT')
    report.row('Status', 'PASSED' if success else 'FAILED', OK if success else KO)
    report.row('Branch', git_branch)
    report.row('Commit', git_commit)
    report.row('Check time', check_time)
    report.row('Pages checked', str(n_pages))
    report.row('Output folder', str(out_dir))
    report.row('Strict mode', 'on' if strict else 'off')
    report.findings(errors, warnings, strict)
    report.result(('CHECK PASSED' + (f', {len(warnings)} warning(s)' if warnings else ', no issues')) if success
                  else 'CHECK FAILED, fix the issues above', KO if not success else WARN if warnings else OK)


def _argument_parser():
    ap = argparse.ArgumentParser(description='Validate a compiled site or build a unified readiness report.')
    ap.add_argument('--dir', default=None, help='compiled folder (default: dist/ in the project)')
    ap.add_argument('--site-url', default=None, help='public https URL (default: SITE_URL or site_url in site.json)')
    ap.add_argument('--strict', action='store_true', help='warnings also fail')
    ap.add_argument('--prelaunch', action='store_true',
                    help='run the prepublication audit (NOT READY exits 1; READY WITH REVIEW and READY exit 0)')
    ap.add_argument('--legal-review', action='store_true',
                    help='inventory legal-page status and source-code indicators for external services; not a compliance verdict')
    ap.add_argument('--design-review', action='store_true',
                    help='notes on how close the layout is to the generic look (header, hero, runs of one shape); never fails')
    ap.add_argument('--readiness', action='store_true',
                    help='build the current source and combine build, technical, SEO, accessibility, publication and legal checks')
    ap.add_argument('--show-build-report', action='store_true',
                    help='print the report from the actual source build before the readiness summary')
    ap.add_argument('--format', choices=('text', 'json'), default='text',
                    help='readiness report format (default: text; only used with --readiness)')
    ap.add_argument('--minify', dest='minify', action='store_true', default=None,
                    help='minify generated CSS during --readiness build')
    ap.add_argument('--no-minify', dest='minify', action='store_false', default=None,
                    help='do not minify generated CSS during --readiness build')
    ap.add_argument('--env-defaults', action='store_true',
                    help='without --minify, --no-minify or --strict, take CSS_MINIFY and CHECK_STRICT (both on unless '
                         'FALSE), as build.sh does; only used with --readiness')
    ap.add_argument('--allow-not-ready', action='store_true',
                    help='return success for local development when only publication tasks block readiness; technical failures still fail')
    return ap


def _switch(name, given, env_defaults):
    """`(value, source)` of an on/off setting: the option of the command line, then the variable, then the default."""
    if given is not None:
        return given, 'command line'
    if env_defaults:
        return env_enabled(name), 'environment' if os.environ.get(name, '').strip() else 'default'
    return False, 'default'


def _run_readiness(args):
    """`--readiness`: one build and every check, as text or JSON."""
    if args.prelaunch or args.legal_review or args.design_review:
        return fail(BuildError('--readiness cannot be combined with --prelaunch, --legal-review or --design-review', label=''))
    if args.show_build_report and args.format == 'json':
        return fail(BuildError('--show-build-report requires the text report format', label=''))
    try:
        import readiness
        minify = _switch('CSS_MINIFY', args.minify, args.env_defaults)
        strict = _switch('CHECK_STRICT', args.strict or None, args.env_defaults)
        report = readiness.create_readiness_report(
            REPO, out_dir=args.dir, site_url_override=args.site_url,
            strict=strict[0], minify=minify[0],
            switches={'CSS_MINIFY': minify, 'CHECK_STRICT': strict},
        )
        exit_code = readiness.readiness_exit_code(report, allow_not_ready=args.allow_not_ready)
        readiness.print_readiness_report(
            report, args.format, exit_code=exit_code, allow_not_ready=args.allow_not_ready,
            include_build_report=args.show_build_report)
        return exit_code
    except (BuildError, OSError, ValueError, RuntimeError) as exc:
        return fail(exc)


def _run_legal_review():
    try:
        _inventory, report = legal_review.legal_review_report(REPO)
        print(report, end='')
        return 0
    except (OSError, ValueError) as exc:
        return fail(exc)


def _run_design_review():
    try:
        layout = layouts.site_layout(REPO)
        print(layouts.format_design_review(layout, layouts.design_review(layout)), end='')
        return 0
    except (OSError, ValueError) as exc:
        return fail(exc)


def _print_visual_review_notes(out):
    """Non-blocking review notes about the generated stylesheet (the blocking errors come from run_checks)."""
    css_file = out / 'css' / 'site.css'
    if not css_file.is_file():
        return
    try:
        visual_review = accessibility.audit_stylesheet(read_text(css_file), source='css/site.css')
        review_text = accessibility.format_review_notes(visual_review, source='css/site.css')
        if review_text:
            print(review_text)
    except (OSError, UnicodeError):
        pass  # The blocking error is already included by run_checks().


def _run_validation(args, site_url, min_words_by_path=None):
    """The default mode: validate the compiled folder and print the report."""
    out = Path(args.dir)
    errors, warnings = run_checks(out, site_url, min_words_by_path)
    _print_visual_review_notes(out)
    n_pages = len(list(out.rglob('*.html'))) if out.is_dir() else 0
    success = len(errors) == 0 and (not args.strict or len(warnings) == 0)
    check_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    git_branch, git_commit = get_git_info(REPO)

    print_check_report(success, errors, warnings, n_pages, check_time, git_branch, git_commit, out, args.strict)
    return 0 if success else 1


def main(argv=None):
    tolerant_console()
    args = _argument_parser().parse_args(argv)
    if args.dir is None:  # resolved at call time, so a caller that points REPO elsewhere never writes the real dist/
        args.dir = str(REPO / 'dist')
    if args.readiness:
        return _run_readiness(args)
    if args.format != 'text' or args.minify is not None or args.allow_not_ready or args.show_build_report \
            or args.env_defaults:
        return fail(BuildError('--format, --minify, --no-minify, --env-defaults, --show-build-report and --allow-not-ready are only available together with --readiness', label=''))
    if args.legal_review:
        return _run_legal_review()
    if args.design_review:
        return _run_design_review()
    try:
        config = load_site_config(REPO)
        site_url = resolve_site_url(config, args.site_url)
    except BuildError as exc:
        return fail(exc)
    if args.prelaunch:
        try:
            findings = prelaunch_findings(REPO, Path(args.dir), args.site_url)
        except UnicodeDecodeError as exc:
            return fail(BuildError(str(exc), label=''))
        print_prelaunch_report(findings)
        return 1 if prelaunch_summary(findings)['status'] == 'NOT READY' else 0
    return _run_validation(args, site_url, config.get('min_words_by_path'))


if __name__ == '__main__':
    sys.exit(main())
