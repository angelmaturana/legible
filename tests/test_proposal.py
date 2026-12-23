#!/usr/bin/env python3
"""Tests of `legible/proposal.py`: three visual options per blueprint and their static previews.

    python3 -B -m unittest tests.test_proposal
"""
import contextlib
import io
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_site  # noqa: E402

REPO = test_site.REPO
sys.path.insert(0, str(REPO / 'legible'))
import accessibility  # noqa: E402
import design  # noqa: E402
import layouts  # noqa: E402
import proposal  # noqa: E402

BLUEPRINTS = design.blueprint_names()
HOME = Path('src') / 'pages' / 'index.html'


def pieces(option):
    return {'theme': option['theme']['name'], 'header': option['header']['name'], 'hero': option['hero']['name'],
            'forms': option['forms']}


class TestOptions(unittest.TestCase):
    def test_every_blueprint_gets_three_options_with_fixed_roles_inside_its_own_choices(self):
        for slug in BLUEPRINTS:
            for material in ((), ('photo',), ('photo', 'facts')):
                with self.subTest(blueprint=slug, material=material):
                    result = proposal.build_options(slug, material=material)
                    data = design.read_blueprint(slug)
                    options = result['options']
                    self.assertEqual([o['label'] for o in options], ['A', 'B', 'C'])
                    self.assertEqual([o['role'] for o in options], ['safest', 'most different', 'in between'])
                    for option in options:
                        self.assertIn(option['theme']['name'], data['theme_suggestions'])
                        self.assertIn(option['header']['name'], data['header_options'])
                        self.assertIn(option['hero']['name'], data['hero_options'] + [layouts.DEFAULT_HERO])
                        self.assertIn(option['hero']['requires'], (None, *material),
                                      'a hero that needs a photograph or facts only when the owner has them')
                    keys = [json.dumps(pieces(o), sort_keys=True) for o in options]
                    self.assertEqual(len(set(keys)), 3, 'three different options')
                    for option in options:
                        for other, differs in option['differs_from'].items():
                            if len(differs) < 2:
                                self.assertTrue(result['notes'], f'{option["label"]} and {other} are close: say so')

    def test_option_a_is_the_plan(self):
        for slug in BLUEPRINTS:
            with self.subTest(blueprint=slug):
                result = proposal.build_options(slug, material=('photo',))
                plan, a = result['plan'], result['options'][0]
                self.assertEqual((a['theme']['name'], a['header']['name'], a['hero']['name']),
                                 (plan['theme']['name'], plan['header']['name'], plan['hero']['name']))
                self.assertEqual(a['signature'], plan['layout_signature'])
                planned = {s['composition']: s['variant'] for s in plan['sections'] if s.get('variant')}
                self.assertEqual(a['forms'], planned)

    def test_most_blueprints_give_options_that_differ_in_at_least_two_pieces(self):
        for slug in BLUEPRINTS:
            with self.subTest(blueprint=slug):
                result = proposal.build_options(slug, material=('photo', 'facts'))
                for option in result['options']:
                    self.assertTrue(all(len(d) >= 2 for d in option['differs_from'].values()), option['differs_from'])

    def test_the_owners_theme_is_kept_and_only_the_form_varies(self):
        result = proposal.build_options('hospitality', theme='noir', material=('photo',))
        self.assertEqual({o['theme']['name'] for o in result['options']}, {'noir'})
        self.assertTrue(result['theme_fixed_by_owner'])
        self.assertEqual(len({json.dumps(pieces(o), sort_keys=True) for o in result['options']}), 3)
        self.assertIn("The owner's theme is kept", proposal.format_options(result))

    def test_count_and_unknown_material_are_checked(self):
        self.assertEqual(len(proposal.build_options('saas', count=1)['options']), 1)
        self.assertEqual(len(proposal.build_options('saas', count=2)['options']), 2)
        for count in (0, 4):
            with self.assertRaises(design.Problem):
                proposal.build_options('saas', count=count)
        with self.assertRaises(design.Problem):
            proposal.build_options('saas', material=('video',))

    def test_the_commands_of_an_option_give_the_site_its_layout(self):
        result = proposal.build_options('professional', material=('facts',))
        option = result['options'][1]
        copy = test_site.TemplateCopy('run')
        copy.setUp()
        self.addCleanup(copy.doCleanups)
        root = copy.root
        for command in option['commands']:
            args = command.split()[4:]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(design.main(['--root', str(root)] + args), 0, command)
        layout = layouts.site_layout(root)
        self.assertEqual(layout['header'], option['header']['name'])
        self.assertEqual(layout['pages']['index.html']['hero'], option['hero']['name'])
        added = {s['name']: s['variant'] for s in layout['pages']['index.html']['sections']
                 if s['variant'] not in ('custom',)}
        for name, variant in option['forms'].items():
            self.assertEqual(added[name], variant)


class TestPreviews(test_site.TemplateCopy):
    def test_previews_are_static_self_contained_and_written_only_in_intake(self):
        before = {p: p.read_bytes() for p in (self.root / 'src').rglob('*') if p.is_file()}
        result = proposal.build_options('hospitality', material=('photo',))
        index = proposal.write_previews(self.root, result, 'Bar Colón')
        target = self.root / 'intake' / 'previews'
        self.assertEqual(index, target / 'index.html')
        listing = index.read_text(encoding='utf-8')
        for label in 'abc':
            page = (target / label / 'index.html').read_text(encoding='utf-8')
            css = (target / label / 'site.css').read_text(encoding='utf-8')
            self.assertIn(f'href="{label}/index.html"', listing)
            self.assertTrue((target / label / 'logo.svg').is_file())
            self.assertIn('Bar Colón', page)
            self.assertIn('noindex', page)
            for text in (page, css, listing):
                self.assertNotRegex(text, r'<script|https?://(?!www\.w3\.org)', 'no script, no external resource')
            self.assertNotRegex(page, r'\{\{|src="/|href="/', 'markers resolved, paths relative to the folder')
            self.assertTrue(accessibility.audit_stylesheet(css).passed)
        self.assertTrue((target / 'assets' / 'photo.svg').is_file())
        self.assertIn('hero--split', (target / 'a' / 'index.html').read_text(encoding='utf-8'))
        self.assertEqual(before, {p: p.read_bytes() for p in (self.root / 'src').rglob('*') if p.is_file()})
        self.assertFalse((self.root / 'dist').exists())

    def test_previews_use_a_short_action_and_the_site_language(self):
        self.site(language='es')
        result = proposal.build_options('hospitality', material=('photo',), action='visit')
        index = proposal.write_previews(self.root, result, 'Bar Colón')
        page = (self.root / 'intake' / 'previews' / 'a' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('<html lang="es">', page)
        self.assertIn('Vista previa de la opción A', page)
        self.assertIn('>Ven a vernos</a>', page)
        self.assertNotIn('ask separately', page, 'the blueprint label is a note for the author, not button text')
        self.assertIn('>Contacto</a>', page)
        self.assertNotIn('lang="en"', page, 'the sample copy is in the language of the site')
        self.assertIn('Una frase que diga qué hace distinto a este sitio', page)
        listing = index.read_text(encoding='utf-8')
        self.assertIn('<html lang="es">', listing)
        self.assertIn('Opción A: la más segura', listing)

    def test_option_commands_keep_the_plan_order_above_the_conversion(self):
        option = proposal.build_options('hospitality', material=('photo',))['options'][1]
        adds = [c for c in option['commands'] if ' add ' in c]
        self.assertIn('--after hero', adds[0])
        for previous, command in zip(adds, adds[1:]):
            slug = previous.split(' add ')[1].split()[0]
            self.assertIn(f'--after {design.composition_section_id(slug)}', command)
        page = self.root / 'src' / 'pages' / 'index.html'
        text = page.read_text(encoding='utf-8')
        start = text.index('<section class="section page-width" id="what"')
        end = text.rindex('</main>')
        conversion = '<section class="section page-width" id="conversion"><h2>Visit</h2></section>\n'
        page.write_text(text[:start] + conversion + text[end:], encoding='utf-8')
        for command in adds:
            argv = command.split()[4:]
            run = subprocess.run([sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py'),
                                  '--root', str(self.root), *argv], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
        text = page.read_text(encoding='utf-8')
        positions = [text.index(f'id="{design.composition_section_id(c.split(" add ")[1].split()[0])}"') for c in adds]
        self.assertEqual(positions, sorted(positions))
        self.assertLess(positions[-1], text.index('id="conversion"'))

    def test_previews_refuse_a_folder_outside_intake(self):
        result = proposal.build_options('saas', count=1)
        with self.assertRaises(design.Problem):
            proposal.write_previews(self.root, result, out='src/pages/preview')
        self.assertFalse((self.root / 'src' / 'pages' / 'preview').exists())

    def test_options_cli_text_json_and_preview(self):
        cmd = [sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py'), '--root', str(self.root), 'options']
        text = subprocess.run(cmd + ['events', '--pieces'], capture_output=True, text=True)
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn('Option B: most different', text.stdout)
        data = subprocess.run(cmd + ['events', '--pieces', '--format', 'json', '--preview'], capture_output=True, text=True)
        self.assertEqual(data.returncode, 0, data.stderr)
        parsed = json.loads(data.stdout)
        self.assertEqual(len(parsed['options']), 3)
        self.assertNotIn('plan', parsed)
        self.assertTrue(Path(parsed['preview']).is_file())
        bad = subprocess.run(cmd + ['events', '--has', 'video'], capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)
        self.assertTrue(re.search(r'invalid choice', bad.stderr))


class TestSeed(unittest.TestCase):
    """The site's name seeds the options: the same name gives the same options, two bars get different ones."""
    BARS = ('Bar Colón', 'La Taberna', 'Casa Lola', 'El Rincón', 'Bar Pepe', 'Café Central', 'La Bodeguita',
            'Mesón del Arco', 'Bar Sol', 'El Faro', 'La Parra', 'Bar Manolo', 'Cervecería Norte', 'El Patio',
            'La Cepa', 'Bar Lucía', 'El Puerto', 'Casa Paco', 'La Esquina', 'Bar Triana')

    def test_the_same_seed_gives_the_same_options(self):
        first = proposal.build_options('hospitality', material=('photo',), seed='Bar Colón')
        again = proposal.build_options('hospitality', material=('photo',), seed='Bar Colón')
        self.assertEqual(first['options'], again['options'])
        self.assertEqual(first['seed'], 'Bar Colón')

    def test_a_is_always_the_plan_and_twenty_bars_get_at_least_five_different_sets(self):
        data = design.read_blueprint('hospitality')
        plan = design.build_design_plan('hospitality', material=('photo', 'facts'))
        others = set()
        for name in self.BARS:
            options = proposal.build_options('hospitality', material=('photo', 'facts'), seed=name)['options']
            a = options[0]
            self.assertEqual((a['theme']['name'], a['header']['name'], a['hero']['name']),
                             (plan['theme']['name'], plan['header']['name'], plan['hero']['name']), name)
            others.add(tuple((o['theme']['name'], o['header']['name'], o['hero']['name'],
                              json.dumps(o['forms'], sort_keys=True)) for o in options[1:]))
            for option in options:
                self.assertIn(option['header']['name'], data['header_options'])
                self.assertIn(option['hero']['name'], data['hero_options'])
        self.assertGreaterEqual(len(others), 5)

    def test_the_seed_never_overrides_the_owner_or_the_material(self):
        for name in self.BARS[:5]:
            result = proposal.build_options('hospitality', theme='noir', seed=name)
            self.assertEqual({o['theme']['name'] for o in result['options']}, {'noir'})
            self.assertFalse({o['hero']['requires'] for o in result['options']} - {None})

    def test_the_cli_seeds_with_the_name_and_seed_asks_for_another_set(self):
        cmd = [sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py'), 'options', 'hospitality',
               '--has', 'photo', '--format', 'json']
        run = lambda *extra: json.loads(subprocess.run(cmd + list(extra), capture_output=True, text=True,  # noqa: E731
                                                       check=True).stdout)
        named = run('--name', 'Bar Colón')
        self.assertEqual(named['seed'], 'Bar Colón')
        self.assertEqual(named['options'], run('--name', 'Bar Colón')['options'])
        other = [run('--name', 'Bar Colón', '--seed', str(n)) for n in range(1, 4)]
        self.assertEqual(other[0]['seed'], 'Bar Colón:1')
        self.assertTrue(any(o['options'] != named['options'] for o in other))


if __name__ == '__main__':
    unittest.main()
