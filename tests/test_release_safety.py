"""Release-hardening tests for destructive output paths and source symlink boundaries.

Run with: python3 -B -m unittest tests.test_release_safety
"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'legible'))
sys.path.insert(0, str(HERE))
import build  # noqa: E402
import check_site  # noqa: E402
import common  # noqa: E402
import fixtures  # noqa: E402


class TestBuildOutputSafety(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()

    def assert_aborted_without_touching(self, output, sentinel):
        with self.assertRaises(common.BuildError) as caught:
            build.check_out_dir(output, self.root)
        self.assertEqual(caught.exception.label, 'BUILD ABORTED')
        self.assertTrue(sentinel.exists(), 'the protected file must remain untouched')
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'keep me')

    def test_existing_project_directories_are_not_disposable_output(self):
        for name in ('src', 'legible', 'tests', 'docs', '.git'):
            with self.subTest(name=name):
                folder = self.root / name
                folder.mkdir()
                sentinel = folder / 'keep.txt'
                sentinel.write_text('keep me', encoding='utf-8')
                self.assert_aborted_without_touching(folder, sentinel)

    def test_existing_custom_folder_inside_project_is_protected(self):
        folder = self.root / 'release-output'
        folder.mkdir()
        sentinel = folder / 'keep.txt'
        sentinel.write_text('keep me', encoding='utf-8')
        self.assert_aborted_without_touching(folder, sentinel)

    def test_new_dedicated_folder_inside_project_is_allowed(self):
        build.check_out_dir(self.root / 'release-output', self.root)
        self.assertFalse((self.root / 'release-output').exists())

    def test_dist_and_dev_dist_are_allowed(self):
        for name in ('dist', '.dev-dist'):
            folder = self.root / name
            folder.mkdir()
            build.check_out_dir(folder, self.root)

    def test_external_output_directory_is_allowed(self):
        external = Path(self.temp.name) / 'external-output'
        external.mkdir()
        build.check_out_dir(external, self.root)

    def test_output_symlink_is_rejected_without_touching_target(self):
        external = Path(self.temp.name) / 'external'
        external.mkdir()
        sentinel = external / 'keep.txt'
        sentinel.write_text('keep me', encoding='utf-8')
        link = self.root / 'dist-link'
        try:
            link.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'symlinks are unavailable: {exc}')
        self.assert_aborted_without_touching(link, sentinel)

    def test_intermediate_symlink_is_rejected_without_touching_target(self):
        dist = self.root / 'dist'
        dist.mkdir()
        external = Path(self.temp.name) / 'external'
        external.mkdir()
        sentinel = external / 'keep.txt'
        sentinel.write_text('keep me', encoding='utf-8')
        link = dist / 'redirect'
        try:
            link.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'symlinks are unavailable: {exc}')
        self.assert_aborted_without_touching(link / 'nested', sentinel)

    def test_an_output_parent_of_the_project_is_rejected(self):
        with self.assertRaises(common.BuildError):
            build.check_out_dir(self.root.parent, self.root)

    def test_non_directory_output_file_is_rejected(self):
        output = self.root.parent / 'output-file'
        output.write_text('keep me', encoding='utf-8')
        sentinel = output
        with self.assertRaises(common.BuildError):
            build.check_out_dir(output, self.root)
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'keep me')

    def test_cleanup_unlinks_symlink_entries_without_deleting_their_targets(self):
        project = fixtures.make_clean_project(self.root)
        dist = project / 'dist'
        dist.mkdir()
        external = Path(self.temp.name) / 'external-output'
        external.mkdir()
        sentinel = external / 'keep.txt'
        sentinel.write_text('keep me', encoding='utf-8')
        link = dist / 'redirect'
        try:
            link.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'symlinks are unavailable: {exc}')

        with contextlib.redirect_stdout(io.StringIO()):
            result = build.build(project, out_dir=dist, no_validate=True)
        self.assertTrue(result)
        self.assertFalse(link.exists())
        self.assertFalse(link.is_symlink())
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'keep me')


    def test_build_rejects_a_symlinked_static_source_directory(self):
        project = fixtures.make_clean_project(self.root)
        static = project / 'src' / 'static'
        moved = project / 'src' / 'static-original'
        dist = project / 'dist'
        dist.mkdir()
        old_output = dist / 'previous-build.txt'
        old_output.write_text('previous build', encoding='utf-8')
        static.rename(moved)
        external = Path(self.temp.name) / 'external-static'
        external.mkdir()
        sentinel = external / 'keep.txt'
        sentinel.write_text('keep me', encoding='utf-8')
        try:
            static.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'symlinks are unavailable: {exc}')
        with self.assertRaises(common.BuildError):
            build._prepare_output(project, dist, True)
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'keep me')
        self.assertEqual(old_output.read_text(encoding='utf-8'), 'previous build',
                         'a source preflight failure must preserve the previous build')


class TestTextFilesFromWindows(unittest.TestCase):
    """A file in the old Windows encoding is named in the error; the invisible mark (BOM) of others is no error."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = fixtures.make_clean_project(Path(temp.name) / 'project')

    def call(self, function, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = function(*args)
        return code, out.getvalue() + err.getvalue()

    def test_a_file_that_is_not_utf8_is_named(self):
        for rel in ('src/pages/index.html', 'src/css/site.css'):
            with self.subTest(file=rel):
                path = self.root / rel
                good = path.read_bytes()
                path.write_bytes(good + '<!-- año -->'.encode('cp1252'))
                results = [self.call(build.run, self.root, [])]
                with mock.patch.object(check_site, 'REPO', self.root):
                    results.append(self.call(check_site.main, ['--prelaunch']))
                for code, text in results:
                    self.assertEqual(code, 1)
                    self.assertIn(f'{path} is not saved as UTF-8', text)
                path.write_bytes(good)

    def test_a_utf8_file_with_the_invisible_mark_is_read_like_any_other(self):
        for rel in ('src/pages/index.html', 'src/css/site.css', 'src/data/site.json', 'src/layout.html',
                    'src/static/robots.txt'):
            path = self.root / rel
            path.write_bytes(b'\xef\xbb\xbf' + path.read_bytes())
        code, text = self.call(build.run, self.root, ['--strict'])
        self.assertEqual(code, 0, text)
        for path in (self.root / 'dist').rglob('*'):
            if path.suffix in ('.html', '.css', '.txt'):
                self.assertNotIn(b'\xef\xbb\xbf', path.read_bytes(), path.name)


class TestAFailedBuildKeepsThePreviousOne(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = fixtures.make_clean_project(Path(temp.name) / 'project')
        self.dist = self.root / 'dist'
        self.assertTrue(self.build()[0])
        self.before = self.output()

    def build(self, **options):
        report = io.StringIO()
        with contextlib.redirect_stdout(report):
            return build.build(self.root, no_validate=True, **options), report.getvalue()

    def output(self):
        return {path.relative_to(self.dist).as_posix(): path.read_bytes()
                for path in self.dist.rglob('*') if path.is_file()}

    def test_a_build_that_stops_half_way(self):
        about = 'src/pages/zz/index.html'
        for rel, text in ((about, fixtures.page('Last', '{{no_such_marker}}')),
                          (about, fixtures.page('Last', '<script type="application/ld+json">{</script>')),
                          ('src/static/llms.txt', '{{no_such_marker}}')):
            with self.subTest(file=rel, text=text[-60:]):
                path = self.root / rel
                old = path.read_bytes() if path.exists() else None
                fixtures.write(self.root, rel, text)
                with self.assertRaises(common.BuildError):
                    self.build()
                self.assertEqual(self.output(), self.before)
                path.unlink() if old is None else path.write_bytes(old)

    def test_a_static_file_that_cannot_be_read(self):
        fixtures.write_bytes(self.root, 'src/static/notes.txt', b'\xff\xfe\xff')
        with self.assertRaises(UnicodeDecodeError):
            self.build()
        self.assertEqual(self.output(), self.before)

    def test_a_page_without_title(self):
        home = self.root / 'src' / 'pages' / 'index.html'
        home.write_text(home.read_text(encoding='utf-8').replace('title:', 'titel:', 1), encoding='utf-8')
        done, report = self.build()
        self.assertFalse(done)
        self.assertIn('not changed', report)
        self.assertEqual(self.output(), self.before)

    def test_a_good_build_leaves_nothing_of_the_previous_one(self):
        (self.dist / 'old').mkdir()
        (self.dist / 'old' / 'index.html').write_text('old', encoding='utf-8')
        folder = self.dist.stat().st_ino
        self.assertTrue(self.build()[0])
        self.assertEqual(self.output(), self.before)
        self.assertFalse((self.dist / 'old').exists())
        self.assertEqual(self.dist.stat().st_ino, folder, 'the folder itself must stay: it may be a mount point')

    def test_the_findings_of_the_validator_do_not_hold_the_output_back(self):
        home = self.root / 'src' / 'pages' / 'index.html'
        home.write_text(home.read_text(encoding='utf-8').replace('</main>', '<a href="/missing/">x</a></main>'),
                        encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(build.build(self.root))
        self.assertIn(b'/missing/', self.output()['index.html'])


class TestPageSourceSymlinkSafety(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        pages = self.root / 'src' / 'pages'
        (pages / 'blog').mkdir(parents=True)
        (pages / 'blog' / 'index.html').write_text('<main>Blog index</main>', encoding='utf-8')
        self.external = Path(self.temp.name) / 'external-pages'
        self.external.mkdir()
        (self.external / 'keep.txt').write_text('keep me', encoding='utf-8')

    def test_build_rejects_a_symlinked_pages_directory(self):
        pages = self.root / 'src' / 'pages'
        moved = self.root / 'src' / 'pages-original'
        pages.rename(moved)
        try:
            pages.symlink_to(self.external, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'symlinks are unavailable: {exc}')
        with self.assertRaises(common.BuildError):
            build._discover_pages(self.root)
        self.assertEqual((self.external / 'keep.txt').read_text(encoding='utf-8'), 'keep me')

    def test_build_rejects_a_symlinked_page_directory(self):
        pages = self.root / 'src' / 'pages'
        blog = pages / 'blog'
        blog.rename(pages / 'blog-original')
        try:
            blog.symlink_to(self.external, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'symlinks are unavailable: {exc}')
        with self.assertRaises(common.BuildError):
            build._discover_pages(self.root)
        self.assertEqual((self.external / 'keep.txt').read_text(encoding='utf-8'), 'keep me')


if __name__ == '__main__':
    unittest.main()


class TestDistributedScripts(unittest.TestCase):
    """The documentation runs `./legible/build.sh`; Git must record it as executable."""

    def test_build_sh_is_executable_in_the_git_index(self):
        import shutil
        import subprocess
        repo = HERE.parent
        if shutil.which('git') is None or not (repo / '.git').exists():
            self.skipTest('not a Git checkout: file modes come from the archive')
        result = subprocess.run(['git', 'ls-files', '-s', 'legible/build.sh'], cwd=repo,
                                capture_output=True, text=True, check=False)
        if result.returncode != 0 or not result.stdout:
            self.skipTest('Git could not read the index')
        self.assertTrue(result.stdout.startswith('100755 '),
                        f'legible/build.sh must be committed with mode 100755, got: {result.stdout.split()[0]}')
