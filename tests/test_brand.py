#!/usr/bin/env python3
"""Brand files: a provisional typographic logo from the site's name and theme, and the size checks that keep
the favicon and touch icon right whatever tool made them."""
import json
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / 'legible'))
sys.path.insert(0, str(HERE))
import build  # noqa: E402
import check_site  # noqa: E402
import design  # noqa: E402
import fixtures  # noqa: E402


class Starter(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = fixtures.copy_starter(Path(tmp.name) / 'site')

    def set_site(self, **values):
        path = self.root / 'src/data/site.json'
        config = json.loads(path.read_text(encoding='utf-8'))
        config.update(values)
        path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')

    def brand_findings(self):
        return {(file, check_site.prelaunch_severity((file, message, action)))
                for file, message, action in check_site._prelaunch_brand(self.root)}


class ProvisionalLogo(Starter):

    def test_the_logo_is_the_name_in_the_theme_colours_and_is_reported_until_replaced(self):
        self.set_site(site_name='Café <Río> & Sol')
        design.apply_theme(self.root, 'orchard')
        path = design.write_provisional_logo(self.root)
        svg = path.read_text(encoding='utf-8')
        root = ET.fromstring(svg)  # well-formed, with the name escaped
        ns = '{http://www.w3.org/2000/svg}'
        self.assertEqual(root.find(ns + 'text').text, 'Café <Río> & Sol')
        tokens = design._root_tokens((self.root / 'src/css/site.css').read_text(encoding='utf-8'))
        self.assertEqual(root.find(ns + 'text').get('fill'), tokens['--text'])
        self.assertEqual(root.find(ns + 'rect').get('fill'), tokens['--accent'])
        self.assertNotIn('http', re.sub(r'xmlns="[^"]+"', '', svg), 'no external resource or web font')
        self.assertIn(('src/static/images/logo.svg', 'conditional'), self.brand_findings())
        width, height, problem = build.read_svg_ratio(path)
        self.assertIsNone(problem)
        self.assertGreater(width / height, 1)
        self.assertIsNone(root.find(ns + 'text').get('textLength'), 'the system font is never stretched')

    def test_a_long_name_goes_on_two_lines_and_keeps_the_header_height(self):
        svg = design.provisional_logo('Abogados Lerma y Asociados', '#111111', '#222222', 'serif')
        root = ET.fromstring(svg)
        lines = [node.text for node in root.findall('{http://www.w3.org/2000/svg}text')]
        self.assertEqual(lines, ['Abogados Lerma', 'y Asociados'])
        width, height = (float(value) for value in root.get('viewBox').split()[2:])
        self.assertGreater(width / height, 4.5)

    def test_an_empty_name_is_refused(self):
        self.set_site(site_name='  ')
        with self.assertRaises(design.Problem):
            design.write_provisional_logo(self.root)


class BrandFileSizes(Starter):

    def test_the_shipped_files_have_the_right_sizes(self):
        self.assertEqual(self.brand_findings(), set())

    def test_a_favicon_without_the_three_sizes_is_reported(self):
        (self.root / 'src/static/favicon.ico').write_bytes(b'\x00\x00\x01\x00\x01\x00' + bytes([64, 64]) + bytes(14))
        self.assertIn(('src/static/favicon.ico', 'conditional'), self.brand_findings())

    def test_a_touch_icon_of_another_size_is_reported(self):
        (self.root / 'src/static/images/apple-touch-icon.png').write_bytes(fixtures.png_header(512, 512))
        self.assertIn(('src/static/images/apple-touch-icon.png', 'conditional'), self.brand_findings())


if __name__ == '__main__':
    unittest.main()
