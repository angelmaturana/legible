# Contributing to `legible`

This file is for people who change `legible` itself: the engine, the tests, the documentation or a release. To build a site with `legible`, read [`README.md`](README.md); an AI assistant follows [`AGENTS.md`](AGENTS.md).

## Before you change anything

`legible/` and `tests/` are deliberately fixed. A change there needs a named need that `src/` cannot meet, the smallest possible diff, no new dependency, and the suite and the strict validator green. Never weaken or skip a test or a validator rule. The standard expected for engine work is in [`SKILLS.md`](SKILLS.md) (sections 5 to 7).

### Architecture ownership

- `legible/` owns executable engine code; `legible/resources/design/` owns the shared read-only catalogue. Do not edit shared themes, blueprints or compositions to customise one site. Keep the four starter brand assets at their canonical paths: one `favicon.ico`, `images/logo.svg` (SVG vectorial, minificación XML lossless en build), `images/og-image.jpg` and `images/apple-touch-icon.png`.
- `legible/images.py` owns lossless PNG/JPEG/WebP/SVG processing. Keep it standard-library-only; do not introduce Pillow, external binaries or services. It must not resize, transcode, mutate source assets or claim JPEG/WebP pixel recompression. SVG minification may remove only indentation-only XML text nodes outside text-bearing contexts; it must preserve attributes, path geometry, textual content, inherited `xml:space="preserve"`, CSS, comments and metadata.
- `src/` owns one project's facts, pages, CSS and published assets. A page with `publish: false` remains a source-only draft/reference and is not copied into `dist/`; published pages must not link to excluded routes. Site-specific styling currently belongs in `src/css/site.css`. `src/design/overrides/` contains only an explanatory README: it is reserved, not loaded, and has no schema or precedence contract.
- `docs/design/` owns the catalogue guide and manual previews; these are not runtime inputs and must not enter `dist/`. `tests/` verifies the boundaries; `dist/` is generated output only.
- Do not implement or document an override precedence as if it already exists. A future resolver is a separate engine capability and must define its schema, collision/precedence policy and project-isolation tests before the directory becomes functional.

## Branches

- `main` always builds and passes the suite. Nobody commits to it directly: every change arrives through a pull request.
- Work on a short-lived branch from the latest `main`, named by intent: `feat/<topic>`, `fix/<topic>`, `docs/<topic>`, `test/<topic>`, `refactor/<topic>`, `chore/<topic>`.
- Keep a branch to one topic. Bring it up to date with `git fetch origin main` and `git merge origin/main` (or a rebase, if nobody else uses the branch).
- Merge with **squash** when the branch history is noisy (one commit per change on `main`), or with a merge commit when every commit on the branch is already clean.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/), in English:

```text
<type>(<optional scope>): <summary in the imperative, lowercase, no final dot, ≤ 72 characters>

<optional body: why the change was made, wrapped at 72 columns>

<optional footer: BREAKING CHANGE: what a site must change>
```

| Type | For |
|---|---|
| `feat` | A new capability of the engine or the base (MINOR) |
| `fix` | A bug fix (PATCH) |
| `docs` | Documentation only |
| `test` | Tests only |
| `refactor` | A code change with no change in behaviour or output |
| `style` | CSS or formatting with no change in behaviour |
| `chore` | Maintenance: tooling, `.gitignore`, release commits |

Scopes in use: `build`, `validator`, `new-page`, `design`, `dev`, `css`, `site` (the sample site in `src/`), `agents`. A breaking change adds `!` after the type (`feat(build)!: …`) and a `BREAKING CHANGE:` footer.

Examples:

```text
feat(new-page): accept a publication date with --date
fix(validator): report a JSON-LD @id that is a list instead of crashing
docs: explain how to deploy with wrangler
chore(release): 1.0.0
```

## Before a pull request

Run, from the project root, and paste the results in the pull request:

```bash
python3 -B -m unittest discover tests
```

```bash
python3 legible/check_site.py --readiness --minify --strict
```

`build.py --all` remains available as a low-level build-engine command, but the unified readiness command is the release check. Add a line to `[Unreleased]` in [`CHANGELOG.md`](CHANGELOG.md) for any change a user of `legible` would notice, and update `README.md`, `DOCUMENTATION.md`, `AGENTS.md` or `SKILLS.md` when the change touches what they describe. For catalogue work, keep `legible/resources/design/`, [`docs/design/README.md`](docs/design/README.md), the counts and names in the other references, and `docs/design/previews/` in sync. For repository-structure changes, update the ownership map in `DOCUMENTATION.md`, the `AGENTS.md` map, this file and the override-status README; never leave an old root-level `design/` path in active instructions. A new composition needs its HTML/CSS pair, documented `use` and `avoid` guidance, at least one blueprint use case, and coverage under the theme/composition and strict-build tests. Run the focused catalogue suite with `python3 -B -m unittest discover -s tests -p test_design.py` before the full suite and strict build.

**For a colour-accessibility or theme-policy change**, treat these as one coordinated contract: `legible/accessibility.py`, `tests/test_accessibility.py`, the build/generated-CSS integration tests in `tests/test_site.py`, and the 12-theme/20-composition coverage in `tests/test_design.py`. Add only a semantic pair tied to a real component or state; specify its WCAG criterion, threshold, component and rationale in `CONTRAST_RULES`. Do not duplicate calculations or maintain a second matrix in tests. Verify the focused groups and the built output:

```bash
python3 -B -m unittest discover -s tests -p test_accessibility.py
python3 -B -m unittest discover -s tests -p test_images.py
python3 -B -m unittest discover -s tests -p test_site.py
python3 -B -m unittest discover -s tests -p test_design.py
python3 legible/check_site.py --readiness --minify --strict
python3 legible/check_site.py --dir dist
```

The final `check_site.py` command matters: it independently audits the CSS that was actually generated. The documented two-layer body radial glow is checked with a conservative luminance envelope; unsupported gradients and background images remain separate, non-blocking visual-review notes. `AuditReport.passed` means no blocking contrast errors; it does not erase review notes, and `--strict` escalates validator warnings rather than these notes. Never describe a note as a pass. Add regression tests for any change to the gradient tokens or supported CSS contract. Update the accessibility sections in `README.md`, `DOCUMENTATION.md`, `AGENTS.md`, `SKILLS.md` and `docs/design/README.md` when their described guarantees or limits change.

## What the version number protects

`legible` follows [Semantic Versioning](https://semver.org/). The public contract is:

- the files and keys a site writes: `src/data/site.json`, `src/data/entity.json`, the front matter of a page, the markers (`{{…}}`), the layout and partial slots, and the generated menu classes;
- the command-line interface of `build.py`, `check_site.py`, `new_page.py`, `design.py`, `dev.py` and `run_all.py`, and the environment variables `SITE_URL`, `CSS_MINIFY` and `CHECK_STRICT`;
- the shape of the output in `dist/` (URLs, `sitemap.xml`, `robots.txt`, `llms.txt`, JSON-LD) and the rules of the validator.

| Change | Version |
|---|---|
| A site that used to build no longer builds, or builds a different URL; a key, marker or option is removed or renamed; a new validator **error** | **MAJOR** (`**Breaking:**` in the changelog) |
| A new key, marker, option, command or validator **warning**, compatible with existing sites | **MINOR** |
| A fix that keeps every valid site building the same way; documentation; tests | **PATCH** |

The text of console messages and the internal Python functions are not part of the contract.

## Releasing a version

The version number lives in one place, `__version__` in `legible/common.py`; the build report prints it. The heading in `CHANGELOG.md` and the Git tag `vX.Y.Z` repeat it, and a test fails if `__version__` and the latest release of the changelog disagree.

1. From an up-to-date `main`, create `release/X.Y.Z`.
2. In `CHANGELOG.md`, rename `[Unreleased]` to `[X.Y.Z] - YYYY-MM-DD`, add an empty `## [Unreleased]` above it, and update the link references at the bottom of the file.
3. Write `X.Y.Z` in `__version__` in `legible/common.py` and in the version badge at the top of `README.md`.
4. Run the two checks above on the release branch; both must pass.
5. Commit with `chore(release): X.Y.Z`, open a pull request to `main` and merge it.
6. Tag the merge commit on `main` with an annotated tag and push the tag:

   ```bash
   git switch main && git pull --ff-only
   ```

   ```bash
   git tag -a vX.Y.Z -m "legible X.Y.Z"
   ```

   ```bash
   git push origin vX.Y.Z
   ```

7. Create the GitHub release from the tag, with the `CHANGELOG.md` section of that version as its notes.

A tag that was pushed is never moved or deleted: a mistake is fixed with a new PATCH version.
