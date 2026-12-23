#!/usr/bin/env python3
"""Address and opening hours: one source in site.json, the same facts in the pages, the footer, the JSON-LD and
llms.txt, and nothing published when they are missing."""
import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / 'legible'))
sys.path.insert(0, str(HERE))
import business  # noqa: E402
import common  # noqa: E402
import fixtures  # noqa: E402
from test_engine import Project  # noqa: E402

HOURS = [
    {'days': ['Mo', 'Tu', 'We', 'Th', 'Fr'], 'opens': '12:00', 'closes': '16:00'},
    {'days': ['Fr', 'Sa'], 'opens': '20:00', 'closes': '23:30'},
    {'days': ['Su'], 'opens': '11:00', 'closes': '15:00'},
]
PLACE = dict(street_address='Calle Real 1', postal_code='28340', city='Valdemoro', region='Madrid',
             country_code='ES', opening_hours=HOURS)
ENTITY = [{'@type': 'BarOrPub', '@id': '{{site_url}}/#business', 'name': '{{site_name}}', 'url': '{{site_url}}',
           'address': '{{postal_address}}', 'openingHoursSpecification': '{{opening_hours_spec}}'}]
PAGE_BODY = '<section><h2>Visit</h2><p>{{address}}</p>{{opening_hours}}</section>'


class BusinessData(Project):

    def build_site(self, site=None, entity=ENTITY, body=PAGE_BODY):
        fixtures.make_project(self.root, site=site, entity=entity)
        jsonld = ('<script type="application/ld+json">{"@type": "WebPage", "@id": "{{page_url}}#webpage", '
                  '"url": "{{page_url}}", "name": "{{page_title}}"}</script>')
        fixtures.write(self.root, 'src/pages/index.html', fixtures.page('Home of the fixture', body + jsonld))
        fixtures.write(self.root, 'src/static/llms.txt', '# {{site_name}}\n\n{{llms_details}}\n## Pages\n\n{{llms_pages}}\n')
        ok, stdout, _ = self.run_build()
        self.assertTrue(ok, stdout)
        dist = self.root / 'dist'
        home = (dist / 'index.html').read_text(encoding='utf-8')
        graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', home, re.S).group(1))
        node = next(n for n in graph['@graph'] if str(n.get('@id', '')).endswith('/#business'))
        return home, node, (dist / 'llms.txt').read_text(encoding='utf-8')

    def test_one_source_reaches_page_footer_json_ld_and_llms(self):
        home, node, llms = self.build_site(PLACE)
        self.assertIn('Calle Real 1, 28340 Valdemoro, Madrid', home)
        self.assertIn('class="footer-contact"', home)
        self.assertEqual(home.count('Calle Real 1, 28340 Valdemoro, Madrid'), 2)  # the page and the footer
        self.assertIn('Monday–Friday', home)
        self.assertIn('Friday, Saturday', home)
        self.assertEqual(node['address'], {'@type': 'PostalAddress', 'streetAddress': 'Calle Real 1',
                                           'postalCode': '28340', 'addressLocality': 'Valdemoro',
                                           'addressRegion': 'Madrid', 'addressCountry': 'ES'})
        self.assertEqual(len(node['openingHoursSpecification']), 3)
        self.assertEqual(node['openingHoursSpecification'][1]['dayOfWeek'],
                         ['https://schema.org/Friday', 'https://schema.org/Saturday'])
        self.assertIn('- **Address:** Calle Real 1, 28340 Valdemoro, Madrid', llms)
        self.assertIn('- **Opening hours:** Monday–Friday 12:00–16:00; Friday, Saturday 20:00–23:30; '
                      'Sunday 11:00–15:00', llms)

    def test_the_hours_follow_the_language(self):
        home, _node, llms = self.build_site({**PLACE, 'language': 'es'})
        self.assertIn('Lunes–viernes', home)
        self.assertIn('Domingo', home)
        self.assertIn('- **Horario:** Lunes–viernes', llms)  # llms.txt speaks the site's language, like the pages
        self.assertIn('## Contacto y ubicación', llms)
        self.assertNotIn('Opening hours', llms)

    def test_llms_says_there_are_no_pages_in_the_site_language(self):
        import build
        self.assertEqual(build.render_llms_pages({}, [], '', build.UI['es']['llms_no_pages']),
                         '_Todavía no hay páginas indexables: todas llevan `noindex`._')

    def test_a_split_shift_shares_one_row(self):
        hours = {'opening_hours': [{'days': ['Mo', 'Tu', 'We', 'Th'], 'opens': '09:00', 'closes': '14:00'},
                                   {'days': ['Mo', 'Tu', 'We', 'Th'], 'opens': '16:00', 'closes': '20:00'},
                                   {'days': ['Fr'], 'opens': '09:00', 'closes': '15:00'}]}
        home, _node, llms = self.build_site({**PLACE, **hours, 'language': 'es'})
        self.assertIn('<span class="opening-hours-time">09:00–14:00 y 16:00–20:00</span>', home)
        self.assertEqual(home.count('Lunes–jueves'), 1)
        self.assertIn('Lunes–jueves 09:00–14:00 y 16:00–20:00; viernes 09:00–15:00', llms)

    def test_without_a_street_address_llms_names_the_area(self):
        place = {key: value for key, value in PLACE.items() if key not in ('street_address', 'postal_code')}
        _home, _node, llms = self.build_site({**place, 'opening_hours': [], 'language': 'es'}, body='<p>x</p>')
        self.assertIn('- **Zona:** Valdemoro, Madrid', llms)
        self.assertNotIn('Dirección', llms)

    def test_closed_days_are_listed_only_when_asked(self):
        hours = {'opening_hours': [{'days': ['Mo', 'Tu', 'Th', 'Fr', 'Sa', 'Su'], 'opens': '08:00', 'closes': '16:00'}]}
        home, _node, llms = self.build_site({**PLACE, **hours, 'language': 'es'})
        self.assertNotIn('Cerrado', home)
        home, _node, llms = self.build_site({**PLACE, **hours, 'language': 'es', 'opening_hours_closed': True})
        self.assertIn('<li><span class="opening-hours-days">Lunes, martes</span> '
                      '<span class="opening-hours-time">08:00–16:00</span></li>'
                      '<li><span class="opening-hours-days">Miércoles</span> '
                      '<span class="opening-hours-time">Cerrado</span></li>'
                      '<li><span class="opening-hours-days">Jueves–domingo</span> ', home)
        self.assertIn('Lunes, martes 08:00–16:00; miércoles cerrado; jueves–domingo 08:00–16:00', llms)
        with self.assertRaisesRegex(Exception, 'opening_hours_closed must be true or false'):
            self.build_site({**PLACE, **hours, 'opening_hours_closed': 'yes'})

    def test_without_the_data_nothing_empty_is_published(self):
        _home, node, llms = self.build_site(body='<p>Welcome.</p>')
        self.assertNotIn('address', node)
        self.assertNotIn('openingHoursSpecification', node)
        self.assertNotIn('Opening hours', llms)
        self.assertNotIn('\n\n\n', llms)

    def test_a_city_alone_is_not_an_address(self):
        _home, node, _llms = self.build_site({'city': 'Valdemoro'}, body='<p>Welcome.</p>')
        self.assertNotIn('address', node)

    def test_a_page_that_prints_missing_data_stops_the_build(self):
        for marker in ('{{address}}', '{{opening_hours}}'):
            with self.subTest(marker=marker):
                fixtures.make_project(self.root)
                fixtures.write(self.root, 'src/pages/index.html', fixtures.page('Home of the fixture', marker))
                with self.assertRaises(common.BuildError):
                    self.run_build()

    def test_wrong_hours_stop_the_build_naming_every_period(self):
        wrong = [{'days': ['Mon'], 'opens': '12:00', 'closes': '16:00'},
                 {'days': ['Mo'], 'opens': '25:00', 'closes': '16:00'},
                 {'days': ['Tu'], 'opens': '10:00'},
                 {'days': ['We', 'We'], 'opens': '10:00', 'closes': '12:00'}]
        with self.assertRaises(common.BuildError) as ctx:
            business.read_opening_hours({'opening_hours': wrong})
        message = str(ctx.exception)
        for number in range(1, 5):
            self.assertIn(f'period {number}', message)


if __name__ == '__main__':
    unittest.main()
