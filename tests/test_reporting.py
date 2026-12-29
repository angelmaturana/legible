#!/usr/bin/env python3
"""Tests for the shared, Unicode-aware terminal reporting primitives."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'legible'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures  # noqa: E402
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


class TestConsoleWithoutUtf8(unittest.TestCase):
    """The real commands on a console that lacks some characters: they end as in any other, without a traceback."""

    COMMANDS = {'readiness': ('check_site.py', '--readiness', '--allow-not-ready'),
                'json': ('check_site.py', '--readiness', '--allow-not-ready', '--format', 'json'),
                'options': ('design.py', 'options', 'hospitality', '--name', 'Peluquería Muñoz — Łódź'),
                'new page': ('new_page.py', '--template')}

    def test_the_commands_finish(self):
        with tempfile.TemporaryDirectory() as folder:
            root = fixtures.copy_starter(folder, engine=True)
            path = root / 'src' / 'data' / 'site.json'
            config = dict(json.loads(path.read_text(encoding='utf-8')), site_name='Peluquería Muñoz — Łódź')
            path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
            for name, command in self.COMMANDS.items():
                for encoding in ('ascii', 'latin-1'):
                    with self.subTest(command=name, encoding=encoding):
                        done = subprocess.run(
                            [sys.executable, '-B', str(root / 'legible' / command[0]), *command[1:]], cwd=root,
                            capture_output=True, env={**os.environ, 'PYTHONUTF8': '0', 'PYTHONIOENCODING': encoding})
                        self.assertEqual(done.returncode, 0, done.stderr.decode(encoding))
                        self.assertNotIn(b'Traceback', done.stderr)
                        if name == 'json':
                            self.assertEqual(json.loads(done.stdout.decode(encoding))['build']['status'], 'PASS')


class TestReport(unittest.TestCase):
    def render(self, draw, **options):
        output = options.pop('stream', None) or io.StringIO()
        draw(Report(stream=output, **options))
        return output.getvalue()

    def test_a_value_takes_one_line_however_long(self):
        value = 'a very long value ' * 40 + 'end'
        self.assertEqual(self.render(lambda report: report.row('Label', value)), f'        {"Label":<22} {value}\n')
        self.assertEqual(self.render(lambda report: report.row('Label', 'first\nsecond')),
                         f'        {"Label":<22} first second\n')
        self.assertEqual(self.render(lambda report: report.result(value, 'OK')), f'\nRESULT\n------\n[OK]    {"Status":<22} {value}\n')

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
            ('c.html', 'sample copy', 'keep it'), ('d.html', 'other', '', 'KO')], 'WARN'))
        self.assertEqual(text, '\n'.join((
            '[WARN]  Files' + ' ' * 18 + 'a.html', ' ' * 31 + 'b.html',
            '        Finding' + ' ' * 16 + 'sample copy', '        Action' + ' ' * 17 + 'remove it', '',
            '[WARN]  File' + ' ' * 19 + 'c.html', '        Finding' + ' ' * 16 + 'sample copy',
            '        Action' + ' ' * 17 + 'keep it', '',
            '[KO]    File' + ' ' * 19 + 'd.html', '        Finding' + ' ' * 16 + 'other', '')))

    def test_the_result_counts_the_checks_and_not_the_other_rows(self):
        def draw(report):
            for status in ('OK', 'OK', 'WARN', ''):
                report.check('Check', 'value', status)
            report.row('Not a check', 'value', 'KO')
            report.result('DONE', 'WARN')
        self.assertRegex(self.render(draw), r'(?m)^        Totals +2 OK, 1 WARN, 0 KO\n\[WARN\]  Status +DONE$')

    def test_the_logo_uses_basic_characters_only(self):
        text = self.render(lambda report: report.logo())
        self.assertTrue(text.isascii())
        self.assertEqual(set(text) - set('# \n'), set('IMPORTNOTHING.SHIPEVERYTHING.'))
        self.assertTrue(all(line == line.rstrip() for line in text.splitlines()))

    def test_several_values_stay_in_the_second_column(self):
        self.assertEqual(self.render(lambda report: report.rows('Scope', ['one', 'two'])),
                         f'        {"Scope":<22} one\n        {"":<22} two\n')

    def test_a_console_that_is_not_utf8_gets_ascii(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding='cp1252')
        Report(stream=stream).row('Title', 'title → description — 界')
        stream.flush()
        self.assertEqual(raw.getvalue().decode('ascii').strip(), 'Title                  title -> description - ?')


if __name__ == '__main__':
    unittest.main()
