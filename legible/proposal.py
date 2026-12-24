#!/usr/bin/env python3
"""legible: three visual options for a site, and static previews to choose between them by looking.

Standard library only. Used by `design.py options`; it reads the catalogue and the project and writes only the
previews, under the git-ignored `intake/previews/` (never `src/` or `dist/`).

An option is one combination of the pieces that decide how a site looks: a theme, a header layout, a hero layout
and the forms of the sections (the plan's composition variants). The three options have fixed roles:

  A  the safest: the plan itself, the same with or without a seed;
  B  the most different from A that still fits the blueprint;
  C  between the two: as far from both as the catalogue allows, keeping the closest choices to the blueprint.

Every option only uses pieces the blueprint offers and the owner's material allows (a hero that needs a photograph
is left out without `--has photo`), and an owner's theme (`--theme`) is kept in all three: then only the form varies.
Two options differ in at least two of the four pieces whenever the blueprint has room for it.

The seed (the site's name, from `design.py options`) reorders choices of near rank for B and C, still favouring the
blueprint's first ones: the same business always gets the same three options, and two bars get different B and C. The seed is used
only here, to propose; nothing in the build depends on it.
"""
import hashlib
import html
import json
import random
import re
import shutil
from pathlib import Path

LEGIBLE = Path(__file__).resolve().parent
import accessibility  # noqa: E402
import design  # noqa: E402
import layouts  # noqa: E402
import looks  # noqa: E402

ROLES = (('A', 'safest', 'the plan: the blueprint\'s first choices for this material'),
         ('B', 'most different', 'the most different from A that still fits the blueprint'),
         ('C', 'in between', 'as far from A and B as the catalogue allows, close to the blueprint'))
PIECES = ('theme', 'header', 'hero', 'forms')
PREVIEW_DIR = Path('intake') / 'previews'


def _luminance(hex_colour):
    return accessibility.relative_luminance(accessibility.parse_color(hex_colour))


def theme_distance(first, second, catalogue=design.CATALOGUE):
    """How different two themes look: light against dark counts most, then the background and the accent."""
    if first == second:
        return 0.0
    a, b = (design._theme_metadata(slug, catalogue)[3] for slug in (first, second))
    scheme = 2.0 if a['color-scheme'] != b['color-scheme'] else 0.0
    background = abs(_luminance(a['--bg']) - _luminance(b['--bg']))
    accent = sum(abs(int(a['--accent'][i:i + 2], 16) - int(b['--accent'][i:i + 2], 16)) for i in (1, 3, 5)) / 765
    return 1.0 + scheme + background + accent


def _forms(plan_sections, hero_shape, shapes, change=False):
    """{composition: variant or None} for the kept sections: the plan's rhythm, or with `change` another form
    wherever one exists that does not repeat a neighbour's shape."""
    kept = [s for s in plan_sections if s['status'] != 'omitted' and s['kind'] != 'hero']
    forms = layouts.choose_forms(kept, hero_shape, shapes)
    chosen = {}
    previous = hero_shape
    for index, (section, form) in enumerate(zip(kept, forms)):
        shape, variant = form['shape'], form['variant']
        if change and section['kind'] == 'composition' and variant is None:
            following = forms[index + 1]['shape'] if index + 1 < len(forms) else None
            for name, other in shapes[section['composition']]['variants'].items():
                if other not in (previous, following):
                    shape, variant = other, name
                    break
        if section['kind'] == 'composition':
            chosen[section['composition']] = variant
        previous = shape
    return chosen


def _signature(option, plan_sections, shapes, catalogue):
    kept = [s for s in plan_sections if s['status'] != 'omitted' and s['kind'] != 'hero']
    out = []
    for section in kept:
        if section['kind'] == 'composition':
            variant = option['forms'].get(section['composition'])
            entry = shapes[section['composition']]
            out.append(entry['variants'][variant] if variant else entry['shape'])
        else:
            out.append(layouts.PLANNED_SHAPES.get(section['kind'], 'text'))
    return f'{option["header"]} | {option["hero"]} | ' + (' '.join(out) or '-')


def distance(first, second):
    """The pieces in which two options differ."""
    return [piece for piece in PIECES if first[piece] != second[piece]]


def build_options(blueprint, theme=None, material=(), omit=None, action=None, config=None, schema_type=None,
                  count=3, seed=None, catalogue=design.CATALOGUE):
    """Up to `count` (1 to 3) options for `blueprint`, each with its pieces, signature and the commands that apply it.

    `seed` (any text, such as the site's name) reorders the choices of equal rank, so that two sites of the same
    kind get different options; the same seed always gives the same options. Without a seed the order is the
    blueprint's own."""
    if not 1 <= count <= len(ROLES):
        raise design.Problem(f'--count takes 1, 2 or 3 (not {count})')
    plan = design.build_design_plan(blueprint, theme, catalogue=catalogue, action=action, omit=omit, config=config,
                                    schema_type=schema_type, material=material)
    data = design.read_blueprint(blueprint, catalogue)
    shapes = layouts.composition_shapes(catalogue)
    rng = random.Random(hashlib.sha256(f'{blueprint}:{seed}'.encode('utf-8')).hexdigest()) if seed else None

    themes = [theme] if theme else list(data['theme_suggestions'])
    headers = list(data['header_options'])
    heroes = [name for name in data['hero_options']
              if not design.read_hero(name, catalogue)[2].get('requires')
              or design.read_hero(name, catalogue)[2]['requires'] in set(material or ())] or [layouts.DEFAULT_HERO]

    def rank(items):
        """Positions used to break ties: the blueprint's order, or with a seed a shuffled order of equal weight
        that still favours the blueprint's first choices (each position counts half the one before)."""
        if rng is None:
            return {item: index for index, item in enumerate(items)}
        keys = {item: rng.random() * (1.5 ** index) for index, item in enumerate(items)}
        return {item: position for position, item in enumerate(sorted(items, key=keys.get))}

    theme_rank, header_rank, hero_rank = rank(themes), rank(headers), rank(heroes)
    # A is always the plan: what `design.py plan` proposes with the same arguments. The seed moves only B and C.
    first = {'theme': plan['theme']['name'], 'header': plan['header']['name'], 'hero': plan['hero']['name']}

    def generic(option):
        return (option['header'], option['hero']) == layouts.GENERIC_LOOK

    # B and C never repeat the generic opening (bar | stack) when the blueprint offers another header or hero;
    # the plan already avoids it for A in the same case.
    avoid_generic = len(headers) > 1 or len(heroes) > 1

    candidates = []
    for theme_name in themes:
        for header_name in headers:
            for hero_name in heroes:
                hero_shape = design.read_hero(hero_name, catalogue)[2].get('shape', 'text')
                for change in (False, True):
                    forms = _forms(plan['sections'], hero_shape, shapes, change)
                    option = {'theme': theme_name, 'header': header_name, 'hero': hero_name,
                              'forms': forms, 'changed_forms': change}
                    option['closeness'] = (theme_rank[theme_name] + header_rank[header_name] + hero_rank[hero_name]
                                           + int(change))
                    if option not in candidates:
                        candidates.append(option)
    unique, seen = [], set()
    for option in candidates:
        key = (option['theme'], option['header'], option['hero'], json.dumps(option['forms'], sort_keys=True))
        if key not in seen:
            seen.add(key)
            unique.append(option)

    a = next(o for o in unique if o['theme'] == first['theme'] and o['header'] == first['header']
             and o['hero'] == first['hero'] and not o['changed_forms'])
    chosen = [a]
    unique = [o for o in unique if o is a or not (avoid_generic and generic(o))]
    if count >= 2:
        b = max((o for o in unique if o is not a),
                key=lambda o: (len(distance(o, a)), theme_distance(o['theme'], a['theme'], catalogue),
                               -o['closeness']), default=None)
        if b is not None:
            chosen.append(b)
    if count >= 3 and len(chosen) == 2:
        b = chosen[1]
        c = max((o for o in unique if o not in chosen),
                key=lambda o: (min(len(distance(o, a)), len(distance(o, b))), -o['closeness'],
                               -abs(theme_distance(o['theme'], a['theme'], catalogue)
                                    - theme_distance(o['theme'], b['theme'], catalogue))), default=None)
        if c is not None:
            chosen.append(c)

    options = []
    for (label, role, meaning), option in zip(ROLES, chosen):
        theme_fields = design.read_theme(option['theme'], catalogue)[2]
        header_fields = design.read_header(option['header'], catalogue)[1]
        hero_fields = design.read_hero(option['hero'], catalogue)[2]
        commands = [f'python3 -B -I legible/design.py theme {option["theme"]}',
                    f'python3 -B -I legible/design.py header {option["header"]}',
                    f'python3 -B -I legible/design.py hero {option["hero"]} --page src/pages/index.html']
        after = 'hero'      # in plan order, above the conversion section the author wrote with the hero
        for section in plan['sections']:
            if section['kind'] == 'composition' and section['status'] != 'omitted':
                variant = option['forms'].get(section['composition'])
                commands.append(f'python3 -B -I legible/design.py add {section["composition"]} '
                                f'--page src/pages/index.html --after {after}' + (f' --variant {variant}' if variant else ''))
                after = design.composition_section_id(section['composition'], catalogue)
        options.append({
            'label': label, 'role': role, 'meaning': meaning,
            'theme': {'name': option['theme'], 'summary': theme_fields.get('summary', '')},
            'header': {'name': option['header'], 'summary': header_fields.get('summary', '')},
            'hero': {'name': option['hero'], 'summary': hero_fields.get('summary', ''),
                     'requires': hero_fields.get('requires')},
            'forms': {name: variant for name, variant in option['forms'].items() if variant},
            'signature': _signature(option, plan['sections'], shapes, catalogue),
            'commands': commands,
        })
    for item, option in zip(options, chosen):
        item['differs_from'] = {other['label']: distance(option, raw) for other, raw in zip(options, chosen)
                                if other is not item}
    notes = []
    if len(options) < count:
        notes.append(f'The blueprint and the owner\'s material leave room for only {len(options)} different option(s).')
    for item in options:
        close = [label for label, pieces in item['differs_from'].items() if len(pieces) < 2]
        if close and item['label'] > min(close):
            notes.append(f'Option {item["label"]} differs from {", ".join(close)} in fewer than two pieces: '
                         'the blueprint or the owner\'s theme leaves little room.')
    return {'blueprint': blueprint, 'seed': seed or None, 'material': sorted(material or ()),
            'theme_fixed_by_owner': bool(theme), 'plan': plan, 'options': options, 'notes': notes}


LOOK_ROLES = (('A', 'the trade', 'the complete design of this kind of business'),
              ('B', 'the trade, another character', 'the same trade composed another way: other form, order, colours and lettering'),
              ('C', 'built from pieces', 'a theme, a header, a hero and sections of the catalogue, instead of the look'))


def build_look_options(blueprint, material=(), omit=None, action=None, config=None, schema_type=None, count=3,
                       seed=None, art=None, catalogue=design.CATALOGUE):
    """Up to three options that start from the blueprint's look: two of its editions and the plan built from pieces.

    The seed (the site's name) decides which edition comes first, so two businesses of the same kind start apart."""
    if not 1 <= count <= len(LOOK_ROLES):
        raise design.Problem(f'--count takes 1, 2 or 3 (not {count})')
    result = build_options(blueprint, None, material, omit, action, config, schema_type, 1, seed, catalogue)
    pieces = dict(result['options'][0])
    data = looks.read_look(blueprint, catalogue)
    has = tuple(item for item in material if item in data['material'])
    art = art or looks.art_for(blueprint, schema_type, catalogue)
    options = []
    for (label, role, meaning), edition, form in zip(LOOK_ROLES[:2], looks.edition_order(blueprint, seed, catalogue),
                                                    looks.form_order(blueprint, seed, catalogue)):
        main = looks.render(blueprint, 'en', has, art, catalogue, form=form)
        layout = layouts.page_layout(main, catalogue)
        name, summary = looks.theme_name(blueprint, edition), looks.read_edition(blueprint, edition, catalogue)[1]
        options.append({
            'label': label, 'role': role, 'meaning': meaning,
            'look': {'name': blueprint, 'edition': edition, 'summary': data['summary'], 'material': list(has), 'art': art,
                     'form': form},
            'theme': {'name': name, 'summary': summary},
            'header': {'name': layouts.DEFAULT_HEADER, 'summary': ''},
            'hero': {'name': layout['hero'], 'summary': data['summary'], 'requires': None},
            'forms': {},
            'signature': f'{layouts.DEFAULT_HEADER} | {layout["hero"]} | '
                         + ' '.join(section['shape'] for section in layout['sections']),
            'commands': [f'python3 -B -I legible/design.py look {blueprint} --edition {edition} --form {form}'
                         + ''.join(f' --has {item}' for item in has) + (f' --art {art}' if art else '') + ' --replace'],
        })
    label, role, meaning = LOOK_ROLES[2]
    options.append(dict(pieces, label=label, role=role, meaning=meaning))
    options = options[:count]
    for item in options:
        item['differs_from'] = {
            other['label']: (['theme', 'form'] if item.get('look') and other.get('look') else list(PIECES))
            for other in options if other is not item}
    return dict(result, options=options, notes=[])


def format_options(result):
    """Render the options for a person, in the order they are shown."""
    lines = [f'Visual options for the {result["blueprint"]} blueprint'
             + (f' (seed: {result["seed"]})' if result['seed'] else '')]
    if result['theme_fixed_by_owner']:
        lines.append("The owner's theme is kept in every option; only the form varies.")
    for option in result['options']:
        lines += ['', f'Option {option["label"]}: {option["role"]} ({option["meaning"]})',
                  *([f'  Look: {option["look"]["name"]}, {option["look"]["edition"]} edition, '
                     f'{option["look"]["form"]} form — '
                     f'{option["look"]["summary"]}', f'  Edition: {option["theme"]["summary"]}',
                     f'  Command: {option["commands"][0]}'] if option.get('look') else [])]
        if option.get('look'):
            continue
        lines += [f'  Theme: {option["theme"]["name"]} — {option["theme"]["summary"]}',
                  f'  Header: {option["header"]["name"]} — {option["header"]["summary"]}',
                  f'  Hero: {option["hero"]["name"]} — {option["hero"]["summary"]}']
        if option['forms']:
            lines.append('  Section forms: ' + ', '.join(f'{name} {variant}' for name, variant in option['forms'].items()))
        lines.append(f'  Layout signature: {option["signature"]}')
        for label, pieces in option['differs_from'].items():
            lines.append(f'  Differs from {label} in: {", ".join(pieces) or "nothing"}')
    for note in result['notes']:
        lines += ['', f'Note: {note}']
    if any(option.get('look') for option in result['options']):
        lines += ['', "A look replaces the home page's <main> with sample text to be turned into the business's own; it "
                  'keeps the front matter and the JSON-LD. Use --pieces for three options built from pieces.']
    lines += ['', 'Show the options (with --preview: intake/previews/index.html) and let the owner choose one, or mix '
              'pieces ("the header of A with the hero of C"). Then run the chosen option\'s commands (--format json '
              'lists them) after writing the hero text.']
    return '\n'.join(lines)


# --------------------------------------------------------------------------- previews

PREVIEW_CSS = '''/* ---- Preview only: never part of a site ---- */
.preview-note { padding: 10px 16px; color: var(--accent-text); background: var(--accent); font: 600 .875rem/1.4 var(--font-text); text-align: center; }
.preview-pending { color: var(--text-muted); font-style: italic; }
'''


def _esc(value):
    return html.escape(str(value), quote=True)


# The words the preview itself writes, in the site's language when it is one of these (else English). The sections'
# sample copy comes from the catalogue, in the languages of resources/design/samples/.
PREVIEW_WORDS = {
    'en': {
        'note': 'Preview of option {label}: the form counts, not the words. The text is sample or pending.',
        'eyebrow': 'Pending: the activity and the place',
        'lead': 'Pending: one sentence, in the owner\'s words, on what {name} offers and to whom.',
        'pending': 'Pending',
        'menu': 'Menu',
        'roles': {'A': 'safest', 'B': 'most different', 'C': 'in between'},
        'option': 'Option {label}: {role}',
        'pieces': '{theme} theme · {header} header · {hero} hero',
        'look': '{look} look · {edition} edition · {form} form',
        'nav': ('Home', 'Contact'),
        'look_roles': {'A': 'the design of the trade', 'B': 'the same trade, composed another way', 'C': 'built from pieces'},
        'photo': 'Sample photograph',
        'write': 'this section is written with the owner.',
        'open': 'Open option {label} on its own',
        'frame': 'Option {label} at desktop width',
        'title': '{name}: visual options',
        'heading': '{name}: three ways the site could look',
        'intro': 'Blueprint {blueprint}. Sample and pending text only: choose the form, not the words.',
        'actions': {'contact': 'Get in touch', 'quote': 'Request a quote', 'booking': 'Book now', 'visit': 'Visit us',
                    'call': 'Call us', 'order': 'Order now', 'purchase-inquiry': 'Ask about it',
                    'register': 'Register', 'demo': 'Book a demo', 'view-work': 'See the work'},
    },
    'es': {
        'note': 'Vista previa de la opción {label}: cuenta la forma, no las palabras. El texto es de muestra o está pendiente.',
        'eyebrow': 'Pendiente: la actividad y el lugar',
        'lead': 'Pendiente: una frase, con las palabras del dueño, sobre qué ofrece {name} y a quién.',
        'pending': 'Pendiente',
        'menu': 'Menú',
        'roles': {'A': 'la más segura', 'B': 'la más distinta', 'C': 'entre las dos'},
        'option': 'Opción {label}: {role}',
        'pieces': 'tema {theme} · cabecera {header} · hero {hero}',
        'look': 'diseño {look} · edición {edition} · forma {form}',
        'nav': ('Inicio', 'Contacto'),
        'look_roles': {'A': 'el diseño del oficio', 'B': 'el mismo oficio, compuesto de otra manera', 'C': 'montada con piezas'},
        'photo': 'Foto de muestra',
        'write': 'esta sección se escribe con el dueño.',
        'open': 'Abrir la opción {label} sola',
        'frame': 'Opción {label} a ancho de escritorio',
        'title': '{name}: opciones visuales',
        'heading': '{name}: tres formas de ver la web',
        'intro': 'Blueprint {blueprint}. El texto es de muestra o está pendiente: elige la forma, no las palabras.',
        'actions': {'contact': 'Contactar', 'quote': 'Pedir presupuesto', 'booking': 'Reservar', 'visit': 'Ven a vernos',
                    'call': 'Llamar', 'order': 'Pedir ahora', 'purchase-inquiry': 'Preguntar', 'register': 'Inscribirse',
                    'demo': 'Pedir una demo', 'view-work': 'Ver trabajos'},
    },
}


def _preview_words(language):
    return PREVIEW_WORDS.get((language or 'en').split('-')[0].lower(), PREVIEW_WORDS['en'])


def _preview_page(option, result, name, language):
    """The HTML of one option's preview: the real header, hero and section markup with sample or pending text."""
    plan = result['plan']
    kept = [s for s in plan['sections'] if s['status'] != 'omitted']
    words = _preview_words(language)
    # The real menu holds pages, never sections of the home page: the preview shows the two every site has.
    home, contact = words['nav']
    english = words is PREVIEW_WORDS['en']
    nav_html = (f'<li><a class="nav-link active" href="#hero" aria-current="page">{_esc(home)}</a></li>\n'
                f'<li><a class="nav-link" href="#conversion">{_esc(contact)}</a></li>')
    # A short sample of the action, never the blueprint's label, which is a note for the author.
    action = words['actions'].get(plan['primary_action']['kind'], words['actions']['contact'])
    hero_text = (f'<p class="eyebrow preview-pending">{_esc(words["eyebrow"])}</p>\n'
                 f'<h1>{_esc(name)}</h1>\n'
                 f'<p class="lead preview-pending">{_esc(words["lead"].format(name=name))}</p>\n'
                 f'<div class="actions"><a class="button primary" href="#conversion">{_esc(action)}</a></div>')
    template = design.localize_sample(design.read_hero(option['hero']['name'])[0], language) if not option.get('look') else ''
    section = f'<section class="hero inner-hero page-width" id="hero">\n{hero_text}\n</section>'
    hero_html = '' if option.get('look') else design.hero_html(section, option['hero']['name'], template, '', '  ')[0]
    body = [hero_html]
    for item in kept:
        if item['kind'] == 'composition':
            markup, _ = design.read_composition(item['composition'])
            variant = option['forms'].get(item['composition'])
            if variant:
                opening = re.match(r'<section\b[^>]*>', markup)
                markup = design._with_variant_class(opening.group(0), item['composition'], variant) + markup[opening.end():]
            body.append(design.localize_sample(markup, language))
        elif item['kind'] == 'custom':
            body.append(f'<section class="section page-width" id="{_esc(item["id"])}" aria-labelledby="{_esc(item["id"])}-title">\n'
                        f'  <h2 id="{_esc(item["id"])}-title">{_esc(design.sample_words(language).get(item.get("label"), item.get("label") or item["id"]))}</h2>\n'
                        f'  <p class="lead preview-pending">{_esc(words["pending"])}: {_esc(item["purpose"] if english else words["write"])}</p>\n</section>')
        elif item['kind'] == 'conversion':
            body.append(f'<section class="section page-width" id="conversion" aria-labelledby="conversion-title">\n'
                        f'  <div class="dark-band">\n    <h2 id="conversion-title">{_esc(action)}</h2>\n'
                        f'    <p class="lead preview-pending">{_esc(words["pending"])}: {_esc(item["purpose"] if english else words["write"])}</p>\n'
                        f'    <div class="actions"><a class="button primary" href="#hero">{_esc(action)}</a></div>\n'
                        f'  </div>\n</section>')
    main = '\n'.join(body)
    if option.get('look'):
        look = option['look']
        rendered = looks.render(look['name'], language, look['material'], look['art'], notices=False,
                                form=look['form'])
        main = re.sub(r'^<main\b[^>]*>|</main>$', '', rendered).strip()
    main_tag = looks.main_tag(look['name'], look['form'], name=name) if option.get('look') else '<main id="main">'
    main = re.sub(r'src="/images/[^"]+"', 'src="../assets/photo.svg"', main)
    main = re.sub(r'href="/[^"#]*"', 'href="#hero"', main)
    main = main.replace('{{site_name}}', _esc(name))
    main = re.sub(r'\{\{[a-z_]+\}\}', words['pending'].lower(), main)     # build markers resolve only in a real build
    return f'''<!doctype html>
<html lang="{_esc(language if words is not PREVIEW_WORDS['en'] else 'en')}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{_esc(words["option"].format(label=option["label"], role=_role(option, words)))} · {_esc(name)}</title>
<link rel="stylesheet" href="site.css">
</head>
<body>
<p class="preview-note">{_esc(words["note"].format(label=option["label"]))}</p>
<header class="site-header">
<div class="page-width">
  <a class="brand" href="#hero"><img class="brand-logo" src="logo.svg" alt="{_esc(name)}" width="230" height="54"></a>
  <input type="checkbox" id="nav-toggle" class="nav-toggle" aria-label="{_esc(words["menu"])}">
  <label for="nav-toggle" class="nav-toggle-label"><span aria-hidden="true"></span></label>
  <nav class="site-nav" aria-label="Main"><ul class="nav-list">
{nav_html}
  </ul></nav>
</div>
</header>
{main_tag}
{main}
</main>
</body>
</html>
'''


def _role(option, words):
    return words['look_roles' if option['role'] in {role for _, role, _ in LOOK_ROLES} else 'roles'].get(
        option['label'], option['role'])


def _preview_photo(words):
    """A neutral stand-in photograph: it must look like nobody's picture, and never like another site's."""
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 800" preserveAspectRatio="xMidYMid slice">'
            '<rect width="1200" height="800" fill="#B9BDBC"/><circle cx="850" cy="250" r="90" fill="#D5D8D7"/>'
            '<path d="M0 640L330 330l240 230 150-130 480 370H0z" fill="#8E9493"/><path d="M0 800V690l330-150 870 260z" '
            'fill="#767D7C"/><text x="600" y="742" text-anchor="middle" font-family="system-ui, sans-serif" '
            f'font-size="34" fill="#FFFFFF">{_esc(words["photo"])}</text></svg>\n')


def _preview_css(option, base_css, result):
    css = base_css
    if option.get('look'):
        css = looks.look_css(css, option['look']['name'], option['look']['edition'],
                             form=option['look']['form'])
        report = accessibility.audit_stylesheet(css, source=f'option {option["label"]}')
        if not report.passed:
            raise design.Problem(accessibility.format_failures(report, source=f'option {option["label"]}'))
        return css.rstrip('\n') + '\n\n' + PREVIEW_CSS
    decls, rules, _ = design.read_theme(option['theme']['name'])
    css = design.themed_css(css, option['theme']['name'], decls, rules)
    css = design.header_css(css, option['header']['name'], design.read_header(option['header']['name'])[0])
    css = design.hero_layout_css(css, {option['hero']['name']} - {layouts.DEFAULT_HERO})
    for section in result['plan']['sections']:
        if section['kind'] == 'composition' and section['status'] != 'omitted':
            slug = section['composition']
            variant = option['forms'].get(slug)
            css = design.composition_css(css, slug, design.read_composition(slug)[1], {variant} - {None})
    report = accessibility.audit_stylesheet(css, source=f'option {option["label"]}')
    if not report.passed:
        raise design.Problem(accessibility.format_failures(report, source=f'option {option["label"]}'))
    return css.rstrip('\n') + '\n\n' + PREVIEW_CSS


def _index_page(result, name, language='en'):
    words = _preview_words(language)
    lang = 'es' if words is PREVIEW_WORDS['es'] else 'en'
    cards = []
    for option in result['options']:
        label = option['label'].lower()
        role = _role(option, words)
        look = option.get('look')
        pieces = (words['look'].format(look=look['name'], edition=look['edition'], form=look['form']) if look else
                  words['pieces'].format(theme=option['theme']['name'], header=option['header']['name'],
                                         hero=option['hero']['name']))
        cards.append(f'''<section class="option" aria-labelledby="option-{label}">
<h2 id="option-{label}">{_esc(words["option"].format(label=option["label"], role=role))}</h2>
<p>{_esc(pieces)}</p>
<p><code>{_esc(option["signature"])}</code></p>
<p><a href="{label}/index.html">{_esc(words["open"].format(label=option["label"]))}</a></p>
<div class="frame"><iframe src="{label}/index.html" title="{_esc(words["frame"].format(label=option["label"]))}" tabindex="-1"></iframe></div>
</section>''')
    return f'''<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{_esc(words["title"].format(name=name))}</title>
<style>
body {{ margin: 0; padding: 24px; color: #1b1b1b; background: #f4f4f2; font: 16px/1.5 system-ui, sans-serif; }}
h1 {{ margin: 0 0 4px; font-size: 1.5rem; }}
.grid {{ display: flex; flex-wrap: wrap; gap: 24px; margin-top: 24px; }}
.option {{ box-sizing: border-box; width: 418px; max-width: 100%; padding: 16px; background: #fff; border: 1px solid #c9c9c4; border-radius: 8px; }}
.option h2 {{ margin: 0 0 4px; font-size: 1.125rem; }}
.option p {{ margin: 0 0 8px; }}
a {{ color: #0b4f9c; }}
.frame {{ width: 384px; max-width: 100%; height: 640px; overflow: hidden; border: 1px solid #c9c9c4; border-radius: 4px; background: #fff; }}
.frame iframe {{ width: 1280px; height: 2134px; border: 0; transform: scale(.3); transform-origin: 0 0; }}
</style>
</head>
<body>
<h1>{_esc(words["heading"].format(name=name))}</h1>
<p>{_esc(words["intro"].format(blueprint=result["blueprint"]))}</p>
<div class="grid">
{chr(10).join(cards)}
</div>
</body>
</html>
'''


def write_previews(root, result, name=None, out=None):
    """Write one static preview per option and an index that shows them side by side. Returns the index path.

    The previews go to `intake/previews/` (git-ignored) unless `out` names another folder inside `intake/`.
    They use the project's own stylesheet with each option's pieces applied, the catalogue markup and a
    provisional wordmark: no script, no external resource, readable from the file system."""
    root = Path(root).resolve()
    config_path = root / 'src' / 'data' / 'site.json'
    config = json.loads(config_path.read_text(encoding='utf-8')) if config_path.is_file() else {}
    name = ' '.join(str(name or config.get('site_name') or 'Your site').split())
    language = config.get('language') or 'en'
    target = (root / (out or PREVIEW_DIR)).resolve()
    intake = (root / 'intake').resolve()
    if not target.is_relative_to(intake):
        raise design.Problem('previews are written only inside intake/ (git-ignored, never built)')
    base_css = (root / 'src' / 'css' / 'site.css').read_text(encoding='utf-8')
    pages = {}
    for option in result['options']:
        label = option['label'].lower()
        css = _preview_css(option, base_css, result)
        tokens = design._root_tokens(css)
        logo = design.provisional_logo(name, tokens['--text'], tokens['--accent'], tokens['--font-display'])
        pages[label] = {'index.html': _preview_page(option, result, name, language), 'site.css': css,
                        'logo.svg': logo}
    if target.exists():
        shutil.rmtree(target)
    (target / 'assets').mkdir(parents=True)
    (target / 'assets' / 'photo.svg').write_text(_preview_photo(_preview_words(language)), encoding='utf-8')
    for label, files in pages.items():
        (target / label).mkdir()
        for filename, content in files.items():
            (target / label / filename).write_text(content, encoding='utf-8')
    index = target / 'index.html'
    index.write_text(_index_page(result, name, language), encoding='utf-8')
    return index
