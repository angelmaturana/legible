#!/usr/bin/env python3
"""legible: the layout of a site, read from its sources: which header, which hero and which shape each section has.

Standard library only, read-only. `design.py signature` prints it; the design plan, the options and the design
review use it to tell two sites apart by their form, not by their colours.

A site's *layout signature* is:

  - the header layout: the `Header layout:` block of `src/css/site.css` (none means the default, `bar`);
  - per page, the hero layout: the `hero--<name>` class of the section with `id="hero"` (none means `stack`);
    an inner page's title section (`inner-hero` without that id) is reported as `inner`;
  - per page, the shape of every top-level section of <main>, in order. A catalogue composition takes the shape
    its header declares (or the shape of its `<slug>--<variant>` variant); a section written by hand is read
    from its markup: a `card-grid` is `cards`, a `dark-band` is `band`, a picture is `media`, otherwise `text`.

Shapes are deliberately few, so that "the same form" can be counted: two sections with the same shape look alike
whatever their words and colours are.
"""
import re
from html.parser import HTMLParser
from pathlib import Path

LEGIBLE = Path(__file__).resolve().parent
CATALOGUE = LEGIBLE / 'resources' / 'design'

# The vocabulary of section shapes. `cards` is a grid of boxed items, `columns` items side by side without boxes,
# `list` stacked rows, `media` photographs, `split` text beside a picture or a panel, `text` one column of prose,
# `table` rows and columns of data and `band` a coloured block.
SHAPES = ('cards', 'columns', 'list', 'media', 'split', 'text', 'table', 'band')

DEFAULT_HEADER = 'bar'
DEFAULT_HERO = 'stack'
HEADER_OPEN = '/* ---- 11a. Header layout: '
HEADER_CLOSE = '/* ---- end of header layout ---- */'
# One block per hero layout in use (a site can give its home and a landing page different heroes).
HERO_OPEN = '/* ---- 11b. Hero layout: {} ---- */'
HERO_CLOSE = '/* ---- end of hero layout: {} ---- */'
HERO_PREFIX = HERO_OPEN.split('{}')[0]
_FIELDS = re.compile(r'^\s*(?:/\*|<!--)(.*?)(?:\*/|-->)', re.S)


def fields(text):
    """The `key: value` fields of the comment that opens a catalogue file (continuation lines are joined)."""
    found = _FIELDS.match(text)
    if not found:
        return {}
    result, key = {}, None
    for line in found.group(1).strip().splitlines():
        m = re.match(r'\s*([a-z]+):\s*(.*)', line)
        if m:
            key = m.group(1)
            result[key] = m.group(2).strip()
        elif key:
            result[key] += ' ' + line.strip()
    return result


def variant_shapes(slug, catalogue=CATALOGUE):
    """{variant: shape} of a composition, read from compositions/variants/<slug>/<variant>.css, in name order."""
    folder = catalogue / 'compositions' / 'variants' / slug
    return {path.stem: fields(path.read_text(encoding='utf-8')).get('shape', '')
            for path in sorted(folder.glob('*.css'))} if folder.is_dir() else {}


def composition_shapes(catalogue=CATALOGUE):
    """{composition: {'shape': default shape, 'variants': {variant: shape}}} read from the catalogue headers."""
    shapes = {}
    for path in sorted((catalogue / 'compositions').glob('*.html')):
        head = fields(path.read_text(encoding='utf-8'))
        shapes[path.stem] = {'shape': head.get('shape', ''), 'variants': variant_shapes(path.stem, catalogue)}
    return shapes


# The shape a plan gives a section that is not a catalogue composition: a custom section is written as prose
# until it is written, and the closing conversion section is a block that stands out.
PLANNED_SHAPES = {'custom': 'text', 'conversion': 'band'}


def choose_forms(sections, hero_shape, shapes):
    """The form of each planned section, so that two neighbours do not share a shape when a variant can help.

    `sections` are a plan's sections that are kept, in order (dicts with `kind` and, for a composition, its name in
    `composition`). Returns one dict per section: `shape`, `variant` (None for the composition's own form) and
    `reason`. A composition whose own shape repeats the previous section's takes its first variant with another
    shape, preferring one that does not repeat the next section's shape either."""
    def own(section):
        if section['kind'] == 'composition':
            return shapes[section['composition']]['shape']
        return PLANNED_SHAPES.get(section['kind'], 'text')

    forms, previous = [], hero_shape
    for index, section in enumerate(sections):
        shape, variant, reason = own(section), None, None
        if section['kind'] == 'composition' and shape == previous:
            following = own(sections[index + 1]) if index + 1 < len(sections) else None
            options = [(name, form) for name, form in shapes[section['composition']]['variants'].items()
                       if form != previous]
            options.sort(key=lambda item: item[1] == following)
            if options:
                variant, shape = options[0]
                reason = f'the previous section is also {previous}'
        forms.append({'shape': shape, 'variant': variant, 'reason': reason})
        previous = shape
    return forms


def rhythm_findings(shapes, limit=3):
    """Runs of `limit` or more consecutive sections with the same shape: [(first index, length, shape)]."""
    runs, start = [], 0
    for index in range(1, len(shapes) + 1):
        if index == len(shapes) or shapes[index] != shapes[start]:
            if index - start >= limit:
                runs.append((start, index - start, shapes[start]))
            start = index
    return runs


def css_block_name(css, opening):
    """The name written after `opening` in a marked block of the stylesheet, or None."""
    start = css.find(opening)
    if start < 0:
        return None
    return css[start + len(opening):css.find(' ', start + len(opening))].strip() or None


def header_layout(css):
    return css_block_name(css, HEADER_OPEN) or DEFAULT_HEADER


class _Sections(HTMLParser):
    """The top-level <section> elements of <main> (or of the page), with their classes and inner classes."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0          # open <section> elements
        self.in_main = False
        self.saw_main = False
        self.sections = []
        self.loose = []         # top-level sections outside <main>, used when the page has no <main>

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get('class') or '').split()
        if tag == 'main':
            self.in_main = self.saw_main = True
        if tag == 'section':
            if self.depth == 0:
                target = self.sections if self.in_main else self.loose
                target.append({'id': attributes.get('id') or '', 'classes': classes, 'inner': set(), 'tags': set()})
            self.depth += 1
            return
        if self.depth:
            current = (self.sections if self.in_main else self.loose)[-1]
            current['inner'].update(classes)
            current['tags'].add(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag == 'section':
            self.depth -= 1

    def handle_endtag(self, tag):
        if tag == 'section' and self.depth:
            self.depth -= 1
        elif tag == 'main':
            self.in_main = False


def _section_entry(section, shapes):
    classes = section['classes']
    for slug in classes:
        if slug in shapes:
            variant = next((c[len(slug) + 2:] for c in classes if c.startswith(slug + '--')), None)
            shape = shapes[slug]['variants'].get(variant, shapes[slug]['shape']) if variant else shapes[slug]['shape']
            return {'name': slug, 'variant': variant or 'default', 'shape': shape}
    inner = section['inner'] | set(classes)
    if 'card-grid' in inner:
        shape = 'cards'
    elif 'dark-band' in inner:
        shape = 'band'
    elif 'img' in section['tags'] or 'picture' in section['tags']:
        shape = 'media'
    else:
        shape = 'text'
    return {'name': section['id'] or 'custom', 'variant': 'custom', 'shape': shape}


def page_layout(html, catalogue=CATALOGUE, shapes=None):
    """{'hero': name or None, 'sections': [{'name', 'variant', 'shape'}, ...]} of one source page."""
    shapes = composition_shapes(catalogue) if shapes is None else shapes
    parser = _Sections()
    parser.feed(html)
    parser.close()
    found = parser.sections if parser.saw_main else parser.loose
    hero, sections = None, []
    for section in found:
        if section['id'] == 'hero':
            hero = next((c[len('hero--'):] for c in section['classes'] if c.startswith('hero--')), DEFAULT_HERO)
            continue
        if hero is None and not sections and 'inner-hero' in section['classes']:
            hero = 'inner'      # the title section of an inner page (breadcrumb, h1, lead): not a home hero
            continue
        sections.append(_section_entry(section, shapes))
    return {'hero': hero, 'sections': sections}


def site_layout(root, catalogue=CATALOGUE):
    """The layout signature of the project at `root`: header layout plus every page's hero and section shapes."""
    root = Path(root)
    css_path = root / 'src' / 'css' / 'site.css'
    css = css_path.read_text(encoding='utf-8') if css_path.is_file() else ''
    shapes = composition_shapes(catalogue)
    pages = {}
    pages_dir = root / 'src' / 'pages'
    for page in sorted(pages_dir.rglob('*.html')) if pages_dir.is_dir() else ():
        pages[page.relative_to(pages_dir).as_posix()] = page_layout(page.read_text(encoding='utf-8'), shapes=shapes)
    return {'header': header_layout(css), 'pages': pages}


def signature(layout, page='index.html'):
    """A short, comparable string for one page: `header | hero | shape shape ...`."""
    entry = layout['pages'].get(page, {'hero': None, 'sections': []})
    shapes = ' '.join(section['shape'] for section in entry['sections']) or '-'
    return f'{layout["header"]} | {entry["hero"] or "-"} | {shapes}'


def format_layout(layout, page=None):
    """Render a site's layout for a person; `page` limits it to one source page."""
    lines = [f'Header layout: {layout["header"]}']
    for name, entry in layout['pages'].items():
        if page is not None and name != page:
            continue
        lines.append('')
        lines.append(f'{name}: hero {entry["hero"] or "(none)"}')
        for index, section in enumerate(entry['sections'], 1):
            variant = '' if section['variant'] in ('default', 'custom') else f' ({section["variant"]})'
            lines.append(f'  {index:02d}. {section["name"]}{variant}: {section["shape"]}')
        lines.append(f'  signature: {signature(layout, name)}')
    return '\n'.join(lines)
