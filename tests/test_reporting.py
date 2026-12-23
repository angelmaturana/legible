#!/usr/bin/env python3
"""Tests for the shared, Unicode-aware terminal reporting primitives."""
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'legible'))

from reporting import Box, display_width, report_lines, strip_ansi, wrap_text  # noqa: E402


class _TTYBuffer(io.StringIO):
    def isatty(self):
        return True


class TestVisibleWidth(unittest.TestCase):
    def test_ascii_width(self):
        self.assertEqual(display_width('Legible report'), 14)

    def test_accents_and_combining_marks(self):
        self.assertEqual(display_width('Valdemoro'), 9)
        self.assertEqual(display_width('e\u0301'), 1)

    def test_wide_cjk_characters(self):
        self.assertEqual(display_width('界面'), 4)

    def test_emoji_joined_sequence_and_flag(self):
        self.assertEqual(display_width('👩\u200d💻'), 2)
        self.assertEqual(display_width('🇪🇸'), 2)

    def test_ansi_sequences_do_not_consume_columns(self):
        value = '\x1b[31mERROR\x1b[0m'
        self.assertEqual(display_width(value), 5)
        self.assertEqual(strip_ansi(value), 'ERROR')

    def test_multiline_width_is_the_widest_line(self):
        self.assertEqual(display_width('short\n界面'), 5)

    def test_tab_uses_terminal_tab_stops(self):
        self.assertEqual(display_width('a\tb'), 9)


class TestWrapping(unittest.TestCase):
    def test_wraps_by_visible_columns(self):
        lines = wrap_text('A界B界C', 4)
        self.assertEqual(lines, ['A界B', '界C'])
        self.assertTrue(all(display_width(line) <= 4 for line in lines))

    def test_long_unbroken_words_are_split(self):
        lines = wrap_text('ABCDEFGHIJ', 4)
        self.assertEqual(lines, ['ABCD', 'EFGH', 'IJ'])

    def test_ansi_is_preserved_and_excluded_from_width(self):
        value = '\x1b[31mABCDEFGHIJ\x1b[0m'
        lines = wrap_text(value, 4)
        self.assertEqual([display_width(line) for line in lines], [4, 4, 2])
        self.assertEqual(strip_ansi(''.join(lines)), 'ABCDEFGHIJ')

    def test_explicit_blank_lines_are_preserved(self):
        self.assertEqual(wrap_text('first\n\nthird', 20), ['first', '', 'third'])

    def test_report_lines_wraps_findings_with_indent(self):
        lines = report_lines([('src/index.html', 'a detailed message with several words')], 24)
        self.assertTrue(lines[0].startswith('• src/index.html'))
        self.assertTrue(all(display_width(line) <= 24 for line in lines))
        if len(lines) > 1:
            self.assertTrue(lines[1].startswith('  '))


class TestBox(unittest.TestCase):
    def test_default_report_uses_shared_wider_width(self):
        output = io.StringIO()
        box = Box(stream=output)
        box.top()
        box.row('Status', '✓  SUCCESS')
        box.bottom()
        lines = output.getvalue().splitlines()
        self.assertEqual(box.W, 77)
        self.assertEqual(display_width(lines[0]), 79)
        self.assertEqual(display_width(lines[1]), 79)
        self.assertEqual(display_width(lines[2]), 79)

    def test_unicode_content_is_padded_by_display_width(self):
        output = io.StringIO()
        box = Box(stream=output, width=32)
        box.top()
        box.centered('Estado 界面')
        box.row('Título', '😀 datos de prueba con texto largo')
        box.bottom()
        lines = output.getvalue().splitlines()
        self.assertTrue(all(display_width(line) == box.W + 2 for line in lines))

    def test_long_values_wrap_without_breaking_the_frame(self):
        output = io.StringIO()
        box = Box(stream=output, width=36)
        box.top()
        box.row('Commit Message', 'A very long commit subject that must wrap cleanly')
        box.bottom()
        lines = output.getvalue().splitlines()
        self.assertGreater(len(lines), 3)
        self.assertTrue(all(display_width(line) == box.W + 2 for line in lines))

    def test_long_labels_wrap_without_breaking_the_frame(self):
        output = io.StringIO()
        box = Box(stream=output, width=36)
        box.top()
        box.row('A very long report label', 'value')
        box.bottom()
        lines = output.getvalue().splitlines()
        self.assertGreater(len(lines), 3)
        self.assertTrue(all(display_width(line) == box.W + 2 for line in lines))

    def test_sections_and_paragraphs_share_the_box_width(self):
        output = io.StringIO()
        box = Box(stream=output)
        box.top()
        box.section('A long section title that should remain centered')
        box.paragraph('A long paragraph with enough text to wrap across the report frame safely.')
        box.bottom()
        lines = output.getvalue().splitlines()
        self.assertGreaterEqual(len(lines), 6)
        self.assertTrue(all(display_width(line) == box.W + 2 for line in lines))

    def test_centered_long_text_wraps_without_breaking_the_frame(self):
        output = io.StringIO()
        box = Box(stream=output, width=30)
        box.top()
        box.centered('A very long heading that must wrap')
        box.bottom()
        lines = output.getvalue().splitlines()
        self.assertGreater(len(lines), 3)
        self.assertTrue(all(display_width(line) == box.W + 2 for line in lines))

    def test_ascii_fallback_uses_ascii_frame_and_text(self):
        output = io.StringIO()
        box = Box(stream=output, unicode=False)
        box.top()
        box.centered('Legible • Static site ✓')
        box.row('Status', '✓ SUCCESS')
        box.lines([('src/index.html', 'title → description')])
        box.bottom()
        result = output.getvalue()
        self.assertEqual(result.splitlines()[0][0], '+')
        self.assertNotIn('╔', result)
        self.assertTrue(all(ord(char) < 128 for char in result))
        self.assertTrue(all(display_width(line) == box.W + 2 for line in result.splitlines()))

    def test_tty_width_adapts_to_narrow_terminal(self):
        output = _TTYBuffer()
        with mock.patch('reporting.shutil.get_terminal_size', return_value=mock.Mock(columns=48)):
            box = Box(stream=output)
        self.assertEqual(box.W, 46)
        box.top()
        box.row('Output Dir', '/tmp/a/very/long/path/that/needs/wrapping/dist')
        box.bottom()
        self.assertTrue(all(display_width(line) == box.W + 2 for line in output.getvalue().splitlines()))


if __name__ == '__main__':
    unittest.main()
