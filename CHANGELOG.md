# Changelog

All notable changes to `legible` are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/). The public contract that a version number protects is described in [`CONTRIBUTING.md`](CONTRIBUTING.md#what-the-version-number-protects): a change that makes a site which used to build stop building is a MAJOR change and is marked **Breaking**.

## [Unreleased]

## [3.1.0] - 2026-12-30

The included `wrangler.toml` no longer turns on the `*.workers.dev` address, and the report warns when a site depends on it. The engine builds the same pages as 3.0.1, and a site that does not replace its own `wrangler.toml` has nothing to change.

### Added

- The report warns, without failing, when `site_url` is a `*.workers.dev` address and `wrangler.toml` turns it off with `workers_dev = false`.

### Changed

- `wrangler.toml` sets `workers_dev = false`: on Cloudflare Workers the site is only reachable at the domain connected to it. If your site uses its `*.workers.dev` address, keep `workers_dev = true` in your copy when you update.

### Documentation

- The official website, [legible.tirolibre.org](https://legible.tirolibre.org/), is linked from `README.md`, `DOCUMENTATION.md` and `docs/INSTALLATION.md`, and `legible help` gives it.
- `docs/COMPATIBILITY.md` and `docs/RELEASE_AUDIT.md` give the result of the current test suite.

## [3.0.1] - 2026-12-30

Small corrections found while moving eight real sites to 3.0.0. No site has to change and the published pages are the same.

### Fixed

- `run_all.py` no longer says that the tests of a site pass when it finds none in `tools/tests/`. On Python 3.10 and 3.11 a file with loose `test_...` functions, in the style of pytest, counted as passed without running.
- The legal review says `not recorded` when a page has no `legal_review`, instead of `invalid status: not recorded`.

### Documentation

- What to replace when Legible is updated is said in one place, and now includes `docs/` and the guides of the root: "Updating an existing project" in `docs/INSTALLATION.md`.
- `docs/SITE_CODE.md` explains that what `tools/after_build.py` adds is not minified, which elements to use to mark a place, how to list a script that imports others and how to write the tests of the site.
- `docs/COMPATIBILITY.md` and `docs/RELEASE_AUDIT.md` give the result of the current test suite.

## [3.0.0] - 2026-12-29

Each site has a place of its own for its code, outside the engine, so updating Legible means replacing the engine and losing nothing. It is a MAJOR version because a principle changes: Legible still adds no JavaScript, but a script that the owner asks for is now declared instead of only warned about. No site that built with 2.6.0 and an unmodified engine has to change. See [`docs/SITE_CODE.md`](docs/SITE_CODE.md).

### Added

- `tools/after_build.py`: a program of the site that the build runs on the finished files, before publishing and validating them. If it fails, the build fails and `dist/` stays as it was. The development server also watches `tools/`.
- `site_code` in `site.json`: the scripts that the owner asked for, each with its reason. The readiness report shows them in one line instead of one task per script. Scripts that are not listed, of another host or written in the page are still tasks.
- `run_all.py` runs the tests of the site from `tools/tests/`, after the build.
- `min_words_by_path` in `site.json`: a lower word minimum for pages that are short by nature, such as `{"/listings/": 80}`.
- `compact_images.py`: leaves the PNGs of `src/static/` compact once and records them, so that the build does not work them out again. A site with 36 social images went from about four minutes to four seconds.

### Changed

- Principle 2 of [`DOCUMENTATION.md`](DOCUMENTATION.md#principles): code that the owner asks for is allowed under the rules of `docs/SITE_CODE.md`. The assistant still never proposes it.
- `CONTRIBUTING.md`: a change to one of the principles is a MAJOR version.

## [2.6.0] - 2026-12-29

Fixes for small faults in edge cases, among them a `calc()` that broke only in the published site. A site built with 2.5.0 needs no change; one whose phone is written without `+` gets a new conditional task, which does not block publication.

### Added

- `--readiness` and `--prelaunch` list, as a conditional task, a `phone_e164` or `whatsapp_e164` without `+` and country code: `612 345 678` is published as a number in Australia. It never makes a build fail; a site that has one goes from `READY` to `READY WITH REVIEW` until the `+` is added.

### Fixed

- The minified stylesheet keeps the spaces around `+` in a `calc()`, `min()`, `max()` or `clamp()` with parentheses inside parentheses. Without them the browser ignored the declaration, only in the published site.
- A file that is not saved as UTF-8 stops the build with its name and what to do, instead of an internal error. A UTF-8 file with the invisible mark (BOM) that some Windows programs add is read like any other.
- The development server no longer stops answering while a browser keeps an idle connection open, and a busy port gives a message that mentions `--port`.
- The validator finds the file of an address with encoded characters, such as `/images/my%20photo.jpg`, instead of reporting it as missing.
- A text with `</script>` in the JSON-LD stays escaped when the page is minified. Before, a correct site failed.
- Spaces after the `---` lines of the front matter, or before a colon (`publish : false`), are read the same by the build and by the legal review.
- An `updated` date in another format, such as `29/12/2026`, is reported as an invalid date, not as a missing one.
- `design.py` accepts a relative `--root` in every command; `header`, `add` and others wrote the change and then ended with an internal error.

## [2.5.0] - 2026-12-29

The audit sees colours and focus outlines it used to miss, one page can hold every legal text, and two errors say what to do. A site built with 2.4.0 needs no change, unless it publishes a dish at the sample price `0,00 €`: that now blocks publication.

### Added

- `--readiness` and `--prelaunch` list, as conditional tasks, each colour written outside `:root` in `src/css/site.css`, which the contrast audit cannot see, and every rule that removes the focus outline (`outline: none` or `0`), with the selector and the line. They never make a build fail, not even with `--strict`; a site that has one goes from `READY` to `READY WITH REVIEW` and its accessibility from `PASS` to `REVIEW`. `--format json` gains `findings` inside `accessibility`.
- One page can hold the legal notice, the privacy policy and the cookie policy: `legal_page` takes several kinds separated by commas (`legal_page: legal-notice, privacy-policy, cookie-policy`). The page counts for each one, and the check that the privacy policy names WhatsApp and other third-party channels reads it. Before, the other two were reported as missing.

### Fixed

- `--readiness` and `--prelaunch` block a page that publishes a dish of the `hospitality` menu at the sample price `0,00 €` after its `data-sample` mark was deleted. Real prices such as `10,00 €`, and `0,00 €` anywhere else, are not reported.
- The error of a link with an empty `href` names the usual cause, a `{{whatsapp_link}}` without `whatsapp_e164` in `site.json`, and what to do. The validator fails in the same cases as before.
- A translucent `--bg-header`, or any other surface that has to be opaque, gives one error that asks for an opaque colour, instead of one per pair of colours ("translucent but no backdrop was specified"). The build stops in the same cases as before.

## [2.4.0] - 2026-12-29

The day sign keeps up with the opening hours, a misspelt key in a page is pointed out, and a failed build no longer spoils the previous one. A site built with 2.3.1 needs no change.

### Added

- The marker `{{opening_week}}` prints `opening_hours` as the seven days of a door sign, and the `hospitality` look writes it instead of fixed text: a later change of hours in `site.json` reaches the sign. A page made before keeps its fixed days: put `{{opening_week}}` in place of the `<li>` of `<ul class="ho-week">`. While a day has no hours and `opening_hours_closed` is not `true`, the audit asks to confirm that it is closed.
- `--readiness` and `--prelaunch` list, as a conditional task, a front matter key that looks like a misspelt one, such as `publsh: false`, which publishes a draft. It never makes a build fail, and a key of your own that resembles none is not listed.

### Fixed

- A build that fails no longer leaves `dist/` half made, without its home page: the site is made in a temporary folder and replaces the previous one only when it is complete. A site that is complete but fails the validator still replaces it.

## [2.3.1] - 2026-12-29

Fixes only: ordinary words that blocked publication, and an address and a phone label that stayed old in the looks. A site built with 2.3.0 needs no change.

### Fixed

- `--readiness` and `--prelaunch` no longer block a site because a text contains "XX", such as "siglo XX" or "talla XXL". The example country is now looked for only in `country_code` of `site.json` and in `addressCountry` of the published JSON-LD.
- A page in Spanish can say "TODO INCLUIDO": the word no longer blocks publication or gives a warning. `TODO:`, `TODO(`, `[TODO` and `[CONFIRM` still count as pending notes, and in any other language nothing changes.
- The looks write the address (`hospitality`, `clinic`) and the label that a screen reader says for the large phone (`local-service`) as markers, so a later change in `site.json` reaches the page. A page made before keeps its fixed text: put `{{street_address}}` or `{{phone_display}}` in its place.
- On a console that is not UTF-8 (ASCII, Latin-1) the commands print `?` for a character it does not have, instead of stopping with an internal error.
- The tests no longer fail on a site that has its own `README.md` or `CHANGELOG.md`, or no changelog.

## [2.3.0] - 2026-12-25

A readiness report that reads well in any log: plain text, what the build saved and the environment variables in use.

### Added

- The readiness report (`build.sh`, `run_all.py`, `check_site.py --readiness`) says how much the build saved: HTML, CSS and images, before and after. It also shows the total size, the page count and the commit.
- The same report lists every environment variable Legible reads, the value in use and where it comes from: the environment, `site.json`, the command line, Git or the default. No other variable is ever listed, and a user or password inside `SITE_URL` is hidden. A `CSS_MINIFY` or `CHECK_STRICT` that is neither `TRUE` nor `FALSE` (such as `0` or `no`) is pointed out: it still counts as `TRUE`.
- `check_site.py --readiness --env-defaults` takes `CSS_MINIFY` and `CHECK_STRICT` from the environment, as `build.sh` does. `--format json` gains `source`, `environment` and, inside `build`, `sizes`, `images`, `total_bytes` and `minified`.
- The readiness report starts with the logo in basic characters, draws a bar for what each kind of content saved, and counts its `OK`, `WARN` and `KO`.

### Changed

- Every terminal report is plain text without a frame, so it stays aligned in the log of a hosting panel. Every section has the same three columns: status (`[OK]`, `[WARN]` or `[KO]`), label and value. The report starts with a summary, lists places with the same problem once, writes each value in one line without a maximum width, and ends with a `RESULT` section.
- `check_site.py` lists the warnings also when they do not make it fail; before, it said "No issues".
- `run_all.py` prints one report instead of two; `check_site.py --readiness --show-build-report` still adds the one of the build.

### Removed

- The `LEGIBLE_ASCII` variable: without a frame there is nothing to replace. On a console that is not UTF-8 the symbols of the report are still plain ASCII.

## [2.2.0] - 2026-12-24

The readiness report lists what makes a visit slow: heavy photographs, scripts and resources of other hosts.

### Added

- `--readiness` and `--prelaunch` list, as conditional tasks, each image over 200 KB that a page shows, any JavaScript (also a `<script>` written in the page and `on...` attributes) and every external host the browser contacts (fonts, maps, images, embedded pages). They never make a build fail; a site that has one goes from `READY` to `READY WITH REVIEW`. An external script is listed twice, as JavaScript and as a host to name in the privacy policy, and each task names the file to edit, also when it is the layout or a partial.

### Changed

- The README shows what Legible gives with a six-slide GIF instead of the video of 2.0.0.

### Fixed

- The validator and the legal review read `srcset` as a browser does: an address with a comma (`photo.jpg?v=1,2 1x`) is no longer split into a missing file.
- `local-service`: a phone with its prefix ("+34 918 88 00 11") no longer narrows the heading beside it, which pushed the number under the edge in a low laptop window (1366×625); `design.py look` marks it and its figures are smaller. On a phone of 320 px a very long one no longer goes past the edge. The heading also follows the height of the window, so the number is seen with headings of up to 65 letters.
- `events`: the button of the cover is seen whole on a phone whose browser bars leave little height (390×664, 320×568), and beside a long venue on a desktop.
- For both, run `design.py look <name>` again to update a site that already wears one; its text stays.

## [2.1.0] - 2026-12-24

The owner's brand colour in the looks, and covers whose main button is seen on opening the page.

### Added

- `design.py look <name> --brand "#RRGGBB"` gives a look the owner's brand colour. Links, buttons and grounds take it, moved only as far as contrast needs; a light colour is kept, exact, for the grounds with dark text. Later runs keep it and `--brand none` takes it off. Without the option the looks do not change.

### Changed

- The guide for assistants asks for a review at 320, 390, 768, 1024 and 1440 px, and in a low laptop window (1366×625), with the longest real data, for a voice taken from how the owner speaks, and for a "Decisions" section at the end of `intake/interview.md`, read first on `legible continue`.
- It also asks for a check with difficult data (a very long email, a single service, facts not given), for the owner's corrections to be kept in "Decisions" with their reason, and for each design option to come with when it is right and what it gives up.
- `hospitality`: "How to find us" goes under the name of the house, before the menu. A site that already wears the look keeps its order; "Updating a site that wears a look" in `docs/COMPATIBILITY.md` says how to move it.

### Fixed

- A long phone number, such as one with its prefix, no longer makes the page wider than the screen in the `professional` and `real-estate` looks: its size follows its column. Run `design.py look <name>` again to update a site that already wears one; its text stays.
- `portfolio`, `events` and `hospitality`: a business name with a long word ("Arquitectura Vidal") is no longer split in the middle in the cover: `design.py look` marks it and its letters are smaller, and smaller still from 40 letters. Short names do not change. Run `design.py look <name>` again to update a site that already wears one; its text stays.
- `hospitality` and `real-estate`: with a photograph, the page no longer moves sideways where the scrollbar takes up room, as on Windows.
- Starter stylesheet: a very long email in the footer breaks instead of making the page wider on a phone, and on a touch screen a button does not keep the colour of the pointer after it is tapped. An existing site can copy those rules from `src/css/site.css`.
- The phone or the main button of the cover is seen without moving the page in the ten looks, with and without photographs. Checked from 375×667 to 1920×950, low laptop windows (1366×625, 1024×640) included, with headings of up to 65 letters, leads of up to 144 and names of up to 57; at 320×568 with those same texts. A longer heading or lead can still push it down. In `real-estate` the photograph goes beside the text and the plan under both.
- With the text of the browser at 200 % on a phone, the looks no longer become wider than the screen, at 390 and at 320 px, also with long words of the business ("Torrecaballeros"). A word of about 20 letters in a label can still do it.
- `portfolio`, `education` and `saas`: an ordinary email is no longer split in the middle in the closing section: `design.py look` marks a long one and its letters are smaller. Run `design.py look <name>` again to update a site that already wears one; its text stays.
- `product-showcase`: the tag of the piece no longer covers the text beside it.

## [2.0.1] - 2026-12-24

Fixes for the looks found by building new sites with 2.0.0.

### Fixed

- Every sample sentence of the looks carries `data-sample`, so `--prelaunch` names one left behind even when the `SAMPLE COPY` comment of its section is gone. Before, some paragraphs and titles were protected only by the comment. A home page written with 2.0.0 is not marked again.
- Links and the focus outline inside a look follow the ground they sit on. A link in the ticket of `events`, and in other sections whose ground differs from the one around them or changes with the form, took the colour of its own background and could not be read. Run `design.py look <name>` again to update a site that already wears a look; its text stays.
- `events`: on a phone the facts of the ticket go in one column, so a long venue is not divided.
- `education`: long course names fit the cells of the timetable on a phone, and the fourth subject has a colour of its own.
- `portfolio`: the phone and the email of the contact section go on lines of their own; with both, they were joined in one.

## [2.0.0] - 2026-12-23

The design release: twelve themes, ten page blueprints and twenty section compositions, so that sites built with `legible` no longer all look the same, plus a lossless image optimiser, a central colour-accessibility audit, publication and legal-review reports, and the Legible product website as the bundled project. Python standard library only, no client-side JavaScript, no web fonts. A site built with 1.0.x needs the changes marked **Breaking** before it builds again; [Upgrading from 1.0.x](docs/COMPATIBILITY.md#upgrading-from-10x) lists them step by step. Version 1.1.0 was prepared but never released: its changes are part of this one.

### Changed

- `design.py options` starts from the blueprint's look: A and B are its two forms, each in its own edition, and C is built from pieces. `--pieces` (or an owner's `--theme`) gives the three options built from pieces, as before. `plan` prints the look and its command.
- Previews use a neutral stand-in photograph instead of the site's social image, a menu with real pages instead of sections, and sample copy in the site's language.
- The home page needs 120 words instead of 250 to pass the thin-content check; every other page still needs 250.
- A provisional logo with a name over 20 characters is set on two lines.
- Catalogue refinements: feature items no longer carry numbers, which suggested an order; the `location` address is large type on a rule instead of a half-empty box; the `statement` sentence no longer outgrows the page title; `saas` and `events` do not close twice; clinic, events, product-showcase and professional start from themes of their own.
- **Breaking:** the colour-accessibility audit now runs before every build, also with `--no-validate`, and stops it before `dist/` is touched when `src/css/site.css` lacks a required token or a required pair fails its WCAG ratio. The 1.0.x base stylesheet fails it: it has no `--whatsapp-icon`, and its `--info-soft` reads at 4.13:1 over the body glow. Add the missing tokens and fix the pairs the report names (see [Upgrading from 1.0.x](docs/COMPATIBILITY.md#upgrading-from-10x)).
- **Breaking:** the social image is `src/static/images/og-image.jpg`. The build no longer reads `og-image.png`; without the JPEG it emits a warning and leaves `og:image:width`/`og:image:height` empty, which fails `--strict`, `build.py --all` and `build.sh`. Convert the image to a 1200×630 JPEG and point the layout's `og:image` and `twitter:image` and the `image` in `entity.json` at it.
- **Breaking:** `build.sh` is now a readiness gate (`check_site.py --readiness --minify --strict`). It exits 1 while the project is `NOT READY`, for example with sample values left or in `starter` mode, where 1.0.x finished with a non-blocking pre-launch notice; it also rejects `--no-validate`. Hosts that run it as their build command stop deploying such a project. Resolve the publication tasks, or use `check_site.py --readiness --allow-not-ready` for local work only.
- **Breaking:** the phone and WhatsApp are separate channels. `phone_e164` now publishes only the phone (`tel:` links and its text); WhatsApp (the floating button, `wa.me` links and `{{whatsapp_link}}`) needs its own `whatsapp_e164`, a number in E.164 or an `https://` link. A site that only had `phone_e164` keeps building but loses its WhatsApp button, and the readiness report asks to confirm it, unless a page or a partial of its own links to `{{whatsapp_link}}`: that link is then empty and the validator stops the build until `whatsapp_e164` has a value or the link is removed; a `phone_e164` that holds a link stops the build with the migration. Before, a number without WhatsApp published a WhatsApp button that did not work.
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

- Two forms per look (`look --form`): the second changes the cover, the order of the sections and their grounds, so two businesses of one trade need not share a composition. The name draws the form and the edition.
- A look fills the phone, email, address and opening hours from `site.json`, with `tel:` and `mailto:` links; running it again fills what was set later and keeps the text.
- Drawings for cafés, bars and photographers, chosen from the Schema.org type (`--art cup`, `glass`, `film`).
- Inner pages of a site with a look have a full-width heading on the look's deep ground and text at a readable width.
- `--prelaunch` lists the sample values left in a look, blocks its stand-in photographs and reports the sample phone.
- `theme` and `look` say when they change `theme_color`.
- Looks: ten complete home-page designs, one per blueprint, each drawn from an object of the trade, with three editions of colour and lettering, drawings for sites without photographs, and sample text in English and Spanish (`design.py look`). They use system fonts only and add no script or image. Values that could be taken for facts carry `data-sample`, and `--prelaunch` blocks while any is left. The contrast audit checks the pairs a look adds.
- Compositions and heroes are inserted with their sample text in Spanish on a Spanish site (`resources/design/samples/es.json`).
- Visual options: option A is always the plan (the name seeds only B and C); every `add` command carries `--after` so the sections keep the plan's order above the conversion; previews show a short sample action in the site's language (English or Spanish) and mark the catalogue's English sample copy; `hero` with the layout the page already has is a no-op; a rule and more air separate an editorial hero from the next section.
- Design review: `check_site.py --design-review` prints each page's layout signature and notes, without failing, a home page with the default header and hero together and runs of three or more sections with the same shape. `plan` and `options` no longer propose `bar` with `stack` together while the blueprint offers another header or hero, and a composition takes another form when the next section repeats its shape and has none.
- The business name seeds the visual options (`options --name`, by default `site_name`; `--seed` asks for another set): option A is always the plan; the same business always gets the same options and two businesses of the same kind get different B and C, always within the blueprint's choices.
- Visual options: `design.py options BLUEPRINT --preview` proposes three looks (A safest, B most different, C in between), each a theme, a header layout, a hero layout and section forms from the blueprint's own choices, and writes static previews to the git-ignored `intake/previews/` so the owner chooses by looking. `AGENTS.md` and the intake guide make this the step where the owner picks the look.
- Composition variants: `features`, `gallery`, `testimonials`, `price-list` and `steps` have other forms (`add --variant`, `design.py variant`), each a modifier class plus its rules in the composition's block. `plan` gives every section a shape and picks a variant when a section would repeat its neighbour's shape, and prints the page's layout signature.
- Hero layouts: `design.py hero stack|split|editorial|band` restructures the section with `id="hero"` and keeps its text; sample parts (a stand-in photograph, sample facts) are marked `SAMPLE COPY`, and content already written beside the text is only dropped with `--drop`. Each blueprint lists its `hero_options`; `plan --has photo|facts` proposes the first one the owner's material allows.
- Header layouts: `design.py header bar|centered|masthead` (pure CSS on the header partial, one marked block after the theme; `bar` is the default and gives back the base). Each blueprint lists its `header_options`, and `plan` proposes one (`--header` to choose another).
- Layout signature: `design.py signature` prints a site's header layout, its hero layout and the shape of every section (`cards`, `columns`, `list`, `media`, `split`, `text`, `table`, `band`), so two sites can be compared by their form and not only by their colours. Every composition declares its `shape:`; `docs/design/README.md` describes the generic look to avoid and the baseline before layout variants.
- Address and opening hours in `site.json` (`street_address`, `postal_code`, `opening_hours`), published from that one source: the footer, `{{address}}` and `{{opening_hours}}` in pages, `{{postal_address}}` and `{{opening_hours_spec}}` as whole JSON-LD values in `entity.json`, and a "Contact and location" section in `llms.txt`. Wrong periods stop the build. `opening_hours_closed: true` also lists the closed days, each in its place in the week. `llms.txt` uses the site's language for its headings and labels, like the pages.
- The interview of `legible start` is kept as a record in `intake/interview.md`, git-ignored and never read by the engine.
- Main-entity templates in `legible/resources/entity/` (`local-business`, `organization`, `person`, `software`) and `design.py entity <template> --type <SchemaType>`; each blueprint names its template and usual types.
- Each blueprint offers several real primary actions (`action_options`); `design.py plan --action <kind>` chooses the owner's, says which `site.json` keys can carry its route and warns when none is set. `--omit ID="reason"` lists the conditional sections left out, and each line of the plan starts with that id. `--type` names the Schema.org type of the owner's activity for the entity command, which no longer suggests the first type of the list. New action kinds: `call`, `order`, `register`, `demo`, `view-work`.
- The readiness report reminds once, without blocking, that many jurisdictions ask a business website for the legal name and a tax or registration number when the publisher's legal data is incomplete, with a pointer for Spain (LSSI) and the EU (2000/31/EC). It goes away when the legal notice is reviewed or marked not applicable.
- Spanish legal drafts (`legible/resources/legal/es/`) at `/aviso-legal/`, `/privacidad/` and `/cookies/`, added with `design.py legal es`, which never overwrites. The English drafts are kept in `legible/resources/legal/en/` as well. The privacy drafts have a new section for contact channels run by third parties. The command leaves out the identity lines that `site.json` leaves empty, so the drafts build when published without an email, tax id or address (the contact line falls back to the phone), and `--informational` writes a base text for an informational site without forms, analytics or cookies, naming only the contact channels the site has. The contact line links email, phone and WhatsApp. Without `site_url` the drafts leave out the Web line (no `legible.invalid`), and without `legal_name` the privacy policy names the site as controller. The privacy base text names WhatsApp and external booking, order, registration or demo hosts only when the site has them. Legal sections (`legal-section`) have less space between them and smaller headings, so a policy reads as one document. In `starter`, the `[CONFIRM]` notes of legal pages published pending review are legal review tasks in readiness, not validation failures.
- The legal inventory lists the third-party contact channels the site links to (WhatsApp and the hosts of `booking_url`, `order_url`, `registration_url`, `demo_url`) and whether the privacy policy names each one; readiness turns an unnamed one into a legal review task.
- `price-list` works without prices: an item with no price element loses its dotted leader, and an optional `price-list-note` says once how prices work.
- `design.py logo` writes a provisional typographic logo from `site_name` and the active theme (system fonts, theme colours), marked so readiness lists it until it is replaced or confirmed. The text is not stretched to a fixed width, so it keeps its shape in any system font.
- Readiness checks the brand files' sizes: the favicon must hold 16, 32 and 48 px images and the touch icon must be 180×180 (conditional tasks). `DOCUMENTATION.md` explains how to make them with an image tool, since the standard library cannot draw an SVG.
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

- The filled button was invisible on the closing band of the `estate`, `mediterranean` and `play` themes; the audit now notes a band that hides its button.
- The colour audit read every `:root` token but the last one of a minified stylesheet (the minifier drops the final `;`), so `--readiness --minify --strict` gave a false REVIEW with the `sticker` theme. A test now runs that command on all 12 themes.
- A main entity left without a name (a `Person` written with an emptied `{{legal_name}}`) is named after `site_name`, with a build warning, and the prepublication audit reports a published main entity without a name.
- The example links of `cta-band` and `link-list` point to `/`, so the first `design.py add` builds without the unpublished contact page.
- In `starter` the readiness report lists, as a content task, each page that production will index and that has thin content, instead of the warning appearing only in production.
- The prepublication audit blocks a `site_url` or `contact_email` on a reserved test domain (`example.com`, `example.org`, `example.net` and the `.example`, `.test`, `.invalid` and `.localhost` domains), not only the starter's own sample values. The test fixtures use `fixture-site.dev`.
- Links in content lists (`main li > a` without a class) are underlined in the accent colour like links in paragraphs, so they are not told apart by the cursor alone (WCAG 1.4.1).
- Opening hours: periods of exactly the same days share one row ("Monday–Thursday 09:00–14:00 and 16:00–20:00"), and `llms.txt` says "Area" instead of "Address" when there is only a city or region. A `Person` entity is named with `{{legal_name}}` when site.json has it; the `software` template offers an empty `offers`.

- The 404 page and `llms.txt` no longer describe Legible on an adapted site: the 404 is built from interface texts in the site's language (`ui_not_found_*`) and `llms.txt` from `site.json` and the page list.
- The `statement` composition no longer leaves a larger gap below it than between other sections (checked at 390 and 1280 px in the twelve themes).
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

[Unreleased]: https://github.com/angelmaturana/legible/compare/v3.1.0...HEAD
[3.1.0]: https://github.com/angelmaturana/legible/compare/v3.0.1...v3.1.0
[3.0.1]: https://github.com/angelmaturana/legible/compare/v3.0.0...v3.0.1
[3.0.0]: https://github.com/angelmaturana/legible/compare/v2.6.0...v3.0.0
[2.6.0]: https://github.com/angelmaturana/legible/compare/v2.5.0...v2.6.0
[2.5.0]: https://github.com/angelmaturana/legible/compare/v2.4.0...v2.5.0
[2.4.0]: https://github.com/angelmaturana/legible/compare/v2.3.1...v2.4.0
[2.3.1]: https://github.com/angelmaturana/legible/compare/v2.3.0...v2.3.1
[2.3.0]: https://github.com/angelmaturana/legible/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/angelmaturana/legible/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/angelmaturana/legible/compare/v2.0.1...v2.1.0
[2.0.1]: https://github.com/angelmaturana/legible/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/angelmaturana/legible/compare/v1.0.2...v2.0.0
[1.0.2]: https://github.com/angelmaturana/legible/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/angelmaturana/legible/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/angelmaturana/legible/releases/tag/v1.0.0
