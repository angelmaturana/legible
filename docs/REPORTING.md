# Terminal reporting

Legible uses one shared terminal-reporting component in `legible/reporting.py`. Build, validation, readiness, prepublication and legal-inventory reports use the same frame and wrapping rules so that command output remains visually consistent.

## Shared frame

- Default interior width: **77 terminal columns**.
- Default complete frame width: **79 columns**, including the two vertical borders. This is slightly wider than the former 71-column frame and fits an ordinary 80-column terminal.
- Default label column: **21 columns**; the remaining space is used for values and wrapped descriptions.
- Interactive terminals narrower than the default reduce the frame width to fit the available columns. Long values and findings wrap instead of extending past the border.
- Unicode display width is used for padding and wrapping. ANSI control sequences do not consume visible columns; combining marks, wide CJK characters and common emoji sequences are accounted for.
- `LEGIBLE_ASCII=1` forces the ASCII border and symbol fallback. Non-UTF output streams also use the ASCII fallback.

The `Box` class exposes the common frame, section, row, paragraph and finding-line primitives. Individual reports may organise their content differently, but they must use these primitives rather than calculate border widths or padding independently.

## Reports using the shared frame

| Command / operation | Report |
|---|---|
| `python3 legible/build.py` | Build summary, optimisation details and build findings |
| `python3 legible/check_site.py --dir dist/` | Generated-site validation summary |
| `python3 legible/check_site.py --readiness` | Unified build, technical, publication and legal-readiness report |
| `python3 legible/check_site.py --prelaunch` | Focused prepublication audit |
| `python3 legible/check_site.py --legal-review` | Legal-page and source-integration inventory |
| `python3 legible/check_site.py --design-review` | Layout signatures and notes on resemblance to the generic look (advisory) |

The readiness text report is framed in the same way as the build report. When `run_all.py` requests the actual source build report, the build frame is printed first and the readiness frame follows it. The temporary fixture-build output is not presented as the project's real build report.

`--format json` remains machine-readable JSON and is deliberately not wrapped in terminal borders. Short operational messages, server URLs, command help and machine-readable output are not report frames.

## Testing the contract

`tests/test_reporting.py` covers visible-width calculation, ANSI handling, Unicode wrapping, ASCII fallback and narrow terminals. Report-specific tests assert that every framed line has the expected visible width. `tests/golden/console.txt` pins representative validation and prepublication output; update it only when the intended presentation changes and inspect the resulting diff.

## Presentation is not the data contract

Terminal text is the final presentation layer only. Pipeline code must use structured results from the module that owns each check. In particular, `readiness.py` receives build warnings and errors through the optional `build.BuildDiagnostics` collector; it does not parse the build report's Unicode border rows or headings. The captured build report is retained solely for `--show-build-report` presentation and is excluded from readiness JSON. See [`PIPELINE.md`](PIPELINE.md) for the full execution flow and result contracts.
Size savings use one decimal place; a non-zero change smaller than 0.1% is shown as `<0.1%` (or `>-0.1%` for a tiny increase), never as a misleading `0.0%`.
