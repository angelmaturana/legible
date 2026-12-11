#!/usr/bin/env python3
"""legible: give a site its own look with a theme and section compositions from the catalogue in design/.

Standard library only. Run it from the project root:

    python3 -B -I legible/design.py list
    python3 -B -I legible/design.py theme orchard            # the default look is: theme terminal
    python3 -B -I legible/design.py add facts --page src/pages/index.html
    python3 -B -I legible/design.py remove facts

What it does, and only that:
  - theme: writes the theme's token values into the :root of src/css/site.css, puts its rules in section 11
    of the stylesheet, and sets theme_color in site.json and the color-scheme meta in layout.html. While the
    logo is still legible's sample, it switches to the sample drawn for a light or a dark background (a
    business's own logo is never touched). Applying `terminal` again gives back the base byte for byte.
  - add: puts the composition's CSS in section 12 of the stylesheet (once) and, with --page, its HTML right
    before </main> of that page; without --page it prints the HTML to paste.
  - remove: takes the composition's CSS out of the stylesheet. The HTML is yours to remove.

It writes only inside src/ and never touches the build, the validator or the tests. The catalogue states no
fact: every text in a composition is sample copy to replace with what the user gave.
"""
import argparse
import re
import sys
from pathlib import Path

LEGIBLE = Path(__file__).resolve().parent
CATALOGUE = LEGIBLE.parent / 'design'
DEFAULT_THEME = 'terminal'
SLUG = re.compile(r'[a-z0-9]+(-[a-z0-9]+)*$')
ROOT_RE = re.compile(r':root\s*\{(.*?)\n\}', re.S)
DECL_RE = re.compile(r'(--[\w-]+|color-scheme)\s*:\s*([^;]+);')
CHARACTER = '/* ---- Character ---- */'
TOKENS_OPEN, TOKENS_CLOSE = '  /* theme tokens */', '  /* end of theme tokens */'
THEME_OPEN = '/* ---- 11. Theme: '
THEME_CLOSE = '/* ---- end of theme ---- */'
COMP_OPEN = '/* ---- 12. Composition: {} ---- */'
COMP_CLOSE = '/* ---- end of composition: {} ---- */'
SAMPLE_LOGOS = {'dark': 'logo-on-dark.svg', 'light': 'logo-on-light.svg'}   # in design/assets/
HEADER_RE = re.compile(r'^\s*(?:/\*|<!--)(.*?)(?:\*/|-->)', re.S)


class Problem(Exception):
    """A request that cannot be carried out; nothing has been written."""


def header(text):
    """The `key: value` fields of the comment that opens a catalogue file (continuation lines are joined)."""
    found = HEADER_RE.match(text)
    if not found:
        return {}
    fields, key = {}, None
    for line in found.group(1).strip().splitlines():
        m = re.match(r'\s*([a-z]+):\s*(.*)', line)
        if m:
            key = m.group(1)
            fields[key] = m.group(2).strip()
        elif key:
            fields[key] += ' ' + line.strip()
    return fields


def names(kind, catalogue=CATALOGUE):
    suffix = '.css' if kind == 'themes' else '.html'
    return sorted(p.stem for p in (catalogue / kind).glob('*' + suffix))


def catalogue_file(kind, slug, suffix, catalogue=CATALOGUE):
    if not SLUG.match(slug or ''):
        raise Problem(f'"{slug}" is not a name of the catalogue')
    path = catalogue / kind / f'{slug}{suffix}'
    if not path.is_file():
        raise Problem(f'there is no {kind[:-1]} "{slug}". Available: {", ".join(names(kind, catalogue))}')
    return path.read_text(encoding='utf-8')


def read_theme(slug, catalogue=CATALOGUE):
    """(declarations, rules) of a theme: the :root values in order and the text after the Character line."""
    text = catalogue_file('themes', slug, '.css', catalogue)
    root = ROOT_RE.search(text)
    if not root or CHARACTER not in text:
        raise Problem(f'themes/{slug}.css needs a :root block and a "{CHARACTER}" line')
    decls = [(n, v.strip()) for n, v in DECL_RE.findall(root.group(1))]
    return decls, text.split(CHARACTER, 1)[1].strip(), header(text)


def _without_block(css, opening, closing):
    """`css` with the block from `opening` to `closing` (both included, plus the blank line before) removed."""
    start = css.find(opening)
    if start < 0:
        return css
    end = css.index(closing, start) + len(closing)
    return css[:start].rstrip('\n') + '\n' + css[end:].lstrip('\n')


def _set_tokens(root, decls, base_names):
    """`root` (the inside of :root) with the values of `decls`; tokens the base does not have go in a block."""
    start = root.find('\n' + TOKENS_OPEN)
    if start >= 0:
        root = root[:start].rstrip('\n') + root[root.index(TOKENS_CLOSE, start) + len(TOKENS_CLOSE):]
    extra = []
    for name, value in decls:
        line = re.compile(r'(?m)^(\s*)%s\s*:\s*[^;]+;' % re.escape(name))
        if name in base_names and line.search(root):
            root = line.sub(lambda m, n=name, v=value: f'{m.group(1)}{n}: {v};', root, count=1)
        else:
            extra.append(f'  {name}: {value};')
    if extra:
        root += '\n\n' + TOKENS_OPEN + '\n' + '\n'.join(extra) + '\n' + TOKENS_CLOSE
    return root


def themed_css(css, slug, decls, rules):
    root = ROOT_RE.search(css)
    if not root:
        raise Problem('src/css/site.css has no :root block')
    inside = root.group(1)
    plain = inside.split('\n' + TOKENS_OPEN)[0]
    base_names = set(n for n, _ in DECL_RE.findall(plain))
    css = css[:root.start(1)] + _set_tokens(inside, decls, base_names) + css[root.end(1):]
    start = css.find(THEME_OPEN)
    if start >= 0:
        css = _without_block(css, css[start:css.index('\n', start)], THEME_CLOSE)
    if not rules:
        return css
    block = f'{THEME_OPEN}{slug} ---- */\n{rules}\n{THEME_CLOSE}\n'
    first_comp = css.find(COMP_OPEN.split('{}')[0])
    if first_comp < 0:
        return css.rstrip('\n') + '\n\n' + block
    return css[:first_comp] + block + '\n' + css[first_comp:]


def apply_theme(root, slug, catalogue=CATALOGUE):
    """Apply a theme to the project at `root`. Returns the files it changed."""
    decls, rules, _ = read_theme(slug, catalogue)
    values = dict(decls)
    if '--bg' not in values or 'color-scheme' not in values:
        raise Problem(f'themes/{slug}.css must declare --bg and color-scheme')
    paths = {k: root / 'src' / rel for k, rel in
             (('css', 'css/site.css'), ('site', 'data/site.json'), ('layout', 'layout.html'))}
    texts = {k: p.read_text(encoding='utf-8') for k, p in paths.items()}
    new = {
        'css': themed_css(texts['css'], slug, decls, rules),
        'site': re.sub(r'("theme_color"\s*:\s*")[^"]*(")', lambda m: m.group(1) + values['--bg'] + m.group(2),
                       texts['site'], count=1),
        'layout': re.sub(r'<meta name="color-scheme" content="[^"]*">',
                         f'<meta name="color-scheme" content="{values["color-scheme"]}">', texts['layout'], count=1),
    }
    changed = [k for k in paths if new[k] != texts[k]]
    for k in changed:
        paths[k].write_text(new[k], encoding='utf-8')
    logo = sample_logo(root, values['color-scheme'], catalogue)
    return [paths[k] for k in changed] + logo


def sample_logo(root, scheme, catalogue=CATALOGUE):
    """Swap legible's own sample logo for its variant drawn for `scheme`. A logo that is not one of the two
    samples (the business's own) is never touched. Returns the files it changed."""
    path = root / 'src' / 'static' / 'images' / 'logo.svg'
    want = SAMPLE_LOGOS.get(scheme)
    if want is None or not path.is_file():
        return []
    samples = {name: (catalogue / 'assets' / name).read_bytes() for name in SAMPLE_LOGOS.values()}
    current = path.read_bytes()
    if current not in samples.values() or current == samples[want]:
        return []
    path.write_bytes(samples[want])
    return [path]


def read_composition(slug, catalogue=CATALOGUE):
    """(html without its header comment, css) of a composition."""
    html = catalogue_file('compositions', slug, '.html', catalogue)
    css = catalogue_file('compositions', slug, '.css', catalogue)
    return HEADER_RE.sub('', html, count=1).strip(), css.strip()


def add_composition(root, slug, page=None, catalogue=CATALOGUE):
    """Add a composition's CSS (once) and, with `page`, its HTML before </main>. Returns (changed, html)."""
    html, rules = read_composition(slug, catalogue)
    css_path = root / 'src' / 'css' / 'site.css'
    css = css_path.read_text(encoding='utf-8')
    writes = []
    if COMP_OPEN.format(slug) not in css:
        css = css.rstrip('\n') + f'\n\n{COMP_OPEN.format(slug)}\n{rules}\n{COMP_CLOSE.format(slug)}\n'
        writes.append((css_path, css))
    if page is not None:
        page = Path(page) if Path(page).is_absolute() else root / page
        try:
            text = page.read_text(encoding='utf-8')
        except OSError as exc:
            raise Problem(f'cannot read the page: {exc}') from exc
        if f'id="{slug}-title"' in text:
            raise Problem(f'{page.name} already has the {slug} composition (id "{slug}-title"); '
                          'add it once and edit it, or change its ids by hand')
        if text.count('</main>') != 1:
            raise Problem(f'{page.name} must have exactly one </main> to know where to add the section')
        block = '\n'.join(('        ' + line) if line else line for line in html.splitlines())
        text, n = re.subn(r'(?m)^([ \t]*)</main>', lambda m: f'\n{block}\n{m.group(1)}</main>', text, count=1)
        if not n:
            raise Problem(f'{page.name} must have </main> on a line of its own to know where to add the section')
        writes.append((page, text))
    for path, text in writes:
        path.write_text(text, encoding='utf-8')
    return [p for p, _ in writes], html


def remove_composition(root, slug, catalogue=CATALOGUE):
    """Take a composition's CSS out of the stylesheet. Returns the pages that still use its classes."""
    read_composition(slug, catalogue)
    css_path = root / 'src' / 'css' / 'site.css'
    css = css_path.read_text(encoding='utf-8')
    if COMP_OPEN.format(slug) not in css:
        raise Problem(f'site.css does not have the {slug} composition')
    css_path.write_text(_without_block(css, COMP_OPEN.format(slug), COMP_CLOSE.format(slug)), encoding='utf-8')
    used = re.compile(r'class="[^"]*\b%s(?:-[\w-]+)?\b' % re.escape(slug))
    return [p for p in sorted((root / 'src').rglob('*.html')) if used.search(p.read_text(encoding='utf-8'))]


def show_list(catalogue=CATALOGUE):
    print('Themes (python3 -B -I legible/design.py theme <name>):')
    for slug in names('themes', catalogue):
        fields = read_theme(slug, catalogue)[2]
        default = ' (default)' if slug == DEFAULT_THEME else ''
        print(f'  {slug}{default}: {fields.get("summary", "")}\n      for: {fields.get("for", "")}')
    print('\nCompositions (python3 -B -I legible/design.py add <name> --page src/pages/<page>/index.html):')
    for slug in names('compositions', catalogue):
        fields = header(catalogue_file('compositions', slug, '.html', catalogue))
        print(f'  {slug}: {fields.get("summary", "")}\n      use: {fields.get("use", "")}')


def parse_args(argv):
    p = argparse.ArgumentParser(prog='design.py', description='Themes and section compositions for a site.')
    p.add_argument('--root', help='project root (default: the folder that holds legible/)')
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('list', help='list the themes and compositions of the catalogue')
    t = sub.add_parser('theme', help='apply a theme (terminal is the default look)')
    t.add_argument('name')
    a = sub.add_parser('add', help="add a composition's CSS and, with --page, its HTML")
    a.add_argument('name')
    a.add_argument('--page', help='page to add the section to, before </main> (for example src/pages/index.html)')
    r = sub.add_parser('remove', help="take a composition's CSS out of the stylesheet")
    r.add_argument('name')
    return p.parse_args(argv)


def run(args):
    root = Path(args.root) if args.root else LEGIBLE.parent
    if args.command == 'list':
        show_list()
        return 0
    if args.command == 'theme':
        changed = apply_theme(root, args.name)
        for path in changed:
            print(f'  wrote {path.relative_to(root).as_posix()}')
        print(f'✓ Theme {args.name} applied. Check the business logo and og-image.png against the new background, '
              'then run: python3 legible/build.py --all')
        return 0
    if args.command == 'add':
        changed, html = add_composition(root, args.name, args.page)
        for path in changed:
            print(f'  wrote {path.relative_to(root).as_posix()}')
        if args.page is None:
            print(f'Paste this section inside <main> of a page:\n\n{html}\n')
        print(f'✓ Composition {args.name} added. Replace every sample text with facts the user gave, '
              'then run: python3 legible/build.py --all')
        return 0
    still = remove_composition(root, args.name)
    print(f'✓ Composition {args.name} removed from site.css.')
    for page in still:
        print(f'⚠ {page.relative_to(root).as_posix()} still uses its classes: remove that section too.')
    return 0


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return run(args)
    except Problem as exc:
        print(f'✗ {exc}. Nothing was written.', file=sys.stderr)
        return 1
    except OSError as exc:
        print(f'✗ {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
