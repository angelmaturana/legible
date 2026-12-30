"""Unified Phase 5 readiness report tests."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'legible'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixtures  # noqa: E402
import check_site  # noqa: E402
import readiness  # noqa: E402


class ReadinessFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        fixtures.make_clean_project(self.root)
        for slug in ('legal-notice', 'privacy-policy', 'cookie-policy'):
            fixtures.write(self.root, f'src/pages/{slug}/index.html', f'''---
 title: {slug}
 description: A legal page intentionally not applicable for this test site.
 publish: false
 legal_review: not-applicable
---
<p>Not applicable.</p>
'''.replace('\n ', '\n'))

    def report(self, **kwargs):
        return readiness.create_readiness_report(self.root, **kwargs)


class TestReadinessStates(ReadinessFixture):
    def test_text_readiness_report_has_two_columns_and_ends_with_the_result(self):
        report = self.report()
        rendered = readiness.format_readiness_report(report)
        lines = rendered.splitlines()
        self.assertIn('####', lines[0])  # the logo
        self.assertRegex(lines[-1], r'^\[OK\]    Status +PROJECT READY \(exit code 0\)$')
        rows = [line for line in lines[lines.index('LEGIBLE PROJECT READINESS'):] if line[:1] in (' ', '[')]
        for line in rows:  # status at column 0, label at column 8 and value at column 31
            self.assertIn(line[:8], ('[OK]    ', '[WARN]  ', '[KO]    ', ' ' * 8), line)
            self.assertEqual(line[30], ' ', line)
            self.assertTrue(line[8:9].strip() or not line[:31].strip(), line)
        marks = [line[1:5].strip('] ') for line in rows if line.startswith('[')]
        self.assertIn(f'{len(marks) - 2} OK, 0 WARN, 0 KO', rendered)  # all but the overall status and the result
        self.assertIn(report['limitations'][-1], '\n'.join(lines))  # a long text is not cut
        self.assertIn('LEGIBLE PROJECT READINESS', rendered)
        self.assertRegex(rendered, r'(?m)^\[OK\]    Overall status +READY$')

    def test_clean_project_can_reach_ready(self):
        report = self.report()
        self.assertEqual(report['status'], 'READY')
        self.assertEqual(report['build']['status'], 'PASS')
        self.assertEqual(report['validation']['status'], 'PASS')
        self.assertEqual(report['seo']['status'], 'PASS')
        self.assertEqual(report['accessibility']['status'], 'PASS')
        self.assertEqual(report['publication']['status'], 'READY')
        self.assertEqual(report['legal']['status'], 'PASS')
        self.assertEqual(report['publication']['counts']['blocking'], 0)

    def unreadable_css(self):
        path = self.root / 'src/css/site.css'
        path.write_text(path.read_text(encoding='utf-8')
                        + '\nmain p { color: #111827 }\n:focus-visible { outline: none }\n', encoding='utf-8')

    def test_a_colour_outside_root_and_a_removed_outline_are_tasks_that_never_fail(self):
        self.unreadable_css()
        report = self.report(strict=True, minify=True)
        self.assertEqual(report['status'], 'READY WITH REVIEW')
        self.assertEqual(readiness.readiness_exit_code(report), 0)
        self.assertEqual(report['accessibility']['status'], 'REVIEW')
        self.assertEqual(report['accessibility']['errors'], [])
        self.assertEqual(report['validation']['warnings'], [])
        self.assertEqual([item['severity'] for item in report['accessibility']['findings']], ['conditional'] * 2)
        self.assertEqual(report['content']['findings'], [])
        rendered = readiness.format_readiness_report(report)
        self.assertIn('ACCESSIBILITY TASKS (2)', rendered)
        self.assertIn('#111827 in main p { color }', rendered)
        self.assertIn(':focus-visible { outline: none }', rendered)

    def test_the_preview_shows_the_stylesheet_tasks_and_is_still_ready(self):
        self.unreadable_css()
        path = self.root / 'src/data/site.json'
        config = json.loads(path.read_text(encoding='utf-8'))
        config['project_mode'] = 'starter'
        path.write_text(json.dumps(config), encoding='utf-8')
        rendered = readiness.format_readiness_report(self.report())
        self.assertIn('ACCESSIBILITY TASKS (2)', rendered)
        self.assertIn('LEGIBLE PREVIEW READY', rendered)

    def workers_dev_report(self, wrangler, site_url):
        fixtures.write(self.root, 'wrangler.toml', wrangler)
        return self.report(strict=True, minify=True, site_url_override=site_url)

    def test_a_workers_dev_address_turned_off_is_a_warning_that_never_fails(self):
        report = self.workers_dev_report('name = "x"\nworkers_dev = false\n\n[assets]\ndirectory = "./dist"\n',
                                         'https://x.me.workers.dev')
        self.assertEqual(report['status'], 'READY WITH REVIEW')
        self.assertEqual(readiness.readiness_exit_code(report), 0)
        self.assertEqual([(item['file'], item['severity']) for item in report['identity']['findings']],
                         [('wrangler.toml', 'conditional')])
        rendered = readiness.format_readiness_report(report)
        self.assertRegex(rendered, r'(?m)^\[WARN\]  File +wrangler\.toml$')
        self.assertIn('x.me.workers.dev will not answer', ' '.join(rendered.split()))

    def test_workers_dev_is_not_mentioned_when_the_site_does_not_depend_on_it(self):
        for wrangler, site_url in (
                ('workers_dev = false\n', 'https://www.example-shop.com'),
                ('workers_dev = true\n', 'https://x.me.workers.dev'),
                ('# workers_dev = false\n', 'https://x.me.workers.dev'),
                ('name = "x"\n[env.test]\nworkers_dev = false\n', 'https://x.me.workers.dev')):
            with self.subTest(wrangler=wrangler, site_url=site_url):
                self.assertEqual(self.workers_dev_report(wrangler, site_url)['identity']['findings'], [])

    def test_one_page_with_the_three_legal_texts_is_one_review_task(self):
        for slug in ('legal-notice', 'privacy-policy', 'cookie-policy'):
            (self.root / f'src/pages/{slug}/index.html').unlink()
        fixtures.write(self.root, 'src/pages/legal/index.html', '''---
title: Legal
description: The legal notice, the privacy policy and the cookie policy of this site.
publish: false
legal_page: legal-notice, privacy-policy, cookie-policy
legal_review: pending
---
<p>Draft.</p>
''')
        findings = [f for f in self.report()['legal']['findings'] if f['file'].startswith('src/pages/')]
        self.assertEqual([f['file'] for f in findings], ['src/pages/legal/index.html'])
        self.assertIn('Legal notice, Privacy policy, Cookie policy: ', findings[0]['message'])

    def test_pending_legal_pages_result_in_ready_with_review_not_failure(self):
        path = self.root / 'src/pages/privacy-policy/index.html'
        path.write_text(path.read_text(encoding='utf-8').replace('legal_review: not-applicable', 'legal_review: pending'),
                        encoding='utf-8')
        report = self.report()
        self.assertEqual(report['status'], 'READY WITH REVIEW')
        self.assertEqual(report['legal']['status'], 'REVIEW')
        self.assertIn('privacy-policy', [item['slug'] for item in report['legal']['pages']])

    def test_published_sample_content_is_not_ready(self):
        page = self.root / 'src/pages/index.html'
        text = page.read_text(encoding='utf-8')
        page.write_text(text.replace('<main', '<!-- SAMPLE COPY -->\n<main', 1), encoding='utf-8')
        report = self.report()
        self.assertEqual(report['status'], 'NOT READY')
        self.assertEqual(report['publication']['status'], 'NOT READY')
        self.assertTrue(any(item['severity'] == 'blocking' for item in report['content']['findings']))

    def test_validator_warnings_are_review_by_default_and_block_in_strict_mode(self):
        warning = ('index.html', 'fixture validator warning')
        clean_result = {
            'errors': [], 'warnings': [warning], 'seo_errors': [], 'seo_warnings': [warning],
            'accessibility_errors': [], 'accessibility_review_notes': [],
        }
        with mock.patch.object(readiness.check_site, 'run_checks_detailed', return_value=clean_result):
            report = self.report()
        self.assertEqual(report['status'], 'READY WITH REVIEW')
        self.assertEqual(report['validation']['status'], 'REVIEW')

        with mock.patch.object(readiness.check_site, 'run_checks_detailed', return_value=clean_result):
            strict_report = self.report(strict=True)
        self.assertEqual(strict_report['status'], 'NOT READY')
        self.assertEqual(strict_report['validation']['status'], 'FAIL')

    def test_build_failure_skips_generated_output_checks_but_keeps_legal_inventory(self):
        with mock.patch.object(readiness.build_engine, 'build', return_value=False):
            report = self.report()
        self.assertEqual(report['status'], 'NOT READY')
        self.assertEqual(report['build']['status'], 'FAIL')
        self.assertEqual(report['validation']['status'], 'NOT RUN')
        self.assertEqual(report['legal']['status'], 'PASS')

    def test_readiness_build_warnings_are_structured_findings(self):
        report = self.report()
        self.assertEqual(report['build']['status'], 'PASS')
        self.assertEqual(report['build']['warnings'], [])
        self.assertIsInstance(report['build']['warnings'], list)

    def test_readiness_propagates_structured_build_warnings(self):
        original = readiness.build_engine.build

        def build_with_structured_warning(*args, **kwargs):
            result = original(*args, **kwargs)
            kwargs['diagnostics'].warnings.append(('src/static/example.png', 'structured warning'))
            return result

        with mock.patch.object(readiness.build_engine, 'build', side_effect=build_with_structured_warning):
            report = self.report()
        self.assertIn('src/static/example.png: structured warning', report['build']['warnings'])

    def test_readiness_runs_the_source_build_once(self):
        original = readiness.build_engine.build
        with mock.patch.object(readiness.build_engine, 'build', wraps=original) as builder:
            self.report()
        builder.assert_called_once()

    def test_generated_validator_is_called_once(self):
        original = readiness.check_site.run_checks_detailed
        with mock.patch.object(readiness.check_site, 'run_checks_detailed', wraps=original) as validator:
            self.report()
        validator.assert_called_once()

    def test_allow_not_ready_only_tolerates_publication_blockers(self):
        page = self.root / 'src/pages/index.html'
        text = page.read_text(encoding='utf-8')
        page.write_text(text.replace('<main', '<!-- SAMPLE COPY -->\n<main', 1), encoding='utf-8')
        report = self.report()
        self.assertEqual(report['status'], 'NOT READY')
        self.assertEqual(readiness.readiness_exit_code(report), 1)
        self.assertEqual(readiness.readiness_exit_code(report, allow_not_ready=True), 0)

        report['validation']['status'] = 'FAIL'
        self.assertEqual(readiness.readiness_exit_code(report, allow_not_ready=True), 1)

    def test_allow_not_ready_does_not_mask_strict_warnings(self):
        report = self.report()
        report['status'] = 'NOT READY'
        report['strict'] = True
        report['build']['warnings'] = ['sample build warning']
        self.assertEqual(readiness.readiness_exit_code(report, allow_not_ready=True), 1)

    def test_allow_not_ready_tolerates_non_strict_review_warnings_for_local_dev(self):
        report = self.report()
        report['status'] = 'NOT READY'  # publication blockers still exist
        report['strict'] = False
        report['validation']['status'] = 'REVIEW'
        report['seo']['status'] = 'REVIEW'
        report['validation']['warnings'] = [{'file': 'index.html', 'message': 'non-strict warning'}]
        report['seo']['warnings'] = list(report['validation']['warnings'])
        self.assertEqual(readiness.readiness_exit_code(report, allow_not_ready=True), 0)

    def test_optional_source_resources_are_listed_without_changing_ready_state(self):
        fixtures.write(self.root, 'src/pages/example/index.html', '''---
title: Example
description: Reusable page example for tests.
publish: false
---
<!-- SAMPLE COPY --><main>Reusable example.</main>
''')
        report = self.report()
        self.assertEqual(report['status'], 'READY')
        self.assertTrue(any('example' in item['file'] for item in report['optional']))
        self.assertIn('OPTIONAL SOURCE-ONLY RESOURCES', readiness.format_readiness_report(report))


class TestReadinessValidatorCompatibility(ReadinessFixture):
    def test_legacy_run_checks_tuple_api_is_preserved(self):
        from build import build
        self.assertTrue(build(self.root, no_validate=True))
        errors, warnings = check_site.run_checks(self.root / 'dist', 'https://fixture-site.dev')
        detail = check_site.run_checks_detailed(self.root / 'dist', 'https://fixture-site.dev')
        self.assertEqual((errors, warnings), (detail['errors'], detail['warnings']))
        self.assertEqual(detail['accessibility_errors'], [])


    def test_cli_json_mode_outputs_one_machine_readable_report(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.object(check_site, 'REPO', self.root):
            code = check_site.main(['--readiness', '--format', 'json', '--dir', str(self.root / 'dist')])
        self.assertEqual(code, 0)
        parsed = json.loads(output.getvalue())
        self.assertEqual(parsed['status'], 'READY')
        self.assertEqual(parsed['build']['status'], 'PASS')

    def test_show_build_report_prints_the_actual_build_before_readiness(self):
        report = self.report()
        report['_build_report_output'] = 'ACTUAL SOURCE BUILD REPORT\n'
        output = io.StringIO()
        with mock.patch.object(check_site, 'REPO', self.root), \
                mock.patch.object(readiness, 'create_readiness_report', return_value=report), \
                contextlib.redirect_stdout(output):
            code = check_site.main(['--readiness', '--show-build-report'])
        rendered = output.getvalue()
        self.assertEqual(code, 0)
        self.assertLess(rendered.index('ACTUAL SOURCE BUILD REPORT'),
                        rendered.index('LEGIBLE PROJECT READINESS'))

    def test_json_readiness_omits_internal_captured_build_terminal_output(self):
        report = self.report()
        report['_build_report_output'] = 'MUST_NOT_APPEAR_IN_JSON'
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            readiness.print_readiness_report(report, output_format='json')
        self.assertNotIn('MUST_NOT_APPEAR_IN_JSON', output.getvalue())
        parsed = json.loads(output.getvalue())
        self.assertNotIn('_build_report_output', parsed)

    def test_allow_not_ready_cli_returns_zero_for_publication_blockers(self):
        page = self.root / 'src/pages/index.html'
        text = page.read_text(encoding='utf-8')
        page.write_text(text.replace('<main', '<!-- SAMPLE COPY -->\n<main', 1), encoding='utf-8')
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.object(check_site, 'REPO', self.root):
            code = check_site.main(['--readiness', '--allow-not-ready'])
        self.assertEqual(code, 0)
        self.assertRegex(output.getvalue(), r'(?m)^\[KO\]    Overall status +NOT READY$')
        self.assertIn('Local development', output.getvalue())
        self.assertIn('(exit code 0)', output.getvalue())
        # The default --dir follows the patched project, never the repository's own dist/.
        self.assertTrue((self.root / 'dist' / 'index.html').is_file())

    def test_cli_passes_explicit_no_minify_to_the_single_readiness_build(self):
        report = self.report()
        with mock.patch.object(check_site, 'REPO', self.root), \
                mock.patch.object(readiness, 'create_readiness_report', return_value=report) as create, \
                contextlib.redirect_stdout(io.StringIO()):
            code = check_site.main(['--readiness', '--no-minify'])
        self.assertEqual(code, 0)
        self.assertIs(create.call_args.kwargs['minify'], False)

    def test_no_minify_and_show_build_report_are_only_available_with_readiness(self):
        for args in (['--no-minify'], ['--show-build-report']):
            output = io.StringIO()
            with contextlib.redirect_stderr(output):
                code = check_site.main(args)
            self.assertEqual(code, 1)
            self.assertIn('only available together with --readiness', output.getvalue())

    def test_readiness_rejects_conflicting_report_modes(self):
        output = io.StringIO()
        with contextlib.redirect_stderr(output):
            code = check_site.main(['--readiness', '--prelaunch'])
        self.assertEqual(code, 1)
        self.assertIn('cannot be combined', output.getvalue())

    def test_prelaunch_severity_is_a_public_api_with_private_compatibility_alias(self):
        finding = ('src/data/site.json', '"site_url" still contains an example value', 'configure site_url')
        self.assertEqual(check_site.prelaunch_severity(finding), 'blocking')
        self.assertEqual(check_site._prelaunch_severity(finding), 'blocking')

    def test_readiness_json_is_machine_readable(self):
        report = self.report()
        encoded = json.dumps(report)
        decoded = json.loads(encoded)
        self.assertEqual(decoded['schema_version'], 1)
        self.assertEqual(set(decoded['build']['sizes']['HTML']), {'before', 'after'})
        self.assertEqual(decoded['environment'][0]['name'], 'SITE_URL')
        self.assertEqual(decoded['status'], 'READY')
        self.assertIn('legal', decoded)

    def test_accessibility_errors_are_separated_from_seo_errors(self):
        out = self.root / 'dist'
        from build import build
        self.assertTrue(build(self.root, no_validate=True))
        css = out / 'css/site.css'
        css.write_text('body { color: #777; background: #777; }\n', encoding='utf-8')
        detail = check_site.run_checks_detailed(out, 'https://fixture-site.dev')
        self.assertTrue(detail['accessibility_errors'])
        self.assertFalse(any(item[0] == 'css/site.css' for item in detail['seo_errors']))


class TestReportSizesAndEnvironment(ReadinessFixture):
    HOST = ('RENDER_GIT_BRANCH', 'WORKERS_CI_BRANCH', 'CF_PAGES_BRANCH',
            'RENDER_GIT_COMMIT', 'WORKERS_CI_COMMIT_SHA', 'CF_PAGES_COMMIT_SHA')

    def environ(self, **values):
        names = ('SITE_URL', 'PROJECT_MODE', 'CSS_MINIFY', 'CHECK_STRICT', *self.HOST)
        base = {key: value for key, value in os.environ.items() if key not in names}
        return mock.patch.dict(os.environ, {**base, **values}, clear=True)

    def cli(self, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.object(check_site, 'REPO', self.root):
            check_site.main(['--readiness', '--format', 'json', *args])
        return json.loads(output.getvalue())

    def settings(self, *args):
        return {item['name']: item for item in self.cli(*args)['environment']}

    def test_the_text_shows_what_minifying_saved(self):
        report = self.report(minify=True)
        size = report['build']['sizes']['CSS']
        self.assertLess(size['after'], size['before'])
        rendered = readiness.format_readiness_report(report)
        self.assertRegex(rendered, rf"(?m)^        CSS +\[#+\.+\] +{size['before']:,} +{size['after']:,} +"
                                   rf"{size['before'] - size['after']:,} ")
        self.assertNotIn('were not minified', rendered)
        self.assertIn('were not minified', readiness.format_readiness_report(self.report()))

    def test_a_failed_build_has_no_sizes(self):
        with mock.patch.object(readiness.build_engine, 'build', side_effect=readiness.BuildError('broken')):
            rendered = readiness.format_readiness_report(self.report())
        self.assertNotIn('OPTIMISED CONTENT SIZE', rendered)
        self.assertIn('ENVIRONMENT VARIABLES', rendered)
        self.assertRegex(rendered, r'(?m)^\[KO\]    Finding +broken')
        self.assertRegex(rendered, r'(?m)^\[KO\]    Build +FAIL$')
        self.assertRegex(rendered, r'(?m)^        Validation +NOT RUN$')

    def test_without_variables_every_value_says_its_default_or_file(self):
        with self.environ():
            found = self.settings('--env-defaults')
        self.assertEqual({name: item['source'] for name, item in found.items() if not name.startswith('Git ')},
                         {'SITE_URL': 'site.json', 'PROJECT_MODE': 'default',
                          'CSS_MINIFY': 'default', 'CHECK_STRICT': 'default'})
        self.assertEqual((found['CSS_MINIFY']['value'], found['CHECK_STRICT']['value']), ('TRUE', 'TRUE'))
        self.assertIn('WORKERS_CI_BRANCH', found['Git branch']['note'])

    def test_values_read_from_the_environment_say_so(self):
        with self.environ(SITE_URL='https://env.dev', PROJECT_MODE='Production', CSS_MINIFY='false',
                          CHECK_STRICT='TRUE', WORKERS_CI_BRANCH='main', WORKERS_CI_COMMIT_SHA='0123456789'):
            found = self.settings('--env-defaults')
        self.assertEqual({name: (item['value'], item['source']) for name, item in found.items()}, {
            'SITE_URL': ('https://env.dev', 'environment'), 'PROJECT_MODE': ('production', 'environment'),
            'CSS_MINIFY': ('FALSE', 'environment'), 'CHECK_STRICT': ('TRUE', 'environment'),
            'WORKERS_CI_BRANCH': ('main', 'environment'), 'WORKERS_CI_COMMIT_SHA': ('0123456', 'environment')})
        self.assertFalse(any(item['note'] for item in found.values()))

    def test_an_option_of_the_command_line_wins_over_the_variable(self):
        with self.environ(SITE_URL='https://env.dev', CSS_MINIFY='TRUE', CHECK_STRICT='FALSE'):
            found = self.settings('--env-defaults', '--no-minify', '--strict', '--site-url', 'https://option.dev')
        for name, value in (('SITE_URL', 'https://option.dev'), ('CSS_MINIFY', 'FALSE'), ('CHECK_STRICT', 'TRUE')):
            self.assertEqual((found[name]['value'], found[name]['source']), (value, 'command line'))

    def test_a_value_that_is_not_true_or_false_is_noted_without_printing_it(self):
        with self.environ(CSS_MINIFY='no'):
            row = self.settings('--env-defaults')['CSS_MINIFY']
        self.assertEqual((row['value'], row['source']), ('TRUE', 'environment'))
        self.assertEqual(row['status'], 'WARN')
        self.assertIn('not TRUE or FALSE', row['note'])

    def test_a_variable_the_command_does_not_read_is_noted(self):
        with self.environ(CSS_MINIFY='TRUE'):
            row = self.settings()['CSS_MINIFY']
        self.assertEqual((row['value'], row['source']), ('FALSE', 'default'))
        self.assertIn('does not read it', row['note'])

    def test_secrets_never_reach_the_report(self):
        with self.environ(SITE_URL='https://user:hunter2@env.dev', MY_API_TOKEN='tok-123'):
            rendered = readiness.format_readiness_report(self.report())
        self.assertIn('https://***@env.dev', rendered)
        for secret in ('hunter2', 'MY_API_TOKEN', 'tok-123'):
            self.assertNotIn(secret, rendered)
        with self.environ(SITE_URL='sk-secret', PROJECT_MODE='pw-secret'):
            settings = readiness.environment_settings(self.root)
        self.assertNotIn('secret', json.dumps(settings))
        self.assertEqual([item['status'] for item in settings[:2]], ['KO', 'KO'])

    def test_a_build_warning_is_ko_only_in_strict_mode(self):
        report = self.report()
        report['build']['warnings'] = ['a.png: skipped']
        for strict, mark in ((False, 'WARN'), (True, 'KO')):
            report['strict'] = strict
            rendered = readiness.format_readiness_report(report)
            self.assertRegex(rendered, rf'(?m)^\[{mark}\] +Build +PASS, 1 warning\(s\)$')
            self.assertRegex(rendered, rf'(?m)^\[{mark}\] +Finding +a\.png: skipped$')


if __name__ == '__main__':
    unittest.main()
