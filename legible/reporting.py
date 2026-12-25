"""Shared, width-aware terminal reporting primitives for Legible.

This module deliberately depends only on the Python standard library.  It keeps
every report in the same plain layout: headings and two columns, the label and
its value, with no frame. Columns are padded with spaces, because the width of a
tab changes from one viewer to another. A frame only looks straight when the viewer draws every
character with the same width, which the log viewers of hosting panels do not.
"""
from __future__ import annotations

import re
import sys
import unicodedata
from typing import Iterable, Optional, Sequence, TextIO

from common import __version__

REPORT_BANNER = f'Legible {__version__} - Static site generator'


# The logo of Legible (readme-logo.svg) with basic characters, so that every log viewer draws it.
LOGO = r"""
         ####    ####                        ##    ##       ####               ####
         ##        ##                              ##         ##                 ##
##       ##        ##     #####    ######  ####    ######     ##     #####       ##
  ###    ##        ##    ##   ##  ##   ##    ##    ##   ##    ##    ##   ##      ##
    ###  ##        ##    #######  ##   ##    ##    ##   ##    ##    #######      ##
  ###    ##        ##    ##       ##   ##    ##    ##   ##    ##    ##           ##
##       ##         ###   #####    ######  ######  ######      ###   #####       ##
         ####                          ##                                      ####
                                   #####                                             ########

               I M P O R T   N O T H I N G .   S H I P   E V E R Y T H I N G .
"""

# Column 0 of a report: checked and right, worth a look, or broken.
OK, WARN, KO = 'OK', 'WARN', 'KO'


# CSI (colours, cursor controls) and OSC (e.g. terminal hyperlinks) sequences.
_ANSI_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))"
)
_ANSI_AT_START_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))"
)


def strip_ansi(text: object) -> str:
    """Return *text* without ANSI CSI/OSC terminal control sequences."""
    return _ANSI_RE.sub('', str(text))


def _is_variation_selector(char: str) -> bool:
    codepoint = ord(char)
    return 0xFE00 <= codepoint <= 0xFE0F or 0xE0100 <= codepoint <= 0xE01EF


def _is_emoji_modifier(char: str) -> bool:
    return 0x1F3FB <= ord(char) <= 0x1F3FF


def _char_width(char: str) -> int:
    """Approximate terminal width of one non-control Unicode code point."""
    if char in '\r\n' or char == '\u200d' or _is_variation_selector(char):
        return 0
    if unicodedata.combining(char) or _is_emoji_modifier(char):
        return 0
    category = unicodedata.category(char)
    if category in {'Cc', 'Cf', 'Cs', 'Mn', 'Me'}:
        return 0
    if unicodedata.east_asian_width(char) in {'W', 'F'}:
        return 2
    # Emoji are frequently rendered double-width even when Unicode labels
    # their East Asian Width as ambiguous.
    codepoint = ord(char)
    if 0x1F000 <= codepoint <= 0x1FAFF:
        return 2
    return 1


def display_width(text: object) -> int:
    """Return the visible terminal width of text, excluding ANSI sequences.

    Newlines are measured independently and the widest line is returned.
    Combining marks, variation selectors and joined emoji sequences do not
    incorrectly consume a column for every code point.
    """
    value = str(text)
    total = 0
    line_width = 0
    cluster_width = 0
    join_next = False
    previous_regional = False

    def flush_cluster(current_total: int, current_cluster: int) -> tuple[int, int]:
        return current_total + current_cluster, 0

    index = 0
    while index < len(value):
        ansi = _ANSI_AT_START_RE.match(value, index)
        if ansi:
            index = ansi.end()
            continue

        char = value[index]
        index += 1
        if char == '\n':
            line_width, cluster_width = flush_cluster(line_width, cluster_width)
            total = max(total, line_width)
            line_width = 0
            join_next = False
            previous_regional = False
            continue
        if char == '\r':
            continue
        if char == '\t':
            line_width, cluster_width = flush_cluster(line_width, cluster_width)
            line_width += 8 - (line_width % 8)
            previous_regional = False
            continue
        if char == '\u200d':
            join_next = True
            continue
        if unicodedata.combining(char) or _is_variation_selector(char) or _is_emoji_modifier(char):
            # Keycap sequences (e.g. 1 + VS16 + COMBINING ENCLOSING KEYCAP)
            # occupy two columns in common terminal emulators.
            if ord(char) in {0x20E3, 0xFE0F}:
                cluster_width = max(cluster_width, 2)
            continue

        regional = 0x1F1E6 <= ord(char) <= 0x1F1FF
        width = _char_width(char)
        if join_next:
            cluster_width = max(cluster_width, width)
            join_next = False
            previous_regional = False
            continue
        if regional and previous_regional:
            cluster_width = max(cluster_width, width)
            previous_regional = False
            continue

        line_width, cluster_width = flush_cluster(line_width, cluster_width)
        cluster_width = width
        previous_regional = regional

    line_width, cluster_width = flush_cluster(line_width, cluster_width)
    return max(total, line_width)


def _ascii_safe(text: object) -> str:
    replacements = {'→': '->', '—': '-', '–': '-', '…': '...', '•': '*', '·': '-'}
    return ''.join(replacements.get(char, char if ord(char) < 128 else '?') for char in str(text))


def _pad_visible(text: object, width: int, align: str = 'left') -> str:
    value = str(text)
    padding = ' ' * max(0, width - display_width(value))
    return padding + value if align == 'right' else value + padding


class Report:
    """Write one plain-text report: sections with three columns, the status, the label and its value.

    Every value takes one line, however long: there is no maximum width and nothing is cut or wrapped.
    No line has trailing spaces or a right border, so nothing depends on the font of the viewer.
    """

    STATUS = 7
    LBL = 22

    def __init__(self, stream: Optional[TextIO] = None):
        self.stream = stream if stream is not None else sys.stdout
        self.totals = {OK: 0, WARN: 0, KO: 0}
        encoding = getattr(self.stream, 'encoding', None)
        self.unicode = not encoding or 'utf' in encoding.lower()

    def _write(self, text: str = '') -> None:
        # A console that is not UTF-8 (an old Windows code page) would fail on characters it does not have.
        print((text if self.unicode else _ascii_safe(text)).rstrip(), file=self.stream)

    def logo(self) -> None:
        for line in LOGO.strip('\n').split('\n'):
            self._write(line)
        self._write()

    def title(self, text: object) -> None:
        self._write(str(text))
        self._write('=' * display_width(text))

    def section(self, title: object) -> None:
        self._write()
        self._write(str(title))
        self._write('-' * display_width(title))

    def row(self, label: object, value: object, status: str = '') -> None:
        """A label and its value, always in one line. Plain data has no status, so a WARN or a KO stands out."""
        mark = f'[{status}]' if status else ''
        self._write(f"{mark:<{self.STATUS}} {_pad_visible(label, self.LBL)} {' '.join(str(value).splitlines())}")

    def check(self, label: object, value: object, status: str = '') -> None:
        """A row whose status counts in the totals of the result."""
        self.row(label, value, status)
        if status:
            self.totals[status] += 1

    def rows(self, label: object, values: Iterable[object], status: str = '') -> None:
        """Several values under one label, one line each."""
        for value in values:
            self.row(label, value, status)
            label = status = ''

    def table(self, header: Sequence[object], rows: Iterable[Sequence[object]]) -> None:
        """Figures: the first cell is the label of the row, the rest are aligned to the right."""
        cells = [[str(cell) for cell in line] for line in (header, *rows)]
        widths = [max(display_width(line[i]) for line in cells) for i in range(len(header))]
        for label, *figures in cells:
            self.row(label, '   '.join(
                _pad_visible(figure, width, 'right') for figure, width in zip(figures, widths[1:], strict=True)))

    def tasks(self, items: Iterable[Sequence[str]], status: str = '') -> None:
        """Findings `(where, message, action)`, or with their own status after the action.

        Places that share the rest are listed once."""
        groups: dict[tuple[str, str, str], list[str]] = {}
        for where, message, action, *own in items:
            places = groups.setdefault((message, action, own[0] if own else status), [])
            if where and where not in places:
                places.append(where)
        for index, ((message, action, mark), places) in enumerate(groups.items()):
            if index:
                self._write()
            self.rows('File' if len(places) == 1 else 'Files', places, mark)
            self.row('Finding', message, '' if places else mark)
            if action:
                self.row('Action', action)

    def findings(self, errors: Sequence[tuple[str, str]], warnings: Sequence[tuple[str, str]],
                 strict: bool = False) -> None:
        """The errors and warnings of the build or of the validator, if any."""
        if errors:
            self.section(f'ERRORS ({len(errors)})')
            self.tasks(((*item, '') for item in errors), KO)
        if warnings:
            self.section(f'WARNINGS ({len(warnings)}{", treated as errors" if strict else ""})')
            self.tasks(((*item, '') for item in warnings), KO if strict else WARN)

    def result(self, text: object, status: str = '') -> None:
        """The end of every report: what a reader of a long log looks for."""
        self.section('RESULT')
        if any(self.totals.values()):
            self.row('Totals', ', '.join(f'{count} {name}' for name, count in self.totals.items()))
        self.row('Status', text, status)
