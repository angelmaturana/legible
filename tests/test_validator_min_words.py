#!/usr/bin/env python3
"""`min_words_by_path` of site.json: a lower word minimum for the pages under some paths (standard library only).

    python3 -B -m unittest tests.test_validator_min_words
"""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
os.environ.pop('SITE_URL', None)
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / 'legible'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import check_site  # noqa: E402
import fixtures  # noqa: E402
import readiness  # noqa: E402

URL = fixtures.CLEAN_SITE_URL
THIN = 'thin content: 18 words in <main> (< 250)'


class MinWordsFor(unittest.TestCase):
    def test_without_a_table_every_page_needs_the_default(self):
        self.assertEqual(check_site.min_words_for('about/index.html'), check_site.MIN_WORDS_INDEXABLE)
        self.assertEqual(check_site.min_words_for('about/index.html', {}), check_site.MIN_WORDS_INDEXABLE)

    def test_the_prefix_covers_the_pages_below_it_and_only_those(self):
        table = {'/listings/': 60}
        self.assertEqual(check_site.min_words_for('listings/bar/index.html', table), 60)
        self.assertEqual(check_site.min_words_for('listings/index.html', table), 60)
        self.assertEqual(check_site.min_words_for('listings-otros/index.html', table), 250)
        self.assertEqual(check_site.min_words_for('index.html', table), check_site.MIN_WORDS_HOME)

    def test_the_longest_prefix_wins(self):
        table = {'/listings/': 60, '/listings/premium/': 200}
        self.assertEqual(check_site.min_words_for('listings/premium/x/index.html', table), 200)
        self.assertEqual(check_site.min_words_for('listings/x/index.html', table), 60)


class MinWordsProblems(unittest.TestCase):
    def test_absent_or_valid_tables_are_fine(self):
        self.assertEqual(check_site.min_words_problems(None), [])
        self.assertEqual(check_site.min_words_problems({'/listings/': 0, '/a/b/': 250}), [])

    def test_each_bad_entry_is_named(self):
        self.assertEqual(check_site.min_words_problems([60]),
                         ['"min_words_by_path" must be an object such as {"/listings/": 60}'])
        self.assertEqual(len(check_site.min_words_problems({'/': 10, 'listings': 10, '/x/': 300, '/y/': True,
                                                            '/z/': '60'})), 5)


class Validator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        root = fixtures.make_clean_project(Path(cls._tmp.name) / 'clean')
        with contextlib.redirect_stdout(io.StringIO()):
            assert build.build(root, no_validate=True), 'the clean project does not build'
        cls.root = root
        # /about/ keeps its heading, one short paragraph and its links: well under 250 words
        cls.out = Path(cls._tmp.name) / 'thin'
        shutil.copytree(root / 'dist', cls.out)
        page = cls.out / 'about' / 'index.html'
        text = page.read_text(encoding='utf-8')
        text = re.sub(r'(<main id="main"><h1>.*?</h1>)(<p>.*?</p>)+(<h2>)', r'\1<p>A short page.</p>\3', text,
                      count=1, flags=re.S)
        page.write_text(text, encoding='utf-8', newline='')

    def test_a_short_page_is_thin_by_default(self):
        errors, warnings = check_site.run_checks(self.out, URL)
        self.assertEqual(errors, [])
        self.assertEqual([m for f, m in warnings if f == 'about/index.html'], [THIN])

    def test_a_lower_minimum_for_its_path_accepts_it(self):
        self.assertEqual(check_site.run_checks(self.out, URL, {'/about/': 15}), ([], []))

    def test_a_minimum_for_another_path_changes_nothing(self):
        _, warnings = check_site.run_checks(self.out, URL, {'/legal/': 20})
        self.assertEqual([m for f, m in warnings if f == 'about/index.html'], [THIN])

    def test_a_minimum_above_the_words_still_warns_with_that_minimum(self):
        _, warnings = check_site.run_checks(self.out, URL, {'/about/': 100})
        self.assertEqual(warnings, [('about/index.html', 'thin content: 18 words in <main> (< 100)')])

    def test_a_bad_table_is_an_error_of_site_json(self):
        errors, warnings = check_site.run_checks(self.out, URL, {'/': 20})
        self.assertEqual(warnings, [])
        self.assertEqual([f for f, _ in errors], ['src/data/site.json'])

    def test_the_build_reads_the_table_from_site_json(self):
        root = Path(self._tmp.name) / 'with-table'
        shutil.copytree(self.root, root)
        shutil.rmtree(root / 'dist')
        site_path = root / 'src' / 'data' / 'site.json'
        site = json.loads(site_path.read_text(encoding='utf-8'))
        site['min_words_by_path'] = {'/about/': 999}
        site_path.write_text(json.dumps(site), encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            ok = build.build(root)
        self.assertFalse(ok)
        self.assertIn('min_words_by_path', printed.getvalue())

    def test_a_bad_table_leaves_the_default_minimum(self):
        for table in ([60], {'/about/': '15'}, 'x'):
            with self.subTest(table=table):
                self.assertEqual(check_site.min_words_for('about/index.html', table), check_site.MIN_WORDS_INDEXABLE)

    def test_the_readiness_report_uses_it_in_the_preview_and_in_production(self):
        for mode in ('starter', 'production'):
            with self.subTest(mode=mode):
                root = Path(self._tmp.name) / mode
                shutil.copytree(self.root, root)
                page = root / 'src' / 'pages' / 'about' / 'index.html'
                text = re.sub(r'(<h1>.*?</h1>)(<p>.*?</p>)+(<h2>)', r'\1<p>A short page.</p>\3',
                              page.read_text(encoding='utf-8'), count=1, flags=re.S)
                fixtures.write(root, 'src/pages/about/index.html', text)
                site_path = root / 'src' / 'data' / 'site.json'
                site = {**json.loads(site_path.read_text(encoding='utf-8')), 'project_mode': mode}
                for table, thin in ((None, True), ({'/about/': 15}, False)):
                    fixtures.write(root, 'src/data/site.json', json.dumps({**site, 'min_words_by_path': table}))
                    report = json.dumps(readiness.create_readiness_report(root))
                    self.assertEqual('thin content: 18 words' in report, thin)


if __name__ == '__main__':
    unittest.main()
