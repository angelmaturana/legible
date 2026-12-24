"""legible: code shared by build.py and check_site.py (settings, errors, file I/O, git, report).

It imports nothing from the other modules, so neither of them needs a circular import.
Keep the syntax of this file old on purpose: that way a Python older than MIN_PYTHON reaches
the clear message below instead of a SyntaxError.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# The version of legible: the single source of the number. A release changes it here and in the heading of
# CHANGELOG.md in the same commit (a test checks that they agree); the Git tag is `v` + this value.
__version__ = '2.2.0'

# Reserved non-public origin used only while the real project has no deployment domain.
# The starter build also marks pages noindex; publication requires a real HTTPS URL and production mode.
STARTER_PREVIEW_URL = 'https://legible.invalid'
PROJECT_MODES = frozenset(('starter', 'production'))

# Single place that says which Python the project supports. Raising it (for example to 3.11 when 3.10
# stops being supported) means changing this tuple.
MIN_PYTHON = (3, 10)

if sys.version_info < MIN_PYTHON:
    sys.exit('Python %d.%d or newer is required (found %s).'
             % (MIN_PYTHON[0], MIN_PYTHON[1], '.'.join(str(n) for n in sys.version_info[:3])))


class BuildError(Exception):
    """A problem the user can fix (bad data, bad option). `main()` prints it and exits with code 1.

    `label` is the word shown after the cross: "BUILD FAILED" by default, "BUILD ABORTED" when the build
    refuses to start (an unsafe output folder), none ('') for a bad option or a bad SITE_URL.
    """

    def __init__(self, message, label='BUILD FAILED'):
        super().__init__(message)
        self.label = label


def read_text(path):
    return Path(path).read_text(encoding='utf-8')


def write_text(path, text):
    """Write UTF-8 with LF line endings on every platform."""
    Path(path).write_text(text, encoding='utf-8', newline='\n')


# Settings of site.json that no longer exist -> what replaces them. A site that still writes one fails with a
# clear message instead of silently losing the behaviour it expected.
REMOVED_SETTINGS = {
    'sitemap_base_order': 'the sitemap is now sorted by URL, with the home page first (the menu order only rules llms.txt)',
    'generated_content': 'the texts of the interface are now the `ui` object of site.json (its keys are the UI table of legible/build.py)',
}


def load_site_config(root):
    """Load `<root>/src/data/site.json`; a missing file is an empty configuration.

    A non-empty PROJECT_MODE environment variable replaces `project_mode`, so one repository can be built as a
    starter preview on one host and as a production site on another (set it together with SITE_URL)."""
    path = Path(root) / 'src' / 'data' / 'site.json'
    try:
        config = json.loads(read_text(path)) if path.exists() else {}
    except (OSError, ValueError) as exc:
        raise BuildError(f'could not read src/data/site.json: {exc}') from exc
    if not isinstance(config, dict):
        raise BuildError('src/data/site.json must contain a JSON object')
    for key, why in REMOVED_SETTINGS.items():
        if key in config:
            raise BuildError(f'src/data/site.json: "{key}" was removed: {why}. Delete it.')
    env_mode = os.environ.get('PROJECT_MODE', '').strip()
    source = 'the PROJECT_MODE environment variable' if env_mode else 'src/data/site.json: project_mode'
    mode = (env_mode or str(config.get('project_mode', 'production'))).strip().lower()
    if mode not in PROJECT_MODES:
        raise BuildError(f'{source} must be \"starter\" or \"production\" (current value: {mode!r})')
    config['project_mode'] = mode
    return config


def resolve_site_url(config, override=None):
    """Public URL of the site, without a trailing slash.

    Precedence: `override` (a command-line option), the SITE_URL environment variable, `site_url` in
    site.json. An empty value counts as not set. Raises BuildError if the result is not an https URL.
    """
    url = (override or os.environ.get('SITE_URL') or config.get('site_url', '') or '').strip().rstrip('/')
    if not url and config.get('project_mode', 'production') == 'starter':
        return STARTER_PREVIEW_URL
    if not re.fullmatch(r'https://[^\s/]+(?::\d+)?(?:/[^\s]*)?', url):
        raise BuildError(f'SITE_URL must start with https:// (current value: {url!r}); check src/data/site.json', label='')
    return url


# One srcset candidate: an address (it may hold commas, not end in one) and its optional width or density.
_SRCSET = re.compile(r'[\s,]*(\S*[^\s,])(?:,|\s[^,]*(?:,|\Z)|\Z)')


def srcset_urls(value):
    """The addresses of a `srcset` attribute, read as a browser does: a comma inside an address does not split it."""
    return _SRCSET.findall(value or '')


# CI hosts check the repo out in detached HEAD, so `git rev-parse --abbrev-ref HEAD` cannot name the branch;
# they expose it in the environment instead. First variable that is set wins (Render, Cloudflare Workers
# Builds, Cloudflare Pages).
_BRANCH_ENV_VARS = ('RENDER_GIT_BRANCH', 'WORKERS_CI_BRANCH', 'CF_PAGES_BRANCH')
_COMMIT_ENV_VARS = ('RENDER_GIT_COMMIT', 'WORKERS_CI_COMMIT_SHA', 'CF_PAGES_COMMIT_SHA')


def _first_env(names):
    """Value of the first environment variable in `names` that is set and not blank, else None."""
    for name in names:
        value = os.environ.get(name, '').strip()
        if value:
            return value
    return None


def get_git_commit_message(root):
    """Return the subject (first line) of HEAD's commit, or 'unknown' when Git is unavailable."""
    try:
        message = subprocess.check_output(['git', 'log', '-1', '--format=%s', 'HEAD'], cwd=root, text=True,
                                          stderr=subprocess.DEVNULL)
        # A commit subject is normally one line, but normalize whitespace before printing it in the report.
        message = re.sub(r'\s+', ' ', message).strip()
        return ''.join(char for char in message if char.isprintable()) or 'unknown'
    except Exception:
        return 'unknown'


def get_git_info(root):
    """(branch, commit) for the reports. Git is optional: any failure gives 'unknown'."""
    git_branch = _first_env(_BRANCH_ENV_VARS)
    git_commit = _first_env(_COMMIT_ENV_VARS)
    if not git_branch:
        try:
            git_branch = subprocess.check_output(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=root, text=True,
                                                 stderr=subprocess.DEVNULL).strip()
            if git_branch == 'HEAD':
                git_branch = None
        # Git metadata is optional; any Git failure must not abort the build.
        except Exception:
            pass
    if not git_branch:
        git_branch = 'unknown'
    if not git_commit:
        try:
            git_commit = subprocess.check_output(['git', 'rev-parse', '--short', 'HEAD'], cwd=root, text=True,
                                                 stderr=subprocess.DEVNULL).strip()
        # Git metadata is optional; fall back to 'unknown' on any Git failure.
        except Exception:
            git_commit = 'unknown'
    else:
        git_commit = git_commit[:7]
    return git_branch, git_commit


def report_lines(items, width):
    """Compatibility wrapper for the shared, Unicode-aware report formatter."""
    from reporting import report_lines as _report_lines
    return _report_lines(items, width)


def fail(error):
    """Print a BuildError the way every command does and return the exit code."""
    print(f'✗ {error.label}: {error}' if error.label else f'✗ {error}', file=sys.stderr)
    return 1
