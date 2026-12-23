"""Shared, width-aware terminal reporting primitives for Legible.

This module deliberately depends only on the Python standard library.  It keeps
box rendering consistent across build and validation commands while accounting
for ANSI control sequences and common Unicode display-width rules.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import unicodedata
from typing import Iterable, Optional, TextIO

REPORT_BANNER = 'Legible • Static site generator'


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


def _split_long_word(word: str, width: int) -> list[str]:
    """Split an overlong word on visible-character boundaries, not ANSI bytes."""
    pieces: list[str] = []
    current = ''
    index = 0
    while index < len(word):
        ansi = _ANSI_AT_START_RE.match(word, index)
        if ansi:
            current += ansi.group(0)
            index = ansi.end()
            continue

        char = word[index]
        index += 1
        candidate = current + char
        # Keep combining marks, variation selectors, emoji modifiers and ZWJ
        # continuations attached to the preceding visible character.
        attaches = (unicodedata.combining(char) or _is_variation_selector(char)
                    or _is_emoji_modifier(char) or char == '\u200d'
                    or current.endswith('\u200d'))
        if current and display_width(candidate) > width and not attaches:
            pieces.append(current)
            current = char
        else:
            current = candidate
    if current or not pieces:
        pieces.append(current)
    return pieces


def wrap_text(text: object, width: int, subsequent_indent: str = '') -> list[str]:
    """Wrap text to visible columns while retaining explicit paragraph breaks.

    Internal whitespace is preserved (important for report values such as
    status symbols followed by deliberate spacing). Leading whitespace is
    dropped, matching the previous ``textwrap.wrap`` report behaviour.
    Long unbroken strings are split safely.
    """
    width = max(1, int(width))
    value = str(text)
    paragraphs = value.split('\n')
    result: list[str] = []

    for paragraph in paragraphs:
        tokens = re.findall(r'\s+|\S+', paragraph)
        if not tokens:
            result.append('')
            continue

        current = ''
        indent = ''
        pending_space = ''
        for token in tokens:
            if token.isspace():
                if current:
                    pending_space += token
                continue

            word_parts = _split_long_word(token, max(1, width - display_width(indent)))
            for part_index, part in enumerate(word_parts):
                separator = pending_space if current else ''
                if current and display_width(current + separator + part) <= width:
                    current += separator + part
                    pending_space = ''
                    continue

                if current:
                    result.append(current.rstrip())
                    indent = subsequent_indent
                current = indent + part
                pending_space = ''

                if part_index < len(word_parts) - 1:
                    result.append(current)
                    indent = subsequent_indent
                    current = indent

        if current:
            result.append(current.rstrip())

    return result or ['']


def report_lines(items: Iterable[tuple[str, str]], width: int) -> list[str]:
    """Format validator/build findings as wrapped bullet lines."""
    output: list[str] = []
    for where, message in items:
        output.extend(wrap_text(f'• {where} → {message}', width, subsequent_indent='  '))
    return output


def _ascii_safe(text: object) -> str:
    replacements = {
        '✓': 'OK', '✗': 'X', '⚠': '!', '•': '*', '→': '->',
        '—': '-', '–': '-', '…': '...', '·': '-',
    }
    value = str(text)
    return ''.join(replacements.get(char, char if ord(char) < 128 else '?') for char in value)


def _pad_visible(text: object, width: int, align: str = 'left') -> str:
    value = str(text)
    missing = max(0, width - display_width(value))
    if align == 'center':
        left = (missing + 1) // 2  # match str.center(): odd padding goes on the left
        return (' ' * left) + value + (' ' * (missing - left))
    if align == 'right':
        return (' ' * missing) + value
    return value + (' ' * missing)


class Box:
    """Draw a consistent fixed-width terminal report.

    The shared report frame uses a 77-column interior (79 columns including
    borders). This gives paths and finding descriptions a little more room
    while still fitting an ordinary 80-column terminal. Interactive narrower
    terminals automatically reduce the interior width and wrap values.
    """

    DEFAULT_W = 77
    DEFAULT_LBL = 21
    DEFAULT_COL = 50
    W = DEFAULT_W
    LBL = DEFAULT_LBL
    COL = DEFAULT_COL

    def __init__(self, stream: Optional[TextIO] = None, width: Optional[int] = None,
                 unicode: Optional[bool] = None):
        self.stream = stream if stream is not None else sys.stdout
        chosen_width = self.DEFAULT_W if width is None else int(width)
        try:
            is_tty = bool(self.stream.isatty())
        except (AttributeError, OSError):
            is_tty = False
        if width is None and is_tty:
            try:
                terminal_width = shutil.get_terminal_size((80, 24)).columns
                chosen_width = min(chosen_width, max(20, terminal_width - 2))
            except OSError:
                pass
        self.W = max(20, chosen_width)
        self.LBL = min(self.DEFAULT_LBL, max(8, (self.W - 4) // 3))
        # One blank column always stays before the right border, so text never touches it.
        self.COL = max(1, self.W - self.LBL - 5)
        if unicode is None:
            encoding = getattr(self.stream, 'encoding', None)
            force_ascii = os.environ.get('LEGIBLE_ASCII', '').strip().lower() in {'1', 'true', 'yes'}
            unicode = not force_ascii and (not encoding or 'utf' in encoding.lower())
        self.unicode = bool(unicode)
        if self.unicode:
            self.left, self.right = '║', '║'
            self.top_left, self.top_right = '╔', '╗'
            self.bottom_left, self.bottom_right = '╚', '╝'
            self.rule = '═'
            self.middle_left, self.middle_right = '╠', '╣'
        else:
            self.left = self.right = '|'
            self.top_left = self.top_right = '+'
            self.bottom_left = self.bottom_right = '+'
            self.rule = '-'
            self.middle_left = self.middle_right = '+'

    def _write(self, text: str) -> None:
        print(text, file=self.stream)

    def top(self) -> None:
        self._write(self.top_left + self.rule * self.W + self.top_right)

    def bottom(self) -> None:
        self._write(self.bottom_left + self.rule * self.W + self.bottom_right)

    def hr(self) -> None:
        self._write(self.middle_left + self.rule * self.W + self.middle_right)

    def section(self, title: object) -> None:
        """Render a section heading using the shared report separator style."""
        self.hr()
        self.centered(title)
        self.hr()

    def empty(self) -> None:
        self._write(self.left + (' ' * self.W) + self.right)

    def centered(self, text: object) -> None:
        value = text if self.unicode else _ascii_safe(text)
        for line in wrap_text(value, max(1, self.W - 2)):
            self._write(self.left + _pad_visible(line, self.W, 'center') + self.right)

    def paragraph(self, text: object, indent: int = 2) -> None:
        """Render wrapped free text inside the frame without changing its width."""
        value = str(text) if self.unicode else _ascii_safe(text)
        indent = min(max(0, int(indent)), max(0, self.W - 1))
        available = max(1, self.W - indent)
        for line in wrap_text(value, max(1, available - 1)):
            self._write(self.left + (' ' * indent) + _pad_visible(line, available) + self.right)

    def _emit_row(self, label: str, value: str, continuation: bool = False) -> None:
        if not self.unicode:
            label, value = _ascii_safe(label), _ascii_safe(value)
        label_part = _pad_visible(label, self.LBL)
        separator = '  ' if continuation else ': '
        content_width = self.W
        prefix = '  ' + label_part + separator
        available = max(0, content_width - display_width(prefix))
        value_part = _pad_visible(value, available)
        self._write(self.left + prefix + value_part + self.right)

    def row(self, label: object, value: object) -> None:
        label_text = str(label) if self.unicode else _ascii_safe(label)
        value_text = str(value) if self.unicode else _ascii_safe(value)
        label_lines = wrap_text(label_text, self.LBL)
        value_lines = wrap_text(value_text, self.COL)
        count = max(len(label_lines), len(value_lines))
        for index in range(count):
            label_line = label_lines[index] if index < len(label_lines) else ''
            value_line = value_lines[index] if index < len(value_lines) else ''
            self._emit_row(label_line, value_line, continuation=index > 0 and not label_line)

    def wrapped_row(self, label: object, value: object) -> None:
        """Compatibility alias for row(); rows now wrap automatically."""
        self.row(label, value)

    def lines(self, items: Iterable[tuple[str, str]]) -> None:
        prepared = items if self.unicode else [(_ascii_safe(where), _ascii_safe(message))
                                               for where, message in items]
        for line in report_lines(prepared, self.W - 3):
            rendered = [line] if self.unicode else wrap_text(_ascii_safe(line), self.W - 3, '  ')
            for rendered_line in rendered:
                self._write(self.left + '  ' + _pad_visible(rendered_line, self.W - 2) + self.right)
