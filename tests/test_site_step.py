#!/usr/bin/env python3
"""`tools/after_build.py`: the last step of its own that a site may add to its build (standard library only)."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
os.environ.pop('SITE_URL', None)
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / 'legible'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import dev  # noqa: E402
import fixtures  # noqa: E402

HEAD = 'import os, sys\nfrom pathlib import Path\nout = Path(sys.argv[1])\n'


class TestSiteStep(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = fixtures.make_clean_project(Path(tmp.name) / 'a site with spaces')

    def step(self, code):
        fixtures.write(self.root, build.AFTER_BUILD, HEAD + code)

    def build(self, **options):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            ok = build.build(self.root, **options)
        return ok, out.getvalue()

    def dist(self):
        return {p.relative_to(self.root / 'dist').as_posix(): p.read_bytes()
                for p in (self.root / 'dist').rglob('*') if p.is_file()}

    def test_a_site_without_the_step_starts_no_process(self):
        with mock.patch.object(build.subprocess, 'run') as run:
            build.run_site_step(self.root, self.root / 'dist', '', False)
        run.assert_not_called()

    def test_it_changes_the_finished_site_and_the_validator_accepts_it(self):
        self.step("page = out / 'index.html'\n"
                  "text = page.read_text(encoding='utf-8')\n"
                  "assert (out / 'sitemap.xml').is_file() and (out / 'llms.txt').is_file()\n"
                  "page.write_text(text.replace('More information', 'Más información'), encoding='utf-8')\n"
                  "(out / 'extra.txt').write_text('made by the site', encoding='utf-8')\n")
        ok, text = self.build(strict=True)
        self.assertTrue(ok, text)
        self.assertIn('Más información', self.dist()['index.html'].decode('utf-8'))
        self.assertEqual(self.dist()['extra.txt'], b'made by the site')
        self.assertFalse((self.root / 'src' / 'extra.txt').exists())

    def test_it_receives_the_address_and_the_minification_and_runs_in_the_project(self):
        self.step("(out / 'seen.txt').write_text('|'.join((os.environ['LEGIBLE_SITE_URL'], "
                  "os.environ['LEGIBLE_MINIFY'], Path.cwd().name)), encoding='utf-8')\n")
        for minify, expected in ((True, 'true'), (False, 'false')):
            with self.subTest(minify=minify):
                self.assertTrue(self.build(minify=minify)[0])
                self.assertEqual(self.dist()['seen.txt'].decode('utf-8'),
                                 f'{fixtures.CLEAN_SITE_URL}|{expected}|a site with spaces')

    def test_when_it_fails_the_build_fails_with_its_message_and_dist_stays(self):
        self.assertTrue(self.build()[0])
        before = self.dist()
        self.step("(out / 'index.html').unlink()\nsys.exit('falta la foto del menú')\n")
        try:
            ok, text = self.build()
        except build.BuildError as exc:
            ok, text = False, str(exc)
        self.assertFalse(ok)
        self.assertIn('tools/after_build.py failed (exit code 1): falta la foto del menú', text)
        self.assertEqual(self.dist(), before)

    def test_a_silent_failure_is_still_a_failure(self):
        self.step('sys.exit(3)\n')
        with self.assertRaisesRegex(build.BuildError, r'exit code 3\): it printed no message'):
            build.run_site_step(self.root, self.root, '', False)

    def test_the_validator_reads_what_it_leaves(self):
        self.step("page = out / 'index.html'\n"
                  "text = page.read_text(encoding='utf-8')\n"
                  "page.write_text(text.replace('</main>', '<a href=\"/nowhere/\">x</a></main>'), encoding='utf-8')\n")
        ok, text = self.build()
        self.assertFalse(ok)
        self.assertIn('broken internal link: /nowhere/', text)

    def test_it_does_not_run_when_a_page_has_errors(self):
        self.step("(Path.cwd() / 'ran.txt').write_text('x')\n")
        fixtures.write(self.root, 'src/pages/about/index.html', 'no front matter')
        with contextlib.suppress(build.BuildError):
            self.assertFalse(self.build()[0])
        self.assertFalse((self.root / 'ran.txt').exists())

    def test_its_modules_leave_no_bytecode_in_tools(self):
        fixtures.write(self.root, 'tools/helper.py', "TEXT = 'x'\n")
        self.step("import helper\n(out / 'extra.txt').write_text(helper.TEXT)\n")
        self.assertTrue(self.build()[0])
        self.assertEqual(sorted(p.name for p in (self.root / 'tools').iterdir()), ['after_build.py', 'helper.py'])

    def test_the_development_server_watches_tools_too(self):
        self.step('')
        class Stop(Exception):
            pass
        edits = iter([lambda: None, lambda: os.utime(self.root / build.AFTER_BUILD, (1, 1))])

        def tick(_seconds):
            next(edits)()

        def changed():
            raise Stop
        with mock.patch.object(dev, 'REPO', self.root), mock.patch.object(dev.time, 'sleep', tick), \
                self.assertRaises(Stop):
            dev.watch_sources(changed, debounce=0)


if __name__ == '__main__':
    unittest.main()
