# Changelog

All notable changes to `legible` are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/). The public contract that a version number protects is described in [`CONTRIBUTING.md`](CONTRIBUTING.md#what-the-version-number-protects): a change that makes a site which used to build stop building is a MAJOR change and is marked **Breaking**.

## [Unreleased]

## [2.0.0] - 2026-12-16

The design release: twelve themes, ten page blueprints and twenty section compositions, so that sites built with `legible` no longer all look the same, plus a lossless image optimiser, a central colour-accessibility audit, publication and legal-review reports, and the Legible product website as the bundled project. Python standard library only, no client-side JavaScript, no web fonts. A site built with 1.0.x needs the changes marked **Breaking** before it builds again; [Upgrading from 1.0.x](docs/COMPATIBILITY.md#upgrading-from-10x) lists them step by step. Version 1.1.0 was prepared but never released: its changes are part of this one.

### Changed

- **Breaking:** the colour-accessibility audit now runs before every build, also with `--no-validate`, and stops it before `dist/` is touched when `src/css/site.css` lacks a required token or a required pair fails its WCAG ratio. The 1.0.x base stylesheet fails it: it has no `--whatsapp-icon`, and its `--info-soft` reads at 4.13:1 over the body glow. Add the missing tokens and fix the pairs the report names (see [Upgrading from 1.0.x](docs/COMPATIBILITY.md#upgrading-from-10x)).
- **Breaking:** the social image is `src/static/images/og-image.jpg`. The build no longer reads `og-image.png`; without the JPEG it emits a warning and leaves `og:image:width`/`og:image:height` empty, which fails `--strict`, `build.py --all` and `build.sh`. Convert the image to a 1200×630 JPEG and point the layout's `og:image` and `twitter:image` and the `image` in `entity.json` at it.
- **Breaking:** `build.sh` is now a readiness gate (`check_site.py --readiness --minify --strict`). It exits 1 while the project is `NOT READY`, for example with sample values left or in `starter` mode, where 1.0.x finished with a non-blocking pre-launch notice; it also rejects `--no-validate`. Hosts that run it as their build command stop deploying such a project. Resolve the publication tasks, or use `check_site.py --readiness --allow-not-ready` for local work only.
- **Breaking:** the phone and WhatsApp are separate channels. `phone_e164` now publishes only the phone (`tel:` links and its text); WhatsApp (the floating button, `wa.me` links and `{{whatsapp_link}}`) needs its own `whatsapp_e164`, a number in E.164 or an `https://` link. A site that only had `phone_e164` keeps building but loses its WhatsApp button, and the readiness report asks to confirm it; a `phone_e164` that holds a link stops the build with the migration. Before, a number without WhatsApp published a WhatsApp button that did not work.
- **Breaking:** a skipped image optimisation (an invalid or mismatched image file in `src/static/`) is a build warning, so `--strict` builds fail on it. Replace or remove the file the report names.
- **Breaking:** the build refuses an `--out` folder that already exists inside the project (other than `dist/` and `.dev-dist/`), an output path through a symbolic link, and symbolic links inside `src/pages/` or `src/static/`. Build into a new or external folder and replace links with real files.
- Unified the `build.sh` and `run_all.py` build step on `check_site.py --readiness`, so the source is built once and the same technical, publication and legal checks feed the final report. `build.sh` remains a build-only deployment gate (no tests or server); `run_all.py` still runs tests and starts the local server, tolerating publication-only blockers for development while preserving technical failures. Preserved `CSS_MINIFY`, `CHECK_STRICT`, `SITE_URL`, and common legacy `build.sh` arguments.
- Added a structured `BuildDiagnostics` result collector for pipeline callers while preserving `build()`'s boolean API and terminal report. Unified readiness now consumes build errors and warnings from structured data rather than parsing human-readable report text. Exposed `check_site.prelaunch_severity()` as the public classification contract while retaining the previous private alias for compatibility. Documented module ownership, stage sequencing, single-pass validation and the distinction between source accessibility preflight and generated-output auditing.
- Rewrote the public Legible product website in English and moved its public routes to English slugs (`/documentation/`, `/getting-started/`, `/design/`, `/architecture/` and `/scope/`). Expanded the architecture page into a technical walkthrough of source ownership, configuration loading, page composition, metadata generation, static output, image optimisation and layered validation.
- Expanded the design-system page with the full 12-theme, 10-blueprint and 20-composition catalogue, practical selection guidance, design benefits, theme palette samples derived from the real theme tokens and the shared accessibility contract. The source-level theme demonstrations remain available under `docs/design/previews/` for inspection and are not copied into the generated public site.
- Replaced the fictional business starter content with the actual Legible project website: product overview, documentation, first steps, design catalogue, architecture and scope pages. The default configuration uses `project_mode: starter`, keeps `site_url` empty, uses the reserved `.invalid` origin only for local metadata, and applies `noindex, follow` until the owner configures a real HTTPS domain and explicitly switches to `production`. The starter readiness report now distinguishes a technically valid local preview from the locked publication gate, identifies legal drafts as no blocker for local preview but requiring owner review before deployment, and does not invent contact, location or legal identity data.
- Expanded the published documentation pages to meet the generator's minimum substantive-content threshold, linked the scope page from navigation and the home page, and documented the default project lifecycle in README and the technical reference.
- Homogenised the build, validator, unified readiness, prepublication and legal-review terminal reports on the shared `reporting.Box` layout. The default frame is now 79 columns wide including borders, with a wider label column, Unicode-aware wrapping and automatic fitting for narrower interactive terminals; JSON output is unchanged.
- `run_all.py` now displays the report from the actual source build before the unified readiness summary without changing the established `check_site.py --readiness` command-line arguments. The internal report switch is passed through the child process environment; JSON output remains machine-readable.
- Changed starter legal notice, privacy and cookie pages into `publish: false`, `legal_review: pending` working drafts. Replaced unverified default claims (including no forms/cookies/tracking and arbitrary retention periods) with explicit confirmation fields.
- Left starter `legal_nav` empty and added `legal_footer_nav`, which omits the entire footer legal-navigation block when there are no approved public legal pages. The original `legal_nav` marker remains available for project compatibility.
- Updated the contact-page template so it no longer links to an unpublished privacy-policy draft or asserts unverified data-handling practices.
- Updated AI operating instructions and project documentation to require evidence-led legal drafting and to distinguish owner confirmation from professional review.
- Refined `check_site.py --prelaunch` to distinguish published sample values (blocking), unresolved applicability/conversion decisions (conditional), and source-only reference pages excluded from the build (optional). Generated copies of canonical site placeholders are attached to their source finding rather than counted as separate work. The report uses `NOT READY`, `READY WITH REVIEW` and `READY`; only `NOT READY` exits non-zero, while conditional review and optional-only items remain non-blocking. Added `docs/PRELAUNCH.md` with scope, rules, examples and limitations.
- Clarified build output: `Total Size` now measures all published files; optimisation subtotals are labelled separately, optimiser counts say “eligible images”, and successful builds no longer claim a site is deployment-ready when the separate prelaunch sweep may still find sample values.
- Renamed the non-blocking `--all` sample-data message to `PRELAUNCH NOTICE`, distinguishing it from build warnings; `check_site.py --prelaunch` remains the explicit release gate and exits non-zero while starter examples remain.
- Clarified that the image report counts eligible optimiser formats (not every static file), and documented that starter compositions use `og-image.jpg` only as a stand-in that must be replaced with genuine project imagery.
- Corrected the technical reference to consistently list SVG as an optimiser input and to distinguish image processing from LF normalisation of text static assets; added the explicit SVG row to the per-format behaviour table.
- Made `src/static/images/logo.svg` the canonical site logo across header, footer, Schema.org, tests and documentation. The dependency-free image optimiser now performs conservative SVG XML whitespace compaction in `dist/` only; it preserves path data, attributes, text-bearing content, comments, styles, namespaces, metadata and the original SVG format.
- Removed the obsolete theme-dependent sample-logo mechanism and its unused theme-preview SVG samples. This does not remove the canonical site logo: `src/static/images/logo.svg` remains the single brand logo. Theme changes affect stylesheet tokens and theme metadata only; they never inspect or modify `src/static/`. The starter brand asset contract is exactly one `favicon.ico`, `images/logo.svg`, `images/og-image.jpg` and `images/apple-touch-icon.png`.
- Clarified the documented ownership boundaries for `legible/resources/design/`, `docs/design/`, `src/css/site.css`, the reserved `src/design/overrides/` path and `dist/`. The override directory contains an explanatory README only: no loader, schema or precedence is implied. Aligned the accessibility references on the meaning of blocking `errors`, non-blocking `review_notes`, `--strict` and the separate `--prelaunch` sweep.
- The template's decorative body radial glow now has an explicit WCAG 2.2 AA audit. `accessibility.py` bounds every possible blend of `--glow-1`, `--glow-2` and `--bg` with a conservative per-channel luminance envelope, then requires all text foreground tokens to remain at least 4.5:1 from that envelope. Slightly refined the default/terminal glow and its informational text token. Unsupported gradient syntaxes and CSS background images still require visual review. Added regression tests for a failing glow stop and for unsupported-gradient fallback.
- Reorganised the repository around clear ownership boundaries without changing the design CLI: the shared themes, blueprints and compositions now live in `legible/resources/design/`; the catalogue guide and static previews live in `docs/design/`; project input remains in `src/`; tests stay in `tests/`; and `dist/` remains generated output only. Updated `design.py`, preview asset paths, tests, agent instructions and all catalogue references. `src/design/overrides/` is documented as a reserved extension point and is not loaded by the current engine.
- Updated the starter image contract to `favicon.ico`, `images/logo.svg`, `images/og-image.jpg` and `images/apple-touch-icon.png`; removed the unused SVG favicon reference, updated header/footer, Open Graph, Twitter and JSON-LD URLs, and read OG dimensions directly from JPEG SOF markers. Updated composition image placeholders and related tests.
- The size breakdown now includes optimised images. Invalid or mismatched image files are copied unchanged and reported rather than being rewritten or causing data loss.

### Added

- Address and opening hours in `site.json` (`street_address`, `postal_code`, `opening_hours`), published from that one source: the footer, `{{address}}` and `{{opening_hours}}` in pages, `{{postal_address}}` and `{{opening_hours_spec}}` as whole JSON-LD values in `entity.json`, and a "Contact and location" section in `llms.txt`. Wrong periods stop the build.
- Main-entity templates in `legible/resources/entity/` (`local-business`, `organization`, `person`, `software`) and `design.py entity <template> --type <SchemaType>`; each blueprint names its template and usual types.
- Each blueprint offers several real primary actions (`action_options`); `design.py plan --action <kind>` chooses the owner's, says which `site.json` keys can carry its route and warns when none is set. `--omit ID="reason"` lists the conditional sections left out. New action kinds: `call`, `order`, `register`, `demo`, `view-work`.
- The readiness report reminds once, without blocking, that many jurisdictions ask a business website for the legal name and a tax or registration number when the publisher's legal data is incomplete, with a pointer for Spain (LSSI) and the EU (2000/31/EC). It goes away when the legal notice is reviewed or marked not applicable.
- `phone_display` in `site.json`: the phone as visitors read it (`652 14 85 46`), while `tel:` keeps the E.164 number. The build stops if its digits are not those of `phone_e164`.
- The logo's `width` and `height` in the header and footer are read from the `viewBox` of `logo.svg` (markers `logo_header_width`, `logo_header_height`, `logo_footer_width`, `logo_footer_height`), so a square, wide or tall logo keeps its proportion without editing the partials. A logo without a `viewBox` is a build warning.
- The readiness report finds what an adapted site still publishes of the Legible website: whole sentences and titles of the base pages and the shipped logo, favicon, touch icon and social image, listed in `legible/resources/base/fingerprints.json`. It never looks for the word "legible" alone, which is ordinary Spanish and English.
- Every composition's `<section>` has its slug as `id`, and so does every section of the shipped home page (the hero is `id="hero"`), so `design.py add … --after hero` works without editing the page first.
- `PROJECT_MODE` environment variable (`starter` or `production`) that overrides `project_mode` in `site.json`, like `SITE_URL` overrides `site_url`. A host can build the repository as a production site without editing `site.json`, and one repository can serve several sites. The value ignores case and surrounding spaces (`PRODUCTION` works); an empty value counts as not set; an invalid one is a build error that names the variable; `production` still requires a real HTTPS URL.
- Added fresh-installation guidance and a final release-stabilization audit record, including the starter publication gate, dependency contract, filesystem boundaries and distribution checklist.
- Added `--no-minify` and `--allow-not-ready` to the readiness CLI. The latter is for local development orchestration only: it does not change the displayed `NOT READY` state and never masks technical or strict-mode failures.
- Added `python3 legible/check_site.py --readiness`, a unified report that builds once, runs the generated-output validator once, and combines build, SEO/site integrity, automated accessibility, publication, identity, conversion, content and legal-review results. It supports human-readable and JSON output, strict warning promotion, and explicitly documents that READY is not legal, SEO-ranking or full accessibility certification.
- Added `legible/readiness.py` and `docs/READINESS.md`; split the existing validator result into SEO/site-integrity and accessibility sections without changing the legacy `run_checks()` tuple API or duplicating validation rules.
- Added readiness integration tests covering all three final states, legal review pending, build failure, strict warnings, optional source-only pages, JSON output, validator single-pass behaviour and legacy API compatibility.
- Added `python3 legible/check_site.py --legal-review`, a standard-library source inventory for legal-page state, legal identity/contact availability and code indicators for forms, cookies/browser storage, analytics, tag managers, maps, video embeds, advertising pixels, form/email marketing/payment/chat providers and externally loaded resources. Its output explicitly distinguishes source indicators from confirmed data practices and is not a legal-compliance verdict.
- Added `docs/LEGAL_REVIEW.md` and the legal-review hand-off in `docs/PROJECT_INTAKE.md`, covering responsible-party data, actual processing purposes and categories, lawful bases, recipients/processors, transfers, retention, rights, security and human/professional review.
- Added per-page `publish: false` support to the build. Excluded drafts and reusable references remain in `src/pages/` but are not copied to `dist/`, sitemap, or `llms.txt`; existing pages remain published by default, while the home page and 404 page cannot be excluded. The starter `example/` page is now source-only, and the default navigation/home page no longer links to it. Published HTML links, navigation, canonical/social URLs and JSON-LD page references to excluded routes are reported as build errors. Added regression tests and updated publication, authoring, prelaunch and contributor guidance.
- Expanded the adaptive `legible start` intake guide to 23 project types with separate open-ended sector/activity, secondary characteristics, audience/scope, goals and conversion routes. The two-round interview uses at most eight initial questions, gathers audience, scope, primary goal and conversion method, asks only applicable type-specific details, and gives ZIP/document/URL/image quick starts a shared evidence and confirmation process. Documented existing-blueprint mapping, Schema.org selection, legal-data completeness levels, and the static-site limitations for directories and publications without adding a parallel project configuration or changing the site data schema. Updated the agent workflow, README, technical reference and design skill to point to `docs/PROJECT_INTAKE.md`.
- Centralised WCAG colour accessibility in `legible/accessibility.py`: one dependency-free contrast engine owns 32 fixed semantic token pairs plus theme-specific `.dark-band` checks. It enforces 4.5:1 for all text roles and 3:1 for functional graphics, boundaries and icons; composes alpha colours over known opaque backdrops; compares unrounded ratios; and fails closed on missing, duplicate or unresolvable required tokens. Theme application audits the complete candidate stylesheet transactionally; `build.py` blocks inaccessible source CSS before touching `dist/`, even with `--no-validate`; the normal `check_site.py` path independently audits generated CSS; the documented two-layer body radial glow is checked using a conservative RGB luminance envelope, while unsupported gradients/background images remain visual-review notes. The WhatsApp float now uses darker green tokens and an explicit white icon. Added calculation, regression, transaction and build-gate tests, with the same audit reused across the 12-theme/20-composition catalogue; synchronised the user guide, technical reference, agent instructions, design catalogue and contribution workflow. This is a colour-system guardrail, not a full WCAG conformance certification.
- Expanded the design catalogue to twelve themes (`noir`, `swiss`, `mediterranean`, `estate`, `play` added), ten page blueprints (`real-estate`, `clinic`, `education`, `events`, `saas` added) and twenty compositions (`team`, `comparison`, `metrics`, `features`, `cta-band`, `specifications`, `timeline`, `testimonials`, `location`, `before-after` added). This gives site authors a wider set of visual identities, goal-led page structures and reusable semantic sections while keeping the same small static-site engine. Each theme has a static preview; every composition is covered by a blueprint use case; and the full catalogue is exercised by theme, composition, blueprint and strict-build tests. No visual browser audit or runtime dependency was introduced.
- Unified AI design hand-off: added the read-only `design.py plan BLUEPRINT [--theme NAME] [--format text|json]` command, which resolves a validated blueprint, default/overridden theme and ordered composition guidance into one text or JSON contract. Updated `AGENTS.md`, `README.md`, `DOCUMENTATION.md`, `docs/design/README.md` and `SKILLS.md` to use the same selection precedence and authoring workflow; added CLI, consistency and read-only tests. The owner's confirmed brand direction outranks blueprint suggestions; conditional sections remain evidence-led.
- Three original themes (`atelier`, `cobalt`, `coast`) broaden the catalogue to seven visual directions. Each declares the complete base token contract, keeps the same contrast/accessibility checks and customises the shared components without adding dependencies, downloaded fonts, JavaScript or motion. Twelve static preview pages plus an index are available under `docs/design/previews/`; each loads the real base stylesheet and theme overlay. Blueprint theme suggestions now include the new options where appropriate.
- Page blueprints: added five validated, read-only page plans (`local-service`, `hospitality`, `professional`, `product-showcase`, `portfolio`) with audience, primary goal/action, theme suggestions, ordered sections and inclusion/omission conditions. `design.py blueprint list|show|validate` exposes the catalogue; the AI workflow now selects and adapts a blueprint before choosing compositions. Blueprints are planning guides, not HTML templates, and never write project files.
- Design catalogue hardening: `design.py add` can insert a composition before or after the section containing a unique HTML id (`--before ID` / `--after ID`), while the default position before `</main>` is unchanged. Inserted catalogue HTML carries a `SAMPLE COPY` marker until the author replaces the sample content and removes the marker. Theme metadata is checked before any write, page targets are restricted to `src/pages/`, and multi-file writes are staged with rollback on I/O failure.
- Themes and section compositions, so that sites built with `legible` do not all look the same. `legible/design.py` (standard library only, writes only inside `src/`) applies a theme (`theme NAME`, reversible: `theme terminal` gives back the base byte for byte) and adds or removes a section composition (`add NAME [--page PAGE]`, `remove NAME`, `list`). The original catalogue originally held four themes (`terminal`, the default, `orchard`, `desk`, `sticker`) and ten compositions (`statement`, `split`, `facts`, `steps`, `price-list`, `gallery`, `letter`, `quote`, `faq`, `link-list`). Theme changes update the stylesheet and colour metadata only; project brand assets under `src/static/` are never inspected or modified. System fonts only, no JavaScript, no motion. The idea comes from Hallmark (`/hallmark`, MIT); the implementation is `legible`'s own (see `NOTICE`).
- `tests/test_design.py`: the stylesheet, accessibility and smoke tests of the base run again on every theme with every composition, each composition builds alone under the strict validator, and the tool is checked for reversibility.
- Added `legible/images.py`, a dependency-free, lossless static-image optimiser integrated into every build. It recursively scans `src/static/` for PNG, JPG/JPEG, WebP and SVG, writes only smaller validated candidates to the same paths in `dist/`, and never changes source files, dimensions, extensions, formats, pixel quality or metadata. PNG gets scanline filter selection, Adam7 support, a DEFLATE strategy search and lossless recompression of compressed ICC/text ancillary metadata using Python's standard-library `zlib`; SVG gets conservative XML whitespace compaction that preserves path data, attributes, text, comments, styles and metadata; JPEG gets safe duplicate DQT/DHT table and post-EOI cleanup; WebP gets RIFF extent validation and trailing-byte cleanup. JPEG/WebP payloads are never re-encoded or falsely reported as compressed. Atomic image outputs receive public static-file permissions (`0644`) rather than temporary-file permissions. The build reports scanned/optimised/unchanged/skipped assets and byte savings. Added focused tests for pixel equivalence, format parsing, nested discovery, source preservation and build integration.

### Fixed

- The 404 page and `llms.txt` no longer describe Legible on an adapted site: the 404 is built from interface texts in the site's language (`ui_not_found_*`) and `llms.txt` from `site.json` and the page list.
- The floating WhatsApp button no longer covers the last links of the footer: the footer keeps that space free when the button exists.
- Report boxes keep one blank column before the right border, so a line that fills the width no longer touches it.
- The engine test suite no longer uses `src/` as its fixture. After `legible start` replaced the Legible website with a real site, hundreds of tests checked that site against the Legible website's expectations and the Verify step of `AGENTS.md` could never pass. The tests now copy `tests/starter-src/`, a frozen copy of the starter that a test keeps identical to `src/` while `src/` is still the base, and `tests/test_adapted_sites.py` builds, validates and reports on nine different generated sites (blueprints, themes, Spanish and English, starter and production, legal pages published, translated, drafted or removed, every combination of phone and WhatsApp, and square, wide and tall logos).
- The starter readiness report describes the site it is given: the Legible-website paragraph appears only for the shipped base, "No public domain has been assigned" only without a domain, and published legal pages are listed with their review tasks instead of being called unpublished drafts.
- The readiness text report no longer crashes with `AttributeError` when the build fails; build errors are printed.
- Legal pages are found by a new `legal_page` front-matter key (`legal-notice`, `privacy-policy`, `cookie-policy`), so a site can translate their routes (`/aviso-legal/`, `/privacidad/`, `/cookies/`). Without the key, the inventory falls back to the English folder names, as before.

- Hardened build-output cleanup against existing project directories, destination symlinks and unsafe path traversal; source symlinks in page/static trees are rejected before destructive output preparation.
- Hardened theme and composition writes against symlinked project paths, and changed page generation to stage unique temporary files while preserving existing file permissions.
- Display non-zero optimisation savings below the one-decimal reporting threshold as `<0.1%` (and tiny size increases as `>-0.1%`) instead of rounding a real change to `0.0%`.
- Allowed the local development readiness bypass to tolerate non-strict validator `REVIEW` warnings while continuing to block technical `FAIL` results and warnings promoted to failures by strict mode.
- Added wrapper-specific `build.sh --help` output so documented options match the wrapper's actual argument syntax (`--minify true|false`, `--out` and readiness-only options).
- Made the standalone image optimiser require an explicit `--out` directory. Its mirror-publication behaviour replaces the destination, so an implicit `dist/` default could otherwise replace a complete built site with static assets only. Added a regression test proving that a no-output invocation cannot touch an existing `dist/`.
- Made the normal build reject symbolic links inside `src/static/` rather than following them outside the project; added a regression test and documented the static-asset boundary.
- Corrected the build report's `Total Size` to count every regular file in the published `dist/` tree. Renamed the HTML/CSS/optimised-image subtotal to `CONTENT` so it cannot be confused with the full deployment size.
- Made the standalone image-tree optimiser publish from a staging directory, replace stale destination files on success and preserve the previous output if copying or optimisation fails.
- Kept unittest's live progress dots and summary visible while capturing stdout generated by temporary fixture builds, preventing fixture reports from appearing between test progress and the real build report. If tests fail, captured stdout is saved to a temporary diagnostic log; tracebacks and stderr diagnostics remain visible in the terminal.
- `legible/build.sh` is executable again (`./legible/build.sh` failed with "Permission denied"); a test checks the mode recorded in Git.
- `check_site.py` resolves its default `--dir` from the project at call time. Before, a caller that pointed it at another project (the readiness tests do) built that project into the repository's own `dist/`.
- In a starter preview, where every page is `noindex`, `llms.txt` says that no page is indexable yet instead of publishing an empty section.

## [1.0.2] - 2026-12-07

### Fixed

- `build.py --help` and `-h` print the usage with every option and exit 0; before, they failed as an unknown argument. An unknown argument still fails with a clear message and exit 1.

## [1.0.1] - 2026-12-06

### Fixed

- The JSON-LD block escapes `<` as `\u003c`, so a value in `site.json` or `entity.json` that contains `</script>` can no longer close the block and inject HTML.
- The test suite runs on Python 3.10, the declared minimum: it used `TestCase.enterContext`, which exists only from Python 3.11, so 130 tests failed with `AttributeError` there.

## [1.0.0] - 2026-12-04

First stable release. `legible` is a small static-site generator for a site with one main entity (a business, a project or a person): Python standard library only, no client-side JavaScript, Schema.org JSON-LD, `sitemap.xml`, `robots.txt` and `llms.txt`, and a strict validator that fails the build on anything it would publish broken. From this version on, the contract described in `CONTRIBUTING.md` follows Semantic Versioning.

Compared with the last development milestone (0.2.0), the project was restructured into a smaller, general base. The main changes follow.

### Added

- `legible/new_page.py`: creates a page, article or guide from a JSON file (`--template`, `--dry-run`, `--section`, `--date`, `--root`). It checks everything before writing, never overwrites, writes atomically, undoes a half-finished write, and adds the page to its section index between `<!-- legible:list -->` markers, newest first. It writes only to `src/pages/`.
- Menus from `nav` and `legal_nav` in `site.json` (`{{nav}}`, `{{footer_nav}}`, `{{legal_nav}}`), with flat CSS classes (`.site-nav`, `.nav-list`, `.nav-sub`, `.nav-link`, `.nav-sublink`, `.nav-action`).
- Page markers `{{page_url}}`, `{{page_updated}}`, `{{page_title}}` and `{{page_description}}`; every text of `site.json` is a marker, resolved in one pass.
- Interface texts in one `UI` table (`en`, `es`), published as `{{ui_*}}` and rewordable with `ui` in `site.json`.
- Optional contact channels: `{{contact_methods}}`, `{{footer_contact}}`, `{{whatsapp_float}}`; nothing is published for a channel that is empty.
- `site.json` keys `site_description`, `theme_color`, `legal_*` and `country_code`.
- `python3 legible/build.py --all`: the whole pipeline (build, strict validation, pre-launch notice), honouring `SITE_URL`, `CSS_MINIFY` and `CHECK_STRICT`. `build.sh` is a thin wrapper and `run_all.py` no longer needs bash.
- `check_site.py --prelaunch`: lists every example value left (exit 1 while there is any) and honours `SITE_URL` / `--site-url`.
- Build report with branch, commit and commit subject (`unknown` when Git metadata is unavailable).
- Design tokens: `--header-h`, radius scale `--r-sm` / `--r-md` / `--r-lg`, z-index tokens, `--logo-ratio`; four documented breakpoints (640 / 768 / 960 / 1100); card component; 44 px touch targets; `forced-colors` support for the menu button.
- Test suite of 450 tests that runs in process in about 10 seconds: engine, site, validator rule table (R01–R95) with a golden output and a mutation check, CSS contrast and token checks, and the page generator.
- `CONTRIBUTING.md`: Git workflow, commit messages, what the version number protects and the release process.
- The version of `legible` lives in `__version__` in `legible/common.py` and appears in the build report (`Legible Version`); a test keeps it equal to the latest release of this changelog.
- The layout publishes `<meta name="generator" content="legible">` (with no version). A site that prefers not to say it removes that line from `src/layout.html`.

### Changed

- **Breaking:** a page that uses `{{contact_email}}` while `contact_email` is empty is a build error that names the page.
- **Breaking:** a project with its own header partial must give its `<nav>` the class `site-nav`.
- **Breaking:** settings that were removed (`generated_content`, `sitemap_base_order`, …) are build errors that name their replacement.
- **Breaking:** Python 3.10 or newer is required (`MIN_PYTHON` in `legible/common.py`).
- `build.py` and `check_site.py` are split into small functions (cyclomatic complexity ≤ 10) around a `Site` object (`build.load_site(root)`); functions raise `BuildError` instead of exiting. The output in `dist/` and the validator messages are unchanged by the refactor (checked with golden files).
- The sample site is Home, Example page, Contact, Legal notice, Privacy policy, Cookie policy and 404.
- `AGENTS.md` (commands `legible start` / `continue` / `help`, a two-round interview, quick start), `README.md` and `DOCUMENTATION.md` rewritten.
- CSS helper classes named by function (`.page-note`, `.lead-follow`).
- Comments and docstrings in `legible/` and `tests/` describe the code as it is, with no references to internal plans or phases. No change in behaviour.
- The licence names 2026 as its year.

### Removed

- Guides, blog, collections, `lead_strip` and the home resources section.
- The "services business" machinery: offers, categories, served cities, `geo` tags, `texts.json`, `target_audience`, `price_range`.
- `generated_content`, `locale_overrides`, `DEFAULT_TEXTS`, `months`, `long_date`, `project_stage`, `FLOW_OFF.lock`, `SITE_PLAN.md` and the `legible flow on/off` commands.
- Sample pages `services/`, `pricing/`, `about/` and `featured-action/`; 27 unused CSS classes and their tokens.

### Fixed

- The validator reports malformed JSON-LD (a root that is a list or `null`, an `@id`, `@type`, `name` or FAQ text with the wrong type, …) as a message instead of crashing; a fuzz pass of 275 cases produces no traceback.
- A template with no main node says `no main node` and names the expected `@id`.
- An explicit `null` in `site.json` or in a FAQ JSON-LD no longer crashes the build.
- Unclosed attribute quotes or `<script>` / `<style>` tags are reported with the tag and line.
- The header height, anchor offset and mobile menu panel now share one value (they were 131, 120 and 110 px).
- The tests no longer fail once a real site lives in `src/`: the checks that only make sense on the pristine base skip themselves.

## [0.2.0] - 2026-10-30

Development milestone, never tagged (labelled `1.1.0` in earlier copies of this file). It introduced the AI workflow; most of it was removed before 1.0.0.

- **Added:** `legible start` / `continue` / `help` commands, `SITE_PLAN.md` phase plans, `project_stage`, `FLOW_OFF.lock`, a fast start from a URL or images, engine mode announced in the AI's messages.
- **Added:** `generated_content.locale_overrides`, a validator warning for sample-domain URLs, the `{{page_title}}` / `{{page_description}}` markers, `find_broken_markup` and a main node of any Schema.org `@type`.
- **Changed:** `build()` split into small steps with no behaviour change; the golden test of `dist/` was removed.
- **Breaking:** `legible/locales/*.json` were replaced by `DEFAULT_TEXTS` in `build.py`.
- **Fixed:** safer escaping of card labels, optional contact data, sample values no longer published silently.

## [0.1.0] - 2026-10-25

First development milestone, never tagged (labelled `1.0.0` in earlier copies of this file): a static-site generator in the Python standard library with no client-side JavaScript; business facts in `site.json`, `entity.json` and `texts.json` propagated through `{{markers}}`; HTML, CSS, JSON-LD, `sitemap.xml`, `robots.txt` and `llms.txt`; a strict validator; `build.sh`, `dev.py` and `run_all.py`; English and Spanish texts; an 11-page sample site and 130 tests.

---

## How to add an entry

1. Write changes under `[Unreleased]` as you make them, grouped under `### Added`, `### Changed`, `### Deprecated`, `### Removed`, `### Fixed` or `### Security`. Omit empty groups. One line per change, written for someone who uses `legible`, not for someone who reads the diff.
2. Prefix a breaking change with `**Breaking:**` and say what a site must change.
3. To release, follow "Releasing a version" in [`CONTRIBUTING.md`](CONTRIBUTING.md#releasing-a-version).

[Unreleased]: https://github.com/angelmaturana/legible/compare/v2.0.0...HEAD
[2.0.0]: https://github.com/angelmaturana/legible/compare/v1.0.2...v2.0.0
[1.0.2]: https://github.com/angelmaturana/legible/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/angelmaturana/legible/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/angelmaturana/legible/releases/tag/v1.0.0
