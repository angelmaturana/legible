# Code of one site

A site may need something that Legible does not do: a search box, a calculator, a list written from a file, a download made in each build. That code belongs to the site, lives outside the engine and survives every update. Nothing on this page is needed by a site without code of its own.

| Place | Whose it is | When Legible is updated |
|---|---|---|
| `legible/`, `tests/`, `docs/` | The engine, its tests and its guides | Replaced |
| `src/` | The content of the site; its scripts go in `src/static/js/` | Kept |
| `tools/` | The programs of the site; Legible never writes here | Kept |
| `tools/after_build.py` | The last step of the build (optional) | Kept |
| `tools/tests/` | The tests of the site (optional) | Kept |

## Rules

1. It exists only because the owner asked for it, and the reason is written down. An assistant does not propose it.
2. It is never written inside `legible/`, and the programs of the site do not import the modules of the engine. They read and write files.
3. A page is understood, and lets the visitor get in touch, when the script does not load.
4. Each function has its own file, with a name that says what it does.
5. No external services, unless the owner asks for them: the report keeps listing those.
6. Colours come from the tokens of `src/css/site.css`.
7. The tests of the site go in `tools/tests/`, not in `tests/`.

## Scripts that the owner asked for

Put the file in `src/static/js/`, load it from the page with `<script src="/js/search.js" defer></script>`, and list it in `src/data/site.json`:

```json
"site_code": [
  {"file": "/js/search.js", "reason": "Search box for the guides, asked for by the owner"}
]
```

`--readiness` then prints one line, `Site code   1 script authorised in src/data/site.json`, instead of a task per script. With `--format json` the scripts and their reasons are in `content.authorised_scripts`. These are still conditional tasks, which never block:

- a script file that is not in the list;
- a script of another host, a `<script>` written in the page, an `on...` attribute or a `javascript:` address: the list cannot authorise them;
- an entry without `file` or `reason`, or whose script no public page loads.

A script that loads others with `import` counts as one: list the file that the page loads.

The list says that the owner knows about the script. It does not check that the script works, and the legal review still reads it.

## The last step of the build

When `tools/after_build.py` exists, every build runs it as a separate Python process, after writing the pages, `sitemap.xml` and `llms.txt` and before publishing and validating them. It can change or add any file of the finished site.

- Its first argument is the folder with the finished site. It writes only there: it is a temporary folder, which later replaces `dist/`.
- It runs in the root of the project, so it can read `src/`, and it can import other modules of `tools/`.
- `LEGIBLE_SITE_URL` holds the address of the site and `LEGIBLE_MINIFY` is `true` or `false`.
- HTML comments may already be gone: with minification the pages have none. To mark a place, use a standard element such as `<div data-share></div>` or `<span data-guides></span>`: next to an invented one, minification can remove a space.
- If it ends with an error, the build fails with its message and `dist/` stays as it was. Stop with `sys.exit('what is wrong and where')`.
- What it adds is not minified, because the engine has already done it. This only leaves some spaces and line breaks.
- The validator reads the result, so a broken link or a wrong tag that it leaves is found like any other.
- It does not run when a page already has errors.

```python
#!/usr/bin/env python3
"""Write the number of guides on the home page."""
import sys
from pathlib import Path

out = Path(sys.argv[1])
page = out / 'index.html'
text = page.read_text(encoding='utf-8')
if '<span data-guides></span>' not in text:
    sys.exit('index.html has no <span data-guides></span>')
guides = len(list((out / 'guides').glob('*/index.html')))
page.write_text(text.replace('<span data-guides></span>', str(guides)), encoding='utf-8', newline='\n')
```

The development server runs the step too, and rebuilds when a file of `tools/` changes. A deployment runs it as part of `build.sh`, so it must work with Python's standard library and without a network.

## Tests of the site

`python3 legible/run_all.py` runs the `test*.py` files of `tools/tests/` with `unittest`, after the build, so they can read `dist/`. Write them in `unittest.TestCase` classes: loose functions in the style of pytest are not found. To run only them:

```bash
python3 -B -m unittest discover -s tools/tests
```

## Moving code out of the engine

A site that changed files inside `legible/` loses those changes when the folder is replaced. Before updating it:

1. Compare its `legible/` with the one of the version it uses. Whatever differs is code of the site.
2. Move whole programs to `tools/`. A change to the output of the build becomes part of `tools/after_build.py`.
3. Move its own tests from `tests/` to `tools/tests/`.
4. Keep a copy of `dist/`, replace `legible/`, `tests/` and `docs/`, build again and compare the two folders.
5. List its scripts in `site_code`.
