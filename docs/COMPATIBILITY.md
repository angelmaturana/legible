# Compatibility and regression policy

This document records the compatibility boundaries checked during the Legible 2.0.0 regression pass. It distinguishes engine contracts that remain stable from intentional changes to the bundled starter website and release workflow.

## Contracts retained

- **Runtime:** Python 3.10 or newer; the executable engine uses the Python standard library and adds no third-party runtime dependency.
- **Project inputs:** `src/data/site.json`, `src/data/entity.json`, page folders, page front matter, documented markers, layout and partial slots remain the source model.
- **Build API:** `build.build()` continues to return `True` or `False`. `BuildDiagnostics` is optional and is used by orchestration to exchange structured build results.
- **Validator API:** `check_site.run_checks()` retains its `(errors, warnings)` tuple. `run_checks_detailed()` and `prelaunch_severity()` are additive; `_prelaunch_severity` remains as a compatibility alias.
- **CLI:** the established build, validator, design, page-generation and development entry points remain available. `SITE_URL`, `CSS_MINIFY` and `CHECK_STRICT` remain recognised.
- **Output:** the generated site remains static HTML, CSS, images, sitemap, robots and `llms.txt`. No client-side JavaScript, database, CMS or server-side form processor is introduced.
- **Publication flags:** pages remain published by default for existing projects; `publish: false` is an explicit opt-out. The home page and 404 page cannot be excluded.
- **Design resources:** themes, blueprints and compositions are additive engine resources. Project-specific edits remain in `src/`; the shared catalogue remains read-only during site adaptation.

## Intentional product-level changes since the earlier Legible baseline

These are deliberate changes to the bundled starter and the recommended release workflow, not accidental losses of engine capability:

1. **The starter is the Legible product website.** It replaces the former fictional-business sample. It has product, getting-started, design, architecture, scope and documentation content; it does not invent a local business identity, address, phone number or email.
2. **The starter is local-preview only.** `project_mode` is `starter`, `site_url` is empty, the reserved `.invalid` origin is used only to render local metadata, and generated pages carry `noindex, follow`. Publication remains locked until the owner sets a real HTTPS domain and explicitly changes to `production`.
3. **Legal pages are unpublished drafts.** Their applicability and content require owner review for the real deployment. They are not build errors during a local preview, and they are never represented as legal advice or a compliance verdict.
4. **The default product site does not fabricate contact routes.** WhatsApp, telephone and email controls are rendered only when real corresponding data is configured. Generic contact-page templates remain available to projects that need them.
5. **The canonical social image is JPEG.** The current contract uses `src/static/images/og-image.jpg`; the former PNG-specific size checks were replaced by JPEG metadata checks. PNG remains supported by the lossless image optimiser for normal static assets.
6. **Build orchestration uses unified readiness.** `build.sh` is a deployment-oriented readiness gate. `run_all.py` runs tests, the real source build/readiness report and then the separate local preview server. This replaces the earlier wrapper behaviour that called only `build.py --all`; the lower-level `build.py --all` command remains available.
7. **Accessibility rules are centrally owned.** Contrast calculations and semantic token relationships live in `legible/accessibility.py`; build, theme application and generated-output validation use the shared audit instead of maintaining separate calculations.

## Catalogue and feature coverage

The engine-owned catalogue currently contains:

- 12 themes, each with a static preview and a complete set of the default design tokens;
- 10 page blueprints, each validated against existing themes and compositions;
- 20 compositions, each supplied as an HTML/CSS pair.

The 12-theme regression matrix exercises stylesheet structure, accessibility and build smoke behaviour with the complete composition set. Each of the 20 compositions was also inserted independently into a clean project copy, built and checked with the strict generated-output validator.

## Verification record for this regression pass

- 975 unittest cases were run in separate module groups: **971 passed, 4 skipped, 0 failed**.
- All 300 generated theme-matrix tests passed across the 12 themes.
- All 10 blueprints passed `design.py blueprint validate`.
- All 20 compositions passed an independent build plus strict validation.
- The 212 legacy engine tests passed, including compatibility checks for the build return value, validator result shape, CLI options, old-Python syntax constraints and project isolation.
- Build, readiness, design and page-generation CLI help commands exited successfully; `build.sh` passed `bash -n`.
- Python source parsed using the Python 3.10 grammar; runtime verification in this environment used Python 3.13.
- Runtime import inspection found no third-party packages; the starter has no JavaScript or TypeScript source files.
- The real starter readiness build generated seven English pages. Build, generated-output validation, SEO/site integrity and automated stylesheet accessibility passed. The local preview is ready; the publication gate correctly remains locked until owner configuration.
- The local development server served the home, documentation, getting-started, design, architecture and scope routes successfully.

The expensive single unittest method that loops over all 20 compositions exceeded the execution limit when run as one test. Its exact build-and-strict-validation scenario was executed equivalently in four batches of five compositions, all passing. For that reason this verification record reports the completed test cases and the separate integration check rather than claiming that one monolithic `unittest discover` invocation completed.

## What these checks do not prove

- They do not prove every possible third-party hosting environment or every historical customer project is compatible.
- Python 3.10 was checked at grammar level here; the runtime executing the tests was Python 3.13.
- Automated accessibility checks do not replace manual keyboard, screen-reader and real-content review.
- Readiness is not a legal compliance certificate, SEO ranking guarantee, security certification or live-deployment test.
- The project has not been deployed to a public domain during this regression pass.
