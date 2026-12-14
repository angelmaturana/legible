#!/usr/bin/env python3
"""Regression tests for visible progress and separated run_all reports."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'legible'))

import run_all  # noqa: E402


class TestUnittestSummaryParsing(unittest.TestCase):
    def test_parses_success_with_skips(self):
        summary = run_all._parse_unittest_summary(
            '', 'Ran 920 tests in 233.702s\n\nOK (skipped=1)\n')
        self.assertEqual(summary, {
            'total': 920,
            'seconds': 233.702,
            'passed': 919,
            'failures': 0,
            'errors': 0,
            'skipped': 1,
            'expected_failures': 0,
            'unexpected_successes': 0,
            'status': 'OK',
        })

    def test_parses_failures_and_errors(self):
        summary = run_all._parse_unittest_summary(
            '', 'Ran 10 tests in 1.25s\n\nFAILED (failures=2, errors=1, skipped=1)\n')
        self.assertEqual(summary['passed'], 6)
        self.assertEqual(summary['failures'], 2)
        self.assertEqual(summary['errors'], 1)
        self.assertEqual(summary['skipped'], 1)
        self.assertEqual(summary['status'], 'FAILED')

    def test_uses_final_summary_when_test_output_looks_like_a_summary(self):
        summary = run_all._parse_unittest_summary(
            'Ran 1 test in 0.01s\nOK\n',
            'Ran 3 tests in 0.25s\nFAILED (failures=1)\n')
        self.assertEqual(summary['total'], 3)
        self.assertEqual(summary['status'], 'FAILED')
        self.assertEqual(summary['failures'], 1)

    def test_incomplete_output_is_not_accepted_as_a_test_success(self):
        self.assertIsNone(run_all._parse_unittest_summary('', 'OK\n'))


class TestRunTestSuiteOutputCapture(unittest.TestCase):
    def _make_suite(self, root, source):
        suite_dir = Path(root) / 'suite'
        suite_dir.mkdir()
        (suite_dir / 'test_output.py').write_text(source, encoding='utf-8')
        return suite_dir

    def test_progress_is_visible_and_successful_fixture_reports_stay_hidden(self):
        source = '''\
import subprocess
import sys
import unittest
class OutputTest(unittest.TestCase):
    def test_output_is_separate_from_progress(self):
        print("╔════════ FIXTURE_REPORT_BEGIN ════════╗")
        print("║ TEMPORARY FIXTURE BUILD REPORT      ║")
        print("╚════════ FIXTURE_REPORT_END ═════════╝")
        print("PARENT_STDERR_IS_VISIBLE", file=sys.stderr)
        subprocess.run([sys.executable, "-c", "import sys; print('CHILD_STDOUT_IS_HIDDEN'); print('CHILD_STDERR_IS_VISIBLE', file=sys.stderr)"])
'''
        with tempfile.TemporaryDirectory() as root:
            suite_dir = self._make_suite(root, source)
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = run_all.run_test_suite(suite_dir)

        self.assertEqual(code, 0, stderr.getvalue())
        progress = stderr.getvalue()
        self.assertIn('Ran 1 test', progress)
        self.assertIn('OK', progress)
        self.assertIn('.', progress)  # standard unittest progress dot remains visible
        for marker in ('PARENT_STDERR_IS_VISIBLE', 'CHILD_STDERR_IS_VISIBLE'):
            self.assertIn(marker, progress)
        self.assertEqual(stdout.getvalue(), '')

    def test_unittest_command_keeps_default_progress_verbosity(self):
        command = run_all._unittest_command()
        self.assertNotIn('-q', command)
        self.assertNotIn('-b', command)

    def test_readiness_command_shows_real_build_report_and_keeps_minification(self):
        with mock.patch.dict(run_all.os.environ, {}, clear=True):
            command = run_all.readiness_command()
        self.assertNotIn('--show-build-report', command)
        self.assertIn('--minify', command)
        self.assertIn('--strict', command)

    def test_failed_test_keeps_stdout_in_a_log_and_stderr_diagnostics_visible(self):
        source = '''\
import subprocess
import sys
import unittest
class OutputTest(unittest.TestCase):
    def test_failure_keeps_diagnostics(self):
        print("PARENT_FAILURE_STDOUT")
        print("PARENT_FAILURE_STDERR", file=sys.stderr)
        subprocess.run([sys.executable, "-c", "import sys; print('CHILD_FAILURE_STDOUT'); print('CHILD_FAILURE_STDERR', file=sys.stderr)"])
        self.fail("EXPECTED_DIAGNOSTIC_FAILURE")
'''
        with tempfile.TemporaryDirectory() as root:
            suite_dir = self._make_suite(root, source)
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = run_all.run_test_suite(suite_dir)

        self.assertNotEqual(code, 0)
        terminal_output = stdout.getvalue()
        diagnostics = stderr.getvalue()
        self.assertEqual(terminal_output, '')
        saved_line = next(line for line in diagnostics.splitlines()
                          if line.startswith('Captured test stdout saved to: '))
        saved_path = Path(saved_line.split(': ', 1)[1])
        try:
            saved_output = saved_path.read_text(encoding='utf-8')
            self.assertIn('PARENT_FAILURE_STDOUT', saved_output)
            self.assertIn('CHILD_FAILURE_STDOUT', saved_output)
        finally:
            saved_path.unlink(missing_ok=True)
        for marker in ('PARENT_FAILURE_STDERR', 'CHILD_FAILURE_STDERR',
                       'EXPECTED_DIAGNOSTIC_FAILURE', 'FAILED (failures=1)'):
            self.assertIn(marker, diagnostics)


class TestRunAllStages(unittest.TestCase):
    def test_skip_tests_does_not_invoke_unittest(self):
        calls = []
        done = mock.Mock(returncode=0)
        stdout = io.StringIO()
        with mock.patch.object(run_all.subprocess, 'run',
                               side_effect=lambda cmd, **kwargs: calls.append(cmd) or done), \
                mock.patch.object(sys, 'argv', ['run_all.py', '--skip-tests', '--no-dev']), \
                contextlib.redirect_stdout(stdout):
            run_all.main()

        self.assertEqual(calls, [run_all.readiness_command(allow_not_ready=False)])
        self.assertIn('Tests skipped', stdout.getvalue())
        self.assertIn('1/1 Build + unified readiness', stdout.getvalue())

    def test_no_dev_uses_tests_then_readiness_stages(self):
        calls = []
        done = mock.Mock(returncode=0)
        stdout = io.StringIO()
        call_options = []
        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            call_options.append(kwargs)
            return done

        with mock.patch.object(run_all, 'run_test_suite', return_value=0) as tests, \
                mock.patch.object(run_all.subprocess, 'run', side_effect=fake_run), \
                mock.patch.object(sys, 'argv', ['run_all.py', '--no-dev']), \
                contextlib.redirect_stdout(stdout):
            run_all.main()

        tests.assert_called_once_with()
        self.assertEqual(calls, [run_all.readiness_command(allow_not_ready=False)])
        self.assertNotIn('--show-build-report', calls[0])
        self.assertEqual(call_options[0]['env']['LEGIBLE_SHOW_BUILD_REPORT'], '1')
        self.assertIn('1/2 Tests', stdout.getvalue())
        self.assertIn('✓ 1/2 Tests', stdout.getvalue())
        self.assertIn('2/2 Build + unified readiness', stdout.getvalue())

    def test_failed_tests_stop_before_readiness(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(run_all, 'run_test_suite', return_value=1), \
                mock.patch.object(run_all.subprocess, 'run') as command, \
                mock.patch.object(sys, 'argv', ['run_all.py', '--no-dev']), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised:
                run_all.main()

        self.assertEqual(raised.exception.code, 1)
        command.assert_not_called()
        self.assertIn('Stopping before build/readiness', stderr.getvalue())

    def test_server_keyboard_interrupt_returns_130(self):
        done = mock.Mock(returncode=0)
        calls = []

        def run_command(cmd, **kwargs):
            calls.append(cmd)
            if len(calls) == 1:
                return done
            raise KeyboardInterrupt

        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(run_all.subprocess, 'run', side_effect=run_command), \
                mock.patch.object(sys, 'argv', ['run_all.py', '--skip-tests']), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised:
                run_all.main()

        self.assertEqual(raised.exception.code, 130)
        self.assertIn('Server interrupted by user', stderr.getvalue())
        self.assertEqual(len(calls), 2)


if __name__ == '__main__':
    unittest.main()
