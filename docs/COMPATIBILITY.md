# Compatibility and regression policy

This document records the compatibility boundaries checked during the Legible 2.0.0 regression pass. It distinguishes engine contracts that remain stable from intentional changes to the bundled starter website and release workflow.

## Contracts retained

- **Runtime:** Python 3.10 or newer; the executable engine uses the Python standard library and adds no third-party runtime dependency.
- **Project inputs:** `src/data/site.json`, `src/data/entity.json`, page folders, page front matter, documented markers, layout and partial slots remain the source model. No key, marker or slot was removed or renamed; a site without `project_mode` builds as `production`. What a 1.0.x site must still change is listed under [Upgrading from 1.0.x](#upgrading-from-10x).
- **Build API:** `build.build()` continues to return `True` or `False`. `BuildDiagnostics` is optional and is used by orchestration to exchange structured build results.
- **Validator API:** `check_site.run_checks()` retains its `(errors, warnings)` tuple. `run_checks_detailed()` and `prelaunch_severity()` are additive; `_prelaunch_severity` remains as a compatibility alias.
- **CLI:** the established build, validator, design, page-generation and development entry points remain available. `SITE_URL`, `CSS_MINIFY` and `CHECK_STRICT` remain recognised; `PROJECT_MODE` is new and optional.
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

## Upgrading from 1.0.x

2.0.0 is a MAJOR release because a site that built with 1.0.x can stop building. This was checked by building the unmodified 1.0.2 base with the 2.0.0 engine. Copy the new `legible/` folder over the old one, keep your `src/`, then:

1. **Colour tokens.** Run `python3 legible/build.py`. If it stops with an `ACCESSIBILITY: src/css/site.css` report, add every token it names to `:root` and fix every pair below its ratio. The 1.0.2 base needs `--whatsapp-icon`, the icon colour on the WhatsApp button, at 3:1 or more against `--whatsapp` and `--whatsapp-hover` (`#000000` passes on the original greens; the 2.0.0 base uses `#FFFFFF` on `#087A3B` and `#066B34`) and a lighter `--info-soft` (for example `#8AB8FF`), because the old `#5B9DFF` reads at 4.13:1 over the body glow. `--no-validate` does not skip this check.
2. **Social image.** Save the Open Graph image as a 1200×630 JPEG at `src/static/images/og-image.jpg` and point `og:image` and `twitter:image` in `src/layout.html` and the `image` of `src/data/entity.json` at it. `og-image.png` is no longer read, and without the JPEG the build warns and `--strict` fails.
3. **Deployment command.** `bash legible/build.sh` now exits 1 while the readiness report says `NOT READY` (sample values left, `starter` mode, blocking publication tasks). Run `python3 legible/check_site.py --readiness` and resolve the blocking items before you deploy. For local work only, `--allow-not-ready` keeps the exit code at 0 when publication tasks are the only blockers.
4. **Images.** An invalid or mismatched image under `src/static/` is now a build warning (the optimiser skipped it), which fails `--strict`. Replace or remove the file the report names.
5. **Output folder and links.** `--out` may not name an existing folder inside the project other than `dist/` or `.dev-dist/`, and no output path may go through a symbolic link. Symbolic links inside `src/pages/` and `src/static/` are rejected. Use a new or external folder and real files.
6. **Phone and WhatsApp.** `phone_e164` no longer creates the WhatsApp button. If the number has WhatsApp, add `"whatsapp_e164"` with it (or with your `https://wa.me/…` link, which used to go in `phone_e164`); if it has none, add `"whatsapp_e164": ""` so the readiness report stops asking. Optionally add `"phone_display"` with the number as people write it.
7. **Logo size.** In `src/partials/header.html` and `footer.html` replace the logo's hand-written `width`/`height` with `{{logo_header_width}}`/`{{logo_header_height}}` and `{{logo_footer_width}}`/`{{logo_footer_height}}`, and remove `--logo-ratio` from `src/css/site.css` (see the 2.0.0 base for the new `.brand-logo` and `.footer-logo` rules). The old partials still build; only a logo of another proportion needs this.
8. **Verify.** Run `python3 legible/check_site.py --readiness --minify --strict` and `python3 legible/check_site.py --prelaunch`.

Optional, not required to build: apply a theme with `python3 -B -I legible/design.py theme NAME`, mark drafts with `publish: false`, and run `check_site.py --legal-review` before publishing legal pages.

## Upgrading from 2.x to 3.0

Nothing has to change in `src/`: every site that built with 2.6.0 and an unmodified engine builds the same. Replace the engine and its guides as [Updating an existing project](INSTALLATION.md#updating-an-existing-project) says, and run `python3 legible/check_site.py --readiness --minify --strict`.

- **A site with changes inside `legible/`** loses them when the folder is replaced. Move them out first: [Moving code out of the engine](SITE_CODE.md#moving-code-out-of-the-engine).
- **A site that already has a `tools/after_build.py`** for another purpose must rename it: the build now runs it.
- **A site with scripts** can list them in `site_code`. Without the list, the report shows them as it did.

## Updating a site that wears a look

Update the engine as [Updating an existing project](INSTALLATION.md#updating-an-existing-project) says, and run `python3 -B -I legible/design.py look NAME` with the name of the look the page already wears. The styles are renewed and everything you wrote stays: the text, the edition, the form and the brand colour. It also means that a change in the **order** of a look does not reach a page that is already written; move the block by hand:

- **`hospitality`, from 2.0.1 or earlier.** "How to find us" now goes under the heading, before the menu, so that it is seen without moving the page. In `src/pages/index.html`, cut the line `<a class="ho-go" href="#conversion">…</a>`, which is under the prices, and paste it right after the line of the `<h1>`. Nothing else changes. Do not use `--replace` for this: it writes the sample text again over yours.

Then run `python3 legible/check_site.py --readiness --minify --strict` and look at the page.

## Catalogue and feature coverage

The engine-owned catalogue currently contains:

- 12 themes, each with a static preview and a complete set of the default design tokens;
- 10 page blueprints, each validated against existing themes and compositions;
- 20 compositions, each supplied as an HTML/CSS pair.

The 12-theme regression matrix exercises stylesheet structure, accessibility and build smoke behaviour with the complete composition set. Each of the 20 compositions was also inserted independently into a clean project copy, built and checked with the strict generated-output validator.

## Verification record for this regression pass

- The complete suite (`python3 -B -m unittest discover tests`) ran on Python 3.10.20 and on Python 3.13, last repeated for 3.1.0 (2026-12-30), one test file at a time: **1359 tests: 1355 passed, 4 skipped, 0 failed** on both. Three skips are checks of the former sample-business base, which no longer applies because `src/` holds the Legible website; one needs symbolic links.
- The theme matrix in `tests/test_design.py` (stylesheet, accessibility and build checks with every composition) passed for all 12 themes.
- All 10 blueprints passed `design.py blueprint validate`.
- All 20 compositions passed an independent build plus strict validation.
- The real starter readiness build generated seven English pages. Build, generated-output validation, SEO/site integrity and automated stylesheet accessibility passed. The local preview is ready; the publication gate correctly remains locked until owner configuration.
- With a test `site_url` and `project_mode: production`, the same project reached `READY WITH REVIEW` (exit 0), with all seven pages in `sitemap.xml` and `llms.txt`.
- The unmodified 1.0.2 base was built with the 2.0.0 engine and failed as described in [Upgrading from 1.0.x](#upgrading-from-10x); after steps 1 and 2 it built under `build.py --all`.

## What these checks do not prove

- They do not prove every possible third-party hosting environment or every historical customer project is compatible.
- Automated accessibility checks do not replace manual keyboard, screen-reader and real-content review.
- Readiness is not a legal compliance certificate, SEO ranking guarantee, security certification or live-deployment test.
- The project has not been deployed to a public domain during this regression pass.
