#!/usr/bin/env python3
"""legible: looks, the complete home-page designs of the catalogue: one per blueprint, each in three editions.

Standard library only. Used by `design.py look`, `plan` and `options`.

A theme changes the colours and the lettering of a page; a look *is* the page. Each one starts from an object of the
trade (the printed menu of a bar, the installer's drawing, the weekly timetable of an academy), so the home page is
recognisable before anything is read. It lives in `resources/design/looks/<blueprint>/`:

  look.html        the whole <main> of the home page, with sample text in English and Spanish: `[[English|Español]]`
  look.css         its rules, written with tokens only
  <edition>.css    one `:root` of colours and lettering; three per look
  form-<form>.css  the rules of a second form: the same sections composed, ordered and coloured differently

An edition and a form are drawn from the site's name, so two bars get a different site, not the same one in another
colour. The first form of a look is look.css itself; `order:` in look.html gives the section order of the second.
`ground: pop` there says that the pop colour is the ground of a hero, which matters to a brand colour (brand_colour.py).

and `looks/frame.css` holds what every look shares. The template has parts that depend on the material:
`<!-- photo -->...<!-- /photo -->` and `<!-- no-photo -->...<!-- /no-photo -->` (a look must be complete without a
single photograph), and `<!-- art: name -->...<!-- /art -->` for the drawings of different trades.

A look is applied through the theme block of `src/css/site.css`, as `look-<look>-<edition>`, so inner pages, header
and footer take its colours and lettering. Every section carries a SAMPLE COPY comment, and every element whose text
could be taken for a fact carries `data-sample`; `check_site.py --prelaunch` blocks while either is left. The samples
that site.json can answer also carry `data-fill` (phone, contact, address, week): when the fact is there, the look
writes it, with its `tel:` or `mailto:` link, instead of the sample.
"""
import hashlib
import html
import json
import re
from pathlib import Path

LEGIBLE = Path(__file__).resolve().parent
import accessibility  # noqa: E402
import brand_colour  # noqa: E402
import business  # noqa: E402
import design  # noqa: E402
import layouts  # noqa: E402

PREFIX = 'look-'
LONG_WORD = 9     # letters: from here on, a word of the name does not fit in the largest headings
LONG_NAME, LONGEST_NAME = 22, 40     # letters of the whole name: it takes two lines in those headings, or many
LONG_MAIL = 20    # letters: from here on, an email does not fit on one line in the size of a closing heading
LONG_PHONE = 14   # characters: from here on, a phone (one with its prefix) takes the column of the heading beside it
MAIN = re.compile(r'<main\b[^>]*>.*?</main>', re.S)
BILINGUAL = re.compile(r'\[\[([^|\]]*)\|([^\]]*)\]\]')
BRAND = re.compile(r'^/\* brand: (#[0-9A-F]{6}) \*/$', re.M)
ART = re.compile(r'<!-- art: ([a-z-]+) -->\n(.*?)<!-- /art -->\n', re.S)
MATERIAL = ('photo',)
SECTION = re.compile(r'(?:<!-- photo -->\n)?<section\b.*?</section>\n(?:<!-- /photo -->\n)?', re.S)
WEEK = ('Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su')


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
            'art': _words(fields.get('art')),
            'types': dict(item.split('=', 1) for item in _words(fields.get('types'))),
            'forms': _words(fields.get('forms')) or ['cover'],
            'order': _words(fields.get('order')), 'main_pop': fields.get('ground') == 'pop'}


def form_css(look, form, catalogue=design.CATALOGUE):
    """The rules a form adds to look.css: none for the first form of the look."""
    forms = read_look(look, catalogue)['forms']
    if form is None or form == forms[0]:
        return ''
    if form not in forms:
        raise design.Problem(f'the {look} look has no "{form}" form. Its forms: {", ".join(forms)}')
    return design.HEADER_RE.sub('', _file(look, f'form-{form}.css', catalogue), count=1).strip()


def art_for(look, schema_type, catalogue=design.CATALOGUE):
    """The drawing that suits a Schema.org @type, or None when the look does not say."""
    kinds = schema_type if isinstance(schema_type, list) else [schema_type]
    return next((art for kind, art in read_look(look, catalogue)['types'].items() if kind in kinds), None)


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


def form_order(look, seed=None, catalogue=design.CATALOGUE):
    """The forms of a look, in the order drawn by the site's name (independently of the edition)."""
    forms = read_look(look, catalogue)['forms']
    if not seed:
        return forms
    first = int(hashlib.sha256(f'{look}:{seed}:composition'.encode('utf-8')).hexdigest(), 16) % len(forms)
    return forms[first:] + forms[:first]


def theme_name(look, edition):
    return f'{PREFIX}{look}-{edition}'


def current_look(css):
    """(look, edition) of a stylesheet that wears a look, or None."""
    name = layouts.css_block_name(css, design.THEME_OPEN) or ''
    for look in look_names():
        if name.startswith(f'{PREFIX}{look}-'):
            return look, name[len(f'{PREFIX}{look}-'):]
    return None


def read_brand(value):
    """`value` as #RRGGBB in capitals. A colour that is almost white is refused: it would leave nothing to see."""
    value = str(value).strip().upper()
    if not brand_colour.HEX.fullmatch(value):
        raise design.Problem(f'--brand takes one colour as "#RRGGBB" (not "{value}"), or none to take it off')
    if brand_colour.is_light(value, brand_colour.WHITISH):
        raise design.Problem(f'{value} is almost white, so a page cannot wear it: give the other colour of the brand')
    return value


def current_brand(css):
    """The brand colour (#RRGGBB) that the look of a stylesheet wears, or None."""
    start = css.find(design.THEME_OPEN) if current_look(css) else -1
    found = BRAND.search(css, start, css.find(design.THEME_CLOSE, start)) if start >= 0 else None
    return found.group(1) if found else None


def edition_tokens(look, edition, brand=None, catalogue=design.CATALOGUE):
    """The declarations of an edition, wearing the brand colour when there is one."""
    decls, _ = read_edition(look, edition, catalogue)
    if not brand:
        return decls
    return list(brand_colour.wear(dict(decls), brand, read_look(look, catalogue)['main_pop']).items())


def shows_pop(look, catalogue=design.CATALOGUE):
    """Whether a look has any ground of the pop colour: a section with the shared class, or one of its own rules."""
    return ('lk-pop' in read_look(look, catalogue)['template']
            or 'var(--pop)' in _file(look, 'look.css', catalogue))


def look_css(css, look, edition, catalogue=design.CATALOGUE, form=None, brand=None):
    """`css` wearing the look. A look brings its own header, so a header-layout block is taken out."""
    decls = edition_tokens(look, edition, brand, catalogue)
    css = design.header_css(css, layouts.DEFAULT_HEADER, '')
    rules = '\n'.join(part for part in (
        f'/* brand: {brand} */' if brand else '', read_look(look, catalogue)['rules'], form_css(look, form, catalogue)) if part)
    return design.themed_css(css, theme_name(look, edition), decls, rules)


def _week_html(config, spanish):
    """The seven days of the door sign, from `opening_hours`. A day without a period is closed only when the owner
    says so (`opening_hours_closed`); otherwise it stays a sample to confirm."""
    hours = {day: [] for day in WEEK}
    for days, opens, closes in business.read_opening_hours(config):
        for day in days:
            hours[day].append(' – '.join(re.sub(r'^0(?=\d)', '', time) for time in (opens, closes)))
    names = 'LMXJVSD' if spanish else ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
    days = []
    for name, day in zip(names, WEEK):
        if hours[day]:
            days.append(f'<li><b>{name}</b><span>{"<br>".join(hours[day])}</span></li>')
        else:
            mark = '' if config.get('opening_hours_closed') is True else ' data-sample'
            days.append(f'<li class="ho-shut"><b>{name}</b><span{mark}>{"Cerrado" if spanish else "Closed"}</span></li>')
    return ''.join(days)


def fill_facts(main, config=None):
    """Write into `main` what site.json already knows: the phone and the email with their links, the address and the
    week. A sample that site.json cannot answer keeps its `data-sample` (and its `data-fill`, for the next run)."""
    config = config or {}
    spanish = str(config.get('language') or 'en').split('-')[0].lower() == 'es'
    phone, email = (str(config.get(key) or '').strip() for key in ('phone_e164', 'contact_email'))
    call, write = '<a href="tel:+{{phone_digits}}">', '<a href="mailto:{{contact_email}}">'
    facts = {}
    if phone:
        shown = str(config.get('phone_display') or '').strip() or phone
        width = round(118 * len(shown))
        facts['phone'] = call + '{{phone_display}}</a>'
        facts['figure'] = (f'{call}<svg viewBox="0 0 {width} 250" role="img" aria-label="{html.escape(shown, quote=True)}">'
                           f'<text x="0" y="238" textLength="{width}" lengthAdjust="spacingAndGlyphs">'
                           '{{phone_display}}</text></svg></a>')
    if phone or email:
        facts['contact'] = ((call + '{{phone_display}}</a>') if phone else '') + (
            (write + '{{contact_email}}</a>') if email else '')
    if str(config.get('street_address') or '').strip():
        facts['address'] = html.escape(str(config['street_address']).strip())
    if config.get('opening_hours'):
        facts['week'] = _week_html(config, spanish)
    for kind, value in facts.items():
        main = re.sub(rf'<(\w+)((?: [^<>]*)?) data-sample data-fill="{kind}">.*?</\1>',
                      lambda m: f'<{m.group(1)}{m.group(2)}>{value}</{m.group(1)}>', main, flags=re.S)
    return main


def _ordered(template, order, look):
    """The template with its sections in another order; one that `order` does not name follows its predecessor."""
    groups, last = {}, None
    blocks = SECTION.findall(template)
    for block in blocks:
        name = re.search(r'<section\b[^>]*\bid="([^"]+)"', block).group(1)
        if name in order:
            last = name
        groups.setdefault(last, []).append(block)
    if set(groups) != set(order):
        raise design.Problem(f'looks/{look}/look.html: an order must name sections of the look, starting with the hero')
    start = template.index(blocks[0])
    end = template.index(blocks[-1]) + len(blocks[-1])
    return template[:start] + ''.join(''.join(groups[name]) for name in order) + template[end:]


def render(look, language='en', material=(), art=None, catalogue=design.CATALOGUE, notices=True, form=None):
    """The <main> of a look in one language (Spanish for `es`, English for any other), for the material there is."""
    data = read_look(look, catalogue)
    unknown = sorted(set(material) - set(MATERIAL))
    if unknown:
        raise design.Problem(f'a look takes --has {", ".join(MATERIAL)} (not {", ".join(unknown)})')
    if art is not None and art not in data['art']:
        raise design.Problem(f'the {look} look has no "{art}" drawing'
                             + (f'. Its drawings: {", ".join(data["art"])}' if data['art'] else ''))
    form_css(look, form, catalogue)     # an unknown form is refused
    if form not in (None, data['forms'][0]):
        data['template'] = _ordered(data['template'], data['order'], look)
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
    lines[0] = main_tag(look, form, catalogue)
    return '\n'.join(lines)


def _written_sections(main):
    """The sections of a <main> that no longer are (or never were) sample copy."""
    count = len(re.findall(r'<section\b', main))
    return count - min(count, main.count('<!-- SAMPLE COPY'))


def main_tag(look, form=None, catalogue=design.CATALOGUE, name='', email='', phone=''):
    """The <main> of a look. `long-name` marks a business name with a long word or of many letters, which three looks set
    in huge letters: their rules make it smaller, so that it is not cut in the middle and leaves room for the button;
    `longest-name` marks one of 40 letters or more. `long-mail` does the same for the email that some
    looks write large at the end, and `long-phone` for the phone that `local-service` writes large in its cover."""
    first = read_look(look, catalogue)['forms'][0]
    long_word = max(map(len, re.split(r'[\s-]+', name))) >= LONG_WORD
    long_name = ' long-name' if long_word or len(name) >= LONG_NAME else ''
    long_name += ' longest-name' if len(name) >= LONGEST_NAME else ''
    long_mail = ' long-mail' if len(email) >= LONG_MAIL else ''
    long_phone = ' long-phone' if len(phone) >= LONG_PHONE else ''
    return (f'<main id="main" class="look look-{look}{"" if form in (None, first) else f" form-{form}"}'
            f'{long_name}{long_mail}{long_phone}">')


def _entity_type(root):
    """The Schema.org @type of the site's main node, or None."""
    try:
        nodes = json.loads((root / 'src/data/entity.json').read_text(encoding='utf-8'))
        return next(node.get('@type') for node in nodes if str(node.get('@id', '')).endswith('#business'))
    except (OSError, ValueError, StopIteration, AttributeError, TypeError):
        return None


def apply_look(root, look, edition=None, page='src/pages/index.html', material=(), art=None, replace=False,
               catalogue=design.CATALOGUE, form=None, brand=None):
    """Give the home page of the project at `root` a look. Returns (written paths, edition, whether its content is new).

    On a page that already wears the look only the edition and the form change, what is written there stays, and the
    samples that site.json can answer by now are filled in. Otherwise the
    page's <main> is replaced: its front matter and its JSON-LD are kept, and a page with content that is not sample
    copy is only replaced with `replace`. `brand` (#RRGGBB) recolours the edition; without it the site keeps the brand
    colour it already wears, if any, and 'none' takes it off."""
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
    seed = ' '.join(str(config.get('site_name') or '').split())
    edition = edition or edition_order(look, seed, catalogue)[0]
    if art is None:
        art = art_for(look, _entity_type(root), catalogue)
    if brand is None:
        brand = current_brand(css)
    else:
        brand = None if brand.strip().lower() == 'none' else read_brand(brand)
    decls = edition_tokens(look, edition, brand, catalogue)

    mains = list(MAIN.finditer(text))
    if len(mains) != 1:
        raise design.Problem(f'{candidate.name} must have exactly one <main>')
    worn = re.search(r'<main\b[^>]*\blook-([a-z-]+)', mains[0].group(0))
    worn_form = re.search(r'<main\b[^>]*\bform-([a-z-]+)', mains[0].group(0))
    rewritten = False
    if replace or not worn or worn.group(1) != look:
        written = _written_sections(mains[0].group(0))
        if written and not replace:
            raise design.Problem(f'{candidate.name} has {written} section(s) that are not sample copy, and a look '
                                 'replaces the whole <main>. Save what you need and pass --replace')
        form = form or form_order(look, seed, catalogue)[0]
        main, rewritten = render(look, config.get('language'), material, art, catalogue, form=form), True
    else:
        form = form or (worn_form.group(1) if worn_form else read_look(look, catalogue)['forms'][0])
        main = mains[0].group(0)
    email, phone, shown = (str(config.get(key) or '').strip() for key in ('contact_email', 'phone_e164', 'phone_display'))
    tag = main_tag(look, form, catalogue, seed, email, shown or phone)
    main = re.sub(r'^<main\b[^>]*>', tag, fill_facts(main, config))
    updated = text[:mains[0].start()] + main + text[mains[0].end():]
    themed = design.themed_changes(root, theme_name(look, edition), dict(decls),
                                   look_css(css, look, edition, catalogue, form, brand))
    changes = themed + ([(candidate, updated)] if updated != text else [])
    design._write_transaction(changes)
    return [path for path, _ in changes], edition, rewritten


def plan_entry(blueprint, seed=None, material=(), catalogue=design.CATALOGUE, schema_type=None):
    """What a plan says about the blueprint's look, or None when the catalogue has none."""
    if blueprint not in look_names(catalogue):
        return None
    data = read_look(blueprint, catalogue)
    order = edition_order(blueprint, seed, catalogue)
    forms = form_order(blueprint, seed, catalogue)
    art = art_for(blueprint, schema_type, catalogue)
    has = ' --has photo' if 'photo' in material and 'photo' in data['material'] else ''
    return {
        'name': blueprint, 'summary': data['summary'], 'edition': order[0], 'editions': order,
        'edition_summary': read_edition(blueprint, order[0], catalogue)[1], 'art': data['art'],
        'form': forms[0], 'forms': forms,
        'command': f'python3 -B -I legible/design.py look {blueprint} --edition {order[0]} --form {forms[0]}{has}'
                   + (f' --art {art}' if art else '') + ' --replace',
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
                    for form in data['forms']:
                        main = render(look, language, material, art, catalogue, form=form)
                        if '[[' in main or '<!-- photo' in main or '<!-- art' in main:
                            raise design.Problem(f'looks/{look}/look.html has an unresolved marker')
    return look_names(catalogue)
