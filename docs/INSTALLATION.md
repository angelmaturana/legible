# Installation and first run

Legible is distributed as a source project. It is not a pip package and has no `requirements.txt`, `pyproject.toml` or third-party runtime dependencies. The engine, build, validator, design tools and test suite use Python's standard library.

The official website of the project is [legible.tirolibre.org](https://legible.tirolibre.org/).

## Requirements

- Python 3.10 or newer.
- A terminal and permission to read and write the project folder.
- `bash` only when using the optional `legible/build.sh` wrapper. The Python commands do not require Bash.
- No Node.js, browser automation package, image executable, database or external service is required to build or preview the site.

Check the interpreter:

```bash
python3 --version
```

## Fresh installation

1. Extract the Legible ZIP into a new working directory. Keep the directory structure intact: `legible/`, `src/`, `tests/`, `docs/` and the root documentation files must remain together.
2. Open a terminal in the extracted project root.
3. Run the normal first-run workflow:

   ```bash
   python3 ./legible/run_all.py
   ```

4. Open <http://localhost:3001/> in a browser.
5. Stop the local server with `Ctrl+C`.

The command runs the unit and integration tests, builds the configured project, prints the build and readiness reports, and starts the local server when technical checks permit it. The server rebuilds into `.dev-dist/`; the normal readiness build writes `dist/`.

## Useful commands

Run the readiness report without starting a server, while keeping the starter site's publication gate visible:

```bash
python3 ./legible/check_site.py --readiness --allow-not-ready --minify
```

For deployment, use the strict gate (`bash ./legible/build.sh` or `python3 ./legible/run_all.py --no-dev`). The default Legible project is intentionally in `starter` mode, so a deployment-oriented command returns a non-zero status until the owner configures a real HTTPS domain, switches to `production` and completes the applicable prepublication review.

Run the full test suite directly:

```bash
python3 -B -m unittest discover tests
```

Use the optional Bash wrapper for a deployment-oriented build and readiness gate:

```bash
bash ./legible/build.sh
```

## The included project

The ZIP contains the Legible product website and technical documentation as its working example. It is not a fictional business. Its default configuration has:

- `project_mode: starter`;
- an empty `site_url`;
- `site_name: Legible` and English content;
- the reserved `https://legible.invalid` origin for consistent local metadata only;
- `noindex, follow` on generated pages;
- legal working drafts excluded from the generated site until their applicability and content are reviewed.

The `.invalid` origin is not a domain to buy, a public address or a deployment target. The local preview can be technically ready while publication remains locked. This is the intended first-run state, not an installation error.

## Preparing a real deployment

Before a public deployment:

1. Obtain and control the domain that will host the site.
2. Set `site_url` in `src/data/site.json` to the real HTTPS origin (or provide `SITE_URL` for the build environment).
3. Change `project_mode` from `starter` to `production` (or provide `PROJECT_MODE=production` for the build environment).
4. Review the real site's pages, identity, contact channels, assets, external services and conversion paths.
5. Decide which legal notices and policies apply to the actual owner, hosting, forms, analytics and other deployed services. Complete and review only the pages that apply; do not invent legal identity or processing facts.
6. Run the strict readiness/prepublication checks and resolve every blocking item.

A successful local preview is not permission to publish. The strict deployment gate must remain in force.

## Updating an existing project

Back up the complete project before replacing engine files. Preserve and review project-owned files under `src/`, especially `src/data/site.json`, `src/data/entity.json`, page content, CSS and brand assets. Compare the new `CHANGELOG.md` and `docs/COMPATIBILITY.md`; do not overwrite a customised site's `src/` with the Legible starter content blindly.

Replace `legible/`, `tests/` and `docs/` whole, so that no file of the old version stays. Replace the guides of the root too (`AGENTS.md`, `SKILLS.md`, `DOCUMENTATION.md`, `CONTRIBUTING.md` and `CHANGELOG.md`); if the site wrote something of its own in one of them, or in `README.md`, keep that part. Keep `src/` and, if the site has it, `tools/`. If somebody changed files inside `legible/` for this site, move that code out first: [`SITE_CODE.md`](SITE_CODE.md#moving-code-out-of-the-engine).
