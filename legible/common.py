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
__version__ = '2.5.0'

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
    """Read a UTF-8 file, with or without the invisible mark (BOM) some Windows programs write at the start.
    A file in another encoding still raises UnicodeDecodeError, but its message names the file and what to do."""
    try:
        return Path(path).read_text(encoding='utf-8-sig')
    except UnicodeDecodeError as exc:
        exc.reason += f'. {path} is not saved as UTF-8: open it and save it again with UTF-8 encoding'
        raise


def write_text(path, text):
    """Write UTF-8 with LF line endings on every platform."""
    Path(path).write_text(text, encoding='utf-8', newline='\n')


# Settings of site.json that no longer exist -> what replaces them. A site that still writes one fails with a
# clear message instead of silently losing the behaviour it expected.
REMOVED_SETTINGS = {
    'sitemap_base_order': 'the sitemap is now sorted by URL, with the home page first (the menu order only rules llms.txt)',
    'generated_content': 'the texts of the interface are now the `ui` object of site.json (its keys are the UI table of legible/build.py)',
}


def _read_site_json(root):
    path = Path(root) / 'src' / 'data' / 'site.json'
    try:
        config = json.loads(read_text(path)) if path.exists() else {}
    except (OSError, ValueError) as exc:
        raise BuildError(f'could not read src/data/site.json: {exc}') from exc
    if not isinstance(config, dict):
        raise BuildError('src/data/site.json must contain a JSON object')
    return config


def load_site_config(root):
    """Load `<root>/src/data/site.json`; a missing file is an empty configuration.

    A non-empty PROJECT_MODE environment variable replaces `project_mode`, so one repository can be built as a
    starter preview on one host and as a production site on another (set it together with SITE_URL)."""
    config = _read_site_json(root)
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


def hide_credentials(url):
    """The address without the user and password it may carry (`https://user:password@host`), to print it."""
    return re.sub(r'(//)[^/@\s]*@', r'\1***@', str(url))


def env_enabled(name, environ=None):
    """An on/off variable (CSS_MINIFY, CHECK_STRICT): on unless its value is FALSE, in any case."""
    return (os.environ if environ is None else environ).get(name, 'TRUE').strip().upper() != 'FALSE'


def resolve_site_url(config, override=None):
    """Public URL of the site, without a trailing slash.

    Precedence: `override` (a command-line option), the SITE_URL environment variable, `site_url` in
    site.json. An empty value counts as not set. Raises BuildError if the result is not an https URL.
    """
    url = (override or os.environ.get('SITE_URL') or config.get('site_url', '') or '').strip().rstrip('/')
    if not url and config.get('project_mode', 'production') == 'starter':
        return STARTER_PREVIEW_URL
    if not re.fullmatch(r'https://[^\s/]+(?::\d+)?(?:/[^\s]*)?', url):
        raise BuildError(f'SITE_URL must start with https:// (current value: {hide_credentials(url)!r}); check src/data/site.json', label='')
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


def _switch_setting(name, value, source):
    """Row of CSS_MINIFY or CHECK_STRICT, with a note when what the variable says is not what happened."""
    given = os.environ.get(name, '').strip()
    note = ''
    if source == 'environment' and given.upper() not in ('TRUE', 'FALSE'):
        note = 'the value of the variable is not TRUE or FALSE, so it counts as TRUE'
    elif source == 'default' and given:
        note = 'the variable is set, but this command does not read it; build.sh does'
    return {'name': name, 'value': 'TRUE' if value else 'FALSE', 'source': source, 'note': note,
            'status': 'WARN' if note else 'OK'}


def environment_settings(root, site_url_override=None, switches=None):
    """Every variable Legible reads, with the value in use, where it comes from and its status, for the reports.

    Only these names are read: the rest of the environment may hold secrets and is never listed. `switches`
    maps CSS_MINIFY and CHECK_STRICT to `(value, source)`, because a command-line option wins over both.
    Never raises: a value the build rejects is described here and explained by the error of the build.
    """
    try:
        config = _read_site_json(root)
    except BuildError:
        config = {}
    env_mode = os.environ.get('PROJECT_MODE', '').strip()
    mode = (env_mode or str(config.get('project_mode', 'production'))).strip().lower()
    mode_source = 'environment' if env_mode else 'site.json' if 'project_mode' in config else 'default'

    url, url_source = next(((str(value).strip(), source) for value, source in (
        (site_url_override, 'command line'), (os.environ.get('SITE_URL'), 'environment'),
        (config.get('site_url'), 'site.json')) if value), ('', 'default'))
    url_status = 'OK' if url.startswith('https://') or not url and mode == 'starter' else 'KO'
    if not url:
        url = STARTER_PREVIEW_URL if mode == 'starter' else '(not set)'
    elif url_status == 'KO':
        url = '(not an https:// address)'  # not echoed: it may be a secret pasted in the wrong variable

    settings = [
        {'name': 'SITE_URL', 'value': hide_credentials(url), 'source': url_source, 'note': '',
         'status': url_status},
        {'name': 'PROJECT_MODE', 'value': mode if mode in PROJECT_MODES else '(not starter or production)',
         'source': mode_source, 'note': '', 'status': 'OK' if mode in PROJECT_MODES else 'KO'},
    ]
    settings += [_switch_setting(name, *value) for name, value in (switches or {}).items()]
    for label, names, value in zip(('Git branch', 'Git commit'), (_BRANCH_ENV_VARS, _COMMIT_ENV_VARS),
                                   get_git_info(root), strict=True):
        name = next((name for name in names if os.environ.get(name, '').strip()), None)
        settings.append({'name': name or label, 'value': value,
                         'source': 'environment' if name else 'default' if value == 'unknown' else 'Git',
                         'note': '' if name else f'can also be set by {", ".join(names)}',
                         'status': '' if value == 'unknown' else 'OK'})
    return settings


def tolerant_console():
    """Print `?` for a character the console does not have (Latin-1, ASCII), instead of stopping half way."""
    if hasattr(sys.stdout, 'reconfigure') and 'utf' not in (sys.stdout.encoding or 'utf').lower():
        sys.stdout.reconfigure(errors='replace')


def fail(error):
    """Print an error the way every command does and return the exit code. Only a BuildError has a label."""
    label = getattr(error, 'label', '')
    print(f'✗ {label}: {error}' if label else f'✗ {error}', file=sys.stderr)
    return 1
