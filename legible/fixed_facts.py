#!/usr/bin/env python3
"""Facts of site.json that a page of a look holds as fixed text, and that no longer say the same as site.json.

Until 2.3.0 a look wrote the week, the address and the spoken label of the large phone into the page once, so a later
change in site.json did not reach them. New pages use markers; this finds the old ones. It only reports:
`check_site.prelaunch_findings` lists the result as conditional tasks, which never fail a build.
"""
import html
import re
from pathlib import Path

import business
from common import read_text

STALE = 'out of date in the page:'
UNCONFIRMED = 'days without opening hours in the day sign:'

_COMMENT = re.compile(r'<!--.*?-->', re.S)
_SIGN = re.compile(r'<ul\b(?=[^>]*\bclass="[^"]*\bho-week\b)([^>]*)>(.*?)</ul>', re.S)
_ROW = re.compile(r'<li\b[^>]*>\s*<b\b[^>]*>(.*?)</b>(.*?)</li>', re.S)
_TIME = re.compile(r'\b(\d{1,2})(?:[:.](\d{2}))?(?:\s*([ap])\.?\s?m\b)?', re.I)
_ADDRESS = re.compile(r'<h2\b(?=[^>]*\bid="conversion-title")(?![^>]*\bdata-fill)[^>]*>(.*?)</h2>'
                      r'|<dt\b[^>]*>\s*(?:Where|Dónde)\s*</dt>\s*<dd\b(?![^>]*\bdata-fill)[^>]*>(.*?)</dd>', re.S)
# "Calle Mayor 3", "Real, 3" or "12 Example Street": what reads as an address, and not as a heading of the owner's.
_STREET = re.compile(r'(?:c/|(?:calle|avenida|avda|av|plaza|pza|paseo|pasaje|pje|camino|carretera|ctra|ronda|travesía)\b).*\d.*'
                     r'|[^\d,]+, ?\d{1,4} ?[a-z]?'
                     r'|\d+[a-z]? .*\b(?:street|st|road|rd|avenue|ave|lane|ln|square|sq|drive|dr|place|way)\b.*', re.I)
_FIGURE = re.compile(r'<svg\b[^>]*\baria-label="([^"{]*)"[^>]*>\s*<text\b[^>]*>\{\{phone_display\}\}')


def _day_labels():
    """Every way the sign names a day, in lower case, to its Schema.org abbreviation."""
    labels = {}
    for names in (*business.DAY_NAMES.values(), *business.SIGN_NAMES.values()):
        labels.update({name.lower(): day for day, name in names.items()})
    return labels


def _plain(fragment):
    return ' '.join(html.unescape(re.sub(r'<[^>]*>', ' ', fragment)).split())


def _times(text):
    """The times of a text as sorted HH:MM: "8:00 – 16:00", "8.00-16.00" and "8 am – 4 pm" say the same."""
    found = []
    for hour, minute, half in _TIME.findall(text):
        hour = int(hour) % 12 + (12 if half.lower() == 'p' else 0) if half else int(hour) % 24
        found.append(f'{hour:02}:{minute or "00"}')
    return sorted(found)


def _stale_sign(rows, config):
    """What a fixed day sign says differently from `opening_hours`, or '' when both agree."""
    periods = business.read_opening_hours(config)
    expected = {day: sorted(time for days, *times in periods if day in days for time in times) for day in business.DAYS}
    labels = _day_labels()
    shown = {labels.get(_plain(label).lower().rstrip('.')): _times(_plain(hours)) for label, hours in rows}
    if None in shown:   # rows such as "Mon–Fri": the days cannot be told apart, the hours can
        same = {time for times in shown.values() for time in times} == {t for times in expected.values() for t in times}
        return '' if same else 'its hours'
    names = business.DAY_NAMES['en']
    return ', '.join(names[day] for day in business.DAYS if shown.get(day, []) != expected[day])


def _sign_findings(rel, source, config):
    found = []
    for attributes, inside in _SIGN.findall(source):
        rows = _ROW.findall(inside)
        if 'data-fill' in attributes or '{{' in inside or not rows:
            continue    # still a sample, which is another task, or already written by the build
        different = _stale_sign(rows, config)
        if different:
            found.append((rel, f'{STALE} the day sign does not say the opening_hours of src/data/site.json ({different})',
                          'check which hours are right in site.json, and put {{opening_week}} in place of the rows of '
                          '<ul class="ho-week">: the build then writes them'))
    return found


def _words(text):
    return ' '.join(re.findall(r'\w+', text.casefold()))


def _address_findings(rel, source, config):
    street = str(config.get('street_address') or '').strip()
    if not street or 'class="look look-' not in source:
        return []
    texts = [_plain(heading or detail) for heading, detail in _ADDRESS.findall(source)]
    return [(rel, f'{STALE} the address "{text}" is not the street_address of src/data/site.json ("{street}")',
             'check which address is right in site.json, and write {{street_address}} in its place')
            for text in texts if _STREET.fullmatch(text) and _words(street) not in _words(text)]


def _phone_findings(rel, source, config):
    phone = re.sub(r'\D', '', str(config.get('phone_e164') or ''))
    spoken = [(label, re.sub(r'\D', '', label)) for label in _FIGURE.findall(source)]
    return [(rel, f'{STALE} the large phone is read aloud as "{label}", which is not the phone of src/data/site.json',
             'write aria-label="{{phone_display}}" in its <svg>')
            for label, digits in spoken if phone and not (digits and phone.endswith(digits))]


def _unconfirmed_findings(rel, source, config):
    """The days that `{{opening_week}}` shows as closed although nobody has said so."""
    if '{{opening_week}}' not in source or business.read_show_closed(config):
        return []
    days = business.closed_days(business.read_opening_hours(config))
    names = ', '.join(business.DAY_NAMES['en'][day] for day in days)
    return [(rel, f'{UNCONFIRMED} {names}. They show as closed, and nobody has confirmed it',
             'add their hours to opening_hours in src/data/site.json, or set "opening_hours_closed": true')] if days else []


def findings(root, out, config):
    """`(file, message, action)` for every published page that says something else than site.json."""
    root, found = Path(root), []
    pages = root / 'src' / 'pages'
    for page in sorted(pages.rglob('*.html')):
        if not (Path(out) / page.relative_to(pages)).is_file():
            continue
        source, rel = _COMMENT.sub('', read_text(page)), str(page.relative_to(root))
        found += _unconfirmed_findings(rel, source, config)
        if config.get('opening_hours'):
            found += _sign_findings(rel, source, config)
        found += _address_findings(rel, source, config) + _phone_findings(rel, source, config)
    return found
