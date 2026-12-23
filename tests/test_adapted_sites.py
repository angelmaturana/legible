#!/usr/bin/env python3
"""The engine on sites that are not the Legible website.

`src/` ships with the Legible website, and `legible start` replaces it with the owner's site. These tests do what
that replacement does to a copy of the starter, for several deliberately different sites (blueprints, themes,
compositions, Spanish and English, starter and production, legal pages published at English or translated routes,
left as drafts or removed), and check on each one the build, the strict validator, the readiness report and the
legal-review inventory. Nothing here may assume which site it is looking at, except where it checks the base.
"""
import contextlib
import hashlib
import io
import json
import re
import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / 'legible'))
sys.path.insert(0, str(HERE))
import build  # noqa: E402
import check_site  # noqa: E402
import design  # noqa: E402
import fixtures  # noqa: E402
import legal_review  # noqa: E402
import readiness  # noqa: E402

LEGIBLE_PAGES = ('documentation', 'getting-started', 'design', 'architecture', 'scope')
LEGAL_KINDS = ('legal-notice', 'privacy-policy', 'cookie-policy')
SPANISH_LEGAL = {'legal-notice': 'aviso-legal', 'privacy-policy': 'privacidad', 'cookie-policy': 'cookies'}

# One entry per site. `legal` is how the legal pages end up: 'drafts' (left unpublished, as shipped), 'none'
# (removed), 'english' (published at the shipped routes, without `legal_page`, as projects written before it
# existed) or 'translated' (published at the Spanish routes, found through `legal_page`).
SITES = {
    'bar-es-starter-translated-legal': dict(
        name='Bar Colón', language='es', blueprint='hospitality', theme='orchard', type='BarOrPub',
        mode='starter', url='https://bar-colon.example', legal='translated', contact='phone-and-whatsapp',
        place='venue', logo='wide'),
    'consultancy-en-production-english-legal': dict(
        name='Northgate Advisory', language='en', blueprint='professional', theme='swiss',
        type='AccountingService', mode='production', url='https://northgate.example', legal='english',
        contact='phone', logo='wide'),
    'school-es-starter-no-domain-no-legal': dict(
        name='Academia Sol', language='es', blueprint='education', theme='play', type='EducationalOrganization',
        mode='starter', url='', legal='none', contact='whatsapp', logo='square'),
    'clinic-en-starter-drafts': dict(
        name='Riverside Dental', language='en', blueprint='clinic', theme='terminal', type='Dentist',
        mode='starter', url='', legal='drafts', contact='different-numbers', place='office', logo='tall'),
    'software-es-production-translated-legal': dict(
        name='Cobalto Software', language='es', blueprint='saas', theme='noir', type='Organization',
        mode='production', url='https://cobalto.example', legal='translated', contact='email', logo='wide'),
    'gallery-en-starter-domain-english-legal': dict(
        name='Atelier North', language='en', blueprint='portfolio', theme='atelier', type='ProfessionalService',
        mode='starter', url='https://atelier-north.example', legal='english', contact='email', logo='square'),
    'shop-en-production-english-legal': dict(
        name='Harbour Supply', language='en', blueprint='product-showcase', theme='cobalt', type='Store',
        mode='production', url='https://harbour-supply.example', legal='english', contact='whatsapp',
        logo='tall'),
    'events-es-starter-drafts': dict(
        name='Festival del Sur', language='es', blueprint='events', theme='mediterranean', type='Organization',
        mode='starter', url='https://festival-sur.example', legal='drafts', contact='email', logo='wide'),
    'estate-en-starter-no-legal': dict(
        name='Kestrel Homes', language='en', blueprint='real-estate', theme='estate', type='RealEstateAgent',
        mode='starter', url='', legal='none', contact='phone', place='office', logo='square'),
}

# Each `contact` value: the site.json contact keys, and which channels must therefore be published.
CONTACTS = {
    'email': (dict(contact_email='hello@owner.example', phone_e164='', whatsapp_e164=''), set()),
    'phone': (dict(contact_email='hello@owner.example', phone_e164='+34910000001', phone_display='910 00 00 01',
                   whatsapp_e164=''), {'tel'}),
    'whatsapp': (dict(contact_email='hello@owner.example', phone_e164='', whatsapp_e164='+34600000002'),
                 {'whatsapp'}),
    'phone-and-whatsapp': (dict(contact_email='hello@owner.example', phone_e164='+34652148546',
                                phone_display='652 14 85 46', whatsapp_e164='+34652148546'), {'tel', 'whatsapp'}),
    'different-numbers': (dict(contact_email='hello@owner.example', phone_e164='+15550000003',
                               whatsapp_e164='+15550000004'), {'tel', 'whatsapp'}),
}
# Each `place` value: the address and opening hours of a site that has a place to visit.
PLACES = {
    'venue': dict(street_address='Calle Real 1', postal_code='28340', city='Valdemoro', region='Madrid',
                  country_code='ES', opening_hours=[
                      {'days': ['Tu', 'We', 'Th', 'Fr', 'Sa'], 'opens': '12:00', 'closes': '16:00'},
                      {'days': ['Fr', 'Sa'], 'opens': '20:00', 'closes': '23:30'}]),
    'office': dict(street_address='12 River Street', postal_code='SW1A 1AA', city='London', country_code='GB',
                   opening_hours=[{'days': ['Mo', 'Tu', 'We', 'Th', 'Fr'], 'opens': '09:00', 'closes': '17:30'}]),
}

# Each `logo` value: the owner's logo proportion (viewBox width, height).
LOGOS = {'wide': (400, 50), 'square': (100, 100), 'tall': (60, 100)}


def own_brand_files(static, spec):
    """Give the site its own brand files, as an owner would: a logo of another proportion and icons and an
    og:image whose bytes differ from the shipped ones (a valid extra PNG chunk / JPEG comment)."""
    width, height = LOGOS[spec['logo']]
    (static / 'images' / 'logo.svg').write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" height="100%">'
        f'<rect width="{width}" height="{height}" fill="#333"/></svg>\n', encoding='utf-8')
    note = spec['name'].encode('utf-8')
    png = static / 'images' / 'apple-touch-icon.png'
    data = png.read_bytes()
    chunk = b'tEXt' + b'Comment\0' + note
    png.write_bytes(data[:33] + struct.pack('>I', len(chunk) - 4) + chunk + struct.pack('>I', zlib.crc32(chunk))
                    + data[33:])
    jpeg = static / 'images' / 'og-image.jpg'
    data = jpeg.read_bytes()
    jpeg.write_bytes(data[:2] + b'\xff\xfe' + struct.pack('>H', len(note) + 2) + note + data[2:])
    ico = static / 'favicon.ico'
    ico.write_bytes(ico.read_bytes() + note)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def set_front(path, key, value):
    """Set (or, with None, remove) one front-matter key of a page."""
    text = path.read_text(encoding='utf-8')
    end = text.index('\n---', 3)
    lines = [line for line in text[3:end].strip('\n').split('\n') if not line.startswith(f'{key}:')]
    if value is not None:
        lines.append(f'{key}: {value}')
    path.write_text('---\n' + '\n'.join(lines) + text[end:], encoding='utf-8')


def adapt(root, spec):
    """Turn a copy of the starter into `spec`'s site, as `legible start` does: new identity, theme, home built
    from the blueprint's compositions, the Legible-only pages removed, contact and legal pages adapted."""
    src = root / 'src'
    pages = src / 'pages'
    spanish = spec['language'] == 'es'
    for slug in LEGIBLE_PAGES:
        shutil.rmtree(pages / slug)

    contact = 'contacto' if spanish else 'contact'
    if spanish:
        (pages / 'contact').rename(pages / contact)
    set_front(pages / contact / 'index.html', 'publish', 'true')

    home = pages / 'index.html'
    text = home.read_text(encoding='utf-8')
    head = text[:text.index('<main id="main">')]
    head = re.sub(r'^title: .*$', f'title: {spec["name"]} — official {spec["blueprint"]} website', head, count=1, flags=re.M)
    home.write_text(head + '<main id="main">\n  <section class="hero inner-hero page-width" id="hero">\n'
                    f'    <h1>{spec["name"]}</h1>\n'
                    f'    <p class="lead">{spec["name"]} — {spec["blueprint"]}. '
                    f'<a href="/{contact}/">{"Contacto" if spanish else "Contact"}</a></p>\n'
                    '  </section>\n</main>\n', encoding='utf-8')
    design.apply_theme(root, spec['theme'])
    plan = design.build_design_plan(spec['blueprint'], spec['theme'])
    for section in plan['sections']:
        if section['kind'] == 'composition':
            design.add_composition(root, section['composition'], Path('src/pages/index.html'))
    if spanish:  # the compositions link to the English contact route
        home.write_text(home.read_text(encoding='utf-8').replace('/contact/', f'/{contact}/'), encoding='utf-8')

    config = json.loads((src / 'data' / 'site.json').read_text(encoding='utf-8'))
    config.update(site_name=spec['name'], language=spec['language'], project_mode=spec['mode'],
                  site_url=spec['url'], site_description=f'{spec["name"]}, {spec["blueprint"]}.',
                  **CONTACTS[spec['contact']][0], **PLACES.get(spec.get('place'), {}),
                  nav=[{'label': 'Inicio' if spanish else 'Home', 'url': '/'},
                       {'label': 'Contacto' if spanish else 'Contact', 'url': f'/{contact}/'}],
                  legal_nav=[])

    legal = spec['legal']
    if legal == 'none':
        for kind in LEGAL_KINDS:
            shutil.rmtree(pages / kind)
    elif legal in ('english', 'translated'):
        config.update(legal_name=f'{spec["name"]} S.L.', legal_tax_id='B00000000',
                      legal_address='Calle Mayor 1, 41001 Sevilla', legal_jurisdiction='España')
        if legal == 'translated':  # the Spanish drafts at the Spanish routes, as `design.py legal es` adds them
            for kind in LEGAL_KINDS:
                shutil.rmtree(pages / kind)
            design.install_legal_drafts(root, 'es')
        for kind in LEGAL_KINDS:
            slug = SPANISH_LEGAL[kind] if legal == 'translated' else kind
            page = pages / slug / 'index.html'
            if legal == 'english':
                set_front(page, 'legal_page', None)
            set_front(page, 'publish', 'true')
            body = page.read_text(encoding='utf-8')
            body = re.sub(r'\[CONFIRM:[^\]]*\]', 'Confirmed by the owner. Contact through WhatsApp is covered.', body)
            page.write_text(body.replace('<!-- SAMPLE COPY:', '<!-- reviewed:'), encoding='utf-8')
            config['legal_nav'].append({'label': kind, 'url': f'/{slug}/'})
    write_json(src / 'data' / 'site.json', config)

    own_brand_files(src / 'static', spec)

    design.write_entity(root, plan['entity']['template'], spec['type'])


class AdaptedSites(unittest.TestCase):
    """Each site is adapted and built once per class; the tests read the results."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.sites = {}
        for name, spec in SITES.items():
            root = fixtures.copy_starter(Path(cls._tmp.name) / name)
            adapt(root, spec)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                ok = build.build(root, no_validate=True)
            errors, warnings = (check_site.run_checks(root / 'dist', build.load_site(root).site_url)
                                if ok else ([], []))
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                report = readiness.create_readiness_report(root, out_dir=Path(cls._tmp.name) / f'{name}-ready',
                                                           strict=True)
            cls.sites[name] = dict(spec=spec, root=root, ok=ok, build_output=out.getvalue(),
                                   findings=errors + warnings, report=report,
                                   text=readiness.format_readiness_report(report),
                                   inventory=legal_review.legal_inventory(root))

    def test_every_site_builds_and_passes_the_strict_validator(self):
        for name, site in self.sites.items():
            with self.subTest(site=name):
                self.assertTrue(site['ok'], site['build_output'])
                self.assertEqual(site['findings'], [])
                self.assertEqual(site['report']['build']['status'], 'PASS', site['report']['build']['errors'])
                self.assertEqual(site['report']['validation']['status'], 'PASS', site['report']['validation'])
                self.assertEqual(site['report']['accessibility']['status'], 'PASS', site['report']['accessibility'])

    def test_the_readiness_report_describes_the_site_it_was_given(self):
        for name, site in self.sites.items():
            with self.subTest(site=name):
                spec, text = site['spec'], site['text']
                self.assertEqual(site['report']['project']['name'], spec['name'])
                self.assertIn(spec['name'], text)
                self.assertNotIn('real Legible project website', text)
                self.assertEqual('No public domain has been assigned' in text, not spec['url'])

    def test_the_legal_inventory_finds_the_pages_wherever_they_live(self):
        for name, site in self.sites.items():
            with self.subTest(site=name):
                legal, pages = site['spec']['legal'], site['inventory']['pages']
                self.assertEqual(sorted(page['kind'] for page in pages), sorted(LEGAL_KINDS))
                for page in pages:
                    expected_slug = SPANISH_LEGAL[page['kind']] if legal == 'translated' else page['kind']
                    self.assertEqual(page['exists'], legal != 'none', page)
                    self.assertEqual(page['published'], legal in ('english', 'translated'), page)
                    self.assertEqual(page['review'], 'missing page' if legal == 'none' else 'pending', page)
                    if page['exists']:
                        self.assertEqual(page['file'], f'src/pages/{expected_slug}/index.html')

    def test_published_legal_pages_are_reported_with_their_review_tasks(self):
        for name, site in self.sites.items():
            with self.subTest(site=name):
                legal, text = site['spec']['legal'], site['text']
                published = legal in ('english', 'translated')
                self.assertEqual('legal pages remain unpublished drafts' in text, legal == 'drafts')
                if published and site['spec']['mode'] == 'starter':
                    self.assertIn('3 legal page(s) published', text)
                    self.assertIn('LEGAL REVIEW TASKS', text)
                    for page in site['inventory']['pages']:
                        self.assertIn(page['file'], text)
                if published and site['spec']['mode'] == 'production':
                    self.assertIn('LEGAL REVIEW TASKS', text)
                    self.assertEqual(site['report']['legal']['status'], 'REVIEW')

    def test_no_site_publishes_anything_of_the_legible_website(self):
        for name, site in self.sites.items():
            with self.subTest(site=name):
                residue = [item for item in site['report']['content']['findings']
                           if 'base residue' in item['message']]
                self.assertEqual(residue, [])
                out = site['root'] / 'dist'
                for path in [out / '404.html', out / 'llms.txt']:
                    text = path.read_text(encoding='utf-8')
                    self.assertIn(site['spec']['name'], text.replace('&#x27;', "'"))
                    self.assertNotIn('Legible', text, path.name)

    def test_the_contact_channels_are_exactly_the_configured_ones(self):
        for name, site in self.sites.items():
            with self.subTest(site=name):
                keys, channels = CONTACTS[site['spec']['contact']]
                pages = '\n'.join(p.read_text(encoding='utf-8') for p in (site['root'] / 'dist').rglob('*.html'))
                self.assertEqual('wa.me/' in pages, 'whatsapp' in channels)
                self.assertEqual('whatsapp-float' in pages, 'whatsapp' in channels)
                self.assertEqual('href="tel:' in pages, 'tel' in channels)
                if keys.get('whatsapp_e164'):
                    self.assertIn('wa.me/' + keys['whatsapp_e164'].lstrip('+'), pages)
                if keys.get('phone_e164'):
                    self.assertIn('href="tel:' + keys['phone_e164'] + '"', pages)
                    self.assertNotIn('wa.me/' + keys['phone_e164'].lstrip('+'),
                                     pages if keys.get('whatsapp_e164') != keys['phone_e164'] else '')
                if keys.get('phone_display'):
                    self.assertIn('>' + keys['phone_display'] + '<', pages)

    def test_the_logo_keeps_its_own_proportion_in_header_and_footer(self):
        for name, site in self.sites.items():
            with self.subTest(site=name):
                width, height = LOGOS[site['spec']['logo']]
                home = (site['root'] / 'dist' / 'index.html').read_text(encoding='utf-8')
                imgs = re.findall(r'<img[^>]*src="/images/logo\.svg"[^>]*>', home)
                self.assertEqual(len(imgs), 2)
                for img, (box_w, box_h) in zip(imgs, (build.LOGO_BOXES['header'], build.LOGO_BOXES['footer'])):
                    w = int(re.search(r'width="(\d+)"', img).group(1))
                    h = int(re.search(r'height="(\d+)"', img).group(1))
                    self.assertAlmostEqual(w / h, width / height, delta=0.05 * width / height, msg=img)
                    self.assertTrue(w <= box_w and h <= box_h and (w == box_w or h == box_h), img)

    def test_no_report_line_touches_the_right_border(self):
        for name, site in self.sites.items():
            with self.subTest(site=name):
                for line in site['text'].splitlines():
                    if line.startswith('║') and line.endswith('║') and len(line) > 2:
                        self.assertEqual(line[-2], ' ', line)

    def test_address_and_hours_reach_page_footer_json_ld_and_llms(self):
        for name, site in self.sites.items():
            with self.subTest(site=name):
                place = PLACES.get(site['spec'].get('place'))
                out = site['root'] / 'dist'
                home = (out / 'index.html').read_text(encoding='utf-8')
                llms = (out / 'llms.txt').read_text(encoding='utf-8')
                graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', home, re.S).group(1))
                node = next(n for n in graph['@graph'] if str(n.get('@id', '')).endswith('/#business'))
                self.assertEqual(node['@type'], site['spec']['type'])
                if place is None:
                    self.assertNotIn('address', node)
                    self.assertNotIn(build.UI[site['spec']['language']]['llms_hours'], llms)
                    continue
                self.assertEqual(node['address']['streetAddress'], place['street_address'])
                self.assertIn(place['street_address'], home)  # the footer
                labels = build.UI[site['spec']['language']]  # llms.txt speaks the site's language
                self.assertIn(f'**{labels["llms_address"]}:** ' + place['street_address'], llms)
                self.assertIn(f'## {labels["llms_pages"]}', llms)
                if 'openingHoursSpecification' in json.dumps(json.loads(
                        (site['root'] / 'src/data/entity.json').read_text(encoding='utf-8'))):
                    self.assertEqual(len(node['openingHoursSpecification']), len(place['opening_hours']))

    def test_the_sites_really_differ(self):
        """Guard for the matrix itself: themes, blueprints, languages, modes and legal set-ups all vary."""
        specs = [site['spec'] for site in self.sites.values()]
        for key in ('theme', 'blueprint'):  # one site per theme and blueprint used
            self.assertEqual(len({spec[key] for spec in specs}), len(specs), key)
        specs = [dict(spec, place=spec.get('place')) for spec in specs]
        for key, values in (('language', {'es', 'en'}), ('mode', {'starter', 'production'}),
                            ('legal', {'drafts', 'none', 'english', 'translated'}),
                            ('contact', set(CONTACTS)), ('logo', set(LOGOS)),
                            ('place', {None, *PLACES})):
            self.assertEqual({spec[key] for spec in specs}, values, key)
        homes = {(site['root'] / 'src/css/site.css').read_text(encoding='utf-8') for site in self.sites.values()}
        self.assertEqual(len(homes), len(specs))


class TheShippedBase(unittest.TestCase):
    """The starter itself still reads as the Legible website, with the legal drafts out of the task list."""

    def test_the_base_report_presents_the_legible_website(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixtures.copy_starter(Path(tmp) / 'base')
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                report = readiness.create_readiness_report(root, out_dir=Path(tmp) / 'out')
            text = readiness.format_readiness_report(report)
        self.assertIn('real Legible project website', text)
        self.assertIn('No public domain has been assigned', text)
        self.assertIn('legal pages remain unpublished drafts', text)
        self.assertNotIn('LEGAL REVIEW TASKS', text)


class BaseResidueIsReported(unittest.TestCase):
    """Readiness names what an adapted site still publishes of the Legible website, by sentence and by file,
    and never mistakes the ordinary word "legible" for it."""

    def adapted(self, tmp):
        root = fixtures.copy_starter(Path(tmp) / 'site')
        adapt(root, SITES['bar-es-starter-translated-legal'])
        return root

    def residue(self, root, tmp):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            report = readiness.create_readiness_report(root, out_dir=Path(tmp) / 'out')
        self.text = readiness.format_readiness_report(report)
        return [(item['file'], item['message']) for item in report['content']['findings']
                if 'base residue' in item['message']]

    def test_the_shipped_brand_files_and_an_old_404_are_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.adapted(tmp)
            shutil.copy(fixtures.STARTER_SRC / 'static' / 'images' / 'logo.svg', root / 'src/static/images/logo.svg')
            page = root / 'src/pages/404.html'
            page.write_text(page.read_text(encoding='utf-8').replace(
                '{{ui_not_found_lead}}</p>', 'The address does not match a page currently published on the '
                'Legible website.</p>'), encoding='utf-8')
            residue = self.residue(root, tmp)
        files = [file for file, _message in residue]
        self.assertIn('SITE CONTENT TASKS', self.text)  # the starter preview shows it while the site is built
        self.assertIn('base residue', self.text)
        self.assertIn('src/static/images/logo.svg', files)
        self.assertIn('out/404.html', files)

    def test_the_ordinary_word_legible_is_not_residue(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.adapted(tmp)
            home = root / 'src/pages/index.html'
            home.write_text(home.read_text(encoding='utf-8').replace(
                '</main>', '<section class="section page-width"><h2>Carta</h2><p>Una carta legible y clara.'
                ' Legible en el móvil.</p></section>\n</main>'), encoding='utf-8')
            self.assertEqual(self.residue(root, tmp), [])

    def test_the_fingerprints_match_the_shipped_base(self):
        data = json.loads((REPO / 'legible' / 'resources' / 'base' / 'fingerprints.json').read_text(encoding='utf-8'))
        text = '\n'.join(p.read_text(encoding='utf-8') for p in fixtures.STARTER_SRC.rglob('*')
                         if p.is_file() and p.suffix in ('.html', '.json', '.txt'))
        for phrase in data['phrases']:
            self.assertIn(phrase, text)
        for rel, digest in data['brand_files'].items():
            path = fixtures.STARTER_SRC / Path(rel).relative_to('src')
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest, rel)


class CompositionsGoAfterAnySection(unittest.TestCase):
    """Every section of the shipped home and every composition has an id, so `add --after` needs no hand edit."""

    def test_add_after_the_hero_of_the_shipped_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixtures.copy_starter(Path(tmp) / 'site')
            home = Path('src/pages/index.html')
            design.add_composition(root, 'statement', home, after='hero')
            design.add_composition(root, 'faq', home, after='statement')
            text = (root / home).read_text(encoding='utf-8')
        ids = re.findall(r'<section[^>]*\bid="([^"]+)"', text)
        self.assertEqual(ids[:3], ['hero', 'statement', 'faq'])

    def test_every_composition_section_has_its_slug_as_id(self):
        for slug in design.names('compositions'):
            with self.subTest(composition=slug):
                html, _rules = design.read_composition(slug)
                self.assertRegex(html, r'<section[^>]*\bid="%s"' % re.escape(slug))


class LegalDraftsPerLanguage(unittest.TestCase):
    """The catalogue's legal drafts: English is the starter's own, Spanish says the same at Spanish routes."""

    LEGAL = REPO / 'legible' / 'resources' / 'legal'

    def test_the_english_drafts_are_the_starter_drafts(self):
        for kind in LEGAL_KINDS:
            with self.subTest(kind=kind):
                self.assertEqual((self.LEGAL / 'en' / kind / 'index.html').read_text(encoding='utf-8'),
                                 (fixtures.STARTER_SRC / 'pages' / kind / 'index.html').read_text(encoding='utf-8'))

    def test_every_language_has_the_same_structure(self):
        for kind in LEGAL_KINDS:
            english = (self.LEGAL / 'en' / kind / 'index.html').read_text(encoding='utf-8')
            spanish = (self.LEGAL / 'es' / SPANISH_LEGAL[kind] / 'index.html').read_text(encoding='utf-8')
            with self.subTest(kind=kind):
                for pattern in (r'\[CONFIRM:', r'aria-labelledby="[^"]+"', r'\{\{[a-z_]+\}\}', r'^legal_page: .*$',
                                r'^(?:publish|legal_review|robots): .*$'):
                    self.assertEqual(re.findall(pattern, english, re.M), re.findall(pattern, spanish, re.M), pattern)

    def test_installing_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixtures.copy_starter(Path(tmp) / 'site')
            written, _ = design.install_legal_drafts(root, 'es')
            self.assertEqual(sorted(p.parent.name for p in written), sorted(SPANISH_LEGAL.values()))
            inventory = legal_review.legal_inventory(root)
            self.assertTrue(any(page['file'] == 'src/pages/aviso-legal/index.html' for page in inventory['pages']))
            with self.assertRaises(design.Problem):
                design.install_legal_drafts(root, 'es')
            with self.assertRaises(design.Problem):
                design.install_legal_drafts(root, 'xx')


    def _publish_drafts(self, language, config, informational):
        """Install the drafts on a site with `config` in site.json, publish them all and build."""
        with tempfile.TemporaryDirectory() as tmp:
            root = fixtures.copy_starter(Path(tmp) / 'site')
            site = root / 'src' / 'data' / 'site.json'
            data = json.loads(site.read_text(encoding='utf-8'))
            for key in design.LEGAL_DRAFT_FIELDS + ('phone_e164',):
                data.pop(key, None)
            data.update(config)
            write_json(site, data)
            for kind in LEGAL_KINDS:
                shutil.rmtree(root / 'src' / 'pages' / kind)
            paths, left_out = design.install_legal_drafts(root, language, informational)
            for page in paths:
                set_front(page, 'publish', 'true')
            with contextlib.redirect_stdout(io.StringIO()) as out:
                ok = build.build(root, no_validate=True)
            return ok, out.getvalue(), left_out, {p.parent.name: p.read_text(encoding='utf-8') for p in paths}

    def test_drafts_publish_without_email_tax_id_or_address(self):
        for language in design.legal_languages():
            for informational in (False, True):
                with self.subTest(language=language, informational=informational):
                    ok, output, left_out, pages = self._publish_drafts(language, {}, informational)
                    self.assertTrue(ok, output)
                    self.assertEqual(sorted(left_out), sorted(design.LEGAL_DRAFT_FIELDS))
                    for text in pages.values():
                        self.assertNotRegex(text, r'\{\{(?:legal_name|legal_tax_id|legal_address|contact_email)\}\}')

    def test_without_email_the_contact_line_shows_the_phone(self):
        ok, output, left_out, pages = self._publish_drafts('es', {'phone_e164': '+34652148546'}, False)
        self.assertTrue(ok, output)
        self.assertNotIn('contact_email', left_out)
        self.assertIn('<li><strong>Contacto:</strong> <a href="tel:+{{phone_digits}}">{{phone_display}}</a></li>',
                      pages['aviso-legal'])

    def test_the_contact_line_links_every_channel_and_the_base_names_only_real_ones(self):
        config = {'phone_e164': '+34652148546', 'whatsapp_e164': '+34652148546'}
        ok, output, _left_out, pages = self._publish_drafts('es', config, True)
        self.assertTrue(ok, output)
        self.assertIn('<a href="tel:+{{phone_digits}}">{{phone_display}}</a> · <a href="{{whatsapp_link}}">WhatsApp</a>',
                      pages['privacidad'])
        self.assertIn('por teléfono o WhatsApp,', pages['privacidad'])
        self.assertNotIn('correo', pages['privacidad'])
        self.assertNotIn('precios', pages['aviso-legal'])
        ok, output, _left_out, pages = self._publish_drafts('en', {'contact_email': 'hi@owner.example'}, True)
        self.assertTrue(ok, output)
        self.assertIn('by email,', pages['privacy-policy'])
        self.assertIn('The email provider also processes', pages['privacy-policy'])

    def test_the_preview_counts_pending_drafts_as_legal_tasks_not_failures(self):
        """AGENTS.md rule 2: `starter` may publish legal drafts pending review so the owner reads them in place.
        Their [CONFIRM] notes are legal review tasks there; in production they stay validation warnings."""
        for mode, url in (('starter', ''), ('production', 'https://bar-colon.example')):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                root = fixtures.copy_starter(Path(tmp) / 'site')
                site = root / 'src' / 'data' / 'site.json'
                data = json.loads(site.read_text(encoding='utf-8'))
                data.update(project_mode=mode, site_url=url, phone_e164='+34652148546', legal_nav=[])
                for kind in LEGAL_KINDS:
                    shutil.rmtree(root / 'src' / 'pages' / kind)
                write_json(site, data)
                paths, _ = design.install_legal_drafts(root, 'es', True)
                for page in paths:
                    set_front(page, 'publish', 'true')
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    report = readiness.create_readiness_report(root, out_dir=Path(tmp) / 'out', strict=True)
                confirm_warnings = [w for w in report['validation']['warnings'] if '[CONFIRM' in w['message']]
                legal_notes = [f for f in report['legal']['findings'] if '[CONFIRM' in f['message']]
                content = [f for f in report['content']['findings'] if 'SAMPLE COPY' in f['message']
                           or '[CONFIRM' in f['message']]
                if mode == 'starter':
                    self.assertEqual(confirm_warnings, [])
                    self.assertEqual(content, [])
                    self.assertEqual(sorted(f['file'] for f in legal_notes),
                                     sorted(p.relative_to(root).as_posix() for p in paths))
                    self.assertEqual(report['validation']['status'], 'PASS')
                else:
                    self.assertEqual(len(confirm_warnings), 3)
                    self.assertEqual(legal_notes, [])

    def test_no_domain_no_web_line_and_the_site_names_the_controller(self):
        ok, output, left_out, pages = self._publish_drafts('es', {'phone_e164': '+34652148546'}, True)
        self.assertTrue(ok, output)
        self.assertIn('site_url', left_out)
        for text in pages.values():
            self.assertNotIn('{{site_url}}</li>', text)
        self.assertIn('<li><strong>Identidad:</strong> {{site_name}}</li>', pages['privacidad'])
        self.assertNotIn('{{legal_name}}', pages['aviso-legal'])

    def test_the_privacy_base_names_only_real_third_party_channels(self):
        ok, output, _left_out, pages = self._publish_drafts('es', {'phone_e164': '+34652148546'}, True)
        self.assertTrue(ok, output)
        self.assertNotIn('WhatsApp', pages['privacidad'] + pages['aviso-legal'])
        self.assertIn('no ofrece canales de contacto ni de reserva gestionados por terceros', pages['privacidad'])
        config = {'contact_email': 'hi@turnero.example', 'registration_url': 'https://app.turnero.example/signup'}
        ok, output, _left_out, pages = self._publish_drafts('en', config, True)
        self.assertTrue(ok, output)
        self.assertIn('If you use app.turnero.example, that provider', pages['privacy-policy'])
        self.assertNotIn('WhatsApp', pages['privacy-policy'])

    def test_a_person_is_named_after_the_person(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixtures.copy_starter(Path(tmp) / 'site')
            site = root / 'src' / 'data' / 'site.json'
            write_json(site, {**json.loads(site.read_text(encoding='utf-8')), 'legal_name': 'Marta Vidal'})
            design.write_entity(root, 'person')
            self.assertEqual(json.loads((root / 'src/data/entity.json').read_text(encoding='utf-8'))[0]['name'],
                             '{{legal_name}}')

    def test_a_person_without_a_name_falls_back_to_the_site_and_readiness_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixtures.copy_starter(Path(tmp) / 'site')
            design.write_entity(root, 'person')
            entity = root / 'src' / 'data' / 'entity.json'
            nodes = json.loads(entity.read_text(encoding='utf-8'))
            nodes[0]['name'] = '{{legal_name}}'
            write_json(entity, nodes)
            site = root / 'src' / 'data' / 'site.json'
            write_json(site, {**json.loads(site.read_text(encoding='utf-8')), 'legal_name': ''})
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertTrue(build.build(root, no_validate=True))
            self.assertIn('the main node has no "name"', out.getvalue())
            home = (root / 'dist' / 'index.html').read_text(encoding='utf-8')
            self.assertRegex(home, r'"@type": "Person",\s*"@id": "[^"]+/#business",\s*"name": "Legible"')
            self.assertEqual(check_site._prelaunch_entity_name(root / 'dist'), [])
            (root / 'dist' / 'index.html').write_text(home.replace('"name": "Legible"', '"name": ""', 1), encoding='utf-8')
            self.assertEqual(len(check_site._prelaunch_entity_name(root / 'dist')), 1)

    def test_a_platform_domain_names_its_host(self):
        self.assertEqual(design.hosting_hint({'site_url': 'https://bar-colon.angel.workers.dev'}), 'Cloudflare')
        self.assertEqual(design.hosting_hint({'site_url': 'https://barcolon.es'}), '')

    def test_filled_fields_keep_their_lines(self):
        config = dict(legal_name='Bar Colon S.L.', legal_tax_id='B00000000', legal_address='Calle Mayor 1',
                      contact_email='hola@example.com', site_url='https://bar-colon.example')
        ok, output, left_out, pages = self._publish_drafts('es', config, False)
        self.assertTrue(ok, output)
        self.assertEqual(left_out, [])
        self.assertIn('{{legal_tax_id}}', pages['aviso-legal'])

    def test_the_informational_base_covers_real_sections_in_every_language(self):
        """Each base names only sections its draft has, and every language covers the same ones."""
        shapes = []
        for language in design.legal_languages():
            base = design.read_legal_base(language)
            drafts = sorted(path.parent.name for path in (self.LEGAL / language).glob('*/index.html'))
            self.assertEqual(sorted(key for key in base if not key.startswith('_')), drafts)
            shape = []
            for draft in drafts:
                text = (self.LEGAL / language / draft / 'index.html').read_text(encoding='utf-8')
                written = design.apply_legal_base(text, base[draft])
                self.assertNotIn('class="page-note"', written)
                self.assertNotIn('Borrador', written)
                self.assertNotIn('Draft', written)
                shape.append(len(re.findall(r'\[CONFIRM:', written)))
            shapes.append(shape)
        self.assertEqual(len(set(map(tuple, shapes))), 1, shapes)

    def test_the_informational_base_names_whatsapp_in_the_privacy_policy(self):
        """The third-party channel check looks for the channel's name in the published privacy policy."""
        for language in ('en', 'es'):
            ok, output, _left_out, pages = self._publish_drafts(language, {'whatsapp_e164': '+34652148546'}, True)
            self.assertTrue(ok, output)
            privacy = pages['privacy-policy' if language == 'en' else 'privacidad']
            self.assertRegex(privacy, r'(?:If you use|Si usas) WhatsApp,')

    def test_a_build_error_is_printed_in_starter_and_production_mode(self):
        for mode, url in (('starter', ''), ('production', 'https://broken.example')):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                root = fixtures.copy_starter(Path(tmp) / 'site')
                config_path = root / 'src/data/site.json'
                config = json.loads(config_path.read_text(encoding='utf-8'))
                config.update(project_mode=mode, site_url=url)
                write_json(config_path, config)
                set_front(root / 'src/pages/legal-notice/index.html', 'publish', 'true')  # needs contact_email
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    report = readiness.create_readiness_report(root, out_dir=Path(tmp) / 'out')
                self.assertEqual(report['build']['status'], 'FAIL')
                text = readiness.format_readiness_report(report)
                self.assertIn('BUILD ERRORS', text)
                self.assertIn('contact_email', text)


class NoTestReadsTheProjectSource(unittest.TestCase):
    """`src/` belongs to whichever site the owner is building. Tests copy `tests/starter-src/` instead; only the
    output-folder safety checks and the frozen-copy check may name the real folder."""

    ALLOWED = {'test_engine.py': 4, 'test_starter_project.py': 1}

    def test_tests_use_the_frozen_starter_not_src(self):
        pattern = re.compile(r"\b(?:REPO|ROOT|kit\.REPO)\s*/\s*'src")
        for path in sorted(HERE.glob('*.py')):
            with self.subTest(file=path.name):
                count = len(pattern.findall(path.read_text(encoding='utf-8')))
                self.assertEqual(count, self.ALLOWED.get(path.name, 0))


if __name__ == '__main__':
    unittest.main()
