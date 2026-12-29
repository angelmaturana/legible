#!/usr/bin/env python3
"""legible: plan a site's structure with a blueprint, then apply themes and section compositions from the engine catalogue.

Standard library only. Run it from the project root:

    python3 -B -I legible/design.py list
    python3 -B -I legible/design.py blueprint show hospitality
    python3 -B -I legible/design.py plan hospitality --format json
    python3 -B -I legible/design.py theme orchard            # the default look is: theme terminal
    python3 -B -I legible/design.py header centered          # the default header layout is: header bar
    python3 -B -I legible/design.py hero split --page src/pages/index.html   # the default hero is: hero stack
    python3 -B -I legible/design.py signature                # header, hero and section shapes (read-only)
    python3 -B -I legible/design.py options hospitality --has photo --preview   # three looks to choose from
    python3 -B -I legible/design.py add facts --page src/pages/index.html
    python3 -B -I legible/design.py remove facts

What it does, and only that:
  - theme: writes the theme's token values into the :root of src/css/site.css, puts its rules in section 11
    of the stylesheet, and sets theme_color in site.json and the color-scheme meta in layout.html. Brand assets
    under src/static/ are never modified when a theme changes. Applying `terminal` again gives back the base
    stylesheet byte for byte.
  - header: writes the header layout's CSS in one marked block of the stylesheet, after the theme. The layouts
    are pure CSS on the header partial; `bar` (the default) removes the block.
  - hero: rebuilds the section with id="hero" of a page in a hero layout, keeping its text and attributes, and
    writes the layout's CSS in one marked block; `stack` (the default) gives back the page and the stylesheet.
  - add: puts the composition's CSS in section 12 of the stylesheet (once) and, with --page, inserts its HTML
    before </main> or before/after the section containing --before/--after ID; without --page it prints the HTML.
    With --variant, the section takes another form of the composition (`<name>--<variant>`).
  - variant: gives a composition already on a page another of its forms, or back its own (`default`).
  - remove: takes the composition's CSS out of the stylesheet. The HTML is yours to remove.

All related source changes are staged and written with rollback on failure. Inserted catalogue HTML is marked
SAMPLE COPY so `check_site.py --prelaunch` keeps it visible until the author replaces it. It writes only inside
src/ and never touches the build, the validator or the tests. The catalogue states no fact: every text in a
composition is sample copy to replace with what the user gave.
"""
import argparse
from html import escape as html_escape
import datetime
import json
import os
import re
import stat
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

# The script is intentionally runnable with Python's isolated mode (-I), which removes the
# working directory from sys.path. Add only its own trusted module directory for this sibling import.
LEGIBLE = Path(__file__).resolve().parent
if str(LEGIBLE) not in sys.path:
    sys.path.insert(0, str(LEGIBLE))
import accessibility  # noqa: E402
import layouts  # noqa: E402
from common import tolerant_console  # noqa: E402

# Shared, read-only engine resources are resolved from this module, never from a site's src/ tree.
CATALOGUE = LEGIBLE / 'resources' / 'design'
# Manual previews are documentation assets and intentionally remain outside runtime resources.
PREVIEWS = LEGIBLE.parent / 'docs' / 'design' / 'previews'
DEFAULT_THEME = 'terminal'
SLUG = re.compile(r'[a-z0-9]+(-[a-z0-9]+)*$')
ROOT_RE = re.compile(r':root\s*\{(.*?)\n\}', re.S)
DECL_RE = re.compile(r'(--[\w-]+|color-scheme)\s*:\s*([^;]+);')
CHARACTER = '/* ---- Character ---- */'
TOKENS_OPEN, TOKENS_CLOSE = '  /* theme tokens */', '  /* end of theme tokens */'
THEME_OPEN = '/* ---- 11. Theme: '
THEME_CLOSE = '/* ---- end of theme ---- */'
COMP_OPEN = '/* ---- 12. Composition: {} ---- */'
COMP_CLOSE = '/* ---- end of composition: {} ---- */'
HEADER_RE = re.compile(r'^\s*(?:/\*|<!--)(.*?)(?:\*/|-->)', re.S)


ENTITY_TEMPLATES = LEGIBLE / 'resources' / 'entity'
# Legal drafts per language: resources/legal/<language>/<route>/index.html, each with its `legal_page` kind.
LEGAL_DRAFTS = LEGIBLE / 'resources' / 'legal'
SCHEMA_TYPE = re.compile(r'[A-Z][A-Za-z]+$')

# The primary action a page can lead to, and the site.json keys that can carry its real route: the action is
# only honest when at least one of them is set (an empty list means no channel is needed, e.g. viewing work).
# `booking_url`, `order_url`, `registration_url` and `demo_url` are optional text keys of site.json.
ACTIONS = {
    'contact': ('a real contact channel', ('contact_email', 'phone_e164', 'whatsapp_e164')),
    'quote': ('a real channel to request a quote', ('contact_email', 'phone_e164', 'whatsapp_e164')),
    'booking': ('an existing booking route: a booking link, or a channel that takes bookings',
                ('booking_url', 'phone_e164', 'whatsapp_e164', 'contact_email')),
    'visit': ('the street address of a place that can be visited', ('street_address',)),
    'call': ('a phone number that takes calls', ('phone_e164',)),
    'order': ('an existing order route: a shop or delivery link, or a channel that takes orders',
              ('order_url', 'phone_e164', 'whatsapp_e164')),
    'purchase-inquiry': ('a channel to ask about a product, or an existing shop link',
                         ('contact_email', 'phone_e164', 'whatsapp_e164', 'order_url')),
    'register': ('an existing registration or sign-up page', ('registration_url',)),
    'demo': ('an existing scheduler link, or an email that books demonstrations', ('demo_url', 'contact_email')),
    'view-work': ('published work on the site itself', ()),
}


class Problem(Exception):
    """A request that cannot be carried out; nothing has been written."""


def _assert_safe_project_paths(root, paths):
    """Reject project write targets outside the root or through symbolic links.

    Design commands edit only project-owned files. Checking the lexical path before resolving it
    prevents a symlinked parent (for example ``src/css``) from redirecting an otherwise valid
    target outside the project. The check is deliberately performed before reading any target.
    """
    root = Path(root).resolve()
    for raw_path in paths:
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = root / candidate
        candidate = Path(os.path.abspath(os.fspath(candidate)))
        try:
            relative = candidate.relative_to(root)
        except ValueError:
            raise Problem(f'{raw_path} is outside the project root; symbolic links and external writes are not allowed') from None
        if not relative.parts:
            raise Problem('a design target must be a file inside the project; nothing was written')
        current = root
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                raise Problem(f'{current.relative_to(root)} is a symbolic link; refusing to read or write outside the project')


def _assert_safe_source_tree(root):
    """Reject symlinks in src before a design operation reads project HTML files."""
    src = Path(root).resolve() / 'src'
    if src.is_symlink():
        raise Problem('src/ must be a real directory; symbolic links are not allowed')
    if src.exists():
        for path in src.rglob('*'):
            if path.is_symlink():
                raise Problem(f'{path.relative_to(Path(root).resolve())} is a symbolic link; refusing to inspect the source tree')


def header(text):
    """The `key: value` fields of the comment that opens a catalogue file (continuation lines are joined)."""
    return layouts.fields(text)


def names(kind, catalogue=CATALOGUE):
    suffix = '.css' if kind in ('themes', 'headers') else '.html'
    return sorted(p.stem for p in (catalogue / kind).glob('*' + suffix))


def catalogue_file(kind, slug, suffix, catalogue=CATALOGUE):
    if not SLUG.match(slug or ''):
        raise Problem(f'"{slug}" is not a name of the catalogue')
    path = catalogue / kind / f'{slug}{suffix}'
    if not path.is_file():
        raise Problem(f'there is no {kind[:-1]} "{slug}". Available: {", ".join(names(kind, catalogue))}')
    return path.read_text(encoding='utf-8')


def read_theme(slug, catalogue=CATALOGUE):
    """(declarations, rules) of a theme: the :root values in order and the text after the Character line."""
    text = catalogue_file('themes', slug, '.css', catalogue)
    root = ROOT_RE.search(text)
    if not root or CHARACTER not in text:
        raise Problem(f'themes/{slug}.css needs a :root block and a "{CHARACTER}" line')
    decls = [(n, v.strip()) for n, v in DECL_RE.findall(root.group(1))]
    return decls, text.split(CHARACTER, 1)[1].strip(), header(text)


def _without_block(css, opening, closing):
    """Remove a marked CSS block; fail clearly if its closing marker is missing."""
    start = css.find(opening)
    if start < 0:
        return css
    close = css.find(closing, start + len(opening))
    if close < 0:
        raise Problem(f'CSS block "{opening}" has no closing marker "{closing}"')
    end = close + len(closing)
    rest = css[end:].lstrip('\n')
    # A block between two others leaves the blank line that separated them; one at the end leaves the final newline.
    return css[:start].rstrip('\n') + ('\n\n' if rest else '\n') + rest


def _write_transaction(changes):
    """Atomically replace several files as a best-effort transaction with rollback.

    All temporary files are created beside their targets before the first replacement. If a replacement fails,
    already replaced files are restored from their in-memory snapshots. This cannot make a multi-file update
    crash-atomic across power loss, but it prevents ordinary I/O failures from leaving a mixed source state.
    """
    staged = []
    snapshots = []
    seen = set()
    committed = []
    try:
        for path, content in changes:
            path = Path(path)
            if path in seen:
                raise Problem(f'duplicate path in write transaction: {path}')
            seen.add(path)
            if not path.parent.is_dir():
                raise Problem(f'parent directory does not exist: {path.parent}')
            existed = path.exists()
            if existed and not path.is_file():
                raise Problem(f'not a regular file: {path}')
            old = path.read_bytes() if existed else None
            mode = stat.S_IMODE(path.stat().st_mode) if existed else 0o644
            data = content if isinstance(content, bytes) else content.encode('utf-8')
            handle = tempfile.NamedTemporaryFile(prefix=f'.{path.name}.', suffix='.tmp', dir=path.parent,
                                                 delete=False)
            temp = Path(handle.name)
            try:
                with handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(temp, mode)
            except Exception:
                temp.unlink(missing_ok=True)
                raise
            staged.append((path, temp))
            snapshots.append((path, old, mode))

        for path, temp in staged:
            os.replace(temp, path)
            committed.append(path)

    except Exception as exc:
        rollback_errors = []
        snapshot_by_path = {path: (old, mode) for path, old, mode in snapshots}
        for path in reversed(committed):
            old, mode = snapshot_by_path[path]
            try:
                if old is None:
                    path.unlink(missing_ok=True)
                else:
                    handle = tempfile.NamedTemporaryFile(prefix=f'.{path.name}.rollback.', suffix='.tmp',
                                                         dir=path.parent, delete=False)
                    temp = Path(handle.name)
                    with handle:
                        handle.write(old)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.chmod(temp, mode)
                    os.replace(temp, path)
            except Exception as rollback_exc:
                rollback_errors.append(f'{path}: {rollback_exc}')
        for _, temp in staged:
            temp.unlink(missing_ok=True)
        if rollback_errors:
            raise Problem(f'write failed ({exc}); rollback was incomplete: {"; ".join(rollback_errors)}') from exc
        if isinstance(exc, Problem):
            raise
        raise Problem(f'write failed; all completed replacements were rolled back: {exc}') from exc

    finally:
        for _, temp in staged:
            temp.unlink(missing_ok=True)


def _set_tokens(root, decls, base_names):
    """`root` (the inside of :root) with the values of `decls`; tokens the base does not have go in a block."""
    start = root.find('\n' + TOKENS_OPEN)
    if start >= 0:
        close = root.find(TOKENS_CLOSE, start + len(TOKENS_OPEN) + 1)
        if close < 0:
            raise Problem('src/css/site.css has an incomplete theme-token block')
        root = root[:start].rstrip('\n') + root[close + len(TOKENS_CLOSE):]
    extra = []
    for name, value in decls:
        line = re.compile(r'(?m)^(\s*)%s\s*:\s*[^;]+;' % re.escape(name))
        if name in base_names and line.search(root):
            root = line.sub(lambda m, n=name, v=value: f'{m.group(1)}{n}: {v};', root, count=1)
        else:
            extra.append(f'  {name}: {value};')
    if extra:
        root += '\n\n' + TOKENS_OPEN + '\n' + '\n'.join(extra) + '\n' + TOKENS_CLOSE
    return root


def themed_css(css, slug, decls, rules):
    roots = list(ROOT_RE.finditer(css))
    if len(roots) != 1:
        raise Problem(f'src/css/site.css must have exactly one :root block (found {len(roots)})')
    root = roots[0]
    inside = root.group(1)
    plain = inside.split('\n' + TOKENS_OPEN)[0]
    base_names = set(n for n, _ in DECL_RE.findall(plain))
    css = css[:root.start(1)] + _set_tokens(inside, decls, base_names) + css[root.end(1):]
    start = css.find(THEME_OPEN)
    if start >= 0:
        line_end = css.find('\n', start)
        if line_end < 0:
            raise Problem('src/css/site.css has an incomplete theme marker')
        css = _without_block(css, css[start:line_end], THEME_CLOSE)
    if not rules:
        return css
    block = f'{THEME_OPEN}{slug} ---- */\n{rules}\n{THEME_CLOSE}\n'
    return _insert_block_before(css, block, (layouts.HEADER_OPEN, layouts.HERO_PREFIX, COMP_OPEN.split('{}')[0]))


def _insert_block_before(css, block, markers):
    """`css` with `block` placed before the first of `markers` that it contains, or at the end.

    The stylesheet keeps one order whatever the order of the commands: theme, header layout, hero layout, then
    compositions, so that a later block can refine an earlier one and never the other way round."""
    found = [index for index in (css.find(marker) for marker in markers) if index >= 0]
    if not found:
        return css.rstrip('\n') + '\n\n' + block
    first = min(found)
    return css[:first] + block + '\n' + css[first:]


def _theme_metadata(slug, catalogue=CATALOGUE):
    """Validate the theme's contract before any project file is changed."""
    decls, rules, fields = read_theme(slug, catalogue)
    names = [name for name, _ in decls]
    if len(names) != len(set(names)):
        raise Problem(f'themes/{slug}.css declares a token more than once')
    values = dict(decls)
    if not re.fullmatch(r'#[0-9A-Fa-f]{6}', values.get('--bg', '')):
        raise Problem(f'themes/{slug}.css must declare --bg as #RRGGBB')
    if values.get('color-scheme') not in ('light', 'dark'):
        raise Problem(f'themes/{slug}.css must declare color-scheme as light or dark')
    return decls, rules, fields, values


def apply_theme(root, slug, catalogue=CATALOGUE, replace_look=False):
    """Apply a theme to the project at `root`; validate all metadata before a transactional write.

    A home page that wears a look is drawn with the rules of that look, which live in the theme block: a theme
    would leave it without them, so it is refused unless `replace_look`."""
    root = Path(root).resolve()
    decls, rules, _, values = _theme_metadata(slug, catalogue)
    css_path = root / 'src' / 'css' / 'site.css'
    _assert_safe_project_paths(root, [css_path])
    try:
        css = css_path.read_text(encoding='utf-8')
    except OSError as exc:
        raise Problem(f'cannot read theme target files: {exc}') from exc
    worn = layouts.css_block_name(css, THEME_OPEN) or ''
    if worn.startswith('look-') and not replace_look:
        raise Problem(f'the site wears {worn}, whose home page needs its own rules. Use another edition '
                      '(design.py look), or pass --replace-look and write the home page again')
    changes = themed_changes(root, slug, values, themed_css(css, slug, decls, rules))
    _write_transaction(changes)
    return [path for path, _ in changes]


def themed_changes(root, slug, values, new_css):
    """[(path, new text)] that put `new_css` and the theme's metadata in site.css, site.json and layout.html.

    Nothing is written here: the caller joins these changes to its own in one transaction."""
    paths = {k: root / 'src' / rel for k, rel in
             (('css', 'css/site.css'), ('site', 'data/site.json'), ('layout', 'layout.html'))}
    _assert_safe_project_paths(root, paths.values())
    try:
        texts = {k: p.read_text(encoding='utf-8') for k, p in paths.items()}
    except OSError as exc:
        raise Problem(f'cannot read theme target files: {exc}') from exc

    try:
        site_data = json.loads(texts['site'])
    except (json.JSONDecodeError, TypeError) as exc:
        raise Problem(f'src/data/site.json is not valid JSON: {exc}') from exc
    if not isinstance(site_data, dict) or not isinstance(site_data.get('theme_color'), str):
        raise Problem('src/data/site.json must be an object with a string "theme_color" property')
    theme_key = re.compile(r'("theme_color"\s*:\s*")[^"]*(")')
    if len(list(theme_key.finditer(texts['site']))) != 1:
        raise Problem('src/data/site.json must contain exactly one textual "theme_color" property')

    meta_tags = list(re.finditer(r'<meta\b(?=[^>]*\bname=["\']color-scheme["\'])[^>]*>', texts['layout'], re.I))
    if len(meta_tags) != 1:
        raise Problem('src/layout.html must contain exactly one color-scheme meta tag')
    meta_content = re.compile(r'(?i)(\bcontent\s*=\s*["\'])[^"\']*(["\'])')
    if not meta_content.search(meta_tags[0].group(0)):
        raise Problem('the color-scheme meta tag in src/layout.html must have a content attribute')

    new_site, n = theme_key.subn(lambda m: m.group(1) + values['--bg'] + m.group(2), texts['site'], count=1)
    if n != 1:
        raise Problem('could not update theme_color in src/data/site.json')

    def set_meta(match):
        tag, count = meta_content.subn(lambda m: m.group(1) + values['color-scheme'] + m.group(2),
                                       match.group(0), count=1)
        if count != 1:
            raise Problem('could not update color-scheme in src/layout.html')
        return tag

    new_layout = texts['layout'][:meta_tags[0].start()] + set_meta(meta_tags[0]) + texts['layout'][meta_tags[0].end():]

    # Validate the complete candidate stylesheet before staging any file. This keeps theme changes
    # transactional: an inaccessible palette cannot partially modify CSS, metadata or the layout.
    accessibility_report = accessibility.audit_stylesheet(new_css, source=f'theme {slug}')
    if not accessibility_report.passed:
        raise Problem(accessibility.format_failures(accessibility_report, source=f'theme {slug}'))

    changes = []
    for key, new_text in (('css', new_css), ('site', new_site), ('layout', new_layout)):
        if new_text != texts[key]:
            changes.append((paths[key], new_text))

    # Site identity assets are owned by src/static/ and are never coupled to theme changes.
    return changes


def read_header(slug, catalogue=CATALOGUE):
    """(rules, fields) of a header layout: the CSS after its opening comment, which may be empty (`bar`)."""
    text = catalogue_file('headers', slug, '.css', catalogue)
    fields = header(text)
    if fields.get('header') != slug:
        raise Problem(f'headers/{slug}.css must declare header: {slug}')
    return HEADER_RE.sub('', text, count=1).strip(), fields


def header_css(css, slug, rules):
    """`css` with the header-layout block of `slug` (none for the default layout, which is the base itself)."""
    if css.count(layouts.HEADER_OPEN) > 1 or css.count(layouts.HEADER_OPEN) != css.count(layouts.HEADER_CLOSE):
        raise Problem('src/css/site.css has malformed or duplicated header-layout markers')
    start = css.find(layouts.HEADER_OPEN)
    if start >= 0:
        line_end = css.find('\n', start)
        css = _without_block(css, css[start:line_end], layouts.HEADER_CLOSE)
    if not rules:
        return css
    block = f'{layouts.HEADER_OPEN}{slug} ---- */\n{rules}\n{layouts.HEADER_CLOSE}\n'
    return _insert_block_before(css, block, (layouts.HERO_PREFIX, COMP_OPEN.split('{}')[0]))


def apply_header(root, slug, catalogue=CATALOGUE):
    """Apply a header layout to the project at `root`. Only the stylesheet changes: the layouts are pure CSS on the
    markup of src/partials/header.html. Applying the default layout (`bar`) gives back the stylesheet without it."""
    rules, _ = read_header(slug, catalogue)
    root = Path(root).resolve()
    css_path = root / 'src' / 'css' / 'site.css'
    _assert_safe_project_paths(root, [css_path])
    try:
        css = css_path.read_text(encoding='utf-8')
    except OSError as exc:
        raise Problem(f'cannot read src/css/site.css: {exc}') from exc
    updated = header_css(css, slug, rules)
    report = accessibility.audit_stylesheet(updated, source=f'header {slug}')
    if not report.passed:
        raise Problem(accessibility.format_failures(report, source=f'header {slug}'))
    if updated == css:
        return []
    _write_transaction([(css_path, updated)])
    return [css_path]


HERO_SLOT = '<!-- hero content -->'
# What a hero layout's `requires:` field asks of the owner's material before the layout may be proposed.
HERO_REQUIREMENTS = {'photo': 'a real photograph of the business', 'facts': 'two or three confirmed short facts'}
HERO_SAMPLE = '<!-- hero sample -->'


def read_hero(slug, catalogue=CATALOGUE):
    """(template, rules, fields) of a hero layout. The template is the inside of the hero section, with
    `<!-- hero content -->` where the page's own hero text goes and `<!-- hero sample -->` before sample parts."""
    text = catalogue_file('heroes', slug, '.html', catalogue)
    fields = header(text)
    if fields.get('hero') != slug:
        raise Problem(f'heroes/{slug}.html must declare hero: {slug}')
    template = HEADER_RE.sub('', text, count=1).strip('\n')
    if template.count(HERO_SLOT) != 1:
        raise Problem(f'heroes/{slug}.html must contain "{HERO_SLOT}" exactly once')
    css_path = catalogue / 'heroes' / f'{slug}.css'
    rules = HEADER_RE.sub('', css_path.read_text(encoding='utf-8'), count=1).strip() if css_path.is_file() else ''
    if bool(rules) == (slug == layouts.DEFAULT_HERO):
        raise Problem(f'heroes/{slug}: only the default hero ({layouts.DEFAULT_HERO}) has no CSS')
    return template, rules, fields


class _Children(HTMLParser):
    """The direct child elements of a fragment: (start, end, classes) offsets into the source."""

    def __init__(self, source):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.line_starts = [0] + [i + 1 for i, char in enumerate(source) if char == '\n']
        self.depth = 0
        self.children = []

    def _offset(self):
        line, column = self.getpos()
        return self.line_starts[line - 1] + column

    def handle_starttag(self, tag, attrs):
        if self.depth == 0:
            self.children.append({'tag': tag, 'start': self._offset(), 'end': None,
                                  'classes': (dict(attrs).get('class') or '').split(),
                                  'open_end': self._offset() + len(self.get_starttag_text() or '')})
        if tag not in _SectionLocator.VOID:
            self.depth += 1
        elif self.depth == 0:
            self.children[-1]['end'] = self.children[-1]['open_end']

    def handle_startendtag(self, tag, attrs):
        if self.depth == 0:
            start = self._offset()
            end = start + len(self.get_starttag_text() or '')
            self.children.append({'tag': tag, 'start': start, 'end': end, 'open_end': end,
                                  'classes': (dict(attrs).get('class') or '').split()})

    def handle_endtag(self, tag):
        if tag in _SectionLocator.VOID:
            return
        self.depth -= 1
        if self.depth == 0 and self.children:
            end = self.source.find('>', self._offset())
            self.children[-1]['end'] = len(self.source) if end < 0 else end + 1
            self.children[-1]['close_start'] = self._offset()


def _reindent(block, indent, step):
    """Dedent `block` and indent it to `indent`, turning each 4 spaces of catalogue indentation into `step`."""
    lines = block.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    margin = min((len(line) - len(line.lstrip(' ')) for line in lines if line.strip()), default=0)
    out = []
    for line in lines:
        if not line.strip():
            out.append('')
            continue
        line = line[margin:]
        extra = len(line) - len(line.lstrip(' '))
        out.append(indent + step * (extra // 4) + ' ' * (extra % 4) + line.lstrip(' '))
    return '\n'.join(out)


def _hero_parts(section):
    """(opening tag, content, left out): the page's own hero text and whatever a previous layout had added."""
    opening = re.match(r'<section\b[^>]*>', section)
    if not opening or not section.rstrip().endswith('</section>'):
        raise Problem('the hero must be a complete <section id="hero"> … </section> on lines of its own')
    inner = section[opening.end():section.rstrip().rfind('</section>')]
    parser = _Children(inner)
    try:
        parser.feed(inner)
        parser.close()
    except Exception as exc:
        raise Problem(f'could not read the hero section: {exc}') from exc
    wrapper = next((child for child in parser.children if 'hero-text' in child['classes']), None)
    if wrapper is None:
        return opening.group(0), inner, ''
    if wrapper.get('close_start') is None:
        raise Problem('the hero-text block of the hero is not closed')
    content = inner[wrapper['open_end']:wrapper['close_start']]
    left_out = inner[:wrapper['start']] + inner[wrapper['end']:]
    left_out = re.sub(r'<!--\s*SAMPLE COPY:.*?-->', '', left_out, flags=re.S).strip()
    return opening.group(0), content, left_out


def hero_html(section, slug, template, indent, step):
    """The hero `section` rebuilt with the layout `slug`: same opening attributes and text, new structure."""
    opening, content, left_out = _hero_parts(section)
    classes_match = re.search(r'\bclass=(["\'])(.*?)\1', opening)
    classes = [c for c in (classes_match.group(2).split() if classes_match else []) if not c.startswith('hero--')]
    if slug != layouts.DEFAULT_HERO:
        classes.append(f'hero--{slug}')
    if classes_match:
        opening = opening[:classes_match.start(2)] + ' '.join(classes) + opening[classes_match.end(2):]
    else:
        opening = opening[:-1] + f' class="{" ".join(classes)}">'
    body_indent = indent + step
    slot_line = next(line for line in template.splitlines() if HERO_SLOT in line)
    slot_depth = (len(slot_line) - len(slot_line.lstrip(' '))) // 4
    body = _reindent(template, body_indent, step)
    text = _reindent(content, body_indent + step * slot_depth, step)
    body = re.sub(r'(?m)^[ \t]*' + re.escape(HERO_SLOT) + r'$', lambda _m: text, body, count=1)
    notice = (f'<!-- SAMPLE COPY: hero {slug}; replace the sample facts or the stand-in photograph and its alt text '
              f'with confirmed content, then remove this comment. -->')
    body = body.replace(HERO_SAMPLE, notice)
    return f'{opening}\n{body}\n{indent}</section>', left_out


def _used_heroes(root, replaced=None):
    """Hero layouts used by the source pages, with `replaced` = (page path, new text) standing in for one page."""
    used = set()
    for page in sorted((Path(root) / 'src' / 'pages').rglob('*.html')):
        text = replaced[1] if replaced and page == replaced[0] else page.read_text(encoding='utf-8')
        used.update(re.findall(r'class="[^"]*\bhero--([a-z0-9-]+)', text))
    return used


def hero_layout_css(css, used, catalogue=CATALOGUE):
    """`css` with exactly one block per hero layout in `used`, in catalogue order, before the compositions."""
    for slug in names('heroes', catalogue):
        opening, closing = layouts.HERO_OPEN.format(slug), layouts.HERO_CLOSE.format(slug)
        if css.count(opening) > 1 or css.count(opening) != css.count(closing):
            raise Problem(f'src/css/site.css has malformed or duplicated markers for hero layout "{slug}"')
        css = _without_block(css, opening, closing)
    for slug in sorted(used, key=names('heroes', catalogue).index):
        rules = read_hero(slug, catalogue)[1]
        block = f'{layouts.HERO_OPEN.format(slug)}\n{rules}\n{layouts.HERO_CLOSE.format(slug)}\n'
        css = _insert_block_before(css, block, (COMP_OPEN.split('{}')[0],))
    return css


def _is_hero_sample(left_out, catalogue=CATALOGUE):
    """Whether what a layout drops is only the untouched sample part of a catalogue hero layout."""
    squeeze = lambda value: re.sub(r'\s+', ' ', value).strip()  # noqa: E731
    for slug in names('heroes', catalogue):
        template = read_hero(slug, catalogue)[0]
        if HERO_SAMPLE not in template:
            continue
        sample = template.split(HERO_SAMPLE, 1)[1]
        languages = ['en', *(path.stem for path in (catalogue / 'samples').glob('*.json'))]
        if squeeze(left_out) in (squeeze(localize_sample(sample, language, catalogue)) for language in languages):
            return True
    return False


def apply_hero(root, slug, page, catalogue=CATALOGUE, drop=False):
    """Give the section with id="hero" of `page` the hero layout `slug`, keeping its text and its attributes.

    The eyebrow, heading, lead and buttons written for the business stay as they are; only the structure around
    them changes. Sample parts of the new layout (a stand-in photograph, sample facts) are marked SAMPLE COPY.
    Returns (written paths, left out): what a previous layout had added beside the text and the new one drops; a
    part that is no longer the untouched catalogue sample is only dropped with `drop`."""
    root = Path(root).resolve()
    template = localize_sample(read_hero(slug, catalogue)[0], site_language(root), catalogue)
    pages_path = root / 'src' / 'pages'
    candidate = Path(page)
    candidate = candidate if candidate.is_absolute() else root / candidate
    css_path = root / 'src' / 'css' / 'site.css'
    _assert_safe_project_paths(root, [candidate, css_path])
    _assert_safe_source_tree(root)
    try:
        page_path = candidate.resolve(strict=True)
    except OSError as exc:
        raise Problem(f'cannot read the page: {exc}') from exc
    if not page_path.is_relative_to(pages_path) or page_path.suffix.lower() != '.html' or not page_path.is_file():
        raise Problem('the target page must be an existing .html file inside src/pages/')
    text = page_path.read_text(encoding='utf-8')
    css = css_path.read_text(encoding='utf-8')
    if len(re.findall(r'\bid=["\']hero["\']', text)) != 1:
        raise Problem(f'{page_path.name} must have exactly one element with id="hero"')
    start, end = _section_range(text, 'hero')
    if not re.match(r'<section\b[^>]*\bid=["\']hero["\']', text[start:end]):
        raise Problem('id="hero" must be on the <section> element itself')
    line_start = text.rfind('\n', 0, start) + 1
    indent = text[line_start:start]
    if indent.strip():
        raise Problem('the hero section must start on a line of its own')
    first_child = re.search(r'\n([ \t]+)\S', text[start:end])
    step = first_child.group(1)[len(indent):] if first_child and len(first_child.group(1)) > len(indent) else '  '
    opening = re.match(r'<section\b[^>]*>', text[start:end]).group(0)
    current = re.search(r'\bhero--([a-z0-9-]+)', opening)
    if (current.group(1) if current else layouts.DEFAULT_HERO) == slug:
        section, left_out = text[start:end], ''     # already this layout: keep the page, only make sure of the CSS
    else:
        section, left_out = hero_html(text[start:end], slug, template, indent, step)
    if left_out and not drop and not _is_hero_sample(left_out, catalogue):
        raise Problem('the hero has content beside its text that the new layout has no place for (a photograph '
                      'or facts already written for the business). Keep the layout, move that content elsewhere, '
                      f'or pass --drop to leave it out:\n{left_out}')
    updated = text[:start] + section + text[end:]
    new_css = hero_layout_css(css, _used_heroes(root, (page_path, updated)), catalogue)
    report = accessibility.audit_stylesheet(new_css, source=f'hero {slug}')
    if not report.passed:
        raise Problem(accessibility.format_failures(report, source=f'hero {slug}'))
    writes = [(path, new) for path, new, old in ((page_path, updated, text), (css_path, new_css, css)) if new != old]
    _write_transaction(writes)
    return [path for path, _ in writes], left_out


def composition_section_id(slug, catalogue=CATALOGUE):
    """The HTML id of a composition's section (the id `--after` can name once it is on the page)."""
    match = re.search(r'<section\b[^>]*\bid=["\']([^"\']+)["\']', read_composition(slug, catalogue)[0])
    if not match:
        raise Problem(f'compositions/{slug}.html must have an id on its <section>')
    return match.group(1)


def sample_words(language, catalogue=CATALOGUE):
    """{English sample text: its translation} for a site's language, from samples/<language>.json; {} without one."""
    path = catalogue / 'samples' / f'{(language or "en").split("-")[0].lower()}.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}


def localize_sample(markup, language, catalogue=CATALOGUE):
    """Catalogue markup with its sample text, alternative text and labels in the site's language."""
    words = sample_words(language, catalogue)
    if not words:
        return markup
    markup = re.sub(r'>([^<>]+)<', lambda m: '>' + m.group(1).replace(
        m.group(1).strip(), words.get(m.group(1).strip(), m.group(1).strip())) + '<' if m.group(1).strip() else m.group(0),
        markup)
    return re.sub(r'\b(alt|aria-label)="([^"]*)"', lambda m: f'{m.group(1)}="{words.get(m.group(2), m.group(2))}"', markup)


def site_language(root):
    """The `language` of site.json, or `en` when it cannot be read (the commands report that on their own)."""
    try:
        config = json.loads((Path(root) / 'src' / 'data' / 'site.json').read_text(encoding='utf-8'))
        return str(config.get('language') or 'en')
    except (OSError, ValueError, AttributeError):
        return 'en'


def read_composition(slug, catalogue=CATALOGUE):
    """(HTML without its header comment, CSS) of a composition."""
    html = catalogue_file('compositions', slug, '.html', catalogue)
    css = catalogue_file('compositions', slug, '.css', catalogue)
    fields = header(html)
    if fields.get('composition') != slug:
        raise Problem(f'compositions/{slug}.html must declare composition: {slug}')
    if not html or not css:
        raise Problem(f'compositions/{slug} must contain both HTML and CSS')
    return HEADER_RE.sub('', html, count=1).strip(), css.strip()


class _SectionLocator(HTMLParser):
    """Find the section containing a unique HTML id without rewriting the source markup."""
    VOID = frozenset(('area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta',
                      'param', 'source', 'track', 'wbr'))

    def __init__(self, source, wanted_id):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.wanted_id = wanted_id
        self.line_starts = [0]
        self.line_starts.extend(i + 1 for i, char in enumerate(source) if char == '\n')
        self.stack = []
        self.matches = 0
        self.sections = []

    def _offset(self):
        line, column = self.getpos()
        return self.line_starts[line - 1] + column

    def _record_target(self, tag, attrs, frame):
        attributes = dict(attrs)
        if attributes.get('id') != self.wanted_id:
            return
        self.matches += 1
        section = frame if tag == 'section' else next(
            (item for item in reversed(self.stack) if item['tag'] == 'section'), None)
        if section is not None:
            self.sections.append(section)

    def handle_starttag(self, tag, attrs):
        start = self._offset()
        frame = {'tag': tag.lower(), 'start': start, 'end': None}
        self._record_target(tag.lower(), attrs, frame)
        if tag.lower() not in self.VOID:
            self.stack.append(frame)
        elif frame in self.sections:
            frame['end'] = start + len(self.get_starttag_text() or '')

    def handle_startendtag(self, tag, attrs):
        start = self._offset()
        frame = {'tag': tag.lower(), 'start': start, 'end': start + len(self.get_starttag_text() or '')}
        self._record_target(tag.lower(), attrs, frame)
        if frame in self.sections:
            self.sections[-1] = frame

    def handle_endtag(self, tag):
        tag = tag.lower()
        end_start = self._offset()
        end = self.source.find('>', end_start)
        end = len(self.source) if end < 0 else end + 1
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]['tag'] == tag:
                frame = self.stack[index]
                del self.stack[index:]
                frame['end'] = end
                break


def _section_range(text, element_id):
    if not element_id or any(char.isspace() for char in element_id):
        raise Problem('the insertion anchor must be one non-empty HTML id')
    parser = _SectionLocator(text, element_id)
    try:
        parser.feed(text)
        parser.close()
    except Exception as exc:
        raise Problem(f'could not inspect HTML around id "{element_id}": {exc}') from exc
    if parser.matches != 1:
        detail = 'not found' if parser.matches == 0 else f'found {parser.matches} times'
        raise Problem(f'insertion anchor id "{element_id}" must exist exactly once ( {detail} )')
    if len(parser.sections) != 1 or parser.sections[0].get('end') is None:
        raise Problem(f'id "{element_id}" must be inside a complete <section> element')
    section = parser.sections[0]
    return section['start'], section['end']


def _indent_block(html, indent):
    return '\n'.join(indent + line if line else line for line in html.splitlines())


def _insert_before_main(text, html):
    if text.count('</main>') != 1:
        raise Problem('the page must have exactly one </main> to know where to add the section')
    match = re.search(r'(?m)^([ \t]*)</main\s*>', text, re.I)
    if not match:
        raise Problem('the page must have </main> on a line of its own to know where to add the section')
    indent = match.group(1)
    block = _indent_block(html, indent)
    return text[:match.start()] + block + '\n' + text[match.start():]


def _insert_relative_to_section(text, html, element_id, after=False):
    start, end = _section_range(text, element_id)
    line_start = text.rfind('\n', 0, start) + 1
    prefix = text[line_start:start]
    if prefix.strip():
        raise Problem(f'the section containing id "{element_id}" must start on its own line')
    indent = prefix
    block = _indent_block(html, indent)
    if not after:
        # Insert at the start of the target section's line, keeping its original indentation.
        return text[:line_start] + block + '\n' + text[line_start:]

    # Insert after the section's closing line, not merely after the nested element carrying the id.
    line_end = text.find('\n', end)
    if line_end < 0:
        if text[end:].strip():
            raise Problem(f'the section containing id "{element_id}" must end on its own line')
        return text.rstrip() + '\n' + block + '\n'
    if text[end:line_end].strip():
        raise Problem(f'the section containing id "{element_id}" must end on its own line')
    return text[:line_end + 1] + block + '\n' + text[line_end + 1:]


VARIANT_MARK = '/* variant: {} */'


def read_variant(slug, variant, catalogue=CATALOGUE):
    """(rules, fields) of a composition variant: compositions/variants/<slug>/<variant>.css."""
    available = list(layouts.variant_shapes(slug, catalogue))
    if variant not in available:
        listed = ', '.join(available) if available else 'none: it has one form only'
        raise Problem(f'the {slug} composition has no "{variant}" variant (its variants: {listed})')
    text = (catalogue / 'compositions' / 'variants' / slug / f'{variant}.css').read_text(encoding='utf-8')
    fields = header(text)
    if fields.get('variant') != variant or fields.get('shape') not in layouts.SHAPES:
        raise Problem(f'compositions/variants/{slug}/{variant}.css must declare variant: {variant} and a known shape')
    return HEADER_RE.sub('', text, count=1).strip(), fields


def _used_variants(root, slug, replaced=None):
    """Variants of `slug` used by the source pages, with `replaced` = (page path, new text) standing in for one."""
    used = set()
    pages = Path(root) / 'src' / 'pages'
    for page in sorted(pages.rglob('*.html')) if pages.is_dir() else ():
        text = replaced[1] if replaced and page == replaced[0] else page.read_text(encoding='utf-8')
        used.update(re.findall(r'class="[^"]*\b%s--([a-z0-9-]+)' % re.escape(slug), text))
    return used


def composition_css(css, slug, rules, used, catalogue=CATALOGUE):
    """`css` with the block of composition `slug`: its rules once, then the rules of each variant in `used`.

    A new block goes at the end of the stylesheet. An existing block keeps its own first part (the composition's
    rules, as the site may have adjusted them) and only its variant parts are rewritten."""
    opening, closing = COMP_OPEN.format(slug), COMP_CLOSE.format(slug)
    if css.count(opening) != css.count(closing) or css.count(opening) > 1:
        raise Problem(f'src/css/site.css has malformed or duplicated markers for composition "{slug}"')
    variants = ''.join(f'\n{VARIANT_MARK.format(name)}\n{read_variant(slug, name, catalogue)[0]}'
                       for name in sorted(used))
    if opening not in css:
        return css.rstrip('\n') + f'\n\n{opening}\n{rules}{variants}\n{closing}\n'
    start = css.index(opening) + len(opening)
    end = css.index(closing, start)
    own = css[start:end].split('\n' + VARIANT_MARK.split('{}')[0], 1)[0].rstrip('\n')
    return css[:start] + own + variants + '\n' + css[end:]


def _with_variant_class(opening_tag, slug, variant):
    """A section's opening tag with its `slug--*` class replaced by `slug--variant` (none for the default)."""
    found = re.search(r'\bclass=(["\'])(.*?)\1', opening_tag)
    if not found or slug not in found.group(2).split():
        raise Problem(f'the section must carry the class "{slug}" to take one of its variants')
    classes = [c for c in found.group(2).split() if not c.startswith(slug + '--')]
    if variant:
        classes.insert(classes.index(slug) + 1, f'{slug}--{variant}')
    return opening_tag[:found.start(2)] + ' '.join(classes) + opening_tag[found.end(2):]


def add_composition(root, slug, page=None, catalogue=CATALOGUE, before=None, after=None, variant=None):
    """Add CSS once and optionally insert marked HTML at a safe sibling position inside a page.

    With `variant`, the section takes the class `<slug>--<variant>` and the variant's rules join the composition's
    block in the stylesheet."""
    if before and after:
        raise Problem('use either --before or --after, not both')
    if (before or after) and page is None:
        raise Problem('--before and --after require --page')
    html, rules = read_composition(slug, catalogue)
    if variant is not None:
        read_variant(slug, variant, catalogue)
        opening_tag = re.match(r'<section\b[^>]*>', html)
        html = _with_variant_class(opening_tag.group(0), slug, variant) + html[opening_tag.end():]
    notice = (f'<!-- SAMPLE COPY: composition {slug}; replace all sample text, links and image placeholders '
              f'with confirmed content, then remove this comment. -->')
    root = Path(root).resolve()
    html = notice + '\n' + localize_sample(html, site_language(root), catalogue)
    css_path = root / 'src' / 'css' / 'site.css'
    _assert_safe_project_paths(root, [css_path])
    try:
        css = css_path.read_text(encoding='utf-8')
    except OSError as exc:
        raise Problem(f'cannot read src/css/site.css: {exc}') from exc

    writes = []
    replaced = None
    if page is not None:
        root_path = root
        pages_path = root_path / 'src' / 'pages'
        candidate = Path(page)
        candidate = candidate if candidate.is_absolute() else root_path / candidate
        _assert_safe_project_paths(root_path, [candidate])
        try:
            page_path = candidate.resolve(strict=True)
        except OSError as exc:
            raise Problem(f'cannot read the page: {exc}') from exc
        if not page_path.is_relative_to(pages_path) or page_path.suffix.lower() != '.html' or not page_path.is_file():
            raise Problem('the target page must be an existing .html file inside src/pages/')
        try:
            text = page_path.read_text(encoding='utf-8')
        except OSError as exc:
            raise Problem(f'cannot read the page: {exc}') from exc
        if re.search(r'\bid=["\']%s["\']' % re.escape(f'{slug}-title'), text):
            raise Problem(f'{page_path.name} already has the {slug} composition (id "{slug}-title"); '
                          'add it once and edit it, or change its ids by hand')
        if before or after:
            element_id = before or after
            updated = _insert_relative_to_section(text, html, element_id, after=bool(after))
        else:
            updated = _insert_before_main(text, html)
        replaced = (page_path, updated)

    used = _used_variants(root, slug, replaced) | ({variant} if variant and page is None else set())
    new_css = composition_css(css, slug, rules, used, catalogue)
    if new_css != css:
        writes.append((css_path, new_css))
    if replaced:
        writes.append(replaced)
    _write_transaction(writes)
    return [path for path, _ in writes], html


def set_variant(root, slug, variant, page, catalogue=CATALOGUE):
    """Give the section of composition `slug` (its section with id="<slug>") on `page` another variant.

    `variant` None (or `default`) gives the section back its own form. Only the class changes: the words, links
    and pictures of the section are kept. The stylesheet keeps the rules of every variant still in use."""
    _, rules = read_composition(slug, catalogue)
    if variant == 'default':
        variant = None
    if variant is not None:
        read_variant(slug, variant, catalogue)
    root = Path(root).resolve()
    css_path = root / 'src' / 'css' / 'site.css'
    candidate = Path(page)
    candidate = candidate if candidate.is_absolute() else root / candidate
    _assert_safe_project_paths(root, [css_path, candidate])
    _assert_safe_source_tree(root)
    try:
        page_path = candidate.resolve(strict=True)
        text = page_path.read_text(encoding='utf-8')
        css = css_path.read_text(encoding='utf-8')
    except OSError as exc:
        raise Problem(f'cannot read the page or the stylesheet: {exc}') from exc
    if not page_path.is_relative_to(root / 'src' / 'pages'):
        raise Problem('the target page must be an existing .html file inside src/pages/')
    if COMP_OPEN.format(slug) not in css:
        raise Problem(f'src/css/site.css has no {slug} composition: add it first with design.py add {slug}')
    start, end = _section_range(text, slug)
    opening = re.match(r'<section\b[^>]*>', text[start:end])
    updated = text[:start] + _with_variant_class(opening.group(0), slug, variant) + text[start + opening.end():]
    new_css = composition_css(css, slug, rules, _used_variants(root, slug, (page_path, updated)), catalogue)
    writes = [(path, new) for path, new, old in ((page_path, updated, text), (css_path, new_css, css)) if new != old]
    _write_transaction(writes)
    return [path for path, _ in writes]


def remove_composition(root, slug, catalogue=CATALOGUE):
    """Remove a composition's CSS transactionally and return pages that still use its classes."""
    read_composition(slug, catalogue)
    root = Path(root).resolve()
    css_path = root / 'src' / 'css' / 'site.css'
    _assert_safe_project_paths(root, [css_path])
    _assert_safe_source_tree(root)
    css = css_path.read_text(encoding='utf-8')
    opening, closing = COMP_OPEN.format(slug), COMP_CLOSE.format(slug)
    if css.count(opening) != 1 or css.count(closing) != 1:
        raise Problem(f'site.css must have exactly one complete {slug} composition block')
    updated = _without_block(css, opening, closing)
    _write_transaction([(css_path, updated)])
    used = re.compile(r'class="[^"]*\b%s(?:-[\w-]+)?\b' % re.escape(slug))
    return [p for p in sorted((root / 'src').rglob('*.html')) if used.search(p.read_text(encoding='utf-8'))]

def blueprint_names(catalogue=CATALOGUE):
    """Return the sorted names of the JSON page blueprints."""
    return sorted(path.stem for path in (catalogue / 'blueprints').glob('*.json'))


def _blueprint_string_list(data, key, path):
    value = data.get(key)
    if not isinstance(value, list) or not value or any(not isinstance(item, str) or not item.strip()
                                                       for item in value):
        raise Problem(f'{path}: "{key}" must be a non-empty array of strings')
    return value


def read_blueprint(slug, catalogue=CATALOGUE):
    """Load and validate a declarative page blueprint and all catalogue references it uses."""
    if not SLUG.fullmatch(slug or ''):
        raise Problem(f'"{slug}" is not a valid blueprint name')
    path = catalogue / 'blueprints' / f'{slug}.json'
    if not path.is_file():
        raise Problem(f'there is no blueprint "{slug}". Available: {", ".join(blueprint_names(catalogue))}')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise Problem(f'blueprints/{slug}.json cannot be read as valid UTF-8 JSON: {exc}') from exc
    if not isinstance(data, dict):
        raise Problem(f'blueprints/{slug}.json must contain a JSON object')

    required_keys = {'version', 'name', 'summary', 'for', 'primary_goal', 'primary_action', 'action_options',
                     'entity', 'theme_suggestions', 'header_options', 'hero_options', 'sections', 'avoid'}
    missing = sorted(required_keys - set(data))
    unknown = sorted(set(data) - required_keys)
    if missing:
        raise Problem(f'blueprints/{slug}.json is missing: {", ".join(missing)}')
    if unknown:
        raise Problem(f'blueprints/{slug}.json has unknown properties: {", ".join(unknown)}')
    if type(data['version']) is not int or data['version'] != 1:
        raise Problem(f'blueprints/{slug}.json has unsupported version {data["version"]!r}; expected 1')
    if data['name'] != slug:
        raise Problem(f'blueprints/{slug}.json must declare name: {slug}')
    for key in ('summary', 'primary_goal'):
        if not isinstance(data[key], str) or not data[key].strip():
            raise Problem(f'blueprints/{slug}.json: "{key}" must be a non-empty string')
    _blueprint_string_list(data, 'for', path)
    _blueprint_string_list(data, 'avoid', path)

    themes = _blueprint_string_list(data, 'theme_suggestions', path)
    available_themes = set(names('themes', catalogue))
    unknown_themes = sorted(set(themes) - available_themes)
    if unknown_themes:
        raise Problem(f'blueprints/{slug}.json refers to unknown themes: {", ".join(unknown_themes)}')

    _catalogue_options(data, 'header_options', 'headers', path, catalogue)
    _catalogue_options(data, 'hero_options', 'heroes', path, catalogue)

    action = data['primary_action']
    action_keys = {'kind', 'label', 'placement', 'description'}
    if not isinstance(action, dict) or set(action) != action_keys:
        raise Problem(f'blueprints/{slug}.json: "primary_action" must contain exactly {", ".join(sorted(action_keys))}')
    if action.get('kind') not in ACTIONS:
        raise Problem(f'blueprints/{slug}.json: primary_action.kind is not supported')
    options = data['action_options']
    if not isinstance(options, list) or not options:
        raise Problem(f'blueprints/{slug}.json: "action_options" must be a non-empty list')
    for option in options:
        if (not isinstance(option, dict) or set(option) != {'kind', 'label'} or option['kind'] not in ACTIONS
                or not isinstance(option['label'], str) or not option['label'].strip()):
            raise Problem(f'blueprints/{slug}.json: each action option needs a supported "kind" and a "label" '
                          f'(kinds: {", ".join(ACTIONS)})')
    option_kinds = [option['kind'] for option in options]
    if len(set(option_kinds)) != len(option_kinds):
        raise Problem(f'blueprints/{slug}.json: an action kind is repeated in "action_options"')
    if action['kind'] not in option_kinds:
        raise Problem(f'blueprints/{slug}.json: primary_action.kind must be one of its action_options')
    entity = data['entity']
    if (not isinstance(entity, dict) or set(entity) != {'template', 'types'}
            or not (ENTITY_TEMPLATES / f'{entity.get("template")}.json').is_file()
            or not isinstance(entity['types'], list) or not entity['types']
            or not all(isinstance(t, str) and SCHEMA_TYPE.fullmatch(t) for t in entity['types'])):
        raise Problem(f'blueprints/{slug}.json: "entity" needs an existing "template" '
                      f'({", ".join(entity_template_names())}) and a list of Schema.org "types"')
    if action.get('placement') not in ('hero-and-end', 'end'):
        raise Problem(f'blueprints/{slug}.json: primary_action.placement must be hero-and-end or end')
    for key in ('label', 'description'):
        if not isinstance(action.get(key), str) or not action[key].strip():
            raise Problem(f'blueprints/{slug}.json: primary_action.{key} must be a non-empty string')

    sections = data['sections']
    if not isinstance(sections, list) or len(sections) < 3:
        raise Problem(f'blueprints/{slug}.json: "sections" must contain at least a hero, content and conversion section')
    seen_ids, seen_compositions = set(), set()
    kinds = []
    section_keys = {'id', 'kind', 'required', 'purpose', 'composition', 'label', 'include_if', 'omit_if'}
    for index, section in enumerate(sections, 1):
        where = f'blueprints/{slug}.json sections[{index - 1}]'
        if not isinstance(section, dict):
            raise Problem(f'{where} must be an object')
        extra = sorted(set(section) - section_keys)
        missing_section = sorted({'id', 'kind', 'required', 'purpose'} - set(section))
        if extra or missing_section:
            details = []
            if missing_section:
                details.append('missing ' + ', '.join(missing_section))
            if extra:
                details.append('unknown ' + ', '.join(extra))
            raise Problem(f'{where}: ' + '; '.join(details))
        section_id = section['id']
        if not isinstance(section_id, str) or not SLUG.fullmatch(section_id):
            raise Problem(f'{where}: "id" must be a lowercase slug')
        if section_id in seen_ids:
            raise Problem(f'{where}: duplicate section id "{section_id}"')
        seen_ids.add(section_id)
        kind = section['kind']
        kinds.append(kind)
        if kind not in ('hero', 'composition', 'custom', 'conversion'):
            raise Problem(f'{where}: unsupported kind {kind!r}')
        if not isinstance(section['required'], bool):
            raise Problem(f'{where}: "required" must be true or false')
        if not isinstance(section['purpose'], str) or not section['purpose'].strip():
            raise Problem(f'{where}: "purpose" must be a non-empty string')
        for condition_key in ('include_if', 'omit_if'):
            if condition_key in section:
                conditions = section[condition_key]
                if not isinstance(conditions, list) or any(not isinstance(item, str) or not item.strip()
                                                           for item in conditions):
                    raise Problem(f'{where}: "{condition_key}" must be an array of non-empty strings')
        if kind == 'composition':
            composition = section.get('composition')
            if not isinstance(composition, str) or not SLUG.fullmatch(composition):
                raise Problem(f'{where}: composition sections need a valid "composition" name')
            if composition in seen_compositions:
                raise Problem(f'{where}: composition "{composition}" is repeated; its HTML ids would collide')
            seen_compositions.add(composition)
            read_composition(composition, catalogue)
            if 'label' in section:
                raise Problem(f'{where}: composition sections must not declare "label"')
        elif kind == 'custom':
            if 'composition' in section:
                raise Problem(f'{where}: custom sections must not declare "composition"')
            if not isinstance(section.get('label'), str) or not section['label'].strip():
                raise Problem(f'{where}: custom sections need a non-empty "label"')
        else:
            if 'composition' in section or 'label' in section:
                raise Problem(f'{where}: {kind} sections must not declare "composition" or "label"')
            if 'include_if' in section or 'omit_if' in section:
                raise Problem(f'{where}: {kind} sections cannot have include_if or omit_if conditions')

    if kinds.count('hero') != 1 or kinds[0] != 'hero':
        raise Problem(f'blueprints/{slug}.json must begin with exactly one hero section')
    if kinds.count('conversion') != 1 or kinds[-1] != 'conversion':
        raise Problem(f'blueprints/{slug}.json must end with exactly one conversion section')
    if any(kind in ('hero', 'conversion') for kind in kinds[1:-1]):
        raise Problem(f'blueprints/{slug}.json hero and conversion sections must be at the beginning and end')
    if sections[0]['required'] is not True or sections[-1]['required'] is not True:
        raise Problem(f'blueprints/{slug}.json hero and conversion sections must be required')
    return data


def _catalogue_options(data, key, kind, path, catalogue):
    """A blueprint's ordered, unique list of `kind` names (header or hero layouts) that exist in the catalogue."""
    options = _blueprint_string_list(data, key, path)
    if len(set(options)) != len(options):
        raise Problem(f'blueprints/{path.name}: "{key}" repeats a name')
    unknown = sorted(set(options) - set(names(kind, catalogue)))
    if unknown:
        raise Problem(f'blueprints/{path.name} refers to unknown {kind}: {", ".join(unknown)}')
    return options


def validate_blueprints(catalogue=CATALOGUE):
    """Validate every blueprint and the themes/compositions it references."""
    names_found = blueprint_names(catalogue)
    if not names_found:
        raise Problem('the shared catalogue contains no JSON blueprints under blueprints/')
    for slug in names_found:
        read_blueprint(slug, catalogue)
    return names_found


def show_blueprint(slug, output_format='text', catalogue=CATALOGUE):
    """Render a validated blueprint as concise text or machine-readable JSON."""
    data = read_blueprint(slug, catalogue)
    if output_format == 'json':
        return json.dumps(data, ensure_ascii=False, indent=2)
    lines = [f'Blueprint: {data["name"]}', f'Purpose: {data["primary_goal"]}',
             'For: ' + ', '.join(data['for']), 'Suggested themes: ' + ', '.join(data['theme_suggestions']),
             'Header layouts: ' + ', '.join(data['header_options']),
             'Hero layouts: ' + ', '.join(data['hero_options']),
             f'Primary action: {data["primary_action"]["label"]} '
             f'({data["primary_action"]["kind"]}; {data["primary_action"]["placement"]})',
             '', 'Page structure:']
    for index, section in enumerate(data['sections'], 1):
        status = 'required' if section['required'] else 'conditional'
        name = section.get('composition') or section.get('label') or section['kind']
        lines.append(f'{index:02d}. {section["kind"].upper()} — {name} [{status}]')
        lines.append(f'    {section["purpose"]}')
        for condition in section.get('include_if', []):
            lines.append(f'    Include when: {condition}')
        for condition in section.get('omit_if', []):
            lines.append(f'    Omit when: {condition}')
    lines.extend(['', 'Avoid:'])
    lines.extend(f'- {item}' for item in data['avoid'])
    lines.extend(['', 'This blueprint is a planning guide, not an HTML template. Keep only sections supported by confirmed content.'])
    return '\n'.join(lines)


def entity_template_names():
    return sorted(path.stem for path in ENTITY_TEMPLATES.glob('*.json'))


def parse_omissions(items):
    """`["gallery=no photos yet", ...]` -> {"gallery": "no photos yet"}; every item needs an id and a reason."""
    omitted = {}
    for item in items or []:
        section_id, _, reason = str(item).partition('=')
        if not section_id.strip() or not reason.strip():
            raise Problem(f'--omit "{item}" needs a section id and a reason: --omit gallery="no photos yet"')
        omitted[section_id.strip()] = reason.strip()
    return omitted


def route_status(action_kind, config):
    """Which site.json keys can carry the action's route, and which of them the project already sets."""
    _need, keys = ACTIONS[action_kind]
    if config is None:
        return list(keys), None
    return list(keys), [key for key in keys if str(config.get(key) or '').strip()]


def build_design_plan(blueprint_slug, theme_slug=None, catalogue=CATALOGUE, action=None, omit=None, config=None,
                      schema_type=None, header_slug=None, hero_slug=None, material=()):
    """Resolve a blueprint into one ordered theme + section plan for an AI author.

    This is deliberately read-only. It combines existing catalogue contracts; it does not generate HTML,
    select facts, decide whether optional evidence exists, or modify the target site. `action` chooses one of the
    blueprint's action options (the owner's real conversion, not the blueprint's default); `omit` maps the ids
    of conditional sections left out to the reason, so the proposal can show them; `config` (site.json) lets the
    plan say whether the action's route already exists; `schema_type` is the Schema.org type that matches the
    owner's activity. Without it the entity command leaves the type for the agent to choose: the first type of
    the list is not a default (a bar is not a Restaurant).
    """
    import looks
    blueprint = read_blueprint(blueprint_slug, catalogue)
    options = {option['kind']: option for option in blueprint['action_options']}
    if action is not None and action not in options:
        raise Problem(f'the {blueprint_slug} blueprint has no "{action}" action. Its options: {", ".join(options)}')
    if schema_type is not None and schema_type not in blueprint['entity']['types']:
        if not re.fullmatch(r'[A-Z][A-Za-z]+', schema_type):
            raise Problem(f'"{schema_type}" is not a Schema.org type name (e.g. BarOrPub)')
    omitted = omit or {}
    section_ids = {section['id']: section for section in blueprint['sections']}
    for section_id in omitted:
        if section_id not in section_ids:
            raise Problem(f'--omit {section_id}: the blueprint has no such section ({", ".join(section_ids)})')
        if section_ids[section_id]['required']:
            raise Problem(f'--omit {section_id}: that section is required')
    suggestions = list(blueprint['theme_suggestions'])
    selected_theme = suggestions[0] if theme_slug is None else theme_slug
    _, _, theme_fields, _ = _theme_metadata(selected_theme, catalogue)
    header_options = list(blueprint['header_options'])
    selected_header = header_options[0] if header_slug is None else header_slug
    header_selection = 'explicit-override' if header_slug else 'first-blueprint-option'
    hero = plan_hero(blueprint['hero_options'], hero_slug, material, catalogue)
    if header_slug is None and hero_slug is None and (selected_header, hero['name']) == layouts.GENERIC_LOOK:
        # The default header and hero together are the generic look: change the hero if another one is possible,
        # else the header. The owner can still ask for both with --header and --hero.
        other = plan_hero([name for name in blueprint['hero_options'] if name != layouts.DEFAULT_HERO],
                          None, material, catalogue)
        if other['selection'] == 'first-blueprint-option-met':
            other['options_in_preference_order'] = list(blueprint['hero_options'])
            other['selection'] = 'avoids-generic-look'
            hero = other
        elif len(header_options) > 1:
            selected_header = next(name for name in header_options if name != layouts.DEFAULT_HEADER)
            header_selection = 'avoids-generic-look'
    _, header_fields = read_header(selected_header, catalogue)

    planned_sections = []
    for order, source in enumerate(blueprint['sections'], 1):
        section = dict(source)
        section['order'] = order
        section['status'] = 'required' if source['required'] else 'conditional'
        if source['kind'] == 'hero':
            section['authoring'] = 'Write this section for the business; place the primary action here when requested.'
        elif source['kind'] == 'conversion':
            section['authoring'] = 'Write a final section using the real primary action and a confirmed contact route.'
        elif source['kind'] == 'custom':
            section['authoring'] = 'Write a bespoke semantic section; do not pretend it is a catalogue composition.'
        elif source['kind'] == 'composition':
            composition_html = catalogue_file('compositions', source['composition'], '.html', catalogue)
            composition_fields = header(composition_html)
            section['catalogue_use'] = composition_fields.get('use', '')
            section['catalogue_avoid'] = composition_fields.get('avoid', '')
            section['authoring'] = (
                f'Use the {source["composition"]} composition only when the conditions below are supported. '
                'Place it in this order relative to the preceding section.'
            )
        if source['id'] in omitted:
            section['status'] = 'omitted'
            section['omitted_because'] = omitted[source['id']]
        planned_sections.append(section)

    kept = [section for section in planned_sections if section['status'] != 'omitted' and section['kind'] != 'hero']
    hero_shape = read_hero(hero['name'], catalogue)[2].get('shape', 'text')
    after = 'hero'      # each composition goes after the previous one, so they stay in order above the conversion
    for section, form in zip(kept, layouts.choose_forms(kept, hero_shape, layouts.composition_shapes(catalogue))):
        section['shape'] = form['shape']
        if section['kind'] == 'composition':
            section['variant'] = form['variant']
            if form['variant']:
                section['variant_reason'] = form['reason']
            section['command'] = (f'python3 -B -I legible/design.py add {section["composition"]} --page src/pages/index.html'
                                  f' --after {after}' + (f' --variant {form["variant"]}' if form['variant'] else ''))
            after = composition_section_id(section['composition'], catalogue)
    signature = f'{selected_header} | {hero["name"]} | ' + (' '.join(s['shape'] for s in kept) or '-')

    if action is None:
        primary = dict(blueprint['primary_action'])
        primary['selection'] = 'blueprint-default'
    else:
        default = blueprint['primary_action']
        primary = {'kind': action, 'label': options[action]['label'], 'placement': default['placement'],
                   'description': f'Lead to {ACTIONS[action][0]}. Do not imply a route that does not exist.',
                   'selection': 'owner-confirmed'}
    keys, configured = route_status(primary['kind'], config)
    primary['route_keys'] = keys
    primary['route_configured'] = configured

    return {
        'plan_version': 1,
        'blueprint': {
            'name': blueprint['name'],
            'summary': blueprint['summary'],
            'for': list(blueprint['for']),
            'primary_goal': blueprint['primary_goal'],
        },
        'look': looks.plan_entry(blueprint['name'], ' '.join(str((config or {}).get('site_name') or '').split()),
                                 material, catalogue, schema_type) if theme_slug is None else None,
        'theme': {
            'name': selected_theme,
            'summary': theme_fields.get('summary', ''),
            'for': theme_fields.get('for', ''),
            'selection': 'explicit-override' if theme_slug else 'first-blueprint-suggestion',
            'recommended_by_blueprint': selected_theme in suggestions,
            'suggestions_in_preference_order': suggestions,
        },
        'header': {
            'name': selected_header,
            'summary': header_fields.get('summary', ''),
            'selection': header_selection,
            'recommended_by_blueprint': selected_header in header_options,
            'options_in_preference_order': header_options,
            'command': f'python3 -B -I legible/design.py header {selected_header}',
        },
        'hero': hero,
        'layout_signature': signature,
        'primary_action': primary,
        'action_options': [dict(option, needs=ACTIONS[option['kind']][0]) for option in blueprint['action_options']],
        'entity': {'template': blueprint['entity']['template'], 'types': list(blueprint['entity']['types']),
                   'type': schema_type,
                   'command': f'python3 -B -I legible/design.py entity {blueprint["entity"]["template"]} '
                              f'--type {schema_type or "<the type that matches the activity>"}'},
        'avoid': list(blueprint['avoid']),
        'sections': planned_sections,
        'authoring_rules': [
            'Treat this output as a plan, not generated HTML or permission to invent business facts.',
            'Keep the blueprint order, but omit conditional sections when their include_if evidence is absent or an omit_if condition applies.',
            'The hero and conversion sections are authored for this page; they are not catalogue compositions.',
            'Use compositions only for sections with confirmed source material; do not ship their sample copy, links or image placeholders.',
            'The owner-provided brand, logo, palette or explicit visual direction takes precedence over theme suggestions.',
            'Use the existing design.py add command with --before/--after to place chosen compositions in the planned order.',
            'Apply the header layout with design.py header; it changes only the stylesheet, never the header markup.',
            'Write the hero text first, then apply the hero layout with design.py hero; it keeps the text and changes the structure.',
            'Propose a hero layout that needs a photograph or facts only when the owner has them (--has photo, --has facts).',
            'Add each composition with the variant the plan gives it (--variant): neighbours should not share a shape.',
            'Do not write a hand-made section as another grid of boxed cards when the previous section is one.',
            'Keep one primary action and use only a contact or booking route that actually exists.',
            'Choose the action with the owner (--action): the blueprint default is a starting point, not a fact.',
            'Show the omitted conditional sections and why in the proposal (--omit id="reason").',
        ],
    }


def plan_hero(options, explicit=None, material=(), catalogue=CATALOGUE):
    """The hero layout of a plan: the explicit one, else the blueprint's first option whose needs are met.

    `material` names what the owner really has (`photo`, `facts`). A layout that needs something else is skipped
    and reported, and `stack`, which needs nothing, is the last resort."""
    material = set(material or ())
    unknown = sorted(material - set(HERO_REQUIREMENTS))
    if unknown:
        raise Problem(f'--has takes {", ".join(HERO_REQUIREMENTS)} (not {", ".join(unknown)})')
    skipped = []
    if explicit is not None:
        selected, selection = explicit, 'explicit-override'
        read_hero(explicit, catalogue)
    else:
        selected, selection = layouts.DEFAULT_HERO, 'default-no-option-met'
        for name in options:
            requires = read_hero(name, catalogue)[2].get('requires')
            if requires and requires not in material:
                skipped.append({'name': name, 'requires': requires, 'needs': HERO_REQUIREMENTS[requires]})
                continue
            selected, selection = name, 'first-blueprint-option-met'
            break
    fields = read_hero(selected, catalogue)[2]
    return {
        'name': selected,
        'summary': fields.get('summary', ''),
        'requires': fields.get('requires'),
        'selection': selection,
        'recommended_by_blueprint': selected in options,
        'options_in_preference_order': list(options),
        'skipped': skipped,
        'command': f'python3 -B -I legible/design.py hero {selected} --page src/pages/index.html',
    }


def format_design_plan(plan):
    """Render a resolved design plan for a person."""
    blueprint = plan['blueprint']
    theme = plan['theme']
    action = plan['primary_action']
    lines = [
        f'Design plan: {blueprint["name"]}',
        f'Purpose: {blueprint["summary"]}',
        'Audience: ' + ', '.join(blueprint['for']),
        f'Goal: {blueprint["primary_goal"]}',
        *([f'Look: {plan["look"]["name"]}, {plan["look"]["edition"]} edition, {plan["look"]["form"]} form — '
           f'{plan["look"]["summary"]}',
           f'    {plan["look"]["command"]}',
           '    Other editions: ' + ', '.join(plan['look']['editions'][1:])
           + '; other forms (--form): ' + ', '.join(plan['look']['forms'][1:])
           + ('; drawings (--art): ' + ', '.join(plan['look']['art']) if plan['look']['art'] else ''),
           '    It is the whole home page. The theme, header, hero and compositions below are the alternative '
           'built from pieces.'] if plan.get('look') else []),
        f'Theme: {theme["name"]} — {theme["summary"]}',
        f'Theme selection: {theme["selection"]}' +
        ('' if theme['recommended_by_blueprint'] else ' (explicit override; not in this blueprint’s suggestions)'),
        'Other theme suggestions: ' + ', '.join(theme['suggestions_in_preference_order']),
        f'Header layout: {plan["header"]["name"]} — {plan["header"]["summary"]}',
        'Header layouts for this blueprint: ' + ', '.join(plan['header']['options_in_preference_order']),
        f'Hero layout: {plan["hero"]["name"]} — {plan["hero"]["summary"]}',
        'Hero layouts for this blueprint: ' + ', '.join(plan['hero']['options_in_preference_order']),
    ]
    lines += [f'    Skipped {item["name"]}: needs {item["needs"]} (--has {item["requires"]})'
              for item in plan['hero']['skipped']]
    if 'avoids-generic-look' in (plan['header']['selection'], plan['hero']['selection']):
        lines.append(f'    Not {layouts.DEFAULT_HEADER} with {layouts.DEFAULT_HERO}: together they are the generic look '
                     '(ask for them with --header and --hero)')
    lines += [
        f'Primary action: {action["label"]} ({action["kind"]}; {action["placement"]}; {action["selection"]})',
        f'    {action["description"]}',
    ]
    if action['route_keys']:
        if action['route_configured'] is None:
            lines.append('    Route: one of ' + ', '.join(action['route_keys']) + ' in site.json')
        elif action['route_configured']:
            lines.append('    Route configured: ' + ', '.join(action['route_configured']))
        else:
            lines.append('    ⚠ No route yet: set one of ' + ', '.join(action['route_keys'])
                         + ' in site.json, or choose another action')
    lines.append('Action options (--action): ' + '; '.join(
        f'{option["kind"]} = {option["label"]}' for option in plan['action_options']))
    lines.append(f'Main entity: {plan["entity"]["template"]} template, @type one of '
                 + ', '.join(plan['entity']['types']))
    lines.append(f'    {plan["entity"]["command"]}')
    lines += [
        '',
        f'Layout signature: {plan["layout_signature"]}',
        '',
        'Ordered page structure:',
    ]
    omitted = [section for section in plan['sections'] if section['status'] == 'omitted']
    for section in plan['sections']:
        if section['status'] == 'omitted':
            continue
        name = section.get('composition') or section.get('label') or section['kind']
        label = f'{section["id"]} ({name})' if section.get('id') and section['id'] != name else name
        form = f', {section["variant"]} variant' if section.get('variant') else ''
        lines.append(f'{section["order"]:02d}. {label} [{section["status"]}]'
                     + (f' — {section["shape"]}{form}' if section.get('shape') else ''))
        lines.append(f'    {section["purpose"]}')
        if section.get('variant_reason'):
            lines.append(f'    Form: the {section["variant"]} variant, because {section["variant_reason"]}')
        if section.get('include_if'):
            lines.append('    Include if: ' + '; '.join(section['include_if']))
        if section.get('omit_if'):
            lines.append('    Omit if: ' + '; '.join(section['omit_if']))
        if section.get('catalogue_use'):
            lines.append('    Catalogue use: ' + section['catalogue_use'])
        if section.get('catalogue_avoid'):
            lines.append('    Catalogue avoid: ' + section['catalogue_avoid'])
    if omitted:
        lines.extend(['', 'Omitted sections:'])
        lines.extend(f'- {section["id"]} ({section.get("composition") or section["kind"]}): '
                     f'{section["omitted_because"]}' for section in omitted)
    lines.extend(['', 'Avoid:'])
    lines.extend(f'- {item}' for item in plan['avoid'])
    lines.extend(['', 'Authoring rules:'])
    lines.extend(f'- {rule}' for rule in plan['authoring_rules'])
    return '\n'.join(lines)


def write_entity(root, template, schema_type=None):
    """Replace src/data/entity.json with a catalogue template, optionally refining the main node's @type."""
    if template not in entity_template_names():
        raise Problem(f'there is no entity template "{template}". Available: {", ".join(entity_template_names())}')
    if schema_type is not None and not SCHEMA_TYPE.fullmatch(schema_type):
        raise Problem(f'"{schema_type}" is not a Schema.org type name (for example Restaurant, Dentist)')
    nodes = json.loads((ENTITY_TEMPLATES / f'{template}.json').read_text(encoding='utf-8'))
    if schema_type:
        nodes[0]['@type'] = schema_type
    root = Path(root).resolve()
    target = root / 'src' / 'data' / 'entity.json'
    # A Person is named as the person, not as the brand: "Marta Vidal", not "Marta Vidal Photography".
    if nodes[0].get('@type') == 'Person':
        site_path = root / 'src' / 'data' / 'site.json'
        try:
            config = json.loads(site_path.read_text(encoding='utf-8')) if site_path.is_file() else {}
        except ValueError:
            config = {}
        if _has(config, 'legal_name'):
            nodes[0]['name'] = '{{legal_name}}'
    _assert_safe_project_paths(root, [target])
    _write_transaction([(target, json.dumps(nodes, ensure_ascii=False, indent=2) + '\n')])
    return target


PROVISIONAL_LOGO = 'legible:provisional-logo'


def _root_tokens(css):
    """The custom properties of :root in a stylesheet: {'--text': '#123456', ...}."""
    found = ROOT_RE.search(css)
    return dict((name, value.strip()) for name, value in DECL_RE.findall(found.group(1))) if found else {}


def _logo_lines(name):
    """A name over 20 characters goes on two lines of similar length: on one it would be too small to read."""
    words = name.split()
    if len(name) <= 20 or len(words) < 2:
        return [name]
    cuts = [(' '.join(words[:cut]), ' '.join(words[cut:])) for cut in range(1, len(words))]
    return list(min(cuts, key=lambda pair: max(map(len, pair))))


def provisional_logo(name, text_color, accent_color, font_stack):
    """A typographic SVG logo: the name in the theme's display font and text colour, over a short accent rule.

    The text is drawn by each visitor's system font, so its shape changes from one device to another: it is not
    stretched to a fixed width (that distorted it wherever the theme's fonts were missing); the box is wide
    enough for wide fonts and a narrower font leaves space on the right. The root carries a marker that readiness reports until the owner's own logo replaces it."""
    name = ' '.join(str(name).split())
    if not name:
        raise Problem('site.json has no site_name to write in the logo')
    size = 64
    lines = _logo_lines(name)
    height = round(size * (1.5 if len(lines) == 1 else 2.55))
    width = max(2, round(max(map(len, lines)) * size * 0.64))
    if len(lines) == 2:
        width = max(width, round(height * 4.75))     # the header stays as high as with one line
    base = height - round(size * 1.5)
    font = html_escape(font_stack.replace('"', "'"), quote=True)
    drawn = ''.join(f'<text x="0" y="{base + round(size * 0.95) - round(size * 1.05) * (len(lines) - 1 - number)}" '
                    f'font-family="{font}" font-size="{size}" font-weight="700" '
                    f'fill="{html_escape(text_color, quote=True)}">{html_escape(line)}</text>'
                    for number, line in enumerate(lines))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" height="100%" '
            f'role="img" aria-label="{html_escape(name, quote=True)}" data-legible="{PROVISIONAL_LOGO}">'
            f'<title>{html_escape(name)}</title>{drawn}'
            f'<rect x="0" y="{base + round(size * 1.2)}" width="{round(size * 1.2)}" height="{round(size * 0.12)}" '
            f'fill="{html_escape(accent_color, quote=True)}"/></svg>\n')


def write_provisional_logo(root):
    """Replace src/static/images/logo.svg with a provisional logo made from site_name and the active theme."""
    root = Path(root).resolve()
    css_path, site_path = root / 'src' / 'css' / 'site.css', root / 'src' / 'data' / 'site.json'
    target = root / 'src' / 'static' / 'images' / 'logo.svg'
    _assert_safe_project_paths(root, [target])
    try:
        tokens = _root_tokens(css_path.read_text(encoding='utf-8'))
        config = json.loads(site_path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise Problem(f'cannot read the stylesheet or site.json: {exc}') from exc
    missing = [token for token in ('--text', '--accent', '--font-display') if token not in tokens]
    if missing:
        raise Problem(f'src/css/site.css has no {", ".join(missing)} in :root')
    svg = provisional_logo(config.get('site_name', ''), tokens['--text'], tokens['--accent'], tokens['--font-display'])
    _write_transaction([(target, svg)])
    return target


def legal_languages():
    return sorted(path.name for path in LEGAL_DRAFTS.iterdir() if path.is_dir())


# Identity lines of the legal drafts that print a site.json value. A draft published with one of them empty
# would fail the build (`{{contact_email}}`) or print an empty line, so `legal` leaves those lines out. Without a
# `site_url` the preview builds on the reserved https://legible.invalid origin, which must not be printed either.
LEGAL_DRAFT_FIELDS = ('legal_name', 'legal_tax_id', 'legal_address', 'contact_email', 'site_url')
# Third-party channels the privacy base text names: WhatsApp and the hosts of the external action links.
THIRD_PARTY_KEYS = ('whatsapp_e164', 'booking_url', 'order_url', 'registration_url', 'demo_url')
LEGAL_FIELD_LINE = re.compile(r'^[ \t]*<li>.*\{\{(' + '|'.join(LEGAL_DRAFT_FIELDS) + r')\}\}.*</li>\n', re.M)
CONFIRM_LINE = re.compile(r'^([ \t]*)<p>\[CONFIRM:[^\]]*\]</p>\n', re.M)


# The contact line of the legal drafts links every channel site.json sets, in this order.
LEGAL_CONTACT_LINKS = (
    ('contact_email', '<a href="mailto:{{contact_email}}">{{contact_email}}</a>'),
    ('phone_e164', '<a href="tel:+{{phone_digits}}">{{phone_display}}</a>'),
    ('whatsapp_e164', '<a href="{{whatsapp_link}}">WhatsApp</a>'),
)


def _has(config, key):
    return bool(str(config.get(key) or '').strip())


def fit_legal_draft(text, config):
    """Leave out the identity lines whose site.json value is empty. The contact line links every channel that
    exists (email, phone, WhatsApp), and goes only when there is none. Without `legal_name`, a list that would
    name nobody (the controller of the privacy policy) names the site instead. Returns the text and the fields
    left out or replaced."""
    left_out = []
    names_the_site = re.search(r'<li>.*\{\{site_name\}\}.*</li>', text)

    def fit(match):
        key = match.group(1)
        if key == 'contact_email':
            links = [link for channel, link in LEGAL_CONTACT_LINKS if _has(config, channel)]
            if links:
                return match.group(0).replace('{{contact_email}}', ' · '.join(links))
        elif _has(config, key):
            return match.group(0)
        elif key == 'legal_name' and not names_the_site:
            left_out.append(key)
            return match.group(0).replace('{{legal_name}}', '{{site_name}}')
        left_out.append(key)
        return ''
    return LEGAL_FIELD_LINE.sub(fit, text), left_out


def legal_channels(config, words):
    """`{channels}` of the base text: the contact channels site.json sets, as `words` names them."""
    names = [words[key] for key, _link in LEGAL_CONTACT_LINKS if _has(config, key)]
    if not names:
        return words['none']
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + words['or'] + names[-1]


def third_party_channels(config, words):
    """`{third_party}` of the base text: WhatsApp and the hosts of the external action links site.json sets."""
    names = []
    for key in THIRD_PARTY_KEYS:
        value = str(config.get(key) or '').strip()
        if not value:
            continue
        name = 'WhatsApp' if key == 'whatsapp_e164' else urlsplit(value).hostname or value
        if name not in names:
            names.append(name)
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + words['or'] + names[-1] if names else ''


def hosting_hint(config):
    """The hosting provider that site_url shows, to name in the transfers section, or ''."""
    host = re.sub(r'^https?://', '', str(config.get('site_url') or '')).split('/')[0].lower()
    if host.endswith(('.workers.dev', '.pages.dev')):
        return 'Cloudflare'
    if host.endswith('.netlify.app'):
        return 'Netlify'
    if host.endswith('.vercel.app'):
        return 'Vercel'
    if host.endswith('.github.io'):
        return 'GitHub Pages'
    return ''


def read_legal_base(language):
    """The base text of `language` for an informational site (no forms, accounts, analytics or cookies)."""
    path = LEGAL_DRAFTS / language / 'informational.json'
    if not path.is_file():
        raise Problem(f'there is no informational base text in "{language}"')
    return json.loads(path.read_text(encoding='utf-8'))


def _condition(config, paragraph):
    """Whether a conditional paragraph `{"if": key or [keys]}` / `{"unless": ...}` is written."""
    keys = paragraph.get('if', paragraph.get('unless'))
    keys = [keys] if isinstance(keys, str) else keys
    found = any(_has(config, key) for key in keys)
    return found if 'if' in paragraph else not found


def apply_legal_base(text, base, config=None, words=None):
    """Write the base text of one draft: its description, lead and SAMPLE COPY comment, and, in each section
    the base names, its paragraphs in place of the [CONFIRM: ...] notes. Other sections keep their notes.
    Values are HTML written by hand; they may hold markers such as {{site_name}}. A paragraph that is
    `{"if": key, "text": ...}` is written only when site.json (`config`) sets that key, and `{channels}` lists
    the contact channels it sets, with `words` (the `_channels` of the base file)."""
    config = config or {}
    if 'description' in base:
        text = re.sub(r'^description: .*$', lambda m: 'description: ' + base['description'], text, count=1, flags=re.M)
    if 'lead' in base:
        text = re.sub(r'<p class="lead">.*?</p>', lambda m: f'<p class="lead">{base["lead"]}</p>', text, count=1)
        text = re.sub(r'^[ \t]*<p class="page-note">.*?</p>\n', '', text, count=1, flags=re.M)
    if 'comment' in base:
        text = re.sub(r'<!-- SAMPLE COPY:.*?-->', lambda m: f'<!-- {base["comment"]} -->', text, count=1)
    for section, paragraphs in base.items():
        if section in ('description', 'lead', 'comment'):
            continue
        paragraphs = [p['text'] if isinstance(p, dict) else p for p in paragraphs
                      if not isinstance(p, dict) or _condition(config, p)]
        if words:
            paragraphs = [p.replace('{channels}', legal_channels(config, words))
                          .replace('{third_party}', third_party_channels(config, words)) for p in paragraphs]
        found = re.search(r'aria-labelledby="' + re.escape(section) + r'">.*?</section>', text, re.S)
        if not found:
            raise Problem(f'the base text names section "{section}", which the draft does not have')
        body, first = found.group(0), CONFIRM_LINE.search(found.group(0))
        if first:
            indent = first.group(1)
            written = ''.join(f'{indent}<p>{paragraph}</p>\n' for paragraph in paragraphs)
            body = body[:first.start()] + written + CONFIRM_LINE.sub('', body[first.end():])
        text = text[:found.start()] + body + text[found.end():]
    return text


def install_legal_drafts(root, language, informational=False):
    """Copy the three legal drafts of `language` into src/pages/ at that language's routes, unpublished and
    pending review, without the identity lines site.json leaves empty. `informational` writes the base text
    for an informational site in place of most [CONFIRM: ...] notes. Nothing is overwritten: an existing folder
    stops the command before anything is written. Returns the files written and the fields left out."""
    if language not in legal_languages():
        raise Problem(f'there are no legal drafts in "{language}". Available: {", ".join(legal_languages())}')
    root = Path(root).resolve()
    sources = sorted((LEGAL_DRAFTS / language).glob('*/index.html'))
    targets = [root / 'src' / 'pages' / source.parent.name / 'index.html' for source in sources]
    _assert_safe_project_paths(root, targets)
    taken = [target.parent.relative_to(root).as_posix() for target in targets if target.parent.exists()]
    if taken:
        raise Problem(f'{", ".join(taken)} already exist; rename or remove them first')
    site_path = root / 'src' / 'data' / 'site.json'
    try:
        config = json.loads(site_path.read_text(encoding='utf-8')) if site_path.is_file() else {}
    except ValueError as exc:
        raise Problem(f'src/data/site.json is not valid JSON: {exc}') from exc
    base = read_legal_base(language) if informational else {}
    today = datetime.date.today().isoformat()
    writes, left_out = [], []
    for source, target in zip(sources, targets):
        text = source.read_text(encoding='utf-8')
        text = re.sub(r'^updated: .*$', f'updated: {today}', text, count=1, flags=re.M)
        if informational:
            text = apply_legal_base(text, base.get(source.parent.name, {}), config, base.get('_channels'))
        text, fields = fit_legal_draft(text, config)
        left_out += [field for field in fields if field not in left_out]
        writes.append((target, text))
    created = []
    try:
        for target in targets:
            target.parent.mkdir()
            created.append(target.parent)
        _write_transaction(writes)
    except BaseException:
        for folder in reversed(created):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        raise
    return targets, left_out


def show_blueprint_list(catalogue=CATALOGUE):
    """Print every validated page blueprint."""
    for slug in validate_blueprints(catalogue):
        data = read_blueprint(slug, catalogue)
        print(f'  {slug}: {data["summary"]}')
        print(f'      for: {", ".join(data["for"])}')


def show_list(catalogue=CATALOGUE):
    import looks
    print('Looks, the complete home-page design of each blueprint (python3 -B -I legible/design.py look <name>):')
    for slug in looks.look_names(catalogue):
        look = looks.read_look(slug, catalogue)
        print(f'  {slug}: {look["summary"]}')
        for edition in look['editions']:
            print(f'      {edition}: {looks.read_edition(slug, edition, catalogue)[1]}')
        print(f'      forms (--form): {", ".join(look["forms"])}')
        if look['art']:
            print(f'      drawings (--art): {", ".join(look["art"])}')
    print('\nThemes (python3 -B -I legible/design.py theme <name>):')
    for slug in names('themes', catalogue):
        fields = read_theme(slug, catalogue)[2]
        default = ' (default)' if slug == DEFAULT_THEME else ''
        print(f'  {slug}{default}: {fields.get("summary", "")}\n      for: {fields.get("for", "")}')
    print('\nHeader layouts (python3 -B -I legible/design.py header <name>):')
    for slug in names('headers', catalogue):
        fields = read_header(slug, catalogue)[1]
        default = ' (default)' if slug == layouts.DEFAULT_HEADER else ''
        print(f'  {slug}{default}: {fields.get("summary", "")}\n      use: {fields.get("use", "")}')
    print('\nHero layouts (python3 -B -I legible/design.py hero <name> --page src/pages/index.html):')
    for slug in names('heroes', catalogue):
        fields = read_hero(slug, catalogue)[2]
        default = ' (default)' if slug == layouts.DEFAULT_HERO else ''
        needs = f' Needs {HERO_REQUIREMENTS[fields["requires"]]}.' if fields.get('requires') else ''
        print(f'  {slug}{default}: {fields.get("summary", "")}{needs}\n      use: {fields.get("use", "")}')
    print('\nCompositions (python3 -B -I legible/design.py add <name> --page src/pages/<page>/index.html):')
    for slug in names('compositions', catalogue):
        fields = header(catalogue_file('compositions', slug, '.html', catalogue))
        variants = layouts.variant_shapes(slug, catalogue)
        forms = ('\n      variants (--variant): ' + ', '.join(f'{name} ({shape})' for name, shape in variants.items())
                 if variants else '')
        print(f'  {slug}: {fields.get("summary", "")}\n      use: {fields.get("use", "")}{forms}')
    print('\nPage blueprints (python3 -B -I legible/design.py blueprint show <name>):')
    show_blueprint_list(catalogue)
    print('\nUnified design plan (python3 -B -I legible/design.py plan <blueprint> [--theme <theme>]): read-only')


def parse_args(argv):
    p = argparse.ArgumentParser(prog='design.py', description='Themes and section compositions for a site.')
    p.add_argument('--root', help='project root (default: the folder that holds legible/)')
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('list', help='list the themes and compositions of the catalogue')
    t = sub.add_parser('theme', help='apply a theme (terminal is the default look)')
    t.add_argument('name')
    t.add_argument('--replace-look', action='store_true', help='apply it even if the home page wears a look')
    look = sub.add_parser('look', help='give the home page the complete design of its blueprint, in one of its editions')
    look.add_argument('name')
    look.add_argument('--edition', help="colours and lettering (default: the one that the site's name draws)")
    look.add_argument('--form', help="how the page is composed (default: the one that the site's name draws)")
    look.add_argument('--has', action='append', default=[], metavar='MATERIAL', choices=('photo',),
                      help='photo: the owner has photographs; without it the design uses its drawings')
    look.add_argument('--art', help='which drawing, in the looks that have several (design.py list shows them)')
    look.add_argument('--brand', metavar='COLOUR',
                      help='the brand colour, as "#RRGGBB", worn by the edition (kept on later runs; none takes it off)')
    look.add_argument('--page', default='src/pages/index.html', help='the page (default: src/pages/index.html)')
    look.add_argument('--replace', action='store_true', help='replace a <main> whose content is not sample copy')
    h = sub.add_parser('header', help='apply a header layout (bar is the default)')
    h.add_argument('name')
    hero = sub.add_parser('hero', help='give the section with id="hero" of a page a hero layout (stack is the default)')
    hero.add_argument('name')
    hero.add_argument('--page', default='src/pages/index.html', help='the page (default: src/pages/index.html)')
    hero.add_argument('--drop', action='store_true',
                      help='leave out what the previous layout added beside the text, even if it is not sample copy')
    a = sub.add_parser('add', help="add a composition's CSS and, with --page, its HTML")
    a.add_argument('name')
    a.add_argument('--page', help='page to add the section to (for example src/pages/index.html)')
    a.add_argument('--variant', help="one of the composition's variants (design.py list shows them)")
    position = a.add_mutually_exclusive_group()
    position.add_argument('--before', metavar='ID', help='insert before the section containing this HTML id')
    position.add_argument('--after', metavar='ID', help='insert after the section containing this HTML id')
    v = sub.add_parser('variant', help="give a composition already on a page another of its forms (default: its own)")
    v.add_argument('name')
    v.add_argument('variant')
    v.add_argument('--page', default='src/pages/index.html', help='the page (default: src/pages/index.html)')
    r = sub.add_parser('remove', help="take a composition's CSS out of the stylesheet")
    r.add_argument('name')
    plan = sub.add_parser('plan', help='resolve one blueprint, theme and ordered composition plan (read-only)')
    plan.add_argument('blueprint')
    plan.add_argument('--theme', help="use an explicit theme instead of the blueprint's first suggestion")
    plan.add_argument('--header', help="use an explicit header layout instead of the blueprint's first option")
    plan.add_argument('--hero', help="use an explicit hero layout instead of the blueprint's first suitable option")
    plan.add_argument('--has', action='append', default=[], metavar='MATERIAL', choices=sorted(HERO_REQUIREMENTS),
                      help='material the owner really has, which some hero layouts need: photo, facts (repeatable)')
    plan.add_argument('--format', choices=('text', 'json'), default='text')
    plan.add_argument('--action', help="the owner's real primary action, one of the blueprint's action options")
    plan.add_argument('--type', dest='schema_type',
                      help="the Schema.org @type that matches the owner's activity, for the entity command")
    plan.add_argument('--omit', action='append', metavar='ID=REASON',
                      help='a conditional section left out and why (repeatable), shown in the proposal')
    opts = sub.add_parser('options', help='three visual options for a blueprint, with static previews (read-only on src/)')
    opts.add_argument('blueprint')
    opts.add_argument('--theme', help="the owner's own theme or palette direction: kept in every option")
    opts.add_argument('--pieces', action='store_true',
                      help="three options built from pieces, without the blueprint's look (implied by --theme)")
    opts.add_argument('--art', help="the look's drawing, when it has several")
    opts.add_argument('--has', action='append', default=[], metavar='MATERIAL', choices=sorted(HERO_REQUIREMENTS),
                      help='material the owner really has: photo, facts (repeatable)')
    opts.add_argument('--action', help="the owner's real primary action")
    opts.add_argument('--type', dest='schema_type', help='the Schema.org @type of the activity')
    opts.add_argument('--omit', action='append', metavar='ID=REASON', help='a conditional section left out and why')
    opts.add_argument('--count', type=int, default=3, help='how many options (1 to 3; default 3)')
    opts.add_argument('--name', help="the business's name: it names the previews and seeds the options "
                                     "(default: site_name of site.json)")
    opts.add_argument('--seed', help='any text, to ask for another set of options for the same name')
    opts.add_argument('--preview', action='store_true', help='write static previews to intake/previews/')
    opts.add_argument('--format', choices=('text', 'json'), default='text')
    sig = sub.add_parser('signature', help="show the site's layout: header, hero and the shape of every section (read-only)")
    sig.add_argument('--page', help='one source page, relative to src/pages/ (for example index.html)')
    sig.add_argument('--format', choices=('text', 'json'), default='text')
    sub.add_parser('logo', help='write a provisional typographic logo from site_name and the active theme')
    legal = sub.add_parser('legal', help="add the three legal drafts in a language at that language's routes")
    legal.add_argument('language')
    legal.add_argument('--informational', action='store_true',
                       help='write the base text of an informational site: no forms, accounts, analytics or cookies')
    e = sub.add_parser('entity', help='replace src/data/entity.json with a catalogue template')
    e.add_argument('template')
    e.add_argument('--type', dest='schema_type', help='the Schema.org @type of the main node (e.g. BarOrPub)')
    b = sub.add_parser('blueprint', help='inspect the page-structure catalogue (read-only)')
    blueprint_commands = b.add_subparsers(dest='blueprint_command', required=True)
    blueprint_commands.add_parser('list', help='list available page blueprints')
    show = blueprint_commands.add_parser('show', help='show the ordered page plan')
    show.add_argument('name')
    show.add_argument('--format', choices=('text', 'json'), default='text')
    blueprint_commands.add_parser('validate', help='validate all blueprints and catalogue references')
    return p.parse_args(argv)


def run(args):
    root = Path(args.root) if args.root else LEGIBLE.parent
    if args.command == 'list':
        show_list()
        return 0
    if args.command == 'plan':
        config_path = root / 'src' / 'data' / 'site.json'
        try:
            config = json.loads(config_path.read_text(encoding='utf-8')) if config_path.is_file() else None
        except (OSError, ValueError):
            config = None
        plan = build_design_plan(args.blueprint, args.theme, action=args.action,
                                 omit=parse_omissions(args.omit), config=config, schema_type=args.schema_type,
                                 header_slug=args.header, hero_slug=args.hero, material=args.has)
        if args.format == 'json':
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        else:
            print(format_design_plan(plan))
        return 0
    if args.command == 'blueprint':
        if args.blueprint_command == 'list':
            show_blueprint_list()
            return 0
        if args.blueprint_command == 'show':
            print(show_blueprint(args.name, args.format))
            return 0
        import looks
        valid = validate_blueprints()
        looks.validate_looks()
        print(f'✓ {len(valid)} page blueprints valid; all theme and composition references resolve.')
        return 0
    if args.command == 'options':
        import proposal
        config_path = root / 'src' / 'data' / 'site.json'
        try:
            config = json.loads(config_path.read_text(encoding='utf-8')) if config_path.is_file() else None
        except (OSError, ValueError):
            config = None
        # The seed is the site's name (plus --seed to ask for another set): the same business always gets the same
        # options, and two businesses of the same kind get different ones.
        name = ' '.join(str(args.name or (config or {}).get('site_name') or '').split())
        seed = ':'.join(part for part in (name, args.seed or '') if part) or None
        shared = dict(material=args.has, omit=parse_omissions(args.omit), action=args.action, config=config,
                      schema_type=args.schema_type, count=args.count, seed=seed)
        # An owner's own theme is kept in every option, so it asks for pieces: a look brings its own colours.
        if args.pieces or args.theme or args.blueprint not in proposal.looks.look_names():
            result = proposal.build_options(args.blueprint, args.theme, **shared)
        else:
            result = proposal.build_look_options(args.blueprint, art=args.art, **shared)
        index = proposal.write_previews(root, result, args.name) if args.preview else None
        if args.format == 'json':
            print(json.dumps({key: value for key, value in result.items() if key != 'plan'}
                             | ({'preview': str(index)} if index else {}), ensure_ascii=False, indent=2))
        else:
            print(proposal.format_options(result))
            if index:
                print(f'\nPreviews: {index.relative_to(root.resolve()).as_posix()} (open it in a browser; '
                      'each option is also a page of its own)')
        return 0
    if args.command == 'signature':
        layout = layouts.site_layout(root)
        if args.page is not None and args.page not in layout['pages']:
            raise Problem(f'there is no source page "{args.page}" under src/pages/')
        if args.format == 'json':
            if args.page is not None:
                layout = {'header': layout['header'], 'pages': {args.page: layout['pages'][args.page]}}
            print(json.dumps(layout, ensure_ascii=False, indent=2))
        else:
            print(layouts.format_layout(layout, args.page))
        return 0
    if args.command == 'logo':
        path = write_provisional_logo(root)
        print(f'  wrote {path.relative_to(root.resolve()).as_posix()}')
        print("✓ Provisional logo written. It is live text in the visitor's system fonts, so it looks slightly "
              "different on each device; readiness lists it until the owner's own logo replaces it. Re-run this "
              'command after changing the theme.')
        return 0
    if args.command == 'legal':
        paths, left_out = install_legal_drafts(root, args.language, args.informational)
        for path in paths:
            print(f'  wrote {path.relative_to(root.resolve()).as_posix()}')
        if left_out:
            print(f'  left out the lines of {", ".join(left_out)}: empty in src/data/site.json (without legal_name '
                  'the privacy controller is the site name). Write them there and add the lines back if the owner '
                  'confirms them.')
        host = hosting_hint(json.loads((root / 'src' / 'data' / 'site.json').read_text(encoding='utf-8')))
        if host:
            print(f'  site_url is hosted by {host}: name it in the privacy policy (recipients and international '
                  'transfers) once the owner confirms it.')
        if args.informational:
            print('  wrote the base text of an informational site (no forms, accounts, analytics or cookies). '
                  'Confirm every sentence with the owner; the [CONFIRM: ...] notes left still need facts.')
        print('✓ Legal drafts added, unpublished and pending review. Remove the drafts of the other language if '
              'they are not needed, then run: python3 legible/check_site.py --legal-review')
        return 0
    if args.command == 'entity':
        path = write_entity(root, args.template, args.schema_type)
        print(f'  wrote {path.relative_to(root.resolve()).as_posix()}')
        print('✓ Main entity replaced. Every empty value is left out of the JSON-LD; fill only confirmed facts.')
        if '"Person"' in path.read_text(encoding='utf-8') and '{{site_name}}' in path.read_text(encoding='utf-8'):
            print('  A Person is named after the person: set legal_name in site.json and re-run, or write the '
                  'name in entity.json, if the site name is a brand ("Marta Vidal Photography").')
        return 0
    if args.command == 'theme':
        colour = _theme_color(root)
        changed = apply_theme(root, args.name, replace_look=args.replace_look)
        _print_written(root, changed, colour)
        print(f'✓ Theme {args.name} applied. Check the brand assets against the new background, '
              'then run: python3 legible/check_site.py --readiness --minify --strict')
        return 0
    if args.command == 'look':
        import looks
        colour = _theme_color(root)
        changed, edition, rewritten = looks.apply_look(root, args.name, args.edition, args.page, args.has, args.art,
                                                       args.replace, form=args.form, brand=args.brand)
        _print_written(root, changed, colour)
        _print_brand(root)
        print(f'✓ Look {args.name} applied, {edition} edition.'
              + (' Replace the sample text, turn every data-sample value into a confirmed fact (or take its row out), '
                 'and delete the attribute and the SAMPLE COPY comment of each finished section.' if rewritten
                 else ' The page already wore this look: what is written there stays, and samples that site.json answers are filled.')
              + ' Then run: python3 legible/check_site.py --readiness --minify --strict')
        return 0
    if args.command == 'header':
        changed = apply_header(root, args.name)
        for path in changed:
            print(f'  wrote {path.relative_to(root.resolve()).as_posix()}')
        print(f'✓ Header layout {args.name} applied. Look at the header at 360 px and at 1280 px, '
              'then run: python3 legible/check_site.py --readiness --minify --strict')
        return 0
    if args.command == 'hero':
        changed, left_out = apply_hero(root, args.name, args.page, drop=args.drop)
        for path in changed:
            print(f'  wrote {path.relative_to(root.resolve()).as_posix()}')
        if left_out and args.drop:
            print(f'  left out of the hero:\n{left_out}')
        if not changed:
            print(f'✓ The hero already has the {args.name} layout; nothing changed.')
            return 0
        requires = read_hero(args.name)[2].get('requires')
        print(f'✓ Hero layout {args.name} applied; the hero text is unchanged.'
              + (f' It needs {HERO_REQUIREMENTS.get(requires, requires)}: replace its SAMPLE COPY part with '
                 'confirmed content.' if requires else '')
              + ' Then run: python3 legible/check_site.py --readiness --minify --strict')
        return 0
    if args.command == 'add':
        changed, html = add_composition(root, args.name, args.page, before=args.before, after=args.after,
                                        variant=args.variant)
        for path in changed:
            print(f'  wrote {path.relative_to(root.resolve()).as_posix()}')
        if args.page is None:
            print(f'Paste this marked section inside <main> of a page:\n\n{html}\n')
        print(f'✓ Composition {args.name} added. Replace every sample text, link and image placeholder, '
              'then remove its SAMPLE COPY comment and run: python3 legible/check_site.py --readiness --minify --strict')
        return 0
    if args.command == 'variant':
        changed = set_variant(root, args.name, args.variant, args.page)
        for path in changed:
            print(f'  wrote {path.relative_to(root.resolve()).as_posix()}')
        print(f'✓ The {args.name} section now has the {args.variant} form; its content is unchanged.')
        return 0
    still = remove_composition(root, args.name)
    print(f'✓ Composition {args.name} removed from site.css.')
    for page in still:
        print(f'⚠ {page.relative_to(root.resolve()).as_posix()} still uses its classes: remove that section too.')
    return 0


def _theme_color(root):
    try:
        return json.loads((Path(root) / 'src/data/site.json').read_text(encoding='utf-8')).get('theme_color')
    except (OSError, ValueError, AttributeError):
        return None


def _print_brand(root):
    """Say which colour the links of a look take for the brand colour, and whether the exact one is seen on the page."""
    import looks
    css = (Path(root) / 'src/css/site.css').read_text(encoding='utf-8')
    brand = looks.current_brand(css)
    if not brand:
        return
    values = dict(looks.edition_tokens(*looks.current_look(css), brand))
    if values['--accent'] == brand:
        print(f'  brand colour {brand}: links and buttons use it as it is')
        return
    seen = values['--pop'] == brand and looks.shows_pop(looks.current_look(css)[0])
    print(f'  brand colour {brand}: links and buttons use {values["--accent"]}, because text in {brand} would be hard '
          'to read; ' + ('the exact colour is kept for the grounds with dark text that the form has' if seen else
                         'this look has no ground for the exact colour, so show the owner the result first'))


def _print_written(root, changed, colour):
    """List the files a theme or a look wrote, and say what changed in site.json: only its theme_color."""
    root, new = Path(root).resolve(), _theme_color(root)
    for path in changed:
        rel = path.relative_to(root.resolve()).as_posix()
        print(f'  wrote {rel}' + (f' (theme_color: {colour} → {new})' if rel == 'src/data/site.json' and new != colour else ''))


def main(argv=None):
    tolerant_console()
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return run(args)
    except Problem as exc:
        print(f'✗ {exc}. Nothing was written.', file=sys.stderr)
        return 1
    except OSError as exc:
        print(f'✗ {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
