<div align="center">

<img src="readme-logo.svg" alt="legible" width="380">

**A lightweight static-site generator for small sites with one main entity (a business, a project or a person), built with Python's standard library.**

**Official website: [legible.tirolibre.org](https://legible.tirolibre.org/)**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Runtime dependencies: none](https://img.shields.io/badge/runtime%20dependencies-none-2ea44f)](#requirements)
[![Client-side JavaScript: none](https://img.shields.io/badge/client--side%20JavaScript-none-ff6b6b)](#requirements)
[![Schema.org](https://img.shields.io/badge/structured%20data-Schema.org-1a73e8)](https://schema.org/)
[![Version 3.1.0](https://img.shields.io/badge/version-3.1.0-blue)](CHANGELOG.md)
[![MIT License](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

</div>

<p align="center">
<img src="docs/design/legible-tour.gif" alt="Six slides about legible. 1: every trade gets its own design, with home pages from a café to a book fair. 2: your brand colour, still easy to read, on the same site in yellow, magenta and violet. 3: unconfirmed prices stop the launch. 4: fast and accessible, with 100 in the four Lighthouse scores of a café home page. 5: clear to search engines and AI, with the opening hours on the page and in its structured data. 6: nothing to install but Python; type legible start to your AI assistant." width="100%">
</p>

<p align="center"><sub>The businesses shown are fictional. Their designs are six of the ten <a href="#themes-blueprints-and-compositions">looks</a>.</sub></p>

## Overview

`legible` turns the files in `src/` into a static website for one main entity: a business, a project or a person. It generates page metadata, Schema.org JSON-LD, a sitemap, `robots.txt` and `llms.txt`, then validates the compiled output against a built-in checklist.

The aim is predictable, inspectable output — not guaranteed rankings, indexing, rich results, traffic or AI citations. The included website is the Legible project itself, with product information and documentation. It starts in local-preview mode without a public domain; configure an owner-controlled HTTPS domain and switch to production only after the release and legal reviews.

Fresh installation and first-run instructions are in [`docs/INSTALLATION.md`](docs/INSTALLATION.md); the stabilization record is [`docs/RELEASE_AUDIT.md`](docs/RELEASE_AUDIT.md). The technical reference — architecture, data model, marker catalogue, validator rules — lives in [`DOCUMENTATION.md`](DOCUMENTATION.md). The procedure an AI assistant follows to adapt the base is [`AGENTS.md`](AGENTS.md). For audits, distinctive design and engine changes, [`SKILLS.md`](SKILLS.md) sets the level of rigour expected (in Spanish).

## Requirements

- Python 3.10 or newer. No third-party packages for building, validating or testing.
- No client-side JavaScript and no external resources: one stylesheet, system fonts. A site whose owner asks for a script or a program of its own keeps it outside the engine: see [`docs/SITE_CODE.md`](docs/SITE_CODE.md).
- `bash` is only needed for the `legible/build.sh` convenience wrapper; the Python readiness command works without bash.

## Quick start

For a fresh ZIP installation, see [`docs/INSTALLATION.md`](docs/INSTALLATION.md).

Run these from the project root:

```bash
python3 legible/run_all.py                   # tests + readiness build + local server

# Or prepare a deployment without tests or a local server:
bash legible/build.sh
```

Open `http://localhost:3001/` while the server runs (not with `file://`: internal links are absolute paths). Stop it with `Ctrl+C`.

The included Legible website starts with `project_mode: starter` and no public `site_url`. Local builds use the reserved `https://legible.invalid` origin and mark pages `noindex`. Before publishing, set the real HTTPS `site_url`, change `project_mode` to `production` and complete the prepublication review. On a host you can leave `site.json` as it is and set the build variables `SITE_URL` (the URL) and `PROJECT_MODE=production` (the mode, in any case: `PRODUCTION` works too) instead; `SITE_URL` alone never switches the mode. The same repository can then build several sites, each with its own URL.

## Build a site with an AI

The repository (or a ZIP of it) contains the Legible project website as its default site. To adapt it for another project, attach it to an AI assistant and give one command, always in English whatever language you speak:

| Command | What happens |
|---|---|
| `legible start` | No data: adaptive interview in two rounds (at most eight initial questions, with essential follow-ups only), then a proposed design plan; build after owner confirmation |
| `legible start name: …; activity: …` (or a URL, ZIP, document or images) | Quick start: inspect supplied material, reuse known facts and ask only for a consequential missing decision |
| `legible continue` | Keeps working on a site already adapted |
| `legible help` | Explains `legible` and this command list |

The assistant follows [`AGENTS.md`](AGENTS.md) and the detailed [adaptive project-intake guide](docs/PROJECT_INTAKE.md). It distinguishes 23 project types from an open-ended activity/sector list, secondary characteristics, audience and the real conversion goal; it inspects supplied material before asking and distinguishes confirmed facts from inference and pending information. It selects an existing blueprint and theme with `design.py plan` before writing pages. It edits `site.json`, `entity.json`, pages, navigation and design tokens, never invents facts, and marks generic placeholder copy with `<!-- SAMPLE COPY -->`. Directories and publications can be represented as manually maintained static pages, but the current engine is not a dynamic directory, CMS, form platform or shop with checkout. For a new page, article or guide it writes a JSON file and runs `legible/new_page.py`. It does not edit `legible/` or `tests/`, and it does not handle deployment. A request to change the engine itself only proceeds as an explicit, confirmed **engine mode**, recorded in `CHANGELOG.md`.

## Themes, blueprints and compositions

Sites built with `legible` share the engine and its guarantees, not their look or information architecture. A **theme** sets the material of the whole site (palette, type, corners, rules, surfaces); a **blueprint** describes the page's purpose, audience, section order and conversion action; a **composition** sets the shape of one section (a signed letter, a price list, a ruled index, questions that open in place). The shared catalogue is owned by the engine in [`legible/resources/design/`](legible/resources/design/), while its guide and manual previews live under [`docs/design/`](docs/design/README.md): twelve themes (`terminal`, the default, `orchard`, `desk`, `sticker`, `atelier`, `cobalt`, `coast`, `noir`, `swiss`, `mediterranean`, `estate` and `play`), ten page blueprints and twenty compositions. It gives a project three independent choices: a visual identity, a page strategy tied to its audience and conversion goal, and reusable patterns for the individual sections. Static source previews for every theme live in [`docs/design/previews/`](docs/design/previews/); the public Design System page explains all twelve themes and shows their actual palette tokens. The full standalone demos remain repository documentation, not part of the production site. Blueprints are planning contracts, not fixed HTML templates: their middle sections are included only when the required facts or genuine assets exist. The read-only `design.py plan` command combines a blueprint, a chosen/default theme and ordered composition notes into one text or JSON hand-off for the AI author. Compositions can be inserted at the end of `<main>` or before/after an existing section by its unique HTML id; inserted sample content is marked for the prelaunch check.

**Looks** go further: ten complete home pages, one per blueprint, each drawn from an object of the trade (the printed menu of a bar, the floor plan of an estate agency, the poster of an event), in three editions of colour and lettering, with or without photographs. They add no script, font or image.

When a page is built from pieces, its arrangement is a further choice, made by the owner by looking. Three **header layouts** (`bar`, `centered`, `masthead`), four **hero layouts** (`stack`, `split`, `editorial`, `band`) and nine **composition variants** (a features list, a mosaic gallery, a price list in columns…) change where things sit without touching the content. `design.py options` deals three complete proposals for the business (A, the safest; B, the most different; C, in between), seeded with its name so that two businesses of the same kind are not dealt the same set, and `--preview` writes a static page that shows the three side by side. Each page's arrangement reads as a short signature, such as `masthead | editorial | list media band`, and `check_site.py --design-review` points out, without blocking anything, a home page that keeps the default header and hero together or a run of three sections with the same shape.

```bash
python3 -B -I legible/design.py list
python3 -B -I legible/design.py blueprint list
python3 -B -I legible/design.py blueprint show hospitality
python3 -B -I legible/design.py plan hospitality --format json
python3 -B -I legible/design.py blueprint validate
python3 -B -I legible/design.py look hospitality --edition oxblood --replace
python3 -B -I legible/design.py look hospitality --brand "#5B2C83"  # the same look in the brand's colour
python3 -B -I legible/design.py theme orchard
python3 -m http.server 8000  # then open http://localhost:8000/docs/design/previews/
python3 -B -I legible/design.py add price-list --page src/pages/index.html --after what-title
python3 -B -I legible/design.py options hospitality --name "Bar Colón" --preview
python3 -B -I legible/design.py header masthead
python3 -B -I legible/design.py hero editorial
python3 -B -I legible/design.py variant features list --page src/pages/index.html
python3 -B -I legible/design.py signature
python3 legible/check_site.py --design-review
```

### Where design resources live

The repository has explicit ownership boundaries:

- `legible/resources/design/` is the engine-owned, shared catalogue (themes, blueprints and compositions). Site adaptation must not edit these shared files to customise one project.
- `docs/design/` contains the catalogue guide and source previews. They are documentation, not engine runtime inputs. The public Design System page summarises the themes and shows their real palette tokens; the standalone preview documents remain outside `dist/`.
- `src/css/site.css` is the active place for a site's own CSS adjustments; the `design.py theme` command applies an official theme there.
- `src/design/overrides/README.md` documents a **reserved future extension point**. The current engine has no override schema, resolver or precedence rule and does not read files from that directory. Adding a file there has no effect; do not use it as if automatic overrides were implemented.

See [`docs/design/README.md`](docs/design/README.md#ownership-and-locations), [`DOCUMENTATION.md`](DOCUMENTATION.md#structure) and [`src/design/overrides/README.md`](src/design/overrides/README.md) for the full ownership contract.

The idea comes from [Hallmark](https://github.com/Nutlope/hallmark) (`/hallmark`), a design skill for AI coding agents that deals each project a theme so that generated sites stop converging on one look. `legible`'s themes and compositions are **our own implementation** of that idea, built to `legible`'s rules:

| | Hallmark | `legible` |
|---|---|---|
| Page structure | Agent draws the page anatomy for the job | Agent starts from a validated, editable blueprint and adapts it to confirmed content |
| Layout | Agent chooses the layout | The owner picks one of three seeded proposals (header, hero, section forms) from a static preview |
| Runtime | Node.js scripts and a headless browser for its checks | Python standard library only, like the rest of `legible` |
| Fonts | Web fonts per theme | System fonts only: each theme names the closest face on every platform and recreates the rest with CSS (weight, tracking, case, figures) |
| Client-side JavaScript | A small script for image slots | None |
| Motion | One reveal animation allowed | None |
| Images | Stand-in photographs from Wikimedia Commons | Only the site's own images, from the same domain |
| Checks | Its own linter, outside the build | The same test suite and strict validator as the base: every theme, with every composition, passes them |
| Result | Each run of an agent may differ | Deterministic: the same theme and sections on the same data build the same files |

Nothing to install, nothing fetched when the site is built or viewed, no third-party request from the visitor's browser, and no theme can weaken accessibility or the rule against invented facts.

## What the expanded catalogue adds

- **More visual range:** twelve complete themes make it possible to give different businesses, products and projects a recognisable look without introducing downloaded fonts, external assets, JavaScript or motion.
- **Better starting structures:** ten blueprints cover distinct goals, from booking a visit or requesting a quote to presenting a property, course, event or software product. Their conditional sections are included only when there is real material to support them.
- **Reusable sections:** twenty paired HTML/CSS compositions cover common content patterns, from teams and testimonials to comparisons, specifications, timelines and before/after work. They can be placed in the intended order instead of recreated for every site.
- **Its own arrangement:** header layouts, hero layouts and composition variants give two sites with the same theme and blueprint a different page; the owner chooses between three proposals with previews.
- **A repeatable AI hand-off:** `design.py plan` resolves the blueprint, theme and ordered section guidance into text or JSON. It is read-only, deterministic and explicit about what the author still has to decide.

The catalogue is a set of adaptable starting points, not a collection of rigid templates. See [`docs/design/README.md`](docs/design/README.md) for every item, the theme previews, the workflow and the rules for extending it. Run `python3 -B -I legible/design.py list` to inspect it and `python3 -B -I legible/design.py plan BLUEPRINT --format json` to produce a validated design hand-off.


Run `python3 legible/check_site.py --legal-review` for a source-code inventory of legal-page status and possible forms, cookies/storage, analytics, tag managers, embeds and third-party resources. The inventory is not a compliance verdict; verify deployed behaviour and provider-side processing. The starter legal pages are unpublished drafts until completed and reviewed. See [`docs/LEGAL_REVIEW.md`](docs/LEGAL_REVIEW.md).

## First run: the Legible project website

The included site is the real Legible project website, with product information, documentation, getting-started instructions, design catalogue, architecture and scope pages. It is not a fictional business and does not ask you to invent a company name, domain, phone number, postal address or legal identity.

The default configuration uses `project_mode: starter` and leaves `site_url` empty. For local metadata only, the build resolves the reserved `https://legible.invalid` origin; this is not a real domain and must never be deployed. Starter pages receive `noindex, follow`, and the local readiness report distinguishes a successful technical preview from a publication that is still pending. The site can be viewed locally without buying or configuring a domain.

When the owner is ready to publish, they must set the real HTTPS `site_url`, switch `project_mode` to `production`, and complete the full prepublication and legal-applicability review. A domain is an owner decision; Legible does not register or assign one.

## Configure a site

- `src/data/site.json` — the single source of facts and settings: identity, contact, place, legal data, menus (`nav`, `legal_nav`), interface wording (`ui`).
- `src/data/entity.json` — the Schema.org node of the main entity and the `WebSite` node, in JSON-LD.
- `src/pages/` — one folder per page (`index.html` inside); copy `src/pages/example/` for a new one (the reference has `publish: false`, so set it to `true` when the page is ready), or create an article or guide from a JSON file with `python3 -B -I legible/new_page.py page.json` (`--template` prints an example, `--dry-run` only checks; see [`DOCUMENTATION.md`](DOCUMENTATION.md)).
- `src/css/site.css` — one stylesheet; every colour is a token in `:root`. Its look comes from a theme and section compositions of the catalogue (see [Themes, blueprints and compositions](#themes-blueprints-and-compositions)).

Write `{{key}}` in a page, a partial, `robots.txt` or `llms.txt` to use a value from `site.json`, or one of the markers the build derives (page URL, date, generated menus…). The build fails on an unresolved or unknown marker, with a message that names it. The full data model is in [`DOCUMENTATION.md`](DOCUMENTATION.md).

## Before launch

```bash
bash legible/build.sh
# or, without bash:
python3 legible/check_site.py --readiness --minify --strict
```

Builds the current source once and produces one report combining build, generated-output validation, SEO/site integrity, automated accessibility, publication, page load (heavy images, scripts and external resources), content, conversion and legal-review results. The deployment-oriented command exits non-zero for `NOT READY`. `run_all.py` uses the same report, prints the actual source build report before the readiness summary, and adds `--allow-not-ready` in normal development mode: it may start the server with publication blockers and non-strict review warnings, but never with technical failures or warnings promoted to failures by strict mode. With `--no-dev`, it acts as a strict release-readiness gate. The report has a JSON mode (`--format json`) and supports strict mode (`--strict`). It does not deploy the site or certify legal compliance/full WCAG conformance. See [`docs/READINESS.md`](docs/READINESS.md) for the combined report contract and [`docs/PRELAUNCH.md`](docs/PRELAUNCH.md) for the focused publication audit.

Use `python3 legible/check_site.py --prelaunch` when you only need the blocking/conditional/optional publication tasks without rebuilding.

## Language support

Set `"language": "en"` or `"language": "es"` in `site.json`: the interface wording generated by the engine (menus' fixed labels, skip link, WhatsApp button…) switches language. It does not translate your own page content, which you write and update yourself. See [`DOCUMENTATION.md`](DOCUMENTATION.md) to add another language.

## Validation

`legible/check_site.py` checks the compiled output: metadata, headings, images, links, JSON-LD, sitemap and `robots.txt`. Strict mode (the default under `--all`) makes warnings fail the build too. The unified `--readiness` report separates SEO/site-integrity results from automated stylesheet accessibility checks and combines them with publication and legal-review tasks. The full rule table is in [`DOCUMENTATION.md`](DOCUMENTATION.md); the combined report contract is in [`docs/READINESS.md`](docs/READINESS.md).

## Accessibility and colour contrast

Colour contrast is an enforced design-system invariant, not an optional post-build report. The shared audit in `legible/accessibility.py` checks the semantic colour relationships used by the interface: all text roles must reach **4.5:1**, while functional icons, control boundaries and graphical states must reach **3:1**. The text threshold is deliberately conservative and also applies to large headings. Translucent overlays are composited over their explicitly known opaque surface before the ratio is calculated.

The same audit protects three points in the workflow:

- `python3 -B -I legible/design.py theme NAME` rejects an inaccessible candidate before changing the stylesheet, site metadata or layout.
- `python3 legible/build.py` checks `src/css/site.css` before creating or clearing the output directory. This protection also runs with `--no-validate`; that flag skips the regular site validator, not the accessibility preflight.
- `python3 legible/check_site.py --dir dist` rechecks the generated CSS independently. Legible's two-layer body radial glow is audited against a conservative luminance envelope covering every blend of `--glow-1`, `--glow-2` and `--bg`; unsupported gradients and CSS background images still produce non-blocking visual-review notes.

The audit follows 32 fixed, semantic token relationships plus theme-specific `.dark-band` checks and the documented body-glow check; it does not compare every colour with every surface. Its `errors` block theme application/build/validation, while `review_notes` are separate visual-inspection findings. Those notes remain non-blocking even with `--strict`; strict mode escalates validator warnings, not unresolved visual effects. `check_site.py --prelaunch` remains a focused publication audit; `check_site.py --readiness` builds and combines it with generated SEO/integrity and accessibility results.

It does **not** certify full WCAG 2.2 conformance. A clean Lighthouse or PageSpeed Insights report is useful but does not prove that every WCAG criterion passes; colour-only meaning, images, charts, rendered focus visibility, keyboard behaviour, semantics and assistive-technology support require additional review. See [`DOCUMENTATION.md`](DOCUMENTATION.md#colour-accessibility-enforcement) for the calculation model, coverage and limitations, and [`docs/design/README.md`](docs/design/README.md#palette-accessibility-contract) for theme-authoring rules. Relevant WCAG criteria: [1.4.3 Contrast Minimum](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html), [1.4.11 Non-text Contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html) and [1.4.1 Use of Color](https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html).

## Static brand assets

The starter has one favicon and one canonical path for each brand image. Keep this contract when adapting a site:

| File | Purpose |
|---|---|
| `src/static/favicon.ico` | The only favicon. It contains 16×16, 32×32 and 48×48 variants and is the only `rel="icon"` link. |
| `src/static/images/logo.svg` | SVG vector logo used by the header, footer and Schema.org `logo`; losslessly compacted during build. |
| `src/static/images/og-image.jpg` | 1200×630 social preview used by Open Graph, Twitter and Schema.org `image`. |
| `src/static/images/apple-touch-icon.png` | 180×180 Apple home-screen icon. |

Do not add alternate favicon formats or restore old logo/social-image paths. Theme changes never rewrite brand assets. The root `readme-logo.svg` is only artwork for this repository's README; it is not a site asset and is never copied into `dist/`.

## Lossless image optimisation

Every build scans `src/static/` recursively and optimises `.png`, `.jpg`, `.jpeg`, `.webp` and `.svg` assets into the same relative paths in `dist/`. The source files are never modified; dimensions, extension, format, pixel data, transparency and embedded metadata are preserved. The optimiser is our own `legible/images.py` implementation and uses only Python's standard library (including `zlib` for PNG DEFLATE): no Pillow, NumPy, external executable or third-party dependency.

PNG receives lossless scanline-filter selection, DEFLATE parameter search and recompression of embedded ICC/text metadata streams without changing their uncompressed contents. SVG receives conservative XML whitespace compaction: formatting-only whitespace between structural elements is removed while path data, attributes, text-bearing elements, inherited `xml:space="preserve"`, CSS, comments, namespaces and metadata are preserved. JPEG receives safe structural compaction (duplicate quantisation/Huffman tables and trailing bytes); WebP receives RIFF-container validation and trailing-byte cleanup. JPEG and WebP image bitstreams are not re-encoded: a material reduction of those already-compressed payloads without quality loss requires a full format encoder, which the standard library does not provide. Files are replaced in `dist/` only when the validated result is smaller; malformed or unsupported files are copied unchanged and reported. The ICO favicon and other formats are copied unchanged. See [`docs/IMAGE_OPTIMIZER.md`](docs/IMAGE_OPTIMIZER.md) for the exact guarantees and limits.

## Deployment

Publish `dist/` to any static host (Cloudflare Pages, GitHub Pages, Netlify, Render, S3, Nginx):

```text
Build command:      bash legible/build.sh
Publish directory:  dist
Environment:        SITE_URL=https://your-domain.com
                    PROJECT_MODE=production
```

The readiness gate exits non-zero for `NOT READY`, so a host that checks the exit code will not publish a project with blocking publication tasks. The report in the log of the host also says how many bytes the build saved and which environment variables it used. `build.sh` does not run tests or start a server. The included `wrangler.toml` serves `dist/` as static assets on Cloudflare Workers (`npx wrangler deploy` after a build); change its `name` or delete it if you deploy elsewhere. It has `workers_dev = false`, so the site is only reachable at a domain you connect to the Worker; without one, set it to `true` to use the free `*.workers.dev` address. Details and alternatives (unminified output, non-fatal warnings) are in [`DOCUMENTATION.md`](DOCUMENTATION.md).

## Scope and limitations

- A focused generator for small sites with one main entity, not a CMS or a general publishing framework.
- The built-in checks confirm structure and honesty of output, not search rankings, indexing or AI citations.
- The starter legal pages are unpublished drafts (`publish: false`) and are templates, not legal advice. Complete and review them before publishing; use `check_site.py --legal-review` as a source inventory, not as a compliance verdict.
- Interactive features (a booking engine, a cart, a form with a backend, a map) need JavaScript or a backend and are outside the base. Code that one site needs has [its own place](docs/SITE_CODE.md), and updating Legible does not touch it.

## Versioning

`legible` follows [Semantic Versioning](https://semver.org/). The current version is `__version__` in [`legible/common.py`](legible/common.py) and appears in the build report; each release is a Git tag `vX.Y.Z`, and every change is listed in [`CHANGELOG.md`](CHANGELOG.md). A change that makes an existing site stop building is a new MAJOR version and is marked **Breaking** in the changelog. To move a 1.0.x site to 2.0, follow [Upgrading from 1.0.x](docs/COMPATIBILITY.md#upgrading-from-10x).

## Contributing

The engine (`legible/` and `tests/`) may change and grow when the change is justified: it meets a named need of `legible` that `src/` cannot, respects the principles, and keeps the suite and the strict validator green. What counts as justified, branches, commit messages, the checks to run before a pull request and the release process are in [`CONTRIBUTING.md`](CONTRIBUTING.md).

## License

Released under the [MIT License](LICENSE). Some themes adapt ideas and colour values from Hallmark, also MIT: see [`NOTICE`](NOTICE).

## Author

**Angel Maturana Clavero** — software architect with a long background in core banking, now building generative-AI agents and SEO tooling. `legible` is developed for creating fast, structured websites for local businesses through [SEO Valdemoro](https://seovaldemoro.com).
