# Changelog

All notable changes to `legible` are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/). The public contract that a version number protects is described in [`CONTRIBUTING.md`](CONTRIBUTING.md#what-the-version-number-protects): a change that makes a site which used to build stop building is a MAJOR change and is marked **Breaking**.

## [1.1.0] - 2026-12-12

### Added

- Added `legible/images.py`, a dependency-free, lossless static-image optimiser integrated into every build. It recursively scans `src/static/` for PNG, JPG/JPEG, WebP and SVG, writes only smaller validated candidates to the same paths in `dist/`, and never changes source files, dimensions, extensions, formats, pixel quality or metadata. PNG gets scanline filter selection, Adam7 support, a DEFLATE strategy search and lossless recompression of compressed ICC/text ancillary metadata using Python's standard-library `zlib`; SVG gets conservative XML whitespace compaction that preserves path data, attributes, text, comments, styles and metadata; JPEG gets safe duplicate DQT/DHT table and post-EOI cleanup; WebP gets RIFF extent validation and trailing-byte cleanup. JPEG/WebP payloads are never re-encoded or falsely reported as compressed. Atomic image outputs receive public static-file permissions (`0644`) rather than temporary-file permissions. The build reports scanned/optimised/unchanged/skipped assets and byte savings. Added focused tests for pixel equivalence, format parsing, nested discovery, source preservation and build integration.
- Updated the starter image contract to `favicon.ico`, `images/logo.svg`, `images/og-image.jpg` and `images/apple-touch-icon.png`; removed the unused SVG favicon reference, updated header/footer, Open Graph, Twitter and JSON-LD URLs, and read OG dimensions directly from JPEG SOF markers. Updated composition image placeholders and related tests.

### Changed

- The size breakdown now includes optimised images. Invalid or mismatched image files are copied unchanged and reported rather than being rewritten or causing data loss.

## [Unreleased]

### Changed

- Corrected the technical reference to consistently list SVG as an optimiser input and to distinguish image processing from LF normalisation of text static assets; added the explicit SVG row to the per-format behaviour table.
- Made `src/static/images/logo.svg` the canonical site logo across header, footer, Schema.org, tests and documentation. The dependency-free image optimiser now performs conservative SVG XML whitespace compaction in `dist/` only; it preserves path data, attributes, text-bearing content, comments, styles, namespaces, metadata and the original SVG format.

### Added

- Centralised WCAG colour accessibility in `legible/accessibility.py`: one dependency-free contrast engine owns 32 fixed semantic token pairs plus theme-specific `.dark-band` checks. It enforces 4.5:1 for all text roles and 3:1 for functional graphics, boundaries and icons; composes alpha colours over known opaque backdrops; compares unrounded ratios; and fails closed on missing, duplicate or unresolvable required tokens. Theme application audits the complete candidate stylesheet transactionally; `build.py` blocks inaccessible source CSS before touching `dist/`, even with `--no-validate`; the normal `check_site.py` path independently audits generated CSS; the documented two-layer body radial glow is checked using a conservative RGB luminance envelope, while unsupported gradients/background images remain visual-review notes. The WhatsApp float now uses darker green tokens and an explicit white icon. Added calculation, regression, transaction and build-gate tests, with the same audit reused across the 12-theme/20-composition catalogue; synchronised the user guide, technical reference, agent instructions, design catalogue and contribution workflow. This is a colour-system guardrail, not a full WCAG conformance certification.

- Expanded the design catalogue to twelve themes (`noir`, `swiss`, `mediterranean`, `estate`, `play` added), ten page blueprints (`real-estate`, `clinic`, `education`, `events`, `saas` added) and twenty compositions (`team`, `comparison`, `metrics`, `features`, `cta-band`, `specifications`, `timeline`, `testimonials`, `location`, `before-after` added). This gives site authors a wider set of visual identities, goal-led page structures and reusable semantic sections while keeping the same small static-site engine. Each theme has a static preview; every composition is covered by a blueprint use case; and the full catalogue is exercised by theme, composition, blueprint and strict-build tests. No visual browser audit or runtime dependency was introduced.

- Unified AI design hand-off: added the read-only `design.py plan BLUEPRINT [--theme NAME] [--format text|json]` command, which resolves a validated blueprint, default/overridden theme and ordered composition guidance into one text or JSON contract. Updated `AGENTS.md`, `README.md`, `DOCUMENTATION.md`, `docs/design/README.md` and `SKILLS.md` to use the same selection precedence and authoring workflow; added CLI, consistency and read-only tests. The owner's confirmed brand direction outranks blueprint suggestions; conditional sections remain evidence-led.
- Three original themes (`atelier`, `cobalt`, `coast`) broaden the catalogue to seven visual directions. Each declares the complete base token contract, keeps the same contrast/accessibility checks and customises the shared components without adding dependencies, downloaded fonts, JavaScript or motion. Twelve static preview pages plus an index are available under `docs/design/previews/`; each loads the real base stylesheet and theme overlay. Blueprint theme suggestions now include the new options where appropriate.

- Page blueprints: added five validated, read-only page plans (`local-service`, `hospitality`, `professional`, `product-showcase`, `portfolio`) with audience, primary goal/action, theme suggestions, ordered sections and inclusion/omission conditions. `design.py blueprint list|show|validate` exposes the catalogue; the AI workflow now selects and adapts a blueprint before choosing compositions. Blueprints are planning guides, not HTML templates, and never write project files.

- Design catalogue hardening: `design.py add` can insert a composition before or after the section containing a unique HTML id (`--before ID` / `--after ID`), while the default position before `</main>` is unchanged. Inserted catalogue HTML carries a `SAMPLE COPY` marker until the author replaces the sample content and removes the marker. Theme metadata is checked before any write, page targets are restricted to `src/pages/`, and multi-file writes are staged with rollback on I/O failure.
- Themes and section compositions, so that sites built with `legible` do not all look the same. `legible/design.py` (standard library only, writes only inside `src/`) applies a theme (`theme NAME`, reversible: `theme terminal` gives back the base byte for byte) and adds or removes a section composition (`add NAME [--page PAGE]`, `remove NAME`, `list`). The original catalogue originally held four themes (`terminal`, the default, `orchard`, `desk`, `sticker`) and ten compositions (`statement`, `split`, `facts`, `steps`, `price-list`, `gallery`, `letter`, `quote`, `faq`, `link-list`). Theme changes update the stylesheet and colour metadata only; project brand assets under `src/static/` are never inspected or modified. System fonts only, no JavaScript, no motion. The idea comes from Hallmark (`/hallmark`, MIT); the implementation is `legible`'s own (see `NOTICE`).
- `tests/test_design.py`: the stylesheet, accessibility and smoke tests of the base run again on every theme with every composition, each composition builds alone under the strict validator, and the tool is checked for reversibility.

### Changed

- Removed the obsolete theme-dependent sample-logo mechanism and its unused theme-preview SVG samples. This does not remove the canonical site logo: `src/static/images/logo.svg` remains the single brand logo. Theme changes affect stylesheet tokens and theme metadata only; they never inspect or modify `src/static/`. The starter brand asset contract is exactly one `favicon.ico`, `images/logo.svg`, `images/og-image.jpg` and `images/apple-touch-icon.png`.
- Clarified the documented ownership boundaries for `legible/resources/design/`, `docs/design/`, `src/css/site.css`, the reserved `src/design/overrides/` path and `dist/`. The override directory contains an explanatory README only: no loader, schema or precedence is implied. Aligned the accessibility references on the meaning of blocking `errors`, non-blocking `review_notes`, `--strict` and the separate `--prelaunch` sweep.
- The template's decorative body radial glow now has an explicit WCAG 2.2 AA audit. `accessibility.py` bounds every possible blend of `--glow-1`, `--glow-2` and `--bg` with a conservative per-channel luminance envelope, then requires all text foreground tokens to remain at least 4.5:1 from that envelope. Slightly refined the default/terminal glow and its informational text token. Unsupported gradient syntaxes and CSS background images still require visual review. Added regression tests for a failing glow stop and for unsupported-gradient fallback.
- Reorganised the repository around clear ownership boundaries without changing the design CLI: the shared themes, blueprints and compositions now live in `legible/resources/design/`; the catalogue guide and static previews live in `docs/design/`; project input remains in `src/`; tests stay in `tests/`; and `dist/` remains generated output only. Updated `design.py`, preview asset paths, tests, agent instructions and all catalogue references. `src/design/overrides/` is documented as a reserved extension point and is not loaded by the current engine.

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

[Unreleased]: https://github.com/angelmaturana/legible/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/angelmaturana/legible/compare/v1.0.2...v1.1.0
[1.0.2]: https://github.com/angelmaturana/legible/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/angelmaturana/legible/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/angelmaturana/legible/releases/tag/v1.0.0
