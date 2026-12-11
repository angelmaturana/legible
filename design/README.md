# The design catalogue

Two kinds of pieces give each site its own look, so that two businesses built with `legible` do not look alike:

- a **theme** is the material of the whole site: palette, type, corners, rules, surfaces and how labels and figures are set;
- a **composition** is the shape of one section: a signed letter, a price list, a ruled index, questions that open in place.

They are applied with one tool, which writes only inside `src/`:

```bash
python3 -B -I legible/design.py list                                   # what the catalogue holds
python3 -B -I legible/design.py theme orchard                          # the default look is: theme terminal
python3 -B -I legible/design.py add facts --page src/pages/index.html  # the section goes right before </main>
python3 -B -I legible/design.py remove facts                           # its CSS leaves site.css; remove the HTML too
```

Then replace every sample text with facts the user gave, and run `python3 legible/build.py --all`.

## Themes

| Theme | Look | For |
|---|---|---|
| `terminal` (default) | Dark slate, static glows, cyan actions, monospace labels | Software projects, developer tools, technical services |
| `orchard` | Oat paper, deep green ink, old-style serif heads, ruled steps | Shops, makers, farms, bakeries, tea rooms, florists |
| `desk` | Warm grey paper, cotton cards lit from the left, coral-red signal, dark board | Professional services, consultants, agencies, clinics |
| `sticker` | Off-white sheet, heavy capitals, hot pink and lime, tilted die-cut cards | Shops, merch, events, children's activities |

Applying a theme changes the token values in the `:root` of `site.css`, puts the theme's rules in section 11 of the stylesheet and sets `theme_color` in `site.json` and the `color-scheme` meta in `layout.html`. Switching is reversible: `theme terminal` gives back the base byte for byte. While `src/static/images/logo.svg` is still legible's sample logo, it switches to the version drawn for a light or a dark background (`assets/logo-on-light.svg`, `assets/logo-on-dark.svg`); a business's own logo is never touched. `og-image.png` stays as it is: after a change of background, check that the business logo and the social image still read well.

**Fonts.** Themes use only fonts already installed on the visitor's device. When a theme is inspired by a web font, its header names the closest system faces per platform and the CSS closes the gap with weight, tracking, case, line height and figure style (`oldstyle-nums`, `tabular-nums`).

## Compositions

| Composition | Shape | Use it for |
|---|---|---|
| `statement` | One sentence set very large, a short line under it | The one thing a visitor should remember |
| `split` | Text beside one photograph | A place, a workshop, a product, a person |
| `facts` | Definition list in a ruled grid | Hours, where, languages, how to pay, how to book |
| `steps` | Ordered list numbered by CSS | How to book, how a service runs |
| `price-list` | Items, a dotted leader and a price | A menu, services, treatments |
| `gallery` | Photographs with captions, as many columns as fit | The place, the work, the products |
| `letter` | A signed note at a reading measure | Family businesses, practices, studios |
| `quote` | One real quotation with its author | A customer's or the press's own words |
| `faq` | Questions that open in place (`<details>`) | What visitors ask before they write |
| `link-list` | A ruled index of pages | Services, areas or guides with their own page |

Each composition is a pair of files: `compositions/<name>.html` (one `<section>` labelled by its `h2`, semantic elements, sample copy) and `compositions/<name>.css` (classes named after the composition, tokens only). Every text in them is sample copy, and the header of each file says when **not** to use it: a `quote` is only for a real quotation, a `price-list` only with prices the user gave.

### Starting points for a home page

Pick the sections from what the visitor comes to do, then keep only those the user has real material for. These are starting points, not templates.

| Kind of site | Home page, after the hero |
|---|---|
| Restaurant, café, bakery | `statement` · `price-list` · `gallery` · `facts` · contact band |
| Shop or maker | `split` · `gallery` · `letter` · `faq` |
| Professional service, clinic | `link-list` · `steps` · `facts` · `faq` · contact band |
| Person, portfolio | `letter` · `gallery` · `quote` (only a real one) · `link-list` |

## Adding to the catalogue

- **A theme** is one file, `themes/<name>.css`: a header comment with `theme:`, `summary:`, `for:`, `origin:` and `fonts:`; a `:root` block that sets every token `terminal.css` sets (tokens of its own are allowed); and a `/* ---- Character ---- */` line followed by rules that use only `var(--…)`. Colours are `#RRGGBB` and must keep the contrast pairs of the base.
- **A composition** is `compositions/<name>.html` with a header comment (`composition:`, `summary:`, `use:`, `avoid:`) and one `<section class="section page-width <name>" aria-labelledby="<name>-title">`, plus `compositions/<name>.css` whose classes are `<name>` or start with `<name>-` and are all used by the HTML. Only the four breakpoints of the base (640, 768, 960, 1100 px), no motion, no JavaScript, no inline styles.
- `tests/test_design.py` runs the base's stylesheet, accessibility and smoke tests again on every theme with every composition on the home page, and builds each composition alone with the strict validator. A new file is covered as soon as it exists.

## Where the idea comes from

The idea of a catalogue of themes, so that generated sites stop converging on one look, comes from [Hallmark](https://www.usehallmark.com/) (`/hallmark`), a design skill for AI coding agents ([MIT](https://github.com/Nutlope/hallmark)). `orchard`, `desk` and `sticker` adapt the palettes and the spirit of its Garden, Coral and Sticker themes. The implementation is legible's own: Python standard library, system fonts, no JavaScript, no motion, and the same tests and validator as the rest of the project. See [`NOTICE`](../NOTICE).
