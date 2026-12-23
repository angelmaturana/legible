"""Fixtures for the engine tests: a minimal project in a temporary folder, and the frozen starter website.

No test reads the project's own `src/`. That folder ships with the Legible website, but `legible start` replaces
it with the owner's site, and the engine tests must keep passing on any site. The tests that need a complete,
realistic site (smoke, adaptation, CSS, themes and compositions) copy `STARTER_SRC` instead: a frozen copy of the
Legible website that `src/` ships with. `test_starter_project.py` checks that the two stay identical while `src/`
still holds that website, and stops checking once a real site has replaced it.
"""
import json
import os
import struct
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
# The Legible website as `src/` ships it, frozen for the tests. Refresh it after editing that website.
STARTER_SRC = Path(__file__).resolve().parent / 'starter-src'


def copy_starter(dest, engine=False):
    """Copy the frozen starter website to `<dest>/src` (and, with `engine`, legible/ to `<dest>/legible`, for the
    tests that run the scripts as commands). Returns `dest`."""
    import shutil
    dest = Path(dest)
    ignore = shutil.ignore_patterns('__pycache__', '*.pyc', 'dist', '.dev-dist')
    shutil.copytree(STARTER_SRC, dest / 'src', ignore=ignore)
    if engine:
        shutil.copytree(REPO / 'legible', dest / 'legible', ignore=ignore)
    return dest


def src_is_the_shipped_base(root=REPO):
    """True while `<root>/src/` still holds the shipped Legible website (the same test as AGENTS.md uses to tell
    the base from an adapted site): `site_name` Legible, `project_mode` starter and an empty `site_url`."""
    try:
        config = json.loads((Path(root) / 'src' / 'data' / 'site.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    return (config.get('site_name') == 'Legible' and config.get('project_mode', 'production') == 'starter'
            and not str(config.get('site_url', '')).strip())

# The caller's PROJECT_MODE would override every fixture's project_mode: keep it out of the tests.
os.environ.pop('PROJECT_MODE', None)

# Small but complete, accessible palette for engine fixtures. Engine tests intentionally use a
# minimal site rather than the production template; it must still satisfy the engine's mandatory design contract.
FIXTURE_CSS = """:root {
  color-scheme: dark;
  --bg: #080D17;
  --bg-header: #060A11;
  --bg-alt: #0E1624;
  --surface-2: #111C2C;
  --text: #F8FAFC;
  --text-soft: #DBE4EF;
  --text-muted: #B6C4D6;
  --accent: #5BD6FF;
  --accent-hi: #A0EDFF;
  --accent-text: #00243A;
  --info-soft: #7CB5FF;
  --success: #5CE096;
  --warn: #FFBF69;
  --edge: #8C9DB1;
  --overlay-1: #FFFFFF08;
  --overlay-2: #FFFFFF0F;
  --whatsapp: #087A3B;
  --whatsapp-hover: #066B34;
  --whatsapp-icon: #FFFFFF;
}
body { margin: 0; color: var(--text); background: var(--bg); }
"""

SITE = {
    'site_url': 'https://fixture-site.dev',
    'site_name': 'Fixture Site',
    'language': 'en',
    'contact_email': 'hello@fixture-site.dev',
    'city': 'Fixture City',
    'region': 'Fixture Region',
    'nav': [
        {'label': 'Home', 'url': '/'},
        {'label': 'Company', 'url': '/company/', 'children': [{'label': 'Team', 'url': '/company/team/'}]},
        {'label': 'Talk to us', 'url': '/talk/', 'action': True},
    ],
    'legal_nav': [{'label': 'Legal notice', 'url': '/legal/'}],
}

ENTITY = [
    {
        '@type': 'Organization',
        '@id': '{{site_url}}/#business',
        'name': '{{site_name}}',
        'url': '{{site_url}}',
    },
]

# First Schema.org type of each class of local business the base supports. The tests use this list; they read no
# documentation.
MAIN_TYPES = ('Restaurant', 'Dentist', 'HairSalon', 'Plumber', 'AutoRepair', 'AccountingService', 'Store', 'Hotel',
              'ChildCare', 'DryCleaningOrLaundry')

LAYOUT = (
    '<!doctype html>\n<html lang="{{lang}}">\n<head>\n<meta charset="utf-8">\n'
    '<title>{{title}}</title>\n<meta name="description" content="{{description}}">\n'
    '<meta property="og:image:width" content="{{og_image_width}}">\n<meta property="og:image:height" content="{{og_image_height}}">\n'
    '<meta name="robots" content="{{robots}}">\n<meta property="og:locale" content="{{og_locale}}">\n{{canonical}}\n{{og_url}}\n{{jsonld}}\n'
    '</head>\n<body>\n<a href="#main">{{ui_skip_to_content}}</a>\n{{header}}\n{{content}}\n{{footer}}\n'
    '{{whatsapp_float}}\n</body>\n</html>\n'
)

HEADER = ('<header><a href="/" aria-label="{{site_name}}, {{ui_home_aria}}">logo</a>'
          '<input type="checkbox" aria-label="{{ui_open_menu}}"><nav aria-label="{{ui_main_navigation}}">{{nav}}</nav></header>')
FOOTER = ('<footer><p><strong>{{site_name}}</strong> {{ui_footer_based_in}} <strong>{{location}}</strong>.</p>'
          '{{footer_contact}}'
          '<nav aria-label="{{ui_footer_site}}">{{footer_nav}}</nav>'
          '{{legal_footer_nav}}'
          '<p>&copy; {{year}} {{site_name}}. {{ui_rights_reserved}}</p></footer>')

HOME = (
    '---\ntitle: {{site_name}} home page for the fixture\n'
    'description: Description of the fixture home page.\nupdated: 2026-01-01\n---\n'
    '<main id="main"><h1>{{site_name}}</h1><p>Visit {{site_url}}/.</p></main>\n'
)
NOT_FOUND = (
    '---\ntitle: {{ui_not_found_title}} | {{site_name}}\ndescription: {{ui_not_found_lead}}\n'
    'robots: noindex, follow\ncanonical: none\nupdated: 2026-01-01\n---\n'
    '<main id="main"><h1>{{ui_not_found_heading}}</h1><p>{{ui_not_found_lead}}</p>'
    '<h2>{{ui_not_found_next}}</h2><p><a href="/">{{ui_not_found_home}}</a></p></main>\n'
)


def png_header(width, height):
    """Create a complete, valid transparent RGBA PNG fixture with the requested dimensions."""
    if width <= 0 or height <= 0:
        raise ValueError('PNG fixture dimensions must be positive')

    def chunk(kind, payload):
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack('>I', len(payload)) + kind + payload + struct.pack('>I', crc)

    ihdr = struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)
    # A fully transparent image compresses very well while remaining structurally
    # valid for the strict lossless optimizer (including IDAT and IEND CRCs).
    scanline = b'\x00' + (b'\x00' * (width * 4))
    raw_pixels = scanline * height
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr)
            + chunk(b'IDAT', zlib.compress(raw_pixels, level=9)) + chunk(b'IEND', b''))


def jpeg_header(width, height):
    """A minimal marker-valid JPEG fixture carrying dimensions (not intended as a displayable photograph)."""
    sof_payload = (bytes((8,)) + struct.pack('>HHB', height, width, 3)
                   + b'\x01\x11\x00\x02\x11\x01\x03\x11\x01')
    sof = b'\xff\xc0' + struct.pack('>H', len(sof_payload) + 2) + sof_payload
    sos_payload = b'\x03\x01\x00\x02\x11\x03\x11\x00\x3f\x00'
    sos = b'\xff\xda' + struct.pack('>H', len(sos_payload) + 2) + sos_payload
    return b'\xff\xd8' + sof + sos + b'\x00\xff\xd9'


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='\n')
    return path


def write_bytes(root, rel, data):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def page(title, body='', **front):
    """Text of a page of the fixture: front matter (title, description, updated) and a <main>."""
    meta = {'title': title, 'description': f'Description of {title}.', 'updated': '2026-01-01', **front}
    head = ''.join(f'{k}: {v}\n' for k, v in meta.items())
    return f'---\n{head}---\n<main id="main"><h1>{title}</h1>{body}</main>\n'


def make_project(root, site=None, entity=None):
    """Write a minimal project in `root` and return it. `site` / `entity` replace the default data
    (a dict is merged into SITE; pass a str to write it as is, for example invalid JSON)."""
    root = Path(root)
    if isinstance(site, str):
        write(root, 'src/data/site.json', site)
    else:
        write(root, 'src/data/site.json', json.dumps({**SITE, **(site or {})}, indent=2) + '\n')
    entity_text = entity if isinstance(entity, str) else json.dumps(ENTITY if entity is None else entity, indent=2) + '\n'
    write(root, 'src/data/entity.json', entity_text)
    write(root, 'src/layout.html', LAYOUT)
    write(root, 'src/partials/header.html', HEADER)
    write(root, 'src/partials/footer.html', FOOTER)
    write(root, 'src/css/site.css', FIXTURE_CSS)
    write(root, 'src/pages/index.html', HOME)
    write(root, 'src/pages/404.html', NOT_FOUND)
    write(root, 'src/static/robots.txt', 'User-agent: *\nAllow: /\nSitemap: {{site_url}}/sitemap.xml\n')
    return root


# --------------------------------------------------------------------------- clean project
# A complete project for which `run_checks` reports NOTHING: the base of the rule table in
# `test_validator_rules.py`. Independent of `src/` (a site adapted by a client does not change it).

CLEAN_SITE_URL = 'https://fixture-site.dev'

CLEAN_LAYOUT = (
    '<!doctype html>\n<html lang="{{lang}}" dir="ltr">\n<head>\n<meta charset="utf-8">\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
    '<meta name="color-scheme" content="dark">\n<meta name="theme-color" content="{{theme_color}}">\n'
    '<meta name="author" content="{{site_name}}">\n'
    '<meta name="description" content="{{description}}">\n<meta name="robots" content="{{robots}}">\n'
    '{{canonical}}\n'
    '<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48">\n'
    '<link rel="apple-touch-icon" href="/images/apple-touch-icon.png">\n'
    '<meta property="og:locale" content="{{og_locale}}">\n<meta property="og:type" content="website">\n'
    '<meta property="og:site_name" content="{{site_name}}">\n<meta property="og:title" content="{{title}}">\n'
    '<meta property="og:description" content="{{description}}">\n{{og_url}}\n'
    '<meta property="og:image" content="{{site_url}}/images/og-image.jpg">\n'
    '<meta property="og:image:type" content="image/jpeg">\n'
    '<meta property="og:image:width" content="{{og_image_width}}">\n'
    '<meta property="og:image:height" content="{{og_image_height}}">\n'
    '<meta property="og:image:alt" content="{{site_name}}">\n'
    '<meta name="twitter:card" content="summary_large_image">\n<meta name="twitter:title" content="{{title}}">\n'
    '<meta name="twitter:description" content="{{description}}">\n'
    '<meta name="twitter:image" content="{{site_url}}/images/og-image.jpg">\n'
    '<title>{{title}}</title>\n<link rel="sitemap" type="application/xml" href="/sitemap.xml">\n{{jsonld}}\n'
    '<link rel="stylesheet" href="/css/site.css">\n</head>\n'
    '<body>\n<a class="skip-link" href="#main">{{ui_skip_to_content}}</a>\n{{header}}\n{{content}}\n{{footer}}\n'
    '{{whatsapp_float}}\n</body>\n</html>\n'
)

CLEAN_ENTITY = [
    {'@type': 'Organization', '@id': '{{site_url}}/#business', 'name': '{{site_name}}', 'url': '{{site_url}}'},
    {'@type': 'WebSite', '@id': '{{site_url}}/#website', 'url': '{{site_url}}/', 'name': '{{site_name}}',
     'inLanguage': '{{in_language}}', 'publisher': {'@id': '{{site_url}}/#business'}},
]

CLEAN_WEBPAGE_JSONLD = (
    '<script type="application/ld+json">\n'
    '{"@context": "https://schema.org", "@graph": [{"@type": "WebPage", "@id": "{{page_url}}#webpage", '
    '"url": "{{page_url}}", "name": "{{page_title}}", "description": "{{page_description}}", '
    '"inLanguage": "{{in_language}}", "isPartOf": {"@id": "{{site_url}}/#website"}, '
    '"about": {"@id": "{{site_url}}/#business"}, "dateModified": "{{page_updated}}"}]}\n</script>\n'
)

# title / description of each indexable page of the clean project (length inside the validator thresholds)
CLEAN_PAGES = {
    'index': ('Fixture Site | Clear information for visitors',
              'Fixture Site explains what it does, how it works and how to get in touch, in plain words and with '
              'every fact written down.'),
    'about': ('About Fixture Site and the people behind it',
              'Who runs Fixture Site, since when and how to reach the team, written for visitors who want '
              'the facts before they get in touch.'),
    'legal': ('Legal notice of Fixture Site for visitors',
              'The legal notice of Fixture Site: who is responsible for the website, how to contact them and '
              'which rules apply to the content.'),
}
_FILLER = ('This sentence is plain filler text with no claim in it. It only exists so that the page has enough '
           'words in the main area to count as real content for the validator. ')


def clean_body(links, h2='More information'):
    """Body of a clean page: JSON-LD, a <main> with a heading, over 250 words and contextual links."""
    paragraphs = ''.join(f'<p>{_FILLER * 3}</p>' for _ in range(4))
    nav = ' '.join(f'<a href="{href}">{label}</a>' for href, label in links)
    return (f'{CLEAN_WEBPAGE_JSONLD}<main id="main"><h1>{{{{page_title}}}}</h1>{paragraphs}'
            f'<h2>{h2}</h2><p>{nav}</p></main>\n')


def make_clean_project(root):
    """Write a project whose build gives a site with no errors and no warnings. Pages: /, /about/, /legal/ (all
    indexable, all linked from the <main> of another one) and the 404 page. Returns `root`."""
    root = Path(root)
    site = {**SITE, 'site_url': CLEAN_SITE_URL, 'theme_color': '#080d17', 'site_description': 'A fixture site used only by the tests.', 'nav': [{'label': 'Home', 'url': '/'}, {'label': 'About', 'url': '/about/'}],
            'legal_nav': [{'label': 'Legal notice', 'url': '/legal/'}]}
    write(root, 'src/data/site.json', json.dumps(site, indent=2) + '\n')
    write(root, 'src/data/entity.json', json.dumps(CLEAN_ENTITY, indent=2) + '\n')
    write(root, 'src/layout.html', CLEAN_LAYOUT)
    write(root, 'src/partials/header.html', HEADER)
    write(root, 'src/partials/footer.html', FOOTER)
    write(root, 'src/css/site.css', FIXTURE_CSS)
    links = {'index': [('/about/', 'About us'), ('/legal/', 'Legal notice')],
             'about': [('/', 'Back to the home page')], 'legal': [('/', 'Back to the home page')]}
    for name, (title, desc) in CLEAN_PAGES.items():
        rel = 'src/pages/index.html' if name == 'index' else f'src/pages/{name}/index.html'
        write(root, rel, f'---\ntitle: {title}\ndescription: {desc}\nupdated: 2026-01-01\n---\n' + clean_body(links[name]))
    write(root, 'src/pages/404.html', NOT_FOUND)
    write(root, 'src/static/robots.txt', 'User-agent: *\nAllow: /\n\nSitemap: {{site_url}}/sitemap.xml\n')
    write(root, 'src/static/llms.txt', '# {{site_name}}\n\n> {{site_description}}\n\n## Pages\n\n{{llms_pages}}\n')
    # An ICO directory with the 16, 32 and 48 px entries the brand contract asks for (no image data needed).
    write_bytes(root, 'src/static/favicon.ico', b'\x00\x00\x01\x00\x03\x00' + b''.join(
        bytes([size, size]) + bytes(14) for size in (16, 32, 48)))
    write_bytes(root, 'src/static/images/apple-touch-icon.png', png_header(180, 180))
    write_bytes(root, 'src/static/images/og-image.jpg', jpeg_header(1200, 630))
    return root
