#!/usr/bin/env python3
"""legible: looks, the complete home-page designs of the catalogue: one per blueprint, each in three editions.

Standard library only. Used by `design.py look`, `plan` and `options`.

A theme changes the colours and the lettering of a page; a look *is* the page. Each one starts from an object of the
trade (the printed menu of a bar, the installer's drawing, the weekly timetable of an academy), so the home page is
recognisable before anything is read. It lives in `resources/design/looks/<blueprint>/`:

  look.html        the whole <main> of the home page, with sample text in English and Spanish: `[[English|Español]]`
  look.css         its rules, written with tokens only
  <edition>.css    one `:root` of colours and lettering; three per look, so two bars do not get the same site

and `looks/frame.css` holds what every look shares. The template has parts that depend on the material:
`<!-- photo -->...<!-- /photo -->` and `<!-- no-photo -->...<!-- /no-photo -->` (a look must be complete without a
single photograph), and `<!-- art: name -->...<!-- /art -->` for the drawings of different trades.

A look is applied through the theme block of `src/css/site.css`, as `look-<look>-<edition>`, so inner pages, header
and footer take its colours and lettering. Every section carries a SAMPLE COPY comment, and every element whose text
could be taken for a fact carries `data-sample`; `check_site.py --prelaunch` blocks while either is left.
"""
import hashlib
import json
import re
from pathlib import Path

LEGIBLE = Path(__file__).resolve().parent
import accessibility  # noqa: E402
import design  # noqa: E402
import layouts  # noqa: E402

PREFIX = 'look-'
MAIN = re.compile(r'<main\b[^>]*>.*?</main>', re.S)
BILINGUAL = re.compile(r'\[\[([^|\]]*)\|([^\]]*)\]\]')
ART = re.compile(r'<!-- art: ([a-z-]+) -->\n(.*?)<!-- /art -->\n', re.S)
MATERIAL = ('photo',)


def look_names(catalogue=design.CATALOGUE):
    folder = catalogue / 'looks'
    return sorted(path.parent.name for path in folder.glob('*/look.html')) if folder.is_dir() else []


def _words(value):
    return [item.strip() for item in (value or '').split(',') if item.strip()]


def _file(look, name, catalogue):
    path = catalogue / 'looks' / look / name
    try:
        return path.read_text(encoding='utf-8')
    except OSError as exc:
        raise design.Problem(f'cannot read looks/{look}/{name}: {exc}') from exc


def read_look(look, catalogue=design.CATALOGUE):
    """{'template', 'rules', 'summary', 'editions', 'material', 'art'} of a look."""
    if look not in look_names(catalogue):
        raise design.Problem(f'there is no look "{look}". Available: {", ".join(look_names(catalogue))}')
    text = _file(look, 'look.html', catalogue)
    fields = design.header(text)
    if fields.get('look') != look or not fields.get('summary') or not _words(fields.get('editions')):
        raise design.Problem(f'looks/{look}/look.html must declare look: {look}, summary: and editions:')
    template = design.HEADER_RE.sub('', text, count=1).strip() + '\n'
    if not MAIN.fullmatch(template.strip()):
        raise design.Problem(f'looks/{look}/look.html must hold exactly one <main>')
    frame = (catalogue / 'looks' / 'frame.css').read_text(encoding='utf-8')
    rules = '\n'.join(design.HEADER_RE.sub('', css, count=1).strip()
                      for css in (frame, _file(look, 'look.css', catalogue)))
    return {'template': template, 'rules': rules, 'summary': fields['summary'],
            'editions': _words(fields['editions']), 'material': _words(fields.get('material')),
            'art': _words(fields.get('art'))}


def read_edition(look, edition, catalogue=design.CATALOGUE):
    """(declarations, summary) of one edition: a complete set of tokens, like a theme's."""
    if edition not in read_look(look, catalogue)['editions']:
        raise design.Problem(f'the {look} look has no "{edition}" edition. '
                             f'Its editions: {", ".join(read_look(look, catalogue)["editions"])}')
    text = _file(look, f'{edition}.css', catalogue)
    root = design.ROOT_RE.search(text)
    decls = [(name, value.strip()) for name, value in design.DECL_RE.findall(root.group(1))] if root else []
    values = dict(decls)
    if len(values) != len(decls) or not re.fullmatch(r'#[0-9A-Fa-f]{6}', values.get('--bg', '')) \
            or values.get('color-scheme') not in ('light', 'dark'):
        raise design.Problem(f'looks/{look}/{edition}.css needs a :root with --bg as #RRGGBB, a color-scheme '
                             'and no repeated token')
    return decls, design.header(text).get('summary', '')


def edition_order(look, seed=None, catalogue=design.CATALOGUE):
    """The editions of a look; with a seed (the site's name) in an order of its own, always the same for that name."""
    editions = read_look(look, catalogue)['editions']
    if not seed:
        return editions
    first = int(hashlib.sha256(f'{look}:{seed}'.encode('utf-8')).hexdigest(), 16) % len(editions)
    return editions[first:] + editions[:first]


def theme_name(look, edition):
    return f'{PREFIX}{look}-{edition}'


def current_look(css):
    """(look, edition) of a stylesheet that wears a look, or None."""
    name = layouts.css_block_name(css, design.THEME_OPEN) or ''
    for look in look_names():
        if name.startswith(f'{PREFIX}{look}-'):
            return look, name[len(f'{PREFIX}{look}-'):]
    return None


def look_css(css, look, edition, catalogue=design.CATALOGUE):
    """`css` wearing the look. A look brings its own header, so a header-layout block is taken out."""
    decls, _ = read_edition(look, edition, catalogue)
    css = design.header_css(css, layouts.DEFAULT_HEADER, '')
    return design.themed_css(css, theme_name(look, edition), decls, read_look(look, catalogue)['rules'])


def render(look, language='en', material=(), art=None, catalogue=design.CATALOGUE, notices=True):
    """The <main> of a look in one language (Spanish for `es`, English for any other), for the material there is."""
    data = read_look(look, catalogue)
    unknown = sorted(set(material) - set(MATERIAL))
    if unknown:
        raise design.Problem(f'a look takes --has {", ".join(MATERIAL)} (not {", ".join(unknown)})')
    if art is not None and art not in data['art']:
        raise design.Problem(f'the {look} look has no "{art}" drawing'
                             + (f'. Its drawings: {", ".join(data["art"])}' if data['art'] else ''))
    drop, keep = ('no-photo', 'photo') if 'photo' in material else ('photo', 'no-photo')
    text = re.sub(rf'<!-- {drop} -->\n.*?<!-- /{drop} -->\n', '', data['template'], flags=re.S)
    text = re.sub(rf'<!-- /?{keep} -->\n', '', text)
    chosen = art or (data['art'][0] if data['art'] else None)
    text = ART.sub(lambda m: m.group(2) if m.group(1) == chosen else '', text)
    spanish = (language or 'en').split('-')[0].lower() == 'es'
    text = BILINGUAL.sub(lambda m: m.group(2 if spanish else 1), text)
    lines = []
    for line in text.strip().splitlines():
        if re.match(r'</?main\b', line):
            lines.append(line)
        elif re.match(r'</?section\b', line):
            lines.append('  ' + line)
            section = re.search(r'\bid="([^"]+)"', line)
            if notices and line.startswith('<section'):
                notice = (f'<!-- SAMPLE COPY: look {look}, {section.group(1)}; replace the text, and each data-sample '
                          'value with a confirmed fact (then delete the attribute and this comment) -->')
                # A section written on one line keeps its notice before it, still inside <main>.
                lines.insert(len(lines) - 1 if '</section>' in line else len(lines),
                             ('  ' if '</section>' in line else '    ') + notice)
        else:
            lines.append('    ' + line)
    return '\n'.join(lines)


def _written_sections(main):
    """The sections of a <main> that no longer are (or never were) sample copy."""
    count = len(re.findall(r'<section\b', main))
    return count - min(count, main.count('<!-- SAMPLE COPY'))


def apply_look(root, look, edition=None, page='src/pages/index.html', material=(), art=None, replace=False,
               catalogue=design.CATALOGUE):
    """Give the home page of the project at `root` a look. Returns (written paths, edition, whether the page changed).

    On a page that already wears the look only the edition changes, and what is written there stays. Otherwise the
    page's <main> is replaced: its front matter and its JSON-LD are kept, and a page with content that is not sample
    copy is only replaced with `replace`."""
    root = Path(root).resolve()
    paths = {'css': root / 'src/css/site.css', 'site': root / 'src/data/site.json', 'layout': root / 'src/layout.html'}
    candidate = Path(page) if Path(page).is_absolute() else root / page
    design._assert_safe_project_paths(root, [*paths.values(), candidate])
    design._assert_safe_source_tree(root)
    pages = root / 'src' / 'pages'
    if not candidate.is_file() or candidate.suffix != '.html' or not candidate.resolve().is_relative_to(pages):
        raise design.Problem('the target page must be an existing .html file inside src/pages/')
    text = candidate.read_text(encoding='utf-8')
    css = paths['css'].read_text(encoding='utf-8')
    config = json.loads(paths['site'].read_text(encoding='utf-8'))
    edition = edition or edition_order(look, ' '.join(str(config.get('site_name') or '').split()), catalogue)[0]
    decls, _ = read_edition(look, edition, catalogue)

    mains = list(MAIN.finditer(text))
    if len(mains) != 1:
        raise design.Problem(f'{candidate.name} must have exactly one <main>')
    worn = re.search(r'<main\b[^>]*\blook-([a-z-]+)', mains[0].group(0))
    updated = text
    if replace or not worn or worn.group(1) != look:
        written = _written_sections(mains[0].group(0))
        if written and not replace:
            raise design.Problem(f'{candidate.name} has {written} section(s) that are not sample copy, and a look '
                                 'replaces the whole <main>. Save what you need and pass --replace')
        main = render(look, config.get('language'), material, art, catalogue)
        updated = text[:mains[0].start()] + main + text[mains[0].end():]
    themed = design.themed_changes(root, theme_name(look, edition), dict(decls),
                                   look_css(css, look, edition, catalogue))
    changes = themed + ([(candidate, updated)] if updated != text else [])
    design._write_transaction(changes)
    return [path for path, _ in changes], edition, updated != text


def plan_entry(blueprint, seed=None, material=(), catalogue=design.CATALOGUE):
    """What a plan says about the blueprint's look, or None when the catalogue has none."""
    if blueprint not in look_names(catalogue):
        return None
    data = read_look(blueprint, catalogue)
    order = edition_order(blueprint, seed, catalogue)
    has = ' --has photo' if 'photo' in material and 'photo' in data['material'] else ''
    return {
        'name': blueprint, 'summary': data['summary'], 'edition': order[0], 'editions': order,
        'edition_summary': read_edition(blueprint, order[0], catalogue)[1], 'art': data['art'],
        'command': f'python3 -B -I legible/design.py look {blueprint} --edition {order[0]}{has} --replace',
    }


def validate_looks(catalogue=design.CATALOGUE):
    """Render every look in every language, material and drawing, and audit every edition's colours."""
    base = (LEGIBLE / 'resources' / 'design' / 'looks' / 'frame.css').read_text(encoding='utf-8')
    if not base.strip():
        raise design.Problem('looks/frame.css is empty')
    for look in look_names(catalogue):
        data = read_look(look, catalogue)
        for edition in data['editions']:
            read_edition(look, edition, catalogue)
        for language in ('en', 'es'):
            for material in ((), ('photo',)):
                for art in data['art'] or [None]:
                    main = render(look, language, material, art, catalogue)
                    if '[[' in main or '<!-- photo' in main or '<!-- art' in main:
                        raise design.Problem(f'looks/{look}/look.html has an unresolved marker')
    return look_names(catalogue)
