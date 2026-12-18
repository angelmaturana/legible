#!/usr/bin/env python3
"""Regression tests for the Legible starter website and its no-domain preview mode.

They test the frozen copy in `tests/starter-src/`, not `src/`, so they keep passing after `legible start` replaces
`src/` with a real site. `TestFrozenStarterCopy` keeps the copy identical to `src/` while `src/` is still the base."""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'legible'))
sys.path.insert(0, str(HERE))

import build  # noqa: E402
import check_site  # noqa: E402
import common  # noqa: E402
import fixtures  # noqa: E402
import readiness  # noqa: E402

STARTER = fixtures.STARTER_SRC
REFRESH = ('python3 -c "import shutil; shutil.rmtree(\'tests/starter-src\'); '
           'shutil.copytree(\'src\', \'tests/starter-src\', ignore=shutil.ignore_patterns(\'__pycache__\'))"')


def tree(root):
    """{relative path: bytes} of every file under `root`."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts}


@unittest.skipUnless(fixtures.src_is_the_shipped_base(),
                     'src/ holds an adapted site: the frozen starter copy no longer has to match it')
class TestFrozenStarterCopy(unittest.TestCase):
    """While src/ is still the shipped Legible website, the frozen copy the tests use must be identical to it."""

    def test_the_frozen_starter_copy_matches_src(self):
        frozen, live = tree(STARTER), tree(ROOT / 'src')
        changed = sorted(set(frozen) ^ set(live) | {k for k in set(frozen) & set(live) if frozen[k] != live[k]})
        self.assertEqual(changed, [], 'src/ and tests/starter-src/ differ. After editing the Legible website, '
                                      f'refresh the frozen copy from the repository root:\n  {REFRESH}')


class TestShippedBaseDetection(unittest.TestCase):
    def write(self, root, **config):
        (root / 'src/data').mkdir(parents=True)
        (root / 'src/data/site.json').write_text(json.dumps(config), encoding='utf-8')

    def test_only_the_untouched_legible_website_counts_as_the_base(self):
        cases = [
            ({'site_name': 'Legible', 'project_mode': 'starter', 'site_url': ''}, True),
            ({'site_name': 'Bar Colon', 'project_mode': 'starter', 'site_url': ''}, False),
            ({'site_name': 'Legible', 'project_mode': 'production', 'site_url': 'https://legible.test'}, False),
            ({'site_name': 'Legible', 'project_mode': 'starter', 'site_url': 'https://legible.test'}, False),
        ]
        for config, expected in cases:
            with self.subTest(config=config), tempfile.TemporaryDirectory() as tmp:
                self.write(Path(tmp), **config)
                self.assertIs(fixtures.src_is_the_shipped_base(tmp), expected)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(fixtures.src_is_the_shipped_base(tmp))


class StarterProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        shutil.copytree(STARTER, self.root / 'src')
        # Readiness and validation import the engine modules from this test process; they operate on root paths
        # supplied explicitly and do not need a .git directory or a copy of the engine.

    def config(self):
        return json.loads((self.root / 'src/data/site.json').read_text(encoding='utf-8'))

    def save_config(self, value):
        (self.root / 'src/data/site.json').write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def test_default_site_is_legible_website_not_fictional_business(self):
        config = json.loads((STARTER / 'data/site.json').read_text(encoding='utf-8'))
        self.assertEqual(config['site_name'], 'Legible')
        self.assertEqual(config['project_mode'], 'starter')
        self.assertEqual(config['site_url'], '')
        self.assertNotIn('contact_email', config)
        self.assertNotIn('phone_e164', config)
        self.assertNotIn('city', config)
        self.assertNotIn('legal_name', config)
        home = (STARTER / 'pages/index.html').read_text(encoding='utf-8')
        self.assertIn('Python static-site generator', home)
        self.assertNotIn('SAMPLE COPY', home)

    def test_default_public_website_is_english_and_uses_english_routes(self):
        config = json.loads((STARTER / 'data/site.json').read_text(encoding='utf-8'))
        self.assertEqual(config['language'], 'en')
        self.assertEqual([item['url'] for item in config['nav']], [
            '/', '/documentation/', '/getting-started/', '/design/', '/architecture/', '/scope/'
        ])
        home = (STARTER / 'pages/index.html').read_text(encoding='utf-8')
        self.assertIn('lang', home.lower())
        self.assertIn('A clear, testable path', home)
        self.assertNotIn('Generador de sitios estáticos', home)

    def test_public_design_page_documents_complete_catalogue_and_theme_palettes(self):
        page = (STARTER / 'pages/design/index.html').read_text(encoding='utf-8')
        self.assertIn('12 themes', page)
        self.assertIn('10 page blueprints', page)
        self.assertIn('20 compositions', page)
        for slug in ('terminal', 'atelier', 'coast', 'cobalt', 'desk', 'estate',
                     'mediterranean', 'noir', 'orchard', 'play', 'sticker', 'swiss'):
            with self.subTest(theme=slug):
                self.assertIn(f'theme-palette--{slug}', page)
                self.assertTrue((ROOT / 'legible/resources/design/themes' / f'{slug}.css').is_file())
        self.assertFalse((STARTER / 'static/design-previews').exists())

    def test_starter_mode_uses_reserved_preview_origin_only_when_domain_is_empty(self):
        config = {'project_mode': 'starter', 'site_url': ''}
        self.assertEqual(common.resolve_site_url(config), common.STARTER_PREVIEW_URL)
        self.assertEqual(common.resolve_site_url(config, 'https://preview.example.test'),
                         'https://preview.example.test')

    def test_production_mode_still_requires_a_real_https_domain(self):
        with self.assertRaises(common.BuildError):
            common.resolve_site_url({'project_mode': 'production', 'site_url': ''})

    def test_invalid_project_mode_is_rejected(self):
        path = self.root / 'src/data/site.json'
        cfg = self.config()
        cfg['project_mode'] = 'demo'
        self.save_config(cfg)
        with self.assertRaises(common.BuildError) as ctx:
            common.load_site_config(self.root)
        self.assertIn('project_mode', str(ctx.exception))

    def test_starter_pages_are_noindex_and_production_pages_use_normal_indexing(self):
        ok = build.build(self.root, out_dir=self.root / 'dist', minify=True, no_validate=True)
        self.assertTrue(ok)
        home = (self.root / 'dist/index.html').read_text(encoding='utf-8')
        self.assertIn('<meta name="robots" content="noindex, follow">', home)
        cfg = self.config()
        cfg['project_mode'] = 'production'
        cfg['site_url'] = 'https://legible.example.test'
        self.save_config(cfg)
        ok = build.build(self.root, out_dir=self.root / 'dist-production', minify=True, no_validate=True)
        self.assertTrue(ok)
        production_home = (self.root / 'dist-production/index.html').read_text(encoding='utf-8')
        self.assertIn('index, follow, max-snippet', production_home)

    def test_legible_documentation_pages_are_generated_and_referenced(self):
        ok = build.build(self.root, out_dir=self.root / 'dist', minify=True, no_validate=True)
        self.assertTrue(ok)
        expected = (
            'index.html', 'documentation/index.html', 'getting-started/index.html',
            'design/index.html', 'architecture/index.html', 'scope/index.html',
        )
        for rel in expected:
            with self.subTest(page=rel):
                self.assertTrue((self.root / 'dist' / rel).is_file(), rel)
        self.assertFalse((self.root / 'dist/contact/index.html').exists())
        self.assertFalse((self.root / 'dist/legal-notice/index.html').exists())

    def test_public_documentation_pages_have_substantial_content_and_local_preview_noindex(self):
        ok = build.build(self.root, out_dir=self.root / 'dist', minify=True, no_validate=True)
        self.assertTrue(ok)
        for rel in ('index.html', 'documentation/index.html', 'getting-started/index.html',
                    'design/index.html', 'architecture/index.html', 'scope/index.html'):
            html = (self.root / 'dist' / rel).read_text(encoding='utf-8')
            self.assertIn('name=\"robots\" content=\"noindex, follow\"', html)
            main = re.search(r'<main\b.*?</main>', html, re.S | re.I)
            self.assertIsNotNone(main, rel)
            words = len(re.sub(r'<[^>]+>', ' ', main.group(0)).split())
            self.assertGreaterEqual(words, 250, f'{rel} has only {words} words')

    def test_starter_build_and_technical_validation_pass_without_domain_or_contact(self):
        report = readiness.create_readiness_report(self.root, out_dir=self.root / 'dist', minify=True)
        self.assertEqual(report['build']['status'], 'PASS', report['build'])
        self.assertEqual(report['validation']['status'], 'PASS', report['validation'])
        self.assertEqual(report['seo']['status'], 'PASS', report['seo'])
        self.assertEqual(report['accessibility']['status'], 'PASS', report['accessibility'])
        self.assertFalse(report['project']['domain_configured'])
        self.assertEqual(report['project']['site_url'], common.STARTER_PREVIEW_URL)

    def test_starter_readiness_explains_preview_and_does_not_dump_sample_business_errors(self):
        report = readiness.create_readiness_report(self.root, out_dir=self.root / 'dist', minify=True)
        rendered = readiness.format_readiness_report(report, exit_code=0, allow_not_ready=True)
        self.assertIn('LEGIBLE STARTER PROJECT', rendered)
        self.assertIn('PREVIEW READY', rendered)
        self.assertIn('NO BLOCKER', rendered)
        self.assertIn('OWNER REVIEW REQUIRED', rendered)
        self.assertIn('PUBLICATION PENDING', rendered)
        self.assertIn('legible.invalid', rendered)
        self.assertNotIn('Your Business', rendered)
        self.assertNotIn('YOUR-DOMAIN', rendered)
        self.assertNotIn('no real email or phone is configured', rendered)

    def test_starter_readiness_reports_configured_domain_but_keeps_noindex_gate(self):
        cfg = self.config()
        cfg['site_url'] = 'https://legible.example.test'
        self.save_config(cfg)
        report = readiness.create_readiness_report(self.root, out_dir=self.root / 'dist', minify=True)
        rendered = readiness.format_readiness_report(report, exit_code=0, allow_not_ready=True)
        self.assertIn('Public domain', rendered)
        self.assertIn('CONFIGURED — pages remain noindex in starter mode', rendered)
        self.assertIn('https://legible.example.test', rendered)
        self.assertIn('LOCKED — domain and production mode required', rendered)

    def test_starter_prelaunch_keeps_missing_domain_as_a_publication_blocker(self):
        ok = build.build(self.root, out_dir=self.root / 'dist', minify=True, no_validate=True)
        self.assertTrue(ok)
        findings = check_site.prelaunch_findings(self.root, self.root / 'dist')
        self.assertTrue(any('public domain is not configured' in item[1] for item in findings))
        summary = check_site.prelaunch_summary(findings)
        self.assertEqual(summary['status'], 'NOT READY')
        self.assertFalse(any('no real email or phone' in item[1] for item in findings))

    def test_switching_to_production_requires_configured_domain_and_drops_starter_noindex(self):
        cfg = self.config()
        cfg['project_mode'] = 'production'
        cfg['site_url'] = 'https://legible.example.test'
        self.save_config(cfg)
        ok = build.build(self.root, out_dir=self.root / 'dist', minify=True, no_validate=False)
        self.assertTrue(ok)
        home = (self.root / 'dist/index.html').read_text(encoding='utf-8')
        self.assertIn('index, follow, max-snippet', home)
        self.assertNotIn('<meta name="robots" content="noindex, follow">', home)
        findings = check_site.prelaunch_findings(self.root, self.root / 'dist')
        self.assertFalse(any('public domain is not configured' in item[1] for item in findings))
        self.assertFalse(any('project_mode is still' in item[1] for item in findings))


class EnvironmentOverrideTests(unittest.TestCase):
    """SITE_URL and PROJECT_MODE let one repository build as a preview on one host and a production site on another."""

    setUp = StarterProjectTests.setUp
    config = StarterProjectTests.config

    def environ(self, **values):
        base = {k: v for k, v in os.environ.items() if k not in ('SITE_URL', 'PROJECT_MODE')}
        base.update(values)
        return mock.patch.dict(os.environ, base, clear=True)

    def test_project_mode_from_the_environment_replaces_site_json(self):
        self.assertEqual(self.config()['project_mode'], 'starter')
        with self.environ(PROJECT_MODE=' Production '):
            self.assertEqual(common.load_site_config(self.root)['project_mode'], 'production')
        with self.environ(PROJECT_MODE=''):
            self.assertEqual(common.load_site_config(self.root)['project_mode'], 'starter')

    def test_the_environment_mode_ignores_case_and_surrounding_spaces(self):
        for value, expected in (('PRODUCTION', 'production'), ('production', 'production'),
                                ('\tProduction\n', 'production'), ('STARTER', 'starter'), (' Starter ', 'starter')):
            with self.subTest(value=value), self.environ(PROJECT_MODE=value):
                self.assertEqual(common.load_site_config(self.root)['project_mode'], expected)

    def test_an_invalid_environment_mode_is_rejected_and_named(self):
        with self.environ(PROJECT_MODE='demo'), self.assertRaises(common.BuildError) as ctx:
            common.load_site_config(self.root)
        self.assertIn('PROJECT_MODE environment variable', str(ctx.exception))
        self.assertIn("'demo'", str(ctx.exception))

    def test_production_from_the_environment_still_requires_a_real_https_url(self):
        with self.environ(PROJECT_MODE='production'), self.assertRaises(common.BuildError) as ctx:
            build.build(self.root, out_dir=self.root / 'dist', minify=True, no_validate=True)
        self.assertIn('https://', str(ctx.exception))
        self.assertFalse((self.root / 'dist').exists(), 'a refused configuration must not write output')
        with self.environ(PROJECT_MODE='production', SITE_URL='http://legible.example.test'), \
                self.assertRaises(common.BuildError):
            common.resolve_site_url(common.load_site_config(self.root))

    def test_site_url_and_project_mode_from_the_environment_publish_the_starter_unchanged(self):
        with self.environ(PROJECT_MODE='production', SITE_URL='https://legible.example.test'), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            ok = build.build(self.root, out_dir=self.root / 'dist', minify=True, no_validate=False)
            findings = check_site.prelaunch_findings(self.root, self.root / 'dist')
            report = readiness.create_readiness_report(self.root, out_dir=self.root / 'dist-ready', minify=True)
        self.assertTrue(ok)
        home = (self.root / 'dist/index.html').read_text(encoding='utf-8')
        self.assertIn('index, follow, max-snippet', home)
        self.assertIn('https://legible.example.test/', home)
        self.assertNotIn('legible.invalid', home)
        self.assertFalse(any('public domain is not configured' in item[1] or 'project_mode is still' in item[1]
                             for item in findings))
        self.assertNotEqual(report['status'], 'NOT READY')
        self.assertEqual(self.config()['project_mode'], 'starter', 'the override must not rewrite site.json')


if __name__ == '__main__':
    unittest.main()
