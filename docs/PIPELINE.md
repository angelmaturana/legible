# Pipeline architecture and result contracts

Legible keeps a small set of explicit pipeline stages. The command-line reports are presentation; orchestration consumes structured results and must not parse terminal text to recover build or validation state.

## End-to-end flow

```text
run_all.py
  ├─ unittest discovery (live progress; fixture stdout isolated)
  ├─ check_site.py --readiness
  │    └─ readiness.create_readiness_report()
  │         ├─ build.build(..., no_validate=True, diagnostics=BuildDiagnostics)
  │         │    ├─ load configuration and source data
  │         │    ├─ source stylesheet accessibility preflight
  │         │    ├─ compose pages and metadata
  │         │    ├─ copy / optimise static assets
  │         │    ├─ run the site's tools/after_build.py, if any (separate process)
  │         │    └─ write dist/
  │         ├─ check_site.run_checks_detailed(dist/)       [once]
  │         │    ├─ generated HTML, links, metadata and SEO integrity
  │         │    └─ generated CSS accessibility audit
  │         ├─ check_site.prelaunch_findings(dist/)        [publication audit]
  │         └─ legal_review.legal_inventory(src/)          [evidence inventory]
  ├─ tools/tests/, the tests of the site, if any
  └─ dev.py                                               [separate .dev-dist preview build]
```

The local development server performs a separate build into `.dev-dist/`. That is intentional: it serves a watchable preview tree and must not reuse or overwrite the deployment artifact in `dist/`.

## Module ownership

| Module | Owns | Does not own |
|---|---|---|
| `common.py` | Version, configuration loading, URL resolution, Git metadata, common errors and file I/O | Build policy or report layout |
| `build.py` | Source discovery, page composition, metadata generation, output writing, minification and image optimisation orchestration | Publication readiness policy |
| `images.py` | Format-aware, lossless static-image processing and image result records | Page composition or HTML validation |
| `minify.py` | Deterministic HTML/CSS minification | File discovery or publication decisions |
| `accessibility.py` | Semantic stylesheet contrast checks and visual-review notes | General HTML/SEO validation |
| `check_site.py` | Generated-output validation, prelaunch findings and severity classification | Source composition |
| `legal_review.py` | Legal-page state and source-integration inventory | Legal advice or a compliance verdict |
| `page_load.py` | Heavy images, scripts and external hosts of the built site, for the prelaunch audit | Optimising images or failing a build |
| `readiness.py` | Aggregates build, validator, publication and legal results | Reimplementation of the underlying rules |
| `reporting.py` | Shared terminal rendering primitives | Build or validation decisions |
| `design.py` | Design catalogue validation, planning and controlled source edits | Runtime build orchestration |
| `compact_images.py` | Compacts the PNGs of `src/static/` once and records them, on demand | Image formats and rules (`images.py`) |
| `run_all.py` | Test/build/site tests/preview sequence | Reimplementation of tests, build or validation |

`check_site.main()` imports `readiness` only when `--readiness` is selected. This keeps the ordinary validator path independent of the readiness orchestrator at module-import time. The existing top-level imports used by direct script execution are retained for the supported `python3 legible/<tool>.py` entry points.

## Build result contract

`build.build()` retains its historical contract: it prints the normal build report and returns `True` or `False`. Existing callers do not need to change.

Pipeline orchestrators may optionally pass a `build.BuildDiagnostics` instance:

```python
from build import BuildDiagnostics, build

diagnostics = BuildDiagnostics()
ok = build(
    project_root,
    minify=True,
    no_validate=True,
    diagnostics=diagnostics,
)
```

The collector exposes:

- `success`: the actual build outcome;
- `errors` and `warnings`: structured `(source_or_path, message)` findings;
- `generated`: generated page count;
- `total_bytes`: complete output-tree size;
- `output_dir` and `minify`: the output target and minification argument supplied to the build (`None` means the caller left the choice at the build API default);
- `image_report`: the structured `images.ImageReport` from the asset-copy stage;
- `sizes`: `{"HTML": (before, after), "CSS": ..., "Images": ...}` in bytes.

The collector is reset at the beginning of each build, so it can safely be reused. It is optional and does not change the boolean return type, command-line flags or human-readable build report. It is intended for same-process orchestration; it is not a new persistent or public JSON schema.

## Readiness aggregation and single-pass validation

`readiness.create_readiness_report()` follows this sequence:

1. Load project configuration for the readiness header and publication context.
2. Call `build.build()` once with `no_validate=True` and a `BuildDiagnostics` collector. The build performs its mandatory source-CSS accessibility preflight before preparing output.
3. If the build succeeds, call `check_site.run_checks_detailed()` once. This validates the generated files and generated CSS. The generated-CSS audit is not a duplicate of the source preflight: it verifies the actual artifact after any configured transformation.
4. Run `check_site.prelaunch_findings()` to evaluate identity, example content, publication switches and owner decisions. This is a separate publication gate, not another technical build validator.
5. Run `legal_review.legal_inventory()` to expose the state of legal drafts and detectable source integrations. This is an evidence inventory, not a legal-compliance conclusion.
6. Aggregate the structured results into the readiness dictionary and calculate the final status and exit code.

Build warnings and errors are copied from `BuildDiagnostics`. They are no longer recovered by scanning headings or other human-readable terminal strings. The captured build output is retained only so `--show-build-report` can show the actual build report before readiness. JSON readiness omits that internal presentation string.

The validator exposes `run_checks_detailed()` for the richer split result and preserves `run_checks()` as the legacy `(errors, warnings)` tuple wrapper. Publication severity is exposed through `prelaunch_severity()`; `_prelaunch_severity` remains as a backwards-compatible alias for any older internal consumers.

## Avoiding duplicate work

- Readiness uses `no_validate=True` for its source build and then calls `run_checks_detailed()` exactly once. Do not add a second `run_checks()` call inside readiness.
- A direct `build()` with validation enabled calls the stable `check_site.run_checks()` wrapper exactly once.
- The source CSS accessibility preflight must remain before the build starts. `build()` makes the site in a temporary folder and replaces the content of `dist/` only when it is complete and has no build errors, so a failed build keeps the previous one; validator findings do not hold it back, because they are read against the output. The generated CSS audit remains after build because it verifies the actual artifact.
- The prelaunch sweep and legal inventory remain separate from technical validation; they answer different questions and have different status/exit semantics.
- `run_all.py`'s `.dev-dist/` build is a separate preview artifact, not a retry of the `dist/` build.

## Extension rules

1. Put a rule in the module that owns the corresponding domain: image format rules in `images.py`, contrast rules in `accessibility.py`, output checks in `check_site.py`, and legal evidence collection in `legal_review.py`.
2. Return data from domain functions. Keep terminal presentation in `reporting.py` and report-format functions; orchestrators should consume Python data structures.
3. Preserve existing CLI flags, exit semantics, `build()`'s boolean result and `run_checks()`'s tuple result unless a separately reviewed compatibility change is intended.
4. Do not import private helpers across modules when a public function can express the contract. Keep compatibility aliases only where existing callers may depend on them.
5. Add tests proving call counts for expensive stages, not just output snapshots. Readiness must build once and run the generated-output validator once.
6. A report's captured terminal text must never be treated as the source of truth for errors, warnings, counts or status.

## Tests for the pipeline contract

- `tests/test_build_diagnostics.py` verifies that the optional collector is reset, populated and does not alter the boolean build API.
- `tests/test_readiness.py` verifies one source build, one generated-output validation, structured warning propagation, public prelaunch classification and legacy validator compatibility.
- `tests/test_run_all.py` verifies the visible test progress and command orchestration.
- Integration suites verify that direct build, readiness, prelaunch and local preview continue to produce their established outputs.
