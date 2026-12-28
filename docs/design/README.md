# Legible design catalogue

Legible separates four complementary decisions:

- **Look:** the complete home page of one kind of business, ready to be written: structure, drawing, colours and lettering, in three editions.
- **Theme:** the visual identity of the whole site (palette, typography, shapes, surfaces and component character).
- **Blueprint:** the purpose, audience, section order and primary conversion action for a kind of website.
- **Composition:** a reusable, semantic section pattern with its own HTML and CSS.

The catalogue contains **10 looks (2 forms and 3 editions each), 12 themes, 10 page blueprints and 20 compositions**. It is intentionally finite: select and combine existing pieces before proposing another catalogue item.

**Credits.** The idea of a theme catalogue, so that generated sites do not converge on one look, comes from [Hallmark](https://github.com/Nutlope/hallmark) (`/hallmark`, MIT). This catalogue is Legible's own implementation: Python standard library only, system fonts, no Node.js, no client-side JavaScript and no motion. `orchard`, `desk` and `sticker` adapt colour values and design notes from Hallmark's Garden, Coral and Sticker themes; see [`NOTICE`](../../NOTICE).

## Ownership and locations

The runtime catalogue is owned by the engine and stored in [`legible/resources/design/`](../../legible/resources/design/): `looks/`, `themes/`, `blueprints/` and `compositions/`, plus `samples/` with the sample text in Spanish. Executable tooling remains in `legible/`; it reads these resources but does not mix them with Python modules.

This guide and the static previews are documentation, not engine resources: previews live in `docs/design/previews/` and are not copied to the production site. The public Design System page lists all themes and shows palette swatches derived from the actual theme tokens. The active project stylesheet is `src/css/site.css`. `src/design/overrides/README.md` describes a reserved future extension point; the current engine has no override schema, loader, fallback or precedence rule and does not read files from that directory.

| Path | Owner | Status and purpose |
|---|---|---|
| `legible/resources/design/` | Legible engine | Shared, read-only catalogue: themes, blueprints and compositions. |
| `legible/design.py` | Legible engine | CLI that reads the shared catalogue and writes selected theme/composition changes into this project's `src/`. |
| `src/css/site.css` | Individual site | Active location for site-specific CSS and applied theme/composition rules. |
| `src/design/overrides/` | Individual site, reserved | README-only extension point; nothing is loaded from it yet. Files placed there have no effect. |
| `docs/design/` | Documentation | Guide and manual previews; never engine runtime input and never copied to `dist/`. |
| `dist/` | Build output | Generated site only. |

Do not edit shared catalogue files to brand one site, and do not create files under `src/design/overrides/` until an actual resolver is implemented. For now, apply an official theme with `design.py theme NAME` and make any further project-specific CSS adjustment in `src/css/site.css`.

## What the expanded catalogue adds

The expansion is more than a longer list of styles. It gives a site author three separate, reusable decisions:

- **Visual identity:** twelve complete themes provide distinct palettes, typography treatments, surfaces and component character. The previews make those directions comparable before one is applied.
- **Information architecture:** ten blueprints start from the audience, site purpose and primary action. Their required opening and conversion sections keep the page focused, while conditional middle sections prevent unsupported filler.
- **Section design:** twenty semantic compositions provide ready-made patterns for content such as services, teams, proof, comparisons, specifications, locations and transformations. Their HTML and CSS can be placed in blueprint order and adapted to confirmed material.

The result is a broader range of sites built on the same small engine: no new runtime, packages, downloaded fonts, client-side JavaScript, external resources or motion. The read-only `plan` command makes the chosen direction explicit and repeatable for an AI author; the author still adapts it to the real brand and evidence.

## Commands

Run from the repository root:

```bash
python3 -B -I legible/design.py list
python3 -B -I legible/design.py blueprint validate
python3 -B -I legible/design.py blueprint show real-estate
python3 -B -I legible/design.py plan real-estate --format json
python3 -B -I legible/design.py look real-estate --edition forest --has photo --replace
python3 -B -I legible/design.py theme estate
python3 -B -I legible/design.py header masthead
python3 -B -I legible/design.py hero split --page src/pages/index.html
python3 -B -I legible/design.py add features --page src/pages/index.html --variant list
python3 -B -I legible/design.py variant features columns --page src/pages/index.html
python3 -B -I legible/design.py signature --page index.html
python3 -B -I legible/design.py options hospitality --has photo --preview
python3 -B -I legible/design.py add specifications --page src/pages/index.html --after property-title
python3 -B -I legible/design.py remove specifications
```

`blueprint show`, `blueprint validate`, `plan`, `signature` and `options` are read-only on `src/` (`options --preview` writes only `intake/previews/`). `theme`, `header`, `hero`, `add`, `variant` and `remove` write only within `src/`; related multi-file writes are staged and rolled back on ordinary I/O failure. Inserted section HTML is marked `SAMPLE COPY` until all sample text, links and image placeholders have been replaced.

## Looks (10)

A theme changes the material of a page; a look is the page. Each starts from an object of the trade, so the business is recognisable before anything is read, and each works without a single photograph.

| Look | What the home page is | Forms | Editions |
|---|---|---|---|
| `hospitality` | The printed menu over the bar, and the week as a door sign (`--art table`, `cup`, `glass`) | `cover`, `spread` | `oxblood`, `bottle`, `ink` |
| `local-service` | The installer's drawing, services in big type, the written estimate (`--art plumbing`, `electricity`, `building`) | `cover`, `board` | `blueprint`, `brick`, `slate` |
| `education` | The weekly timetable, one colour per subject, the classroom from above | `cover`, `register` | `notebook`, `chalk`, `atlas` |
| `clinic` | A cross as large as the screen and the first visit minute by minute | `cover`, `reception` | `sage`, `azure`, `plum` |
| `professional` | A well-set document: numbered clauses and an engagement letter | `cover`, `letterhead` | `ink`, `seal`, `graphite` |
| `real-estate` | The floor plan, and the home in four measurements | `cover`, `window` | `forest`, `draft`, `clay` |
| `portfolio` | A contact sheet, or an index of projects without photographs (`--art index`, `film`) | `cover`, `cards` | `sheet`, `paper`, `night` |
| `saas` | The product's screen, what changes in a week, plans and technical sheet | `cover`, `desk` | `lime`, `sky`, `peach` |
| `product-showcase` | One piece under an arch with its tag, and the shelf | `cover`, `counter` | `rose`, `sea`, `bone` |
| `events` | The poster with the date, the programme and the ticket | `cover`, `marquee` | `orange`, `green`, `violet` |

`design.py look NAME [--edition E] [--form F] [--brand "#RRGGBB"] [--has photo] [--art A] [--replace]` writes the `<main>` of the home page in the site's language (English or Spanish) and applies the edition through the theme block of `site.css`, so inner pages, header and footer follow it. Without `--edition` or `--form` the site's name draws them; two businesses of one trade get the same pair one time in six, so compare neighbours and choose another when it matters. The phone, email, address and opening hours come from `site.json`, with their links; the rest is sample text. On a page that already wears the look, the command changes the edition, fills the samples `site.json` can answer by then, and keeps everything else that is written. `plan --type` picks the drawing: `CafeOrCoffeeShop` a cup, `BarOrPub` a glass, `Photographer` a strip of film. Every section carries a `SAMPLE COPY` comment, and every value that could be taken for a fact carries `data-sample`; `check_site.py --prelaunch` blocks while either is left, and also on a stand-in photograph. Compositions can be added to a page with a look; a theme cannot replace it without `--replace-look`, because the page needs the look's own rules.

**One brand colour.** `--brand "#RRGGBB"` recolours the edition with the owner's colour; `legible/brand_colour.py` does it by role. Links, buttons and the deep grounds take the brand, darkened (or lightened, on a dark edition) only until their text can be read; the neutrals take a trace of its hue. A light brand, such as a yellow, cannot be a link on white: the links go almost black and the exact colour is kept for the grounds with dark text. A second colour of another family, such as the yellow plate of `local-service`, stays, and so do the subjects of `education`. The command prints the colour the links take when it is not the exact one, and says when the look has no ground for the exact colour (a yellow in `hospitality`). The result passes the same contrast audit as any edition, or nothing is written. Later runs keep the brand, also with another edition; `--brand none` takes it off. An almost white colour is refused. Without the option nothing changes.

**To add or change one**, edit `looks/<blueprint>/look.html` (the sections, with `[[English|Español]]` text and `photo`, `no-photo` and `art` parts), `look.css` (tokens only) one CSS file of tokens per edition, and one `form-<name>.css` per extra form (named in `forms:`, with the sections of the second in `order:`). `ground: pop` says that a form uses the pop colour as the ground of its hero, so a brand colour goes there. An element with `data-fill` (`phone`, `figure`, `contact`, `address`, `week`) takes its value from `site.json`, always through a marker, so that a later change reaches the page. `tests/test_looks.py` checks structure, contrast, languages and that nothing external is loaded. A look adds no script, font or image: the HTML and CSS of a finished home page weigh 9 to 10 KB minified and compressed.

## Themes (12)

| Theme | Character | Suitable directions |
|---|---|---|
| `terminal` (default) | Dark slate, cyan actions, monospace labels | Software projects, developer tools, technical services |
| `orchard` | Oat paper, deep green ink, old-style serif headings | Shops, makers, farms, bakeries, florists |
| `desk` | Warm grey, coral signal, restrained cards | Professional services, agencies, consultants |
| `sticker` | Off-white, vivid pink and lime, expressive shapes | Merch, events, creative and family businesses |
| `atelier` | Mineral paper, bronze accent, quiet editorial serif | Boutique hospitality, architecture, craft |
| `cobalt` | Midnight blue, electric blue, compact labels | Software, engineering, modern B2B |
| `coast` | Sea-glass surfaces, deep teal, rounded components | Wellness, coastal hospitality, travel |
| `noir` | Ink-black, champagne gold, dramatic serif | Premium hospitality, luxury property, premium services |
| `swiss` | Warm white, strict grid, signal red, hard edges | Architecture, engineering, design, consulting |
| `mediterranean` | Chalk, sea blue, warm earth, generous spacing | Restaurants, stays, food, travel and culture |
| `estate` | Limestone, botanical green, understated luxury | Real estate, architecture and premium home services |
| `play` | Soft lilac, violet, expressive rounded forms | Education, workshops, family activities and events |

**Preview all themes.** Run `python3 -m http.server 8000` and open `http://localhost:8000/docs/design/previews/`. Each source preview loads `src/css/site.css` and its actual theme overlay from `legible/resources/design/themes/`. These are manual documentation pages and are not copied into `dist/`. The public Design System page lists the catalogue and provides colour-token swatches for each theme.

Every theme declares the complete token contract of `terminal.css`. Theme-specific rules use existing tokens only; system fonts are used, with no downloaded fonts, JavaScript or motion. Text, controls and focus remain subject to the same stylesheet/accessibility tests.

### Palette accessibility contract

A theme is not accepted merely because its colours are individually valid. Its complete candidate stylesheet must pass the semantic WCAG contrast audit in `legible/accessibility.py` before `design.py theme NAME` writes any file. The audit owns 32 fixed token relationships plus any `.dark-band` text relationships declared by that theme. It enforces 4.5:1 for every text role and 3:1 for functional icons, boundaries and graphical states; translucent overlays are composed over their specified opaque backdrop. A failing theme is rejected transactionally, leaving `site.css`, `site.json` and `layout.html` unchanged.

Do not create a palette-specific test matrix or compare every token to every other token. Add an audit rule only when a real component/state uses that foreground/background pair, and include the component name, WCAG criterion, threshold and rationale. The full policy and parser limits are documented in [`DOCUMENTATION.md`](../../DOCUMENTATION.md#colour-accessibility-enforcement).

The template's documented two-layer radial body glow is audited statically using a conservative RGB luminance envelope that bounds every possible blend of `--glow-1`, `--glow-2` and `--bg`. All body foreground roles (`--text`, `--text-soft`, `--text-muted`, `--accent`, `--info-soft`, `--success`, `--warn`) must retain at least 4.5:1 against that envelope; if the auditor cannot prove that separation, it fails closed. Unsupported gradient syntaxes and CSS background images still produce non-blocking visual-review notes. These notes are not a pass and are not escalated by `--strict`; inspect the rendered page and record the result instead of treating a note as automatic compliance:

```bash
python3 legible/check_site.py --readiness --minify --strict
python3 legible/check_site.py --dir dist
```

This colour audit is not a full WCAG 2.2 conformance check. Colour-only meaning, images, charts, visible focus in context, keyboard operation, semantic HTML and assistive-technology support remain separate responsibilities.

## Page blueprints (10)

| Blueprint | Suitable for | Primary action |
|---|---|---|
| `local-service` | Trades and local services | Call or request a quote |
| `hospitality` | Restaurants, cafés, bars and food venues | Reserve or plan a visit |
| `professional` | Practices, agencies and consultancies | Make a qualified enquiry |
| `product-showcase` | Makers and product catalogues without checkout | Ask about a product |
| `portfolio` | People and studios showing selected work | Discuss a project |
| `real-estate` | Estate agencies and property listings | Arrange a viewing |
| `clinic` | Medical, dental, veterinary and therapy practices | Request an appointment |
| `education` | Schools, academies and course providers | Ask about or join a programme |
| `events` | Conferences, festivals and workshops | Register or reserve a place |
| `saas` | Software products and B2B platforms | Request a demonstration |

A blueprint is a planning contract, not an HTML template. It begins with one required hero and ends with one required conversion section. The middle sections are conditional: include one only when its `include_if` evidence exists and no `omit_if` condition applies. The owner’s actual brand and explicit visual direction take precedence over suggested themes. The first suggestion is only the default when no stronger direction exists.

## Compositions (20)

| Composition | Shape | Use it for |
|---|---|---|
| `statement` | One sentence and supporting line | A specific, verifiable differentiator |
| `split` | Text beside one photograph | A place, product, person or project |
| `facts` | Definition list in a ruled grid | Practical details |
| `steps` | Ordered process | Booking, service or onboarding steps |
| `price-list` | Item list with prices | Confirmed menus, services or treatments |
| `gallery` | Responsive photograph grid | Real work, products, venue or team |
| `letter` | Signed first-person note | Approved business-owner introduction |
| `quote` | One real attributed quotation | Approved customer or press statement |
| `faq` | Native expandable questions | Genuine visitor questions |
| `link-list` | Ruled index of pages | Services, areas or guides |
| `team` | Profiles with portraits and roles | Real staff or collaborators |
| `comparison` | Scrollable comparison table | Confirmed plans, products or options |
| `metrics` | Three labelled figures | Current, sourced statistics |
| `features` | Grid of concrete capabilities | Services, product features or deliverables |
| `cta-band` | Distinct action panel | One working conversion route |
| `specifications` | Structured definition list | Product, property or technical facts |
| `timeline` | Ordered milestones | Dated programmes or real sequences |
| `testimonials` | Multiple attributed quotations | Approved real feedback |
| `location` | Address/service area and visit details | Confirmed location and access information |
| `before-after` | Two comparable photographs | Genuine, documented transformations |

Every composition is a pair: `compositions/<name>.html` and `.css`. HTML contains one labelled `<section>` and semantic markup; CSS uses only classes prefixed by that composition’s slug and shared tokens. No JavaScript, inline styles, external resources or motion are permitted. Image samples use a same-site placeholder and must be replaced with actual approved images before launch.
The starter compositions currently use `/images/og-image.jpg` as that visible stand-in; it is the social preview asset, not a genuine gallery, team or project photograph. Replace each placeholder with the project’s approved image and update its `alt`, intrinsic dimensions and source path before launch.

## Recommended design workflow

1. Identify the visitor, the website’s job and its primary action.
2. Select the closest blueprint by purpose and conversion goal, not merely by industry label.
3. Run `python3 -B -I legible/design.py plan BLUEPRINT [--theme THEME] [--format text|json]`.
4. Respect the owner’s logo, brand assets, explicit colour direction and reference style before theme suggestions.
5. Author the hero and final conversion section for the real business. Include only conditional compositions backed by confirmed facts or genuine assets.
6. Apply the chosen theme and insert selected compositions in blueprint order using `--before ID` or `--after ID`.
7. Replace all `SAMPLE COPY`, links and image placeholders; remove the sample-copy marker only after the section is complete.
8. Run the full tests, `python3 legible/check_site.py --readiness --minify --strict`.

`plan` is a read-only hand-off for an AI author. It resolves theme choice and section guidance, but it does not decide whether optional evidence exists, generate the page, or write project files.

## Layouts: header, hero and section shapes

A theme changes colours, type and surfaces; it does not change where things are. Two sites with different themes but the same header, the same hero and the same run of sections still read as the same site. Legible therefore treats the *layout* as its own decision and can measure it.

**Layout signature.** `python3 -B -I legible/design.py signature [--page index.html] [--format json]` (read-only) prints, for the project in `src/`:

- the header layout: the `Header layout` block of `site.css` (none means the default, `bar`);
- per page, the hero layout: the `hero--<name>` class of the section with `id="hero"` (none means `stack`; an inner page's title section is reported as `inner`);
- per page, the *shape* of every top-level section of `<main>`, in order.

Every composition declares its shape in its header (`shape:`). The shapes are deliberately few, so that "the same form" can be counted: `cards` (a grid of boxed items), `columns` (items side by side without boxes), `list` (stacked rows), `media` (photographs), `split` (text beside a picture or a panel), `text` (one column of prose), `table` and `band` (a coloured block). A section written by hand is read from its markup: a `card-grid` is `cards`, a `dark-band` is `band`, a picture is `media`, anything else `text`. The one-line signature of a page is `header | hero | shape shape …`, for example `bar | stack | cards cards band text text` for the shipped home.

**The generic look.** The form that AI-generated sites converge on, and the one to avoid unless the content asks for it, is: a one-column hero (eyebrow, big heading, lead, two buttons) under a logo-left/menu-right bar, followed by grids of three boxed cards, a dark call-to-action band and more cards. In signature terms: `bar | stack | cards cards band cards`.

### Header layouts (3)

A header layout is pure CSS on the markup of `src/partials/header.html`: `design.py header NAME` writes one marked block (`Header layout: NAME`) into `site.css`, after the theme and before the compositions, whatever order the commands run in. The layouts use only tokens and set no colour or font of their own, so they work with every theme; every layout with every theme passes the colour audit and the strict validator in the tests. The mobile menu stays the CSS-only checkbox menu.

| Layout | Form | Use it for |
|---|---|---|
| `bar` (default) | Logo left, menu right, one bar | Any site; wide logos and long menus |
| `centered` | Logo centred, menu centred below it; on mobile the logo stays centred | Places and brands that lead with their name |
| `masthead` | Logo on its own line, menu below on a ruled line in small capitals | Professionals, clinics, studios, portfolios, estate agents |

Each blueprint lists its `header_options` in order of preference; `plan` proposes the first and accepts `--header NAME`. Applying `bar` removes the block and gives back the stylesheet byte for byte.

### Hero layouts (4)

The hero is still written for the business: eyebrow, heading, lead and the primary action. A hero layout changes only the structure around that text. `design.py hero NAME [--page src/pages/index.html]` rebuilds the section with `id="hero"`: it keeps its attributes and its text, adds the class `hero--NAME` and writes the layout's CSS as one marked block (`Hero layout: NAME`) after the header layout. Applying `stack` gives back the page and the stylesheet byte for byte. Applying the layout the hero already has changes nothing and succeeds. After `editorial`, whose heading is very large, the next section starts below a rule with more air.

| Layout | Form | Needs |
|---|---|---|
| `stack` (default) | One column of text | Nothing |
| `split` | Text beside one photograph; the photograph goes under the text on mobile | A real photograph of the business (`requires: photo`) |
| `editorial` | Very large heading, narrow lead, three short facts in a ruled column | Two or three confirmed short facts (`requires: facts`) |
| `band` | Full-width block in the theme's accent colour, text and buttons inverted | Nothing; every colour pair is one the audit already checks |

The parts a layout adds beside the text (the stand-in photograph, the sample facts) are marked `SAMPLE COPY` for the prelaunch check. When the layout changes, an untouched sample part is dropped quietly; a part already written for the business is kept unless `--drop` is given, and the command prints what it left out. Each blueprint lists its `hero_options`; `plan` proposes the first one whose needs the owner meets (`--has photo`, `--has facts`), reports the ones it skipped and why, and accepts `--hero NAME`.

### Composition variants and page rhythm

Five compositions have other forms, chosen with `add NAME --variant VARIANT` or changed later with `variant NAME VARIANT|default --page PAGE` (only the class of the section changes; its words, links and pictures stay):

| Composition | Own form | Variants |
|---|---|---|
| `features` | `cards` | `list` (ruled rows, no boxes), `columns` (side by side under an accent rule) |
| `gallery` | `media` grid | `mosaic` (one wide photograph over the others), `wide` (one large photograph per row, caption beside it) |
| `testimonials` | `cards` | `stack` (large statements one under another against an accent rule) |
| `price-list` | `list` | `columns` (two newspaper columns), `cards` (one box per item) |
| `steps` | `columns` | `rail` (numbers on a vertical rule), `cards` (one box per step) |

A variant is a modifier class on the section (`features--list`) and a file under `compositions/variants/<composition>/<variant>.css` with its `shape:`. Its rules join the composition's block in `site.css` after a `/* variant: NAME */` line, only while a page uses it; the first part of the block (the composition's own rules, as the site may have adjusted them) is never rewritten.

**Rhythm.** `plan` gives each section a shape and, when a composition would repeat the shape of the section before it, gives it the first variant with another shape (preferring one that does not repeat the next section either). The reason is printed (`Form: the columns variant, because the previous section is also cards`) and the section's command carries `--variant`. Hand-written sections should follow the same rule: do not write another grid of boxed cards right after one.

### Visual options with previews

`design.py options BLUEPRINT [--theme THEME] [--has photo|facts] [--omit ID="reason"] [--count 1-3] [--seed TEXT] [--preview] [--format json]` combines the pieces into three options with fixed roles: **A** the safest (the plan), **B** the most different from A that still fits the blueprint, **C** in between. It uses only the themes, header layouts and hero layouts the blueprint lists, skips hero layouts whose material the owner lacks, keeps an owner's theme in all three, and reports which pieces each option changes (`theme`, `header`, `hero`, `forms`). A is always what `plan` proposes with the same arguments. The business name (`--name`, by default `site_name`) seeds B and C, choosing among pieces of near rank and still favouring the blueprint's first ones: the same business always gets the same options, two bars get different B and C (in the tests, twenty bar names give at least five different sets), and `--seed TEXT` asks for another set. The seed is used only to propose; the build never depends on it. With `--preview` it writes `intake/previews/` (git-ignored): each option as a static page built from the project's stylesheet, the catalogue markup and a provisional wordmark, and an `index.html` that shows them side by side. No script, no external resource; sample and pending text only, so the owner chooses the form, not the words. Each option lists the commands that apply it, in the plan's order: every `add` carries `--after` (the hero for the first, then the previous composition), so the sections land above the conversion section written with the hero. The preview's own words (the note, the menu, the hero's pending lines, a short sample of the action) are in the site's language when it is English or Spanish; the catalogue's sample copy stays in English and is marked `lang="en"`.

**No generic opening.** `bar` with `stack` is the generic opening, so neither `plan` nor `options` proposes the two together while the blueprint offers anything else: `plan` takes the blueprint's next hero layout the owner's material allows, or else its next header layout, and says so (`Not bar with stack: …`); `options` leaves that pair out of all three options. An owner who wants it asks for it with `--header bar --hero stack`. The same applies to the forms: when a composition is followed by one with the same shape that has no other form (a features grid before the metrics cards), the composition takes a variant instead.

### Design review

`python3 legible/check_site.py --design-review` reads `src/`, prints the header layout and the signature of every page, and adds notes, never errors (it always exits 0): the home page keeps the default header and hero together, or a page has three or more sections in a row with the same shape other than `text` (running text is how legal pages and guides are meant to read). Each note names the command that would change it. The Legible website itself keeps the standard design (`bar | stack`) on purpose, so the review shows that one note for it.

**Result (December 2026).** Fifteen home pages, the three options for five businesses, all built and passed the strict validator and the colour audit with no notes:

| Business | Option A | Option B | Option C |
|---|---|---|---|
| Bar Colón (hospitality, photo) | `centered \| split`, orchard | `masthead \| band`, sticker | `bar \| split`, coast |
| Bar La Esquina (hospitality, no photo) | `centered \| band`, orchard | `masthead \| band`, sticker | `centered \| band`, coast, other forms |
| Clínica Dental Sonrisa (clinic, facts) | `bar \| editorial`, desk | `masthead \| stack`, coast | `masthead \| stack`, desk |
| Asesoría Martín (professional, facts) | `masthead \| editorial`, desk | `bar \| editorial`, cobalt | `masthead \| stack`, estate |
| Cuadrante (SaaS) | `bar \| band`, cobalt | `centered \| stack`, swiss | `centered \| band`, noir |

**Baseline (before layout variants).** Each blueprint's home, with its first theme suggestion and every composition in order, gave a different run of middle sections but always the same `bar | stack` opening, and every site of the same blueprint was identical:

| Blueprint | Signature |
|---|---|
| `clinic` | `bar \| stack \| cards cards columns split list` |
| `education` | `bar \| stack \| cards list cards list cards` |
| `hospitality` | `bar \| stack \| text list media list list cards split` |
| `professional` | `bar \| stack \| text list columns list list cards cards cards` |
| `saas` | `bar \| stack \| cards cards table table list band` |

## Adding catalogue items

Before adding a new item, demonstrate that no existing theme, blueprint or composition can meet the need. New themes must carry every shared token and pass the same contrast/accessibility suite. New blueprints must use existing, unique compositions and valid theme suggestions. New compositions must have a unique section ID, accurate `use` and `avoid` notes, semantic accessible HTML, token-only CSS, and must build under the strict validator with every theme. Every composition must also be referenced by at least one blueprint; the catalogue tests enforce complete coverage.
