#!/usr/bin/env python3
"""Run tests, the unified readiness pipeline, then the local development server.

    python3 legible/run_all.py              # tests, one readiness build, then dev.py
    python3 legible/run_all.py --no-dev     # tests + release-gated readiness, without starting the server
    python3 legible/run_all.py --skip-tests # readiness + server, without running tests

The readiness build runs once and writes dist/. During local development, publication blockers do not
prevent the server from starting: --allow-not-ready permits non-strict REVIEW warnings, but never masks
technical FAIL results or warnings promoted to failures by strict mode. With --no-dev, the publication gate
remains strict for release preparation. The server then creates its separate .dev-dist/ output and rebuilds
it on source changes.

Honours SITE_URL, CSS_MINIFY and CHECK_STRICT. Needs no bash.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _env_enabled(name):
    """Match build.py --all: enabled unless the environment value is FALSE (case/space-insensitive)."""
    return os.environ.get(name, 'TRUE').strip().upper() != 'FALSE'


def readiness_command(allow_not_ready=False):
    """Return the one build-and-validation command shared with build.sh."""
    command = [sys.executable, str(REPO / 'legible' / 'check_site.py'), '--readiness']
    if allow_not_ready:
        command.append('--allow-not-ready')
    if _env_enabled('CSS_MINIFY'):
        command.append('--minify')
    if _env_enabled('CHECK_STRICT'):
        command.append('--strict')
    return command


def step(title, cmd):
    print(f'\n━━━ {title} ━━━', flush=True)
    code = subprocess.run(cmd, cwd=REPO).returncode
    if code != 0:
        print(f'\n✗ "{title}" failed (exit code {code}). Stopping here.', file=sys.stderr)
        sys.exit(code)
    print(f'✓ {title}', flush=True)


def main():
    ap = argparse.ArgumentParser(description='Tests, unified readiness build and local server, in that order.')
    ap.add_argument('--no-dev', action='store_true', help='do not start the local server at the end')
    ap.add_argument('--skip-tests', action='store_true', help='skip the tests')
    ap.add_argument('--port', type=int, default=3001, help='local server port (default: 3001)')
    args = ap.parse_args()

    if not args.skip_tests:
        step('1/3 Tests', [sys.executable, '-B', '-m', 'unittest', 'discover', 'tests'])

    step('2/3 Build + unified readiness (check_site.py --readiness)',
         readiness_command(allow_not_ready=not args.no_dev))

    if args.no_dev:
        print('\nDone. No server (--no-dev). The site is in dist/.')
        return
    print('\n━━━ 3/3 Local server (Ctrl+C to quit) ━━━', flush=True)
    try:
        sys.exit(subprocess.run([sys.executable, str(REPO / 'legible' / 'dev.py'), '--port', str(args.port)],
                                cwd=REPO).returncode)
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
