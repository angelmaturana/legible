#!/usr/bin/env python3
"""The page-load tasks of the prepublication audit: heavy images, scripts and external resources."""
import contextlib
import io
import json
import os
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
import page_load  # noqa: E402
import readiness  # noqa: E402

LIMIT = page_load.IMAGE_MAX_KB * 1024
PHOTO = '<img src="/images/photo.jpg" alt="A photo" width="1200" height="630">'


class PageLoadProject(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        fixtures.make_clean_project(self.root)

    def edit(self, rel, old, new):
        path = self.root / rel
        text = path.read_text(encoding='utf-8')
        self.assertIn(old, text)
        fixtures.write(self.root, rel, text.replace(old, new, 1))

    def photo(self, size, rel='src/static/images/photo.jpg'):
        head = fixtures.jpeg_header(1200, 630)
        # Padding inside the scan, before the end marker: the optimiser drops what comes after it.
        fixtures.write_bytes(self.root, rel, head[:-2] + b'\x01' * (size - len(head)) + head[-2:])

    def in_page(self, body, page='index'):
        self.edit('src/pages/index.html' if page == 'index' else f'src/pages/{page}/index.html', '</main>', body + '</main>')

    def site_code(self, entries):
        path = self.root / 'src/data/site.json'
        config = json.loads(path.read_text(encoding='utf-8'))
        fixtures.write(self.root, 'src/data/site.json', json.dumps({**config, 'site_code': entries}))

    def findings(self):
        with contextlib.redirect_stdout(io.StringIO()):
            build.build(self.root, no_validate=True, minify=True)
        found = check_site.prelaunch_findings(self.root, self.root / 'dist')
        return [f for f in found if f[1].startswith(page_load.PREFIXES)]


class TestHeavyImages(PageLoadProject):
    def test_the_limit_itself_is_accepted_and_one_byte_more_is_not(self):
        self.in_page(PHOTO)
        self.photo(LIMIT)
        self.assertEqual(self.findings(), [])
        self.photo(LIMIT + 1)
        found = self.findings()
        self.assertEqual([f[0] for f in found], ['src/static/images/photo.jpg'])
        self.assertIn('201 KB, over 200 KB; it slows down index.html', found[0][1])

    def test_one_task_per_image_with_every_page_that_shows_it(self):
        self.photo(LIMIT * 2)
        self.in_page(PHOTO)
        self.in_page(PHOTO.replace('/images', fixtures.CLEAN_SITE_URL + '/images'), 'about')
        found = self.findings()
        self.assertEqual(len(found), 1)
        self.assertIn('about/index.html, index.html', found[0][1])

    def test_an_image_no_page_shows_does_not_count(self):
        self.photo(LIMIT * 2)
        self.photo(LIMIT * 2, 'src/static/images/og-image.jpg')
        self.assertEqual(self.findings(), [])

    def test_srcset_css_style_and_names_with_spaces(self):
        self.photo(LIMIT * 2, 'src/static/images/my photo.jpg')
        for body in ('<img srcset="/images/a.jpg 480w, /images/my%20photo.jpg 1200w" alt="x">',
                     '<p style="background:url(/images/my%20photo.jpg)">x</p>'):
            with self.subTest(body=body):
                fixtures.make_clean_project(self.root)
                self.in_page(body)
                self.assertEqual([f[0] for f in self.findings()], ['src/static/images/my photo.jpg'])
        fixtures.make_clean_project(self.root)
        fixtures.write(self.root, 'src/css/site.css',
                       fixtures.FIXTURE_CSS + '\n.x{background:url("../images/my%20photo.jpg")}\n')
        self.assertIn('css/site.css', self.findings()[0][1])

    def test_srcset_however_it_is_laid_out(self):
        self.photo(LIMIT * 2)
        for srcset in ('/images/a.jpg 480w,\n    /images/photo.jpg 1200w', '\n  /images/a.jpg 480w,\n  /images/photo.jpg 1200w\n',
                       '/images/a.jpg 1x,/images/photo.jpg 2x', '/images/a.jpg, /images/photo.jpg 2x',
                       '/images/photo.jpg\t1200w', '/images/photo.jpg'):
            with self.subTest(srcset=srcset):
                fixtures.make_clean_project(self.root)
                self.in_page(f'<img srcset="{srcset}" alt="x">')
                self.assertEqual([f[0] for f in self.findings()], ['src/static/images/photo.jpg'])

    def test_a_comma_inside_a_srcset_address_does_not_split_it(self):
        page = page_load._Loads()
        page.feed('<img srcset="/i/w=480,q=80/a.jpg 480w, data:image/gif;base64,R0lGOD 2x">')
        self.assertEqual([url for url, _image in page.urls], ['/i/w=480,q=80/a.jpg', 'data:image/gif;base64,R0lGOD'])

    def test_image_set_with_plain_strings(self):
        self.photo(LIMIT * 2)
        fixtures.write(self.root, 'src/css/site.css', fixtures.FIXTURE_CSS
                       + '\n.x{background-image:image-set("/images/photo.jpg" type("image/jpeg") 1x, url("/images/a.jpg") 2x)}\n')
        self.assertEqual([f[0] for f in self.findings()], ['src/static/images/photo.jpg'])
        self.assertEqual(page_load.css_urls('image-set("a.webp" type("image/webp") 1x, url("b.jpg") 2x)'), ['b.jpg', 'a.webp'])

    def test_a_name_the_file_system_does_not_accept_is_not_an_error(self):
        fixtures.write(self.root, 'src/css/site.css',
                       fixtures.FIXTURE_CSS + '\n.x{background:url(/images/' + 'a' * 300 + '.jpg)}\n')
        self.assertEqual(self.findings(), [])


class TestScriptsAndExternalResources(PageLoadProject):
    def test_a_clean_site_has_no_task(self):
        self.assertEqual(self.findings(), [])

    def test_links_json_ld_and_data_addresses_do_not_count(self):
        self.in_page('<a href="https://maps.google.com/x">Map</a><script type="application/ld+json">{}</script>'
                     '<p style="background:url(data:image/gif;base64,R0lGOD)">x</p>')
        self.assertEqual(self.findings(), [])

    def test_each_kind_of_script(self):
        for body, text in (('<script>var a=1</script>', 'a <script> written in the page'),
                           ('<script type="module" src="/js/a.js"></script>', '/js/a.js'),
                           ('<button onclick="go()">x</button>', 'an onclick attribute'),
                           ('<a href="javascript:go()">x</a>', 'a javascript: address')):
            with self.subTest(body=body):
                fixtures.make_clean_project(self.root)
                self.in_page(body)
                found = self.findings()
                self.assertEqual(len(found), 1, found)
                self.assertEqual(found[0][:2], ('src/pages/index.html', f'{page_load.SCRIPT} {text}, in index.html'))

    def test_each_kind_of_external_resource(self):
        for body in ('<iframe src="https://other.net/map" title="x"></iframe>',
                     '<img src="//other.net/a.jpg" alt="x" width="1" height="1">',
                     '<video poster="https://other.net/a.jpg"></video>',
                     '<style>@import "https://other.net/a.css";</style>',
                     '<p style="background:url(\'https://other.net/a.png\')">x</p>'):
            with self.subTest(body=body):
                fixtures.make_clean_project(self.root)
                self.in_page(body)
                found = self.findings()
                self.assertEqual(len(found), 1, found)
                self.assertIn(f'{page_load.EXTERNAL} the browser contacts other.net', found[0][1])

    def test_a_font_in_the_layout_is_one_task_for_the_whole_site(self):
        self.edit('src/layout.html', '</head>',
                  '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter"></head>')
        found = self.findings()
        self.assertEqual([f[0] for f in found], ['src/layout.html'])
        self.assertIn('fonts.googleapis.com', found[0][1])
        self.assertIn('and 1 more', found[0][1])

    def test_an_external_script_is_also_an_external_resource(self):
        self.edit('src/layout.html', '</head>',
                  '<script async src="https://www.googletagmanager.com/gtag/js?id=G-1"></script></head>')
        found = self.findings()
        self.assertEqual([f[0] for f in found], ['src/layout.html'] * 2)
        self.assertIn(f'{page_load.SCRIPT} a script from www.googletagmanager.com', found[0][1])
        self.assertIn(f'{page_load.EXTERNAL} the browser contacts www.googletagmanager.com', found[1][1])
        self.assertIn('privacy policy', found[1][2])

    def test_the_file_named_is_the_one_to_edit(self):
        script = '<script>var a=1</script>'
        self.edit('src/partials/footer.html', '</footer>', script + '</footer>')
        self.assertEqual([f[0] for f in self.findings()], ['src/partials/footer.html'])
        fixtures.make_clean_project(self.root)
        self.in_page(script)
        self.in_page(script, 'about')
        self.assertEqual([f[0] for f in self.findings()], ['src/'], 'in two pages, and in no shared file')

    def test_a_script_that_holds_data_does_not_count(self):
        for kind in ('importmap', 'speculationrules', 'application/json', 'application/ld+json', 'text/template'):
            with self.subTest(kind=kind):
                page = page_load._Loads()
                page.feed(f'<script type="{kind}">x</script>')
                self.assertEqual(page.inline, set())
        for kind in ('', 'module', 'text/javascript', 'Application/X-JavaScript', 'text/javascript; charset=utf-8'):
            with self.subTest(kind=kind):
                page = page_load._Loads()
                page.feed(f'<script type="{kind}">x</script>')
                self.assertEqual(len(page.inline), 1)

    def test_an_import_with_no_space(self):
        for rule in ('@import"https://other.net/f.css";', "@import'https://other.net/f.css';"):
            with self.subTest(rule=rule):
                fixtures.write(self.root, 'src/css/site.css', rule + '\n' + fixtures.FIXTURE_CSS)
                self.assertEqual([(f[0], 'other.net' in f[1]) for f in self.findings()], [('src/css/site.css', True)])

    def test_a_font_in_the_stylesheet(self):
        fixtures.write(self.root, 'src/css/site.css', fixtures.FIXTURE_CSS
                       + '\n/* url(https://comment.net/a) */\n@font-face{font-family:X;src:url(https://fonts.gstatic.com/x.woff2)}\n')
        self.assertEqual([(f[0], 'fonts.gstatic.com' in f[1]) for f in self.findings()], [('src/css/site.css', True)])


class TestAuthorisedScripts(PageLoadProject):
    """`site_code` of site.json: the scripts that the owner asked for."""

    def setUp(self):
        super().setUp()
        fixtures.write(self.root, 'src/static/js/search.js', 'var a = 1;\n')
        self.entry = {'file': '/js/search.js', 'reason': 'The owner wants a search box'}

    def messages(self):
        return [message for _file, message, _action in self.findings()]

    def readiness(self):
        return readiness.create_readiness_report(self.root)

    def test_an_authorised_script_is_one_line_of_the_report_and_no_task(self):
        self.in_page('<script src="/js/search.js" defer></script>')
        self.in_page('<script src="../js/search.js?v=2" defer></script>', 'about')
        self.site_code([self.entry])
        self.assertEqual(self.findings(), [])
        report = self.readiness()
        self.assertEqual(report['content']['authorised_scripts'], [self.entry])
        self.assertIn('1 script authorised in src/data/site.json', readiness.format_readiness_report(report))

    def test_without_the_list_the_report_is_the_one_of_always(self):
        report = self.readiness()
        self.assertEqual(report['content']['authorised_scripts'], [])
        self.assertNotIn('Site code', readiness.format_readiness_report(report))

    def test_a_script_that_is_not_in_the_list_is_a_task_that_says_where_to_write_it(self):
        fixtures.write(self.root, 'src/static/js/other.js', 'var b = 1;\n')
        self.in_page('<script src="/js/search.js"></script><script src="/js/other.js"></script>')
        self.site_code([self.entry])
        (file, message, action), = self.findings()
        self.assertEqual(file, 'src/pages/index.html')
        self.assertIn('/js/other.js', message)
        self.assertIn('"site_code" of src/data/site.json', action)

    def test_external_and_inline_scripts_cannot_be_authorised(self):
        self.in_page('<script src="https://cdn.other.net/js/search.js"></script><script>var a=1</script>'
                     '<p onclick="a()">x</p>')
        self.site_code([self.entry, {'file': 'https://cdn.other.net/js/search.js', 'reason': 'x'},
                        {'file': '//cdn.other.net/js/search.js', 'reason': 'x'}])
        messages = self.messages()
        self.assertEqual(sum(m.startswith(page_load.SCRIPT) for m in messages), 3)
        self.assertEqual(sum(m.startswith(page_load.EXTERNAL) for m in messages), 1)
        self.assertEqual(sum('has no "file"' in m for m in messages), 2)

    def test_an_entry_without_a_reason_authorises_nothing(self):
        self.in_page('<script src="/js/search.js"></script>')
        for entry in ({'file': '/js/search.js'}, {'file': '/js/search.js', 'reason': '  '}):
            with self.subTest(entry=entry):
                self.site_code([entry])
                messages = self.messages()
                self.assertIn('site code: /js/search.js has no "reason"', messages)
                self.assertEqual(sum(m.startswith(page_load.SCRIPT) for m in messages), 1)

    def test_a_script_no_page_loads_is_reported(self):
        self.site_code([self.entry])
        self.assertEqual(self.messages(), ['site code: no public page loads /js/search.js'])

    def test_a_badly_written_list_is_reported_and_never_breaks_the_report(self):
        for value in ('/js/search.js', {'file': '/js/search.js'}, 3, [None], ['/js/search.js'], [{'file': 7}]):
            with self.subTest(value=value):
                self.site_code(value)
                message, = self.messages()
                self.assertTrue(message.startswith(page_load.SITE_CODE), message)


class TestTheyNeverBlock(PageLoadProject):
    def test_conditional_in_readiness_and_the_strict_build_still_passes(self):
        self.photo(LIMIT * 2)
        self.in_page(PHOTO + '<script>var a=1</script><iframe src="https://other.net/" title="x"></iframe>')
        self.site_code([{'file': '/js/gone.js', 'reason': 'It was used once'}])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(build.build(self.root, strict=True, minify=True))
        report = readiness.create_readiness_report(self.root, strict=True, minify=True)
        items = [i for i in report['content']['findings'] if i['message'].startswith(page_load.PREFIXES)]
        self.assertEqual([i['severity'] for i in items], ['conditional'] * 4)
        text = readiness.format_readiness_report(report)
        for prefix in page_load.PREFIXES:
            self.assertIn(prefix, text)


if __name__ == '__main__':
    unittest.main()
