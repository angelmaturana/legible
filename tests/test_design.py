#!/usr/bin/env python3
"""Tests of `legible/design.py` and of the catalogue in `design/` (themes and section compositions).

    python3 -B -m unittest discover tests

The catalogue is held to the same rules as the base: every theme, with every composition on the home page, must
pass the stylesheet, accessibility and smoke tests of `test_site.py` (they run again here on a themed copy) and
the strict validator. Applying `terminal` gives back the base byte for byte.
"""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_site  # noqa: E402  (module import only: its test classes are not collected twice)

REPO = test_site.REPO
sys.path.insert(0, str(REPO / 'legible'))
import design  # noqa: E402

THEMES = design.names('themes')
COMPOSITIONS = design.names('compositions')
HOME = Path('src') / 'pages' / 'index.html'
SITE_FILES = ('src/css/site.css', 'src/data/site.json', 'src/layout.html', 'src/pages/index.html',
              'src/static/images/logo.svg')


def classes(text):
    return {c for value in re.findall(r'class="([^"]*)"', text) for c in value.split()}


def snapshot(root):
    return {rel: (root / rel).read_bytes() for rel in SITE_FILES}


class Designed(test_site.TemplateCopy):
    """A template copy with THEME applied and every composition added to the home page."""
    THEME = design.DEFAULT_THEME

    def setUp(self):
        super().setUp()
        design.apply_theme(self.root, self.THEME)
        for slug in COMPOSITIONS:
            design.add_composition(self.root, slug, HOME)


def designed(theme):
    """The stylesheet, accessibility and smoke tests of the base, run on `theme` plus every composition."""
    made = {}
    for base in (test_site.TestTemplateStylesheet, test_site.TestStylesheetAccessibility, test_site.TestSmoke):
        name = f'Test{base.__name__[4:]}With{theme.title().replace("-", "")}'
        made[name] = type(name, (base, Designed), {'THEME': theme, '__doc__': f'{base.__doc__} Theme: {theme}.'})
    return made


for _theme in THEMES:
    globals().update(designed(_theme))


class TestCatalogue(unittest.TestCase):
    """What every file of the catalogue must carry, read from the files themselves."""

    def test_the_default_theme_exists(self):
        self.assertIn(design.DEFAULT_THEME, THEMES)
        self.assertGreaterEqual(len(THEMES), 4)
        self.assertGreaterEqual(len(COMPOSITIONS), 10)

    def test_every_theme_has_its_header(self):
        for slug in THEMES:
            with self.subTest(theme=slug):
                fields = design.read_theme(slug)[2]
                for key in ('theme', 'summary', 'for', 'origin', 'fonts'):
                    self.assertTrue(fields.get(key), f'themes/{slug}.css: "{key}:" missing in the header')
                self.assertEqual(fields['theme'], slug)

    def test_every_theme_sets_every_token_of_the_default_one(self):
        """Otherwise a value of the previous theme would stay behind when the theme changes."""
        default = [n for n, _ in design.read_theme(design.DEFAULT_THEME)[0]]
        for slug in THEMES:
            with self.subTest(theme=slug):
                declared = [n for n, _ in design.read_theme(slug)[0]]
                self.assertEqual(sorted(set(default) - set(declared)), [])
                self.assertEqual(len(declared), len(set(declared)), 'a token is declared twice')

    def test_theme_rules_write_no_colour_and_no_font_name(self):
        for slug in THEMES:
            with self.subTest(theme=slug):
                rules = re.sub(r'/\*.*?\*/', '', design.read_theme(slug)[1], flags=re.S)
                self.assertNotRegex(rules, r'#[0-9A-Fa-f]{3,8}\b|\b(?:rgba?|hsla?|oklch|color-mix)\(')
                self.assertNotRegex(rules, r'font-family:(?!\s*var\()', 'fonts are tokens: use var(--font-*)')

    def test_only_the_default_theme_points_at_legible_and_the_rest_credit_their_origin(self):
        for slug in THEMES:
            with self.subTest(theme=slug):
                origin = design.read_theme(slug)[2]['origin']
                if slug != design.DEFAULT_THEME and 'Hallmark' in origin:
                    self.assertIn('MIT', origin)
                    self.assertIn('https://github.com/Nutlope/hallmark', origin)

    def test_every_composition_has_its_header_and_one_labelled_section(self):
        for slug in COMPOSITIONS:
            with self.subTest(composition=slug):
                text = (design.CATALOGUE / 'compositions' / f'{slug}.html').read_text(encoding='utf-8')
                fields = design.header(text)
                for key in ('composition', 'summary', 'use', 'avoid'):
                    self.assertTrue(fields.get(key), f'compositions/{slug}.html: "{key}:" missing in the header')
                self.assertEqual(fields['composition'], slug)
                html, _ = design.read_composition(slug)
                self.assertEqual(html.count('<section'), 1)
                self.assertIn(f'aria-labelledby="{slug}-title"', html)
                self.assertIn(f'<h2 id="{slug}-title"', html)
                self.assertNotRegex(html, r'<script|\sstyle=|\son\w+=', 'no script, inline style or handler')

    def test_composition_classes_carry_its_name_and_are_used_by_its_html(self):
        """Two compositions never collide, and none ships a rule that its own HTML does not use."""
        for slug in COMPOSITIONS:
            with self.subTest(composition=slug):
                html, css = design.read_composition(slug)
                own = set(re.findall(r'\.([A-Za-z_][\w-]*)', re.sub(r'"[^"]*"', '', css)))
                self.assertTrue(own)
                self.assertEqual(sorted(c for c in own if c != slug and not c.startswith(slug + '-')), [])
                self.assertEqual(sorted(own - classes(html)), [], 'classes in the CSS that the HTML does not use')


class TestThemeTool(test_site.TemplateCopy):
    def test_the_default_theme_gives_back_the_base_byte_for_byte(self):
        before = snapshot(self.root)
        for slug in THEMES:
            design.apply_theme(self.root, slug)
        design.apply_theme(self.root, design.DEFAULT_THEME)
        self.assertEqual(snapshot(self.root), before)

    def test_applying_the_same_theme_twice_changes_nothing_the_second_time(self):
        for slug in THEMES:
            with self.subTest(theme=slug):
                design.apply_theme(self.root, slug)
                after = snapshot(self.root)
                self.assertEqual(design.apply_theme(self.root, slug), [])
                self.assertEqual(snapshot(self.root), after)

    def test_a_theme_sets_the_theme_color_and_the_color_scheme_meta(self):
        design.apply_theme(self.root, 'orchard')
        bg = dict(design.read_theme('orchard')[0])['--bg']
        self.assertIn(f'"theme_color": "{bg}"', (self.root / 'src/data/site.json').read_text(encoding='utf-8'))
        self.assertIn('<meta name="color-scheme" content="light">',
                      (self.root / 'src/layout.html').read_text(encoding='utf-8'))

    def test_the_sample_logo_follows_the_background(self):
        logo = self.root / 'src/static/images/logo.svg'
        assets = design.CATALOGUE / 'assets'
        self.assertEqual(logo.read_bytes(), (assets / 'logo-on-dark.svg').read_bytes(),
                         'design/assets/logo-on-dark.svg must be a copy of the sample logo of the base')
        design.apply_theme(self.root, 'orchard')
        self.assertEqual(logo.read_bytes(), (assets / 'logo-on-light.svg').read_bytes())
        self.assertNotIn(b'#ffffff', logo.read_bytes().lower(), 'white letters vanish on a light background')
        design.apply_theme(self.root, design.DEFAULT_THEME)
        self.assertEqual(logo.read_bytes(), (assets / 'logo-on-dark.svg').read_bytes())

    def test_a_business_logo_is_never_touched(self):
        logo = self.root / 'src/static/images/logo.svg'
        own = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'
        logo.write_bytes(own)
        for slug in THEMES:
            design.apply_theme(self.root, slug)
            self.assertEqual(logo.read_bytes(), own)

    def test_the_theme_block_stays_before_the_compositions(self):
        design.add_composition(self.root, 'facts', HOME)
        design.apply_theme(self.root, 'desk')
        css = (self.root / 'src/css/site.css').read_text(encoding='utf-8')
        self.assertLess(css.index(design.THEME_OPEN), css.index(design.COMP_OPEN.format('facts')))

    def test_an_unknown_theme_writes_nothing(self):
        before = snapshot(self.root)
        with self.assertRaises(design.Problem) as caught:
            design.apply_theme(self.root, 'no-such-theme')
        self.assertIn('Available:', str(caught.exception))
        with self.assertRaises(design.Problem):
            design.apply_theme(self.root, '../src')
        self.assertEqual(snapshot(self.root), before)


class TestCompositionTool(test_site.TemplateCopy):
    def test_add_then_remove_gives_back_the_stylesheet(self):
        before = (self.root / 'src/css/site.css').read_bytes()
        for slug in COMPOSITIONS:
            design.add_composition(self.root, slug)
        for slug in COMPOSITIONS:
            design.remove_composition(self.root, slug)
        self.assertEqual((self.root / 'src/css/site.css').read_bytes(), before)

    def test_the_css_goes_in_once_however_often_the_composition_is_added(self):
        design.add_composition(self.root, 'faq')
        design.add_composition(self.root, 'faq', HOME)
        css = (self.root / 'src/css/site.css').read_text(encoding='utf-8')
        self.assertEqual(css.count(design.COMP_OPEN.format('faq')), 1)

    def test_the_section_goes_right_before_main_closes(self):
        changed, html = design.add_composition(self.root, 'quote', HOME)
        self.assertEqual(len(changed), 2)
        page = (self.root / HOME).read_text(encoding='utf-8')
        self.assertRegex(page, r'</section>\n    </main>')
        self.assertLess(page.index('id="quote-title"'), page.index('</main>'))

    def test_the_same_composition_twice_on_one_page_is_refused(self):
        design.add_composition(self.root, 'quote', HOME)
        page = (self.root / HOME).read_text(encoding='utf-8')
        with self.assertRaises(design.Problem):
            design.add_composition(self.root, 'quote', HOME)
        self.assertEqual((self.root / HOME).read_text(encoding='utf-8'), page)

    def test_remove_names_the_pages_that_still_use_it(self):
        design.add_composition(self.root, 'letter', HOME)
        self.assertEqual(design.remove_composition(self.root, 'letter'), [self.root / HOME])
        with self.assertRaises(design.Problem):
            design.remove_composition(self.root, 'letter')

    def test_every_composition_alone_builds_and_passes_the_strict_validator(self):
        for slug in COMPOSITIONS:
            with self.subTest(composition=slug):
                shutil.rmtree(self.root / 'src')
                shutil.copytree(REPO / 'src', self.root / 'src')
                design.add_composition(self.root, slug, HOME)
                ok, out = self.build()
                self.assertTrue(ok, out)
                self.assertEqual(self.strict_checks(), [])


class TestCommandLine(unittest.TestCase):
    def run_cli(self, *args, root=None):
        cmd = [sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py')]
        if root:
            cmd += ['--root', str(root)]
        return subprocess.run(cmd + list(args), capture_output=True, text=True, cwd=REPO)

    def test_list_names_every_theme_and_composition(self):
        result = self.run_cli('list')
        self.assertEqual(result.returncode, 0, result.stderr)
        for slug in THEMES + COMPOSITIONS:
            self.assertIn(f'  {slug}', result.stdout)
        self.assertIn('terminal (default)', result.stdout)

    def test_theme_and_add_on_a_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(REPO / 'src', root / 'src')
            result = self.run_cli('theme', 'sticker', root=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('✓ Theme sticker applied', result.stdout)
            result = self.run_cli('add', 'steps', root=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('<section class="section page-width steps"', result.stdout)

    def test_an_unknown_name_fails_with_a_clear_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(REPO / 'src', root / 'src')
            result = self.run_cli('add', 'carousel', root=root)
            self.assertEqual(result.returncode, 1)
            self.assertIn('there is no composition "carousel"', result.stderr)
            self.assertIn('Nothing was written', result.stderr)
            self.assertNotIn('Traceback', result.stderr)


if __name__ == '__main__':
    unittest.main()
