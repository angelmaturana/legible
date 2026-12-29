#!/usr/bin/env python3
"""Tests of the template that ships in `src/` (the ones that read it) and of the command line.

    python3 -B -m unittest discover tests

Each test works on a temporary copy of `src/`, so nothing in the project changes. The command-line tests
are here too.
"""
import contextlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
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
import accessibility  # noqa: E402
import fixtures  # noqa: E402

LEGIBLE = REPO / 'legible'


STARTER = fixtures.STARTER_SRC


def starter_is_the_sample_template():
    """True while the starter carries the example values of the old fictional-business template (1.0.x). The
    2.0.0 starter is the Legible website instead, so the tests that check those values have nothing to check."""
    config = json.loads((STARTER / 'data' / 'site.json').read_text(encoding='utf-8'))
    return config.get('site_name') == check_site.SAMPLE_VALUES['site_name']


ONLY_ON_THE_SAMPLE_TEMPLATE = unittest.skipUnless(
    starter_is_the_sample_template(), 'the starter is the Legible website, not the sample business: nothing to check')


def copy_project(dest):
    """Copy the frozen starter website and legible/ to `dest`, so the project can be changed safely."""
    return fixtures.copy_starter(dest, engine=True)


def run_build(project, out, site_url=None, minify=True, strict=False):
    """Run the given project's build.py (without validating). Returns a CompletedProcess."""
    env = {k: v for k, v in os.environ.items() if k != 'SITE_URL'}
    if site_url is not None:
        env['SITE_URL'] = site_url
    cmd = [sys.executable, str(project / 'legible' / 'build.py'),
           '--out', str(out), '--minify', 'true' if minify else 'false', '--no-validate']
    if strict:
        cmd.append('--strict')
    return subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=project)


def run_check(project, out, site_url=None, strict=True):
    """Run check_site.py on `out`. Returns a CompletedProcess."""
    env = {k: v for k, v in os.environ.items() if k != 'SITE_URL'}
    if site_url is not None:
        env['SITE_URL'] = site_url
    cmd = [sys.executable, str(project / 'legible' / 'check_site.py'), '--dir', str(out)]
    if strict:
        cmd.append('--strict')
    return subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=project)


def stylesheet(root):
    """`site.css` of a project copy, without comments."""
    css = (Path(root) / 'src' / 'css' / 'site.css').read_text(encoding='utf-8')
    return re.sub(r'/\*.*?\*/', '', css, flags=re.S)


def root_block(css):
    return re.search(r':root\s*\{(.*?)\n\}', css, re.S).group(1)


# Compatibility aliases for the few design-token assertions below. The implementation lives only
# in legible/accessibility.py and is shared by the engine, design tool, validator and tests.
relative_luminance = accessibility.relative_luminance
contrast_ratio = accessibility.contrast_ratio


def rules(css):
    """(selectors, declarations) of every rule, also the ones inside @media."""
    for head, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css):
        yield [x.strip() for x in head.split(',')], body


class TemplateCopy(unittest.TestCase):
    """A copy of the frozen starter website (and of legible/, when a command is run) in a temporary folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(STARTER, self.root / 'src')

    def site(self, **changes):
        path = self.root / 'src' / 'data' / 'site.json'
        config = {**json.loads(path.read_text(encoding='utf-8')), **changes}
        path.write_text(json.dumps(config, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    def build(self, validate=True):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ok = build.build(self.root, no_validate=not validate)
        return ok, out.getvalue()

    def dist(self, rel):
        return (self.root / 'dist' / rel).read_text(encoding='utf-8')

    def strict_checks(self):
        errors, warnings = check_site.run_checks(self.root / 'dist', build.load_site(self.root).site_url)
        return errors + warnings


class TestStarterLegalDrafts(TemplateCopy):
    """The three starter legal pages are unpublished, unreviewed drafts until an owner decides they apply."""

    def test_legal_pages_are_excluded_and_default_legal_nav_is_empty(self):
        config = json.loads((self.root / 'src' / 'data' / 'site.json').read_text(encoding='utf-8'))
        self.assertEqual(config.get('legal_nav'), [])
        ok, stdout = self.build()
        self.assertTrue(ok, stdout)
        for slug in ('legal-notice', 'privacy-policy', 'cookie-policy'):
            source = (self.root / 'src' / 'pages' / slug / 'index.html').read_text(encoding='utf-8')
            self.assertIn('publish: false', source)
            self.assertIn('legal_review: pending', source)
            self.assertFalse((self.root / 'dist' / slug / 'index.html').exists())
        home = self.dist('index.html')
        self.assertNotIn('footer-nav-title">Legal', home)

    def test_contact_template_does_not_link_to_an_unpublished_privacy_page(self):
        contact = (self.root / 'src' / 'pages' / 'contact' / 'index.html').read_text(encoding='utf-8')
        self.assertNotIn('href="/privacy-policy/"', contact)

    def test_legal_draft_pages_have_one_front_matter_block_and_one_schema_graph(self):
        for slug in ('legal-notice', 'privacy-policy', 'cookie-policy'):
            with self.subTest(page=slug):
                source = (self.root / 'src' / 'pages' / slug / 'index.html').read_text(encoding='utf-8')
                self.assertEqual(sum(line.strip() == '---' for line in source.splitlines()), 2)
                self.assertEqual(source.count('application/ld+json'), 1)
                self.assertNotIn('this website sets no cookies', source.lower())
                self.assertNotIn('we do not use cookies', source.lower())

    def test_applicable_legal_pages_can_be_enabled_and_build_as_noindex_pages(self):
        links = []
        for slug, label in (('legal-notice', 'Legal Notice'), ('privacy-policy', 'Privacy Policy'),
                            ('cookie-policy', 'Cookie Policy')):
            path = self.root / 'src' / 'pages' / slug / 'index.html'
            source = path.read_text(encoding='utf-8')
            source = source.replace('publish: false', 'publish: true')
            source = source.replace('legal_review: pending', 'legal_review: owner-reviewed')
            source = re.sub(r'<!-- SAMPLE COPY:.*?-->', '', source, flags=re.S)
            source = re.sub(r'\[CONFIRM:.*?\]', 'Reviewed test content.', source, flags=re.S)
            path.write_text(source, encoding='utf-8')
            links.append({'label': label, 'url': f'/{slug}/'})
        self.site(legal_nav=links, contact_email='legal-contact@example.test',
                  legal_name='Legible Test Project', legal_tax_id='TEST-000',
                  legal_address='Test address, not a real location', legal_jurisdiction='Test jurisdiction')
        ok, stdout = self.build()
        self.assertTrue(ok, stdout)
        for slug in ('legal-notice', 'privacy-policy', 'cookie-policy'):
            page = self.dist(f'{slug}/index.html')
            self.assertIn('name="robots" content="noindex, follow"', page)
            self.assertIn('<main id="main">', page)
        self.assertIn('footer-nav-title">Legal', self.dist('index.html'))
        self.assertEqual(self.strict_checks(), [])

class TestTemplateContactIsOptional(TemplateCopy):
    """Phone, WhatsApp and email are optional; this test opts into the reusable contact page."""

    def setUp(self):
        super().setUp()
        contact = self.root / 'src' / 'pages' / 'contact' / 'index.html'
        source = contact.read_text(encoding='utf-8').replace('publish: false', 'publish: true', 1)
        contact.write_text(source, encoding='utf-8')
        self.site(contact_email='project-contact@example.test', phone_e164='+34600111222')

    CASES = {
        'both': {},
        'email only': {'phone_e164': ''},
    }
    NO_EMAIL = {
        'phone only': {'contact_email': ''},
        'none': {'contact_email': '', 'phone_e164': ''},
    }
    LEGAL_PAGES = ('privacy-policy', 'legal-notice')

    def without_legal_pages(self):
        """The template minus the pages that print the email: what a site with no email would write."""
        for slug in self.LEGAL_PAGES:
            shutil.rmtree(self.root / 'src' / 'pages' / slug)

    def test_every_case_with_an_email_builds_and_validates_in_strict_mode(self):
        for name, changes in self.CASES.items():
            with self.subTest(case=name):
                self.site(**changes)
                ok, stdout = self.build()
                self.assertTrue(ok, stdout)
                self.assertEqual(self.strict_checks(), [])

    def test_without_an_email_unpublished_legal_drafts_do_not_break_the_build(self):
        for name, changes in self.NO_EMAIL.items():
            with self.subTest(case=name):
                self.site(**changes)
                ok, stdout = self.build()
                self.assertTrue(ok, stdout)
                for slug in ('legal-notice', 'privacy-policy', 'cookie-policy'):
                    self.assertFalse((self.root / 'dist' / slug / 'index.html').exists())
                self.assertNotIn('mailto:', '\n'.join(p.read_text(encoding='utf-8')
                                                        for p in (self.root / 'dist').rglob('*.html')))

    def test_the_pages_only_have_the_channels_that_exist(self):
        pages = lambda: '\n'.join(p.read_text(encoding='utf-8') for p in (self.root / 'dist').rglob('*.html'))
        self.site(phone_e164='')
        self.build()
        for forbidden in ('wa.me', 'whatsapp-float', 'tel:'):
            self.assertNotIn(forbidden, pages())
        self.without_legal_pages()
        self.site(contact_email='', phone_e164='+34600111222')
        self.build(validate=False)
        self.assertIn('tel:+34600111222', pages())
        self.assertNotIn('wa.me', pages())
        self.site(contact_email='', phone_e164='', whatsapp_e164='+34600111222')
        self.build(validate=False)
        self.assertIn('wa.me/34600111222', pages())
        self.assertNotIn('tel:', pages())
        self.assertNotIn('mailto:', self.dist('contact/index.html'))
        self.site(contact_email='', phone_e164='', whatsapp_e164='')
        self.build(validate=False)
        language = json.loads((self.root / 'src' / 'data' / 'site.json').read_text(encoding='utf-8'))['language']
        self.assertIn(build.UI[language]['contact_empty'], self.dist('contact/index.html'))
        self.assertNotIn('wa.me', pages())

    def test_an_empty_whatsapp_link_names_the_missing_key(self):
        footer = self.root / 'src' / 'partials' / 'footer.html'
        footer.write_text(footer.read_text(encoding='utf-8').replace(
            '</footer>', '<a href="{{whatsapp_link}}">WhatsApp</a></footer>'), encoding='utf-8')
        self.assertTrue(self.build(validate=False)[0])           # the validator reports it, not the build
        ok, stdout = self.build()
        self.assertFalse(ok)
        self.assertIn('"whatsapp_e164" of src/data/site.json', stdout)
        self.site(whatsapp_e164='+34600111222')
        ok, stdout = self.build()
        self.assertTrue(ok, stdout)

    def test_the_template_has_no_hand_written_contact_links(self):
        for path in [self.root / 'src' / 'layout.html', *(self.root / 'src' / 'partials').rglob('*'),
                     *(self.root / 'src' / 'pages').rglob('*.html'), *(self.root / 'src' / 'static').rglob('*.txt')]:
            if path.is_file():
                text = path.read_text(encoding='utf-8')
                for forbidden in ('wa.me', 'whatsapp-float', 'mailto:'):
                    self.assertNotIn(forbidden, text, f'{path.relative_to(self.root)}: {forbidden}')


class TestTemplateStaticAssetContract(TemplateCopy):
    def test_brand_assets_use_the_declared_paths_and_formats(self):
        static = self.root / 'src' / 'static'
        expected = (
            'favicon.ico',
            'images/logo.svg',
            'images/og-image.jpg',
            'images/apple-touch-icon.png',
        )
        for relative in expected:
            with self.subTest(asset=relative):
                self.assertTrue((static / relative).is_file(), f'missing src/static/{relative}')

        layout = (self.root / 'src' / 'layout.html').read_text(encoding='utf-8')
        header = (self.root / 'src' / 'partials' / 'header.html').read_text(encoding='utf-8')
        footer = (self.root / 'src' / 'partials' / 'footer.html').read_text(encoding='utf-8')
        entity = (self.root / 'src' / 'data' / 'entity.json').read_text(encoding='utf-8')
        self.assertIn('href="/favicon.ico"', layout)
        self.assertIn('sizes="16x16 32x32 48x48"', layout)
        ico = (static / 'favicon.ico').read_bytes()
        self.assertGreaterEqual(len(ico), 6)
        reserved, image_type, image_count = struct.unpack_from('<HHH', ico, 0)
        self.assertEqual((reserved, image_type), (0, 1))
        ico_sizes = set()
        for index in range(image_count):
            width, height = struct.unpack_from('<BB', ico, 6 + index * 16)
            ico_sizes.add((width or 256, height or 256))
        self.assertEqual(ico_sizes, {(16, 16), (32, 32), (48, 48)})
        self.assertIn('href="/images/apple-touch-icon.png"', layout)
        self.assertIn('/images/og-image.jpg', layout)
        self.assertIn('content="image/jpeg"', layout)
        link_tags = re.findall(r'<link\b[^>]*>', layout, flags=re.IGNORECASE)
        favicon_links = []
        for tag in link_tags:
            rel = re.search(r'\brel="([^"]+)"', tag, flags=re.IGNORECASE)
            href = re.search(r'\bhref="([^"]+)"', tag, flags=re.IGNORECASE)
            if not rel or not href:
                continue
            rel_tokens = rel.group(1).lower().split()
            is_favicon = any(token == 'icon' or token.endswith('-icon') for token in rel_tokens)
            is_apple_touch = 'apple-touch-icon' in rel_tokens
            if is_favicon and not is_apple_touch:
                favicon_links.append(href.group(1))
        self.assertEqual(favicon_links, ['/favicon.ico'], 'the template must declare exactly one favicon: favicon.ico')
        image_files = {p.relative_to(static / 'images').as_posix() for p in (static / 'images').rglob('*') if p.is_file()}
        self.assertEqual(image_files, {'logo.svg', 'og-image.jpg', 'apple-touch-icon.png'})
        source_favicons = [p.name for p in static.rglob('*') if p.is_file() and 'favicon' in p.name.lower()]
        self.assertEqual(source_favicons, ['favicon.ico'])
        self.assertIn('/images/logo.svg', header)
        self.assertIn('/images/logo.svg', footer)
        self.assertIn('/images/logo.svg', entity)
        self.assertIn('/images/og-image.jpg', entity)

        ok, stdout = self.build()
        self.assertTrue(ok, stdout)
        output_bytes = sum(path.stat().st_size for path in (self.root / 'dist').rglob('*')
                           if path.is_file() and not path.is_symlink())
        total_match = re.search(r'Total size\s+([\d,]+) bytes', stdout)
        self.assertIsNotNone(total_match, stdout)
        self.assertEqual(int(total_match.group(1).replace(',', '')), output_bytes,
                         'Total size must include every published file, not just generated HTML')
        for relative in expected:
            self.assertTrue((self.root / 'dist' / relative).is_file(), f'missing dist/{relative}')
        source_logo = (static / 'images' / 'logo.svg').read_bytes()
        published_logo = (self.root / 'dist' / 'images' / 'logo.svg').read_bytes()
        self.assertLessEqual(len(published_logo), len(source_logo))
        self.assertEqual((static / 'images' / 'logo.svg').read_bytes(), source_logo, 'the build must not rewrite source SVG')
        published_favicons = [p.relative_to(self.root / 'dist').as_posix() for p in (self.root / 'dist').rglob('*')
                              if p.is_file() and p.name.lower().startswith('favicon.')]
        self.assertEqual(published_favicons, ['favicon.ico'], 'only favicon.ico may be published')


class TestTemplateOgImage(TemplateCopy):
    def test_the_published_size_is_the_one_of_the_jpeg(self):
        width, height, problem = build.read_jpeg_size(self.root / 'src' / 'static' / 'images' / 'og-image.jpg')
        self.assertIsNone(problem)
        ok, stdout = self.build()
        self.assertTrue(ok, stdout)
        home = self.dist('index.html')
        self.assertEqual(re.search(r'og:image:width" content="(\d+)"', home).group(1), str(width))
        self.assertEqual(re.search(r'og:image:height" content="(\d+)"', home).group(1), str(height))

    def test_the_template_image_is_a_good_size(self):
        self.assertEqual(self.build()[0], True)
        self.assertEqual([w for w in self.strict_checks() if 'og:image' in str(w)], [])


@ONLY_ON_THE_SAMPLE_TEMPLATE
class TestSampleValues(unittest.TestCase):
    def test_the_table_matches_the_site_json_that_ships(self):
        config = json.loads((STARTER / 'data' / 'site.json').read_text(encoding='utf-8'))
        for key, sample in check_site.SAMPLE_VALUES.items():
            with self.subTest(key=key):
                self.assertEqual(config.get(key), sample)


@ONLY_ON_THE_SAMPLE_TEMPLATE
class TestPrelaunchCommand(TemplateCopy):
    """`check_site.py --prelaunch` through the command line: fails with the base, passes with real data."""

    def setUp(self):
        super().setUp()
        shutil.copytree(REPO / 'legible', self.root / 'legible', ignore=shutil.ignore_patterns('__pycache__'))

    def run_py(self, *args):
        env = {k: v for k, v in os.environ.items() if k != 'SITE_URL'}
        return subprocess.run([sys.executable, '-B', *args], cwd=self.root, capture_output=True, text=True, env=env)

    def test_base_audit_classifies_tasks_and_deduplicates_dist_occurrences(self):
        self.assertEqual(self.run_py('legible/build.py').returncode, 0)
        result = self.run_py('legible/check_site.py', '--prelaunch')
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('PREPUBLICATION AUDIT: NOT READY', result.stdout)
        self.assertIn('BLOCKING — must fix before publication (7)', result.stdout)
        self.assertIn('CONDITIONAL — confirm applicability or conversion route (1)', result.stdout)
        self.assertIn('OPTIONAL — reusable source content excluded from publication (4)', result.stdout)
        self.assertIn('src/pages/example/index.html', result.stdout)
        normalized_output = ' '.join(result.stdout.split())
        self.assertEqual(normalized_output.count('the output contains "YOUR-DOMAIN"'), 1)
        self.assertEqual(normalized_output.count('the output contains "Your Business"'), 1)
        self.assertIn('(12 in total)', normalized_output)

    def test_the_base_fails_and_names_its_keys_and_a_copy_with_real_data_passes(self):
        self.assertEqual(self.run_py('legible/build.py').returncode, 0)
        result = self.run_py('legible/check_site.py', '--prelaunch')
        self.assertEqual(result.returncode, 1, result.stdout)
        for key in ('site_url', 'site_name', 'contact_email', 'legal_name'):
            self.assertIn(f'"{key}"', result.stdout)
        self.assertIn('SAMPLE COPY', result.stdout)
        real = {key: f'Real {key}' for key in check_site.SAMPLE_VALUES}
        real.update(site_url='https://real.test', contact_email='real@real.test', phone_e164='+34600111222',
                    country_code='ES')
        self.site(**real)
        for page in (self.root / 'src' / 'pages').rglob('*.html'):
            text = page.read_text(encoding='utf-8')
            page.write_text(re.sub(r'\s*<!-- SAMPLE COPY[^>]*-->', '', text), encoding='utf-8')
        self.assertEqual(self.run_py('legible/build.py').returncode, 0)
        result = self.run_py('legible/check_site.py', '--prelaunch')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('PREPUBLICATION AUDIT: READY', result.stdout)


class TestTemplateStylesheet(TemplateCopy):
    """`site.css` carries only what the template uses: no dead classes, no dead or undefined tokens."""

    def setUp(self):
        super().setUp()
        self.css = stylesheet(self.root)

    def classes_in_css(self):
        selectors = ' '.join(re.findall(r'([^{}]+)\{', re.sub(r'"[^"]*"', '', self.css)))
        return set(re.findall(r'\.([A-Za-z_][\w-]*)', selectors))

    def classes_in_use(self):
        used = set()
        for page in (self.root / 'src').rglob('*.html'):
            for value in re.findall(r'class="([^"]*)"', page.read_text(encoding='utf-8')):
                used.update(value.split())
        # The engine writes some classes itself (menu, contact buttons, floating WhatsApp button).
        engine = '\n'.join((REPO / 'legible' / name).read_text(encoding='utf-8') for name in ('build.py', 'business.py'))
        for value in re.findall(r'class=\\?"([^"\\{]*)', engine):
            used.update(value.split())
        used.update(re.findall(r'"([a-z][\w-]*)"', engine))
        return used

    def test_every_class_of_the_stylesheet_is_used_by_a_page_or_by_the_engine(self):
        dead = sorted(self.classes_in_css() - self.classes_in_use())
        self.assertEqual(dead, [], 'classes in site.css that nothing uses: %s' % ', '.join(dead))

    def tokens(self):
        root = re.search(r':root\s*\{(.*?)\n\}', self.css, re.S).group(1)
        return set(re.findall(r'(--[\w-]+)\s*:', root)), self.css.replace(root, '')

    def test_every_token_is_used_and_every_use_is_defined(self):
        defined, rest = self.tokens()
        used = set(re.findall(r'var\((--[\w-]+)', rest))
        self.assertEqual(sorted(defined - used), [], 'tokens that nothing uses')
        self.assertEqual(sorted(used - defined), [], 'tokens used but not defined')

    def test_the_old_token_names_are_gone(self):
        defined, rest = self.tokens()
        old = {'--ink', '--soft', '--muted', '--accent-ink', '--blue', '--blue-2', '--glow-teal', '--glow-amber',
               '--s1', '--s2', '--s3', '--term', '--deep', '--deep-line', '--line-2', '--green', '--amber',
               '--font-mono'}
        self.assertEqual(sorted(old & (defined | set(re.findall(r'var\((--[\w-]+)', rest)))), [])


class TestStylesheetAccessibility(TemplateCopy):
    """Colour, contrast, motion, focus and touch targets of `site.css`, read from the file itself.

    Every check is derived from the tokens in `:root`, so a different palette (a light theme, for example) that
    only changes `:root` keeps passing as long as it stays readable.
    """

    # The canonical policy is owned by legible/accessibility.py, not duplicated in this test file.
    CONTRAST = accessibility.CONTRAST_RULES

    def setUp(self):
        super().setUp()
        self.css = stylesheet(self.root)
        self.root_css = root_block(self.css)
        self.outside_root = self.css.replace(self.root_css, '')

    def token(self, name):
        value = re.search(r'--%s:\s*([^;]+);' % re.escape(name), self.root_css)
        self.assertIsNotNone(value, 'the token --%s is not defined in :root' % name)
        return value.group(1).strip()

    def test_text_and_controls_pass_the_central_accessibility_audit(self):
        report = accessibility.audit_stylesheet(self.css, source='src/css/site.css')
        self.assertEqual(report.errors, [], accessibility.format_failures(report, 'src/css/site.css'))
        self.assertGreaterEqual(report.checked_pairs, 30, 'the audit must cover semantic roles and real components')

    def test_contrast_threshold_is_compared_before_display_rounding(self):
        self.assertFalse(accessibility.meets_contrast(2.999, 3.0))
        self.assertTrue(accessibility.meets_contrast(3.0, 3.0))

    def test_effective_body_background_is_not_left_as_an_unresolved_gradient(self):
        report = accessibility.audit_stylesheet(self.css, source='src/css/site.css')
        self.assertTrue(report.passed, accessibility.format_failures(report, 'src/css/site.css'))
        self.assertFalse(any('gradient' in note for note in report.review_notes))
        body_rules = re.findall(r'(?<![\w.-])body\s*\{([^{}]*)\}', self.css)
        last_background = ''
        if body_rules:
            declarations = dict((name.strip(), value.strip()) for name, value in
                                (part.split(':', 1) for part in body_rules[-1].split(';') if ':' in part))
            last_background = declarations.get('background', '')
        if 'gradient(' in last_background.lower():
            self.assertGreaterEqual(report.checked_pairs, 39,
                                    'the default radial gradient must add seven foreground checks')

    def test_build_accessibility_gate_cannot_be_bypassed_or_destroy_existing_output(self):
        css_path = self.root / 'src' / 'css' / 'site.css'
        css = css_path.read_text(encoding='utf-8')
        css = css.replace('--whatsapp: #087A3B;', '--whatsapp: #25D366;')
        css = css.replace('--whatsapp-hover: #066B34;', '--whatsapp-hover: #1EBE5A;')
        css_path.write_text(css, encoding='utf-8')
        out = self.root / 'dist'
        out.mkdir()
        sentinel = out / 'keep-me.txt'
        sentinel.write_text('existing deployment remains untouched', encoding='utf-8')
        with contextlib.redirect_stderr(io.StringIO()) as message:
            ok = build.build(self.root, out_dir=out, no_validate=True)
        self.assertFalse(ok, 'the accessibility preflight must run even with no_validate=True')
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'existing deployment remains untouched')
        self.assertIn('WhatsApp floating button icon', message.getvalue())

    def test_check_site_reaudits_the_generated_stylesheet(self):
        ok, _ = self.build(validate=False)
        self.assertTrue(ok)
        generated = self.root / 'dist' / 'css' / 'site.css'
        css = generated.read_text(encoding='utf-8')
        css = css.replace('--whatsapp: #087A3B;', '--whatsapp: #25D366;')
        css = css.replace('--whatsapp-hover: #066B34;', '--whatsapp-hover: #1EBE5A;')
        generated.write_text(css, encoding='utf-8')
        errors, _ = check_site.run_checks(self.root / 'dist', build.load_site(self.root).site_url)
        self.assertTrue(any('WhatsApp floating button icon' in message for _, message in errors))

    def test_theme_color_is_the_background_token(self):
        bg = self.token('bg').lower()
        config = json.loads((self.root / 'src' / 'data' / 'site.json').read_text(encoding='utf-8'))
        self.assertEqual(config['theme_color'].lower(), bg)
        self.assertTrue(self.build()[0])
        self.assertIn('<meta name="theme-color" content="%s">' % config['theme_color'], self.dist('index.html'))

    def test_color_scheme_matches_the_palette(self):
        found = re.search(r'(?<![\w-])color-scheme:\s*([^;]+);', self.root_css)
        declared = found.group(1).strip() if found else None
        expected = 'dark' if relative_luminance(self.token('bg')) < 0.18 else 'light'
        self.assertEqual(declared, expected, 'color-scheme must say whether --bg is a dark or a light colour')
        layout = (self.root / 'src' / 'layout.html').read_text(encoding='utf-8')
        self.assertIn('<meta name="color-scheme" content="%s">' % expected, layout,
                      'the color-scheme meta of layout.html must say the same as :root')

    def test_no_colour_is_written_outside_root(self):
        found = re.findall(r'#[0-9A-Fa-f]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix)\(',
                           self.outside_root)
        self.assertEqual(found, [], 'colours outside :root (use a token): %s' % ', '.join(found))

    def test_there_is_no_motion(self):
        found = re.findall(r'\b(transition[\w-]*|animation[\w-]*|@keyframes|scroll-behavior|will-change)\b', self.css)
        self.assertEqual(found, [], 'the stylesheet promises no motion: %s' % ', '.join(found))

    def test_keyboard_focus_is_visible_and_never_removed(self):
        self.assertRegex(self.css, r'(^|\n):focus-visible\s*\{[^}]*outline:\s*\d+px solid var\(--accent\)')
        self.assertEqual(re.findall(r'outline(?:-style)?\s*:\s*(?:none|0)\b', self.css), [],
                         'an outline is removed: keyboard users lose the focus ring')

    def declared(self, selector, prop):
        """Every `prop` value (in px) declared for exactly `selector`, in any rule or media query."""
        values = []
        for selectors, body in rules(self.css):
            if selector in selectors:
                values += [int(v) for v in re.findall(r'(?<![\w-])%s:\s*(\d+)px' % prop, body)]
        return values

    def test_touch_targets_are_at_least_44_px(self):
        for selector in ('.nav-link', '.nav-sublink', '.footer-nav a', '.footer-contact-item',
                         '.footer-logo', '.breadcrumb a', '.button'):
            values = self.declared(selector, 'min-height')
            self.assertTrue(values, '%s declares no min-height' % selector)
            self.assertGreaterEqual(min(values), 44, '%s has a target of %d px' % (selector, min(values)))
        for prop in ('width', 'height'):
            self.assertEqual(self.declared('.nav-toggle-label', prop), [44], 'the menu button must be 44 px')

    BREAKPOINTS = {640, 768, 960, 1100}

    def test_media_queries_use_only_the_documented_breakpoints(self):
        """Custom properties do not work in @media, so the four widths of the header comment are the whole set."""
        found = {int(v) for v in re.findall(r'@media\s*\((?:min|max)-width:\s*(\d+)px\)', self.css)}
        self.assertEqual(sorted(found - self.BREAKPOINTS), [],
                         'breakpoints outside %s: add the value to the header comment and to this test, or reuse one'
                         % sorted(self.BREAKPOINTS))

    def test_header_offsets_derive_from_the_header_height_token(self):
        self.assertRegex(self.token('header-h'), r'^\d+px$')
        derived = self.outside_root
        self.assertRegex(derived, r'\.site-header \.page-width\s*\{[^}]*min-height:\s*var\(--header-h\)')
        self.assertRegex(derived, r'\[id\]\s*\{[^}]*scroll-margin-top:\s*calc\(var\(--header-h\)')
        self.assertRegex(derived, r'max-height:\s*calc\(100dvh - var\(--header-h\)\)')
        self.assertEqual(re.findall(r'\b(?:min-height|scroll-margin-top):\s*1[0-9]{2}px', derived), [],
                         'a header-sized number is written by hand: use --header-h')

    def test_the_mobile_menu_scrolls_on_its_own(self):
        panel = [body for selectors, body in rules(self.css) if selectors == ['.site-nav']][0]
        self.assertIn('overflow-y: auto', panel)
        self.assertIn('max-height: calc(100dvh', panel)
        self.assertIn('overscroll-behavior: contain', panel)

    def test_the_logo_size_comes_from_the_svg_not_from_hand_written_numbers(self):
        self.assertNotIn('logo-ratio', self.css)
        self.assertNotRegex(self.outside_root, r'aspect-ratio:\s*\d')
        for part in ('header', 'footer'):
            html = (self.root / 'src' / 'partials' / (part + '.html')).read_text(encoding='utf-8')
            img = re.search(r'<img[^>]*logo\.svg[^>]*>', html).group(0)
            self.assertIn('width="{{logo_%s_width}}"' % part, img)
            self.assertIn('height="{{logo_%s_height}}"' % part, img)

    def test_home_and_example_use_the_same_card_component(self):
        for page in ('index.html', 'example/index.html'):
            html = (self.root / 'src' / 'pages' / page).read_text(encoding='utf-8')
            grid = re.search(r'<div class="card-grid">(.*?)</div>', html, re.S)
            self.assertIsNotNone(grid, '%s has no .card-grid' % page)
            cards, headings = grid.group(1).count('class="card"'), grid.group(1).count('<h3>')
            self.assertGreaterEqual(cards, 3)
            self.assertEqual(cards, headings, '%s: every item of the grid must be a .card with its own heading' % page)

    def test_the_menu_button_stays_visible_in_forced_colors_mode(self):
        """Windows high contrast overrides `background`, so the three bars must be painted with a system colour."""
        block = re.search(r'@media\s*\(forced-colors:\s*active\)\s*\{(.*?)\n\}', self.css, re.S)
        self.assertIsNotNone(block, 'site.css has no @media (forced-colors: active) rule: the menu button would vanish')
        inner = [(selectors, body) for selectors, body in rules(block.group(1))]
        self.assertEqual(len(inner), 1, 'the forced-colors block must hold exactly one rule')
        selectors, body = inner[0]
        self.assertEqual(sorted(selectors),
                         sorted(['.nav-toggle-label span', '.nav-toggle-label::before', '.nav-toggle-label::after']),
                         'the rule must cover the three bars of the menu button')
        self.assertRegex(body, r'background(-color)?:\s*CanvasText\s*;?')
        self.assertNotRegex(body, r'#[0-9A-Fa-f]{3,8}\b', 'a system colour needs no hexadecimal value')




class TestSmoke(TemplateCopy):
    """Build the template as it ships and require a clean validator run (errors and warnings)."""

    def build_to(self, minify):
        out = self.root / 'output'
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            ok = build.build(self.root, out_dir=out, minify=minify, no_validate=True)
        self.assertTrue(ok, stdout.getvalue())
        return out

    def _build_and_validate(self, minify):
        out = self.build_to(minify)
        problems = check_site.run_checks(out, build.load_site(self.root).site_url)
        self.assertEqual([x for part in problems for x in part], [], 'the validator should pass in strict mode')
        self.assertTrue((out / 'index.html').is_file())
        self.assertTrue((out / 'sitemap.xml').is_file())

    def test_template_minified(self):
        self._build_and_validate(minify=True)

    def test_template_unminified(self):
        self._build_and_validate(minify=False)

    def test_check_site_detects_an_error(self):
        """The smoke test only counts if the validator really fails when something is wrong."""
        out = self.build_to(True)
        index = out / 'index.html'
        index.write_text(index.read_text(encoding='utf-8').replace('<h1', '<h2').replace('</h1>', '</h2>'), encoding='utf-8')
        errors, _ = check_site.run_checks(out, build.load_site(self.root).site_url)
        self.assertTrue(errors)

    def test_default_project_does_not_invent_whatsapp_links(self):
        """The Legible project website has no phone number, so it must not fabricate a WhatsApp route."""
        out = self.build_to(True)
        pages = '\n'.join(path.read_text(encoding='utf-8') for path in out.rglob('*.html'))
        self.assertNotIn('wa.me/', pages)
        self.assertNotIn('whatsapp-float', pages)

    def test_no_validate_with_out_does_not_touch_the_projects_dist(self):
        self.build_to(True)
        self.assertFalse((self.root / 'dist').exists())


class TestNoDomainInTheSources(unittest.TestCase):
    def test_no_source_page_has_the_sample_domain_hardcoded(self):
        """Regression: in src/ only {{site_url}} (or {{page_url}}) is allowed; site.json holds the one value."""
        for f in STARTER.rglob('*'):
            if f.is_file() and f.suffix in ('.html', '.json', '.txt', '.css') and f.name != 'site.json':
                self.assertNotIn('YOUR-DOMAIN', f.read_text(encoding='utf-8'), f.relative_to(STARTER).as_posix())


class TestTemplateMainType(TemplateCopy):
    """The template builds and passes the strict validator with the first type of every class of the business
    table (the list lives in `fixtures.MAIN_TYPES`, not in the documentation) and with a list of types."""

    def build_with_type(self, new_type):
        path = self.root / 'src' / 'data' / 'entity.json'
        nodes = json.loads(path.read_text(encoding='utf-8'))
        next(n for n in nodes if str(n.get('@id', '')).endswith('/#business'))['@type'] = new_type
        path.write_text(json.dumps(nodes, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        ok, out = self.build()
        self.assertTrue(ok, out)
        self.assertEqual(self.strict_checks(), [])

    def test_the_first_type_of_every_class_builds_and_passes_the_strict_validator(self):
        for new_type in fixtures.MAIN_TYPES:
            with self.subTest(type=new_type):
                self.build_with_type(new_type)

    def test_a_list_of_types_builds_and_passes_the_strict_validator(self):
        self.build_with_type(['VeterinaryCare', 'LocalBusiness'])


class TestTemplateInSpanish(TemplateCopy):
    """`language: es` on the template, end to end (the old TestLanguageRegression case that no in-process test
    had): it builds, passes the strict validator and publishes the lang and og:locale of Spanish."""

    def test_the_template_builds_and_passes_the_strict_validator_in_spanish(self):
        self.site(language='es')
        ok, out = self.build()
        self.assertTrue(ok, out)
        self.assertEqual(self.strict_checks(), [])
        home = self.dist('index.html')
        self.assertIn('<html lang="es"', home)
        self.assertIn('content="es_ES"', home)


class TestSamplePagesHaveUpdated(unittest.TestCase):
    """The sitemap takes the lastmod of every page from `updated`: the template's pages all carry it."""

    def test_every_sample_page_has_updated(self):
        pages = sorted(f for f in (STARTER / 'pages').rglob('*.html') if f.name != '404.html')  # the 404 is not in the sitemap
        self.assertTrue(pages)
        for page in pages:
            with self.subTest(page=page.relative_to(STARTER).as_posix()):
                front, _ = build.parse_front_matter(page.read_text(encoding='utf-8'))
                self.assertIn('updated', front)


class TestCommandLine(unittest.TestCase):
    def build_py(self, *args):
        return subprocess.run([sys.executable, str(LEGIBLE / 'build.py'), *args],
                              capture_output=True, text=True, cwd=REPO)

    def test_unknown_argument_fails_without_traceback(self):
        r = self.build_py('--bogus')
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn('Traceback', r.stderr)

    def test_flags_without_value_or_with_invalid_value_fail_without_traceback(self):
        for args in (('--minify',), ('--out',), ('--minify', 'maybe')):
            with self.subTest(args=args):
                r = self.build_py(*args)
                self.assertNotEqual(r.returncode, 0)
                self.assertNotIn('Traceback', r.stderr)

    def test_correct_usage_builds(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = copy_project(Path(tmp) / 'project')
            r = subprocess.run([sys.executable, str(project / 'legible' / 'build.py'), '--minify', 'true',
                                '--out', str(Path(tmp) / 'o'), '--no-validate'], capture_output=True, text=True,
                               cwd=project)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((Path(tmp) / 'o' / 'index.html').is_file())

    def _run_build_script(self, site_url=None, extra_args=(), env_overrides=None):
        """Run build.sh of a temporary copy (it writes to that copy's dist/)."""
        with tempfile.TemporaryDirectory() as tmp:
            project = copy_project(Path(tmp) / 'project')
            env = {k: v for k, v in os.environ.items() if k not in ('SITE_URL', 'CSS_MINIFY', 'CHECK_STRICT')}
            if site_url is not None:
                env['SITE_URL'] = site_url
            if env_overrides:
                env.update(env_overrides)
            return subprocess.run(['bash', str(project / 'legible' / 'build.sh'), *extra_args],
                                  capture_output=True, text=True, cwd=project, env=env)

    def test_build_script_runs_readiness_once_and_blocks_publication_of_sample_site(self):
        """The wrapper builds once, reports NOT READY and keeps the generated dist for inspection."""
        r = self._run_build_script()
        self.assertEqual(r.returncode, 1, f'{r.stdout}\n{r.stderr}')
        self.assertIn('LEGIBLE STARTER PROJECT', r.stdout)
        self.assertIn('LEGIBLE PREVIEW READY — PUBLICATION PENDING', r.stdout)
        self.assertRegex(r.stdout, r'(?m)^\[OK\]    Build +PASS$')
        self.assertIn('(exit code 1)', r.stdout)

    def test_build_script_honours_environment_and_explicit_legacy_minify_argument(self):
        r = self._run_build_script(env_overrides={'CSS_MINIFY': 'TRUE', 'CHECK_STRICT': 'FALSE'},
                                  extra_args=('--minify', 'false'))
        self.assertEqual(r.returncode, 1, f'{r.stdout}\n{r.stderr}')
        self.assertIn('LEGIBLE STARTER PROJECT', r.stdout)
        self.assertIn('PUBLICATION PENDING', r.stdout)
        self.assertRegex(r.stdout, r'(?m)^\[OK\]    CSS_MINIFY +FALSE \(command line\)$')
        self.assertRegex(r.stdout, r'(?m)^\[OK\]    CHECK_STRICT +FALSE \(environment\)$')
        self.assertIn('HTML and CSS were not minified', r.stdout)

    def test_build_script_minifies_and_is_strict_unless_the_variables_say_false(self):
        for value, minified, source in ((None, 'TRUE', 'default'), (' false ', 'FALSE', 'environment')):
            with self.subTest(value=value):
                r = self._run_build_script(env_overrides=value and {'CSS_MINIFY': value, 'CHECK_STRICT': value})
                self.assertRegex(r.stdout, rf'(?m)^\[OK\]    CSS_MINIFY +{minified} \({source}\)$')
                self.assertRegex(r.stdout, rf'(?m)^\[OK\]    CHECK_STRICT +{minified} \({source}\)$')
                self.assertEqual('were not minified' in r.stdout, minified == 'FALSE')

    def test_build_script_maps_legacy_out_to_readiness_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'custom-output'
            r = self._run_build_script(extra_args=('--out', str(output)))
            self.assertEqual(r.returncode, 1, f'{r.stdout}\n{r.stderr}')
            self.assertTrue((output / 'index.html').is_file())

    def test_build_script_rejects_local_development_readiness_bypass(self):
        r = self._run_build_script(extra_args=('--allow-not-ready',))
        self.assertEqual(r.returncode, 2)
        self.assertIn('--allow-not-ready is reserved for local development', r.stderr)

    def test_build_script_help_documents_wrapper_arguments_not_validator_arguments(self):
        r = self._run_build_script(extra_args=('--help',))
        self.assertEqual(r.returncode, 0, f'{r.stdout}\n{r.stderr}')
        self.assertIn('Usage: bash legible/build.sh', r.stdout)
        self.assertIn('--minify true|false', r.stdout)
        self.assertIn('--out DIR', r.stdout)
        self.assertIn('does not run tests', r.stdout)
        self.assertNotIn('--prelaunch', r.stdout)

    def test_standalone_validator_site_url_overrides_invalid_config(self):
        """--site-url must be applied before build.py validates site.json during import."""
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'project'
            copy_project(project)
            out = Path(tmp) / 'output'
            built = run_build(project, out, site_url='https://example.com')
            self.assertEqual(built.returncode, 0, f'{built.stdout}\n{built.stderr}')

            config_path = project / 'src' / 'data' / 'site.json'
            config = json.loads(config_path.read_text(encoding='utf-8'))
            config['site_url'] = 'http://invalid.example'
            config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')

            without_override = run_check(project, out)
            self.assertNotEqual(without_override.returncode, 0)
            self.assertIn('SITE_URL must start with https://',
                          without_override.stdout + without_override.stderr)

            env = {k: v for k, v in os.environ.items() if k != 'SITE_URL'}
            script = project / 'legible' / 'check_site.py'
            for flag in (['--site-url', 'https://example.com'], ['--site-url=https://example.com']):
                with self.subTest(flag=flag):
                    r = subprocess.run(
                        [sys.executable, str(script), '--dir', str(out), '--strict', *flag],
                        capture_output=True, text=True, env=env, cwd=project)
                    self.assertEqual(r.returncode, 0, f'{r.stdout}\n{r.stderr}')


def _agents_text():
    return (REPO / 'AGENTS.md').read_text(encoding='utf-8')


class TestAgentsGuards(unittest.TestCase):
    """AGENTS.md is the prompt an AI reads first. Three static guards keep it short, keep the commands the user
    types and keep the rules that protect the user. They check stable fragments, not whole paragraphs."""

    COMMANDS = ('legible start', 'legible continue', 'legible help')

    def test_agents_exists_and_stays_within_150_lines(self):
        lines = _agents_text().splitlines()
        self.assertGreater(len(lines), 0)
        self.assertLessEqual(len(lines), 150, 'AGENTS.md is a prompt: keep it at 150 lines or fewer')

    def test_each_command_is_in_agents(self):
        agents = _agents_text()
        for command in self.COMMANDS:
            self.assertIn(f'`{command}`', agents, f'AGENTS.md does not list `{command}`')

    @unittest.skipUnless(fixtures.src_is_the_shipped_base(), 'an adapted site has its own README')
    def test_each_command_is_in_the_readme(self):
        readme = (REPO / 'README.md').read_text(encoding='utf-8')
        for command in self.COMMANDS:
            self.assertIn(f'`{command}`', readme, f'README.md does not list `{command}`')

    def test_the_rules_that_protect_the_user_are_kept(self):
        agents = _agents_text()
        for fragment in ('<!-- SAMPLE COPY -->', 'not legal advice', 'Never invent facts',
                         'legible/build.py --all', 'check_site.py --prelaunch', 'ONE question'):
            self.assertIn(fragment, agents, f'AGENTS.md lost: {fragment}')


if __name__ == '__main__':
    unittest.main()
