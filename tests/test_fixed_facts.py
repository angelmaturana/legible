#!/usr/bin/env python3
"""A change in site.json reaches the page of a look, and what an older look left as fixed text is reported."""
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
import fixed_facts  # noqa: E402
import fixtures  # noqa: E402
import looks  # noqa: E402
import readiness  # noqa: E402
from common import BuildError  # noqa: E402

SPLIT = [{'days': ['Mo', 'Tu'], 'opens': '08:00', 'closes': '14:30'}, {'days': ['Mo'], 'opens': '17:00', 'closes': '00:30'}]
# What the hospitality look of 2.3.0 wrote for SPLIT, with the other days closed.
OLD_SIGN = ('<ul class="ho-week"><li><b>L</b><span>8:00 – 14:30<br>17:00 – 0:30</span></li>'
            '<li><b>M</b><span>8:00 – 14:30</span></li>'
            + ''.join(f'<li class="ho-shut"><b>{day}</b><span>Cerrado</span></li>' for day in 'XJVSD') + '</ul>')


class FixedFacts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        fixtures.make_clean_project(self.root)
        self.page = self.root / 'src' / 'pages' / 'index.html'

    def set_site(self, **values):
        path = self.root / 'src' / 'data' / 'site.json'
        path.write_text(json.dumps({**json.loads(path.read_text(encoding='utf-8')), **values}), encoding='utf-8')

    def build(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertTrue(build.build(self.root, no_validate=True), output)
        return (self.root / 'dist' / 'index.html').read_text(encoding='utf-8')

    def findings(self):
        self.build()
        return [finding for finding in check_site.prelaunch_findings(self.root, self.root / 'dist')
                if finding[1].startswith((fixed_facts.STALE, fixed_facts.UNCONFIRMED))]

    def in_page(self, body, look='hospitality'):
        text = self.page.read_text(encoding='utf-8')
        start, end = text.index('<main'), text.index('</main>')
        self.page.write_text(f'{text[:start]}<main id="main" class="look look-{look}"><h1>Bar</h1>{body}{text[end:]}',
                             encoding='utf-8')


class TestTheLookFollowsSiteJson(FixedFacts):
    def setUp(self):
        super().setUp()
        self.set_site(language='es', opening_hours=SPLIT, opening_hours_closed=True, street_address='Calle Mayor, 3',
                      phone_e164='+34961234567', phone_display='961 234 567')

    def test_new_hours_change_the_sign(self):
        looks.apply_look(self.root, 'hospitality', replace=True)
        page = self.build()
        self.assertIn('<li><b>L</b><span>8:00 – 14:30<br>17:00 – 0:30</span></li>', page)
        self.assertIn('<li class="ho-shut"><b>D</b><span>Cerrado</span></li>', page)
        self.assertEqual(self.findings(), [])
        self.set_site(opening_hours=[{'days': ['Su'], 'opens': '10:00', 'closes': '15:00'}])
        page = self.build()
        self.assertIn('<li><b>D</b><span>10:00 – 15:00</span></li>', page)
        self.assertIn('<li class="ho-shut"><b>L</b><span>Cerrado</span></li>', page)
        self.assertNotIn('14:30', page)
        self.assertEqual(self.findings(), [])

    def test_a_new_address_and_phone_change_the_page(self):
        for look in ('hospitality', 'clinic', 'local-service'):
            with self.subTest(look=look):
                self.set_site(street_address='Calle Mayor, 3', phone_e164='+34961234567', phone_display='961 234 567')
                looks.apply_look(self.root, look, replace=True)
                self.build()
                self.set_site(street_address='Plaza "Nueva", 8', phone_e164='+34967654321', phone_display='967 654 321')
                page = self.build()
                self.assertNotIn('Calle Mayor', page)
                self.assertNotIn('961 234 567', page)
                self.assertIn('Plaza &quot;Nueva&quot;, 8' if look != 'local-service' else 'aria-label="967 654 321"', page)
                self.assertEqual(self.findings(), [])

    def test_an_unconfirmed_day_blocks_until_the_owner_says_it(self):
        self.set_site(opening_hours_closed=False)
        looks.apply_look(self.root, 'hospitality', replace=True)
        self.assertIn('<b>D</b><span data-sample>Cerrado</span>', self.build())
        found = self.findings()
        self.assertEqual(len(found), 1)
        self.assertIn('Wednesday, Thursday, Friday, Saturday, Sunday', found[0][1])
        self.assertEqual(check_site.prelaunch_severity(found[0]), 'blocking')

    def test_the_marker_without_hours_stops_the_build(self):
        looks.apply_look(self.root, 'hospitality', replace=True)
        self.set_site(opening_hours=[])
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(BuildError, '{{opening_week}}'):
            build.build(self.root, no_validate=True)


class TestOldPagesAreReported(FixedFacts):
    def setUp(self):
        super().setUp()
        self.set_site(language='es', opening_hours=SPLIT, opening_hours_closed=True)

    def test_a_fixed_sign_is_reported_only_when_it_differs(self):
        self.in_page(OLD_SIGN)
        self.assertEqual(self.findings(), [])
        self.set_site(opening_hours=[*SPLIT, {'days': ['Sa'], 'opens': '10:00', 'closes': '15:00'}])
        found = self.findings()
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][0], 'src/pages/index.html')
        self.assertIn('(Saturday)', found[0][1])
        self.assertIn('{{opening_week}}', found[0][2])
        report = readiness.create_readiness_report(self.root, strict=True, minify=True)
        items = [item for item in report['content']['findings'] if item['message'].startswith(fixed_facts.STALE)]
        self.assertEqual([item['severity'] for item in items], ['conditional'])

    def test_a_lost_shift_and_a_day_now_closed_are_reported(self):
        self.in_page(OLD_SIGN)
        self.set_site(opening_hours=[{'days': ['Mo'], 'opens': '08:00', 'closes': '14:30'}])
        self.assertIn('(Monday, Tuesday)', self.findings()[0][1])

    def test_the_same_hours_written_another_way_are_not_reported(self):
        self.set_site(opening_hours=[{'days': ['Mo', 'Tu'], 'opens': '08:00', 'closes': '16:00'}])
        for rows in ('<li><b>Lunes</b> 8.00-16.00</li><li><b>Martes</b> 8 a 16 h</li>',
                     '<li><b>Mon</b> 8 am – 4 pm</li><li><b>Tue.</b> 8:00 am – 4:00 pm</li><li><b>Wed</b> Closed</li>',
                     '<li><b>L–M</b> 8:00 – 16:00</li>'):
            with self.subTest(rows=rows):
                self.in_page(f'<ul class="ho-week">{rows}</ul>')
                self.assertEqual(self.findings(), [])
        self.in_page('<ul class="ho-week"><li><b>L–M</b> 9:00 – 16:00</li></ul>')
        self.assertEqual(len(self.findings()), 1)

    def test_a_fixed_address_is_reported_and_a_heading_is_not(self):
        self.set_site(street_address='Plaza Nueva, 8')
        for heading, count in (('Calle Mayor, 3', 1), ('C/ Mayor 3', 1), ('12 Example Street', 1), ('Plaza Nueva 8', 0),
                               ('Te esperamos', 0), ('Reserva en 24 h', 0), ('{{street_address}}', 0)):
            with self.subTest(heading=heading):
                self.in_page(f'<h2 id="conversion-title">{heading}</h2>')
                self.assertEqual(len(self.findings()), count)

    def test_a_fixed_label_of_the_large_phone_is_reported(self):
        self.set_site(phone_e164='+34967654321', phone_display='967 654 321')
        for label, count in (('961 234 567', 1), ('967 654 321', 0), ('+34 967 654 321', 0), ('{{phone_display}}', 0)):
            with self.subTest(label=label):
                self.in_page(f'<a href="tel:+{{{{phone_digits}}}}"><svg viewBox="0 0 9 9" role="img" aria-label="{label}">'
                             '<text x="0">{{phone_display}}</text></svg></a>', 'local-service')
                self.assertEqual(len(self.findings()), count)


if __name__ == '__main__':
    unittest.main()
