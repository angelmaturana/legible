#!/usr/bin/env python3
"""Tests of `legible/layouts.py`: the layout signature (header, hero and section shapes) read from a site's sources.

    python3 -B -m unittest tests.test_layouts
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_site  # noqa: E402

REPO = test_site.REPO
sys.path.insert(0, str(REPO / 'legible'))
import design  # noqa: E402
import layouts  # noqa: E402

HOME = Path('src') / 'pages' / 'index.html'


class TestShapesInTheCatalogue(unittest.TestCase):
    def test_every_composition_declares_a_known_shape(self):
        shapes = layouts.composition_shapes()
        self.assertEqual(sorted(shapes), design.names('compositions'))
        for slug, entry in shapes.items():
            with self.subTest(composition=slug):
                self.assertIn(entry['shape'], layouts.SHAPES)
                for variant, shape in entry['variants'].items():
                    self.assertRegex(variant, design.SLUG)
                    self.assertIn(shape, layouts.SHAPES)

    def test_variants_are_parsed_in_catalogue_order(self):
        self.assertEqual(layouts.parse_variants('list=list, columns = columns'),
                         {'list': 'list', 'columns': 'columns'})
        self.assertEqual(layouts.parse_variants(''), {})


class TestPageLayout(unittest.TestCase):
    def test_hand_written_sections_are_read_from_their_markup(self):
        html = ('<main><section class="hero inner-hero page-width" id="hero"><h1>T</h1></section>'
                '<section class="section" id="a"><div class="card-grid"><article class="card">x</article></div></section>'
                '<section class="section" id="b"><div class="dark-band">x</div></section>'
                '<section class="section" id="c"><figure><img src="/x.jpg" alt=""></figure></section>'
                '<section class="section" id="d"><p>Prose <section>nested</section></p></section></main>')
        layout = layouts.page_layout(html)
        self.assertEqual(layout['hero'], 'stack')
        self.assertEqual([s['shape'] for s in layout['sections']], ['cards', 'band', 'media', 'text'])
        self.assertEqual([s['name'] for s in layout['sections']], ['a', 'b', 'c', 'd'])

    def test_a_composition_takes_the_shape_of_its_header_and_its_variant(self):
        shapes = {'features': {'shape': 'cards', 'variants': {'list': 'list'}}}
        plain = layouts.page_layout('<main><section class="section features" id="features"></section></main>',
                                    shapes=shapes)
        varied = layouts.page_layout('<main><section class="section features features--list" id="features">'
                                     '</section></main>', shapes=shapes)
        self.assertEqual(plain['sections'], [{'name': 'features', 'variant': 'default', 'shape': 'cards'}])
        self.assertEqual(varied['sections'], [{'name': 'features', 'variant': 'list', 'shape': 'list'}])

    def test_a_hero_variant_is_its_modifier_class_and_an_inner_page_title_is_not_a_hero(self):
        hero = layouts.page_layout('<main><section class="hero inner-hero hero--band" id="hero"></section></main>')
        inner = layouts.page_layout('<main><section class="inner-hero page-width"><h1>T</h1></section>'
                                    '<section class="section"><p>x</p></section></main>')
        none = layouts.page_layout('<main><section class="section"><p>x</p></section></main>')
        self.assertEqual(hero['hero'], 'band')
        self.assertEqual((inner['hero'], len(inner['sections'])), ('inner', 1))
        self.assertIsNone(none['hero'])

    def test_the_header_layout_is_the_marked_block_of_the_stylesheet(self):
        self.assertEqual(layouts.header_layout('.a { color: red; }'), 'bar')
        css = f'{layouts.HEADER_OPEN}centered ---- */\n.x {{}}\n{layouts.HEADER_CLOSE}\n'
        self.assertEqual(layouts.header_layout(css), 'centered')


class TestSiteLayout(test_site.TemplateCopy):
    def test_the_starter_home_has_the_default_header_and_hero(self):
        layout = layouts.site_layout(self.root)
        self.assertEqual(layouts.signature(layout), 'bar | stack | cards cards band text text')
        self.assertEqual(layout['pages']['contact/index.html']['hero'], 'inner')

    def test_an_added_composition_appears_in_place_with_its_shape(self):
        design.add_composition(self.root, 'gallery', HOME, after='what-title')
        sections = layouts.site_layout(self.root)['pages']['index.html']['sections']
        self.assertEqual([s['name'] for s in sections][:2], ['what', 'gallery'])
        self.assertEqual(sections[1]['shape'], 'media')

    def test_signature_cli_is_read_only_and_has_a_json_view(self):
        before = {p: p.read_bytes() for p in (self.root / 'src').rglob('*') if p.is_file()}
        cmd = [sys.executable, '-B', '-I', str(REPO / 'legible' / 'design.py'), '--root', str(self.root)]
        text = subprocess.run(cmd + ['signature', '--page', 'index.html'], capture_output=True, text=True)
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn('signature: bar | stack | cards cards band text text', text.stdout)
        data = subprocess.run(cmd + ['signature', '--format', 'json'], capture_output=True, text=True)
        self.assertEqual(json.loads(data.stdout)['pages']['index.html']['hero'], 'stack')
        missing = subprocess.run(cmd + ['signature', '--page', 'nope.html'], capture_output=True, text=True)
        self.assertEqual(missing.returncode, 1)
        self.assertIn('there is no source page "nope.html"', missing.stderr)
        self.assertEqual(before, {p: p.read_bytes() for p in (self.root / 'src').rglob('*') if p.is_file()})


if __name__ == '__main__':
    unittest.main()
