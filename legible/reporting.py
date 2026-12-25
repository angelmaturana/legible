"""Shared, width-aware terminal reporting primitives for Legible.

This module deliberately depends only on the Python standard library.  It keeps
every report in the same plain layout: headings, aligned columns and wrapped
findings, with no frame. A frame only looks straight when the viewer draws every
character with the same width, which the log viewers of hosting panels do not.
"""
from __future__ import annotations

import re
import shutil
import sys
import unicodedata
from typing import Iterable, Optional, Sequence, TextIO

from common import __version__

REPORT_BANNER = f'Legible {__version__} - Static site generator'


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


def wrap_text(text: object, width: int, subsequent_indent: str = '') -> list[str]:
    """Wrap text to visible columns while retaining explicit paragraph breaks.

    Internal whitespace is preserved and leading whitespace is dropped. A word longer
    than the line (a path, a URL) stays whole, so it can be copied from the log.
    """
    width = max(1, int(width))
    result: list[str] = []
    for paragraph in str(text).split('\n'):
        current = ''
        pending_space = ''
        for token in re.findall(r'\s+|\S+', paragraph):
            if token.isspace():
                pending_space = token if current else ''
            elif current and display_width(current + pending_space + token) > width:
                result.append(current)
                current = subsequent_indent + token
            else:
                current += pending_space + token
                pending_space = ''
        result.append(current)
    return result


def report_lines(items: Iterable[tuple[str, str]], width: int) -> list[str]:
    """Format validator/build findings as wrapped bullet lines."""
    output: list[str] = []
    for where, message in items:
        output.extend(wrap_text(f'- {where}: {message}' if where else f'- {message}', width,
                                subsequent_indent='  '))
    return output


def _ascii_safe(text: object) -> str:
    replacements = {'→': '->', '—': '-', '–': '-', '…': '...', '•': '*', '·': '-'}
    return ''.join(replacements.get(char, char if ord(char) < 128 else '?') for char in str(text))


def _pad_visible(text: object, width: int, align: str = 'left') -> str:
    value = str(text)
    padding = ' ' * max(0, width - display_width(value))
    return padding + value if align == 'right' else value + padding


class Report:
    """Write one plain-text report: a title, sections, aligned rows and wrapped findings.

    Lines wrap at 78 columns, or at the width of a narrower interactive terminal. No line has
    trailing spaces or a right border, so nothing depends on the font of the viewer.
    """

    DEFAULT_W = 78
    LBL = 22

    def __init__(self, stream: Optional[TextIO] = None, width: Optional[int] = None):
        self.stream = stream if stream is not None else sys.stdout
        chosen_width = self.DEFAULT_W if width is None else int(width)
        if width is None:
            try:
                if self.stream.isatty():
                    chosen_width = min(chosen_width, shutil.get_terminal_size((80, 24)).columns)
            except (AttributeError, OSError):
                pass
        self.W = max(20, chosen_width)
        encoding = getattr(self.stream, 'encoding', None)
        self.unicode = not encoding or 'utf' in encoding.lower()

    def _write(self, text: str = '') -> None:
        # A console that is not UTF-8 (an old Windows code page) would fail on characters it does not have.
        print((text if self.unicode else _ascii_safe(text)).rstrip(), file=self.stream)

    def title(self, text: object) -> None:
        self._write(str(text))
        self._write('=' * min(self.W, display_width(text)))

    def section(self, title: object) -> None:
        self._write()
        for line in wrap_text(title, self.W):
            self._write(line)
        self._write('-' * min(self.W, display_width(title)))

    def row(self, label: object, value: object) -> None:
        """A label and its value; a long value continues under itself."""
        prefix = '  ' + _pad_visible(label, self.LBL) + ' '
        for line in wrap_text(value, max(1, self.W - display_width(prefix))):
            self._write(prefix + line)
            prefix = ' ' * (self.LBL + 3)

    def table(self, header: Sequence[object], rows: Iterable[Sequence[object]], align: str = '') -> None:
        """Columns as wide as their content. `align` has one letter per column: `r` aligns it to the right."""
        cells = [[str(cell) for cell in line] for line in (header, *rows)]
        widths = [max(display_width(line[i]) for line in cells) for i in range(len(header))]
        for line in cells:
            self._write('  ' + '   '.join(
                _pad_visible(cell, widths[i], 'right' if align[i:i + 1] == 'r' else 'left')
                for i, cell in enumerate(line)))

    def paragraph(self, text: object) -> None:
        for line in wrap_text(text, self.W - 2):
            self._write('  ' + line)

    def lines(self, items: Iterable[tuple[str, str]]) -> None:
        for line in report_lines(items, self.W - 2):
            self._write('  ' + line)

    def tasks(self, items: Iterable[tuple[str, str, str]]) -> None:
        """Findings `(where, message, action)`. Places that share message and action are listed once."""
        groups: dict[tuple[str, str], list[str]] = {}
        for where, message, action in items:
            places = groups.setdefault((message, action), [])
            if where not in places:
                places.append(where)
        for (message, action), places in groups.items():
            self.lines([(', '.join(places), message)])
            if action:
                for line in wrap_text(f'Action: {action}', self.W - 4, '  '):
                    self._write('    ' + line)

    def findings(self, errors: Sequence[tuple[str, str]], warnings: Sequence[tuple[str, str]],
                 strict: bool = False) -> None:
        """The errors and warnings of the build or of the validator, if any."""
        if errors:
            self.section(f'ERRORS ({len(errors)})')
            self.lines(errors)
        if warnings:
            self.section(f'WARNINGS ({len(warnings)}{", treated as errors" if strict else ""})')
            self.lines(warnings)

    def result(self, text: object) -> None:
        """The last line of every report: what a reader of a long log looks for."""
        self._write()
        for line in wrap_text(f'RESULT: {text}', self.W):
            self._write(line)
