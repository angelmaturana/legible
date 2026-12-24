#!/usr/bin/env python3
"""What a visitor's browser downloads or runs: heavy images, scripts and resources of other hosts.

Reads the built site, so it sees what the layout, the partials, the pages and the stylesheet add together. It only
reports: `check_site.prelaunch_findings` lists the result as conditional tasks, which never fail a build.
"""
import math
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from common import read_text, srcset_urls

IMAGE_MAX_KB = 200  # the limit AGENTS.md gives for a photograph

HEAVY_IMAGE = 'heavy image:'
SCRIPT = 'JavaScript on the site:'
EXTERNAL = 'external resource:'
PREFIXES = (HEAVY_IMAGE, SCRIPT, EXTERNAL)

# The <link> relations that make the browser open a connection or download a file.
_LINK_RELS = frozenset(('stylesheet', 'preconnect', 'dns-prefetch', 'preload', 'modulepreload', 'prefetch', 'icon',
                        'apple-touch-icon', 'manifest'))
_SRC_TAGS = frozenset(('img', 'source', 'iframe', 'video', 'audio', 'track', 'embed', 'input'))
_IMAGE_TAGS = frozenset(('img', 'source', 'image', 'input'))
_IMAGE_SUFFIXES = frozenset(('.jpg', '.jpeg', '.png', '.webp', '.avif', '.gif', '.svg'))
# The <script> types that a browser runs. Any other one (JSON-LD, importmap, a template) holds data, not code.
_CODE_SCRIPT = re.compile(r'(?:module|(?:application|text)/(?:x-)?(?:java|ecma|j|live)script[\d.]*\s*(?:;.*)?)?\Z', re.I | re.S)
_CSS_COMMENT = re.compile(r'/\*.*?\*/', re.S)
_CSS_URL = re.compile(r'url\(\s*(?:"([^"]*)"|\'([^\']*)\'|([^)\'"\s]*))\s*\)|@import\s*(?:"([^"]*)"|\'([^\']*)\')', re.I)

# image-set("a.webp" type("image/webp") 1x): there a plain string is an address, except inside type() and url().
_CSS_IMAGE_SET = re.compile(r'image-set\(((?:[^()"\']|"[^"]*"|\'[^\']*\'|\([^()]*\))*)\)', re.I)
_CSS_NESTED = re.compile(r'\([^()]*\)')
_CSS_STRING = re.compile(r'"([^"]*)"|\'([^\']*)\'')


def css_urls(css):
    """The addresses that a stylesheet (or a style attribute) downloads."""
    css = _CSS_COMMENT.sub(' ', css)
    found = _CSS_URL.findall(css)
    for images in _CSS_IMAGE_SET.findall(css):
        found += _CSS_STRING.findall(_CSS_NESTED.sub(' ', images))
    return [next(filter(None, groups), '') for groups in found]


class _Loads(HTMLParser):
    """The addresses one page loads (`urls`: address, is it an image) and the scripts written in it (`inline`)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls = []
        self.scripts = []
        self.inline = set()
        self._in_style = False

    def handle_starttag(self, tag, attrs):
        attrs = {name: value or '' for name, value in attrs}
        if tag == 'script':
            self._script(attrs)
        elif tag == 'link':
            if _LINK_RELS & set(attrs.get('rel', '').lower().split()):
                self._add(attrs.get('href'))
        elif tag == 'object':
            self._add(attrs.get('data'))
        elif tag == 'image':  # inside an inline SVG
            self._add(attrs.get('href') or attrs.get('xlink:href'), image=True)
        elif tag in _SRC_TAGS:
            self._add(attrs.get('src'), image=tag in _IMAGE_TAGS)
            self._add(attrs.get('poster'), image=True)
            for candidate in srcset_urls(attrs.get('srcset')):
                self._add(candidate, image=True)
        self._attributes(attrs)
        self._in_style = tag == 'style'

    def _add(self, url, image=False):
        if url:
            self.urls.append((url.strip(), image))

    def _script(self, attrs):
        if not _CODE_SCRIPT.match(attrs.get('type', '').strip()):
            return
        if attrs.get('src'):
            self.scripts.append(attrs['src'].strip())
            self._add(attrs['src'])  # the host of an external script is an external resource too
        else:
            self.inline.add('a <script> written in the page')

    def _attributes(self, attrs):
        for name, value in attrs.items():
            if re.fullmatch(r'on[a-z]+', name):
                self.inline.add(f'an {name} attribute')
            elif name in ('href', 'src', 'action') and value.strip().lower().startswith('javascript:'):
                self.inline.add('a javascript: address')
        for url in css_urls(attrs.get('style', '')):
            self._add(url, image=True)

    def handle_data(self, data):
        if self._in_style:
            for url in css_urls(data):
                self._add(url, image=True)

    def handle_endtag(self, tag):
        self._in_style = False


def _host(url):
    """The host of an absolute or protocol-relative web address, or '' (relative, data:, malformed...)."""
    try:
        parts = urlsplit(url)
        return (parts.hostname or '').lower() if parts.scheme in ('http', 'https', '') else ''
    except ValueError:
        return ''


class _Site:
    """Collects, for each finding, the built files where it happens."""

    def __init__(self, out, site_url):
        self.out = out
        self.base = site_url.rstrip('/') + '/'
        self.own_host = _host(site_url)
        self.where = {}  # (prefix, what) -> built files, in order

    def note(self, prefix, what, rel):
        files = self.where.setdefault((prefix, what), [])
        if rel not in files:
            files.append(rel)

    def url(self, url, image, rel):
        try:
            full = urljoin(self.base + rel, url)
        except ValueError:
            return
        host = _host(full)
        if host and host != self.own_host:
            self.note(EXTERNAL, host, rel)
        elif image and urlsplit(full).scheme in ('http', 'https', ''):
            path = unquote(urlsplit(full).path).lstrip('/')
            if Path(path).suffix.lower() in _IMAGE_SUFFIXES:
                self.note(HEAVY_IMAGE, path, rel)

    def script(self, src, rel):
        try:
            host = _host(urljoin(self.base + rel, src))
        except ValueError:
            host = ''
        self.note(SCRIPT, src if not host or host == self.own_host else f'a script from {host}', rel)


    def html(self, text, rel):
        page = _Loads()
        page.feed(text)
        for src in page.scripts:
            self.script(src, rel)
        for what in sorted(page.inline):
            self.note(SCRIPT, what, rel)
        for url, image in page.urls:
            self.url(url, image, rel)


def _collect(out, site_url):
    site = _Site(out, site_url)
    for path in sorted(out.rglob('*.html')):
        site.html(read_text(path), path.relative_to(out).as_posix())
    for path in sorted(out.rglob('*.css')):
        rel = path.relative_to(out).as_posix()
        for url in css_urls(read_text(path)):
            site.url(url, True, rel)
    return site


def _files(files):
    more = f' and {len(files) - 3} more' if len(files) > 3 else ''
    return ', '.join(files[:3]) + more


def _shared_sources(root, site_url):
    """What the layout and the partials put in every page: the same keys as `_Site.where`, with their source file."""
    shared = _Site(root, site_url)
    for path in [root / 'src' / 'layout.html', *sorted((root / 'src' / 'partials').glob('*.html'))]:
        if path.is_file():
            shared.html(read_text(path).replace('{{site_url}}', site_url), path.relative_to(root).as_posix())
    return shared.where


def _source(files, shared):
    """Where to look in src/: the layout or the partial that has it, the page or the stylesheet when it is only
    there, src/ when it is in several."""
    if shared:
        return shared[0]
    if len(files) > 1:
        return 'src/'
    return ('src/' if files[0].endswith('.css') else 'src/pages/') + files[0]


def _heavy_image(out, path, files):
    target = out / path
    try:
        size = target.stat().st_size if target.is_file() else 0
    except (OSError, ValueError):  # a name that the file system does not accept: there is no such image
        size = 0
    if size <= IMAGE_MAX_KB * 1024:
        return None
    return (f'src/static/{path}',
            f'{HEAVY_IMAGE} {math.ceil(size / 1024)} KB, over {IMAGE_MAX_KB} KB; it slows down {_files(files)}',
            'save a smaller copy with an image tool, at the size it is shown (1600 px wide is enough for a full-width '
            'photograph), and update width and height if they change')


def findings(root, out, site_url):
    """`(file, message, action)` for each heavy image, script and external host of the site of `root` built in `out`."""
    out = Path(out)
    shared = _shared_sources(Path(root), site_url)
    found = []
    for (prefix, what), files in _collect(out, site_url).where.items():
        source = _source(files, shared.get((prefix, what)))
        if prefix == HEAVY_IMAGE:
            heavy = _heavy_image(out, what, files)
            if heavy:
                found.append(heavy)
        elif prefix == SCRIPT:
            found.append((source, f'{SCRIPT} {what}, in {_files(files)}',
                          'take it out: a Legible site works without JavaScript. Keep it only if the owner asked for '
                          'it and knows what it does'))
        else:
            found.append((source, f'{EXTERNAL} the browser contacts {what} when it opens {_files(files)}',
                          'use a file of the site or a plain link instead. Keep it only if the owner asked for it, '
                          'and name the provider in the privacy policy'))
    return sorted(found, key=lambda item: [item[1].startswith(prefix) for prefix in PREFIXES], reverse=True)
