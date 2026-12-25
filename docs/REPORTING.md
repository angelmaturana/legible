# Terminal reporting

Legible uses one shared terminal-reporting component, `Report` in `legible/reporting.py`. Build, validation, readiness, prepublication and legal-inventory reports use the same layout.

## Shared layout

- **No frame.** The log viewers of hosting panels may take box-drawing characters from another font, with another width, and then a frame looks crooked. Nothing in a report depends on a right border, and no line ends in spaces.
- A title, sections with an underlined heading, and a last `RESULT` section. The readiness report starts with the logo of Legible, drawn with `#`.
- **Status:** `[OK]` is checked and right, `[WARN]` is worth a look but does not stop the publication on its own, and `[KO]` is broken or blocks it. Plain data, such as a date or a size, and checks that did not run have none, so a `[WARN]` or a `[KO]` stands out.
- **Totals:** the result of the readiness report counts the statuses of the checks, the environment variables and the legal pages. The tasks explain those rows, so they are not counted again.
- **Size bars:** in the table of sizes, `#` is what is left of the original and `.` what was saved.
- **One line per value.** There is no maximum width: a value is never wrapped or cut, however long. Only a list, such as the files of a finding, takes several lines, one per item.
- **Three columns everywhere:** the status at column 0, the label at column 8 and its value at column 31. `row()` writes one label and value, `rows()` several values under one label, one line each, `table()` figures aligned to the right, and `tasks()` findings as `File`, `Finding` and `Action`. Places with the same message and action are listed once.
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

`--format json` remains machine-readable JSON and has no headings. Short operational messages, server URLs, command help and machine-readable output are not reports.

## Testing the contract

`tests/test_reporting.py` covers visible-width calculation, ANSI handling, values in one line, aligned columns, grouped tasks, and ASCII fallback. Report-specific tests assert that no line ends in spaces or has a frame. `tests/golden/console.txt` pins representative validation and prepublication output; update it only when the intended presentation changes and inspect the resulting diff.

## Presentation is not the data contract

Terminal text is the final presentation layer only. Pipeline code must use structured results from the module that owns each check. In particular, `readiness.py` receives build warnings and errors through the optional `build.BuildDiagnostics` collector; it does not parse the build report's headings. The captured build report is retained solely for `--show-build-report` presentation and is excluded from readiness JSON. See [`PIPELINE.md`](PIPELINE.md) for the full execution flow and result contracts.
Size savings use one decimal place; a non-zero change smaller than 0.1% is shown as `<0.1%` (or `>-0.1%` for a tiny increase), never as a misleading `0.0%`.
