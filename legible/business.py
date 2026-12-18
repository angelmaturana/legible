"""Address and opening hours of a site: read once from `site.json`, published everywhere from that one source.

`street_address`, `postal_code`, `city`, `region` and `country_code` are texts; `opening_hours` is a list of
periods, each `{"days": ["Mo", "Tu", ...], "opens": "HH:MM", "closes": "HH:MM"}`. A day may appear in several
periods (a split shift). Everything is optional: what is missing is not published, and an empty marker never
leaves an empty sentence, heading or JSON-LD property behind.

From these the build derives the page markers `{{address}}` (one line of text) and `{{opening_hours}}` (an HTML
list in the site's language), the JSON-LD values `{{postal_address}}` and `{{opening_hours_spec}}` (a
`PostalAddress` and a list of `OpeningHoursSpecification`, used as whole values in `entity.json`) and the
"Contact and location" section of `llms.txt`.
"""
import html
import re

from common import BuildError

DAYS = ('Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su')
SCHEMA_DAYS = dict(zip(DAYS, ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')))
DAY_NAMES = {
    'en': dict(zip(DAYS, ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'))),
    'es': dict(zip(DAYS, ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'))),
}
_TIME = re.compile(r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
WHERE = 'src/data/site.json'


def _text(config, key):
    return str(config.get(key) or '').strip()


def read_opening_hours(config):
    """The validated `opening_hours` periods as `(days, opens, closes)` tuples, in the order given.

    Every problem is reported at once, naming the period, so a typo can never publish wrong hours."""
    periods = config.get('opening_hours')
    if periods is None or periods == []:
        return []
    if not isinstance(periods, list):
        raise BuildError(f'{WHERE} › opening_hours must be a list of periods '
                         '{"days": ["Mo", ...], "opens": "HH:MM", "closes": "HH:MM"}')
    problems, result = [], []
    for number, period in enumerate(periods, 1):
        where = f'period {number}'
        if not isinstance(period, dict) or set(period) != {'days', 'opens', 'closes'}:
            problems.append(f'{where}: must have exactly "days", "opens" and "closes"')
            continue
        days = period['days']
        if not isinstance(days, list) or not days or any(day not in DAYS for day in days):
            problems.append(f'{where}: "days" must be a non-empty list of {", ".join(DAYS)}')
            continue
        if len(set(days)) != len(days):
            problems.append(f'{where}: a day is repeated in "days"')
            continue
        opens, closes = period['opens'], period['closes']
        bad = [key for key, value in (('opens', opens), ('closes', closes))
               if not isinstance(value, str) or not _TIME.match(value)]
        if bad:
            problems.append(f'{where}: ' + ' and '.join(f'"{key}"' for key in bad) + ' must be a 24-hour time HH:MM')
            continue
        if opens == closes:
            problems.append(f'{where}: "opens" and "closes" are the same time')
            continue
        result.append((sorted(days, key=DAYS.index), opens, closes))
    if problems:
        raise BuildError(f'{WHERE} › opening_hours has {len(problems)} problem{"" if len(problems) == 1 else "s"}:'
                         '\n  - ' + '\n  - '.join(problems))
    return result


def _day_label(days, names):
    """`Monday–Friday` for a run of consecutive days, `Monday, Wednesday` otherwise (runs of 3+ are ranges)."""
    runs, run = [], [days[0]]
    for day in days[1:]:
        if DAYS.index(day) == DAYS.index(run[-1]) + 1:
            run.append(day)
        else:
            runs.append(run)
            run = [day]
    runs.append(run)
    parts = []
    for run in runs:
        if len(run) >= 3:
            parts.append(f'{names[run[0]]}–{names[run[-1]]}')
        else:
            parts.extend(names[day] for day in run)
    label = ', '.join(parts)
    return label[:1].upper() + label[1:]


def address_line(config):
    """`Calle Real 1, 28340 Valdemoro, Madrid`: only the parts that exist; empty without a street address."""
    street = _text(config, 'street_address')
    if not street:
        return ''
    town = ' '.join(part for part in (_text(config, 'postal_code'), _text(config, 'city')) if part)
    return ', '.join(part for part in (street, town, _text(config, 'region')) if part)


def postal_address(config):
    """The Schema.org `PostalAddress`, or None without a street address (a city alone is not an address)."""
    if not _text(config, 'street_address'):
        return None
    node = {'@type': 'PostalAddress', 'streetAddress': _text(config, 'street_address'),
            'postalCode': _text(config, 'postal_code'), 'addressLocality': _text(config, 'city'),
            'addressRegion': _text(config, 'region'), 'addressCountry': _text(config, 'country_code')}
    return {key: value for key, value in node.items() if value and value != 'XX'}


def opening_hours_spec(periods):
    """The Schema.org `openingHoursSpecification` list, or None without opening hours."""
    if not periods:
        return None
    return [{'@type': 'OpeningHoursSpecification',
             'dayOfWeek': [f'https://schema.org/{SCHEMA_DAYS[day]}' for day in days],
             'opens': opens, 'closes': closes} for days, opens, closes in periods]


def opening_hours_html(periods, language):
    """`{{opening_hours}}`: one list item per period, in the site's language; empty without hours."""
    if not periods:
        return ''
    names = DAY_NAMES.get(language, DAY_NAMES['en'])
    items = ''.join(f'<li><span class="opening-hours-days">{html.escape(_day_label(days, names))}</span> '
                    f'<span class="opening-hours-time">{opens}–{closes}</span></li>'
                    for days, opens, closes in periods)
    return f'<ul class="opening-hours">{items}</ul>'


def llms_details(config, periods, phone, whatsapp_link, email):
    """The "Contact and location" section of llms.txt (English, like the rest of the file); empty without data."""
    lines = []
    address = address_line(config) or ', '.join(p for p in (_text(config, 'city'), _text(config, 'region')) if p)
    if address:
        lines.append(f'- **Address:** {address}')
    if periods:
        names = DAY_NAMES['en']
        hours = '; '.join(f'{_day_label(days, names)} {opens}–{closes}' for days, opens, closes in periods)
        lines.append(f'- **Opening hours:** {hours}')
    if phone:
        lines.append(f'- **Phone:** {phone}')
    if whatsapp_link:
        lines.append(f'- **WhatsApp:** {whatsapp_link}')
    if email:
        lines.append(f'- **Email:** {email}')
    return '## Contact and location\n\n' + '\n'.join(lines) + '\n' if lines else ''
