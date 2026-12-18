#!/usr/bin/env python3
"""The engine on sites that are not the Legible website.

`src/` ships with the Legible website, and `legible start` replaces it with the owner's site. These tests do what
that replacement does to a copy of the starter, for several deliberately different sites (blueprints, themes,
compositions, Spanish and English, starter and production, legal pages published at English or translated routes,
left as drafts or removed), and check on each one the build, the strict validator, the readiness report and the
legal-review inventory. Nothing here may assume which site it is looking at, except where it checks the base.
"""
import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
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
        mode='starter', url='https://bar-colon.example', legal='translated'),
    'consultancy-en-production-english-legal': dict(
        name='Northgate Advisory', language='en', blueprint='professional', theme='swiss',
        type='AccountingService', mode='production', url='https://northgate.example', legal='english'),
    'school-es-starter-no-domain-no-legal': dict(
        name='Academia Sol', language='es', blueprint='education', theme='play', type='EducationalOrganization',
        mode='starter', url='', legal='none'),
    'clinic-en-starter-drafts': dict(
        name='Riverside Dental', language='en', blueprint='clinic', theme='terminal', type='Dentist',
        mode='starter', url='', legal='drafts'),
    'software-es-production-translated-legal': dict(
        name='Cobalto Software', language='es', blueprint='saas', theme='noir', type='Organization',
        mode='production', url='https://cobalto.example', legal='translated'),
    'gallery-en-starter-domain-english-legal': dict(
        name='Atelier North', language='en', blueprint='portfolio', theme='atelier', type='ProfessionalService',
        mode='starter', url='https://atelier-north.example', legal='english'),
}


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
    not_found = pages / '404.html'  # the shipped 404 suggests Legible's own pages
    not_found.write_text(re.sub(r'\s*<li><a href="/(?:documentation|design)/">[^<]*</a></li>', '',
                                not_found.read_text(encoding='utf-8')), encoding='utf-8')
    if spanish:
        (pages / 'contact').rename(pages / contact)
    set_front(pages / contact / 'index.html', 'publish', 'true')

    home = pages / 'index.html'
    text = home.read_text(encoding='utf-8')
    head = text[:text.index('<main id="main">')]
    head = re.sub(r'^title: .*$', f'title: {spec["name"]} — official {spec["blueprint"]} website', head, count=1, flags=re.M)
    home.write_text(head + '<main id="main">\n  <section class="hero inner-hero page-width">\n'
                    f'    <h1>{spec["name"]}</h1>\n'
                    f'    <p class="lead">{spec["name"]} — {spec["blueprint"]}.</p>\n'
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
                  contact_email='hello@owner.example',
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
        for kind in LEGAL_KINDS:
            slug = SPANISH_LEGAL[kind] if legal == 'translated' else kind
            if slug != kind:
                (pages / kind).rename(pages / slug)
            page = pages / slug / 'index.html'
            if legal == 'english':
                set_front(page, 'legal_page', None)
            set_front(page, 'publish', 'true')
            body = page.read_text(encoding='utf-8')
            body = re.sub(r'\[CONFIRM:[^\]]*\]', 'Confirmed by the owner.', body)
            page.write_text(body.replace('<!-- SAMPLE COPY:', '<!-- reviewed:'), encoding='utf-8')
            config['legal_nav'].append({'label': kind, 'url': f'/{slug}/'})
    write_json(src / 'data' / 'site.json', config)

    entity_path = src / 'data' / 'entity.json'
    nodes = json.loads(entity_path.read_text(encoding='utf-8'))
    next(n for n in nodes if str(n.get('@id', '')).endswith('/#business'))['@type'] = spec['type']
    write_json(entity_path, nodes)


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

    def test_the_sites_really_differ(self):
        """Guard for the matrix itself: themes, blueprints, languages, modes and legal set-ups all vary."""
        specs = [site['spec'] for site in self.sites.values()]
        for key in ('theme', 'blueprint'):
            self.assertEqual(len({spec[key] for spec in specs}), len(specs), key)
        for key, values in (('language', {'es', 'en'}), ('mode', {'starter', 'production'}),
                            ('legal', {'drafts', 'none', 'english', 'translated'})):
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


class TheReportSurvivesABrokenBuild(unittest.TestCase):
    """Build errors are plain strings: the text report prints them instead of crashing, in both modes."""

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
