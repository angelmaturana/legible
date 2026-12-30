# Legible 2.0.0 — final stabilization audit

**Audit date:** 2026-12-16  
**Audit scope:** source distribution, installation contract, filesystem safety, dependency surface, documentation, starter configuration and regression checks.  
**Status:** release candidate prepared; this record is not a published release or a substitute for the maintainer's final test run on the target machine.

## Release identity

- Product version: `2.0.0` (`legible/common.py` is the single source of the runtime version).
- Distribution type: complete source-project ZIP.
- Default site: the Legible product website and technical documentation.
- Default mode: `starter`; public `site_url` remains empty.
- Local metadata origin: `https://legible.invalid` only. It is a reserved non-deployment origin.
- Generated starter pages: `noindex, follow`.
- Publication gate: locked until the owner configures a real HTTPS domain, explicitly selects `production` and completes the applicable content and legal review.
- License: MIT (`LICENSE`); theme adaptations carry the additional attribution and licence details in `NOTICE`.

## Checks performed

### Filesystem and write safety

- Existing project directories are not accepted as disposable build output. Existing `dist/` and `.dev-dist/`, new dedicated output folders and external output folders retain their documented handling.
- Output symlinks and symlinked path components that could redirect cleanup are rejected.
- A source symlink under `src/static/` is detected before the prior build output is cleared.
- Symlinks in the page source tree are rejected rather than traversed during page discovery.
- The theme and composition tools reject symlinked source write targets and symlinks encountered when inspecting the source tree.
- `new_page.py` checks page and section-index targets before writing; its write staging uses unique sibling temporary files, flushes data before replacement and preserves existing file permissions.
- Added regression coverage for protected output directories, symlink redirection, preservation of existing build output, theme/composition write boundaries and page-generation temporary-file collisions.

### Process and network surface

- Python subprocess calls use argument arrays; no `shell=True`, `os.system`, `eval`, `exec` or pickle use was found in the engine scan.
- Git subprocesses are used only to read branch/commit metadata for reports.
- The local development server binds to `localhost`, serves only the generated `.dev-dist/` tree and resolves requested paths against that directory.
- The static site does not require client-side JavaScript, runtime network APIs, a database or third-party hosted assets to render its included pages.
- No `.env`, private key, PEM, SSH key or credential-named file was present in the source tree inspected for this distribution.

These are source-review findings, not a penetration test or a guarantee against vulnerabilities in the host operating system, Python interpreter or deployment platform.

### Dependencies and installation

- Runtime and test code use the Python standard library plus Legible's own sibling modules.
- No third-party import dependency, dependency manifest or package installation step is required by the inspected source tree.
- Supported minimum: Python 3.10, as declared by `MIN_PYTHON` in `legible/common.py`.
- The complete suite ran as one process on Python 3.10.20 and on Python 3.13 (2026-12-16): 1002 tests, 998 passed, 4 skipped, 0 failed on both. Repeated for 3.1.0 (2026-12-30), one test file at a time, it gives 1359 tests, 1355 passed, 4 skipped, 0 failed on both. The minimum version is therefore verified at runtime, not only at syntax level.
- The candidate ZIP was extracted into a new directory and checked independently. `check_site.py --readiness --allow-not-ready --minify` passed its technical checks and reported the intended starter state. `design.py blueprint validate` validated all 10 blueprints. The local server returned HTTP 200 for `/` and `/architecture/`, and HTTP 404 with the custom page for a missing route. The final extracted archive also passed 31 focused safety/write-boundary tests.
- Focused regression groups were run for filesystem safety, page generation, design tools, build, image optimisation, accessibility, reporting, readiness, legal review, publication, validator rules and documentation contracts. The recorded groups passed: 93 tests; 308 tests (304 passed, 4 skipped); 168 tests; 71 tests; 53 tests; 29 final-documentation/security tests; and 31 security/write-boundary tests from the extracted candidate. Some groups intentionally overlap, so these counts must not be added as a unique test total. The complete suite was later run as one process, as recorded above; running it once more on the maintainer's machine remains good practice.

### Documentation and packaging

- Added `docs/INSTALLATION.md` with the source-ZIP installation, first-run, local-preview and deployment workflow.
- Added this release audit record.
- README and the technical reference link to the installation and audit documents.
- The generated candidate ZIP was inspected and contains no `.git/`, virtual environments, Python bytecode/cache directories, generated `dist/` or `.dev-dist/`, Wrangler state or local secret files. Its entries were extracted into a fresh folder and the source readiness/design commands ran successfully.
- The distribution keeps `LICENSE` and `NOTICE` together with the source.

## Known limitations and owner actions

1. Python 3.10 and 3.13 passed the complete suite. Other interpreters between them were not run.
2. The test suite takes about three minutes. It no longer writes into the repository's own `dist/`.
3. Hosts that run `bash legible/build.sh` report a failed build while the project is in `starter` mode: the gate exits 1 by design. Deploying the Legible website needs its real HTTPS URL and production mode, in `site.json` or as the host's `SITE_URL` and `PROJECT_MODE` build variables.
4. The included project has no public domain yet. Do not remove `noindex` or unlock production until the owner configures and verifies the real HTTPS domain.
5. Legal pages are deliberately unpublished drafts. Their applicability and final content must be determined for the actual deployment and reviewed by the responsible owner or qualified professional.
6. `build.py`, `check_site.py` and `common.py` pass the documented `ruff` selection with complexity ≤ 10. Twenty functions in the modules added in 2.0.0 are still above that bound; they are covered by the suite and are a refactoring follow-up, not a known defect.
7. The repository has an MIT license and a separate `NOTICE` for adapted theme inspiration. Preserve both in source distributions and substantial copies.

## Release-candidate acceptance checklist

- [ ] Full test suite passes on the target release machine; skipped tests are understood.
- [ ] Build and generated-output validation pass.
- [ ] Starter readiness reports preview-ready and publication-pending, as expected.
- [ ] The Legible product website and English technical documentation render correctly.
- [ ] All 12 themes, 10 blueprints and 20 compositions validate.
- [ ] No project-owned data, generated output, secrets or local state is unintentionally included in the ZIP.
- [ ] The owner confirms the final version number and release notes before public distribution.
