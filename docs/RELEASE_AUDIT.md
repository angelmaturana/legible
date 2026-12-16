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
- The audit environment provided Python 3.13.5. Python 3.10 execution could not be performed here; the minimum-version claim remains based on the project's compatibility contract and syntax-level review, not a live 3.10 runtime test in this audit.
- The candidate ZIP was extracted into a new directory and checked independently. `check_site.py --readiness --allow-not-ready --minify` passed its technical checks and reported the intended starter state. `design.py blueprint validate` validated all 10 blueprints. The local server returned HTTP 200 for `/` and `/architecture/`, and HTTP 404 with the custom page for a missing route. The final extracted archive also passed 31 focused safety/write-boundary tests.
- Focused regression groups were run for filesystem safety, page generation, design tools, build, image optimisation, accessibility, reporting, readiness, legal review, publication, validator rules and documentation contracts. The recorded groups passed: 93 tests; 308 tests (304 passed, 4 skipped); 168 tests; 71 tests; 53 tests; 29 final-documentation/security tests; and 31 security/write-boundary tests from the extracted candidate. Some groups intentionally overlap, so these counts must not be added as a unique test total. The complete `run_all.py` suite was not run to completion as one process in this environment. The user should run `python3 ./legible/run_all.py` on the target machine before treating the candidate as accepted.

### Documentation and packaging

- Added `docs/INSTALLATION.md` with the source-ZIP installation, first-run, local-preview and deployment workflow.
- Added this release audit record.
- README and the technical reference link to the installation and audit documents.
- The generated candidate ZIP was inspected and contains no `.git/`, virtual environments, Python bytecode/cache directories, generated `dist/` or `.dev-dist/`, Wrangler state or local secret files. Its entries were extracted into a fresh folder and the source readiness/design commands ran successfully.
- The distribution keeps `LICENSE` and `NOTICE` together with the source.

## Known limitations and owner actions

1. Python 3.10 was not available as a live interpreter in this environment; verify on Python 3.10 if that exact runtime is part of the release support promise.
2. The full historical test suite is long-running. Focused security and write-safety groups are run during this audit; the final full-suite result must be taken from `python3 ./legible/run_all.py` on the maintainer's machine.
3. The included project has no public domain yet. Do not remove `noindex` or unlock production until the owner configures and verifies the real HTTPS domain.
4. Legal pages are deliberately unpublished drafts. Their applicability and final content must be determined for the actual deployment and reviewed by the responsible owner or qualified professional.
5. The repository has an MIT license and a separate `NOTICE` for adapted theme inspiration. Preserve both in source distributions and substantial copies.

## Release-candidate acceptance checklist

- [ ] Full test suite passes on the target release machine; skipped tests are understood.
- [ ] Build and generated-output validation pass.
- [ ] Starter readiness reports preview-ready and publication-pending, as expected.
- [ ] The Legible product website and English technical documentation render correctly.
- [ ] All 12 themes, 10 blueprints and 20 compositions validate.
- [ ] No project-owned data, generated output, secrets or local state is unintentionally included in the ZIP.
- [ ] The owner confirms the final version number and release notes before public distribution.
