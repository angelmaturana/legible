#!/usr/bin/env python3
"""Phase 3: reusable example pages stay in source but are not published by default.

    python3 -B -m unittest tests.test_phase3_publication
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / 'legible'))
sys.path.insert(0, str(HERE))
import build  # noqa: E402
import check_site  # noqa: E402
import common  # noqa: E402
import fixtures  # noqa: E402
import readiness  # noqa: E402


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        fixtures.make_project(self.root, site={'nav': [{'label': 'Home', 'url': '/'}], 'legal_nav': []})

    def run_build(self, **kwargs):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            ok = build.build(self.root, no_validate=True, **kwargs)
        return ok, output.getvalue()

    def add_draft(self, body=''):
        fixtures.write(self.root, 'src/pages/draft/index.html', fixtures.page(
            'Draft reference page', body, publish='false'))

    def test_publish_false_keeps_source_but_omits_output_sitemap_and_llms(self):
        self.add_draft()
        fixtures.write(self.root, 'src/static/llms.txt', '# {{site_name}}\n\n{{llms_pages}}\n')
        ok, report = self.run_build()
        self.assertTrue(ok, report)
        self.assertTrue((self.root / 'src/pages/draft/index.html').is_file())
        self.assertFalse((self.root / 'dist/draft/index.html').exists())
        sitemap = (self.root / 'dist/sitemap.xml').read_text(encoding='utf-8')
        llms = (self.root / 'dist/llms.txt').read_text(encoding='utf-8')
        self.assertNotIn('/draft/', sitemap)
        self.assertNotIn('/draft/', llms)

    def test_publish_defaults_to_true_for_existing_projects(self):
        fixtures.write(self.root, 'src/pages/about/index.html', fixtures.page('About page'))
        ok, report = self.run_build()
        self.assertTrue(ok, report)
        self.assertTrue((self.root / 'dist/about/index.html').is_file())

    def test_invalid_publish_value_fails_before_output_is_cleared(self):
        self.add_draft()
        path = self.root / 'src/pages/draft/index.html'
        path.write_text(path.read_text(encoding='utf-8').replace('publish: false', 'publish: sometimes'),
                        encoding='utf-8')
        old = self.root / 'dist'
        old.mkdir()
        (old / 'keep.txt').write_text('keep', encoding='utf-8')
        with self.assertRaises(common.BuildError) as ctx:
            build.build(self.root, no_validate=True)
        self.assertIn('publish', str(ctx.exception))
        self.assertTrue((old / 'keep.txt').is_file())

    def test_home_and_404_cannot_be_excluded(self):
        for page, source in (('index.html', 'src/pages/index.html'), ('404.html', 'src/pages/404.html')):
            with self.subTest(page=page):
                path = self.root / source
                path.write_text(path.read_text(encoding='utf-8').replace('---\n', '---\npublish: false\n', 1),
                                encoding='utf-8')
                with self.assertRaises(common.BuildError) as ctx:
                    build.build(self.root, no_validate=True)
                self.assertIn('cannot be excluded', str(ctx.exception))
                # Restore fixture for the next case.
                path.write_text((fixtures.HOME if page == 'index.html' else fixtures.NOT_FOUND), encoding='utf-8')

    def test_published_html_link_to_excluded_page_fails_even_without_validator(self):
        self.add_draft()
        path = self.root / 'src/pages/index.html'
        path.write_text(path.read_text(encoding='utf-8').replace('</main>', '<a href="/draft/">Draft</a></main>'),
                        encoding='utf-8')
        ok, report = self.run_build()
        self.assertFalse(ok)
        self.assertIn('references excluded page /draft/', report)

    def test_page_relative_link_to_excluded_page_fails(self):
        self.add_draft()
        fixtures.write(self.root, 'src/pages/contact/index.html', fixtures.page(
            'Contact page', '<a href="../draft/">Draft reference</a>'))
        ok, report = self.run_build()
        self.assertFalse(ok)
        self.assertIn('references excluded page /draft/', report)

    def test_protocol_relative_link_to_excluded_page_fails(self):
        self.add_draft()
        path = self.root / 'src/pages/index.html'
        path.write_text(path.read_text(encoding='utf-8').replace(
            '</main>', '<a href="//fixture-site.dev/draft/">Draft</a></main>'), encoding='utf-8')
        ok, report = self.run_build()
        self.assertFalse(ok)
        self.assertIn('references excluded page /draft/', report)

    def test_index_html_alias_to_excluded_page_fails(self):
        self.add_draft()
        path = self.root / 'src/pages/index.html'
        path.write_text(path.read_text(encoding='utf-8').replace(
            '</main>', '<a href="/draft/index.html">Draft</a></main>'), encoding='utf-8')
        ok, report = self.run_build()
        self.assertFalse(ok)
        self.assertIn('references excluded page /draft/', report)

    def test_navigation_link_to_excluded_page_fails(self):
        self.add_draft()
        config_path = self.root / 'src/data/site.json'
        config = json.loads(config_path.read_text(encoding='utf-8'))
        config['nav'].append({'label': 'Draft', 'url': '/draft/'})
        config_path.write_text(json.dumps(config, indent=2) + '\n', encoding='utf-8')
        ok, report = self.run_build()
        self.assertFalse(ok)
        self.assertIn('references excluded page /draft/', report)

    def test_jsonld_breadcrumb_reference_to_excluded_page_fails(self):
        self.add_draft()
        body = ('<script type="application/ld+json">'
                '{"@context":"https://schema.org","@graph":[{"@type":"BreadcrumbList",'
                '"itemListElement":[{"@type":"ListItem","item":"{{site_url}}/draft/"}]}]}'
                '</script>')
        path = self.root / 'src/pages/index.html'
        path.write_text(path.read_text(encoding='utf-8').replace('</main>', body + '</main>'), encoding='utf-8')
        ok, report = self.run_build()
        self.assertFalse(ok)
        self.assertIn('references excluded page /draft/', report)

    def misspelt(self, line):
        """The front matter tasks of a page whose block has one more line."""
        fixtures.write(self.root, 'src/pages/new/index.html',
                       fixtures.page('New', '<p>Text.</p>').replace('---\n', f'---\n{line}\n', 1))
        self.assertTrue(self.run_build()[0])
        return [f for f in check_site.prelaunch_findings(self.root, self.root / 'dist')
                if f[1].startswith('unknown front matter key')]

    def test_a_misspelt_front_matter_key_is_a_conditional_task(self):
        for line, key in (('publsh: false', 'publish'), ('Publish: false', 'publish'), ('published: "false"', 'publish'),
                          ('robot: noindex', 'robots'), ('cannonical: none', 'canonical')):
            with self.subTest(line=line):
                found = self.misspelt(line)
                self.assertEqual(len(found), 1, found)
                self.assertEqual(found[0][0], 'src/pages/new/index.html')
                self.assertIn(f'write "{key}"', found[0][2])
                self.assertEqual('is public' in found[0][1], key == 'publish')
                self.assertEqual(check_site.prelaunch_severity(found[0]), 'conditional')

    def test_a_key_of_the_owner_is_not_a_misspelt_one(self):
        for line in ('author: Ana', 'published: 2026-01-01', 'publisher: Casa Lola', 'description_es: Texto',
                     'subtitle: More', 'robots: noindex', 'legal_page: legal-notice'):
            with self.subTest(line=line):
                self.assertEqual(self.misspelt(line), [])

    def test_a_phone_without_country_code_is_a_conditional_task(self):
        for site, named in (({'phone_e164': '612 345 678'}, 1), ({'whatsapp_e164': '612345678'}, 1),
                            ({'phone_e164': '0034 612 345 678', 'whatsapp_e164': '612345678'}, 2),
                            ({'phone_e164': '+34 612 345 678', 'whatsapp_e164': 'https://wa.me/message/ABC123'}, 0),
                            ({'phone_e164': '(+34) 612 345 678', 'whatsapp_e164': None}, 0), ({'phone_e164': ''}, 0)):
            with self.subTest(site=site):
                fixtures.make_project(self.root, site={'whatsapp_e164': '', **site})
                self.assertTrue(self.run_build()[0])
                found = [f for f in check_site.prelaunch_findings(self.root, self.root / 'dist')
                         if f[1].startswith('phone number without "+"')]
                self.assertEqual(sum(f[1].count('_e164"') for f in found), named)
                self.assertEqual([check_site.prelaunch_severity(f) for f in found], ['conditional'] * bool(named))
                self.assertEqual(len(readiness._prelaunch_groups(found)['commercial']), bool(named))

    def test_prelaunch_audit_marks_the_unpublished_example_as_optional(self):
        example = self.root / 'src/pages/example/index.html'
        fixtures.write(self.root, 'src/pages/example/index.html', fixtures.page(
            'Reusable example', '<!-- SAMPLE COPY: template -->', publish='false'))
        ok, report = self.run_build()
        self.assertTrue(ok, report)
        findings = check_site.prelaunch_findings(self.root, self.root / 'dist')
        self.assertTrue(any(item[0] == 'src/pages/example/index.html' and
                            'excluded from the built output' in item[1] for item in findings))
        self.assertTrue(example.is_file())


if __name__ == '__main__':
    unittest.main()
