# Contributing to `legible`

This file is for people who change `legible` itself: the engine, the tests, the documentation or a release. To build a site with `legible`, read [`README.md`](README.md); an AI assistant follows [`AGENTS.md`](AGENTS.md).

## Before you change anything

The engine (`legible/` and `tests/`) may change and grow when the change is justified. It is justified when all of these are true:

- it meets a named need of `legible` itself: a fault, or a capability that the sites it is made for need;
- `src/` cannot meet that need well;
- it respects the five [principles](DOCUMENTATION.md#principles);
- the maintainer has confirmed it.

The number of lines is not a reason to reject a justified change. A preference of one site, or a refactor with no benefit that can be named, is not a justification. Write the reason in the pull request, and make the smallest diff that meets the need, with no new dependency and with the suite and the strict validator green. Never weaken or skip a test or a validator rule. The standard expected for engine work is in [`SKILLS.md`](SKILLS.md) (sections 5 to 7).

### Architecture ownership

- `legible/` owns executable engine code; `legible/resources/design/` owns the shared read-only catalogue. Do not edit shared themes, blueprints or compositions to customise one site. Keep the four starter brand assets at their canonical paths: one `favicon.ico`, `images/logo.svg` (SVG vectorial, minificación XML lossless en build), `images/og-image.jpg` and `images/apple-touch-icon.png`.
- `legible/images.py` owns lossless PNG/JPEG/WebP/SVG processing. Keep it standard-library-only; do not introduce Pillow, external binaries or services. It must not resize, transcode, mutate source assets or claim JPEG/WebP pixel recompression. SVG minification may remove only indentation-only XML text nodes outside text-bearing contexts; it must preserve attributes, path geometry, textual content, inherited `xml:space="preserve"`, CSS, comments and metadata.
- `src/` owns one project's facts, pages, CSS and published assets. A page with `publish: false` remains a source-only draft/reference and is not copied into `dist/`; published pages must not link to excluded routes. Site-specific styling currently belongs in `src/css/site.css`. `src/design/overrides/` contains only an explanatory README: it is reserved, not loaded, and has no schema or precedence contract.
- `docs/design/` owns the catalogue guide and manual previews; these are not runtime inputs and must not enter `dist/`. `tests/` verifies the boundaries; `dist/` is generated output only.
- Do not implement or document an override precedence as if it already exists. A future resolver is a separate engine capability and must define its schema, collision/precedence policy and project-isolation tests before the directory becomes functional.

### Code of one site

What only one site needs does not enter the engine: it lives in that site's `src/static/js/` or `tools/` ([`docs/SITE_CODE.md`](docs/SITE_CODE.md)). It may be proposed for `legible` when it is good for sites in general, under the criteria above. The engine never writes in `tools/`, and what a site relies on (`tools/after_build.py`, its argument and its `LEGIBLE_*` variables, `tools/tests/` and `site_code`) is part of the public contract.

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
python3 legible/check_site.py --readiness --minify --strict --allow-not-ready
```

The tests never read `src/`: pages, CSS and data come from `tests/starter-src/`, a frozen copy of the Legible website, and `tests/test_adapted_sites.py` adapts that copy into several different sites. After editing the Legible website in `src/`, refresh the copy (the failing `TestFrozenStarterCopy` test prints the command). A new test that needs a realistic site uses `fixtures.copy_starter()`, never `src/`.

The repository ships the Legible website in `starter` mode, so its publication gate is locked by design and the plain readiness command exits 1 (`PREVIEW READY — PUBLICATION PENDING`). `--allow-not-ready` returns 0 only when publication tasks are the sole blockers: every build, validation, SEO, accessibility and strict-mode failure still fails. Paste the report, which still shows the real status. If `ruff` is installed, also run `ruff check --select F,B,W,RET505,C416,SIM105,C901 --config "lint.mccabe.max-complexity=10" legible/build.py legible/check_site.py legible/common.py`; these three modules are held to complexity ≤ 10. The modules added in 2.0.0 (`accessibility`, `design`, `images`, `legal_review`, `readiness`, `reporting`) still have functions above that bound: do not add new ones, and split a function when you change it. `build.py --all` remains available as a low-level build-engine command, but the unified readiness command is the release check. Add a line to `[Unreleased]` in [`CHANGELOG.md`](CHANGELOG.md) for any change a user of `legible` would notice, and update `README.md`, `DOCUMENTATION.md`, `AGENTS.md` or `SKILLS.md` when the change touches what they describe. For catalogue work, keep `legible/resources/design/`, [`docs/design/README.md`](docs/design/README.md), the counts and names in the other references, and `docs/design/previews/` in sync. For repository-structure changes, update the ownership map in `DOCUMENTATION.md`, the `AGENTS.md` map, this file and the override-status README; never leave an old root-level `design/` path in active instructions. A new composition needs its HTML/CSS pair, documented `use` and `avoid` guidance, at least one blueprint use case, and coverage under the theme/composition and strict-build tests. Run the focused catalogue suite with `python3 -B -m unittest discover -s tests -p test_design.py` before the full suite and strict build.

**For a colour-accessibility or theme-policy change**, treat these as one coordinated contract: `legible/accessibility.py`, `tests/test_accessibility.py`, the build/generated-CSS integration tests in `tests/test_site.py`, and the 12-theme/20-composition coverage in `tests/test_design.py`. Add only a semantic pair tied to a real component or state; specify its WCAG criterion, threshold, component and rationale in `CONTRAST_RULES`. Do not duplicate calculations or maintain a second matrix in tests. Verify the focused groups and the built output:

```bash
python3 -B -m unittest discover -s tests -p test_accessibility.py
python3 -B -m unittest discover -s tests -p test_images.py
python3 -B -m unittest discover -s tests -p test_site.py
python3 -B -m unittest discover -s tests -p test_design.py
python3 legible/check_site.py --readiness --minify --strict --allow-not-ready
python3 legible/check_site.py --dir dist
```

The final `check_site.py` command matters: it independently audits the CSS that was actually generated. The documented two-layer body radial glow is checked with a conservative luminance envelope; unsupported gradients and background images remain separate, non-blocking visual-review notes. `AuditReport.passed` means no blocking contrast errors; it does not erase review notes, and `--strict` escalates validator warnings rather than these notes. Never describe a note as a pass. Add regression tests for any change to the gradient tokens or supported CSS contract. Update the accessibility sections in `README.md`, `DOCUMENTATION.md`, `AGENTS.md`, `SKILLS.md` and `docs/design/README.md` when their described guarantees or limits change.

## What the version number protects

`legible` follows [Semantic Versioning](https://semver.org/). The public contract is:

- the files and keys a site writes: `src/data/site.json`, `src/data/entity.json`, the front matter of a page, the markers (`{{…}}`), the layout and partial slots, and the generated menu classes;
- the command-line interface of `build.py`, `check_site.py`, `new_page.py`, `design.py`, `dev.py`, `run_all.py` and `compact_images.py`, and the environment variables `SITE_URL`, `PROJECT_MODE`, `CSS_MINIFY` and `CHECK_STRICT`;
- how the build runs the code of a site ([`docs/SITE_CODE.md`](docs/SITE_CODE.md));
- the shape of the output in `dist/` (URLs, `sitemap.xml`, `robots.txt`, `llms.txt`, JSON-LD) and the rules of the validator.

| Change | Version |
|---|---|
| A site that used to build no longer builds, or builds a different URL; a key, marker or option is removed or renamed; a new validator **error** | **MAJOR** (`**Breaking:**` in the changelog) |
| One of the [principles](DOCUMENTATION.md#principles) changes, even if every site still builds | **MAJOR** (the changelog names the principle) |
| A new key, marker, option, command or validator **warning**, compatible with existing sites | **MINOR** |
| A fix that keeps every valid site building the same way; documentation; tests | **PATCH** |

The text of console messages and the internal Python functions are not part of the contract.

## Releasing a version

The version number lives in one place, `__version__` in `legible/common.py`; the build report prints it. The heading in `CHANGELOG.md`, the README badge and the Git tag `vX.Y.Z` repeat it. A regression test fails if `__version__` and the latest released changelog heading disagree.

### Release procedure

1. Start from an up-to-date `main` and confirm the working tree is clean.
2. Create `release/X.Y.Z` from `main`.
3. Move the complete, reviewed `[Unreleased]` notes to `## [X.Y.Z] - YYYY-MM-DD`; leave a new empty `## [Unreleased]` above them. Update the comparison links at the bottom of `CHANGELOG.md`.
4. Update the single source of truth in `legible/common.py` and the version badge in `README.md`.
5. Run the complete test suite and the release/readiness checks. Inspect the diff, confirm that no generated output, credentials, local configuration or unrelated files are included, and verify that the version is consistent in all three locations.
6. Commit the release preparation as `chore(release): X.Y.Z`, push the branch and open a pull request to `main`. Merge only after review and green checks.
7. On the updated `main`, verify that the merge commit contains the release preparation and that the working tree is clean. Create an annotated tag on that exact commit and push it.
8. Create the GitHub Release from the pushed tag. Use the corresponding `CHANGELOG.md` section as the release notes; do not write notes that claim changes absent from the changelog.
9. Verify the tag and release page, then verify that the deployment/build report identifies the expected version.

### Commands for the 2.0.0 release

Run these from the repository root; they assume a Git clone with `origin` configured. The 2.0.0 preparation (version, badge and changelog) already travels with the feature branch, so if that branch is merged into `main` first, skip steps 1 to 4 and start at step 5.

```bash
# 1. Check repository and synchronize main
git status --short
git switch main
git pull --ff-only origin main

# 2. Create the release branch
git switch -c release/2.0.0

# 3. After reviewing the prepared files, run the checks
python3 -B -m unittest discover tests
python3 legible/check_site.py --readiness --minify --strict --allow-not-ready

# 4. Review and commit the release preparation
git diff --check
git diff --stat
git status --short
git add legible/common.py README.md CHANGELOG.md CONTRIBUTING.md
git commit -m "chore(release): 2.0.0"
git push -u origin release/2.0.0
```

Open and merge the pull request `release/2.0.0` → `main` in GitHub. Then run:

```bash
# 5. Tag the exact, reviewed merge commit on main
git switch main
git pull --ff-only origin main
git status --short
git log -1 --oneline

git tag -a v2.0.0 -m "legible 2.0.0"
git show --show-signature --format=fuller v2.0.0
git push origin v2.0.0

# 6. Verify the remote tag
git ls-remote --tags origin "v2.0.0"
```

After pushing the tag, publish the GitHub Release for `v2.0.0` and paste the `2.0.0` changelog section into its notes. Do not tag the release branch before the pull request is merged: the tag must point to the final commit on `main`.

A tag that was pushed is immutable: never move or delete it. If the published release contains a mistake, correct it in a new PATCH release.

### Semantic Versioning decision

A `2.0.0` release is a MAJOR release under Semantic Versioning only when the release intentionally changes or removes part of the documented public contract in an incompatible way. A broad feature milestone, larger catalogue or substantial internal refactor does not by itself justify a MAJOR number. Before publishing `2.0.0`, the maintainer must identify and document the incompatible change(s) under `### Changed` or `### Removed`, each explicitly marked **Breaking:**, and explain the migration required. If this release preserves compatibility, the correct next version after `1.0.2` is `1.1.0`; do not claim a breaking change merely to justify `2.0.0`.
