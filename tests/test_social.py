"""The social card of a page: `type`, `published`, `image` and `image_alt` of the front matter (legible/social.py)."""
import contextlib
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / 'legible'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import check_site  # noqa: E402
import fixtures  # noqa: E402
import new_page_kit as kit  # noqa: E402
import social  # noqa: E402

URL = fixtures.CLEAN_SITE_URL
GENERAL = {'og:type': 'website', 'og:image': f'{URL}/images/og-image.jpg', 'og:image:type': 'image/jpeg',
           'og:image:width': '1200', 'og:image:height': '630', 'og:image:alt': 'Fixture Site',
           'twitter:image': f'{URL}/images/og-image.jpg'}
CARD_LINES = (('property="og:type" content="website">', 'property="og:type" content="{{page_type}}">\n{{article_dates}}'),
              ('property="og:image" content="{{site_url}}/images/og-image.jpg"', 'property="og:image" content="{{page_image}}"'),
              ('content="image/jpeg"', 'content="{{page_image_type}}"'),
              ('{{og_image_width}}', '{{page_image_width}}'), ('{{og_image_height}}', '{{page_image_height}}'),
              ('og:image:alt" content="{{site_name}}"', 'og:image:alt" content="{{page_image_alt}}"'),
              ('twitter:image" content="{{site_url}}/images/og-image.jpg"', 'twitter:image" content="{{page_image}}"'))


class CardCase(unittest.TestCase):
    """The clean project; its layout is the one from before these keys, until `new_layout` updates it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = kit.project(tmp.name)

    def new_layout(self):
        path = self.root / 'src/layout.html'
        text = path.read_text(encoding='utf-8')
        for old, new in CARD_LINES:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        path.write_text(text, encoding='utf-8')

    def front(self, *lines, page='about'):
        path = self.root / f'src/pages/{page}/index.html'
        text = path.read_text(encoding='utf-8')
        path.write_text(text.replace('updated:', '\n'.join((*lines, 'updated:')), 1), encoding='utf-8')

    def image(self, name, data):
        fixtures.write_bytes(self.root, f'src/static/images/{name}', data)

    def build(self, strict=True):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok = build.build(self.root, strict=strict)
        self.assertTrue(ok, out.getvalue())

    def metas(self, page='about'):
        return check_site.parse_page(self.root / 'dist' / page / 'index.html').metas

    def card(self, page='about'):
        metas = self.metas(page)
        return {key: metas.get(key) for key in GENERAL}

    def error(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(build.BuildError) as caught:
            build.build(self.root)
        return str(caught.exception)

    def tasks(self):
        found = check_site.prelaunch_findings(self.root, self.root / 'dist')
        return [f for f in found if f[1].startswith(social.UNUSED_CARD)]


class TestPageCard(CardCase):
    def setUp(self):
        super().setUp()
        self.new_layout()

    def test_a_page_that_declares_nothing_has_the_general_card(self):
        self.build()
        for page in ('.', 'about'):
            self.assertEqual(self.card(page), GENERAL)
            self.assertFalse([key for key in self.metas(page) if key.startswith('article:')])

    def test_a_jpeg_and_a_png_of_the_page(self):
        # The PNG is small (and so not strict): the build optimises every PNG, which is slow for a large one.
        for name, data, kind, size in (('own.jpg', fixtures.jpeg_header(1600, 840), 'image/jpeg', ('1600', '840')),
                                       ('own.PNG', fixtures.png_header(120, 63), 'image/png', ('120', '63'))):
            with self.subTest(name=name):
                self.setUp()
                self.image(name, data)
                self.front('type: article', 'published: 2025-12-24', f'image: /images/{name}',
                           'image_alt: The "team" of {{site_name}}')
                self.build(strict=kind == 'image/jpeg')
                url = f'{URL}/images/{name}'
                self.assertEqual(self.card(), {
                    'og:type': 'article', 'og:image': url, 'og:image:type': kind, 'og:image:width': size[0],
                    'og:image:height': size[1], 'og:image:alt': 'The "team" of Fixture Site', 'twitter:image': url})
                self.assertEqual(self.metas()['article:published_time'], '2025-12-24')
                self.assertEqual(self.metas()['article:modified_time'], '2026-01-01')
                self.assertEqual(self.card('legal'), GENERAL)

    def test_the_alt_of_an_own_image_defaults_to_the_title(self):
        self.image('own.jpg', fixtures.jpeg_header(1200, 630))
        self.front('image: /images/own.jpg')
        self.build()
        self.assertEqual(self.metas()['og:image:alt'], fixtures.CLEAN_PAGES['about'][0])

    def test_an_article_without_published_has_no_invented_date(self):
        self.front('type: article')
        self.build()
        self.assertNotIn('article:published_time', self.metas())

    def test_the_markers_work_in_the_json_ld(self):
        self.image('own.jpg', fixtures.jpeg_header(1200, 630))
        self.front('image: /images/own.jpg')
        path = self.root / 'src/pages/about/index.html'
        path.write_text(path.read_text(encoding='utf-8').replace(
            '"dateModified"', '"image": "{{page_image}}", "dateModified"'), encoding='utf-8')
        self.build()
        self.assertIn(f'"image": "{URL}/images/own.jpg"', (self.root / 'dist/about/index.html').read_text(encoding='utf-8'))

    def test_a_wrong_value_stops_the_build_and_names_the_page(self):
        self.image('fake.png', fixtures.jpeg_header(1200, 630))
        self.image('own.webp', b'RIFF')
        for lines, message in (
                (['type: blog'], '"type" must be website or article'),
                (['type: article', 'published: 31/01/2026'], '"published" must be a date'),
                (['type: article', 'published: 2026-02-30'], '"published" must be a date'),
                (['published: 2026-01-31'], 'only applies to "type: article"'),
                (['image: /images/none.jpg'], 'does not exist in src/static/'),
                (['image: images/og-image.jpg'], 'starts with "/"'),
                (['image: https://other.test/a.jpg'], 'starts with "/"'),
                (['image: /images/../../data/site.jpg'], 'starts with "/"'),
                (['image: /images/own.webp'], 'must be a JPEG or a PNG'),
                (['image: /images/fake.png'], 'could not be measured')):
            with self.subTest(lines=lines):
                path = self.root / 'src/pages/about/index.html'
                before = path.read_text(encoding='utf-8')
                self.front(*lines)
                error = self.error()
                path.write_text(before, encoding='utf-8')
                self.assertIn('page /about/', error)
                self.assertIn(message, error)

    def test_an_article_of_new_page_is_published_as_an_article(self):
        code, _, err = kit.run(self.root, kit.article())
        self.assertEqual(code, 0, err)
        self.build()
        metas = self.metas('blog/choose-a-plumber')
        self.assertEqual((metas['og:type'], metas['article:published_time'], metas['article:modified_time']),
                         ('article', '2026-11-10', kit.TODAY))
        page = (self.root / 'dist/blog/choose-a-plumber/index.html').read_text(encoding='utf-8')
        self.assertIn('"datePublished": "2026-11-10"', page)

    def test_a_plain_page_of_new_page_declares_no_type(self):
        data = kit.article(kind='page')
        del data['published']
        self.assertEqual(kit.run(self.root, data)[0], 0)
        self.assertNotIn('\ntype:', (self.root / 'src/pages/blog/choose-a-plumber/index.html').read_text(encoding='utf-8'))


class TestValidator(CardCase):
    def setUp(self):
        super().setUp()
        self.new_layout()

    def warnings(self):
        errors, warnings = check_site.run_checks(self.root / 'dist', URL)
        return errors, [w for w in warnings if 'og:image' in w[1]]

    def test_the_image_of_one_page_is_measured(self):
        self.image('small.jpg', fixtures.jpeg_header(600, 600))
        self.front('image: /images/small.jpg')
        self.build(strict=False)
        self.assertEqual(self.warnings(), ([], [('about/index.html', 'og:image is 600x600: use at least 1200 px wide '
                                                                     'and a 1.91:1 ratio (1200x630)')]))

    def test_the_declared_size_must_be_the_real_one(self):
        self.image('own.jpg', fixtures.jpeg_header(1600, 840))
        self.front('image: /images/own.jpg')
        self.build()
        (self.root / 'dist/images/own.jpg').write_bytes(fixtures.jpeg_header(1200, 630))
        self.assertEqual(self.warnings(), ([], [('about/index.html', 'og:image declares 1600x840, but the file is '
                                                                     f'1200x630: {URL}/images/own.jpg')]))

    def test_the_general_image_is_reported_once(self):
        self.build()
        (self.root / 'dist/images/og-image.jpg').write_bytes(fixtures.jpeg_header(1600, 840))
        self.assertEqual([w[0] for w in self.warnings()[1]], ['index.html'])


class TestOlderLayout(CardCase):
    """A site that keeps the layout it had: these keys were ignored and still are."""

    def test_the_keys_change_nothing_whatever_they_say(self):
        self.build()
        before = (self.root / 'dist/about/index.html').read_bytes()
        self.assertEqual(self.tasks(), [])
        self.front('type: service', 'published: soon', 'image: photo of the shop')
        self.build()
        self.assertEqual((self.root / 'dist/about/index.html').read_bytes(), before)

    def test_the_audit_says_that_the_layout_does_not_publish_them(self):
        self.front('type: article', 'image: /images/own.jpg')
        self.build()
        tasks = self.tasks()
        self.assertEqual([task[0] for task in tasks], ['src/layout.html'])
        self.assertIn('src/pages/about/index.html', tasks[0][1])
        self.assertIn('{{page_type}} and {{page_image}}', tasks[0][1])
        self.assertEqual(check_site.prelaunch_severity(tasks[0]), 'conditional')
        self.new_layout()
        self.assertEqual(self.tasks(), [])

    def test_the_audit_ignores_a_draft(self):
        self.front('type: article', 'publish: false', page='legal')
        with contextlib.redirect_stdout(io.StringIO()):
            build.build(self.root)
        self.assertEqual(self.tasks(), [])


class TestDocumentedLines(unittest.TestCase):
    def test_the_lines_to_copy_are_those_of_the_layout_that_ships(self):
        text = (REPO / 'DOCUMENTATION.md').read_text(encoding='utf-8')
        block = re.search(r'### Social card of a page.*?```html\n(.*?)```', text, re.S).group(1)
        layout = (REPO / 'tests/starter-src/layout.html').read_text(encoding='utf-8')
        self.assertEqual([ln for ln in block.splitlines() if ln not in map(str.strip, layout.splitlines())], [])


if __name__ == '__main__':
    unittest.main()
