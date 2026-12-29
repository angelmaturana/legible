#!/usr/bin/env python3
import copy
import difflib
import html
import json
import os
import posixpath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote, unquote, urljoin, urlsplit

sys.dont_write_bytecode = True  # importing check_site must not leave legible/__pycache__/

from common import (BuildError, env_enabled, fail, get_git_commit_message, get_git_info, load_site_config, read_text,
                    resolve_site_url, tolerant_console, write_text)
import check_site
import compact_images
import accessibility
import images as image_optimizer
from minify import minify_css, minify_html
import business
from reporting import KO, OK, Report, REPORT_BANNER, WARN


# --------------------------------------------------------------------------- 1. configuration: languages, interface texts and the Site object

TEXT_STATIC_SUFFIXES = {'.txt', '.xml', '.json', '.html', '.css', '.js', '.webmanifest'}

# language -> (html lang, og:locale, inLanguage); add a row here and an entry in UI below to support another language.
LANGUAGES = {'en': ('en', 'en_US', 'en-US'), 'es': ('es', 'es_ES', 'es-ES')}

# Interface texts: the fixed words of the layout, the partials and the breadcrumb of the pages, in each
# language. Each key is published as the marker `{{ui_<key>}}` (plain text, escaped where it is used). A site
# rewords any of them with `ui` in src/data/site.json: {"ui": {"skip_to_content": "..."}}. The text of the PAGES is
# content, not interface: it is translated by editing the pages.
UI = {
    'en': {
        'skip_to_content': 'Skip to content',
        'open_menu': 'Open menu',
        'main_navigation': 'Main navigation',
        'home': 'Home',
        'home_aria': 'home',
        'breadcrumb_label': 'Breadcrumb',
        'footer_based_in': 'is based in',
        'footer_site': 'Site',
        'footer_legal': 'Legal',
        'rights_reserved': 'All rights reserved.',
        'whatsapp_open': 'Open WhatsApp chat',
        'whatsapp_contact': 'Contact us on WhatsApp',
        'contact_empty': 'Contact details are not available yet.',
        'not_found_title': 'Page not found',
        'not_found_heading': 'This page could not be found.',
        'not_found_lead': 'The address does not match any page currently published on this website.',
        'not_found_next': 'Where to go next',
        'not_found_home': 'Return to the home page',
        'closed': 'Closed',
        'llms_contact': 'Contact and location',
        'llms_address': 'Address',
        'llms_area': 'Area',
        'llms_hours': 'Opening hours',
        'llms_phone': 'Phone',
        'llms_email': 'Email',
        'llms_pages': 'Pages',
        'llms_files': 'Generated technical files',
        'llms_no_pages': 'No indexable pages yet: every page carries `noindex`.',
    },
    'es': {
        'skip_to_content': 'Saltar al contenido',
        'open_menu': 'Abrir menú',
        'main_navigation': 'Navegación principal',
        'home': 'Inicio',
        'home_aria': 'inicio',
        'breadcrumb_label': 'Ruta de navegación',
        'footer_based_in': 'tiene su sede en',
        'footer_site': 'Sitio',
        'footer_legal': 'Legal',
        'rights_reserved': 'Todos los derechos reservados.',
        'whatsapp_open': 'Abrir el chat de WhatsApp',
        'whatsapp_contact': 'Escríbenos por WhatsApp',
        'contact_empty': 'Los datos de contacto aún no están disponibles.',
        'not_found_title': 'Página no encontrada',
        'not_found_heading': 'No hemos encontrado esta página.',
        'not_found_lead': 'La dirección no corresponde a ninguna página publicada en esta web.',
        'not_found_next': 'Por dónde seguir',
        'not_found_home': 'Volver a la página de inicio',
        'closed': 'Cerrado',
        'llms_contact': 'Contacto y ubicación',
        'llms_address': 'Dirección',
        'llms_area': 'Zona',
        'llms_hours': 'Horario',
        'llms_phone': 'Teléfono',
        'llms_email': 'Correo',
        'llms_pages': 'Páginas',
        'llms_files': 'Archivos técnicos generados',
        'llms_no_pages': 'Todavía no hay páginas indexables: todas llevan `noindex`.',
    },
}


def resolve_ui(language, config):
    """The interface texts of `language` with the `ui` object of site.json applied on top.

    `ui` is `{key: text}`. Everything is validated and reported at once, so a typo cannot silently leave the
    default text published: the key must exist in UI, the text must be a non-empty string and cannot contain
    `{{` (a text is never expanded twice). A `ui` that is absent or null changes nothing."""
    texts = dict(UI[language])
    overrides = config.get('ui')
    if overrides is None:
        return texts
    where = 'src/data/site.json › ui'
    if not isinstance(overrides, dict):
        raise BuildError(f'{where} must be an object {{"key": "text"}} (found {type(overrides).__name__})')
    problems = []
    for key, value in overrides.items():
        if key not in texts:
            near = difflib.get_close_matches(str(key), list(texts), n=1)
            hint = f' (did you mean "{near[0]}"?)' if near else ''
            problems.append(f'"{key}": no such key{hint}; the valid keys are: {", ".join(texts)}')
        elif not isinstance(value, str) or not value.strip():
            problems.append(f'"{key}": must be a non-empty text')
        elif '{{' in value:
            problems.append(f'"{key}": contains "{{{{"; write the text itself, not a marker')
        else:
            texts[key] = value
    if problems:
        raise BuildError(f'{where} has {len(problems)} problem{"" if len(problems) == 1 else "s"}:\n  - '
                         + '\n  - '.join(problems))
    return texts


@dataclass
class Site:
    """Everything the build reads about a project, loaded once by load_site(); nothing here is global."""
    root: Path
    config: dict
    site_url: str
    language: str
    lang: str
    og_locale: str
    in_language: str
    ui: dict
    entity: list
    business: dict
    nav_markers: dict = field(default_factory=dict)
    project_mode: str = 'production'


@dataclass
class BuildDiagnostics:
    """Structured outcome of a build for pipeline orchestrators.

    ``build()`` keeps its historical boolean return and terminal report. Callers that need to
    aggregate results should pass this object and consume these fields instead of parsing the
    human-readable report. Finding rows retain the stable ``(file, message)`` shape used elsewhere.
    """
    success: bool | None = None
    errors: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[tuple[str, str]] = field(default_factory=list)
    generated: int = 0
    total_bytes: int = 0
    output_dir: str = ''
    minify: bool | None = None
    image_report: image_optimizer.ImageReport | None = None
    sizes: dict[str, tuple[int, int]] = field(default_factory=dict)

    def reset(self, output_dir, minify):
        self.success = None
        self.errors.clear()
        self.warnings.clear()
        self.generated = 0
        self.total_bytes = 0
        self.output_dir = str(output_dir)
        self.minify = minify
        self.image_report = None
        self.sizes = {}


def load_site(root, site_url_override=None):
    """Read `<root>/src/data/` and return the Site. Nothing is read or validated on import: every problem
    (site.json, SITE_URL, language, ui, entity.json) is a BuildError raised here, in that order."""
    root = Path(root)
    config = load_site_config(root)
    site_url = resolve_site_url(config, site_url_override)
    language = str(config.get('language', 'en')).strip()
    if language not in LANGUAGES:
        raise BuildError(f'unsupported language {language!r} in src/data/site.json; '
                         f'supported: {", ".join(sorted(LANGUAGES))}')
    lang, og_locale, in_language = LANGUAGES[language]
    ui = resolve_ui(language, config)
    try:
        entity = json.loads(read_text(root / 'src' / 'data' / 'entity.json'))
    except (OSError, ValueError) as exc:
        raise BuildError(f'could not read src/data/entity.json: {exc}') from exc
    if not isinstance(entity, list):
        raise BuildError('src/data/entity.json must contain a JSON list [...]')
    return Site(root=root, config=config, site_url=site_url, language=language, lang=lang, og_locale=og_locale,
                in_language=in_language, ui=ui, entity=entity, business=_main_node(entity),
                nav_markers=render_nav_markers(config, ui), project_mode=config.get('project_mode', 'production'))


def _main_node(entity):
    """The main entity node of entity.json: the one whose @id ends in /#business, whatever its @type
    (an Organization, a Restaurant, a Person...). With none, the build stops and names the @id."""
    for n in entity:
        if isinstance(n, dict) and str(n.get('@id', '')).endswith('/#business'):
            return n
    raise BuildError('src/data/entity.json: no main node. Add a node with "@id": "{{site_url}}/#business" '
                     '(its "@type" can be any Schema.org type): the business facts are read from it.')


# --------------------------------------------------------------------------- 2. markers: one table of {{markers}}, replaced in one pass

_MARKER = re.compile(r'\{\{[A-Za-z0-9_]+\}\}')


def _apply_markers(text, table):
    """Replace every known `{{marker}}` of `text` in ONE pass: a value is never expanded again.
    A marker the table does not know stays as it is; check_unrendered reports it."""
    return _MARKER.sub(lambda m: table.get(m.group(0), m.group(0)), text)


def _replace_placeholders_in_json(obj, replacements, structured=None):
    """Recursively replace {{placeholder}} in string values of a JSON object. A string that is exactly one
    structured marker (`{{postal_address}}`, `{{opening_hours_spec}}`) becomes its whole value: an object or a
    list, or None (dropped later) when the site has no such data."""
    if isinstance(obj, dict):
        return {k: _replace_placeholders_in_json(v, replacements, structured) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_replace_placeholders_in_json(item, replacements, structured) for item in obj]
    if isinstance(obj, str) and structured and obj.strip() in structured:
        return copy.deepcopy(structured[obj.strip()])
    if isinstance(obj, str):
        return _apply_markers(obj, replacements)
    return obj

def _json_str(value):
    """Value ready to go INSIDE a JSON string (quotes, backslashes and newlines escaped)."""
    return json.dumps(str(value), ensure_ascii=False)[1:-1]

def _prune_empty(obj):
    """What would be published empty is dropped, bottom-up: blank strings, empty lists and objects, and an object
    left with only its `@type` (e.g. an address whose every field is blank). Returns None when nothing is left."""
    if isinstance(obj, dict):
        pruned = {k: v for k, v in ((k, _prune_empty(v)) for k, v in obj.items()) if v is not None}
        return pruned if set(pruned) - {'@type'} else None
    if isinstance(obj, list):
        return [v for v in map(_prune_empty, obj) if v is not None] or None
    if isinstance(obj, str):
        return obj if obj.strip() else None
    return obj

_LDJSON_BLOCK = re.compile(r'(<script type="application/ld\+json">)(.*?)(</script>)', re.DOTALL)

def replace_placeholders_in_content(content, html_replacements, json_replacements):
    """Replace markers in the HTML with HTML-escaped values and, inside JSON-LD blocks,
    with JSON-escaped values: a `"` or `&` in the business name breaks neither the JSON nor the attributes."""
    def apply(text, table):
        return _apply_markers(text, table)
    parts, pos = [], 0
    for m in _LDJSON_BLOCK.finditer(content):
        parts.append(apply(content[pos:m.start()], html_replacements))
        parts.append(m.group(1) + apply(m.group(2), json_replacements) + m.group(3))
        pos = m.end()
    parts.append(apply(content[pos:], html_replacements))
    return ''.join(parts)


# Names the engine uses for its own markers: a text key of site.json cannot take one of them, nor start
# with `ui_` (the prefix of the interface texts).
RESERVED_MARKERS = frozenset((
    'lang og_locale in_language location whatsapp_link whatsapp_base phone_digits year og_image_width og_image_height '
    'logo_header_width logo_header_height logo_footer_width logo_footer_height '
    'address llms_details postal_address opening_hours_spec '
    'page_title page_description page_url page_updated '
    'nav footer_nav legal_nav legal_footer_nav contact_methods footer_contact whatsapp_float llms_pages '
    'title description robots canonical og_url jsonld header content footer').split())


def _phone_display(config, phone_digits):
    """The phone as visitors read it: `phone_display` when site.json gives it, otherwise `+` and the digits.

    `phone_display` is only a way of writing the same number: its digits must be those of `phone_e164`, or their
    national ending (at least six digits), so the text can never show a number other than the one `tel:` calls."""
    display = str(config.get('phone_display') or '').strip()
    if not display:
        return '+' + phone_digits if phone_digits else ''
    if not phone_digits:
        raise BuildError('src/data/site.json: "phone_display" is set but "phone_e164" is empty. Write the number in '
                         '"phone_e164" (E.164, e.g. +34600111222) or remove "phone_display".')
    shown = re.sub(r'\D', '', display)
    if not (shown == phone_digits or (len(shown) >= 6 and phone_digits.endswith(shown))):
        raise BuildError(f'src/data/site.json: "phone_display" ({display!r}) is not the number of "phone_e164" '
                         f'(+{phone_digits}). Write the same number, with or without the country code.')
    return display


def _site_values(site):
    """The values derived from site.json that the pages receive.

    Returns a namespace with `derived`, the table of derived markers, and `og_problem`, the warning about the
    og:image file (or None)."""
    config = site.config
    site_name = str(config.get('site_name', ''))
    contact_email = str(config.get('contact_email') or '').strip()  # optional: absent, null or empty = no email
    phone_value = str(config.get('phone_e164') or '').strip()
    whatsapp_value = str(config.get('whatsapp_e164') or '').strip()
    whatsapp_message = str(config.get('whatsapp_message', ''))
    if phone_value.startswith('https://'):
        raise BuildError('src/data/site.json: "phone_e164" is a link. Since 2.0.0 the phone and WhatsApp are separate: '
                         'move the WhatsApp link to "whatsapp_e164" and keep "phone_e164" for a number that takes calls, '
                         'or leave it empty.')
    phone_digits = re.sub(r'\D', '', phone_value)
    phone_display = _phone_display(config, phone_digits)
    whatsapp_link = whatsapp_value if whatsapp_value.startswith('https://') else ''
    whatsapp_base = whatsapp_link  # link without text: pages with their own message append "?text=…"
    if whatsapp_value and not whatsapp_link:
        whatsapp_digits = re.sub(r'\D', '', whatsapp_value)
        if whatsapp_digits:
            whatsapp_base = 'https://wa.me/' + whatsapp_digits
            whatsapp_link = whatsapp_base
            if whatsapp_message:
                whatsapp_link += '?text=' + quote(whatsapp_message, safe='')
    city = str(config.get('city', '')).strip()
    region = str(config.get('region', '')).strip()
    location = ', '.join(part for part in (city, region) if part)  # only the parts that exist
    periods = business.read_opening_hours(config)
    show_closed = business.read_show_closed(config)
    og_width, og_height, og_problem = read_jpeg_size(site.root / 'src' / 'static' / 'images' / 'og-image.jpg')
    logo_w, logo_h, logo_problem = read_svg_ratio(site.root / 'src' / 'static' / 'images' / 'logo.svg')
    derived = {
        '{{site_name}}': site_name,
        '{{site_url}}': site.site_url,
        '{{lang}}': site.lang,
        '{{og_locale}}': site.og_locale,
        '{{in_language}}': site.in_language,
        '{{contact_email}}': contact_email,
        '{{whatsapp_link}}': whatsapp_link,
        '{{whatsapp_base}}': whatsapp_base,
        '{{phone_e164}}': phone_value,
        '{{phone_digits}}': phone_digits,
        '{{phone_display}}': phone_display,
        '{{city}}': city,
        '{{region}}': region,
        '{{location}}': location,
        '{{street_address}}': str(config.get('street_address') or '').strip(),
        '{{postal_code}}': str(config.get('postal_code') or '').strip(),
        '{{address}}': business.address_line(config),
        '{{llms_details}}': business.llms_details(config, periods, '+' + phone_digits if phone_digits else '',
                                                  whatsapp_link, contact_email, site.ui, site.lang, show_closed),
        '{{og_image_width}}': str(og_width or ''),
        '{{og_image_height}}': str(og_height or ''),
        **logo_sizes(logo_w, logo_h),
    }
    # Whole JSON-LD values (an object, a list) for entity.json, and generated HTML for the pages.
    structured = {'{{postal_address}}': business.postal_address(config),
                  '{{opening_hours_spec}}': business.opening_hours_spec(periods)}
    generated_html = {'{{opening_hours}}': business.opening_hours_html(periods, site.lang, show_closed,
                                                                             site.ui['closed'])}
    if not isinstance(config.get('opening_week'), str):  # a site that already had a text with this name keeps it
        generated_html['{{opening_week}}'] = business.opening_week_html(periods, site.lang, site.ui['closed'])
    return SimpleNamespace(derived=derived, og_problem=og_problem, logo_problem=logo_problem,
                           structured=structured, generated_html=generated_html)


def _site_text_markers(config):
    """Every text (string) of site.json is a marker, `{{key}}`; lists and objects (nav, ...) are not.
    A text with `{{` inside, or a key the engine reserves, stops the build and names the key."""
    markers = {}
    for key, value in config.items():
        if not isinstance(value, str):
            continue
        if key in RESERVED_MARKERS or key.startswith('ui_'):
            raise BuildError(f'src/data/site.json: the key "{key}" is reserved (the engine uses it as a marker, or it '
                             f'starts with "ui_"). Rename it.')
        if '{{' in value:
            raise BuildError(f'src/data/site.json: the value of "{key}" contains "{{{{". Values are plain text and '
                             f'are never expanded twice: write the text itself, not another marker.')
        markers['{{' + key + '}}'] = value
    return markers


def _marker_tables(site, derived, generated_html=None):
    """Build the marker table. Returns `(replacements, html_replacements)`: the first has the plain
    values (the texts of site.json under the derived values, which win), the second the same values escaped
    for HTML, plus the generated HTML (menus), which is already escaped."""
    ui_markers = {'{{ui_' + key + '}}': text for key, text in site.ui.items()}
    replacements = {**_site_text_markers(site.config), **ui_markers, **derived}
    html_replacements = {k: html.escape(str(v), quote=True) for k, v in replacements.items()}
    html_replacements.update(site.nav_markers)
    html_replacements.update(render_contact_markers(
        derived['{{contact_email}}'], derived['{{phone_digits}}'], derived['{{whatsapp_link}}'], site.ui,
        derived['{{phone_display}}'], derived.get('{{address}}', '')))
    html_replacements.update(generated_html or {})
    return replacements, html_replacements


def _shared_parts(layout, header, footer, entity, replacements, html_replacements, structured=None):
    """Resolve the markers in the layout, the partials and the entity nodes, and fill the year marker. Returns `(layout, header, footer, entity_nodes)`."""
    layout = replace_placeholders_in_content(layout, html_replacements, replacements)
    header = replace_placeholders_in_content(header, html_replacements, replacements)
    footer = replace_placeholders_in_content(footer, html_replacements, replacements)
    entity_nodes = [_replace_placeholders_in_json(node, replacements, structured) for node in entity]
    footer = footer.replace('{{year}}', str(datetime.now().year))
    return layout, header, footer, entity_nodes


# --------------------------------------------------------------------------- 3. navigation from site.json

class _NavChecker:
    """Validates the entries of one menu. One method per family of checks, run in this order: object, label and
    url, url shape, repeated url, action, children (which recurse one level)."""

    def __init__(self, allow_children, allow_action):
        self.allow_children = allow_children
        self.allow_action = allow_action
        self.seen = {}

    def check(self, entry, where, level):
        self._check_object(entry, where)
        self._check_texts(entry, where)
        self._check_url(entry['url'], where)
        self._check_action(entry, where, level)
        self._check_children(entry, where, level)

    @staticmethod
    def _check_object(entry, where):
        if not isinstance(entry, dict):
            raise BuildError(f'{where} must be an object {{"label": "...", "url": "/page/"}}')

    @staticmethod
    def _check_texts(entry, where):
        for field_name in ('label', 'url'):
            value = entry.get(field_name)
            if not isinstance(value, str) or not value.strip():
                raise BuildError(f'{where}: missing "{field_name}" (a non-empty text)')

    def _check_url(self, url, where):
        if not (url.startswith('/') and url.endswith('/')) or url.startswith('//') or ' ' in url:
            raise BuildError(f'{where}: url {url!r} must be an internal address that starts and ends with "/" '
                             '(for example "/contact/")')
        if url in self.seen:
            raise BuildError(f'{where}: url {url!r} is repeated (already used by {self.seen[url]})')
        self.seen[url] = where

    def _check_action(self, entry, where, level):
        if 'action' not in entry:
            return
        if not self.allow_action or level > 0:
            raise BuildError(f'{where}: "action" is only allowed on a top-level entry of nav')
        if not isinstance(entry['action'], bool):
            raise BuildError(f'{where}: "action" must be true or false (found {entry["action"]!r})')

    def _check_children(self, entry, where, level):
        if 'children' not in entry:
            return
        if not self.allow_children or level > 0:
            raise BuildError(f'{where}: "children" is only allowed in one level of nav (no submenus inside a submenu)')
        if not isinstance(entry['children'], list):
            raise BuildError(f'{where}: "children" must be a list')
        for j, child in enumerate(entry['children']):
            self.check(child, f'{where} › children[{j}]', level + 1)


def _nav_items(config, key, allow_children, allow_action):
    """Validate `config[key]` (a list of {label, url[, action][, children]}) and return it. Every problem is a
    BuildError that names the entry, e.g. `src/data/site.json › nav[1] › children[0]: ...`."""
    items = config.get(key, [])
    if items is None:
        items = []
    if not isinstance(items, list):
        raise BuildError(f'src/data/site.json › {key} must be a list (found {type(items).__name__})')
    checker = _NavChecker(allow_children, allow_action)
    for i, entry in enumerate(items):
        checker.check(entry, f'src/data/site.json › {key}[{i}]', 0)
    return items


def _link(entry, cls=''):
    attrs = (f' class="{cls}"' if cls else '') + f' href="{html.escape(entry["url"], quote=True)}"'
    return f'<a{attrs}>{html.escape(entry["label"].strip(), quote=False)}</a>'


def render_nav_markers(config, ui=None):
    """Validate `nav` and `legal_nav` of site.json and return the HTML of the markers `{{nav}}` (the whole <ul> of
    the main menu: the <nav aria-label> stays in the partial), `{{footer_nav}}` (the same pages, submenus
    flattened), `{{legal_nav}}` and the optional complete `{{legal_footer_nav}}` block."""
    nav = _nav_items(config, 'nav', allow_children=True, allow_action=True)
    legal = _nav_items(config, 'legal_nav', allow_children=False, allow_action=False)

    # Menu classes (styled in site.css, section 4): one literal per class, so the stylesheet test can see them.
    link, sublink, action = "nav-link", "nav-sublink", "nav-action"
    lines = ['<ul class="nav-list">']
    for entry in nav:
        children = entry.get('children') or []
        if children:
            lines.append(f'<li class="has-sub">{_link(entry, link)}<ul class="nav-sub">'
                         + ''.join(f'<li>{_link(c, f"{link} {sublink}")}</li>' for c in children) + '</ul></li>')
        else:
            lines.append(f'<li>{_link(entry, f"{link} {action}" if entry.get("action") else link)}</li>')
    lines.append('</ul>')
    flat = [e for entry in nav for e in [entry] + (entry.get('children') or [])]
    return {
        '{{nav}}': '\n'.join(lines),
        '{{footer_nav}}': '<ul>' + ''.join(f'<li>{_link(e)}</li>' for e in flat) + '</ul>',
        '{{legal_nav}}': '<ul>' + ''.join(f'<li>{_link(e)}</li>' for e in legal) + '</ul>',
        '{{legal_footer_nav}}': (
            f'<nav class="footer-nav" aria-label="{html.escape(str((ui or {}).get("footer_legal", "Legal")), quote=True)}">'
            f'<p class="footer-nav-title">{html.escape(str((ui or {}).get("footer_legal", "Legal")))}</p>'
            + '<ul>' + ''.join(f'<li>{_link(e)}</li>' for e in legal) + '</ul></nav>'
            if legal else ''
        ),
    }


# --------------------------------------------------------------------------- 4. contact channels and og:image size

_ICON_ATTRS = ('viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
               'stroke-linejoin="round" aria-hidden="true" focusable="false"')
_ICONS = {
    'email': '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
    'phone': '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>',
    'whatsapp': '<path d="M21 11.5a8.4 8.4 0 0 1-12.4 7.4L3 21l2.1-5.4A8.4 8.4 0 1 1 21 11.5z"/>',
    'place': '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
}
_WHATSAPP_FLOAT_ICON = ('<svg viewBox="0 0 24 24" width="30" height="30" aria-hidden="true" focusable="false">'
                        '<path fill="currentColor" d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413Z"/></svg>')


def render_contact_markers(email, phone_digits, whatsapp_link, ui, phone_display='', address=''):
    """The HTML of `{{contact_methods}}` (a list of buttons, one per channel that exists, or the `contact_empty` text),
    `{{footer_contact}}` (the footer's address block, empty when there is no channel) and `{{whatsapp_float}}`
    (the floating button, only with WhatsApp). A channel that is not configured is not written at all, so no
    link is ever empty. The phone (`tel:`) and WhatsApp are separate channels, each from its own key; the phone's
    text is `phone_display` when there is one."""
    # (icon, href, text for the page buttons, text for the footer, opens in a new tab)
    channels = []
    if email:
        channels.append(('email', 'mailto:' + email, email, email, False))
    if phone_digits:
        shown = phone_display or '+' + phone_digits
        channels.append(('phone', 'tel:+' + phone_digits, shown, shown, False))
    if whatsapp_link:
        channels.append(('whatsapp', whatsapp_link, ui['whatsapp_open'], ui['whatsapp_contact'], True))

    def attrs(href, new_tab):
        return f'href="{html.escape(href, quote=True)}"' + (' target="_blank" rel="noopener noreferrer"' if new_tab else '')

    def icon(kind, css):
        return f'<svg class="{css}" width="20" height="20" {_ICON_ATTRS}>{_ICONS[kind]}</svg>'

    if channels:
        items = ''.join(
            f'<li><a class="button primary" {attrs(href, new_tab)}>{icon(kind, "btn-icon")}{html.escape(page_text)}</a></li>'
            for kind, href, page_text, _footer_text, new_tab in channels)
        methods = f'<ul class="actions contact-methods">{items}</ul>'
        links = ''.join(
            f'<a {attrs(href, new_tab)} class="footer-contact-item">{icon(kind, "footer-icon")}'
            f'<span>{html.escape(footer_text)}</span></a>'
            for kind, href, _page_text, footer_text, new_tab in channels)
    else:
        methods = f'<p>{html.escape(ui["contact_empty"])}</p>'
        links = ''
    if address:  # a place, not a link: first, before the channels
        links = (f'<span class="footer-contact-item">{icon("place", "footer-icon")}'
                 f'<span>{html.escape(address)}</span></span>') + links
    footer = f'<address class="footer-contact">{links}</address>' if links else ''
    float_button = ''
    if whatsapp_link:
        float_button = (f'<a {attrs(whatsapp_link, True)} class="whatsapp-float" '
                        f'aria-label="{html.escape(ui["whatsapp_open"], quote=True)}">{_WHATSAPP_FLOAT_ICON}</a>')
    return {'{{contact_methods}}': methods, '{{footer_contact}}': footer, '{{whatsapp_float}}': float_button}


_JPEG_SOF_MARKERS = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})


def _jpeg_next_segment(data, pos):
    """`(marker, payload_start, length)` of the segment at `pos`, or None at the end of the headers or on damage.
    A standalone marker (no payload) has length 0."""
    if data[pos] != 0xFF:
        return None
    while pos < len(data) and data[pos] == 0xFF:
        pos += 1
    if pos >= len(data) or data[pos] in (0xD9, 0xDA):
        return None
    marker = data[pos]
    pos += 1
    if marker == 0x01 or 0xD0 <= marker <= 0xD7:
        return marker, pos, 0
    if pos + 2 > len(data):
        return None
    length = struct.unpack_from('>H', data, pos)[0]
    if length < 2 or pos + length > len(data):
        return None
    return marker, pos, length


def _jpeg_sof_size(data):
    """`(width, height)` from the first Start Of Frame marker after SOI, or None."""
    pos = 2
    try:
        while pos < len(data):
            segment = _jpeg_next_segment(data, pos)
            if segment is None:
                return None
            marker, pos, length = segment
            if marker in _JPEG_SOF_MARKERS:
                if length < 8:
                    return None
                height, width = struct.unpack_from('>HH', data, pos + 3)
                return (width, height) if width and height else None
            pos += length
    except (IndexError, struct.error):
        return None
    return None


# The box each logo is drawn in, in CSS pixels (width, height). The logo keeps its own proportion and fills the
# box in one direction: a wide logo takes the full width, a square or tall one the full height.
LOGO_BOXES = {'header': (295, 72), 'footer': (240, 57)}
_SVG_ROOT = re.compile(r'<svg\b[^>]*>', re.IGNORECASE | re.DOTALL)
_SVG_NUMBER = r'\s*([0-9]*\.?[0-9]+)\s*'


def read_svg_ratio(path):
    """The proportion (width, height) of an SVG, from its viewBox or, without one, from numeric width/height.

    Returns `(width, height, problem)`; on a missing, unreadable or unsized file width and height are None and
    `problem` explains it (the build then keeps the box size, which may stretch the logo)."""
    try:
        text = Path(path).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return None, None, 'the logo could not be read; its size in the header and footer is a guess'
    root = _SVG_ROOT.search(text)
    if not root:
        return None, None, 'the logo is not an SVG; its size in the header and footer is a guess'
    tag = root.group(0)
    box = re.search(r'viewBox\s*=\s*["\']\s*[-0-9.]+[\s,]+[-0-9.]+[\s,]+([0-9]*\.?[0-9]+)[\s,]+([0-9]*\.?[0-9]+)\s*["\']', tag)
    if box:
        width, height = float(box.group(1)), float(box.group(2))
    else:
        w = re.search(r'\swidth\s*=\s*["\']' + _SVG_NUMBER + r'(?:px)?["\']', tag)
        h = re.search(r'\sheight\s*=\s*["\']' + _SVG_NUMBER + r'(?:px)?["\']', tag)
        if not (w and h):
            return None, None, ('the logo has no viewBox (nor a width and height in pixels), so its proportion is '
                                'unknown: add a viewBox to the <svg> element')
        width, height = float(w.group(1)), float(h.group(1))
    if width <= 0 or height <= 0:
        return None, None, 'the logo viewBox has no area; add a valid viewBox to the <svg> element'
    return width, height, None


def logo_sizes(width, height):
    """The `width`/`height` attributes of each logo `<img>`: the logo's proportion fitted inside its box."""
    sizes = {}
    for part, (box_w, box_h) in LOGO_BOXES.items():
        if not width or not height:
            w, h = box_w, box_h
        else:
            scale = min(box_w / width, box_h / height)
            w, h = max(1, round(width * scale)), max(1, round(height * scale))
        sizes[f'{{{{logo_{part}_width}}}}'] = str(w)
        sizes[f'{{{{logo_{part}_height}}}}'] = str(h)
    return sizes


def read_jpeg_size(path):
    """Read JPEG dimensions from a Start Of Frame marker using only marker parsing.

    The function does not decode pixels. It skips length-delimited markers and stops at the first valid SOF;
    malformed, truncated or non-JPEG files return a useful warning instead of guessed dimensions.
    """
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None, None, 'the image does not exist: add a JPEG of 1200×630 px'
    if not data.startswith(b'\xff\xd8'):
        return None, None, ('the image is not a JPEG (og:image:type is image/jpeg), so its size cannot be published: '
                            'save it as a JPEG of 1200×630 px')
    size = _jpeg_sof_size(data)
    if size:
        return size[0], size[1], None
    return None, None, 'the JPEG dimensions could not be read: use a valid JPEG of 1200×630 px'


# --------------------------------------------------------------------------- 5. page composition and writing

def menu_hrefs(header_html):
    """Internal links of the main <nav> (any level), read from the partial."""
    nav = re.search(r'<nav\b.*?</nav>', header_html, flags=re.DOTALL)
    return re.findall(r'<a\b[^>]*\bhref="(/[^"]*)"', nav.group(0)) if nav else []

def parse_front_matter(text):
    if not text.startswith('---'):
        return {}, text
    m = re.match(r'^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*\r?\n(.*)$', text, re.DOTALL)
    if not m:
        return {}, text
    block, content = m.group(1), m.group(2)
    data = {}
    for line in block.splitlines():
        if ':' not in line:
            continue
        key, val = line.split(':', 1)
        data[key.strip()] = val.strip()
    return data, content

def url_from_rel(site_url, rel):
    if rel == '/':
        return site_url + '/'
    return site_url + rel

def compute_active(rel, front, hrefs):
    if 'active' in front:
        return front['active'], ''
    if rel in hrefs:
        return rel, 'page'
    # Page without its own menu entry: highlight the deepest ancestor
    parents = [h for h in hrefs if h != '/' and rel.startswith(h)]
    if parents:
        return max(parents, key=len), 'true'
    return '', ''

def apply_active(header_html, active_href, aria_value):
    if not active_href:
        return header_html
    marked = []  # only the first matching link is marked (the menu may repeat an href)
    def repl(m):
        attrs = m.group(1)
        hm = re.search(r'\bhref="([^"]*)"', attrs)
        if not hm or hm.group(1) != active_href or marked:
            return m.group(0)
        marked.append(True)
        cm = re.search(r'\bclass="([^"]*)"', attrs)
        if cm:
            if 'active' not in cm.group(1).split():
                attrs = attrs.replace(cm.group(0), f'class="{(cm.group(1) + " active").strip()}"', 1)
        else:
            attrs += ' class="active"'
        if 'aria-current=' not in attrs:
            attrs += f' aria-current="{aria_value}"'
        return f'<a{attrs}>'
    # Main <nav> links only (the class may come before or after the href)
    def nav_repl(nm):
        return re.sub(r'<a((?:\s+[a-zA-Z-]+="[^"]*")+)>', repl, nm.group(0))
    return re.sub(r'<nav\b.*?</nav>', nav_repl, header_html, flags=re.DOTALL)

def render_canonical(site_url, rel, canonical_mode):
    if canonical_mode == 'none':
        return ''
    return f'<link rel="canonical" href="{url_from_rel(site_url, rel)}">'

def render_og_url(site_url, rel, canonical_mode):
    if canonical_mode == 'none':
        return ''
    return f'<meta property="og:url" content="{url_from_rel(site_url, rel)}">'

def render_jsonld(page_json, entity_nodes, page_rel):
    if page_json is None:
        return ''
    graph = []
    seen = set()
    page_json = _prune_empty(page_json) or {}
    entity_nodes = [n for n in map(_prune_empty, entity_nodes) if n is not None]
    for node in entity_nodes:
        nid = node.get('@id')
        if nid:
            seen.add(nid)
        graph.append(node)
    page_graph = page_json.get('@graph', [])
    if not page_graph and page_json.get('@type'):
        page_graph = [page_json]
    for node in page_graph:
        nid = node.get('@id')
        if nid in seen:
            raise BuildError(f'page {page_rel}: duplicate JSON-LD @id "{nid}": it is already defined in '
                             f'src/data/entity.json. Rename the @id of this page node.')
        graph.append(node)
    out = {'@context': 'https://schema.org', '@graph': graph}
    # `<` is escaped as \u003c (the same JSON value): a value holding "</script>" must not close the block.
    data = json.dumps(out, ensure_ascii=False, indent=4).replace('<', '\\u003c')
    return '<script type="application/ld+json">\n' + data + '\n</script>'

def check_unrendered(html_text, path):
    m = re.search(r'\{\{([^}]+)\}\}', html_text)
    if m:
        raise BuildError(f'marker {m.group(0)} (first found on page {path}) has no value. '
                 f'Add "{m.group(1)}" to src/data/site.json or write it directly in the page. '
                 f'If it is a derived marker (see "Markers" in DOCUMENTATION.md), fix its source in '
                 f'src/data/entity.json or src/data/site.json instead.')

def compose_page(front, content, layout_text, header_text, footer_text, entity_nodes, page_rel, site_url,
                 jsonld_replacements, default_robots):
    """Compose one page: its front matter, content and JSON-LD inside the layout. The layout, the partials and the
    content arrive with the site's markers already resolved; here the page's own markers are filled, in ONE pass
    over the layout (a value is never expanded again), and any marker left over is a build error."""
    title_raw = _apply_markers(front.get('title', ''), jsonld_replacements)
    description_raw = _apply_markers(front.get('description', ''), jsonld_replacements)
    robots = front.get('robots', default_robots)
    canonical_mode = front.get('canonical', 'auto')
    header_text = apply_active(header_text, *compute_active(page_rel, front, menu_hrefs(header_text)))
    # {{page_url}} and {{page_updated}}: the page's own URL and `updated` date, so a page never types them.
    page_values = {'{{page_title}}': title_raw, '{{page_description}}': description_raw,
                   '{{page_url}}': url_from_rel(site_url, page_rel)}
    updated = front.get('updated', '').strip()
    if updated:
        page_values['{{page_updated}}'] = updated
    elif '{{page_updated}}' in content:
        raise BuildError(f'page {page_rel}: uses {{{{page_updated}}}} but its front matter has no "updated: YYYY-MM-DD". '
                         f'Add the date to the front matter.')
    page_json = None
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', content, re.DOTALL)
    if m:
        json_table = {k: _json_str(v) for k, v in {**jsonld_replacements, **page_values}.items()}
        try:
            page_json = json.loads(_apply_markers(m.group(1).strip(), json_table))
        except ValueError as e:
            raise BuildError(f'page {page_rel}: the JSON-LD block is not valid JSON ({e}). '
                             f'Fix the block in the page, or the value a marker inserts into it.') from e
        content = (content[:m.start()] + content[m.end():]).strip()
    content = _apply_markers(content, {k: html.escape(v, quote=True) for k, v in page_values.items()})
    table = {
        '{{title}}': html.escape(title_raw, quote=True), '{{description}}': html.escape(description_raw, quote=True),
        '{{robots}}': html.escape(robots, quote=True),
        '{{canonical}}': render_canonical(site_url, page_rel, canonical_mode),
        '{{og_url}}': render_og_url(site_url, page_rel, canonical_mode),
        '{{jsonld}}': render_jsonld(page_json, entity_nodes, page_rel),
        '{{header}}': header_text, '{{content}}': content, '{{footer}}': footer_text,
    }
    page = _apply_markers(layout_text, table)
    check_unrendered(page, page_rel)
    return page


class _PageWriter:
    """Compose, minify and write one page, and keep the running totals the report needs.

    `shared` holds the arguments every page passes to compose_page (layout, header, footer, entity nodes and
    the resolved values), so a page only adds its own front matter, content and URL."""

    def __init__(self, out, minify, shared, html_replacements, json_replacements):
        self.out = out
        self.minify = minify
        self.shared = shared
        self.html_replacements = html_replacements
        self.json_replacements = json_replacements
        self.generated = 0
        self.html_before = 0
        self.html_after = 0
        self.pages_data = []

    def emit(self, out_path, page_rel, front, content):
        # A page that prints the contact email while there is none would publish an empty sentence ("write to ."):
        # that is an error. No general "empty marker" rule: `{{location}}`, for one, may be empty on purpose.
        if '{{contact_email}}' in content and not self.html_replacements.get('{{contact_email}}'):
            raise BuildError(f'page {page_rel}: uses {{{{contact_email}}}} but "contact_email" in src/data/site.json is empty. '
                             f'Write the email in site.json, or take the marker out of the page.')
        for marker, source in (('{{address}}', '"street_address"'), ('{{opening_hours}}', '"opening_hours"'),
                               ('{{opening_week}}', '"opening_hours"')):
            if marker in content and not self.html_replacements.get(marker):
                raise BuildError(f'page {page_rel}: uses {marker} but {source} in src/data/site.json is empty. '
                                 f'Write it in site.json, or take the marker out of the page.')
        # Global markers: HTML body as HTML, JSON-LD with JSON escaping
        content = replace_placeholders_in_content(content, self.html_replacements, self.json_replacements)
        composed = compose_page(front, content, page_rel=page_rel, **self.shared)
        self.html_before += len(composed.encode('utf-8'))
        if self.minify:
            composed = minify_html(composed)
        self.html_after += len(composed.encode('utf-8'))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_text(out_path, composed)
        self.generated += 1
        self.pages_data.append((page_rel, front, str(out_path)))


def _page_route(page_path, pages_dir):
    """Return the public route represented by one page source file."""
    rel_parts = list(Path(page_path).relative_to(pages_dir).parts)
    if rel_parts == ['404.html']:
        return '/404.html'
    if rel_parts[-1] == 'index.html':
        rel_parts.pop()  # only the final file name: a folder such as "my-index.html-x" stays intact
    route = '/' + '/'.join(rel_parts)
    return route if route == '/' else route + '/'


def _front_publish(front, page_path):
    """Read the optional `publish` front-matter switch. Unset means published for backwards compatibility."""
    if 'publish' not in front:
        return True
    raw = str(front['publish']).strip().lower()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ('"', "'"):
        raw = raw[1:-1].strip().lower()
    if raw not in ('true', 'false'):
        raise BuildError(f'{page_path}: "publish" must be true or false (found {front["publish"]!r}).')
    publish = raw == 'true'
    route = _page_route(page_path, _pages_root(page_path))
    if not publish and route in ('/', '/404.html'):
        raise BuildError(f'{page_path}: the {route} page cannot be excluded from publication.')
    return publish


def _pages_root(page_path):
    """Find the src/pages root for a path ending in its page file."""
    parts = list(Path(page_path).parents)
    for parent in parts:
        if parent.name == 'pages':
            return parent
    raise BuildError(f'{page_path}: page is not inside src/pages/.')


def _discover_pages(root):
    """Read all page sources once and return published pages plus their private/reference routes."""
    root = Path(root)
    src_dir = root / 'src'
    pages_dir = src_dir / 'pages'
    if src_dir.is_symlink() or pages_dir.is_symlink():
        raise BuildError('src/ and src/pages/ must be real directories; symbolic links are not allowed.')
    discovered, routes = [], {}
    # Check every path component, not only *.html files: pathlib does not recurse into symlinked
    # directories by default, so searching only for HTML files would silently miss those links.
    for source_path in pages_dir.rglob('*'):
        if source_path.is_symlink():
            raise BuildError(f'{source_path.relative_to(root)}: symbolic links are not allowed inside src/pages/.')
    for page_path in sorted(pages_dir.rglob('*.html')):
        front, content = parse_front_matter(read_text(page_path))
        page_rel = _page_route(page_path, pages_dir)
        publish = _front_publish(front, page_path)
        if page_rel in routes:
            raise BuildError(f'src/pages contains two files for the same route {page_rel}: '
                             f'{routes[page_rel]} and {page_path.relative_to(root)}.')
        routes[page_rel] = page_path
        discovered.append((page_path, page_rel, front, content, publish))
    return discovered


class _PublishedReferenceParser(HTMLParser):
    """Collect navigational/canonical URLs and the JSON-LD blocks from one generated HTML page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls = []
        self.jsonld = []
        self._in_jsonld = False
        self._jsonld_parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('a', 'link') and attrs.get('href'):
            self.urls.append(attrs['href'])
        if tag == 'meta' and (attrs.get('property') == 'og:url' or attrs.get('name') == 'twitter:url'):
            if attrs.get('content'):
                self.urls.append(attrs['content'])
        if tag == 'script' and attrs.get('type', '').lower() == 'application/ld+json':
            self._in_jsonld = True
            self._jsonld_parts = []

    def handle_data(self, data):
        if self._in_jsonld:
            self._jsonld_parts.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self._in_jsonld:
            self.jsonld.append(''.join(self._jsonld_parts))
            self._jsonld_parts = []
            self._in_jsonld = False


def _same_site_route(value, site_url, page_rel='/'):
    """Extract a normalized route from absolute, root-relative or page-relative URLs."""
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    base = urlsplit(site_url)
    if not value.startswith('/') and not urlsplit(value).scheme and not urlsplit(value).netloc:
        page_url = site_url.rstrip('/') + (page_rel if page_rel.startswith('/') else '/' + page_rel)
        value = urljoin(page_url, value)
    path = _same_site_path(urlsplit(value), base)
    if path is None:
        return None
    return _normal_route(path)


def _same_site_path(parts, base):
    """The raw path of a split URL that points at this site, or None for another site or scheme."""
    if parts.netloc:
        # Protocol-relative links to this site are internal too; they must not bypass the exclusion check.
        if parts.netloc.lower() != base.netloc.lower() or (parts.scheme and parts.scheme.lower() not in ('http', 'https')):
            return None
        return parts.path or '/'
    if parts.scheme or not parts.path.startswith('/'):
        return None
    return parts.path


def _normal_route(path):
    """Decode and normalise a site path into the route of its page."""
    path = posixpath.normpath(unquote(path))
    if not path.startswith('/'):
        path = '/' + path
    # A direct index.html URL maps to the same route as its directory index page.
    if path == '/index.html':
        path = '/'
    elif path.endswith('/index.html'):
        path = path[:-len('index.html')]
    if path != '/' and not path.endswith('/') and not Path(path).suffix:
        path += '/'
    return path or '/'


def _jsonld_page_urls(value, key=None):
    """Yield URL-valued JSON-LD strings that can identify pages or breadcrumb entries."""
    if isinstance(value, dict):
        for name, child in value.items():
            if name in ('url', '@id', 'item', 'mainEntityOfPage', 'contentUrl', 'sameAs'):
                yield from _jsonld_page_urls(child, name)
            elif isinstance(child, (dict, list)):
                yield from _jsonld_page_urls(child, name)
    elif isinstance(value, list):
        for child in value:
            yield from _jsonld_page_urls(child, key)
    elif isinstance(value, str) and key in ('url', '@id', 'item', 'mainEntityOfPage', 'contentUrl', 'sameAs'):
        yield value


def _excluded_reference_errors(pages_data, excluded_routes, site_url):
    """A published page must never link to an excluded page or retain a structured-data reference to it."""
    if not excluded_routes:
        return []
    errors, seen = [], set()
    for page_rel, _front, out_path in pages_data:
        parser = _PublishedReferenceParser()
        parser.feed(read_text(out_path))
        references = list(parser.urls)
        for block in parser.jsonld:
            try:
                references.extend(_jsonld_page_urls(json.loads(block)))
            except ValueError:
                # The normal page composer/validator reports malformed JSON-LD; this check only handles valid data.
                continue
        for reference in references:
            route = _same_site_route(reference, site_url, page_rel)
            if route in excluded_routes:
                finding = (page_rel, route)
                if finding not in seen:
                    seen.add(finding)
                    errors.append((page_rel, f'published content references excluded page {route}; remove or update '
                                             'the internal link, canonical/social URL or JSON-LD reference'))
    return errors


def _write_pages(writer, errors, root, discovered=None):
    """Write only pages with `publish: true` (or no publish switch); retain excluded sources in src/."""
    discovered = discovered if discovered is not None else _discover_pages(root)
    excluded_routes = set()
    for page_path, page_rel, front, content, publish in discovered:
        if not publish:
            excluded_routes.add(page_rel)
            continue
        if 'title' not in front or 'description' not in front:
            errors.append((str(page_path.relative_to(root)), 'missing title or description'))
            continue
        pages_dir = Path(root) / 'src' / 'pages'
        writer.emit(writer.out / page_path.relative_to(pages_dir), page_rel, front, content)
    return excluded_routes


# --------------------------------------------------------------------------- 6. sitemap, robots.txt and llms.txt

def iso_date(value):
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def page_date_modified(out_path, front):
    """lastmod of a page: dateModified from the compiled JSON-LD (the most recent of its nodes) or `updated`."""
    text = read_text(out_path)
    dates = []
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', text, re.DOTALL):
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        for node in data.get('@graph') or [data]:
            if isinstance(node, dict) and iso_date(node.get('dateModified')):
                dates.append(node['dateModified'])
    if dates:
        return max(dates)
    if iso_date(front.get('updated')):
        return front['updated']
    return None

def build_sitemap(pages_data, out, site_url):
    """Write out/sitemap.xml with the indexable pages (not 404, not noindex): the home page first, then the rest
    sorted by URL. The order of the menu does not matter here (it only rules llms.txt)."""
    entries = {}
    for rel, front, out_path in pages_data:
        robots = re.search(r'<meta name="robots" content="([^"]*)"', read_text(out_path))
        if rel == '/404.html' or (robots and 'noindex' in robots.group(1).lower()):
            continue
        lm = page_date_modified(out_path, front)
        if lm is None and front.get('updated'):
            raise BuildError(f'page {rel}: "updated: {front["updated"]}" is not a valid date. Write it as YYYY-MM-DD.')
        if lm is None:
            raise BuildError(f'page {rel}: no dateModified in the JSON-LD and no "updated" in the front matter. '
                             f'Add "updated: YYYY-MM-DD" to the front matter.')
        upd = front.get('updated')
        if upd and upd != lm:
            raise BuildError(f'page {rel}: front matter "updated: {upd}" differs from the JSON-LD dateModified ({lm}). '
                             f'Use the same date in both, or write {{{{page_updated}}}} in the JSON-LD.')
        entries[rel] = lm
    order = sorted(entries, key=lambda rel: (rel != '/', rel))
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for rel in order:
        lines += ['    <url>', f'        <loc>{site_url}{rel}</loc>', f'        <lastmod>{entries[rel]}</lastmod>', '    </url>']
    lines.append('</urlset>')
    write_text(Path(out) / 'sitemap.xml', '\n'.join(lines) + '\n')
    return order

def _page_summary(rel, html_text):
    """Title and description of a built page, read from its `<title>` and `<meta name="description">` (markers already
    resolved), as one line of plain text each. Brackets become parentheses so they cannot break a Markdown link."""
    found = []
    for pattern, what in ((r'<title>(.*?)</title>', '<title>'), (r'<meta name="description" content="([^"]*)"', 'meta description')):
        m = re.search(pattern, html_text, re.S)
        text = ' '.join(html.unescape(m.group(1)).split()) if m else ''
        if not text:
            raise BuildError(f'page {rel}: no {what}. llms.txt lists every indexable page with its title and '
                             f'description: add "title" and "description" to its front matter.')
        found.append(text.translate(str.maketrans('[]', '()')))
    return tuple(found)


def render_llms_pages(pages, nav_urls, site_url, no_pages=UI['en']['llms_no_pages']):
    """The `{{llms_pages}}` list of llms.txt: `- [Title](URL): description`, the pages that are in the menu first (in
    the order of `nav`) and then the rest by URL. `pages` maps the route of each indexable page to its
    `(title, description)`; a menu address with no indexable page is skipped. With no indexable page (a starter
    preview, where every page carries noindex) it says so, instead of leaving an empty section."""
    if not pages:
        return f'_{no_pages}_'
    first = [url for url in dict.fromkeys(nav_urls) if url in pages]
    rest = sorted((url for url in pages if url not in first), key=lambda url: (url != '/', url))
    return '\n'.join(f'- [{pages[url][0]}]({site_url}{url}): {pages[url][1]}' for url in first + rest)


def render_llms(text, replacements=None):
    if replacements:
        text = _apply_markers(text, replacements)
        text = re.sub(r'\n{3,}', '\n\n', text)  # an empty generated section leaves no gap
    m = re.search(r'\{\{[^}]+\}\}', text)
    if m:
        raise BuildError(f'marker {m.group(0)} in src/static/llms.txt has no value. Add "{m.group(0)[2:-2]}" to '
                         f'src/data/site.json or remove it from the file.')
    return text


def _write_site_files(out, pages_data, replacements, site):
    """Write sitemap.xml and resolve the markers of robots.txt and llms.txt."""
    indexable = build_sitemap(pages_data, out, site.site_url)
    paths = {rel: out_path for rel, _front, out_path in pages_data}
    nav = site.config.get('nav') or []
    nav_urls = [e['url'] for entry in nav for e in [entry] + (entry.get('children') or [])]
    replacements = {**replacements, '{{llms_pages}}': render_llms_pages(
        {rel: _page_summary(rel, read_text(paths[rel])) for rel in indexable}, nav_urls, site.site_url,
        site.ui['llms_no_pages'])}
    robots_path = out / 'robots.txt'
    if robots_path.exists():
        write_text(robots_path, _apply_markers(read_text(robots_path), replacements))
    llms_path = out / 'llms.txt'
    if llms_path.exists():
        write_text(llms_path, render_llms(read_text(llms_path), replacements))


# --------------------------------------------------------------------------- 7. report and output folder


def _format_savings_percent(saved, before):
    """Format savings without rounding a non-zero change to a misleading 0.0%."""
    if not before or saved == 0:
        return '0%'
    percentage = saved / before * 100
    if 0 < percentage < 0.05:
        return '<0.1%'
    if -0.05 < percentage < 0:
        return '>-0.1%'
    return f'{percentage:.1f}%'


def content_sizes(html_before, html_after, css_before, css_after, image_report=None):
    """`{kind: (bytes before, bytes after)}` of what the build makes smaller. Images only if there are any."""
    sizes = {'HTML': (html_before, html_after), 'CSS': (css_before, css_after)}
    if image_report is not None and image_report.files:
        sizes['Images'] = (image_report.before, image_report.after)
    return sizes


def image_counts(image_report):
    """What the image optimiser did, as plain data; empty when the site has no image it can optimise."""
    if image_report is None or not image_report.files:
        return {}
    return {'files': image_report.files, 'optimized': image_report.optimized, 'unchanged': image_report.unchanged,
            'skipped': [{'file': item.path, 'message': item.detail} for item in image_report.results
                        if item.status == 'skipped']}


def _size_bar(before, after, width=20):
    """`[#######...]`: the `#` are what is left of the original size, the dots what was saved."""
    left = min(width, round(width * after / before)) if before else width
    return f"[{'#' * left}{'.' * (width - left)}]"


def report_sizes(report, sizes, minify, images):
    """The section that says how much minifying and optimising saved."""
    report.section('OPTIMISED CONTENT SIZE (BYTES)')
    total = tuple(sum(values) for values in zip(*sizes.values(), strict=True))
    report.table(('Content', '# left   . saved', 'Before', 'After', 'Saved', '%'),
                 [(name, _size_bar(before, after), f'{before:,}', f'{after:,}', f'{before - after:,}',
                   _format_savings_percent(before - after, before))
                  for name, (before, after) in (*sizes.items(), ('Total', total))])
    if not minify:
        report.row('Minification', 'off, HTML and CSS were not minified in this build')
    if images:
        report.row('Image files', f"{images['optimized']} of {images['files']} made smaller without losing quality, "
                                  f"{images['unchanged']} already optimal, {len(images['skipped'])} skipped.")
        report.rows('Skipped images', (f"{item['file']}: {item['message']}" for item in images['skipped']), WARN)


def _directory_size(directory):
    """Return the bytes of every regular, non-symlink file in the published output tree."""
    directory = Path(directory)
    return sum(path.stat().st_size for path in directory.rglob('*')
               if path.is_file() and not path.is_symlink())


def print_report(banner, success, errors, warnings, generated, total_bytes, out, minify,
                 git_branch, git_commit, build_time,
                 total_html_before, total_html_after, css_size_before, css_size_after, strict=False,
                 git_commit_message='unknown', image_report=None, stream=None):
    report = Report(stream=stream)
    report.title(banner)
    report.section('BUILD REPORT')
    report.row('Status', 'SUCCESS' if success else 'FAILED', OK if success else KO)
    report.row('Branch', git_branch)
    report.row('Commit', git_commit)
    report.row('Commit message', git_commit_message or 'unknown')
    report.row('Build time', build_time)
    report.row('Pages generated', str(generated))
    report.row('Total size', f'{total_bytes:,} bytes')
    report.row('Output folder', str(out))
    report.row('Minified', 'yes' if minify else 'no')
    if success:
        report_sizes(report, content_sizes(total_html_before, total_html_after, css_size_before, css_size_after,
                                           image_report), minify, image_counts(image_report))
    report.findings(errors, warnings, strict)
    report.result('BUILD SUCCESS' + (f', {len(warnings)} warning(s)' if warnings else ', no warnings') if success
                  else 'BUILD FAILED, fix the errors above', KO if not success else WARN if warnings else OK)

_OUTPUT_ROOTS = frozenset({'dist', '.dev-dist'})


def _abort_output(message):
    raise BuildError(f'{message} Use dist/, .dev-dist/, a new dedicated folder, or an external output folder.',
                     label='BUILD ABORTED')


def _relative_or_none(path, root):
    try:
        return path.relative_to(root)
    except ValueError:
        return None


def _refuse_existing_project_content(out, relative, root):
    """Outside dist/ and .dev-dist/, no component of the output path may already exist in the project."""
    if relative.parts[0] in _OUTPUT_ROOTS:
        return
    current = root
    for part in relative.parts:
        current = current / part
        if current.exists() or current.is_symlink():
            _abort_output(f'the output folder {out} overlaps existing project content ({current}).')


def _check_lexical_output(lexical_out, relative, root):
    """Checks on the path as the caller wrote it, before any symlink is resolved."""
    if not relative.parts:
        _abort_output(f'the output folder {lexical_out} is the project root and would be emptied.')
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            _abort_output(f'the output path {lexical_out} traverses a symbolic link ({current}).')
    _refuse_existing_project_content(lexical_out, relative, root)


def check_out_dir(out, root):
    """Refuse output paths that could erase project files or follow a destination symlink.

    ``dist/`` and ``.dev-dist/`` are the only existing directories inside a project root that the
    build may replace. A new, not-yet-existing dedicated folder (for example ``release-preview/``)
    is also allowed. Existing documentation, tests, configuration, source and metadata directories
    are never treated as disposable build output.
    """
    root = Path(root).resolve()
    lexical_out = Path(os.path.abspath(os.fspath(Path(out).expanduser())))

    # Inspect the caller's path before resolving it: resolve() alone would hide a symlink at the
    # destination and could make the build empty the directory to which that link points.
    lexical_relative = _relative_or_none(lexical_out, root)
    if lexical_relative is not None:
        _check_lexical_output(lexical_out, lexical_relative, root)

    resolved_out = lexical_out.resolve()
    if resolved_out == root or resolved_out in root.parents:
        _abort_output(f'the output folder {resolved_out} is the project root or one of its parent folders.')

    # A symlinked parent can make an apparently external path resolve back into the project.
    resolved_relative = _relative_or_none(resolved_out, root)
    if resolved_relative is not None:
        if not resolved_relative.parts:
            _abort_output(f'the output folder {resolved_out} is the project root and would be emptied.')
        _refuse_existing_project_content(resolved_out, resolved_relative, root)

    if resolved_out.exists() and not resolved_out.is_dir():
        _abort_output(f'the output path {resolved_out} exists and is not a directory.')


def _read_required(root, rel_path):
    """Read a required project file or raise a clean BuildError."""
    try:
        return read_text(Path(root) / rel_path)
    except OSError as exc:
        raise BuildError(f'could not read {rel_path}: {exc}') from exc


def _static_symlink_error(path, root):
    return BuildError(f'src/static contains a symbolic link ({path.relative_to(root)}); '
                      'copy the asset into src/static/ instead of linking outside the project')


def _check_static_tree(root, static_src):
    """Validate the complete static tree before clearing the previous build. A bad symlink must never turn a
    valid dist/ into a partial output just because it was discovered halfway through copying."""
    if static_src.is_symlink():
        raise BuildError('src/static/ must be a real directory; symbolic links are not allowed.')
    if static_src.exists():
        for source_path in static_src.rglob('*'):
            if source_path.is_symlink():
                raise _static_symlink_error(source_path, root)


def _empty_output(out):
    if out.exists():
        for p in out.iterdir():
            # Unlink symlinks themselves; never treat a symlink to a directory as a directory to clear.
            if p.is_symlink() or not p.is_dir():
                p.unlink()
            else:
                shutil.rmtree(p)
    out.mkdir(parents=True, exist_ok=True)


def _publish_output(stage, out):
    """Replace the content of the output folder with the finished site in `stage`. The folder itself stays."""
    _empty_output(out)
    for path in stage.iterdir():
        shutil.move(path, out / path.name)


def _copy_static_file(p, target, image_report, relative, compacted=frozenset()):
    target.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix.lower() in TEXT_STATIC_SUFFIXES:
        write_text(target, read_text(p))  # text files leave with LF even if the source has CRLF
    elif p.suffix.lower() == '.png' and compact_images.digest(p.read_bytes()) in compacted:
        data = p.read_bytes()  # compact_images.py already left it in its smallest form
        target.write_bytes(data)
        image_report.add(image_optimizer.ImageResult(relative.as_posix(), 'png', len(data), len(data), 'unchanged',
                                                     'already-recorded'))
    elif p.suffix.lower() in image_optimizer.IMAGE_SUFFIXES:
        image_optimizer.optimize_static_file(p, target, image_report, relative.as_posix())
    else:
        target.write_bytes(p.read_bytes())


def _write_css(root, out, minify):
    css_dst = out / 'css' / 'site.css'
    css_dst.parent.mkdir(parents=True, exist_ok=True)
    css_text = _read_required(root, 'src/css/site.css')
    css_size_before = len(css_text.encode('utf-8'))
    if minify:
        css_text = minify_css(css_text)
    css_size_after = len(css_text.encode('utf-8'))
    write_text(css_dst, css_text)
    return css_size_before, css_size_after


def _prepare_output(root, out, minify):
    """Copy src/static/ (optimising PNG/JPEG/WebP/SVG) into the empty folder `out` and write CSS.

    Source assets are read-only: only files in the destination tree are optimised. Returns CSS sizes and the
    image optimisation report.
    """
    static_src = root / 'src' / 'static'
    _check_static_tree(root, static_src)
    image_report = image_optimizer.ImageReport()
    compacted = compact_images.load_record(root)
    for p in static_src.rglob('*'):
        if p.is_symlink():
            raise _static_symlink_error(p, root)
        if p.is_file():
            relative = p.relative_to(static_src)
            _copy_static_file(p, out / relative, image_report, relative, compacted)
    css_size_before, css_size_after = _write_css(root, out, minify)
    return css_size_before, css_size_after, image_report


# --------------------------------------------------------------------------- 8. build() and the command line

def _final_checks(out, no_validate, site, errors, warnings):
    """Add the validator's findings to `errors` and `warnings`."""
    if not no_validate:
        val_errors, val_warnings = check_site.run_checks(
            out, site.site_url, site.config.get('min_words_by_path'))
        errors.extend(val_errors)
        warnings.extend(val_warnings)


AFTER_BUILD = 'tools/after_build.py'


def run_site_step(root, stage, site_url, minify):
    """Run the site's own last step, if it has one, on the finished files in `stage`, before they are published and
    validated. It is another process that receives a folder: it shares files with the engine, never code. When it
    fails the build fails, and the published folder stays as it was."""
    script = Path(root).resolve() / AFTER_BUILD
    if not script.is_file():
        return
    # Without bytecode files the development server, which watches tools/, does not see a change in every build.
    env = {**os.environ, 'LEGIBLE_SITE_URL': site_url, 'LEGIBLE_MINIFY': 'true' if minify else 'false',
           'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8'}
    done = subprocess.run([sys.executable, str(script), str(Path(stage).resolve())], cwd=root, env=env,
                          capture_output=True, text=True, encoding='utf-8', errors='replace')
    if done.returncode:
        raise BuildError(f'{AFTER_BUILD} failed (exit code {done.returncode}): '
                         f'{(done.stderr or done.stdout).strip() or "it printed no message"}')


def build(root, out_dir=None, minify=None, no_validate=False, strict=False, site_url_override=None,
          diagnostics=None):
    """Build the project in `root` into `out_dir` (default `<root>/dist`). Returns True when it succeeded.

    The validator runs on the result unless `no_validate`; with `strict` a warning (the build's or the
    validator's) fails the build, like `check_site.py --strict`. The optional ``diagnostics`` collector is
    reset and populated with structured errors, warnings and build metrics for pipeline callers; it does
    not alter the historical boolean return or terminal report.
    """
    root = Path(root)
    out = Path(out_dir or root / 'dist')
    if diagnostics is not None:
        if not isinstance(diagnostics, BuildDiagnostics):
            raise TypeError('diagnostics must be a BuildDiagnostics instance')
        diagnostics.reset(out, minify)
    site = load_site(root, site_url_override)
    git_branch, git_commit = get_git_info(root)
    git_commit_message = get_git_commit_message(root)
    build_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    # Discover and validate publication switches before clearing the previous output. Excluded pages remain
    # available in src/pages/ as reusable references but are absent from every public artifact.
    discovered_pages = _discover_pages(root)

    # Accessibility is a non-optional preflight. It runs before _prepare_output(), which clears the
    # destination directory, and cannot be bypassed with --no-validate.
    source_css = _read_required(root, 'src/css/site.css')
    accessibility_report = accessibility.audit_stylesheet(source_css, source='src/css/site.css')
    if not accessibility_report.passed:
        print(accessibility.format_failures(accessibility_report, source='src/css/site.css'), file=sys.stderr)
        if diagnostics is not None:
            diagnostics.success = False
            diagnostics.errors.extend(
                ('src/css/site.css', issue.render() if hasattr(issue, 'render') else str(issue))
                for issue in accessibility_report.errors
            )
        return False

    check_out_dir(out, root)
    # The site is made in a temporary folder and takes the place of the previous one when it is complete: a build
    # that stops half way, or that has errors of its own, leaves `out` as it was. The validator's findings do not
    # hold it back, because they are read against the output.
    with tempfile.TemporaryDirectory(prefix='legible-') as folder:
        stage = Path(folder)
        css_size_before, css_size_after, image_report = _prepare_output(root, stage, minify)

        layout = _read_required(root, 'src/layout.html')
        header = _read_required(root, 'src/partials/header.html')
        footer = _read_required(root, 'src/partials/footer.html')
        errors = []
        warnings = [(f'src/static/{item.path}', f'image optimization skipped: {item.detail}')
                    for item in image_report.results if item.status == 'skipped']
        values = _site_values(site)
        if values.og_problem:
            warnings.append(('src/static/images/og-image.jpg', values.og_problem))
        if values.logo_problem and (Path(root) / 'src' / 'static' / 'images' / 'logo.svg').exists():
            warnings.append(('src/static/images/logo.svg', values.logo_problem))
        replacements, html_replacements = _marker_tables(site, values.derived, values.generated_html)
        layout, header, footer, entity_nodes = _shared_parts(
            layout, header, footer, site.entity, replacements, html_replacements, values.structured)
        # A main entity without a name (a Person written with {{legal_name}}, later emptied) is named after the site.
        for node in entity_nodes:
            if (isinstance(node, dict) and str(node.get('@id', '')).endswith('/#business')
                    and not str(node.get('name') or '').strip() and replacements.get('{{site_name}}')):
                node['name'] = replacements['{{site_name}}']
                warnings.append(('src/data/entity.json', 'the main node has no "name" (an empty {{legal_name}}?): '
                                 'the JSON-LD uses site_name. Set legal_name in site.json or write the name in entity.json'))

        default_robots = ('noindex, follow' if site.project_mode == 'starter' else
                          'index, follow, max-snippet:-1, max-image-preview:large, max-video-preview:-1')
        shared = dict(layout_text=layout, header_text=header, footer_text=footer, entity_nodes=entity_nodes,
                      site_url=site.site_url, jsonld_replacements=replacements, default_robots=default_robots)
        writer = _PageWriter(stage, minify, shared, html_replacements, {k: _json_str(v) for k, v in replacements.items()})
        excluded_routes = _write_pages(writer, errors, root, discovered_pages)
        errors.extend(_excluded_reference_errors(writer.pages_data, excluded_routes, site.site_url))
        _write_site_files(stage, writer.pages_data, replacements, site)
        published = not errors
        if published:
            run_site_step(root, stage, site.site_url, minify)
            _publish_output(stage, out)
        _final_checks(out if published else stage, no_validate, site, errors, warnings)
        total_output_bytes = _directory_size(out if published else stage)

    success = len(errors) == 0 and not (strict and warnings)
    if diagnostics is not None:
        diagnostics.success = success
        diagnostics.errors.extend(errors)
        diagnostics.warnings.extend(warnings)
        diagnostics.generated = writer.generated
        diagnostics.total_bytes = total_output_bytes
        diagnostics.output_dir = str(out)
        diagnostics.minify = minify
        diagnostics.image_report = image_report
        diagnostics.sizes = content_sizes(writer.html_before, writer.html_after, css_size_before, css_size_after,
                                          image_report)
    print_report(
        banner=REPORT_BANNER,
        success=success,
        errors=errors,
        warnings=warnings,
        generated=writer.generated,
        total_bytes=total_output_bytes,
        out=out if published else f'{out} (not changed: this build did not replace it)',
        minify=minify,
        git_branch=git_branch,
        git_commit=git_commit,
        build_time=build_time,
        git_commit_message=git_commit_message,
        total_html_before=writer.html_before,
        total_html_after=writer.html_after,
        css_size_before=css_size_before,
        css_size_after=css_size_after,
        strict=strict,
        image_report=image_report,
    )

    return success


USAGE = 'usage: build.py [--all] [--out FOLDER] [--minify true|false] [--no-validate] [--strict]'
HELP = f'''{USAGE}

Build src/ into dist/ and validate the result.

options:
  -h, --help            show this help and exit
  --all                 the whole pipeline: build, strict validation and prepublication notice
                        (minifies and is strict unless CSS_MINIFY=FALSE / CHECK_STRICT=FALSE)
  --out FOLDER          write the site to FOLDER instead of dist/
  --minify true|false   minify the CSS (default: false; with --all: true)
  --no-validate         skip the validator (not allowed with --all)
  --strict              warnings also fail the build

environment: SITE_URL, PROJECT_MODE, CSS_MINIFY, CHECK_STRICT'''


_FLAG_OPTIONS = {'--all': 'all', '--no-validate': 'no_validate', '--strict': 'strict'}
_VALUE_OPTIONS = ('--out', '--minify')
_HELP_OPTIONS = ('-h', '--help')


class HelpRequested(Exception):
    """-h or --help on the command line: `run` prints HELP and exits 0 without building."""


def _parse_minify(value):
    """The value of --minify: true or false, in any case."""
    if value.lower() not in ('true', 'false'):
        raise BuildError(f'--minify accepts true or false (got: {value!r})\n{USAGE}', label='')
    return value.lower() == 'true'


def _read_options(args):
    """Walk the command line, option by option, into the options table (nothing resolved yet)."""
    options = dict(out_dir=None, minify=None, no_validate=False, strict=None, all=False)
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in _HELP_OPTIONS:
            raise HelpRequested()
        if arg in _FLAG_OPTIONS:
            options[_FLAG_OPTIONS[arg]] = True
        elif arg in _VALUE_OPTIONS:
            i += 1
            if i >= len(args):
                raise BuildError(f'missing value for {arg}\n{USAGE}', label='')
            if arg == '--out':
                options['out_dir'] = args[i]
            else:
                options['minify'] = _parse_minify(args[i])
        else:
            raise BuildError(f'unknown argument: {arg}\n{USAGE}', label='')
        i += 1
    return options


def _apply_all(options, environ):
    """--all: always validates, and minifies / is strict unless the variables say FALSE."""
    if options['no_validate']:
        raise BuildError(f'--all always validates: drop --no-validate\n{USAGE}', label='')
    environ = os.environ if environ is None else environ
    if options['minify'] is None:
        options['minify'] = env_enabled('CSS_MINIFY', environ)
    if options['strict'] is None:
        options['strict'] = env_enabled('CHECK_STRICT', environ)


def parse_args(args, environ=None):
    """Command line -> keyword arguments of build() plus `all`. Raises BuildError (with the usage line) on a
    bad option and HelpRequested on -h / --help. `--all` is the whole pipeline: it minifies unless CSS_MINIFY=FALSE
    and is strict unless CHECK_STRICT=FALSE (an explicit --minify or --strict wins over the variable) and always
    validates."""
    options = _read_options(args)
    if options['all']:
        _apply_all(options, environ)
    options['minify'] = bool(options['minify'])
    options['strict'] = bool(options['strict'])
    return options


def _prelaunch_notice(root, out):
    """After `--all`: print a non-blocking summary of prepublication tasks (details: check_site.py --prelaunch)."""
    found = check_site.prelaunch_findings(root, out)
    if found:
        summary = check_site.prelaunch_summary(found)
        counts = summary['counts']
        print(f'PRELAUNCH NOTICE: {summary["status"].lower()}; '
              f'{counts["blocking"]} blocking, {counts["conditional"]} conditional, '
              f'{counts["optional"]} optional task(s). '
              'Details: python3 legible/check_site.py --prelaunch', file=sys.stderr)


def run(root, argv, environ=None):
    """The command line of build.py for the project in `root`. Returns the exit code: 0 ok, 1 on a build error,
    a failed validation or (with --strict) a warning; -h / --help prints the help and returns 0. `environ` defaults
    to os.environ."""
    try:
        options = parse_args(argv, environ)
        run_all = options.pop('all')
        ok = build(root, **options)
        if ok and run_all:
            _prelaunch_notice(root, Path(options['out_dir'] or Path(root) / 'dist'))
        return 0 if ok else 1
    except HelpRequested:
        print(HELP)
        return 0
    except BuildError as exc:
        return fail(exc)
    except UnicodeDecodeError as exc:
        return fail(BuildError(str(exc)))


def main(argv=None):
    """Entry point. The only place that knows where the project is."""
    tolerant_console()
    root = Path(__file__).resolve().parent.parent
    return run(root, sys.argv[1:] if argv is None else argv)


if __name__ == '__main__':
    sys.exit(main())
