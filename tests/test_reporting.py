#!/usr/bin/env python3
"""Tests for the shared, Unicode-aware terminal reporting primitives."""
import io
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'legible'))

from reporting import Report, display_width, strip_ansi  # noqa: E402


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


class TestReport(unittest.TestCase):
    def render(self, draw, **options):
        output = options.pop('stream', None) or io.StringIO()
        draw(Report(stream=output, **options))
        return output.getvalue()

    def test_a_value_takes_one_line_however_long(self):
        value = 'a very long value ' * 40 + 'end'
        self.assertEqual(self.render(lambda report: report.row('Label', value)), f'  {"Label":<22} {value}\n')
        self.assertEqual(self.render(lambda report: report.row('Label', 'first\nsecond')),
                         f'  {"Label":<22} first second\n')
        self.assertEqual(self.render(lambda report: report.result(value)), f'\nRESULT: {value}\n')

    def test_columns_are_aligned_by_visible_width(self):
        lines = self.render(lambda report: report.table(
            ('Name', 'Size'), [('界面', '1,000'), ('ab', '7')])).splitlines()
        self.assertEqual({display_width(line) for line in lines}, {display_width(lines[0])})

    def test_lines_have_no_trailing_spaces(self):
        text = self.render(lambda report: report.table(('A', 'B'), [('x', 'long value'), ('y', '')]))
        self.assertTrue(all(line == line.rstrip() for line in text.splitlines()))

    def test_tasks_with_the_same_message_and_action_are_listed_once(self):
        text = self.render(lambda report: report.tasks([
            ('a.html', 'sample copy', 'remove it'), ('b.html', 'sample copy', 'remove it'),
            ('c.html', 'sample copy', 'keep it'), ('d.html', 'other', '')]))
        self.assertEqual(text, '\n'.join((
            '  Files                  a.html', '                         b.html',
            '  Finding                sample copy', '  Action                 remove it', '',
            '  File                   c.html', '  Finding                sample copy',
            '  Action                 keep it', '',
            '  File                   d.html', '  Finding                other', '')))

    def test_several_values_stay_in_the_second_column(self):
        self.assertEqual(self.render(lambda report: report.rows('Scope', ['one', 'two'])),
                         f'  {"Scope":<22} one\n  {"":<22} two\n')

    def test_a_console_that_is_not_utf8_gets_ascii(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding='cp1252')
        Report(stream=stream).row('Title', 'title → description — 界')
        stream.flush()
        self.assertEqual(raw.getvalue().decode('ascii').strip(), 'Title                  title -> description - ?')


if __name__ == '__main__':
    unittest.main()
