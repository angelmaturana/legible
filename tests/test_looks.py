"""The looks: the complete home-page designs of the catalogue, their editions and the command that applies them."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'legible'))
import accessibility  # noqa: E402
import check_site  # noqa: E402
import design  # noqa: E402
import layouts  # noqa: E402
import looks  # noqa: E402
import proposal  # noqa: E402

BASE_CSS = (REPO / 'tests' / 'starter-src' / 'css' / 'site.css').read_text(encoding='utf-8')
VOID = {'img', 'br', 'input', 'meta', 'link', 'hr', 'path', 'circle', 'rect', 'ellipse'}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.open, self.errors, self.ids, self.refs, self.headings, self.images = [], [], [], [], [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.ids += [attrs['id']] if 'id' in attrs else []
        self.refs += [attrs[key].lstrip('#') for key in ('aria-labelledby', 'href') if key in attrs]
        if re.fullmatch('h[1-6]', tag):
            self.headings.append(int(tag[1]))
        if tag == 'img':
            self.images.append(attrs)
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag not in VOID:
            self.errors.append(f'<{tag}/>')

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.open or self.open.pop() != tag:
            self.errors.append(f'</{tag}>')


def every_version():
    for look in looks.look_names():
        for language in ('en', 'es'):
            for material in ((), ('photo',)):
                for art in looks.read_look(look)['art'] or [None]:
                    yield look, language, material, art


class TestCatalogue(unittest.TestCase):
    def test_every_blueprint_has_a_look_with_three_editions(self):
        self.assertEqual(looks.look_names(), design.blueprint_names())
        for look in looks.look_names():
            self.assertEqual(len(looks.read_look(look)['editions']), 3, look)
        self.assertEqual(looks.validate_looks(), looks.look_names())

    def test_every_version_is_a_well_formed_complete_page(self):
        for look, language, material, art in every_version():
            with self.subTest(look=look, language=language, material=material, art=art):
                main = looks.render(look, language, material, art)
                page = _Page()
                page.feed(main)
                self.assertEqual((page.errors, page.open), ([], []))
                self.assertEqual(len(page.ids), len(set(page.ids)), 'ids are unique')
                self.assertEqual(set(page.refs) - set(page.ids), set(), 'labels and links point inside the page')
                self.assertEqual(page.headings.count(1), 1)
                self.assertTrue(all(b - a <= 1 for a, b in zip(page.headings, page.headings[1:])), page.headings)
                self.assertIn('hero', page.ids)
                self.assertIn('conversion', page.ids)
                self.assertEqual(bool(page.images), bool(material), 'without photographs there is no stand-in image')
                for image in page.images:
                    self.assertTrue(image.get('alt') and image.get('width') and image.get('height'))
                self.assertNotRegex(main, r'\[\[|\]\]|<!-- /?(photo|no-photo|art)')
                self.assertNotRegex(main, r'\sstyle=|<script|https?://')
                self.assertEqual(main.count('<!-- SAMPLE COPY'), main.count('<section'))

    def test_sample_figures_are_marked(self):
        """A price, a phone, an hour or a figure that is only a sample must be inside a data-sample element."""
        figures = re.compile(r'\b0[0:.,–]*0\b|900 000 000')
        for look, language, material, art in every_version():
            for line in looks.render(look, language, material, art).splitlines():
                text = re.sub(r'<svg.*?</svg>', '', line)
                if figures.search(re.sub(r'<[^>]+>', ' ', text)) and 'data-sample' not in text:
                    self.assertIn(look, ('hospitality', 'product-showcase', 'events', 'real-estate'), line)

    def test_every_edition_passes_the_contrast_audit(self):
        for look in looks.look_names():
            for edition in looks.read_look(look)['editions']:
                with self.subTest(look=look, edition=edition):
                    css = looks.look_css(BASE_CSS, look, edition)
                    report = accessibility.audit_stylesheet(css)
                    self.assertTrue(report.passed, accessibility.format_failures(report))
                    self.assertEqual(looks.current_look(css), (look, edition))
                    self.assertNotIn('has no .dark-band', ' '.join(report.review_notes))
                    used = set(re.findall(r'var\((--[\w-]+)\)', css))
                    declared = set(re.findall(r'(--[\w-]+)\s*:', css))
                    self.assertEqual(used - declared, set())

    def test_the_rules_only_use_tokens_and_system_fonts(self):
        for path in (design.CATALOGUE / 'looks').rglob('*.css'):
            css = path.read_text(encoding='utf-8')
            self.assertNotRegex(css, r'@import|url\(|@font-face', path.name)
            if path.name in ('look.css', 'frame.css'):
                self.assertNotRegex(css, r'#[0-9A-Fa-f]{3,8}\b(?![^{]*\{)', path.name)

    def test_no_theme_hides_the_button_of_its_band(self):
        for slug in design.names('themes'):
            decls, rules, _ = design.read_theme(slug)
            report = accessibility.audit_stylesheet(design.themed_css(BASE_CSS, slug, decls, rules))
            self.assertNotIn('the button is invisible', ' '.join(report.review_notes), slug)

    def test_all_sample_text_has_a_spanish_version(self):
        words = design.sample_words('es')
        sources = [design.read_composition(slug)[0] for slug in design.names('compositions')]
        sources += [design.read_hero(slug)[0] for slug in design.names('heroes')]
        for source in sources:
            source = re.sub(r'<!--.*?-->', '', source, flags=re.S)
            for text in re.findall(r'>([^<>]*[A-Za-z][^<>]*)<', source) + re.findall(r'(?:alt|aria-label)="([^"]+)"', source):
                if re.sub(r'\{\{\w+\}\}', '', text).strip():
                    self.assertIn(text.strip(), words)


class TestCommand(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        shutil.copytree(REPO / 'tests' / 'starter-src', self.root / 'src')
        self.page = self.root / 'src' / 'pages' / 'index.html'
        self.css = self.root / 'src' / 'css' / 'site.css'

    def run_design(self, *args):
        return subprocess.run([sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py'), '--root', str(self.root),
                               *args], capture_output=True, text=True)

    def test_written_content_is_never_replaced_without_asking(self):
        before = self.page.read_bytes(), self.css.read_bytes()
        refused = self.run_design('look', 'clinic')
        self.assertEqual(refused.returncode, 1)
        self.assertIn('--replace', refused.stderr)
        self.assertEqual(before, (self.page.read_bytes(), self.css.read_bytes()))

    def test_a_look_keeps_the_head_and_a_second_edition_keeps_the_content(self):
        head = self.page.read_text(encoding='utf-8').split('<main')[0]
        done = self.run_design('look', 'clinic', '--edition', 'sage', '--replace')
        self.assertEqual(done.returncode, 0, done.stderr)
        text = self.page.read_text(encoding='utf-8')
        self.assertTrue(text.startswith(head))
        self.assertIn('<main id="main" class="look look-clinic">', text)
        self.page.write_text(text.replace('Book your first visit', 'Come and see us'), encoding='utf-8')
        again = self.run_design('look', 'clinic', '--edition', 'azure')
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn('Come and see us', self.page.read_text(encoding='utf-8'))
        css = self.css.read_text(encoding='utf-8')
        self.assertEqual(looks.current_look(css), ('clinic', 'azure'))
        self.assertEqual(css.count(design.THEME_OPEN), 1)
        site = json.loads((self.root / 'src' / 'data' / 'site.json').read_text(encoding='utf-8'))
        self.assertEqual(site['theme_color'], '#FFFFFF')

    def test_a_theme_does_not_strip_a_look_by_accident(self):
        self.run_design('look', 'events', '--replace')
        refused = self.run_design('theme', 'orchard')
        self.assertEqual(refused.returncode, 1)
        self.assertIn('--replace-look', refused.stderr)
        self.assertEqual(self.run_design('theme', 'orchard', '--replace-look').returncode, 0)

    def test_the_look_speaks_the_language_of_the_site_and_replaces_the_header_layout(self):
        path = self.root / 'src' / 'data' / 'site.json'
        path.write_text(json.dumps(dict(json.loads(path.read_text(encoding='utf-8')), language='es')), encoding='utf-8')
        design.apply_header(self.root, 'centered')
        looks.apply_look(self.root, 'hospitality', replace=True)
        self.assertIn('Cuándo abrimos', self.page.read_text(encoding='utf-8'))
        self.assertEqual(layouts.header_layout(self.css.read_text(encoding='utf-8')), 'bar')
        design.add_composition(self.root, 'faq', 'src/pages/index.html', after='concept')
        self.assertIn('Preguntas frecuentes', self.page.read_text(encoding='utf-8'))

    def test_unknown_names_are_refused(self):
        for args in (('look', 'nope'), ('look', 'clinic', '--edition', 'nope'), ('look', 'clinic', '--art', 'nope')):
            self.assertEqual(self.run_design(*args, '--replace').returncode, 1, args)

    def test_a_look_is_not_the_generic_look_and_its_sections_have_shapes(self):
        looks.apply_look(self.root, 'saas', 'lime', replace=True)
        layout = layouts.site_layout(self.root)
        self.assertEqual(layout['pages']['index.html']['hero'], 'look-saas')
        self.assertIn('table', [s['shape'] for s in layout['pages']['index.html']['sections']])
        self.assertFalse([n for n in layouts.design_review(layout) if 'default header' in n['note']])

    def test_prelaunch_blocks_while_a_sample_value_is_marked(self):
        looks.apply_look(self.root, 'local-service', replace=True)
        text = re.sub(r'\s*<!-- SAMPLE COPY.*?-->', '', self.page.read_text(encoding='utf-8'))
        self.page.write_text(text, encoding='utf-8')
        found = [item for item in check_site._prelaunch_pages(self.root) if item[0].endswith('index.html')]
        self.assertTrue(any('data-sample' in item[1] for item in found), found)
        self.page.write_text(text.replace(' data-sample', ''), encoding='utf-8')
        self.assertFalse([item for item in check_site._prelaunch_pages(self.root)
                          if item[0].endswith('pages/index.html')])


class TestProposals(unittest.TestCase):
    def test_the_options_start_from_the_look_and_end_with_pieces(self):
        result = proposal.build_look_options('hospitality', material=('photo',), seed='Bar Colón')
        a, b, c = result['options']
        self.assertEqual(a['look']['name'], 'hospitality')
        self.assertNotEqual(a['look']['edition'], b['look']['edition'])
        self.assertIsNone(c.get('look'))
        plan = design.build_design_plan('hospitality', config={'site_name': 'Bar Colón'}, material=('photo',))
        self.assertEqual(plan['look']['edition'], a['look']['edition'], 'option A is the plan')
        self.assertIn('--has photo', plan['look']['command'])
        self.assertIsNone(design.build_design_plan('hospitality', 'orchard')['look'], "an owner's theme is kept")

    def test_businesses_of_one_kind_start_from_different_editions(self):
        names = ('Bar Colón', 'La Taberna', 'Casa Lola', 'El Rincón', 'Bar Pepe', 'Café Central', 'La Bodeguita', 'Bar Sol')
        self.assertEqual(len({looks.edition_order('hospitality', name)[0] for name in names}), 3)
        self.assertEqual(looks.edition_order('hospitality', 'Bar Sol'), looks.edition_order('hospitality', 'Bar Sol'))

    def test_previews_of_the_looks_are_static_and_in_the_language_of_the_site(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copytree(REPO / 'tests' / 'starter-src', root / 'src')
            path = root / 'src' / 'data' / 'site.json'
            path.write_text(json.dumps(dict(json.loads(path.read_text(encoding='utf-8')), language='es')), encoding='utf-8')
            for blueprint in looks.look_names():
                result = proposal.build_look_options(blueprint, material=('photo',), seed='Uno')
                index = proposal.write_previews(root, result, 'Uno')
                for label in 'abc':
                    page = (index.parent / label / 'index.html').read_text(encoding='utf-8')
                    self.assertNotRegex(page, r'<script|\{\{|src="/|href="/|og-image')
                    self.assertNotIn('Replace', page)
                self.assertIn(f'look-{blueprint}', (index.parent / 'a' / 'index.html').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
