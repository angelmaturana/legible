# legible: technical reference

`legible` turns the files in `src/` into a static site in `dist/`. This file is the reference for the engine and the data model; fresh installation is described in [`docs/INSTALLATION.md`](docs/INSTALLATION.md), the final stabilization checks are recorded in [`docs/RELEASE_AUDIT.md`](docs/RELEASE_AUDIT.md), what changed between versions is in [`CHANGELOG.md`](CHANGELOG.md), and the steps to move a 1.0.x site to 2.0 are in [Upgrading from 1.0.x](docs/COMPATIBILITY.md#upgrading-from-10x). The procedure for an AI is in [`AGENTS.md`](AGENTS.md); how to use the project is in [`README.md`](README.md). The standard expected for audits, design and engine changes is in [`SKILLS.md`](SKILLS.md), which links here instead of copying this reference.

## What it is and what it is not

- **Is:** a generator for small sites with one main entity (a business, a project or a person): a few pages, SEO and structured data checked by a validator, no tooling to install.
- **Is not:** a CMS, a framework, or a site with a database, forms, search, editorial feeds or a shopping cart. It does not deploy: it produces a folder you publish wherever you like.

## Principles

1. Python standard library only (Python 3.10 or newer, `MIN_PYTHON` in `legible/common.py`). No dependencies to install.
2. No client-side JavaScript and no external resources: one stylesheet, system fonts, images from the same site.
3. One source of truth: facts live in `src/data/`, and a page writes them as markers, never by hand.
4. Honest output: nothing is published for data that does not exist (no empty phone link, no empty address). Example values are found by `check_site.py --prelaunch`.
5. A build that would publish something broken fails with a message that names the file and the fix.

## Architecture and flow

The conversational actions `legible start`, `legible continue` and `legible help` are instructions for an AI assistant, not executable subcommands in this repository. The adaptive intake procedure is documented in [`docs/PROJECT_INTAKE.md`](docs/PROJECT_INTAKE.md) and summarised in [`AGENTS.md`](AGENTS.md). Intake decisions guide which existing blueprint, theme, pages and entity type to use; they do not create a new runtime profile or configuration file.


```text
legible/
  common.py          MIN_PYTHON, BuildError, site.json loading, read/write (LF)
  reporting.py       shared plain-text layout of the terminal reports
  accessibility.py  WCAG colour math, semantic contrast policy and diagnostics
  build.py           src/ -> dist/ ; mandatory accessibility preflight, then build
  check_site.py      validates dist/ and runs publication, legal or unified readiness reports
  page_load.py       heavy images, scripts and external resources of the built site
  fixed_facts.py     hours, address and phone that a page of a look states differently from site.json
  social.py          type, image and dates of a page's social card; JPEG and PNG sizes
  minify.py          CSS and HTML minifiers
  dev.py             local server that rebuilds
  run_all.py         tests, build and server
  new_page.py        a page from a JSON file
  design.py          catalogue-driven themes, blueprints and compositions
  resources/design/  shared themes, blueprints and compositions
```

The full module ownership map, dependency flow, structured build-result contract and single-pass validation rules are documented in [`docs/PIPELINE.md`](docs/PIPELINE.md). The key boundary is that orchestrators consume structured diagnostics; they never parse human-readable terminal reports to reconstruct errors or warnings.

`build.py` does the following, in this order. Nothing is read when a module is imported.

1. `load_site(root)` reads and validates `site.json`, the language and `entity.json` into a `Site` object.
2. `accessibility.audit_stylesheet()` checks the source token contract and all known semantic foreground/background relationships. This mandatory preflight runs before `_prepare_output()` can clear or create the destination; `--no-validate` cannot bypass it.
3. Builds the table of markers (below) and the generated HTML (`nav`, contact, `llms_pages`).
4. Composes every page: front matter with defaults, JSON-LD merged with `entity.json`, canonical URL, active menu entry.
5. Writes the pages, CSS, static files, `sitemap.xml` (home page first, then by URL; only indexable pages) and `llms.txt`; minifies if asked, then validates the generated site and CSS.

Commands (run from the project root):

| Command | Does |
|---|---|
| `bash legible/build.sh` | Production-style unified readiness build; exits non-zero when the project is `NOT READY` |
| `python3 legible/build.py --all` | Low-level build-engine pipeline: build, strict technical validation and a non-blocking prelaunch notice; it does not produce the unified Phase 5 report |
| `python3 legible/build.py [--out FOLDER] [--minify true\|false] [--no-validate] [--strict]` | Build with those options |
| `python3 legible/check_site.py [--dir DIR] [--site-url URL] [--strict]` | Validate a built folder, including its generated `css/site.css`; prints separate, non-blocking visual-review notes for unresolved background effects; `--strict` makes validator warnings fail, not visual-review notes |
| `python3 legible/check_site.py --prelaunch` | Run the focused publication audit (see [`docs/PRELAUNCH.md`](docs/PRELAUNCH.md)) |
| `python3 legible/check_site.py --readiness [--format text\|json] [--strict] [--minify\|--no-minify] [--env-defaults]` | Build once and combine build, validator, SEO, accessibility, publication and legal results (see [`docs/READINESS.md`](docs/READINESS.md)); `--allow-not-ready` is reserved for local development orchestration |
| `python3 legible/dev.py` | Build into `.dev-dist/` and serve it on `http://localhost:3001/`, rebuilding on changes |
| `python3 -B -I legible/design.py list \| theme NAME \| add NAME [--page PAGE] [--before ID \| --after ID] \| remove NAME \| blueprint list/show/validate \| plan BLUEPRINT [--theme NAME] [--format text\|json]` | Page blueprints, themes, section compositions and the unified read-only design plan (see "Themes, blueprints and compositions") |
| `python3 -B -m unittest discover tests` | The engine test suite. It tests the engine on `tests/starter-src/` (a frozen copy of the Legible website) and on several generated sites, never on your `src/`, so it passes on any site; `--readiness` is what checks your site |

Environment: `SITE_URL` overrides `site_url` and `PROJECT_MODE` (`starter` or `production`, in any case, so `PRODUCTION` works too) overrides `project_mode`; neither rewrites `site.json`. An empty variable counts as not set. `build.sh` and `run_all.py` preserve the former `--all` defaults: minification and strict validation are on unless `CSS_MINIFY=FALSE` or `CHECK_STRICT=FALSE` say otherwise. They both call `check_site.py --readiness --env-defaults`; the readiness report performs the build and generated-output validator once. `run_all.py` keeps unittest's live progress dots and summary on the terminal, captures stdout from temporary fixture builds so it cannot interrupt the real build report, and saves that captured stdout to a temporary log only when tests fail. The readiness report lists these variables, the value in use and where it comes from.

Terminal build, validation, readiness, prepublication and legal-inventory reports share the plain-text layout of `legible/reporting.py`: no frame, one line per value, a status (`[OK]`, `[WARN]`, `[KO]`) in the first column and a `RESULT` section at the end. See [`docs/REPORTING.md`](docs/REPORTING.md) for the output contract and tests.

## Structure

```text
legible/
  *.py                         reusable engine code, image optimiser and CLI tools
  resources/design/
    blueprints/                validated page-planning contracts
    compositions/              reusable section HTML/CSS pairs
      variants/                other forms of five compositions (CSS only)
    headers/                   header layouts (CSS only; markup is shared)
    heroes/                    hero layouts (HTML and CSS)
    themes/                    shared visual systems
src/
  data/                        facts and site configuration
  layout.html, partials/       shared site shell and fragments
  pages/                       one folder per page (index.html inside), plus 404.html
  css/site.css                 the site's single stylesheet and applied design
  static/                      published resources: favicon, robots.txt, llms.txt, images/
  design/overrides/
    README.md                  reserved extension point; no override loader exists yet
tests/                          fixtures, unit/integration tests and validator golden files
docs/
  INSTALLATION.md              fresh ZIP installation and first-run guide
  RELEASE_AUDIT.md             final stabilization and distribution audit
  PROJECT_INTAKE.md            adaptive project interview and quick-start contract
  PRELAUNCH.md                 focused publication audit policy
  LEGAL_REVIEW.md              evidence-led legal information workflow
  READINESS.md                 unified Phase 5 project-readiness report
  REPORTING.md                 shared terminal-report layout, width and compatibility rules
  PIPELINE.md                  module ownership, result contracts and single-pass orchestration
  COMPATIBILITY.md             retained contracts, upgrading from 1.0.x, intentional changes and regression coverage
  design/
    README.md                  catalogue guide and authoring contract
    previews/                  manual static previews; not runtime resources or build inputs
dist/                           generated output only; never engine source or catalogue files
```

**Ownership and dependency direction:** engine code in `legible/` consumes its read-only shared resources in `legible/resources/`; those shared resources never depend on a particular site. `src/` is the project-specific input, and `dist/` is generated output only. Tests and documentation remain outside the runtime engine. `src/design/overrides/` is a reserved extension point and currently contains only its explanatory `README.md`: there is no override file schema, resolver, automatic fallback or precedence rule, and neither `design.py` nor `build.py` reads it. Until an explicit override feature is implemented and tested, keep project-specific visual changes in `src/css/site.css`. Theme source previews live in `docs/design/previews/`. They are documentation assets and are not copied into the generated site. The public Design System page summarises each theme and shows palette swatches built from the actual theme tokens.

A page's URL is its folder: `src/pages/contact/index.html` is `/contact/`, `src/pages/index.html` is `/`, `404.html` is `/404.html`. A new page is a new folder (copy `example/`, or run `legible/new_page.py`, see "Creating pages with `new_page.py`"); a new slug is a renamed folder plus its `nav`/`legal_nav` entry and links. The reusable `example/` page has `publish: false`: it stays in source but is not copied to `dist/` until deliberately enabled.

## Starter brand asset contract

The starter's identity assets have one canonical set of files and paths. These names and formats are part of the template contract:

| Source path | Format | Use |
|---|---|---|
| `src/static/favicon.ico` | Multi-resolution ICO (16×16, 32×32, 48×48) | The sole favicon; the shared layout declares exactly one `rel="icon"` link to `/favicon.ico`. |
| `src/static/images/logo.svg` | SVG vector with transparent background | Header, footer and Schema.org `logo`; compacted losslessly by the built-in SVG optimiser. |
| `src/static/images/og-image.jpg` | JPEG, 1200×630 | Open Graph, Twitter and Schema.org `image`; Open Graph declares `image/jpeg`. |
| `src/static/images/apple-touch-icon.png` | PNG, 180×180 | The `rel="apple-touch-icon"` link. |

**Without a logo**, `python3 -B -I legible/design.py logo` writes a provisional typographic one: the `site_name` in the theme's display font (system fonts only) and text colour, over a short rule in the accent colour, fitted to a fixed width so every font draws it the same size. It is marked as provisional and the readiness report lists it until the owner's logo replaces it or the owner confirms it; run it again after changing the theme.

**Making the other three files.** Legible uses only the standard library, which cannot draw an SVG into pixels, so these come from an image tool the person already has. Any of them works; for example, with ImageMagick (`magick`) or Inkscape:

```bash
inkscape logo.svg --export-type=png --export-width=512 -o logo-512.png         # or any editor's PNG export
magick logo-512.png -background "#FFFFFF" -gravity center -resize 160x160 -extent 180x180 src/static/images/apple-touch-icon.png
magick logo-512.png -background none -gravity center -resize 48x48 -extent 48x48 \
       -define icon:auto-resize=48,32,16 src/static/favicon.ico
magick -size 1200x630 xc:"#FFFFFF" \( logo-512.png -resize 800x400 \) -gravity center -composite \
       -quality 85 src/static/images/og-image.jpg
```

Use the theme's background for the touch icon and the social image. The readiness report checks the result: a favicon without the 16, 32 and 48 px images, or a touch icon that is not 180×180, is a conditional task; the validator checks the social image's size.

The logo can have any proportion: crop its `viewBox` to the drawing, because any empty margin inside it shows as a shift against the text. The build reads its `viewBox` and writes the `width`/`height` of both logo images, so the partials never carry hand-written sizes. On a site that is no longer the Legible website, the readiness report lists any of these four files that is still byte-for-byte the shipped one.

The theme tool changes CSS tokens and theme metadata only; it never creates, swaps, converts or modifies brand images. Do not add a second favicon or restore alternate/obsolete site-logo and social-image paths. The repository-level `readme-logo.svg` is solely README artwork, outside `src/static/` and outside production output.

## Lossless image optimisation

`legible/images.py` is part of the build pipeline. `_prepare_output()` walks **all nested files** under `src/static/`; `.png`, `.jpg`, `.jpeg`, `.webp` and `.svg` are passed to the image optimiser. Text resources with suffixes `.txt`, `.xml`, `.json`, `.html`, `.css`, `.js` and `.webmanifest` are read as UTF-8 and written with LF line endings. Other files (including `favicon.ico`) are copied byte-for-byte. All files keep their original relative path and name; image outputs also keep their original extension, format and dimensions. The optimiser never writes to `src/`: it writes to the matching path in `dist/`, using a smaller validated candidate only when one is available and otherwise copying the original bytes. Symbolic links inside `src/static/` are rejected instead of being followed outside the project.

### Dependency contract

The implementation uses Python 3.10+ standard-library modules only (including `argparse`, `dataclasses`, `functools`, `hashlib`, `os`, `pathlib`, `re`, `struct`, `sys`, `tempfile`, `typing`, `xml.etree.ElementTree` and `zlib`). There is no Pillow, NumPy, OpenCV, pyvips, ImageMagick, `jpegtran`, subprocess or external service. `zlib` provides the DEFLATE primitive required by PNG; all PNG parsing, CRC checking, scanline reconstruction, filter selection and chunk rebuilding are implemented in `legible/images.py`. SVG validation uses the standard-library XML parser; its conservative minifier only removes insignificant formatting whitespace between structural elements.

### Per-format behaviour

| Format | Lossless work performed | What is deliberately not done |
|---|---|---|
| PNG | Validates signature, chunk boundaries and CRCs; decompresses the image stream; supports all standard colour types/depths and Adam7; reconstructs scanlines; chooses the lowest-scoring PNG filter per row; tests several level-9 DEFLATE strategies, dropping each one as soon as it is no shorter than the best; rebuilds IDAT and CRCs while preserving other chunks/metadata. | No resize, palette quantisation, colour conversion, metadata removal or alpha flattening. |
| JPEG (`.jpg`, `.jpeg`) | Parses marker/scan structure; removes duplicate active DQT/DHT table definitions and bytes after EOI; preserves image scans, quantisation, metadata, ICC profile and orientation information. | No coefficient requantisation, entropy re-encoding or quality reduction. |
| WebP | Validates RIFF/WebP chunk boundaries and trims bytes outside the declared RIFF extent; keeps image, animation and metadata chunks untouched. | No VP8/VP8L encoding or re-encoding, quality reduction, metadata stripping or dimension change. |
| SVG | Validates a supported UTF-8 SVG/XML document and removes indentation-only whitespace between structural elements; preserves attributes, geometry, text, styles, comments, namespaces and metadata. | No path simplification, attribute rewriting, coordinate rounding, rasterisation or visual redesign. DTD/entity-based or unsupported documents are left unchanged and reported as skipped. |

**Important limit:** JPEG and WebP payloads are already entropy-compressed formats. Python's standard library does not include JPEG or WebP encoders. A general, meaningful reduction of their pixel payloads without loss would require implementing the full relevant codecs; lowering JPEG/WebP quality would be lossy. Therefore the in-house optimiser performs safe structural compaction for these formats and can legitimately leave a valid file byte-for-byte unchanged. It never claims to have compressed pixel data when it has not. PNG is the format for which the standard library provides a lossless recompression path through DEFLATE.

### Speed and the PNG cache

Rows are filtered with whole-row integer arithmetic instead of byte by byte. A PNG that already has the best filters is compressed once per strategy, not twice.

Every build keeps the result of each PNG in `.legible-cache/`, in the project root, and does not process it again while its bytes stay the same. Each entry is named by the SHA-256 of the image, of `legible/images.py` and of the zlib version, so changing any of them discards it, and a damaged entry is ignored. The build deletes the entries it did not use. The folder carries its own `.gitignore`, is never copied to `dist/` and can be deleted at any time. If it cannot be written, the build works without it. A hosting service that starts every build from a clean clone starts without the cache; there, only the faster processing applies.

### Safety and reporting

- Source assets remain byte-for-byte unchanged. Optimised output is written atomically in `dist/`.
- The optimiser checks actual file signatures against extensions; mismatched, corrupt, truncated or over-limit files are copied unchanged and reported as skipped warnings. Skipped assets are never described as optimised or hidden by a “no warnings” result; strict mode treats them as build warnings. It never renames or converts them.
- PNG CRCs and decompressed scanline lengths are verified before rebuilding; if any check fails, the original is used. JPEG marker lengths, entropy scan boundaries, SOF/SOS and EOI are checked. WebP RIFF size and chunk lengths are checked.
- A candidate that is the same size or larger is discarded. No lossy fallback is attempted.
- The build and readiness reports show the exact byte size of the complete `dist/` tree. Their separate “Optimised content size” table totals generated HTML, CSS and supported image formats; it does not pretend that this subset is the complete deployment size. Under it, one line gives the number of eligible images made smaller, already optimal and skipped. ICO, GIF, AVIF and other unsupported formats are copied unchanged and are not counted as optimiser inputs. Skipped files include their reason. `--no-validate` does not disable optimisation.
- The image optimiser scans `.png`, `.jpg`, `.jpeg`, `.webp` and `.svg`. `.ico` (including the sole `favicon.ico`), GIF, AVIF and other extensions are not optimised and are copied byte-for-byte. SVG is validated as XML rather than by a binary magic signature; the other supported formats are checked against their file signatures.

Run the standalone optimiser without modifying source files:

```bash
python3 -B legible/images.py --source src/static --out /tmp/legible-static-optimised
```

The regular `python3 legible/build.py --all` invokes the same implementation automatically. The standalone command requires an explicit `--out` destination because it replaces that directory with a clean mirror of the static tree; this prevents an accidental default run from overwriting a complete `dist/` site. The output folder must not be the source folder or a parent/child of it. Tests live in `tests/test_images.py` and cover PNG filters/Adam7/pixel equality, the PNG cache, JPEG table deduplication, WebP RIFF boundaries, nested static discovery, original preservation and build integration.

## Data model

### `site.json`

| Key | Meaning |
|---|---|
| `project_mode` | `starter` or `production`. The default project is Legible itself and starts in `starter`; production builds require the owner to switch explicitly to `production`. The `PROJECT_MODE` environment variable overrides it without editing `site.json` (see "Default website and project modes"). |
| `site_url`, `site_name`, `site_description`, `language`, `theme_color` | Identity. `site_url` is `https://` with no trailing slash. In `starter` mode an empty URL uses the reserved `https://legible.invalid` origin only for local preview; `theme_color` equals `--bg` in `:root`. |
| `contact_email`, `phone_e164`, `phone_display`, `whatsapp_e164`, `whatsapp_message` | Contact. All optional: an empty one removes everything that uses it. `phone_e164` is the phone (`tel:`), `phone_display` how it is written for visitors (same digits, with or without the country code), `whatsapp_e164` the WhatsApp number or `https://` link; the phone and WhatsApp are independent, so a number without WhatsApp never gets a WhatsApp button |
| `city`, `region`, `country_code` | Place. `country_code` is ISO 3166-1 alpha-2 (the base ships `XX` on purpose) |
| `street_address`, `postal_code` | The address of a place visitors can go to. With `street_address` the footer shows the address, `{{address}}` prints it in a page, `{{postal_address}}` gives the JSON-LD `PostalAddress` and `llms.txt` lists it |
| `opening_hours` | A list of periods `{"days": ["Mo", "Tu", "We", "Th", "Fr"], "opens": "12:00", "closes": "16:00"}` (days `Mo`…`Su`, 24-hour times; a day may have several periods). `{{opening_hours}}` prints them as a list in the site's language, `{{opening_week}}` as the seven days of a door sign, `{{opening_hours_spec}}` gives the JSON-LD `openingHoursSpecification` and `llms.txt` lists them. A wrong period stops the build and names it |
| `opening_hours_closed` | `true` to list the days that no period covers as closed, in their place in the week ("Monday, Tuesday 08:00–16:00", "Wednesday Closed", "Thursday–Sunday 08:00–16:00"), in `{{opening_hours}}` and `llms.txt`. Off by default |
| `booking_url`, `order_url`, `registration_url`, `demo_url` | Optional texts: an existing external route for the primary action. `design.py plan --action` says whether the chosen action has one |
| `legal_name`, `legal_tax_id`, `legal_address`, `legal_jurisdiction` | Used by the legal pages |
| `nav`, `legal_nav` | Menus (see below) |
| `ui` | Rewording of interface texts (see below) |

A setting the engine used to read under an earlier name is now a build error that names the current one.

The intake does not add `project_type`, `audience`, `goal`, `conversion`, `blueprint` or `theme` fields to this schema. Keep confirmed facts in the existing fields; express the selected blueprint/theme through the actual pages and `src/css/site.css`. See [`docs/PROJECT_INTAKE.md`](docs/PROJECT_INTAKE.md) for the selection rules and the limits that apply to directories and publications.

### `entity.json`

A list of JSON-LD nodes added to the graph of every page: the main node (`@id` `{{site_url}}/#business`, any Schema.org `@type`: `Organization`, `Restaurant`, `Dentist`, `SoftwareApplication`, `Person`, or a list of types) and `WebSite`. Empty values are dropped. A page that defines a node with an `@id` already in `entity.json` is an error.

Templates for the main node live in `legible/resources/entity/`: `local-business` (address, hours, phone, email), `organization`, `person` and `software`. Each blueprint names the one that fits and its usual types; `python3 -B -I legible/design.py entity local-business --type BarOrPub` replaces `entity.json` with it. Every value is a marker or empty, so nothing is stated that `site.json` does not say. A local business looks like this once built:

```json
{"@type": "BarOrPub", "@id": "https://bar-colon.es/#business", "name": "Bar Colón",
 "telephone": "+34652148546",
 "address": {"@type": "PostalAddress", "streetAddress": "Calle Real 1", "postalCode": "28340",
             "addressLocality": "Valdemoro", "addressRegion": "Madrid", "addressCountry": "ES"},
 "openingHoursSpecification": [{"@type": "OpeningHoursSpecification",
   "dayOfWeek": ["https://schema.org/Tuesday", "https://schema.org/Wednesday"], "opens": "12:00", "closes": "16:00"}]}
```

### Markers

Write `{{name}}` in a page, a partial, `layout.html`, `entity.json`, `src/static/robots.txt` or `src/static/llms.txt` and the build replaces it, once. Other static files are copied as they are.

- **Site texts:** every top-level key of `site.json` whose value is text is a marker. A value that contains `{{` is an error; a key that takes a reserved name or starts with `ui_` is an error.
- **Derived from the site:** `lang`, `og_locale`, `in_language`, `location` (city and region, only the parts that exist), `whatsapp_link`, `whatsapp_base`, `phone_digits`, `phone_display` (the text, or `+` and the digits), `year`, `og_image_width`, `og_image_height`, `logo_header_width`, `logo_header_height`, `logo_footer_width`, `logo_footer_height` (the logo's `viewBox` proportion fitted in a 295×72 header box and a 240×57 footer box).
- **Derived from the page:** `page_title`, `page_description`, `page_url` (`site_url` plus the path), `page_updated` (its `updated`; an error naming the page if used and missing), and its social card: `page_type`, `page_image` (the full address), `page_image_type`, `page_image_width`, `page_image_height`, `page_image_alt` (see [Social card of a page](#social-card-of-a-page)).
- **Generated HTML:** `nav`, `footer_nav`, `legal_nav`, `legal_footer_nav` (the complete footer legal navigation, omitted when empty), `contact_methods`, `footer_contact` (address and channels), `whatsapp_float`, `opening_hours`, `opening_week` (seven `<li>`, for a `<ul class="ho-week">`; a day without hours reads "Closed", and stays a sample to confirm unless `opening_hours_closed` is `true`), `llms_pages`, `llms_details` (the "Contact and location" section of `llms.txt`, empty without data). `llms.txt` is written in the site's language like the pages: its headings and labels are interface texts (`ui_llms_*`).
- **Address:** `address` (one line: street, postal code and city, region; empty without `street_address`), `street_address`, `postal_code`. A page that prints `{{address}}`, `{{opening_hours}}` or `{{opening_week}}` while the data is missing is a build error.
- **Whole JSON-LD values (only in `entity.json`):** a string that is exactly `{{postal_address}}` or `{{opening_hours_spec}}` becomes an object or a list; without the data the property is left out.
- **Layout:** `title`, `description`, `robots`, `canonical`, `og_url`, `article_dates`, `jsonld`, `header`, `content`, `footer`.
- **Interface:** `ui_<key>` (below).

Escaping follows the place: HTML-escaped in a page, a JSON string inside JSON-LD. A marker with no value is a build error. A page that uses `{{contact_email}}` while `contact_email` is empty is also an error.

## Pages and front matter

A page starts with a block between `---` lines of `key: value` pairs, then its HTML and, if it wants, its own `<script type="application/ld+json">`.

| Key | Required | Default | Effect |
|---|---|---|---|
| `title`, `description` | yes for published pages | | `<title>`, meta description, `{{page_title}}`, `{{page_description}}` |
| `publish` | no | `true` | `false` keeps the source page reusable but excludes its HTML from `dist/`; default `true` preserves existing projects |
| `updated` | no | | `YYYY-MM-DD`; feeds `{{page_updated}}`, `dateModified` and the sitemap |
| `robots` | no | `index, follow, max-snippet:-1, max-image-preview:large, max-video-preview:-1` | A `noindex` page is still public, but stays out of the sitemap and `llms.txt` |
| `canonical` | no | `auto` | `none` omits the canonical and `og:url` (used by `404.html`) |
| `active` | no | the page's own menu entry, or its closest parent | Menu link to highlight |
| `type` | no | `website` | `og:type`: `website` or `article` |
| `published` | no | | `YYYY-MM-DD`, only with `type: article`: `article:published_time`. `updated` gives `article:modified_time` |
| `image` | no | `/images/og-image.jpg` | The page's own social image: a JPEG or PNG of `src/static/`, 1200×630, written as `/images/my-page.jpg` |
| `image_alt` | no | the page's `title` with its own `image`, otherwise `site_name` | `og:image:alt`: what the image shows |

The `updated` date and the JSON-LD `dateModified` must agree; writing `{{page_updated}}` in both makes that automatic.

`publish` accepts only `true` or `false`. It defaults to `true`, so existing sites continue to publish their pages unchanged. Set `publish: false` for a draft or reusable reference that must remain in `src/pages/` but must not be copied to `dist/`. The home page and `404.html` cannot be excluded. This is different from `robots: noindex`: a noindex page is still publicly reachable, while `publish: false` produces no public page at all. The build rejects published navigation, HTML links, canonical/social URLs or JSON-LD page references that point to an excluded route; remove or update those references before building. Excluded pages are omitted from navigation only when the owner removes those entries from `nav`/`legal_nav`; the engine does not silently rewrite menus.

### Social card of a page

A page without `type`, `published`, `image` and `image_alt` shares the general card of the site: `og:type` `website` and `og-image.jpg`. An article with its own image declares:

```text
type: article
published: 2026-01-31
image: /images/my-article.jpg
image_alt: What the image shows
```

The build reads the format and the size from the file. It stops, naming the page, when `type` has another value, a date is not `YYYY-MM-DD`, `published` is on a page that is not an article, or the image does not exist, cannot be read or is neither JPEG nor PNG. The validator checks the published page: the image exists, its declared size is the real one and it has the size networks need. `new_page.py` writes `type` and `published` in every article. Write the same date in `published` and in the JSON-LD `datePublished`.

These keys work through `src/layout.html`. A site made before they existed keeps its layout, builds as before and ignores them; the readiness report lists it as a conditional task when a page declares a type or an image that the layout does not publish. To use them, put these lines in its `<head>` in place of the ones with the same `property` or `name`:

```html
<meta property="og:type" content="{{page_type}}">
{{article_dates}}
<meta property="og:image" content="{{page_image}}">
<meta property="og:image:type" content="{{page_image_type}}">
<meta property="og:image:width" content="{{page_image_width}}">
<meta property="og:image:height" content="{{page_image_height}}">
<meta property="og:image:alt" content="{{page_image_alt}}">
<meta name="twitter:image" content="{{page_image}}">
```

## Guided legal review

The starter legal notice, privacy policy and cookie policy are **unpublished drafts** (`publish: false`) and are intentionally absent from the default footer menu. Their source files remain reusable. This avoids publishing generic statements about data collection, cookies, retention, recipients, security or jurisdiction as if they were confirmed facts.

Run the technical source inventory from the project root:

```bash
python3 legible/check_site.py --legal-review
```

The report shows the availability of the existing legal identity fields (`legal_name`, `legal_tax_id`, `legal_address`, `legal_jurisdiction`), the real contact fields, the publication/review state of each legal page, and code indicators for forms, browser storage, analytics, tag managers, maps, video embeds, advertising pixels, marketing email, payment providers, chat widgets and externally loaded resources. It scans published page sources, shared markup and static assets; it excludes unpublished legal-template prose from integration evidence.

The legal information availability label is `full` when all four legal identity fields are configured, `minimal` when a legal name and at least one contact channel are configured, and `pending` otherwise. These labels describe data availability only; they do not determine legal obligations or whether a particular field is required.

The report also lists the contact channels run by third parties that the site sends visitors to (WhatsApp from `whatsapp_e164`, and the hosts of `booking_url`, `order_url`, `registration_url` and `demo_url`) and whether the privacy policy names each one. Text inside a pending `[CONFIRM: …]` does not count. The readiness report turns an unnamed channel into a legal review task. When the publisher's legal data is not `full`, the readiness report also reminds once, without blocking, that many jurisdictions ask a business site for the legal name and a tax or registration number, with a pointer for Spain and the EU; it disappears when the legal notice is reviewed or marked `not-applicable`.

The drafts exist in English (the starter's own) and Spanish. `python3 -B -I legible/design.py legal es` adds the Spanish ones at `/aviso-legal/`, `/privacidad/` and `/cookies/`, unpublished and pending review; it never overwrites a folder, so remove or rename the English drafts first if the site does not need them. The identity lines whose value is empty in `site.json` (`legal_name`, `legal_tax_id`, `legal_address`, `contact_email`) are left out, so the drafts build when published; without an email the contact line shows `{{phone_display}}`. `--informational` writes the base text in `legible/resources/legal/<language>/informational.json` for the most common case (an informational site without forms, user accounts, analytics, cookies or embedded third-party content) in place of the `[CONFIRM: ...]` notes it covers; applicable law and international transfers keep theirs, and every sentence still needs the owner's confirmation. The contact line links every channel `site.json` sets (email, phone, WhatsApp), and the base text names only those channels. When `site_url` is on a hosting platform's domain (`*.workers.dev`, `*.pages.dev`, `*.netlify.app`, `*.vercel.app`, `*.github.io`) the command names that provider, to confirm and add to the privacy policy. In `starter`, a legal page published with `legal_review: pending` keeps its `[CONFIRM: ...]` notes as legal review tasks in readiness instead of validation warnings; in `production` they are warnings, and failures with `--strict`.

Each legal page declares what it is with `legal_page`, so it can live at any route: a Spanish site can keep its legal notice at `/aviso-legal/`, its privacy policy at `/privacidad/` and its cookie policy at `/cookies/`. The inventory and the readiness report find the pages by this key, not by their folder.

| `legal_page` | Page |
|---|---|
| `legal-notice` | Legal notice |
| `privacy-policy` | Privacy policy |
| `cookie-policy` | Cookie policy |

A small site can keep the three texts on one page. Declare every kind it holds, separated by commas, and the page counts for each of them; its `legal_review` state applies to all, and the check of third-party channels reads it as the privacy policy:

```yaml
legal_page: legal-notice, privacy-policy, cookie-policy
```

The starter drafts already carry the key; keep it when you rename their folders. A kind that no page declares falls back to the folder of the same name (`src/pages/legal-notice/` and so on), so projects written before `legal_page` existed keep working. An unknown value is reported as an invalid review state.

Each legal page also supports this review marker:

| `legal_review` | Meaning |
|---|---|
| `pending` | Not yet reviewed (default for starter drafts). |
| `owner-reviewed` | The owner has checked the facts and decided what applies; this is not professional legal review. |
| `professional-reviewed` | A qualified legal professional has reviewed the page. |
| `not-applicable` | The owner has recorded that this particular page is not applicable; reconsider if the site or law changes. |

To publish a page, complete it from confirmed operations, remove all `SAMPLE COPY` and `[CONFIRM: ...]` markers, set `publish: true`, update its `updated` date and set an accurate `legal_review` state. Add its real route to `legal_nav` only when it is public. Do not set `professional-reviewed` unless that review actually took place. Decide deliberately whether the completed page should be indexable: the starter templates retain `robots: noindex, follow`, which keeps a published page out of search indexes but does not restrict public access. `noindex` does not restrict access to a public page; `publish: false` excludes a draft from the generated site, not from the source repository.

### Evidence the scan cannot establish

The inventory is deliberately conservative. A detected URL or code pattern is an **indicator to verify**, not proof of the precise data flow. No match is not proof that a service is absent. A source scan cannot establish runtime cookies, server-side form handling, hosting/server logs, backups, email providers, CDN/DNS/security services, processor contracts, retention periods, lawful bases, international transfers or sector-specific duties. Plain external links are not treated as embeds merely because they point to another domain. Test deployed pages and obtain owner/provider information.

The privacy notice must match real purposes, data categories and sources, lawful bases, recipients/processors, transfers, retention, rights and security measures actually in place. The cookie notice must match the deployed site's cookies and similar technologies, providers, purpose, duration and consent behaviour. The legal notice must use confirmed publisher identity, activity, terms, intellectual-property ownership and applicable law. Do not copy generic claims such as “we do not use cookies”, “we do not share data” or “we make no international transfers” without evidence.

Legible does not provide legal advice, certify compliance or replace qualified review. When the applicable law or processing is uncertain, keep the page unpublished and obtain suitable professional advice.

## Creating pages with `new_page.py`

`legible/new_page.py` writes one page (a service page, a guide, an article) from a JSON file. It is a stand-alone script: standard library only, no change to the build, the validator or the CSS, and it writes only inside `src/pages/`. It states no fact of its own: what the JSON says is what gets published.

1. Print an example with `python3 -B -I legible/new_page.py --template > page.json` and replace every value. The example is **not valid as it stands**: its text is too short and it links to `/contact/`.
2. Check it with `--dry-run`. It runs every check of a real run and writes nothing; it prints the word count.
3. Run it without `--dry-run`. It computes everything first, writes `.tmp` files next to their place and renames them at the end. It never overwrites: an existing slug is an error. If a write fails halfway, it undoes what it had already placed and tells you if anything could not be restored.
4. Read the `⚠` lines. They do not stop the run: a section that is neither in `nav` nor linked from a page, and a loose page that no page links to, would both be orphans for the validator.
5. Run `python3 legible/check_site.py --readiness --minify --strict` (or `bash legible/build.sh`).

| Field | Required | Meaning |
|---|---|---|
| `title`, `slug`, `description`, `lead`, `blocks`, `related` | yes | `title` plus ` \| <site_name>` must be 20-60 characters and `description` 70-160, as the validator demands. `slug` is lowercase letters, digits and hyphens, never `index` or `404`. `lead` is the sentence under the title. `related` is a list of `{"text", "url"}` internal links, shown under "Keep reading" |
| `section` | no | A folder under `src/pages/` (also `--section`, which wins). The page goes to `/<section>/<slug>/` and into that section's index. Without it, to `/<slug>/` |
| `kind` | no | `page` (default) or `article`. An article adds `Article` JSON-LD, a visible date, and `type: article` and `published` in the front matter |
| `published` | no | `YYYY-MM-DD`; only with `article`, default today, never later than the run date. `--date` replaces today as the run date and as `updated` |
| `eyebrow`, `short_title` | no | The small text above the title (default: the section's name) and the last crumb of the breadcrumb (default: the title) |

**Blocks.** A text is a paragraph. The first block must be an `h2` (the title is the `h1`; headings may not skip a level) and each `h2` opens a section.

| Block | HTML |
|---|---|
| `{"type": "h2", "text"}` | a new `<section>` with `<h2 id>`; the id comes from the text and must be unique |
| `"text"` or `{"type": "p", "text"}` | `<p>` |
| `{"type": "h3", "text"}` | `<h3>` |
| `{"type": "ul" \| "ol", "items": [...]}` | `<ul>` / `<ol>`, at least one item |
| `{"type": "cards", "items": [{"title", "text"}]}` | a `card-grid` of 2 to 4 `card`s |
| `{"type": "note", "text"}` | `<p class="page-note">` |
| `{"type": "button", "text", "url"}` | `<a class="button primary">` |

Inside any text, bold emphasis and standard Markdown links (a label and its destination) are the only markup; everything else is escaped. An internal link must start and end with `/` and point to an existing page; an external one must be `https://` and opens with `rel="noopener"`. No text may contain `{{` or `}}` (they are build markers); a page about them is written by hand. Only CSS classes that already exist are used.

**The section index.** A section needs its own `src/pages/<section>/index.html`; the script does not create it, and without it the error says what to do. The easiest way is to copy `src/pages/example/`, change its front matter (including a **different `description`**, which must be unique), `h1`, breadcrumb and JSON-LD name, and replace the cards inside `<div class="card-grid">` by the two markers:

```html
<div class="card-grid">
<!-- legible:list -->
<!-- /legible:list -->
</div>
```

For each new page the script inserts a `card` between the markers, newest first (a card with the same date goes first), never twice, and sets the index's `updated` to the run date. The index is an indexable page like any other, so it needs **JSON-LD, at least 250 words in `<main>` and an `h2` before the cards** (the cards are `h3`); otherwise the strict build fails, and the validator's message names the cause. Only the first pair of markers is used. The breadcrumb takes the section's name from the index's `h1`. Add the section to `nav` or link it from a page.

**Language.** The label of the related list comes from `language` in `site.json`: "Keep reading" in `en`, "Sigue leyendo" in `es`, English in any other language. The rest of the interface text (`Home`, the breadcrumb label) is the build's, so a site in Spanish gets "Inicio" and "Ruta de navegación" without any change.

**What it does not do:** images (they need `alt`, `width` and `height`), `h4`, RSS, pagination, tags, search, overwriting or deleting a page, and any page that is not a title, a lead, sections and a related list. It compares only titles and descriptions (not the body): a title or description almost the same as another page's (similarity of 0.9 or more, punctuation ignored) is a warning and an identical one is an error. One page, one real subject; a page per city with the same text is not what it is for. Its tests are `tests/test_new_page*.py`.

## Menus

`nav` and `legal_nav` are lists of `{"label", "url"}`; the URL is internal (starts and ends with `/`). `nav` takes one level of `children` and `"action": true` on one top-level entry for the highlighted button. A URL repeated inside one list, a second level of `children` or an external URL is an error that names the path in `site.json`. `nav` becomes the header menu and, flattened, the footer's Site column; `legal_nav` the Legal column.

## Interface texts and languages

The fixed words of the layout, the partials and the breadcrumb live in the `UI` table of `legible/build.py` (`en` and `es`) and are published as `{{ui_<key>}}`. Reword any of them for one site with `ui` in `site.json`, for example `{"ui": {"skip_to_content": "Go to the content"}}`; an unknown key is an error. The text of the **pages** is content: when `language` changes, translate the pages.

To add a language: add a row to `LANGUAGES` (html lang, `og:locale`, `inLanguage`) and one complete entry to `UI` with the same keys as `en`, then set `language` and translate the pages and the legal texts. Slugs may be localized.

## Sitemap, robots.txt and llms.txt

`sitemap.xml` lists every published indexable page (no `publish: false`, no `noindex`, not the 404), home page first and the rest by URL, with `lastmod` equal to its `dateModified`. `robots.txt` is a static file in `src/static/`: `Allow: /` and `Sitemap: {{site_url}}/sitemap.xml`. `llms.txt` is a plain-text summary for AI assistants: name, description, contact, the published indexable pages in menu order and then the rest, and the machine-readable files. It is optional and costs almost nothing to keep honest, so the base ships it, but no major crawler has confirmed it reads these files yet; do not promise otherwise in its text.

## SEO and HTML contract

Every page the base ships, and every page an adapted site adds by copying `example/`, must meet this:

| Area | Rule |
|---|---|
| `<head>` | `charset`, viewport, a unique `title` (20–60 characters), a unique `description` (70–160), an absolute `https://` canonical, `robots` (`noindex` only on the legal pages and `404.html` if a page needs it), `theme-color` = `--bg`, `color-scheme`, `author` (the site name), `generator` (`legible`, with no version), complete `og:*`/`twitter:*`, `og:image` with `alt` and its real width/height |
| Language | `<html lang>` = `language`; `og:locale` and `inLanguage` agree with it |
| JSON-LD | One `@graph` per page: the main node (`/#business`), `WebSite`, and a `WebPage` or `ContactPage` plus a `BreadcrumbList` for the page itself. URLs and dates come from `{{page_url}}`/`{{page_updated}}`. `@id`s are unique. No `FAQPage` in the base (the validator still checks one if a site adds it: its visible text must match the JSON-LD). No empty field is published |
| Structure | One `h1`, no skipped heading levels, `<main id="main">`, a skip-to-content link, `alt` and `width`/`height` on every `<img>` |
| Links | Internal links are absolute with a trailing slash; every published page outside the menu/footer gets at least one contextual inbound link from another page's `<main>`; `contact/` carries at least 250 words and Home at least 120 |
| Crawling | `sitemap.xml` with `loc` and `lastmod`; `robots.txt` declares the sitemap; `404.html` is `noindex, follow` with no canonical |
| Facts | No invented number, price, hour or address published as real |

## Validator rules

`check_site.py` reads `dist/` and reports errors (always fail the build under `--strict`, which `--all` uses) and warnings (fail only under `--strict`).

| Area | Errors | Warnings |
|---|---|---|
| Metadata | missing `lang`, viewport, `title`, description or `robots`; non-HTTPS or mismatched canonical; `og:url` ≠ canonical; missing `og:image` file; the 404 with a canonical or `og:url` | title/description out of range; missing `og:*`/`twitter:*`; `og:title` ≠ `<title>`; missing `og:image:alt`; `og:image` under 1200 px wide or off the 1.91:1 ratio, or with a declared size that is not the file's; unusual `lang`/`og:locale`/`twitter:card` |
| Structure | not exactly one `h1`; empty heading | first heading not `h1`; skipped level; fewer than 250 words in `<main>` of an indexable page (120 on the home page) |
| Images | `<img>` without `alt` | `alt` over 125 characters; missing `width`/`height`; `<img>` without `src`/`srcset` |
| Links | broken internal link, anchor or resource; missing trailing slash; malformed `mailto:`/`tel:`; empty `href`; internal link using `http://` | external `http://` link; relative link; `target="_blank"` without `rel="noopener"`/`"noreferrer"`; no contextual inbound link |
| Leftovers | unresolved `{{marker}}` | `TODO` or `[CONFIRM` in visible text; a URL on `example.com`/`.org`/`.net` |
| Broken markup | one extra error naming the unclosed tag, only on a page that already has another error | — |
| Structured data | indexable page with no JSON-LD or invalid JSON; wrong `@context`; duplicate or undefined `@id`; missing main node or `WebSite` | `name` ≠ `<title>`; `dateModified` not ISO; `@type` neither text nor a list of texts |
| Duplicates | same title or description on two indexable pages | — |
| Site files | missing `index.html`, `404.html`, `sitemap.xml` or `robots.txt`; invalid or off-domain sitemap URL; indexable page missing from the sitemap, or a `noindex` page in it; `Disallow: /` for all crawlers | missing `llms.txt`; `lastmod` not ISO or ≠ `dateModified`; `robots.txt` without `Sitemap:` |

These checks are not a substitute for a browser, an accessibility review or a search engine's own tools.

### How to add a rule to the validator

Engine mode only (see `AGENTS.md`). Messages are literal strings written where they are emitted; the order of the rules is the order of the messages.

1. **Write one function** `rules_<topic>(ctx)` in `check_site.py`. `ctx` is a `PageCtx` (`rel_file`, `p` = the parsed page, `out`, `site_url`, `url`, `title`, `desc`, `indexable`, `is404`). Report with `ctx.E('message')` for an error and `ctx.W('message')` for a warning. Keep it at complexity ≤ 10 and ≤ 40 lines; split helpers (`_topic_part(ctx)`) if it grows. JSON-LD is already parsed in `ctx.p.ld_docs`; read nodes through `_ld_nodes` and text through `_as_text`, never assume a shape.
2. **Add it to `PAGE_RULES`** (the tuple above `check_page`). The position is the position of its messages in the output; put it last unless there is a reason. `TestPageRules.EXPECTED` in `tests/test_validator_infra.py` lists the names in order: update it.
3. **Add a row to the test table** in `tests/test_validator_rules.py`: `RULES` (change one string in a page of the clean project), `LD_RULES` (change the JSON-LD), `SITE_RULES` (site-wide rules, several files) or `MISSING_FILES`. Each row changes one thing and states the exact message expected on top of the clean base, which has no findings.
4. **Regenerate the golden file only for the new rows**: `UPDATE_GOLDEN=1 python3 -B -m unittest tests.test_validator_golden.TestGolden.test_golden_matches`, then read the diff: new entries only, no existing entry changed. A change in an existing entry means a message moved or changed and is a regression, not something to regenerate.
5. Run `python3 -B -m unittest discover tests` and `ruff check --select F,B,W,RET505,C416,SIM105,C901 --config "lint.mccabe.max-complexity=10" legible/check_site.py` (if `ruff` is installed). Add one line to `CHANGELOG.md`.

A site-wide rule (links, sitemap, duplicates, robots) is a function called from `run_checks`, not part of `PAGE_RULES`; its tests go in `SITE_RULES`.

## Prepublication readiness audit

```bash
python3 legible/check_site.py --prelaunch
```

The audit classifies unique source-level tasks as **blocking**, **conditional** or **optional** and reports `NOT READY`, `READY WITH REVIEW` or `READY`. Blocking items include starter identity values, configured sample contact data, sample copy on pages included in the public output, visible pending markers and a missing build output. Conditional items identify location/legal facts whose applicability is unknown or ask the owner to confirm a genuine conversion route when no email/phone is configured. A sample value found in generated output is promoted to blocking; a reusable reference page excluded from `dist/` is optional. Repeated occurrences of configured starter values are attached to their source finding rather than counted again. Only `NOT READY` exits 1; `READY WITH REVIEW` and `READY` exit 0. `site_url` is not flagged in `site.json` when `SITE_URL` or `--site-url` supplies it, but generated output is still checked. `build.py --all` prints a non-blocking summary. See [`docs/PRELAUNCH.md`](docs/PRELAUNCH.md) for the full policy, limitations and examples.

## Commands

| Action | Command |
|---|---|
| Tests, readiness build and local server | `python3 legible/run_all.py [--skip-tests] [--no-dev] [--port N]` |
| Production-style readiness build, wrapper | `./legible/build.sh [--out DIR] [--minify true\|false] [--strict]` |
| Create a page or article from a JSON file | `python3 -B -I legible/new_page.py page.json [--section blog] [--dry-run] [--date YYYY-MM-DD] [--root DIR]` (an example JSON: `python3 -B -I legible/new_page.py --template`) |
| Unified readiness report (builds `dist/`) | `python3 legible/check_site.py --readiness [--format json] [--strict] [--minify\|--no-minify] [--env-defaults]` |
| Validate an existing build | `python3 legible/check_site.py --dir dist --strict --site-url https://your-domain.com` |
| Plan a page from a blueprint | `python3 -B -I legible/design.py plan <blueprint> [--theme T] [--action KIND] [--type SchemaType] [--omit ID="reason"]… [--format json]` |
| Replace the main entity with a template | `python3 -B -I legible/design.py entity <template> [--type SchemaType]` |
| Add the legal drafts in a language | `python3 -B -I legible/design.py legal <language> [--informational]` (`en`, `es`) |
| Write a provisional logo | `python3 -B -I legible/design.py logo` |
| Give the home page the complete design of its trade | `python3 -B -I legible/design.py look <blueprint> [--edition E] [--form F] [--brand "#RRGGBB"\|none] [--has photo] [--art A] [--replace]` |
| Deal three visual options, with previews | `python3 -B -I legible/design.py options <blueprint> [--pieces] [--name NAME] [--seed TEXT] [--has photo\|facts]… [--preview] [--format json]` |
| Change the header layout | `python3 -B -I legible/design.py header <bar\|centered\|masthead>` |
| Change a page's hero layout | `python3 -B -I legible/design.py hero <stack\|split\|editorial\|band> [--page P] [--drop]` |
| Give a section another form | `python3 -B -I legible/design.py variant <composition> <variant\|default> --page P` |
| Show the layout signature | `python3 -B -I legible/design.py signature [--page P] [--format json]` |
| Notes on resemblance to the generic look | `python3 legible/check_site.py --design-review` (never fails) |

`run_all.py` runs the tests, then `check_site.py --readiness --env-defaults`, then `dev.py`, in that order. Unittest progress dots and its final summary remain visible in real time. Successful test stdout is suppressed because it can contain reports for temporary fixture projects; the report of the actual source build is the readiness one. When tests fail, captured test stdout is replayed for diagnosis. That report shows the minification settings in use.

The command accepts `--skip-tests` or `--no-dev` to omit a step. In normal development mode it adds `--allow-not-ready`, so publication blockers and non-strict `REVIEW` warnings do not prevent the local server from starting; build/technical `FAIL` results and warnings promoted to failures by strict mode still stop the workflow. With `--no-dev`, it omits `--allow-not-ready` and acts as a release-readiness gate. The final `dev.py` step builds the separate `.dev-dist/` tree for the live-reloading server; it does not rebuild `dist/`. `build.sh` runs the same readiness pipeline without tests or a server, and does not allow publication blockers. Both entry points preserve `SITE_URL`, `CSS_MINIFY` and `CHECK_STRICT` behaviour: unset or anything other than `FALSE` keeps minifying and strict validation on.

## Schema.org type by kind of site

The main node's `@type` in `entity.json` is the real type of the site, as text or as a list (`["Restaurant", "LocalBusiness"]`); start from the blueprint's entity template (`design.py entity`), whose fields are all markers. Use the most specific type that fits; fall back to `LocalBusiness` for a business with no better match, or `Organization` for anything else. Check the type exists on schema.org before writing it.

| Kind | Typical `@type` |
|---|---|
| Food and drink | `Restaurant`, `CafeOrCoffeeShop`, `Bakery`, `BarOrPub` |
| Health | `Dentist`, `Physician`, `MedicalClinic`, `VeterinaryCare` (as a list with `LocalBusiness`) |
| Beauty and wellness | `HairSalon`, `BeautySalon`, `DaySpa` |
| Trades and home services | `Plumber`, `Electrician`, `HVACBusiness`, `GeneralContractor` |
| Professional services | `AccountingService`, `LegalService`, `RealEstateAgent`, `ProfessionalService` |
| Retail | `Store`, `ClothingStore`, `BookStore`, `Florist` |
| Lodging | `Hotel`, `BedAndBreakfast`, `LodgingBusiness` |
| Software project | `SoftwareApplication` or `SoftwareSourceCode` |
| Portfolio or person | `Person` |
| Directory or catalogue | `Organization`, plus an `ItemList` added by the site on the pages that list entries |

### Primary action and omitted sections

Each blueprint offers several real actions (`action_options`): hospitality, for example, `booking`, `visit`, `call` and `order`. The blueprint's `primary_action` is only the default. Ask the owner which one is real and pass it with `--action`; the plan then names the `site.json` keys that can carry its route (`visit` needs `street_address`, `call` needs `phone_e164`, `register` needs `registration_url`…) and warns when none is set. Pass `--omit ID="reason"` for each conditional section left out, so the proposal lists them; each line of the plan starts with that id, followed by its composition (`07. guest-feedback (testimonials)`). Pass `--type` with the Schema.org type that matches the activity: without it the entity command leaves the type for you to choose, because the first type of the list is not a default. The `local-business` template also offers empty `priceRange`, `servesCuisine` and `paymentAccepted`: fill them only with confirmed facts.

## Deployment

Reference for people; an AI building a site does not handle this (`AGENTS.md`).

Publish `dist/` on any static host (Cloudflare Pages, GitHub Pages, Netlify, Render, S3 behind a CDN, Nginx):

```text
Build command:      bash legible/build.sh
Publish directory:  dist
Environment:        SITE_URL=https://your-domain.com
                    PROJECT_MODE=production
```

The readiness command exits non-zero for `NOT READY`, so the host will not publish a project with blocking publication tasks. `build.sh` is the recommended deployment entry point; `python3 legible/check_site.py --readiness --minify --strict` is its Python-only equivalent.

`wrangler.toml` at the root serves `dist/` as static assets on Cloudflare Workers: build, then run `npx wrangler deploy`. Change its `name` to your own project, or delete the file if you deploy elsewhere; the engine does not read it.

## Themes, blueprints and compositions

`legible/resources/design/` contains the 12 shared themes, 10 validated page blueprints and 20 section compositions. These files are owned by the engine, shared by every site and kept separate from executable Python code. A **blueprint** is a read-only page plan (audience, goal, ordered sections, the primary action and its alternatives, the main-entity template and inclusion conditions); a **theme** controls the visual identity; a **composition** provides reusable section HTML and CSS. Together they separate what the site must achieve, how it should look and how each section should present its content. `legible/design.py` reads and validates this catalogue and applies themes/compositions to one project's `src/`; its `theme`, `add` and `remove` commands do not edit the engine catalogue. The script is standard-library-only and does not change the build, validator or tests. The catalogue guide is [`docs/design/README.md`](docs/design/README.md). The source theme previews are in `docs/design/previews/` and can be opened locally with `python3 -m http.server 8000`. They are documentation assets, not production build inputs. The public Design System page lists all twelve themes and presents their actual background, surface, accent and text tokens.

**Layouts.** The arrangement is separate from the theme. A header layout (`resources/design/headers/*.css`) only adds CSS to the shared header markup; a hero layout (`heroes/<name>.html` and `.css`) rewrites the hero's markup and keeps its content; a composition variant (`compositions/variants/<slug>/<variant>.css`) is a modifier class `<slug>--<variant>` on the section. `design.py` writes each of them into `src/css/site.css` as a marked block, between the theme and the compositions, and keeps only the parts the site uses, so changing a layout and changing it back leaves the files byte-identical. Every file in these folders declares its shape (`cards`, `columns`, `list`, `media`, `split`, `text`, `table`, `band`), and `legible/layouts.py` reads them to build the layout signature `header | hero | shape shape …` of each page. Blueprints list `header_options` and `hero_options`; `design.py plan` picks the forms of the sections so that two neighbours do not share a shape, and `design.py options` (in `legible/proposal.py`) deals three complete proposals, seeded with the business name. `check_site.py --design-review` is advisory: it prints the signatures and notes the default header and hero together on the home page, and runs of three or more sections with the same non-text shape. See [`docs/design/README.md`](docs/design/README.md#layouts-header-hero-and-section-shapes).

### Project-specific design and the reserved overrides path

| Need | Current location | Current engine behaviour |
|---|---|---|
| Use a shared visual identity | `legible/resources/design/themes/` via `python3 -B -I legible/design.py theme NAME` | The theme is applied to the project's `src/css/site.css`; `theme_color` and `color-scheme` are updated transactionally. Brand assets under `src/static/` are never modified. |
| Add/remove a shared section composition | `legible/resources/design/compositions/` via `design.py add/remove` | HTML is written/printed for pages under `src/pages/`; composition CSS is written into `src/css/site.css`. |
| Make a site-specific CSS adjustment | `src/css/site.css` | Active project stylesheet; custom rules must preserve the token-only colour contract and pass the shared accessibility audit. |
| Propose a future site-owned theme/composition override | `src/design/overrides/` | **Reserved only.** The directory currently contains `README.md`; no schema, loader, fallback or precedence is implemented. Files placed there are ignored and do not affect a build. |
| Read about or preview the catalogue | `docs/design/README.md` and `docs/design/previews/` | Source previews are documentation-only. The public Design System page includes the catalogue and actual palette swatches. |

Do not put per-site assets in `legible/resources/design/`, and do not put override files in `src/design/overrides/` expecting them to work. Until a separately approved override resolver exists, use the public theme/composition commands and `src/css/site.css`. Any future resolver must define its schema, conflict handling and precedence explicitly, preserve transactional theme validation, and include isolation tests proving one project's overrides cannot mutate another project's shared catalogue.

| Command | Writes |
|---|---|
| `theme NAME` | The theme's values over the same tokens in the first `:root` of `site.css` (tokens the base lacks go between `/* theme tokens */` and `/* end of theme tokens */`); its rules as section 11 (`/* ---- 11. Theme: NAME ---- */` … `/* ---- end of theme ---- */`); `theme_color` in `site.json` (= `--bg`) and the `color-scheme` meta in `layout.html`. It never changes files under `src/static/`. |
| `add NAME [--page PAGE] [--before ID \| --after ID]` | The composition's CSS as a section 12 block (`/* ---- 12. Composition: NAME ---- */` … `/* ---- end of composition: NAME ---- */`), once; with `--page`, its marked `<section>` is inserted before/after a complete existing section or before `</main>`; without it, the HTML is printed |
| `remove NAME` | Takes that CSS block out and names the pages whose HTML still uses its classes |
| `list` | Writes nothing: themes, page blueprints and compositions with their summaries |
| `blueprint list` | Validates and lists all page blueprints |
| `blueprint show NAME [--format text\|json]` | Prints one validated page plan; JSON format is suitable for an AI agent or another tool |
| `blueprint validate` | Checks each blueprint's schema, theme suggestions and composition references; writes nothing |
| `plan BLUEPRINT [--theme NAME] [--format text\|json]` | Resolves one blueprint, a selected/default theme and ordered composition guidance into a single read-only plan for an AI author |

- **Blueprints are advisory, not templates.** They never modify HTML. Each must start with one required hero and end with one required conversion section; the middle may use existing compositions or a custom section. Only optional sections whose evidence/material conditions are met should be built. Duplicate composition references are rejected because composition HTML contains fixed IDs. The catalogue tests also require every composition to be referenced by at least one blueprint, so reusable patterns remain connected to a documented site purpose.
- **The unified `plan` command is read-only.** `plan BLUEPRINT` uses the blueprint's first theme suggestion as the default. `plan BLUEPRINT --theme NAME` allows an explicit theme override, including a theme outside the suggested list; the output records whether the choice came from the blueprint or was an override, and whether it is one of the suggestions. The owner's confirmed brand direction always takes precedence. Text and JSON outputs carry the same ordered sections, inclusion conditions, composition usage notes and authoring rules. JSON is useful when another AI workflow or tool needs to consume the plan without parsing prose. The command does not create HTML, decide whether optional evidence exists, or write project files.
- **Reversible.** `theme terminal` gives back the base byte for byte; `add` then `remove` gives back the stylesheet. Applying the same theme twice changes nothing the second time.
- **Every theme sets every token that `terminal` sets**, so a value from the previous theme never stays behind. Colours are `#RRGGBB`; the rules after `/* ---- Character ---- */` use only `var(--…)`, no font name, no colour.
- **Composition classes carry the composition's name** (`.facts`, `.facts-item`), so two never collide, and each is used by its own HTML. A composition section has one `h2` with the id `NAME-title`; to use one twice on a page, change the ids of the copy by hand.
- **Fonts.** The system-fonts rule stands. A theme inspired by a web font names the nearest system faces per platform in its `fonts:` header and gets close with `font-weight`, `letter-spacing`, `text-transform`, `line-height` and `font-variant-numeric`.
- **Tests.** `tests/test_design.py` runs the stylesheet, accessibility and smoke tests of `test_site.py` again on a copy with each theme and every composition on the home page, builds every composition alone with the strict validator, and checks blueprint schemas and cross-references as well as positioning, sample-copy guards, path safety, rollback, token sets, class names and reversibility.
- **Credits.** The idea comes from Hallmark (`/hallmark`); `orchard`, `desk` and `sticker` adapt its Garden, Coral and Sticker themes, under the MIT License (see `NOTICE`). The implementation is `legible`'s own.

### Colour accessibility enforcement

`legible/accessibility.py` is the single source of truth for WCAG contrast calculations, semantic foreground/background relationships, thresholds and diagnostics. It uses only Python's standard library. The system policy requires **4.5:1 for every text role** (deliberately conservative, including large headings) and **3:1 for functional graphical information, control boundaries and icons**. Alpha colours are composited over an explicitly known opaque backdrop before luminance is calculated; the threshold comparison uses the unrounded ratio.

#### Policy coverage

`CONTRAST_RULES` contains 32 explicit semantic token pairs. They cover four text roles (`--text`, `--text-soft`, `--text-muted`, `--accent`) across four shared surfaces (`--bg`, `--bg-header`, `--bg-alt`, `--surface-2`); informational, warning and success labels; filled actions in normal and hover states; functional control edges on the shared surfaces; the WhatsApp icon in normal and hover states; and text, boundaries and focus on the translucent secondary-action and menu-toggle overlays. Theme-specific `.dark-band` text and lead text are checked from the actual declarations found in the candidate stylesheet, so these checks add to the 32 fixed pairs when the theme defines that component.

This is a semantic matrix, not a Cartesian product of every colour against every background. Every pair must correspond to an actual component or state. Missing required tokens, duplicate `:root` declarations, unresolved token references, unsupported colour values, cyclic references and translucent backgrounds without a known opaque backdrop fail closed. The supported colour parser handles `#RGB`, `#RGBA`, `#RRGGBB`, `#RRGGBBAA`, `rgb()`/`rgba()` values and `transparent`; token references through `var()` (including a fallback) are resolved recursively. It is intentionally not a complete CSS parser and does not evaluate arbitrary CSS expressions, selectors, browser cascade, images or computed styles.

The module's reusable calculations are `parse_color()`, `composite()`, `relative_luminance()`, `contrast_ratio()` and `meets_contrast()`. `audit_stylesheet(css, source=...)` returns an `AuditReport` with build-blocking `errors`, non-blocking `review_notes`, `checked_pairs` and a `passed` property. **`passed` means only that `errors` is empty; it does not mean there are no `review_notes` or that the page has full WCAG conformance.** `format_failures()` renders blocking diagnostics; `format_review_notes()` renders visual-review notes. Do not duplicate these functions, the thresholds or the matrix elsewhere.

**Supported body gradient.** The template's two-layer radial glow (`--glow-1` over `--glow-2` over `--bg`) is now audited rather than left as a generic manual-review warning. The auditor builds a conservative per-channel RGB envelope from those three opaque colours. Every browser-composited result of the two translucent layers must lie inside that envelope; the auditor then proves that each body text/foreground token (`--text`, `--text-soft`, `--text-muted`, `--accent`, `--info-soft`, `--success`, `--warn`) remains at least 4.5:1 from the entire envelope. This deliberately checks more combinations than the actual gradient geometry can render. If a foreground luminance falls inside the conservative envelope, the audit fails closed instead of assuming it passes. The gradient palette has been adjusted slightly to preserve margin, without removing the visual glows.

Other gradient syntaxes, CSS background images and effects that do not match this explicit contract remain non-blocking visual-review notes. A note is **not** a pass: it means the rendered result needs inspection. These notes are separate from validator warnings and remain non-blocking even with `check_site.py --strict`; strict mode escalates validator warnings only. The normal validator prints any remaining notes:

```bash
python3 legible/check_site.py --dir dist
```

**Colours outside `:root` and removed focus outlines.** The pairs above are pairs of tokens, so they say nothing of a colour written in another rule. `stylesheet_findings(css)` lists those colours and every `outline: none` or `0` of `src/css/site.css`. They are conditional tasks of `--prelaunch` and `--readiness`, not errors or validator warnings, so they never fail a build. See [`docs/PRELAUNCH.md`](docs/PRELAUNCH.md#stylesheet-conditional).

`check_site.py --prelaunch` is the focused prepublication audit; it does not run the generated-CSS audit. `check_site.py --readiness` builds the current source and combines build, generated-output validation, SEO/site integrity, automated accessibility, publication, commercial and legal review in one report, reusing the existing checks. See [`docs/READINESS.md`](docs/READINESS.md) for the report contract and [`docs/PRELAUNCH.md`](docs/PRELAUNCH.md) for publication finding rules.

#### Mandatory enforcement points

The same `audit_stylesheet()` is called at three boundaries:

1. **Theme application — `design.py theme NAME`.** It audits the complete candidate stylesheet before staging any source-file change. An inaccessible theme is rejected transactionally; `site.json`, `layout.html` and `site.css` remain untouched.
2. **Build preflight — `build.py`.** It audits `src/css/site.css` before `_prepare_output()` can clear or create the destination directory. This is mandatory even with `--no-validate`; that flag skips the ordinary site validator only. A failed audit leaves an existing output directory untouched.
3. **Generated-site validation — `check_site.py`.** The normal validation path independently audits `dist/css/site.css`, so a manually copied or modified build is covered too. A missing generated stylesheet is an error because accessibility cannot be checked.

#### Tests and limits

`tests/test_accessibility.py` protects the calculation and central policy: black/white contrast, alpha composition, required backdrops, RGB syntax, exact thresholds, missing/duplicate tokens, WhatsApp regression, supported-gradient enforcement and fallback review notes for unsupported gradients. `tests/test_site.py` protects the build preflight (including `--no-validate` and preservation of existing output) and the generated-CSS audit. `tests/test_design.py` applies the same checks to all 12 themes with all 20 compositions and verifies that an inaccessible theme is rejected without partial writes. Run the focused groups with:

```bash
python3 -B -m unittest discover -s tests -p test_accessibility.py
python3 -B -m unittest discover -s tests -p test_site.py
python3 -B -m unittest discover -s tests -p test_design.py
```

This audit guarantees only the known colour relationships represented in the design system; it is **not a certification of full WCAG 2.2 conformance**. Automated browser audits such as Lighthouse or PageSpeed Insights are useful supplementary checks, but a report with no contrast findings does not certify all WCAG criteria or replace manual inspection. Criterion 1.4.1 (meaning must not depend on colour alone), images, charts, backgrounds that need visual inspection, rendered focus visibility and geometry, keyboard operation, semantic markup and assistive-technology support need separate review. Criterion 2.4.11 concerns focus not being entirely obscured; it is not a contrast threshold. The WhatsApp float uses an explicitly declared white icon and darker green normal/hover tokens that meet the 3:1 non-text threshold.

## Brand and design notes

- **Logo:** the starter site has one `src/static/images/logo.svg`, used in the header, footer and Schema.org `logo`. It retains its vector paths, viewBox, transparent background and intrinsic ratio. The optimiser removes only insignificant XML formatting whitespace; it does not rewrite path coordinates, attributes, CSS, comments or textual content. `--logo-ratio` in `:root` is the displayed logo's width/height and `.brand-logo` / `.footer-logo img` read it. Applying a theme never modifies this file or any other brand asset.
- **Social image:** `src/static/images/og-image.jpg` is JPEG at 1200×630 (the 1.91:1 ratio social networks crop to); the build reads its dimensions from JPEG SOF markers without decoding it. **`apple-touch-icon.png`** is 180×180; **`favicon.ico`** is at the static root and carries 16, 32 and 48 px. Open Graph declares `image/jpeg`. A page can have its own image, JPEG or PNG: see [Social card of a page](#social-card-of-a-page). If the JPEG is missing or unreadable, the build warns and leaves `{{og_image_width}}`/`{{og_image_height}}` empty instead of guessing.
- **Static image optimisation:** see [Lossless image optimisation](#lossless-image-optimisation) and [`docs/IMAGE_OPTIMIZER.md`](docs/IMAGE_OPTIMIZER.md).
- **Light themes:** nine ship in the catalogue (`orchard`, `desk`, `sticker`, `atelier`, `coast`, `swiss`, `mediterranean`, `estate`, `play`); `terminal`, `cobalt` and `noir` are dark. A new palette is expressed by overriding tokens in `:root` (no selector elsewhere sets a colour). `legible/accessibility.py` owns the shared contrast policy and audits every semantic role, including text, states, surfaces, functional controls and translucent overlays. The catalogue tests run that same engine for every theme/composition combination; do not maintain a separate contrast checklist in tests or documentation.

## Recipes

- **A site in Spanish:** set `language: "es"` in `site.json`; the interface texts switch automatically (`ui_*`, see "Interface texts and languages"). Translate the page content and the legal text by hand; slugs may be localized (rename the folder and update `nav`/`legal_nav` and every link). Legal pages keep their `legal_page` front matter, which is how the legal review finds them at any route.
- **A directory with no prices:** use `Organization` for the publisher and add an `ItemList` node in `entity.json` or on the listing page's own JSON-LD; one page per entry, each a plain page copied from `example/`.
- **Changing the `@type`:** edit the main node's `@type` in `entity.json` (text or list); nothing else in the engine reads it.
- **Adding hours or social profiles:** add `openingHoursSpecification` or `sameAs` directly to the main node in `entity.json`; they are plain JSON-LD, not markers, so no engine change is needed.
- **A different look:** `python3 -B -I legible/design.py theme NAME`, then compositions for the home page (`add NAME --page src/pages/index.html`).
- **Changing the palette:** edit colour tokens in `:root` only; apply the theme and rerun the suite. `legible/accessibility.py` is the authoritative policy; tests must consume it rather than maintaining their own matrix.
- **Blocking a specific bot in `robots.txt`:** add its own block before the general one, for example:
  ```text
  User-agent: GPTBot
  Disallow: /

  User-agent: *
  Allow: /
  ```
- **Real local SEO:** `legible` has no `geo.*` meta tags or coordinates; what actually affects local search is a consistent NAP (name, address, phone — the same across `site.json`, directories and any other listing) and a claimed, complete Google Business Profile. Keep both in step with the site by hand.

## Glossary

| Term | Meaning |
|---|---|
| Marker | `{{key}}`, replaced once at build time |
| Front matter | The `---`-delimited block at the top of a page |
| JSON-LD / `@graph` | Schema.org structured data; one per page, merging the business nodes with the page's own |
| Indexable | A page without `noindex` that is not the 404; it belongs in the sitemap |
| Strict mode | Validator warnings also fail the build (`--strict`, or `--all` unless `CHECK_STRICT=FALSE`) |
| `llms.txt` | Plain-text summary of the site for AI assistants; optional |
| Sample copy | Short descriptive text written where the user gave no wording; marked `<!-- SAMPLE COPY -->` and found by `--prelaunch` |
| Prepublication audit | `check_site.py --prelaunch`: focused blocking/conditional/optional tasks; see `docs/PRELAUNCH.md` |
| Unified readiness report | `check_site.py --readiness`: combines build, validator, SEO, accessibility, content, conversion and legal review; see `docs/READINESS.md` |
| Engine mode | The session in which an AI may change `legible/` or `tests/`, only after the user confirms (`AGENTS.md`) |


## Default website and project modes

The repository's default site is the real Legible project website, with product information, user-facing documentation, first steps, design catalogue, architecture and scope pages. It is not a fictional local business. It deliberately contains no invented domain, postal address, email, telephone number or legal identity. The site can be built and previewed locally before its owner buys or assigns a domain.

`project_mode` is a lifecycle setting:

- `starter`: local preview mode. If `site_url` is empty, the build uses `https://legible.invalid`, a reserved non-public origin. Published pages receive `noindex, follow`; this keeps local metadata structurally testable without pretending a public domain exists.
- `production`: deployment mode. A real HTTPS `site_url` is mandatory. Pages use the normal index/follow policy unless a page explicitly overrides it. The prepublication audit remains mandatory and legal applicability must be reviewed by the owner.

A URL override (`SITE_URL` or `--site-url`) does not change `project_mode`: a domain alone is not consent to publish. The switch is explicit, either `project_mode: production` in `site.json` or `PROJECT_MODE=production` in the build environment, and it belongs after content and legal review. The environment variables let one repository build as a starter preview locally and as a production site on a host, or as several sites with different URLs, without editing `site.json`. `PROJECT_MODE=production` without a real HTTPS URL fails the build before anything is written.

**Starting another site from this base.** While `site_name` is `Legible`, `project_mode` is `starter` and `site_url` is empty, `legible start` treats `src/` as the shipped base: the new project's site replaces the Legible pages, `site.json` and `entity.json`, and the source-only references (`example/`, `contact/` and the legal drafts) stay available. Any other state counts as an adapted site, and `legible start` first asks whether to start over or continue.

**Deploying a starter preview.** `bash legible/build.sh` exits non-zero while the project is in `starter` mode, so a host that runs it as its build command (Cloudflare Workers Builds, Pages, Netlify) reports a failed build. This is intended. To publish, set the real HTTPS `site_url` (a `*.workers.dev` address counts) and `project_mode: production`, in `site.json` or as the host's build variables `SITE_URL` and `PROJECT_MODE`, then rebuild.
