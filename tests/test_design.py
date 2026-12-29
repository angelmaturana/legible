#!/usr/bin/env python3
"""Tests of `legible/design.py` and its engine-owned catalogue resources (themes and section compositions).

    python3 -B -m unittest discover tests

The catalogue is held to the same rules as the base: every theme, with every composition on the home page, must
pass the stylesheet, accessibility and smoke tests of `test_site.py` (they run again here on a themed copy) and
the strict validator. Applying `terminal` gives back the base byte for byte.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_site  # noqa: E402  (module import only: its test classes are not collected twice)

REPO = test_site.REPO
sys.path.insert(0, str(REPO / 'legible'))
import design  # noqa: E402
import layouts  # noqa: E402

THEMES = design.names('themes')
HEADERS = design.names('headers')
HEROES = design.names('heroes')
COMPOSITIONS = design.names('compositions')
VARIANTS = [(slug, name) for slug in COMPOSITIONS for name in layouts.variant_shapes(slug)]
BLUEPRINTS = design.blueprint_names()
HOME = Path('src') / 'pages' / 'index.html'
SITE_FILES = ('src/css/site.css', 'src/data/site.json', 'src/layout.html', 'src/pages/index.html')


def classes(text):
    return {c for value in re.findall(r'class="([^"]*)"', text) for c in value.split()}


def snapshot(root):
    return {rel: (root / rel).read_bytes() for rel in SITE_FILES}


class Designed(test_site.TemplateCopy):
    """A template copy with THEME applied and every composition added to the home page."""
    THEME = design.DEFAULT_THEME

    def setUp(self):
        super().setUp()
        # The example links of the compositions point to `/`, which always exists: the first add builds.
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

    def test_catalogue_is_engine_owned_and_previews_are_documentation_only(self):
        self.assertTrue((design.CATALOGUE / 'themes').is_dir())
        self.assertTrue((design.CATALOGUE / 'blueprints').is_dir())
        self.assertTrue((design.CATALOGUE / 'compositions').is_dir())
        self.assertFalse((design.CATALOGUE / 'assets').exists(), 'unused sample-logo assets must stay removed')
        self.assertFalse((REPO / 'design').exists(), 'the former root-level catalogue must stay removed')
        self.assertFalse((design.CATALOGUE / 'previews').exists(), 'manual previews do not belong to runtime resources')
        self.assertTrue((design.PREVIEWS / 'index.html').is_file())
        self.assertTrue((REPO / 'docs' / 'design' / 'README.md').is_file())

    def test_the_default_theme_exists(self):
        self.assertIn(design.DEFAULT_THEME, THEMES)
        self.assertEqual(len(THEMES), 12)
        self.assertEqual(len(COMPOSITIONS), 20)

    def test_every_theme_has_its_header(self):
        for slug in THEMES:
            with self.subTest(theme=slug):
                fields = design.read_theme(slug)[2]
                for key in ('theme', 'summary', 'for', 'origin', 'fonts'):
                    self.assertTrue(fields.get(key), f'themes/{slug}.css: "{key}:" missing in the header')
                self.assertEqual(fields['theme'], slug)

    def test_every_theme_has_a_static_preview_using_the_real_stylesheets(self):
        previews = design.PREVIEWS
        index = (previews / 'index.html').read_text(encoding='utf-8')
        for slug in THEMES:
            with self.subTest(theme=slug):
                preview = previews / f'{slug}.html'
                self.assertTrue(preview.is_file(), f'missing docs/design/previews/{slug}.html')
                html = preview.read_text(encoding='utf-8')
                self.assertIn(f'../../../legible/resources/design/themes/{slug}.css', html)
                self.assertIn('../../../src/css/site.css', html)
                for href in re.findall(r'<link\b[^>]*\bhref="([^"]+)"', html):
                    target = (preview.parent / href).resolve()
                    self.assertTrue(target.is_file(), f'{preview.relative_to(REPO)} has a broken stylesheet link: {href}')
                self.assertIn('<meta name="viewport"', html)
                self.assertIn('aria-labelledby=', html)
                self.assertIn(f'href="{slug}.html"', index)
        self.assertIn('design catalogue previews', index)
        self.assertIn('../../../legible/resources/design/compositions/link-list.css', index)
        for href in re.findall(r'<link\b[^>]*\bhref="([^"]+)"', index):
            target = (previews / href).resolve()
            self.assertTrue(target.is_file(), f'docs/design/previews/index.html has a broken stylesheet link: {href}')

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


class TestBlueprintCatalogue(unittest.TestCase):
    def test_all_page_blueprints_are_valid_and_reference_existing_catalogue_items(self):
        self.assertEqual(BLUEPRINTS, ['clinic', 'education', 'events', 'hospitality', 'local-service', 'portfolio', 'product-showcase', 'professional', 'real-estate', 'saas'])
        self.assertEqual(design.validate_blueprints(), BLUEPRINTS)
        referenced = {section['composition'] for slug in BLUEPRINTS
                      for section in design.read_blueprint(slug)['sections'] if section['kind'] == 'composition'}
        self.assertEqual(referenced, set(COMPOSITIONS), 'every catalogue composition should have a blueprint use case')
        for slug in BLUEPRINTS:
            with self.subTest(blueprint=slug):
                data = design.read_blueprint(slug)
                self.assertEqual(data['name'], slug)
                self.assertEqual(data['sections'][0]['kind'], 'hero')
                self.assertEqual(data['sections'][-1]['kind'], 'conversion')
                self.assertTrue(data['sections'][0]['required'])
                self.assertTrue(data['sections'][-1]['required'])
                self.assertTrue(data['theme_suggestions'])
                for section in data['sections']:
                    if section['kind'] == 'composition':
                        self.assertIn(section['composition'], COMPOSITIONS)

    def test_blueprint_text_and_json_views_preserve_the_plan(self):
        text = design.show_blueprint('hospitality')
        data = json.loads(design.show_blueprint('hospitality', 'json'))
        self.assertIn('Blueprint: hospitality', text)
        self.assertIn('Primary action:', text)
        self.assertIn('Page structure:', text)
        self.assertIn('price-list', text)
        self.assertEqual(data['name'], 'hospitality')
        self.assertEqual(data['sections'][0]['kind'], 'hero')

    def test_unknown_blueprint_fails_without_writing(self):
        with self.assertRaises(design.Problem) as caught:
            design.read_blueprint('../src')
        self.assertIn('valid blueprint name', str(caught.exception))
        with self.assertRaises(design.Problem) as caught:
            design.read_blueprint('unknown')
        self.assertIn('Available:', str(caught.exception))

    def test_invalid_blueprint_json_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'design'
            shutil.copytree(design.CATALOGUE, bad)
            target = bad / 'blueprints' / 'hospitality.json'
            target.write_text('{ invalid json }', encoding='utf-8')
            with self.assertRaises(design.Problem) as caught:
                design.read_blueprint('hospitality', bad)
            self.assertIn('valid UTF-8 JSON', str(caught.exception))

    def test_blueprint_version_must_be_an_integer_not_a_boolean(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'design'
            shutil.copytree(design.CATALOGUE, bad)
            target = bad / 'blueprints' / 'hospitality.json'
            data = json.loads(target.read_text(encoding='utf-8'))
            data['version'] = True
            target.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(design.Problem) as caught:
                design.read_blueprint('hospitality', bad)
            self.assertIn('unsupported version', str(caught.exception))

    def test_blueprint_must_reference_existing_compositions_and_themes(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'design'
            shutil.copytree(design.CATALOGUE, bad)
            target = bad / 'blueprints' / 'hospitality.json'
            data = json.loads(target.read_text(encoding='utf-8'))
            data['sections'][1]['composition'] = 'not-a-composition'
            target.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(design.Problem):
                design.read_blueprint('hospitality', bad)

            data['sections'][1]['composition'] = 'statement'
            data['theme_suggestions'] = ['not-a-theme']
            target.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(design.Problem) as caught:
                design.read_blueprint('hospitality', bad)
            self.assertIn('unknown themes', str(caught.exception))

            data['theme_suggestions'] = ['orchard']
            for options, message in ((['split'], 'unknown headers'), (['bar', 'bar'], 'repeats a name'), ([], 'non-empty')):
                data['header_options'] = options
                target.write_text(json.dumps(data), encoding='utf-8')
                with self.assertRaises(design.Problem) as caught:
                    design.read_blueprint('hospitality', bad)
                self.assertIn(message, str(caught.exception))

    def test_blueprint_rejects_duplicate_compositions_to_prevent_duplicate_html_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'design'
            shutil.copytree(design.CATALOGUE, bad)
            target = bad / 'blueprints' / 'hospitality.json'
            data = json.loads(target.read_text(encoding='utf-8'))
            data['sections'][2]['composition'] = data['sections'][1]['composition']
            target.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(design.Problem) as caught:
                design.read_blueprint('hospitality', bad)
            self.assertIn('is repeated', str(caught.exception))

    def test_blueprint_validate_cli_and_json_show_are_read_only(self):
        before = snapshot(Path(REPO))
        validate = subprocess.run([sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py'),
                                   'blueprint', 'validate'], capture_output=True, text=True, cwd=REPO)
        self.assertEqual(validate.returncode, 0, validate.stderr)
        self.assertIn('10 page blueprints valid', validate.stdout)
        shown = subprocess.run([sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py'),
                                'blueprint', 'show', 'professional', '--format', 'json'],
                               capture_output=True, text=True, cwd=REPO)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertEqual(json.loads(shown.stdout)['name'], 'professional')
        self.assertEqual(snapshot(Path(REPO)), before)


class TestUnifiedDesignPlan(unittest.TestCase):
    def test_default_plan_resolves_first_theme_suggestion_and_preserves_section_order(self):
        plan = design.build_design_plan('hospitality')
        blueprint = design.read_blueprint('hospitality')
        self.assertEqual(plan['plan_version'], 1)
        self.assertEqual(plan['theme']['name'], blueprint['theme_suggestions'][0])
        self.assertEqual(plan['theme']['selection'], 'first-blueprint-suggestion')
        self.assertTrue(plan['theme']['recommended_by_blueprint'])
        self.assertEqual([item['id'] for item in plan['sections']],
                         [item['id'] for item in blueprint['sections']])
        self.assertEqual([item['order'] for item in plan['sections']],
                         list(range(1, len(blueprint['sections']) + 1)))
        price = next(item for item in plan['sections'] if item.get('composition') == 'price-list')
        self.assertIn('invented prices', price['catalogue_avoid'])
        self.assertTrue(plan['authoring_rules'])
        self.assertTrue(plan['avoid'])

    def test_the_plan_names_the_header_layout_and_accepts_another(self):
        plan = design.build_design_plan('hospitality')
        options = design.read_blueprint('hospitality')['header_options']
        self.assertEqual(plan['header']['name'], options[0])
        self.assertEqual(plan['header']['selection'], 'first-blueprint-option')
        self.assertEqual(plan['header']['command'], f'python3 -B -I legible/design.py header {options[0]}')
        self.assertIn(f'Header layout: {options[0]}', design.format_design_plan(plan))
        other = design.build_design_plan('hospitality', header_slug='bar')
        self.assertEqual((other['header']['name'], other['header']['selection']), ('bar', 'explicit-override'))
        with self.assertRaises(design.Problem):
            design.build_design_plan('hospitality', header_slug='split')

    def test_every_blueprint_offers_at_least_two_header_layouts(self):
        for slug in BLUEPRINTS:
            with self.subTest(blueprint=slug):
                self.assertGreaterEqual(len(design.read_blueprint(slug)['header_options']), 2)

    def test_explicit_theme_override_is_recorded_and_can_be_outside_suggestions(self):
        plan = design.build_design_plan('hospitality', 'terminal')
        self.assertEqual(plan['theme']['name'], 'terminal')
        self.assertEqual(plan['theme']['selection'], 'explicit-override')
        self.assertFalse(plan['theme']['recommended_by_blueprint'])

    def test_plan_rejects_unknown_blueprint_or_theme(self):
        with self.assertRaises(design.Problem):
            design.build_design_plan('not-a-blueprint')
        with self.assertRaises(design.Problem):
            design.build_design_plan('hospitality', '../src')
        with self.assertRaises(design.Problem):
            design.build_design_plan('hospitality', '')

    def test_plan_text_and_json_cli_are_read_only(self):
        before = snapshot(Path(REPO))
        command = [sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py')]
        text_result = subprocess.run(command + ['plan', 'hospitality'], capture_output=True, text=True, cwd=REPO)
        self.assertEqual(text_result.returncode, 0, text_result.stderr)
        self.assertIn('Design plan: hospitality', text_result.stdout)
        self.assertIn('Audience: restaurant, cafe, bar', text_result.stdout)
        self.assertIn('Use a real booking link', text_result.stdout)
        self.assertIn('Ordered page structure:', text_result.stdout)
        self.assertIn('Avoid:', text_result.stdout)
        json_result = subprocess.run(command + ['plan', 'hospitality', '--theme', 'atelier', '--format', 'json'],
                                     capture_output=True, text=True, cwd=REPO)
        self.assertEqual(json_result.returncode, 0, json_result.stderr)
        parsed = json.loads(json_result.stdout)
        self.assertEqual(parsed['theme']['name'], 'atelier')
        self.assertEqual(parsed['theme']['selection'], 'explicit-override')
        self.assertEqual(snapshot(Path(REPO)), before)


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

    def test_brand_assets_are_never_modified_by_theme_changes(self):
        image_dir = self.root / 'src/static/images'
        image_dir.mkdir(parents=True, exist_ok=True)
        assets = {
            self.root / 'src/static/favicon.ico': b'ICO fixture',
            image_dir / 'logo.svg': b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0"/></svg>',
            image_dir / 'og-image.jpg': b'JPEG fixture',
            image_dir / 'apple-touch-icon.png': b'PNG fixture',
        }
        for path, content in assets.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

        for slug in THEMES:
            with self.subTest(theme=slug):
                design.apply_theme(self.root, slug)
                for path, content in assets.items():
                    self.assertEqual(path.read_bytes(), content, f'theme {slug} changed {path.name}')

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

    def test_invalid_theme_metadata_is_rejected_before_writing(self):
        before = snapshot(self.root)
        bad = self.root / 'bad-catalogue'
        shutil.copytree(design.CATALOGUE, bad)
        theme = bad / 'themes' / 'orchard.css'
        theme.write_text(theme.read_text(encoding='utf-8').replace('--bg: #F7F1DF;', '--bg: red;'),
                         encoding='utf-8')
        with self.assertRaises(design.Problem):
            design.apply_theme(self.root, 'orchard', bad)
        self.assertEqual(snapshot(self.root), before)

    def test_inaccessible_palette_is_rejected_transactionally(self):
        before = snapshot(self.root)
        bad = self.root / 'bad-contrast-catalogue'
        shutil.copytree(design.CATALOGUE, bad)
        theme = bad / 'themes' / 'orchard.css'
        text = theme.read_text(encoding='utf-8').replace('--text: #072311;', '--text: #F7F1DF;')
        theme.write_text(text, encoding='utf-8')
        with self.assertRaises(design.Problem) as caught:
            design.apply_theme(self.root, 'orchard', bad)
        self.assertIn('WCAG 2.2', str(caught.exception))
        self.assertEqual(snapshot(self.root), before, 'no target file may change when a theme fails contrast')

    def test_body_gradient_regression_is_rejected_transactionally(self):
        before = snapshot(self.root)
        bad = self.root / 'bad-gradient-catalogue'
        shutil.copytree(design.CATALOGUE, bad)
        theme = bad / 'themes' / 'terminal.css'
        text = theme.read_text(encoding='utf-8').replace('--glow-1: #0D3742;', '--glow-1: #0F3D49;')
        theme.write_text(text, encoding='utf-8')
        with self.assertRaises(design.Problem) as caught:
            design.apply_theme(self.root, 'terminal', bad)
        self.assertIn('Body radial-gradient background text', str(caught.exception))
        self.assertEqual(snapshot(self.root), before, 'a failing gradient must not partially apply a theme')

    def test_invalid_site_metadata_is_rejected_before_writing(self):
        before = snapshot(self.root)
        path = self.root / 'src/data/site.json'
        path.write_text('{ invalid json }', encoding='utf-8')
        changed = snapshot(self.root)
        with self.assertRaises(design.Problem):
            design.apply_theme(self.root, 'orchard')
        self.assertEqual(snapshot(self.root), changed)
        self.assertNotEqual(changed, before)

    def test_theme_refuses_a_symlinked_css_directory(self):
        css_dir = self.root / 'src' / 'css'
        moved = self.root / 'src' / 'css-original'
        css_dir.rename(moved)
        original_css = (moved / 'site.css').read_bytes()
        external = self.root / 'external-css'
        external.mkdir()
        sentinel = external / 'site.css'
        sentinel.write_text('external stylesheet must remain untouched', encoding='utf-8')
        try:
            css_dir.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'symlinks are unavailable: {exc}')
        with self.assertRaisesRegex(design.Problem, 'symbolic link'):
            design.apply_theme(self.root, 'orchard')
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'external stylesheet must remain untouched')
        self.assertEqual((moved / 'site.css').read_bytes(), original_css)

    def test_composition_refuses_a_symlinked_page_target(self):
        page = self.root / 'src' / 'pages' / 'external-page.html'
        external = self.root / 'external-page.html'
        external.write_text('<main>outside project</main>', encoding='utf-8')
        try:
            page.symlink_to(external)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'symlinks are unavailable: {exc}')
        before_css = (self.root / 'src/css/site.css').read_bytes()
        with self.assertRaisesRegex(design.Problem, 'symbolic link'):
            design.add_composition(self.root, 'gallery', page)
        self.assertEqual((self.root / 'src/css/site.css').read_bytes(), before_css)
        self.assertEqual(external.read_text(encoding='utf-8'), '<main>outside project</main>')

    def test_remove_composition_refuses_symlinks_in_source_tree(self):
        page = self.root / 'src' / 'pages' / 'linked.html'
        external = self.root / 'outside.html'
        external.write_text('<main>outside project</main>', encoding='utf-8')
        try:
            page.symlink_to(external)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'symlinks are unavailable: {exc}')
        before_css = (self.root / 'src/css/site.css').read_bytes()
        with self.assertRaisesRegex(design.Problem, 'symbolic link'):
            design.remove_composition(self.root, 'gallery')
        self.assertEqual((self.root / 'src/css/site.css').read_bytes(), before_css)
        self.assertEqual(external.read_text(encoding='utf-8'), '<main>outside project</main>')

    def test_multi_file_write_rolls_back_when_a_later_replacement_fails(self):
        first = self.root / 'src' / 'first.txt'
        second = self.root / 'src' / 'second.txt'
        first.write_text('old first', encoding='utf-8')
        second.write_text('old second', encoding='utf-8')
        real_replace = design.os.replace
        failed = False

        def fail_second_once(source, destination):
            nonlocal failed
            if Path(destination) == second and not failed:
                failed = True
                raise OSError('simulated replacement failure')
            return real_replace(source, destination)

        with mock.patch.object(design.os, 'replace', side_effect=fail_second_once):
            with self.assertRaises(design.Problem) as caught:
                design._write_transaction([(first, 'new first'), (second, 'new second')])
        self.assertIn('rolled back', str(caught.exception))
        self.assertEqual(first.read_text(encoding='utf-8'), 'old first')
        self.assertEqual(second.read_text(encoding='utf-8'), 'old second')
        self.assertEqual(list(self.root.joinpath('src').glob('*.tmp')), [])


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
        self.assertRegex(page, r'</section>\s*</main>')
        self.assertLess(page.index('id="quote-title"'), page.index('</main>'))

    def test_the_same_composition_twice_on_one_page_is_refused(self):
        design.add_composition(self.root, 'quote', HOME)
        page = (self.root / HOME).read_text(encoding='utf-8')
        with self.assertRaises(design.Problem):
            design.add_composition(self.root, 'quote', HOME)
        self.assertEqual((self.root / HOME).read_text(encoding='utf-8'), page)

    def test_inserted_composition_marks_sample_copy_for_prelaunch(self):
        design.add_composition(self.root, 'gallery', HOME)
        page = (self.root / HOME).read_text(encoding='utf-8')
        self.assertIn('<!-- SAMPLE COPY: composition gallery;', page)
        findings = test_site.check_site._prelaunch_pages(self.root)
        self.assertTrue(any('SAMPLE COPY' in finding[1] for finding in findings))

    def test_composition_can_be_inserted_after_a_section_containing_a_heading_id(self):
        design.add_composition(self.root, 'gallery', HOME, after='what-title')
        page = (self.root / HOME).read_text(encoding='utf-8')
        self.assertLess(page.index('aria-labelledby="what-title"'), page.index('id="gallery-title"'))
        self.assertLess(page.index('id="gallery-title"'), page.index('aria-labelledby="pipeline-title"'))

    def test_composition_can_be_inserted_before_a_section_containing_a_heading_id(self):
        design.add_composition(self.root, 'statement', HOME, before='pipeline-title')
        page = (self.root / HOME).read_text(encoding='utf-8')
        self.assertLess(page.index('id="statement-title"'), page.index('aria-labelledby="pipeline-title"'))

    def test_duplicate_or_missing_position_anchor_is_refused_without_writing(self):
        before = snapshot(self.root)
        with self.assertRaises(design.Problem):
            design.add_composition(self.root, 'gallery', HOME, after='missing-anchor')
        self.assertEqual(snapshot(self.root), before)
        page = (self.root / HOME).read_text(encoding='utf-8')
        page = page.replace('</main>', '<section><h2 id="what-title">Duplicated anchor</h2></section>\n</main>', 1)
        (self.root / HOME).write_text(page, encoding='utf-8')
        after_edit = snapshot(self.root)
        with self.assertRaises(design.Problem):
            design.add_composition(self.root, 'gallery', HOME, before='what-title')
        self.assertEqual(snapshot(self.root), after_edit)

    def test_composition_target_must_be_inside_src_pages(self):
        outside = self.root / 'src' / 'outside.html'
        outside.write_text('<main>\n</main>\n', encoding='utf-8')
        before = (self.root / 'src/css/site.css').read_bytes()
        with self.assertRaises(design.Problem):
            design.add_composition(self.root, 'gallery', outside)
        self.assertEqual((self.root / 'src/css/site.css').read_bytes(), before)
        self.assertEqual(outside.read_text(encoding='utf-8'), '<main>\n</main>\n')

    def test_position_options_require_a_page_and_are_mutually_exclusive(self):
        with self.assertRaises(design.Problem):
            design.add_composition(self.root, 'gallery', after='what-title')
        with self.assertRaises(design.Problem):
            design.add_composition(self.root, 'gallery', HOME, before='what-title', after='pipeline-title')

    def test_remove_names_the_pages_that_still_use_it(self):
        design.add_composition(self.root, 'letter', HOME)
        self.assertEqual(design.remove_composition(self.root, 'letter'), [self.root / HOME])
        with self.assertRaises(design.Problem):
            design.remove_composition(self.root, 'letter')

    def test_every_composition_alone_builds_and_passes_the_strict_validator(self):
        for slug in COMPOSITIONS:
            with self.subTest(composition=slug):
                shutil.rmtree(self.root / 'src')
                shutil.copytree(test_site.STARTER, self.root / 'src')
                design.add_composition(self.root, slug, HOME)
                ok, out = self.build()
                self.assertTrue(ok, out)
                self.assertEqual(self.strict_checks(), [])



class TestHeaderLayouts(test_site.TemplateCopy):
    """Header layouts are pure CSS on the header partial: one marked block in site.css, after the theme."""

    def css(self):
        return (self.root / 'src' / 'css' / 'site.css').read_text(encoding='utf-8')

    def test_the_catalogue_has_three_header_layouts_with_their_header(self):
        self.assertEqual(HEADERS, ['bar', 'centered', 'masthead'])
        for slug in HEADERS:
            with self.subTest(header=slug):
                rules, fields = design.read_header(slug)
                for key in ('header', 'summary', 'use', 'avoid'):
                    self.assertTrue(fields.get(key), f'headers/{slug}.css: "{key}:" missing in the header')
                self.assertEqual(bool(rules), slug != 'bar', 'only the default layout has no rules')
                plain = re.sub(r'/\*.*?\*/', '', rules, flags=re.S)
                self.assertNotRegex(plain, r'#[0-9A-Fa-f]{3,8}\b|\b(?:rgba?|hsla?|oklch|color-mix)\(')
                self.assertNotRegex(plain, r'font-family:', 'fonts belong to the theme')
                self.assertNotIn(':root', plain, 'a layout sets no token')

    def test_header_layouts_style_only_the_classes_of_the_header_partial_and_the_menu(self):
        allowed = {'site-header', 'page-width', 'brand', 'brand-logo', 'nav-toggle', 'nav-toggle-label', 'site-nav',
                   'nav-list', 'nav-link', 'nav-sub', 'nav-sublink', 'nav-action', 'has-sub', 'active'}
        for slug in HEADERS:
            with self.subTest(header=slug):
                rules = design.read_header(slug)[0]
                self.assertEqual(sorted(set(re.findall(r'\.([A-Za-z_][\w-]*)', rules)) - allowed), [])

    def test_the_default_layout_gives_back_the_base_byte_for_byte(self):
        base = self.css()
        design.apply_header(self.root, 'masthead')
        self.assertIn(layouts.HEADER_OPEN + 'masthead', self.css())
        design.apply_header(self.root, 'centered')
        self.assertEqual(self.css().count(layouts.HEADER_OPEN), 1)
        self.assertEqual(design.apply_header(self.root, 'centered'), [], 'the same layout twice writes nothing')
        design.apply_header(self.root, 'bar')
        self.assertEqual(self.css(), base)

    def test_the_header_block_stays_between_the_theme_and_the_compositions(self):
        design.add_composition(self.root, 'facts')
        design.apply_header(self.root, 'centered')
        design.apply_theme(self.root, 'orchard')
        css = self.css()
        self.assertLess(css.index(design.THEME_OPEN), css.index(layouts.HEADER_OPEN))
        self.assertLess(css.index(layouts.HEADER_OPEN), css.index(design.COMP_OPEN.format('facts')))
        design.apply_header(self.root, 'bar')
        design.apply_theme(self.root, 'terminal')
        design.remove_composition(self.root, 'facts')
        self.assertEqual(self.css(), (test_site.STARTER / 'css' / 'site.css').read_text(encoding='utf-8'))

    def test_the_signature_reads_the_header_layout(self):
        design.apply_header(self.root, 'masthead')
        self.assertEqual(layouts.site_layout(self.root)['header'], 'masthead')

    def test_an_unknown_layout_writes_nothing(self):
        base = self.css()
        with self.assertRaises(design.Problem):
            design.apply_header(self.root, 'split')
        self.assertEqual(self.css(), base)

    def test_every_layout_with_every_theme_passes_the_colour_audit(self):
        base = self.css()
        for theme in THEMES:
            decls, rules, _ = design.read_theme(theme)
            themed = design.themed_css(base, theme, decls, rules)
            for slug in HEADERS:
                with self.subTest(theme=theme, header=slug):
                    css = design.header_css(themed, slug, design.read_header(slug)[0])
                    report = design.accessibility.audit_stylesheet(css)
                    self.assertTrue(report.passed, design.accessibility.format_failures(report))

    def test_every_layout_builds_and_passes_the_strict_validator(self):
        for slug in HEADERS:
            with self.subTest(header=slug):
                design.apply_header(self.root, slug)
                ok, out = self.build()
                self.assertTrue(ok, out)
                self.assertEqual(self.strict_checks(), [])


def headed(header):
    """The stylesheet tests of the base (no dead class, no undefined token) on a copy with `header` applied."""
    name = f'TestTemplateStylesheetWithHeader{header.title()}'

    def setUp(self):
        test_site.TemplateCopy.setUp(self)
        design.apply_header(self.root, header)
        self.css = test_site.stylesheet(self.root)
    return {name: type(name, (test_site.TestTemplateStylesheet,), {'setUp': setUp})}


for _header in HEADERS:
    globals().update(headed(_header))



class TestHeroLayouts(test_site.TemplateCopy):
    """Hero layouts restructure the section with id="hero" and keep its text; their CSS is one block per layout."""

    def css(self):
        return (self.root / 'src' / 'css' / 'site.css').read_text(encoding='utf-8')

    def home(self):
        return (self.root / HOME).read_text(encoding='utf-8')

    def test_applying_the_same_hero_again_changes_nothing_and_succeeds(self):
        design.apply_hero(self.root, 'editorial', HOME)
        page = self.home().replace('A short confirmed value, such as the opening hours.', 'Open every day, 8:00 to 23:00.')
        (self.root / HOME).write_text(page, encoding='utf-8')
        before = (self.home(), self.css())
        self.assertEqual(design.apply_hero(self.root, 'editorial', HOME), ([], ''))
        self.assertEqual(before, (self.home(), self.css()))
        run = subprocess.run([sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py'), '--root', str(self.root),
                              'hero', 'editorial'], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('already has the editorial layout', run.stdout)

    def test_the_catalogue_has_four_hero_layouts_with_their_header(self):
        self.assertEqual(HEROES, ['band', 'editorial', 'split', 'stack'])
        shared = {'section', 'button', 'primary', 'secondary', 'lead', 'eyebrow'}
        for slug in HEROES:
            with self.subTest(hero=slug):
                template, rules, fields = design.read_hero(slug)
                for key in ('hero', 'summary', 'use', 'avoid', 'shape'):
                    self.assertTrue(fields.get(key), f'heroes/{slug}.html: "{key}:" missing in the header')
                self.assertIn(fields['shape'], layouts.SHAPES)
                self.assertIn(fields.get('requires'), (None, *design.HERO_REQUIREMENTS))
                self.assertEqual(bool(rules), slug != 'stack')
                self.assertEqual(design.HERO_SAMPLE in template, bool(fields.get('requires')),
                                 'a layout with sample parts states what it requires, and the other way round')
                self.assertNotRegex(template, r'<script|\sstyle=|\son\w+=|<section')
                plain = re.sub(r'/\*.*?\*/', '', rules, flags=re.S)
                self.assertNotRegex(plain, r'#[0-9A-Fa-f]{3,8}\b|\b(?:rgba?|hsla?|oklch|color-mix)\(')
                self.assertNotRegex(plain, r'font-family:')
                own = set(re.findall(r'\.([A-Za-z_][\w-]*)', plain))
                self.assertEqual(sorted(c for c in own - shared if not c.startswith('hero')), [])
                self.assertEqual(sorted(c for c in own - shared if c != f'hero--{slug}' and c.startswith('hero--')), [])

    def test_every_layout_keeps_the_text_and_stack_gives_back_the_page_and_the_stylesheet(self):
        page, css = self.home(), self.css()
        heading = re.search(r'<h1>.*?</h1>', page).group(0)
        for slug in HEROES:
            with self.subTest(hero=slug):
                design.apply_hero(self.root, slug, HOME)
                home = self.home()
                self.assertIn(heading, home)
                self.assertEqual(home.count('id="hero"'), 1)
                self.assertEqual(f'hero--{slug}' in home, slug != 'stack')
                self.assertEqual('SAMPLE COPY: hero' in home, slug in ('split', 'editorial'))
                self.assertEqual(layouts.site_layout(self.root)['pages']['index.html']['hero'], slug)
                self.assertEqual(self.css().count(layouts.HERO_PREFIX), 0 if slug == 'stack' else 1)
        self.assertEqual(self.home(), page)
        self.assertEqual(self.css(), css)

    def test_written_content_beside_the_text_is_only_dropped_when_asked(self):
        design.apply_hero(self.root, 'split', HOME)
        design.apply_hero(self.root, 'editorial', HOME)        # the untouched stand-in photograph goes quietly
        self.assertNotIn('hero-media', self.home())
        home = self.home().replace('First fact', 'Opening hours')
        (self.root / HOME).write_text(home, encoding='utf-8')
        before = (self.home(), self.css())
        with self.assertRaises(design.Problem) as caught:
            design.apply_hero(self.root, 'band', HOME)
        self.assertIn('Opening hours', str(caught.exception))
        self.assertEqual((self.home(), self.css()), before)
        _, left_out = design.apply_hero(self.root, 'band', HOME, drop=True)
        self.assertIn('Opening hours', left_out)
        self.assertNotIn('Opening hours', self.home())

    def test_the_blocks_keep_their_order_theme_header_hero_compositions(self):
        design.add_composition(self.root, 'facts')
        design.apply_hero(self.root, 'band', HOME)
        design.apply_header(self.root, 'masthead')
        design.apply_theme(self.root, 'noir')
        css = self.css()
        order = [css.index(design.THEME_OPEN), css.index(layouts.HEADER_OPEN), css.index(layouts.HERO_PREFIX),
                 css.index(design.COMP_OPEN.format('facts'))]
        self.assertEqual(order, sorted(order))

    def test_a_page_without_a_hero_section_is_refused_without_writing(self):
        contact = self.root / 'src' / 'pages' / 'contact' / 'index.html'
        before = (contact.read_bytes(), self.css())
        with self.assertRaises(design.Problem):
            design.apply_hero(self.root, 'band', contact)
        with self.assertRaises(design.Problem):
            design.apply_hero(self.root, 'cover', HOME)
        self.assertEqual((contact.read_bytes(), self.css()), before)

    def test_every_layout_with_every_theme_passes_the_colour_audit(self):
        base = self.css()
        for theme in THEMES:
            decls, rules, _ = design.read_theme(theme)
            themed = design.themed_css(base, theme, decls, rules)
            for slug in HEROES:
                with self.subTest(theme=theme, hero=slug):
                    css = design.hero_layout_css(themed, {slug} - {'stack'})
                    report = design.accessibility.audit_stylesheet(css)
                    self.assertTrue(report.passed, design.accessibility.format_failures(report))

    def test_every_layout_builds_and_passes_the_strict_validator(self):
        for slug in HEROES:
            with self.subTest(hero=slug):
                design.apply_hero(self.root, slug, HOME, drop=True)
                ok, out = self.build()
                self.assertTrue(ok, out)
                self.assertEqual(self.strict_checks(), [])

    def test_the_plan_skips_a_layout_whose_material_the_owner_lacks(self):
        plan = design.build_design_plan('hospitality')
        self.assertEqual(plan['hero']['name'], 'band')
        self.assertEqual([item['name'] for item in plan['hero']['skipped']], ['split', 'editorial'])
        self.assertIn('Skipped split', design.format_design_plan(plan))
        self.assertEqual(design.build_design_plan('hospitality', material=['photo'])['hero']['name'], 'split')
        self.assertEqual(design.build_design_plan('hospitality', material=['facts'])['hero']['name'], 'editorial')
        explicit = design.build_design_plan('hospitality', hero_slug='stack')['hero']
        self.assertEqual((explicit['name'], explicit['selection'], explicit['skipped']), ('stack', 'explicit-override', []))
        with self.assertRaises(design.Problem):
            design.build_design_plan('hospitality', material=['video'])

    def test_every_blueprint_offers_at_least_two_hero_layouts_and_one_without_material(self):
        for slug in BLUEPRINTS:
            with self.subTest(blueprint=slug):
                options = design.read_blueprint(slug)['hero_options']
                self.assertGreaterEqual(len(options), 2)
                self.assertTrue([name for name in options if not design.read_hero(name)[2].get('requires')],
                                'a site without photographs or facts still gets one of its own options')


def heroed(hero):
    """The stylesheet tests of the base (no dead class, no undefined token) on a copy with `hero` applied."""
    name = f'TestTemplateStylesheetWithHero{hero.title()}'

    def setUp(self):
        test_site.TemplateCopy.setUp(self)
        design.apply_hero(self.root, hero, HOME)
        self.css = test_site.stylesheet(self.root)
    return {name: type(name, (test_site.TestTemplateStylesheet,), {'setUp': setUp})}


for _hero in HEROES:
    globals().update(heroed(_hero))



class TestCompositionVariants(test_site.TemplateCopy):
    """A variant is another form of a composition: a modifier class on its section and its rules in its block."""

    def css(self):
        return (self.root / 'src' / 'css' / 'site.css').read_text(encoding='utf-8')

    def home(self):
        return (self.root / HOME).read_text(encoding='utf-8')

    def test_five_compositions_have_variants_with_their_header(self):
        self.assertEqual(sorted({slug for slug, _ in VARIANTS}),
                         ['features', 'gallery', 'price-list', 'steps', 'testimonials'])
        for slug, name in VARIANTS:
            with self.subTest(composition=slug, variant=name):
                rules, fields = design.read_variant(slug, name)
                for key in ('variant', 'shape', 'summary'):
                    self.assertTrue(fields.get(key), f'variants/{slug}/{name}.css: "{key}:" missing')
                self.assertIn(fields['shape'], layouts.SHAPES)
                plain = re.sub(r'/\*.*?\*/', '', rules, flags=re.S)
                self.assertNotRegex(plain, r'#[0-9A-Fa-f]{3,8}\b|\b(?:rgba?|hsla?|oklch|color-mix)\(')
                self.assertNotRegex(plain, r'font-family:')
                html, css = design.read_composition(slug)
                own = set(re.findall(r'\.([A-Za-z_][\w-]*)', plain))
                self.assertIn(f'{slug}--{name}', own)
                self.assertEqual(sorted(own - classes(html) - {f'{slug}--{name}'}), [],
                                 'a variant styles only the classes of its composition')
                for selector in re.findall(r'(?:^|[{};])\s*([^{}@;]+)\{', plain):
                    for part in selector.split(','):
                        if part.strip():
                            self.assertIn(f'.{slug}--{name}', part, 'every rule is scoped to the variant')

    def test_a_variant_is_a_class_and_a_part_of_the_block_and_the_default_takes_it_back(self):
        base = self.css()
        design.add_composition(self.root, 'features', HOME, variant='list')
        self.assertIn('class="section page-width features features--list"', self.home())
        self.assertIn(design.VARIANT_MARK.format('list'), self.css())
        self.assertEqual(layouts.site_layout(self.root)['pages']['index.html']['sections'][-1]['shape'], 'list')
        design.set_variant(self.root, 'features', 'columns', HOME)
        self.assertIn('features features--columns"', self.home())
        self.assertNotIn(design.VARIANT_MARK.format('list'), self.css())
        self.assertIn(design.VARIANT_MARK.format('columns'), self.css())
        design.set_variant(self.root, 'features', 'default', HOME)
        self.assertNotIn('features--', self.home())
        self.assertNotIn('/* variant:', self.css())
        design.remove_composition(self.root, 'features')
        self.assertEqual(self.css(), base)

    def test_the_block_keeps_the_rules_of_every_variant_in_use_and_the_sites_own_edits(self):
        about = self.root / 'src' / 'pages' / 'contact' / 'index.html'
        design.add_composition(self.root, 'steps', HOME, variant='rail')
        design.add_composition(self.root, 'steps', about, variant='cards')
        css = self.css()
        self.assertIn(design.VARIANT_MARK.format('cards'), css)
        self.assertIn(design.VARIANT_MARK.format('rail'), css)
        edited = css.replace('.steps-item p { color: var(--text-muted); }', '.steps-item p { color: var(--text-soft); }')
        self.assertNotEqual(edited, css)
        (self.root / 'src' / 'css' / 'site.css').write_text(edited, encoding='utf-8')
        design.set_variant(self.root, 'steps', 'default', HOME)
        css = self.css()
        self.assertIn('.steps-item p { color: var(--text-soft); }', css)
        self.assertNotIn(design.VARIANT_MARK.format('rail'), css)
        self.assertIn(design.VARIANT_MARK.format('cards'), css)

    def test_unknown_variants_and_missing_compositions_write_nothing(self):
        before = (self.home(), self.css())
        with self.assertRaises(design.Problem) as caught:
            design.add_composition(self.root, 'features', HOME, variant='carousel')
        self.assertIn('its variants: columns, list', str(caught.exception))
        with self.assertRaises(design.Problem):
            design.add_composition(self.root, 'faq', HOME, variant='list')
        with self.assertRaises(design.Problem):
            design.set_variant(self.root, 'features', 'list', HOME)
        self.assertEqual((self.home(), self.css()), before)

    def test_every_variant_with_every_theme_passes_the_colour_audit(self):
        base = self.css()
        for theme in THEMES:
            decls, rules, _ = design.read_theme(theme)
            themed = design.themed_css(base, theme, decls, rules)
            for slug, name in VARIANTS:
                with self.subTest(theme=theme, composition=slug, variant=name):
                    css = design.composition_css(themed, slug, design.read_composition(slug)[1], {name})
                    report = design.accessibility.audit_stylesheet(css)
                    self.assertTrue(report.passed, design.accessibility.format_failures(report))

    def test_every_variant_builds_and_passes_the_strict_validator(self):
        for slug, name in VARIANTS:
            with self.subTest(composition=slug, variant=name):
                shutil.rmtree(self.root / 'src')
                shutil.copytree(test_site.STARTER, self.root / 'src')
                design.add_composition(self.root, slug, HOME, variant=name)
                ok, out = self.build()
                self.assertTrue(ok, out)
                self.assertEqual(self.strict_checks(), [])


class TestPageRhythm(unittest.TestCase):
    """The plan gives a composition another form when its neighbour has the same shape."""

    def test_no_blueprint_plans_three_sections_of_the_same_shape_in_a_row_when_a_variant_can_avoid_it(self):
        for slug in BLUEPRINTS:
            with self.subTest(blueprint=slug):
                plan = design.build_design_plan(slug)
                kept = [s for s in plan['sections'] if s['kind'] != 'hero']
                runs = layouts.rhythm_findings([s['shape'] for s in kept])
                for start, length, _ in runs:
                    for section in kept[start:start + length]:
                        if section['kind'] == 'composition':
                            self.assertEqual(layouts.variant_shapes(section['composition']), {},
                                             f'{section["composition"]} has a variant that would break the run')
                self.assertEqual(plan['layout_signature'].split(' | ')[2], ' '.join(s['shape'] for s in kept))

    def test_a_variant_is_chosen_only_to_break_a_repeated_shape_and_its_command_says_so(self):
        plan = design.build_design_plan('professional')
        features = next(s for s in plan['sections'] if s.get('composition') == 'features')
        self.assertEqual((features['variant'], features['shape']), ('columns', 'columns'))
        self.assertEqual(features['variant_reason'], 'the previous section is also cards')
        self.assertRegex(features['command'], r'add features --page src/pages/index.html --after [a-z-]+ --variant columns$')
        team = next(s for s in plan['sections'] if s.get('composition') == 'team')
        self.assertIsNone(team['variant'])
        self.assertIn('Form: the columns variant', design.format_design_plan(plan))

    def test_omitted_sections_do_not_count_as_neighbours(self):
        plan = design.build_design_plan('professional', omit={'team-profiles': 'no team page'})
        features = next(s for s in plan['sections'] if s.get('composition') == 'features')
        # faq (a list) now comes before features, so the omitted team (cards) is not its neighbour; features changes
        # only because the next section, metrics, is also cards and has no other form.
        self.assertEqual(features['variant_reason'], 'the next section is also cards and has no other form')

    def test_a_section_changes_when_the_next_repeats_it_and_cannot_change(self):
        forms = layouts.choose_forms(
            [{'kind': 'composition', 'composition': 'features'}, {'kind': 'composition', 'composition': 'metrics'}],
            'text', layouts.composition_shapes())
        self.assertEqual([f['shape'] for f in forms], ['columns', 'cards'])
        self.assertEqual(forms[1]['variant'], None)

    def test_rhythm_findings_report_runs_of_three(self):
        self.assertEqual(layouts.rhythm_findings(['cards', 'cards', 'cards', 'text', 'list', 'list']),
                         [(0, 3, 'cards')])
        self.assertEqual(layouts.rhythm_findings(['list', 'list', 'text']), [])


def varied(slug, name):
    """The stylesheet tests of the base (no dead class, no undefined token) with one composition variant added."""
    test = f'TestTemplateStylesheetWith{slug.title().replace("-", "")}{name.title()}'

    def setUp(self):
        test_site.TemplateCopy.setUp(self)
        design.add_composition(self.root, slug, HOME, variant=name)
        self.css = test_site.stylesheet(self.root)
    return {test: type(test, (test_site.TestTemplateStylesheet,), {'setUp': setUp})}


for _slug, _name in VARIANTS:
    globals().update(varied(_slug, _name))


class TestCommandLine(unittest.TestCase):
    def run_cli(self, *args, root=None):
        cmd = [sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py')]
        if root:
            cmd += ['--root', str(root)]
        return subprocess.run(cmd + list(args), capture_output=True, text=True, cwd=REPO)

    def test_list_names_every_theme_and_composition(self):
        result = self.run_cli('list')
        self.assertEqual(result.returncode, 0, result.stderr)
        for slug in THEMES + COMPOSITIONS + HEADERS + HEROES:
            self.assertIn(f'  {slug}', result.stdout)
        self.assertIn('terminal (default)', result.stdout)
        for slug in BLUEPRINTS:
            self.assertIn(f'  {slug}:', result.stdout)

    def test_theme_and_add_on_a_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(test_site.STARTER, root / 'src')
            result = self.run_cli('theme', 'sticker', root=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('✓ Theme sticker applied', result.stdout)
            result = self.run_cli('add', 'steps', root=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('<section class="section page-width steps"', result.stdout)
            page = root / 'src/pages/index.html'
            result = self.run_cli('add', 'gallery', '--page', 'src/pages/index.html', '--after', 'what-title', root=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            html = page.read_text(encoding='utf-8')
            self.assertLess(html.index('id="what-title"'), html.index('id="gallery-title"'))
            self.assertLess(html.index('id="gallery-title"'), html.index('aria-labelledby="pipeline-title"'))

    def test_header_on_a_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(test_site.STARTER, root / 'src')
            result = self.run_cli('header', 'centered', root=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('✓ Header layout centered applied', result.stdout)
            self.assertIn(layouts.HEADER_OPEN + 'centered', (root / 'src/css/site.css').read_text(encoding='utf-8'))
            result = self.run_cli('header', 'nope', root=root)
            self.assertEqual(result.returncode, 1)
            self.assertIn('there is no header "nope"', result.stderr)

    def test_a_relative_root_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(test_site.STARTER, root / 'src')
            for command in (('header', 'centered'), ('theme', 'sticker'), ('add', 'steps', '--page', 'src/pages/index.html'),
                            ('hero', 'split'), ('remove', 'steps')):
                with self.subTest(command=command):
                    result = subprocess.run([sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py'), '--root', '.',
                                             *command], capture_output=True, text=True, cwd=root)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn('src/', result.stdout)

    def test_hero_on_a_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(test_site.STARTER, root / 'src')
            result = self.run_cli('hero', 'split', root=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('✓ Hero layout split applied', result.stdout)
            self.assertIn('a real photograph of the business', result.stdout)
            self.assertIn('hero--split', (root / 'src/pages/index.html').read_text(encoding='utf-8'))
            result = self.run_cli('hero', 'split', '--page', 'src/pages/contact/index.html', root=root)
            self.assertEqual(result.returncode, 1)
            self.assertIn('id="hero"', result.stderr)
            self.assertIn('Nothing was written', result.stderr)

    def test_add_with_a_variant_and_change_it_on_a_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(test_site.STARTER, root / 'src')
            result = self.run_cli('add', 'gallery', '--page', 'src/pages/index.html', '--variant', 'mosaic', root=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('gallery gallery--mosaic', (root / 'src/pages/index.html').read_text(encoding='utf-8'))
            result = self.run_cli('variant', 'gallery', 'wide', root=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('✓ The gallery section now has the wide form', result.stdout)
            self.assertIn('gallery gallery--wide', (root / 'src/pages/index.html').read_text(encoding='utf-8'))
            result = self.run_cli('variant', 'gallery', 'carousel', root=root)
            self.assertEqual(result.returncode, 1)
            self.assertIn('no "carousel" variant', result.stderr)

    def test_an_unknown_name_fails_with_a_clear_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(test_site.STARTER, root / 'src')
            result = self.run_cli('add', 'carousel', root=root)
            self.assertEqual(result.returncode, 1)
            self.assertIn('there is no composition "carousel"', result.stderr)
            self.assertIn('Nothing was written', result.stderr)
            self.assertNotIn('Traceback', result.stderr)


if __name__ == '__main__':
    unittest.main()


class EveryThemePassesTheRecommendedCheck(unittest.TestCase):
    """AGENTS.md recommends `--readiness --minify --strict`. The minifier drops the last `;` of the :root block,
    and the colour audit must still read that last token (sticker's `--lime` was lost: a false REVIEW)."""

    def test_every_theme_passes_accessibility_with_minified_css(self):
        import contextlib
        import io
        import fixtures
        import readiness
        for slug in THEMES:
            with self.subTest(theme=slug), tempfile.TemporaryDirectory() as tmp:
                root = fixtures.copy_starter(Path(tmp) / 'site')
                design.apply_theme(root, slug)
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    report = readiness.create_readiness_report(root, out_dir=Path(tmp) / 'out', strict=True,
                                                               minify=True)
                self.assertEqual(report['accessibility']['status'], 'PASS',
                                 report['accessibility']['errors'] + report['accessibility']['review_notes'])

    def test_the_last_token_of_a_minified_root_is_read(self):
        import accessibility
        tokens = accessibility._root_tokens(':root{--die-cut:#111;--lime:#CAE649}')
        self.assertEqual(tokens['--lime'], '#CAE649')
