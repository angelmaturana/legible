# Prepublication audit

`python3 legible/check_site.py --prelaunch` is the focused publication audit for a generated site. For the complete Phase 5 report, run `python3 legible/check_site.py --readiness`; it builds once and combines this audit with build, generated-output validation, SEO/site integrity, accessibility and legal-review results (see [`READINESS.md`](READINESS.md)). The focused audit remains useful when the current build already exists. It is separate from `check_site.py --strict`:

- The **technical validator** checks generated markup, SEO, links, structured data and the automated accessibility rules.
- The **prepublication audit** checks starter values, sample content, known publication tasks and information that still needs owner confirmation.
- A **human review** is still needed for facts and legal/operational decisions that a static audit cannot know.

For the complete build and readiness report, use the unified pipeline:

```bash
python3 legible/check_site.py --readiness --minify --strict
```

When `dist/` already exists and only publication tasks are needed, use the focused read-only audit:

```bash
python3 legible/check_site.py --prelaunch
```

The audit is read-only. It never edits `src/`, guesses business facts, or silently replaces sample values. It reports unique source-level tasks and attaches repeated occurrences in `dist/` to their originating source finding, so one placeholder copied into multiple pages is one correction task.

Its terminal output uses the shared Legible report layout; tasks with the same message and action are listed once, with all their files. See [`REPORTING.md`](REPORTING.md) for the common layout contract.

## Readiness states

| State | Meaning | Exit code |
|---|---|---:|
| **NOT READY** | At least one blocker exists, or the generated output cannot be audited. | `1` |
| **READY WITH REVIEW** | No blockers remain, but one or more conditional items need an owner decision or confirmation. | `0` |
| **READY** | No blockers or unresolved conditional items remain. Optional resources may still be listed. | `0` |

Conditional findings do **not** make the audit fail and do not automatically prevent publication. They remain visible so the owner can decide whether they apply and complete or explicitly omit them. `READY WITH REVIEW` must not be presented as confirmation that every business or legal fact has been verified.

Optional findings do not change the readiness state. For example, a reusable example page that remains in `src/` but is excluded from `dist/` is reported as optional. If sample content is included in the public build, it is a blocker instead.

## Finding levels

| Level | Meaning | Examples |
|---|---|---|
| **BLOCKING** | Known sample or fictitious information would be public, required core identity remains a starter value, a public page contains sample copy, or the build output cannot be audited. | Example domain/name/description, configured sample contact data, public `SAMPLE COPY`, a `data-sample` value or stand-in photograph of a look, a dish of its menu still at `0,00 €`, visible `TODO` or `[CONFIRM]`, missing `dist/`. |
| **CONDITIONAL** | A real owner decision is needed because applicability or the primary conversion method cannot be established from the available configuration. | Location or legal identity fields still contain sample values but are not emitted in public output; no email/phone is configured and the conversion route must be confirmed. |
| **OPTIONAL** | A reusable resource exists in source but is not part of the public output. | `src/pages/example/` still contains its reusable sample content but `dist/example/index.html` is absent. |

A sample value detected in generated public output is **blocking**, even when the underlying field is normally conditional. A placeholder such as `Your City` or `Your legal name` must never be published as if it were real.

## What is checked

### Blocking identity and public content

- `site_url` (unless supplied through `--site-url` or `SITE_URL`), `site_name` and `site_description` must not retain their canonical starter values.
- A configured email or telephone value must not equal the template's sample value. An unused contact channel may be left empty.
- If no email or phone is configured, the audit records a **conditional** item to confirm that the stated project goal has another genuine conversion route (for example an existing booking, demo, repository, registration or external order page). The goal and conversion route are working decisions, not separately persisted configuration fields, so the audit cannot decide whether a contact channel is required.
- Pages carrying `<!-- SAMPLE COPY -->` are blocking when their route is present in `dist/`. A page with `publish: false` is kept in source, excluded from generated HTML and reported as optional.
- If `dist/` does not exist, the audit cannot inspect generated output and reports a blocking technical item until a build is run.
- Visible `TODO` and `[CONFIRM` markers in generated HTML are blocking. On a page in Spanish `TODO` counts only as `TODO:`, `TODO(` or `[TODO`, because it is also a word ("TODO INCLUIDO"). Comments, scripts and styles are excluded from the visible-text scan.
- Canonical starter values found in any generated public HTML, text or XML are blocking and attached to the originating source-level task where possible.

### Conditional details

- `city`, `region` and `country_code` are grouped as location details. A physical/public location is not appropriate for every project; the owner or intake process must confirm applicability.
- `legal_name`, `legal_tax_id`, `legal_address` and `legal_jurisdiction` are grouped as legal identity details. Requirements vary by legal form, activity and jurisdiction. The audit deliberately does not infer legal obligations or generate legal data.
- Optional location/legal values may be omitted or left empty when they do not apply. If a sample value is still rendered in public output, it is promoted to a blocking finding.
- A `phone_e164` or `whatsapp_e164` without `+` is listed: the links add the `+`, so `612 345 678` would call Australia (+61). If the country code is already there the link works, and adding the `+` clears the task.
- The audit does not require phone/email for every project. The primary conversion action may use another real route, but the owner must verify it.

### Front matter (conditional)

A key of a public page that is one or two letters away from one Legible reads (`publsh: false`, `updted: 2026-01-01`) is ignored by the build, so a draft may be public. The audit names the page, the key and the one it resembles. Other keys of your own are not listed.

### Address on Cloudflare Workers (conditional)

If `site_url` is a `*.workers.dev` address and `wrangler.toml` has `workers_dev = false`, the site would have no public address once deployed. Set it to `true`, or connect a domain of your own and use it as `site_url`. With a domain of your own nothing is listed.

### Page load (conditional)

The audit reads the built pages and stylesheet and lists what slows down a visit or contacts another company. None of it blocks: the owner may have a reason to keep it.

- **Heavy image:** an image over 200 KB that a page or the stylesheet shows. The social image (`og-image.jpg`) does not count unless a page shows it. Legible does not resize photographs: save a smaller copy with an image tool.
- **JavaScript:** a script file, a `<script>` written in the page, an `on...` attribute or a `javascript:` address. A `<script>` that holds data (JSON-LD, `importmap`) does not count, and neither does a script file of the site that the owner asked for and is listed in `site_code` of `site.json` ([`SITE_CODE.md`](SITE_CODE.md)).
- **Site code:** an entry of `site_code` without `file` or `reason`, or whose script no public page loads.
- **External resource:** any other host the browser contacts when it opens the page: fonts, stylesheets, scripts, images, maps, videos, embedded pages. An ordinary link does not count: nothing is loaded until the visitor follows it.

### Stylesheet (conditional)

The contrast audit compares tokens of `:root`, so it cannot see a colour written anywhere else. The prepublication audit reads `src/css/site.css` and lists, with the selector and the line:

- **Colour outside `:root`:** a hexadecimal value, a function such as `rgb()` or `color-mix()`, or a colour name in any other rule. There is one task per colour, with every place that uses it. `transparent`, `currentColor`, system colours, masks, `@property` and `@media print` do not count.
- **Focus outline removed:** `outline: none` or `0` (also `outline-style` and `outline-width`). A rule for `:focus:not(:focus-visible)` does not count, because it leaves the outline for the keyboard.

The audit does not measure the contrast of those colours or evaluate the cascade, and it does not read `style` attributes or `<style>` elements. None of it blocks.

### Optional resources

The reusable `src/pages/example/` reference page ships with `publish: false`. The build keeps the original file in the source tree but does not copy it to `dist/`, sitemap, `llms.txt`, navigation or canonical metadata. This is the intended way to keep a reusable page layout without exposing it as public sample content. Change `publish` to `true` only after replacing all sample content. A published page that still links to an excluded route (including via menus, canonical/social metadata or JSON-LD page references) fails the build with an actionable error.

## Duplicate handling

`YOUR-DOMAIN` and `Your Business` occurrences in generated files are attached to the matching `site.json` finding, with affected output paths listed there. They do not create additional findings. Repeated visible markers are grouped by marker and list affected files once. A source-level issue should result in one corrective task, not one task per page where the same value appears.

## Exit codes and examples

```bash
# Build once and produce the unified report
python3 legible/check_site.py --readiness --minify --strict

# Or audit publication tasks only when dist/ is already current
python3 legible/check_site.py --prelaunch

# Supply the public URL at audit time (or export SITE_URL)
python3 legible/check_site.py --prelaunch --site-url https://www.example-business.test
```

- `0`: `READY` or `READY WITH REVIEW`.
- `1`: `NOT READY` because a blocker exists or the generated output cannot be inspected.

`--site-url` only supplies the URL for the audit/build context; it does not edit `src/data/site.json`. Configure the production URL through the project's normal configuration/deployment process as appropriate.

## Legal review inventory

Run the separate legal-review inventory as part of the manual prepublication workflow:

```bash
python3 legible/check_site.py --legal-review
```

It reports legal-page publication/review markers and detectable source indicators for forms, browser storage, analytics, tag managers, embedded media/maps, advertising, external providers and resources. The command is informational and currently does not replace or certify the legal review. Its findings must be checked against deployed behaviour and provider-side information. See [`LEGAL_REVIEW.md`](LEGAL_REVIEW.md) for the owner questionnaire, evidence states and publication procedure. The unified Phase 5 report in [`READINESS.md`](READINESS.md) combines technical, prepublication and legal-review results without duplicating their checks.

## Scope and limitations

This is a deterministic starter-content and publication-task audit. It is not a legal compliance opinion, a business onboarding interview, a conversion-quality review, a content-quality review, or a guarantee that every fact on the site is true. It cannot determine whether a business needs a public address, which legal disclosures apply, whether a booking/demo route is operational, or whether an optional page should remain. Those decisions must be confirmed by the site owner. The technical strict validator remains the separate automated technical quality gate.


## Legible starter project

The repository's default site is the real Legible project website and documentation, not a fictional business. Its `src/data/site.json` uses `project_mode: starter` and an empty `site_url`. In this mode only, the build uses the reserved `https://legible.invalid` origin for local metadata and marks pages `noindex, follow`. The `.invalid` origin is not a real domain and is never a production URL.

The prepublication audit reports the missing public domain and starter mode as a release blocker, not as a build or validator error. This is expected for a local preview. To deploy, the owner must set a real HTTPS `site_url`, change `project_mode` to `production`, review applicable legal disclosures and run the full audit.
