#!/usr/bin/env python3
"""Tests for the shared, Unicode-aware terminal reporting primitives."""
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'legible'))

from reporting import Report, display_width, report_lines, strip_ansi, wrap_text  # noqa: E402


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
        lines = wrap_text('A界 B界 C', 4)
        self.assertEqual(lines, ['A界', 'B界', 'C'])
        self.assertTrue(all(display_width(line) <= 4 for line in lines))

    def test_long_unbroken_words_stay_whole(self):
        self.assertEqual(wrap_text('go to https://example.dev/a/long/path now', 10),
                         ['go to', 'https://example.dev/a/long/path', 'now'])

    def test_ansi_is_preserved_and_excluded_from_width(self):
        lines = wrap_text('\x1b[31mABCD EFGH IJ\x1b[0m', 4)
        self.assertEqual([display_width(line) for line in lines], [4, 4, 2])
        self.assertEqual(strip_ansi(' '.join(lines)), 'ABCD EFGH IJ')

    def test_explicit_blank_lines_are_preserved(self):
        self.assertEqual(wrap_text('first\n\nthird', 20), ['first', '', 'third'])

    def test_report_lines_wraps_findings_with_indent(self):
        lines = report_lines([('src/index.html', 'a detailed message with several words')], 24)
        self.assertTrue(lines[0].startswith('- src/index.html:'))
        self.assertTrue(all(display_width(line) <= 24 for line in lines))
        if len(lines) > 1:
            self.assertTrue(lines[1].startswith('  '))


class TestReport(unittest.TestCase):
    def render(self, draw, **options):
        output = options.pop('stream', None) or io.StringIO()
        draw(Report(stream=output, **options))
        return output.getvalue()

    def test_a_long_value_continues_under_itself(self):
        lines = self.render(lambda report: report.row('Commit message', 'a long subject that must wrap cleanly'),
                            width=45).splitlines()
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(display_width(line) <= 45 for line in lines))
        self.assertTrue(all(line.startswith(' ' * 25) for line in lines[1:]))

    def test_columns_are_aligned_by_visible_width(self):
        lines = self.render(lambda report: report.table(
            ('Name', 'Size'), [('界面', '1,000'), ('ab', '7')], align='lr')).splitlines()
        self.assertEqual({display_width(line) for line in lines}, {display_width(lines[0])})

    def test_lines_have_no_trailing_spaces(self):
        text = self.render(lambda report: report.table(('A', 'B'), [('x', 'long value'), ('y', '')]))
        self.assertTrue(all(line == line.rstrip() for line in text.splitlines()))

    def test_tasks_with_the_same_message_and_action_are_listed_once(self):
        text = self.render(lambda report: report.tasks([
            ('a.html', 'sample copy', 'remove it'), ('b.html', 'sample copy', 'remove it'),
            ('c.html', 'sample copy', 'keep it'), ('d.html', 'other', '')]))
        self.assertEqual(text, '  - a.html, b.html: sample copy\n    Action: remove it\n'
                               '  - c.html: sample copy\n    Action: keep it\n  - d.html: other\n')

    def test_a_console_that_is_not_utf8_gets_ascii(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding='cp1252')
        Report(stream=stream).lines([('src/index.html', 'title → description — 界')])
        stream.flush()
        self.assertEqual(raw.getvalue().decode('ascii').strip(), '- src/index.html: title -> description - ?')

    def test_tty_width_adapts_to_narrow_terminal(self):
        with mock.patch('reporting.shutil.get_terminal_size', return_value=mock.Mock(columns=48)):
            text = self.render(lambda report: report.paragraph('several words that need wrapping ' * 4),
                               stream=_TTYBuffer())
        self.assertGreater(len(text.splitlines()), 2)
        self.assertTrue(all(display_width(line) <= 48 for line in text.splitlines()))


if __name__ == '__main__':
    unittest.main()
