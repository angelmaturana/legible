#!/usr/bin/env bash
# Build once and produce the unified readiness report; tests/server belong to run_all.py.
set -euo pipefail
cd "$(dirname "$0")/.."

show_help() {
    cat <<'EOF'
Usage: bash legible/build.sh [options]

Build the source once and run the unified readiness report. This command does not run tests
or start the development server. A NOT READY project returns a non-zero exit code.

Options:
  --out DIR             Legacy alias for --dir DIR
  --dir DIR             Generated output directory (default: dist/)
  --minify true|false   Enable or disable HTML and CSS minification
  --no-minify           Disable HTML and CSS minification
  --strict              Treat build/validator warnings as failures
  --site-url URL        Override the public HTTPS site URL
  --format text|json    Choose the readiness report format
  -h, --help            Show this help and exit

The wrapper rejects --no-validate and --allow-not-ready: readiness always validates, and
publication blockers must not be bypassed in this deployment-oriented command.

Environment defaults:
  CSS_MINIFY=FALSE      Disable HTML and CSS minification (default: enabled)
  CHECK_STRICT=FALSE    Disable strict warning promotion (default: enabled)
  SITE_URL              Override site_url from src/data/site.json
  PROJECT_MODE          Override project_mode (starter or production) from src/data/site.json
EOF
}

# --env-defaults: check_site.py reads CSS_MINIFY and CHECK_STRICT itself, so the report can say where each value
# comes from. Only the options written on this command line are forwarded.
args=(--readiness --env-defaults)
while (($#)); do
    case "$1" in
        --out)
            if (($# < 2)); then echo "build.sh: --out requires a directory" >&2; exit 2; fi
            args+=(--dir "$2"); shift 2 ;;
        --minify)
            if (($# < 2)); then echo "build.sh: --minify requires true or false" >&2; exit 2; fi
            case "$2" in
                true|TRUE|True) args+=(--minify) ;;
                false|FALSE|False) args+=(--no-minify) ;;
                *) echo "build.sh: --minify accepts true or false (got: $2)" >&2; exit 2 ;;
            esac
            shift 2 ;;
        --no-minify)
            args+=(--no-minify); shift ;;
        --no-validate)
            echo "build.sh: --no-validate is not supported; readiness always validates the generated site" >&2
            exit 2 ;;
        --allow-not-ready)
            echo "build.sh: --allow-not-ready is reserved for local development; build.sh blocks NOT READY projects" >&2
            exit 2 ;;
        --dir|--site-url|--format)
            if (($# < 2)); then echo "build.sh: $1 requires a value" >&2; exit 2; fi
            args+=("$1" "$2"); shift 2 ;;
        -h|--help)
            show_help
            exit 0 ;;
        *)
            args+=("$1"); shift ;;
    esac
done

exec python3 legible/check_site.py "${args[@]}"
