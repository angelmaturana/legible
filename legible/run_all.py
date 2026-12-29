#!/usr/bin/env python3
"""Run Legible tests, unified readiness checks, the site's own tests, then the local development server.

    python3 legible/run_all.py              # tests, readiness, then dev server
    python3 legible/run_all.py --no-dev     # tests + release-gated readiness
    python3 legible/run_all.py --skip-tests # readiness + server, without tests

Test progress remains visible in real time using unittest's standard dot
reporter. Successful test stdout is suppressed because it contains temporary
fixture-build reports, not the current project's build. The real source-build
report is printed by the readiness step, with its configured CSS minification.
On test failure, captured test stdout and diagnostics are preserved.

A site may keep tests of its own in tools/tests/ (test*.py, unittest). They run after
the readiness build, so they can read the dist/ it has just written.

The readiness build runs once and writes dist/. During local development,
publication blockers do not prevent the server from starting: --allow-not-ready
permits publication-only blockers, but never masks technical failures or
warnings promoted to failures by strict mode. The server creates its separate
.dev-dist/ output and rebuilds it on source changes.

Honours SITE_URL, CSS_MINIFY and CHECK_STRICT. Needs no bash.
"""
import argparse
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.dont_write_bytecode = True  # importing common must not leave legible/__pycache__/
from common import tolerant_console  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
SITE_TESTS = 'tools/tests'


def readiness_command(allow_not_ready=False):
    """Return the one build-and-validation command shared with build.sh."""
    command = [sys.executable, str(REPO / 'legible' / 'check_site.py'), '--readiness', '--env-defaults']
    if allow_not_ready:
        command.append('--allow-not-ready')
    return command


def _unittest_command(test_dir=None):
    """Build a standard unittest discovery command with visible progress dots.

    Do not use ``-q`` or ``-b``: the dot stream is useful live progress
    feedback. The parent streams unittest stderr while capturing test stdout.
    """
    if test_dir is None:
        # Preserve the project's established discovery root/module semantics.
        return [sys.executable, '-B', '-m', 'unittest', 'discover', 'tests']
    discovery_dir = Path(test_dir).resolve()
    return [sys.executable, '-B', '-m', 'unittest', 'discover',
            '-s', str(discovery_dir)]


def _parse_unittest_summary(stdout, stderr):
    """Parse the real summary emitted by unittest; return None if incomplete."""
    output = str(stdout or '') + '\n' + str(stderr or '')
    run_matches = list(re.finditer(r'Ran\s+(\d+)\s+tests?\s+in\s+([0-9.]+)s', output))
    status_matches = list(re.finditer(r'^\s*(OK|FAILED)(?:\s*\(([^)]*)\))?\s*$', output, re.MULTILINE))
    if not run_matches or not status_matches:
        return None
    # Use the final summary in case a test or child process printed summary-like text.
    run_match = run_matches[-1]
    status_match = status_matches[-1]

    counts = {}
    details = status_match.group(2) or ''
    for key, value in re.findall(r'([a-z][a-z ]*)\s*=\s*(\d+)', details):
        counts[key.strip().replace(' ', '_')] = int(value)

    total = int(run_match.group(1))
    skipped = counts.get('skipped', 0)
    failures = counts.get('failures', 0)
    errors = counts.get('errors', 0)
    expected_failures = counts.get('expected_failures', 0)
    unexpected_successes = counts.get('unexpected_successes', 0)
    passed = max(0, total - skipped - failures - errors - expected_failures - unexpected_successes)

    return {
        'total': total,
        'seconds': float(run_match.group(2)),
        'passed': passed,
        'failures': failures,
        'errors': errors,
        'skipped': skipped,
        'expected_failures': expected_failures,
        'unexpected_successes': unexpected_successes,
        'status': status_match.group(1),
    }


def _save_test_stdout(stdout):
    """Keep noisy fixture stdout available for diagnosis without polluting the terminal."""
    output = str(stdout or '')
    if not output:
        return None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8', newline='\n', prefix='legible-test-output-',
            suffix='.log', delete=False,
        ) as log_file:
            log_file.write(output)
            return Path(log_file.name)
    except OSError as exc:
        print(f'Warning: could not save captured test stdout: {exc}', file=sys.stderr)
        return None


def _report_saved_test_stdout(stdout):
    """Mention the diagnostic log; never replay fixture build reports into the main output."""
    log_path = _save_test_stdout(stdout)
    if log_path is not None:
        print(f'Captured test stdout saved to: {log_path}', file=sys.stderr)


def run_test_suite(test_dir=None):
    """Run unittest with live progress and isolate successful fixture output.

    Unittest writes its dots and final summary to stderr. That stream is copied
    to the user's terminal as it arrives, preserving live progress. Test stdout
    is captured because it may contain reports for temporary fixture projects;
    it is suppressed after a successful suite and replayed on failure. The
    actual project build report is emitted by the following readiness phase.
    A missing unittest summary is an orchestration error.
    """
    command = _unittest_command(test_dir)
    stderr_parts = []
    with subprocess.Popen(
        command,
        cwd=REPO,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors='replace',
        bufsize=1,
    ) as process:
        def forward_progress():
            while True:
                chunk = process.stderr.read(1)
                if not chunk:
                    break
                stderr_parts.append(chunk)
                sys.stderr.write(chunk)
                sys.stderr.flush()

        progress_thread = threading.Thread(
            target=forward_progress,
            name='legible-test-progress',
            daemon=True,
        )
        progress_thread.start()
        test_reports = process.stdout.read()
        return_code = process.wait()
        progress_thread.join()

    progress_output = ''.join(stderr_parts)
    summary = _parse_unittest_summary('', progress_output)

    # Python 3.10 and 3.11 call an empty run "OK"; later versions end with an error.
    if return_code in (0, 5) and re.search(r'^Ran 0 tests', progress_output, re.MULTILINE):
        print(f'\n✗ No tests were found in {test_dir or "tests"}. unittest runs the methods of unittest.TestCase classes, '
              'not loose test functions.', file=sys.stderr)
        return return_code or 5

    if summary is None:
        _report_saved_test_stdout(test_reports)
        print('\n✗ Could not read a complete unittest summary. Tests are not considered passed.',
              file=sys.stderr)
        return return_code or 2

    if return_code != 0 or summary['status'] != 'OK':
        _report_saved_test_stdout(test_reports)
        print(
            '\n✗ Tests failed: {total} run | {passed} passed | {failures} failed | '
            '{errors} errors | {skipped} skipped'.format(**summary),
            file=sys.stderr,
        )
        return return_code or 1

    return 0


def step(title, cmd):
    """Run a visible non-test phase and stop immediately on failure."""
    print(f'\n━━━ {title} ━━━', flush=True)
    code = subprocess.run(cmd, cwd=REPO).returncode
    if code != 0:
        print(f'\n✗ "{title}" failed (exit code {code}). Stopping here.', file=sys.stderr)
        raise SystemExit(code)
    print(f'✓ {title}', flush=True)


def run_tests_step(title, *folder):
    """Run the engine's tests, or the ones in `folder`, and stop on failure."""
    print(f'\n━━━ {title} ━━━', flush=True)
    code = run_test_suite(*folder)
    if code != 0:
        print(f'\n✗ {title} failed (exit code {code}). Stopping here.', file=sys.stderr)
        raise SystemExit(code)
    print(f'✓ {title}', flush=True)


def main():
    tolerant_console()
    ap = argparse.ArgumentParser(description='Tests, unified readiness build and local server, in that order.')
    ap.add_argument('--no-dev', action='store_true', help='do not start the local server at the end')
    ap.add_argument('--skip-tests', action='store_true', help='skip the tests')
    ap.add_argument('--port', type=int, default=3001, help='local server port (default: 3001)')
    args = ap.parse_args()

    site_tests = REPO / SITE_TESTS
    has_site_tests = not args.skip_tests and any(site_tests.glob('test*.py'))
    total_steps = (0 if args.skip_tests else 1) + 1 + (1 if has_site_tests else 0) + (0 if args.no_dev else 1)
    current_step = 0

    if args.skip_tests:
        print('\nTests skipped (--skip-tests).', flush=True)
    else:
        current_step += 1
        run_tests_step(f'{current_step}/{total_steps} Tests')

    current_step += 1
    step(f'{current_step}/{total_steps} Build + unified readiness (check_site.py --readiness)',
         readiness_command(allow_not_ready=not args.no_dev))

    if has_site_tests:
        current_step += 1
        run_tests_step(f'{current_step}/{total_steps} Tests of the site ({SITE_TESTS})', site_tests)

    if args.no_dev:
        print('\nDone. No server (--no-dev). The site is in dist/.', flush=True)
        return

    current_step += 1
    print(f'\n━━━ {current_step}/{total_steps} Local server (Ctrl+C to quit) ━━━', flush=True)
    try:
        code = subprocess.run(
            [sys.executable, str(REPO / 'legible' / 'dev.py'), '--port', str(args.port)],
            cwd=REPO,
        ).returncode
    except KeyboardInterrupt:
        print('\nServer interrupted by user.', file=sys.stderr, flush=True)
        raise SystemExit(130) from None
    raise SystemExit(code)


if __name__ == '__main__':
    main()
