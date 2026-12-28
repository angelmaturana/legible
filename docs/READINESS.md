# Final project-readiness report

`python3 legible/check_site.py --readiness` is the unified Phase 5 report. It builds the current `src/` project into `dist/` and combines the results of the existing build, generated-output validator, prepublication audit and legal inventory.

```bash
# Human-readable report; builds once and validates the generated output once
python3 legible/check_site.py --readiness

# Machine-readable JSON for CI or another reporting tool
python3 legible/check_site.py --readiness --format json

# Optional strict mode: validator/build warnings become blockers
python3 legible/check_site.py --readiness --strict

# Minify the generated stylesheet during this report's build
python3 legible/check_site.py --readiness --minify

# Explicitly keep CSS unminified
python3 legible/check_site.py --readiness --no-minify

# Local development only: allow the server workflow to continue when only publication tasks remain
python3 legible/check_site.py --readiness --allow-not-ready
```

The command writes generated files to `dist/` (or to the folder selected by `--dir`). It does not edit `src/`. `--site-url` and `SITE_URL` are passed through to the build and audit. `--no-minify` explicitly disables HTML and CSS minification; with neither flag, the readiness CLI leaves HTML and CSS unminified, unless `--env-defaults` tells it to follow `CSS_MINIFY` and `CHECK_STRICT`. The `build.sh` and `run_all.py` wrappers preserve the historical `build.py --all` defaults by enabling minification and strict validation unless `CSS_MINIFY=FALSE` or `CHECK_STRICT=FALSE`. The JSON report has `schema_version: 1` and separates `build`, `validation`, `seo`, `accessibility`, `publication`, `identity`, `commercial`, `content`, `legal` and `optional` sections, plus `source` (branch and commit) and `environment`.

The text report goes from the general to the detail: summary, checks, bytes saved by minifying and optimising, environment variables, legal pages, tasks and notes. Each check starts with `[OK]`, `[WARN]` or `[KO]`. The end counts them and gives the result with the exit code.

The environment section lists only the variables Legible reads. The source of each value is one of these:

| Source | Meaning |
|---|---|
| `environment` | the variable is set |
| `command line` | an option such as `--no-minify` or `--site-url`, which wins over the variable |
| `site.json` | the variable is not set and the file gives the value |
| `Git` | branch or commit asked to Git, because the host does not give them |
| `default` | nothing sets it |

No other variable of the environment is printed, because it may hold a secret. For the layout see [`REPORTING.md`](REPORTING.md).

## What the report combines

| Section | Existing source of evidence | Meaning |
|---|---|---|
| Build | `legible/build.py` | Whether source files could be rendered and publication dependencies resolved. |
| Generated-output validation | `check_site.run_checks_detailed()` | Whether the generated site passes the current validator. |
| SEO and site integrity | Existing page, metadata, JSON-LD, link, sitemap and robots checks | Technical SEO/integrity errors and warnings; not a ranking prediction. |
| Accessibility | `legible/accessibility.py` through the generated-output validator | Automated stylesheet contrast checks and unresolved visual-review notes, plus the stylesheet tasks of the prepublication audit (colours outside `:root`, removed focus outlines); not full WCAG conformance. |
| Publication | `check_site.prelaunch_findings()` | Starter values, public sample copy, pending markers and grouped publication tasks. |
| Identity/configuration | Prepublication findings from `site.json` | Public identity and applicable location/configuration tasks. |
| Commercial conversion | Prepublication contact/conversion findings | Sample contact channels or the need to confirm an alternative real conversion route. |
| Public content | Source/public-output findings | Sample text or placeholders that would be published. |
| Legal review | `legal_review.legal_inventory()` | Legal-page review markers, identity-data availability and detectable source integrations. |
| Optional | Prepublication findings | Source-only reusable resources excluded from the generated site. |

The report reuses existing checks. It does not create a second SEO validator, contrast engine, prepublication classifier or legal scanner. The generated-output validator runs once; its result is split into SEO/site-integrity and accessibility sections for display. The legacy `run_checks()` `(errors, warnings)` API remains unchanged for existing callers.

## Final states

| State | Definition | Exit code |
|---|---|---:|
| `NOT READY` | Build fails, generated-output validation has errors, a prepublication blocker exists, the legal inventory cannot be read, or `--strict` promotes a warning to a failure. | `1` |
| `READY WITH REVIEW` | No blocker remains, but there are validator/build warnings, unresolved visual-review notes, conditional publication tasks or pending legal-review actions. | `0` |
| `READY` | Build and generated checks pass, and no tracked blocking or conditional tasks remain. Optional source-only resources may remain. | `0` |

Conditional legal review is not treated as a build failure. A legal page marked `pending`, `not recorded`, missing, or with an invalid status remains a review action. A page marked `not-applicable` is considered an explicit owner decision only when it is unpublished. `owner-reviewed` records an owner check; `professional-reviewed` may be used only after an appropriately qualified professional actually reviewed the page.

The availability label `full`, `minimal` or `pending` in the legal section describes which identity/contact fields are populated. It does not determine which details are legally required and does not, by itself, change the overall state.

Detected source integrations are shown with their files and the disclosures they should be reconciled against. If the privacy/cookie pages have not been marked owner-reviewed or professional-reviewed, the report keeps an explicit legal review action. A source scan cannot establish the real runtime data flow.

## Interpreting each section

- **Build PASS** means the source was rendered and the build's own structural checks passed. It does not mean the site is ready to publish.
- **Generated-output validation PASS** means the current checks passed against the actual files in `dist/`.
- **SEO and site integrity PASS** means the automated metadata, structure, internal links, structured data, sitemap and robots checks found no errors. Warnings can still produce `REVIEW`.
- **Accessibility PASS** is limited to the automated stylesheet contrast rules. `REVIEW` means there are unresolved visual effects that require inspection, or a colour outside `:root` or a removed focus outline in `src/css/site.css`; these two are conditional tasks and never change the exit code. Neither status certifies complete WCAG conformance.
- **Publication/identity/commercial/content** sections retain the blocking, conditional and optional rules defined in [`PRELAUNCH.md`](PRELAUNCH.md). Generated copies are grouped with their source-level task.
- **Legal REVIEW** means the tracked page states or detected source indicators still need human confirmation. The report never writes legal copy or infers compliance.
- **Optional source-only resources** do not affect the overall state while they remain excluded from `dist/`.

## Boundaries

`READY` is a deterministic project-readiness result for the checks Legible can perform. It is not a legal compliance certificate, guarantee that every fact is true, guarantee of SEO ranking/indexing, full accessibility certification, runtime security review or deployment confirmation. The owner must still confirm real facts and conversion routes, review deployed behaviour and provider-side processing, and obtain specialist review where required.

`--allow-not-ready` changes only the process exit code for a local-development workflow: it returns 0 when `NOT READY` is caused by publication blockers and no build, technical-validation, SEO, accessibility or legal-inventory section is `FAIL`. Non-strict validator/build warnings may remain at `REVIEW`; warnings promoted to failures by `--strict` still stop the workflow. It does not change the report status and must not be used by deployment. `run_all.py` uses it in normal development mode so a starter project can still launch the local server while it is being completed. With `run_all.py --no-dev`, it omits the flag and keeps the release gate strict. `build.sh` deliberately does not use it, so deployment remains blocked by `NOT READY`. The final `dev.py` step creates `.dev-dist/`, a separate live-reload tree, and does not rebuild `dist/`.

The command does not deploy, configure DNS/hosting, submit a sitemap, verify search-engine indexing or test the live website. It does not edit source configuration or clear tasks by assumption.


## Starter preview versus production

The default Legible site is an actual product/documentation website. `project_mode: starter` lets it build without the owner's future domain; an empty URL uses the reserved `https://legible.invalid` origin and automatically applies `noindex, follow`. The human-readable readiness report labels this **PREVIEW READY — PUBLICATION PENDING**, rather than presenting the expected missing domain as an engine error. Legal pages remain unpublished drafts: they are explicitly shown as **no blocker for local preview**, with owner review required before deployment.

`project_mode: production` requires a real HTTPS `site_url`. Switching modes is explicit (`project_mode` in `site.json`, or the `PROJECT_MODE` environment variable); setting `SITE_URL` alone for a preview or CI build does not enable indexing or deployment. Publication still depends on the strict technical and owner/legal checks.
