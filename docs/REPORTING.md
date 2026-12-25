# Terminal reporting

Legible uses one shared terminal-reporting component, `Report` in `legible/reporting.py`. Build, validation, readiness, prepublication and legal-inventory reports use the same layout and wrapping rules.

## Shared layout

- **No frame.** The log viewers of hosting panels may take box-drawing characters from another font, with another width, and then a frame looks crooked. Nothing in a report depends on a right border, and no line ends in spaces.
- A title, sections with an underlined heading, and one last line that starts with `RESULT:`.
- Lines wrap at **78 columns**, or at the width of a narrower interactive terminal. A path or an address longer than the line stays whole, so it can be copied.
- **Two columns everywhere:** the label starts at column 2 and its value at column 25; a long value continues under itself. `row()` writes one label and value, `bullets()` several texts under one label, `table()` figures aligned to the right, and `tasks()` findings as `File`, `Finding` and `Action`. Places with the same message and action are listed once.
- Columns are padded with spaces, not tabs, because each viewer gives a tab another width. The padding uses the visible width of the text: combining marks, wide CJK characters and common emoji are accounted for.
- An output stream that is not UTF-8 gets an ASCII version of each character.

Individual reports may organise their content differently, but they must use these methods rather than calculate widths or padding independently.

## Reports using the shared layout

| Command / operation | Report |
|---|---|
| `python3 legible/build.py` | Build summary, optimisation details and build findings |
| `python3 legible/check_site.py --dir dist/` | Generated-site validation summary |
| `python3 legible/check_site.py --readiness` | Unified build, technical, publication and legal-readiness report |
| `python3 legible/check_site.py --prelaunch` | Focused prepublication audit |
| `python3 legible/check_site.py --legal-review` | Legal-page and source-integration inventory |
| `python3 legible/check_site.py --design-review` | Layout signatures and notes on resemblance to the generic look (advisory) |

`--readiness` includes the bytes saved and the environment variables in use, so `build.sh` and `run_all.py` print that report only. `--show-build-report` prints the one of the build before it.

`--format json` remains machine-readable JSON and has no headings or wrapping. Short operational messages, server URLs, command help and machine-readable output are not reports.

## Testing the contract

`tests/test_reporting.py` covers visible-width calculation, ANSI handling, Unicode wrapping, aligned columns, grouped tasks, ASCII fallback and narrow terminals. Report-specific tests assert that no line is too wide, ends in spaces or has a frame. `tests/golden/console.txt` pins representative validation and prepublication output; update it only when the intended presentation changes and inspect the resulting diff.

## Presentation is not the data contract

Terminal text is the final presentation layer only. Pipeline code must use structured results from the module that owns each check. In particular, `readiness.py` receives build warnings and errors through the optional `build.BuildDiagnostics` collector; it does not parse the build report's headings. The captured build report is retained solely for `--show-build-report` presentation and is excluded from readiness JSON. See [`PIPELINE.md`](PIPELINE.md) for the full execution flow and result contracts.
Size savings use one decimal place; a non-zero change smaller than 0.1% is shown as `<0.1%` (or `>-0.1%` for a tiny increase), never as a misleading `0.0%`.
