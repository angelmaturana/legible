"""Unified Phase 5 readiness report tests."""
import contextlib
import io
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
from reporting import Box, display_width  # noqa: E402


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
    def test_text_readiness_report_uses_the_shared_box_and_wraps_every_line(self):
        report = self.report()
        rendered = readiness.format_readiness_report(report)
        box = Box()
        lines = rendered.splitlines()
        self.assertTrue(lines[0].startswith('╔'))
        self.assertTrue(lines[-1].startswith('╚'))
        self.assertTrue(all(display_width(line) == box.W + 2 for line in lines), rendered)
        self.assertIn('LEGIBLE PROJECT READINESS', rendered)
        self.assertIn('Overall status: READY', rendered)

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
        import json
        parsed = json.loads(output.getvalue())
        self.assertEqual(parsed['status'], 'READY')
        self.assertEqual(parsed['build']['status'], 'PASS')

    def test_show_build_report_prints_the_actual_build_before_readiness(self):
        report = self.report()
        report['_build_report_output'] = '╔════ ACTUAL SOURCE BUILD REPORT ════╗\n'
        output = io.StringIO()
        with mock.patch.object(check_site, 'REPO', self.root), \
                mock.patch.object(readiness, 'create_readiness_report', return_value=report), \
                contextlib.redirect_stdout(output):
            code = check_site.main(['--readiness', '--show-build-report'])
        rendered = output.getvalue()
        self.assertEqual(code, 0)
        self.assertLess(rendered.index('ACTUAL SOURCE BUILD REPORT'),
                        rendered.index('LEGIBLE PROJECT READINESS'))

    def test_run_all_environment_switch_prints_build_report_without_changing_cli_args(self):
        report = self.report()
        report['_build_report_output'] = '╔════ ACTUAL SOURCE BUILD REPORT ════╗\n'
        output = io.StringIO()
        with mock.patch.object(check_site, 'REPO', self.root), \
                mock.patch.object(readiness, 'create_readiness_report', return_value=report), \
                mock.patch.dict(check_site.os.environ, {'LEGIBLE_SHOW_BUILD_REPORT': '1'}, clear=False), \
                contextlib.redirect_stdout(output):
            code = check_site.main(['--readiness'])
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
        import json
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
        self.assertIn('Overall status: NOT READY', output.getvalue())
        self.assertIn('LOCAL DEVELOPMENT NOTE', output.getvalue())
        self.assertIn('Exit code: 0', output.getvalue())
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
        import json
        report = self.report()
        encoded = json.dumps(report)
        decoded = json.loads(encoded)
        self.assertEqual(decoded['schema_version'], 1)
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


if __name__ == '__main__':
    unittest.main()
