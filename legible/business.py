"""Address and opening hours of a site: read once from `site.json`, published everywhere from that one source.

`street_address`, `postal_code`, `city`, `region` and `country_code` are texts; `opening_hours` is a list of
periods, each `{"days": ["Mo", "Tu", ...], "opens": "HH:MM", "closes": "HH:MM"}`. A day may appear in several
periods (a split shift). Everything is optional: what is missing is not published, and an empty marker never
leaves an empty sentence, heading or JSON-LD property behind.

From these the build derives the page markers `{{address}}` (one line of text) and `{{opening_hours}}` (an HTML
list in the site's language) and `{{opening_week}}` (the seven days of a door sign, as list items), the JSON-LD values `{{postal_address}}` and `{{opening_hours_spec}}` (a
`PostalAddress` and a list of `OpeningHoursSpecification`, used as whole values in `entity.json`) and the
"Contact and location" section of `llms.txt`, in the site's language like the pages. `opening_hours_closed: true`
lists the days without a period as closed ("Wednesday: Closed").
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
# The short names of a door sign.
SIGN_NAMES = {'en': dict(zip(DAYS, ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'))), 'es': dict(zip(DAYS, 'LMXJVSD'))}
# Joins the periods of the same days: "Monday–Thursday 09:00–14:00 and 16:00–20:00".
AND = {'en': ' and ', 'es': ' y '}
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


def read_show_closed(config):
    """`opening_hours_closed`: whether the days without a period are listed as closed. Off by default."""
    value = config.get('opening_hours_closed', False)
    if not isinstance(value, bool):
        raise BuildError(f'{WHERE} › opening_hours_closed must be true or false')
    return value


def closed_days(periods):
    """The days of the week that no period covers, in week order."""
    open_days = {day for days, _opens, _closes in periods for day in days}
    return [day for day in DAYS if day not in open_days]


def _runs(days):
    """The days split into runs of consecutive days of the week."""
    runs, run = [], [days[0]]
    for day in days[1:]:
        if DAYS.index(day) == DAYS.index(run[-1]) + 1:
            run.append(day)
        else:
            runs.append(run)
            run = [day]
    runs.append(run)
    return runs


def _day_label(days, names, capitalize=True):
    """`Monday–Friday` for a run of consecutive days, `Monday, Wednesday` otherwise (runs of 3+ are ranges)."""
    runs = _runs(days)
    parts = []
    for run in runs:
        if len(run) >= 3:
            parts.append(f'{names[run[0]]}–{names[run[-1]]}')
        else:
            parts.extend(names[day] for day in run)
    label = ', '.join(parts)
    return label[:1].upper() + label[1:] if capitalize else label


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


def _hour_rows(periods, show_closed, closed, language='en'):
    """`(days, hours)` rows in week order; periods of exactly the same days share one row (a split shift). With `show_closed` each period is split into runs of
    consecutive days and the closed days get rows of their own, so a closed day sits in its place in the week
    ("Monday, Tuesday 08:00–16:00", "Wednesday Closed", "Thursday–Sunday 08:00–16:00")."""
    groups = [(days, f'{opens}–{closes}') for days, opens, closes in periods]
    if show_closed:
        groups = [(run, hours) for days, hours in groups for run in _runs(days)]
        shut = closed_days(periods)
        groups += [(run, closed) for run in (_runs(shut) if shut else [])]
    groups.sort(key=lambda group: DAYS.index(group[0][0]))  # stable: periods of one day keep their order
    rows = []
    for days, hours in groups:
        same = next((row for row in rows if row[0] == days and row[1] != closed), None)
        if same is not None and hours != closed:
            same[1] += AND.get(language, AND['en']) + hours
        else:
            rows.append([days, hours])
    return [(days, hours) for days, hours in rows]


def opening_hours_html(periods, language, show_closed=False, closed='Closed'):
    """`{{opening_hours}}`: one list item per row of `_hour_rows`, in week order and in the site's language;
    empty without hours."""
    if not periods:
        return ''
    names = DAY_NAMES.get(language, DAY_NAMES['en'])
    rows = ((_day_label(days, names), hours) for days, hours in _hour_rows(periods, show_closed, closed, language))
    items = ''.join(f'<li><span class="opening-hours-days">{html.escape(days)}</span> '
                    f'<span class="opening-hours-time">{html.escape(hours)}</span></li>'
                    for days, hours in rows)
    return f'<ul class="opening-hours">{items}</ul>'


def opening_week_html(periods, language, show_closed=False, closed='Closed'):
    """`{{opening_week}}`: the seven days of a door sign, one list item each; empty without hours. A day without a
    period is closed only when the owner says so (`opening_hours_closed`); otherwise it is marked as a sample."""
    if not periods:
        return ''
    mark = '' if show_closed else ' data-sample'
    items = []
    for day, name in SIGN_NAMES.get(language, SIGN_NAMES['en']).items():
        hours = [' – '.join(re.sub(r'^0(?=\d)', '', time) for time in (opens, closes))
                 for days, opens, closes in periods if day in days]
        items.append(f'<li><b>{name}</b><span>{"<br>".join(hours)}</span></li>' if hours else
                     f'<li class="ho-shut"><b>{name}</b><span{mark}>{html.escape(closed)}</span></li>')
    return ''.join(items)


def llms_details(config, periods, phone, whatsapp_link, email, ui, language='en', show_closed=False):
    """The "Contact and location" section of llms.txt, with the labels in the site's language (`ui`), like
    the pages; empty without data."""
    lines = []
    address = address_line(config)
    area = ', '.join(p for p in (_text(config, 'city'), _text(config, 'region')) if p)
    if address:
        lines.append(f'- **{ui["llms_address"]}:** {address}')
    elif area:  # a town or region without a street address is where the business works, not where it is
        lines.append(f'- **{ui["llms_area"]}:** {area}')
    if periods:
        names = DAY_NAMES.get(language, DAY_NAMES['en'])
        rows = _hour_rows(periods, show_closed, ui['closed'].lower(), language)
        # After a semicolon a day name keeps its own case: "miércoles" in Spanish, "Wednesday" in English.
        lines.append(f'- **{ui["llms_hours"]}:** ' + '; '.join(
            f'{_day_label(days, names, capitalize=number == 0)} {hours}' for number, (days, hours) in enumerate(rows)))
    if phone:
        lines.append(f'- **{ui["llms_phone"]}:** {phone}')
    if whatsapp_link:
        lines.append(f'- **WhatsApp:** {whatsapp_link}')
    if email:
        lines.append(f'- **{ui["llms_email"]}:** {email}')
    return f'## {ui["llms_contact"]}\n\n' + '\n'.join(lines) + '\n' if lines else ''
