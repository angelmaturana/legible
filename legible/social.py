"""The card of a page on social networks: its Open Graph type, picture and dates, and the size of a JPEG or PNG.

`build.py` fills the markers with `card_values`; `check_site.py` measures the published pictures with `image_size`.
"""
import re
import struct
from datetime import date
from pathlib import Path

from common import BuildError

DEFAULT_IMAGE = '/images/og-image.jpg'
PAGE_TYPES = ('website', 'article')
IMAGE_TYPES = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png'}
# Markers of one page. {{article_dates}} is HTML and only for the layout; the others are plain values.
CARD_MARKERS = ('page_type', 'page_image', 'page_image_type', 'page_image_width', 'page_image_height', 'page_image_alt')
DATES_MARKER = 'article_dates'
_IMAGE_PATH = re.compile(r'(?:/[A-Za-z0-9_~-][A-Za-z0-9._~-]*)+')


# --------------------------------------------------------------------------- size of a picture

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


def png_size(data):
    """`(width, height)` from the header of a PNG, or None."""
    if len(data) < 24 or data[:8] != b'\x89PNG\r\n\x1a\n' or data[12:16] != b'IHDR':
        return None
    width, height = struct.unpack_from('>II', data, 16)
    return (width, height) if width and height else None


def image_size(path):
    """`(width, height)` of a JPEG or PNG, told apart by its extension; None for another format or a damaged file."""
    path = Path(path)
    kind = IMAGE_TYPES.get(path.suffix.lower())
    if kind == 'image/jpeg':
        width, height, _problem = read_jpeg_size(path)
        return (width, height) if width else None
    try:
        return png_size(path.read_bytes()) if kind else None
    except OSError:
        return None


# --------------------------------------------------------------------------- front matter -> markers

def uses_card(text):
    """Whether `text` (a layout, a page) has any marker of the card."""
    return any('{{' + name + '}}' in text for name in (*CARD_MARKERS, DATES_MARKER))


def _day(front, key, page_rel):
    value = front.get(key, '').strip()
    if not value:
        return ''
    try:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError(value)
        date.fromisoformat(value)
    except ValueError:
        raise BuildError(f'page {page_rel}: "{key}" must be a date written YYYY-MM-DD (found {value!r}).') from None
    return value


def _type_and_dates(front, page_rel):
    """The Open Graph type and the `article:*` tags, which only an article has."""
    kind = front.get('type', '').strip() or 'website'
    if kind not in PAGE_TYPES:
        raise BuildError(f'page {page_rel}: "type" must be {" or ".join(PAGE_TYPES)} (found {kind!r}).')
    published = _day(front, 'published', page_rel)
    if kind != 'article':
        if published:
            raise BuildError(f'page {page_rel}: "published" only applies to "type: article". Add the type or remove '
                             f'the date.')
        return kind, ''
    days = (('published', published), ('modified', _day(front, 'updated', page_rel)))
    return kind, '\n    '.join(f'<meta property="article:{name}_time" content="{day}">' for name, day in days if day)


def _own_image(image, static_dir, page_rel):
    """`(type, width, height)` of the picture a page declares. The page asked for it, so a wrong one stops the build."""
    where = f'page {page_rel}: "image: {image}"'
    if not _IMAGE_PATH.fullmatch(image):
        raise BuildError(f'{where} must be the path of a file of src/static/ that starts with "/", such as '
                         f'/images/my-page.jpg, with letters without accents, digits, dots and hyphens only.')
    kind = IMAGE_TYPES.get(Path(image).suffix.lower())
    if kind is None:
        raise BuildError(f'{where} must be a JPEG or a PNG: not every social network shows other formats.')
    path = Path(static_dir) / image.lstrip('/')
    if not path.is_file():
        raise BuildError(f'{where} does not exist in src/static/. Add the file or correct the path.')
    size = image_size(path)
    if size is None:
        raise BuildError(f'{where} could not be measured: the file is damaged, or its format is not the one its '
                         f'extension says.')
    return kind, *size


def card_values(front, page_rel, title, image_alt, static_dir, site_values):
    """The markers of the card of one page. Returns `(values, dates)`: `values` are plain text and `dates` is the
    HTML of {{article_dates}}. A page that declares nothing gets the general card of the site.

    `title` and `image_alt` arrive with their markers resolved; `site_values` is the site's marker table."""
    kind, dates = _type_and_dates(front, page_rel)
    image = front.get('image', '').strip()
    if image:
        image_type, width, height = _own_image(image, static_dir, page_rel)
        alt = image_alt or title
    else:
        image, image_type, alt = DEFAULT_IMAGE, 'image/jpeg', image_alt or site_values['{{site_name}}']
        width, height = site_values['{{og_image_width}}'], site_values['{{og_image_height}}']
    values = (kind, site_values['{{site_url}}'] + image, image_type, str(width), str(height), alt)
    return dict(zip(('{{' + name + '}}' for name in CARD_MARKERS), values, strict=True)), dates


# --------------------------------------------------------------------------- prepublication audit

UNUSED_CARD = 'social card not in use:'


def unused_card(layout_text, fronts):
    """The task for a site whose src/layout.html is older than these keys: its pages declare a card that nobody
    sees. `fronts` is `[(page file, front matter)]` of the published pages."""
    missing = {}
    for rel, front in fronts:
        declared = [('page_type', front.get('type', '').strip() == 'article'),
                    ('page_image', bool(front.get('image', '').strip()))]
        for marker, wanted in declared:
            if wanted and '{{' + marker + '}}' not in layout_text:
                missing.setdefault(marker, []).append(rel)
    if not missing:
        return []
    pages = sorted({rel for rels in missing.values() for rel in rels})
    shown = ', '.join(pages[:3]) + (f' and {len(pages) - 3} more' if len(pages) > 3 else '')
    markers = ' and '.join('{{' + marker + '}}' for marker in missing)
    return [('src/layout.html', f'{UNUSED_CARD} {shown} declare(s) a type or an image, but the layout has no {markers}, '
                                'so social networks get the general card',
             'copy the lines of "Social card of a page" in DOCUMENTATION.md into the <head> of src/layout.html')]
