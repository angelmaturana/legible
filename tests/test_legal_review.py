"""Guided legal-review inventory: evidence detection, legal-page state and CLI output."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import sys

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'legible'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import fixtures  # noqa: E402
import legal_review  # noqa: E402
import check_site  # noqa: E402


class LegalReviewFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        fixtures.make_project(self.root)

    def write(self, rel, text):
        fixtures.write(self.root, rel, text)

    def update_site(self, **changes):
        path = self.root / 'src' / 'data' / 'site.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data.update(changes)
        path.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')


class TestLegalInventory(LegalReviewFixture):
    def test_default_missing_legal_pages_and_pending_data_are_reported(self):
        inventory = legal_review.legal_inventory(self.root)
        self.assertEqual(inventory['legal_data_level'], 'pending')
        self.assertEqual(len(inventory['pages']), 3)
        self.assertTrue(all(not page['exists'] for page in inventory['pages']))

    def test_legal_data_level_full_minimal_and_pending_is_availability_only(self):
        self.update_site(legal_name='Fixture Legal Name', legal_tax_id='TAX-123',
                         legal_address='1 Test Street', legal_jurisdiction='Test jurisdiction')
        inventory = legal_review.legal_inventory(self.root)
        self.assertEqual(inventory['legal_data_level'], 'full')
        self.update_site(legal_tax_id='', legal_address='', legal_jurisdiction='')
        inventory = legal_review.legal_inventory(self.root)
        self.assertEqual(inventory['legal_data_level'], 'minimal')
        self.update_site(legal_name='', contact_email='', phone_e164='')
        inventory = legal_review.legal_inventory(self.root)
        self.assertEqual(inventory['legal_data_level'], 'pending')

    def test_legal_page_publish_and_review_states_are_parsed(self):
        self.write('src/pages/privacy-policy/index.html',
                   '---\ntitle: Privacy\ndescription: Privacy page description long enough\n'
                   'publish: false\nlegal_review: pending\n---\n<p>Draft</p>')
        self.write('src/pages/legal-notice/index.html',
                   '---\ntitle: Notice\ndescription: Notice page description long enough\n'
                   'publish: true\nlegal_review: professional-reviewed\n---\n<p>Reviewed</p>')
        pages = {p['slug']: p for p in legal_review.legal_inventory(self.root)['pages']}
        self.assertFalse(pages['privacy-policy']['published'])
        self.assertEqual(pages['privacy-policy']['review'], 'pending')
        self.assertTrue(pages['legal-notice']['published'])
        self.assertEqual(pages['legal-notice']['review'], 'professional-reviewed')

    def test_the_front_matter_reads_the_same_here_and_in_the_build(self):
        for text in ('---\npublish: false\n---\nx', '---\npublish : false\n---\nx', '---\n  publish: false\n---\nx',
                     '--- \npublish: false\n--- \t\nx', '---\r\npublish: false \r\n---\r\nx'):
            with self.subTest(text=text):
                self.assertEqual(build.parse_front_matter(text), ({'publish': 'false'}, 'x'))
                self.assertEqual(legal_review._front_matter(text), {'publish': 'false'})

    def test_legal_page_front_matter_finds_translated_routes(self):
        self.write('src/pages/aviso-legal/index.html',
                   '---\ntitle: Aviso\ndescription: Aviso legal description long enough\n'
                   'publish: true\nlegal_page: legal-notice\nlegal_review: owner-reviewed\n---\n<p>Aviso</p>')
        self.write('src/pages/legal/privacidad/index.html',
                   '---\ntitle: Privacidad\ndescription: Privacy description long enough\n'
                   'publish: false\nlegal_page: privacy-policy\nlegal_review: pending\n---\n<p>Borrador</p>')
        pages = {p['kind']: p for p in legal_review.legal_inventory(self.root)['pages']}
        self.assertEqual(pages['legal-notice']['file'], 'src/pages/aviso-legal/index.html')
        self.assertEqual(pages['legal-notice']['slug'], 'aviso-legal')
        self.assertEqual(pages['legal-notice']['review'], 'owner-reviewed')
        self.assertTrue(pages['legal-notice']['published'])
        self.assertEqual(pages['privacy-policy']['file'], 'src/pages/legal/privacidad/index.html')
        self.assertFalse(pages['cookie-policy']['exists'])
        self.assertIn('legal_page: cookie-policy', pages['cookie-policy']['file'])

    def test_legal_page_wins_over_the_folder_name_and_an_unknown_kind_is_reported(self):
        self.write('src/pages/legal-notice/index.html',
                   '---\ntitle: Old\ndescription: Old notice description long enough\n'
                   'publish: false\nlegal_review: pending\n---\n<p>Old</p>')
        self.write('src/pages/aviso/index.html',
                   '---\ntitle: Aviso\ndescription: Aviso legal description long enough\n'
                   'legal_page: legal-notice\nlegal_review: pending\n---\n<p>Aviso</p>')
        self.write('src/pages/terminos/index.html',
                   '---\ntitle: Terms\ndescription: Terms description long enough\n'
                   'legal_page: terms\nlegal_review: pending\n---\n<p>Terms</p>')
        pages = legal_review.legal_inventory(self.root)['pages']
        notices = [p for p in pages if p['kind'] == 'legal-notice']
        self.assertEqual([p['slug'] for p in notices], ['aviso'])
        unknown = [p for p in pages if p['kind'] == 'terms']
        self.assertEqual(len(unknown), 1)
        self.assertTrue(unknown[0]['review'].startswith('invalid status: unknown legal_page "terms"'))

    def test_a_page_without_a_review_state_is_not_recorded_and_not_invalid(self):
        for line, expected in (('', 'not recorded'), ('legal_review:\n', 'not recorded'),
                               ('legal_review: done\n', 'invalid status: done')):
            with self.subTest(line=line):
                self.write('src/pages/legal-notice/index.html',
                           f'---\ntitle: Notice\ndescription: Notice description long enough\n{line}---\n<p>Notice</p>')
                pages = {p['kind']: p for p in legal_review.legal_inventory(self.root)['pages']}
                self.assertEqual(pages['legal-notice']['review'], expected)
                self.assertEqual(legal_review.page_status(pages['legal-notice']), legal_review.WARN)

    def combined_page(self, kinds, review='owner-reviewed'):
        self.write('src/pages/legal/index.html',
                   '---\ntitle: Legal\ndescription: Legal page description long enough\n'
                   f'legal_page: {kinds}\nlegal_review: {review}\n---\n<p>Write to us on WhatsApp.</p>')
        return legal_review.legal_inventory(self.root)

    def test_one_page_that_declares_several_kinds_counts_for_each(self):
        self.update_site(whatsapp_e164='+34600000000')
        inventory = self.combined_page('legal-notice, privacy-policy, cookie-policy')
        self.assertEqual([(p['kind'], p['slug'], p['review']) for p in inventory['pages']],
                         [(kind, 'legal', 'owner-reviewed') for kind in legal_review.LEGAL_PAGES])
        self.assertTrue(inventory['channels'][0]['named_in_privacy_policy'])

    def test_a_kind_the_combined_page_does_not_declare_is_still_missing(self):
        self.update_site(whatsapp_e164='+34600000000')
        inventory = self.combined_page('legal-notice, cookie-policy')
        self.assertEqual([p['kind'] for p in inventory['pages'] if not p['exists']], ['privacy-policy'])
        self.assertFalse(inventory['channels'][0]['named_in_privacy_policy'])

    def test_spaces_repeats_and_a_final_comma_are_harmless_and_an_unknown_kind_is_named_alone(self):
        pages = self.combined_page('privacy-policy ,legal-notice,terms, privacy-policy,')['pages']
        self.assertEqual([(p['kind'], p['exists']) for p in pages],
                         [('legal-notice', True), ('privacy-policy', True), ('cookie-policy', False), ('terms', True)])
        self.assertTrue(pages[-1]['review'].startswith('invalid status: unknown legal_page "terms"'))

    def test_analytics_tag_manager_maps_video_ads_forms_and_payment_are_detected(self):
        self.write('src/pages/index.html', '''---
title: Home
description: Home page description long enough
---
<main>
<script async src="https://www.googletagmanager.com/gtag/js?id=G-ABC123"></script>
<script>gtag('config', 'G-ABC123');</script>
<script src="https://www.googletagmanager.com/gtm.js?id=GTM-ABCD"></script>
<iframe src="https://www.google.com/maps/embed?x=1"></iframe>
<iframe src="https://www.youtube-nocookie.com/embed/abc"></iframe>
<script>fbq('init', '123');</script>
<form action="https://formspree.io/f/demo"></form>
<script src="https://js.stripe.com/v3/"></script>
</main>''')
        items = legal_review.detect_integrations(self.root)
        labels = {item['label'] for item in items}
        self.assertTrue({'Google Analytics', 'Google Tag Manager', 'Google Maps', 'YouTube embed',
                         'Meta Pixel', 'Formspree', 'Stripe', 'HTML form'}.issubset(labels), labels)

    def test_browser_storage_apis_are_detected(self):
        self.write('src/static/scripts/site.js', 'document.cookie = "x=1"; localStorage.setItem("a", "b");')
        items = legal_review.detect_integrations(self.root)
        self.assertIn('Browser storage / cookie API', {item['label'] for item in items})

    def test_external_css_imports_and_assets_are_detected(self):
        self.write('src/css/site.css', '''@import url('https://fonts.vendor.example/site.css');
@font-face { src: url(https://cdn.vendor.example/font.woff2); }''')
        items = legal_review.detect_integrations(self.root)
        labels = {item['label'] for item in items}
        self.assertIn('External CSS import: fonts.vendor.example', labels)
        self.assertIn('External CSS asset: cdn.vendor.example', labels)

    def test_generic_external_script_and_iframe_are_reported_by_host(self):
        self.write('src/pages/index.html', '''---
title: Home
description: Home page description long enough
---
<script src="https://cdn.vendor.example/app.js"></script>
<iframe src="https://player.vendor.example/widget"></iframe>''')
        items = legal_review.detect_integrations(self.root)
        labels = {item['label'] for item in items}
        self.assertIn('External script: cdn.vendor.example', labels)
        self.assertIn('External iframe: player.vendor.example', labels)

    def test_javascript_network_requests_are_detected(self):
        self.write('src/static/scripts/site.js', '''
fetch('https://api.vendor.example/contact', {method: 'POST'});
const xhr = new XMLHttpRequest();
xhr.open('GET', 'https://legacy.vendor.example/data');
navigator.sendBeacon('https://metrics.vendor.example/hit', 'x');
const socket = new WebSocket('wss://stream.vendor.example/live');
axios.post('https://crm.vendor.example/lead', {});
''')
        items = legal_review.detect_integrations(self.root)
        labels = {item['label'] for item in items}
        self.assertTrue({
            'External network request: api.vendor.example',
            'External network request: legacy.vendor.example',
            'External network request: metrics.vendor.example',
            'External network request: stream.vendor.example',
            'External network request: crm.vendor.example',
        }.issubset(labels), labels)

    def test_external_video_and_srcset_resources_are_detected(self):
        self.write('src/pages/index.html', '''---
title: Home
description: Home page description long enough
---
<video src="https://media.vendor.example/video.mp4"></video>
<img src="/local.jpg" srcset="https://images.vendor.example/large.jpg 2x">''')
        items = legal_review.detect_integrations(self.root)
        labels = {item['label'] for item in items}
        self.assertIn('External media: media.vendor.example', labels)
        self.assertIn('External responsive media: images.vendor.example', labels)

    def test_unpublished_page_and_legal_template_prose_are_not_scanned_as_integrations(self):
        self.write('src/pages/draft/index.html', '''---
title: Draft
description: Draft page description long enough
publish: false
---
<script src="https://www.googletagmanager.com/gtm.js?id=GTM-ABCD"></script>''')
        self.write('src/pages/privacy-policy/index.html', '''---
title: Privacy
description: Privacy page description long enough
publish: false
---
<p>Google Analytics, Google Tag Manager and cookies are discussed in this draft.</p>''')
        self.assertEqual(legal_review.detect_integrations(self.root), [])

    def test_published_legal_page_is_scanned_for_real_embedded_providers(self):
        self.write('src/pages/privacy-policy/index.html', '''---
title: Privacy
description: Privacy page description long enough
publish: true
legal_review: owner-reviewed
---
<script src="https://www.googletagmanager.com/gtag/js?id=G-ABC123"></script>''')
        self.assertIn('Google Analytics', {item['label'] for item in legal_review.detect_integrations(self.root)})

    def test_plain_external_anchor_is_not_reported_as_embedded_service(self):
        self.write('src/pages/index.html', '''---
title: Home
description: Home page description long enough
---
<a href="https://booking.vendor.example/">Book externally</a>''')
        self.assertEqual(legal_review.detect_integrations(self.root), [])

    def test_plain_link_to_known_provider_is_not_mistaken_for_integration(self):
        self.write('src/pages/index.html', '''---
title: Home
description: Home page description long enough
---
<a href="https://www.paypal.com/checkout">Continue to PayPal</a>
<a href="https://www.google.com/maps">Open Google Maps</a>''')
        self.assertEqual(legal_review.detect_integrations(self.root), [])

    def test_report_contains_limitations_and_no_compliance_claim(self):
        _inventory, report = legal_review.legal_review_report(self.root)
        self.assertIn('not legal advice or a compliance verdict', report)
        self.assertIn('No source indicators', report)
        self.assertIn('not proof', report)
        self.assertTrue(report.startswith('Legible '))
        self.assertIn('INVENTORY ONLY', report.splitlines()[-1])


class TestLegalReviewCLI(LegalReviewFixture):
    def test_cli_prints_inventory_and_exits_zero_with_pending_items(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.object(check_site, 'REPO', self.root):
            code = check_site.main(['--legal-review'])
        self.assertEqual(code, 0)
        # The CLI intentionally uses the repository root, not this fixture; command wording remains pinned.
        self.assertIn('LEGAL REVIEW INVENTORY', output.getvalue())


if __name__ == '__main__':
    unittest.main()


class IdentityNotice(unittest.TestCase):
    """A non-blocking reminder of the publisher's identity data, with a country pointer where one is known."""

    def notice(self, level='minimal', pages=(), **config):
        return legal_review.identity_notice({'site_name': 'Bar Colón', **config}, level, pages)

    def test_spain_gets_the_lssi_pointer(self):
        message = self.notice(country_code='es')['message']
        self.assertIn('LSSI', message)
        self.assertIn('minimal', message)

    def test_another_eu_country_gets_the_directive_and_others_only_the_general_reminder(self):
        self.assertIn('2000/31/EC', self.notice(country_code='FR')['message'])
        message = self.notice(country_code='US')['message']
        self.assertNotIn('2000/31/EC', message)
        self.assertNotIn('LSSI', message)

    def test_it_goes_away_with_full_data_a_decided_legal_notice_or_on_the_legible_website(self):
        self.assertIsNone(self.notice(level='full'))
        for review in ('owner-reviewed', 'professional-reviewed', 'not-applicable'):
            with self.subTest(review=review):
                self.assertIsNone(self.notice(pages=[{'kind': 'legal-notice', 'review': review}]))
        self.assertIsNotNone(self.notice(pages=[{'kind': 'legal-notice', 'review': 'pending'}]))
        self.assertIsNone(self.notice(site_name='Legible'))

    def test_it_never_reads_as_legal_advice(self):
        self.assertIn('not legal advice', self.notice()['action'])


class ThirdPartyChannels(unittest.TestCase):
    """WhatsApp and external booking, order, registration or demo routes must be named in the privacy policy."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = fixtures.copy_starter(Path(tmp.name) / 'site')

    def channels(self, privacy_extra='', **site):
        config_path = self.root / 'src/data/site.json'
        config = json.loads(config_path.read_text(encoding='utf-8'))
        config.update(site)
        config_path.write_text(json.dumps(config), encoding='utf-8')
        page = self.root / 'src/pages/privacy-policy/index.html'
        page.write_text(page.read_text(encoding='utf-8').replace('</main>', privacy_extra + '</main>'), encoding='utf-8')
        return {c['label']: c['named_in_privacy_policy'] for c in legal_review.legal_inventory(self.root)['channels']}

    def test_whatsapp_and_external_routes_are_listed(self):
        found = self.channels(whatsapp_e164='+34600000000', booking_url='https://www.bookings.example/bar')
        self.assertEqual(found, {'WhatsApp': False, 'www.bookings.example': False})

    def test_the_draft_instruction_does_not_count_as_naming_them(self):
        self.assertIn('WhatsApp', (self.root / 'src/pages/privacy-policy/index.html').read_text(encoding='utf-8'))
        self.assertEqual(self.channels(whatsapp_e164='+34600000000'), {'WhatsApp': False})

    def test_a_policy_that_names_them_clears_the_task(self):
        found = self.channels('<p>We answer on WhatsApp; bookings go through bookings.example.</p>',
                              whatsapp_e164='+34600000000', booking_url='https://www.bookings.example/bar')
        self.assertEqual(found, {'WhatsApp': True, 'www.bookings.example': True})

    def test_no_channel_no_entry(self):
        self.assertEqual(self.channels(), {})
