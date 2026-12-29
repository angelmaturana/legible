#!/usr/bin/env python3
"""Central, dependency-free colour accessibility policy for Legible.

This module owns WCAG contrast calculations and the semantic colour relationships used by the
shared design system. It deliberately does not compare every colour with every surface: only
relationships that correspond to real components/states are enforced. CSS effects that cannot be
resolved statically are reported as visual-review notes rather than silently treated as compliant.

The pairs are pairs of tokens, so ``stylesheet_findings`` lists what they cannot see in the source stylesheet: a
colour written outside ``:root`` and a removed focus outline. Those are conditional tasks, never errors.
"""
from dataclasses import dataclass, field
import re

ROOT_RE = re.compile(r':root\s*\{([^{}]*)\}', re.I | re.S)
# The last declaration of a block may have no `;` (minified CSS ends `--lime:#CAE649}`): the end closes it too.
TOKEN_RE = re.compile(r'(--[\w-]+)\s*:\s*([^;}]+?)\s*(?:;|$)')
COMMENT_RE = re.compile(r'/\*.*?\*/', re.S)
VAR_RE = re.compile(r'^var\(\s*(--[\w-]+)\s*(?:,\s*(.+))?\)$', re.S)
HEX_RE = re.compile(r'^#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$', re.I)


@dataclass(frozen=True)
class ContrastRule:
    """A semantic foreground/background pair that exists in Legible's design system."""

    foreground: str
    background: str
    minimum: float
    criterion: str
    component: str
    backdrop: str = ''
    rationale: str = ''


@dataclass(frozen=True)
class ContrastFailure:
    rule: ContrastRule
    ratio: float
    foreground_value: str
    background_value: str
    effective_background: str

    def render(self):
        return (
            f'Component: {self.rule.component}\n'
            f'Foreground: --{self.rule.foreground} ({self.foreground_value})\n'
            f'Background: --{self.rule.background} ({self.background_value})\n'
            f'Calculated: {self.ratio:.3f}:1\n'
            f'Required: {self.rule.minimum:.2f}:1\n'
            f'Criterion: WCAG 2.2 — {self.rule.criterion}\n'
            f'Fix: Adjust the foreground/background token pair so it meets the threshold.'
        )


@dataclass
class AuditReport:
    errors: list = field(default_factory=list)
    review_notes: list = field(default_factory=list)
    checked_pairs: int = 0

    @property
    def passed(self):
        return not self.errors


def parse_color(value):
    """Parse CSS #RGB[A], #RRGGBB[AA], rgb[a] values or ``transparent`` into RGBA floats."""
    if not isinstance(value, str):
        raise ValueError('colour must be a string')
    value = value.strip().lower()
    if value == 'transparent':
        return (0.0, 0.0, 0.0, 0.0)

    match = HEX_RE.fullmatch(value)
    if match:
        raw = match.group(1)
        if len(raw) in (3, 4):
            parts = [int(ch * 2, 16) / 255 for ch in raw]
        else:
            parts = [int(raw[i:i + 2], 16) / 255 for i in range(0, len(raw), 2)]
        if len(parts) == 3:
            parts.append(1.0)
        return tuple(parts)

    function = re.fullmatch(r'rgba?\((.*)\)', value, re.S)
    if function:
        content = function.group(1).strip().replace(',', ' ')
        if '/' in content:
            colour_part, alpha_part = content.split('/', 1)
            pieces = colour_part.split() + [alpha_part.strip()]
        else:
            pieces = content.split()
        if len(pieces) not in (3, 4):
            raise ValueError(f'unsupported rgb() colour: {value}')
        channels = []
        for piece in pieces[:3]:
            if piece.endswith('%'):
                channel = float(piece[:-1]) / 100
            else:
                channel = float(piece) / 255
            if not 0 <= channel <= 1:
                raise ValueError(f'RGB channel out of range: {piece}')
            channels.append(channel)
        alpha = 1.0
        if len(pieces) == 4:
            piece = pieces[3]
            alpha = float(piece[:-1]) / 100 if piece.endswith('%') else float(piece)
            if not 0 <= alpha <= 1:
                raise ValueError(f'alpha channel out of range: {piece}')
        return (*channels, alpha)

    raise ValueError(f'unsupported colour value: {value}')


def composite(foreground, background):
    """Composite RGBA foreground over RGBA background using source-over alpha."""
    fr, fg, fb, fa = foreground
    br, bg, bb, ba = background
    out_alpha = fa + ba * (1 - fa)
    if out_alpha == 0:
        return (0.0, 0.0, 0.0, 0.0)
    factor = ba * (1 - fa)
    return (
        (fr * fa + br * factor) / out_alpha,
        (fg * fa + bg * factor) / out_alpha,
        (fb * fa + bb * factor) / out_alpha,
        out_alpha,
    )


def relative_luminance(colour):
    """WCAG relative luminance for an opaque CSS colour (or an already-composited RGBA tuple)."""
    rgba = parse_color(colour) if isinstance(colour, str) else colour
    if rgba[3] < 1:
        raise ValueError('relative luminance requires an opaque, composited colour')
    channels = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
                for channel in rgba[:3]]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(foreground, background, backdrop=None):
    """Return the WCAG ratio, correctly compositing translucent foreground/background colours.

    ``backdrop`` is mandatory whenever the background colour is translucent; it represents the
    opaque surface behind that layer. The foreground is composited over the resulting background.
    """
    fg = parse_color(foreground) if isinstance(foreground, str) else foreground
    bg = parse_color(background) if isinstance(background, str) else background
    if bg[3] < 1:
        if backdrop is None:
            raise ValueError('a backdrop is required to resolve a translucent background')
        base = parse_color(backdrop) if isinstance(backdrop, str) else backdrop
        if base[3] < 1:
            raise ValueError('the backdrop must be opaque')
        bg = composite(bg, base)
    elif backdrop is not None:
        # An explicit backdrop is only applied when the supplied background is translucent.
        pass
    if fg[3] < 1:
        fg = composite(fg, bg)
    high, low = sorted((relative_luminance(fg), relative_luminance(bg)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def meets_contrast(actual, required):
    """Compare unrounded contrast values; display rounding must never make a failing pair pass."""
    return actual >= required


# The matrix is intentionally semantic, not Cartesian. Each pair is tied to a real usage in
# site.css or the theme catalogue. Text uses a conservative 4.5:1 policy everywhere, even where
# WCAG would allow 3:1 for large text. Functional boundaries/focus and iconography require 3:1.
CONTRAST_RULES = tuple(
    ContrastRule(fg, bg, 4.5, '1.4.3', component,
                 rationale='Conservative system policy: all text remains readable at 4.5:1.')
    for fg, component in (
        ('text', 'Primary text'),
        ('text-soft', 'Secondary text'),
        ('text-muted', 'Muted text and navigation'),
        ('accent', 'Links, active navigation, keyboard focus indicator and accent labels'),
    )
    for bg in ('bg', 'bg-header', 'bg-alt', 'surface-2')
) + (
    ContrastRule('info-soft', 'bg', 4.5, '1.4.3', 'Informational labels'),
    ContrastRule('warn', 'bg', 4.5, '1.4.3', 'Warning labels and footer headings'),
    ContrastRule('success', 'bg', 4.5, '1.4.3', 'Success labels and indicators'),
    ContrastRule('accent-text', 'accent', 4.5, '1.4.3', 'Filled actions and active navigation'),
    ContrastRule('accent-text', 'accent-hi', 4.5, '1.4.3', 'Hover and focus state of filled actions'),
    ContrastRule('edge', 'bg', 3.0, '1.4.11', 'Functional control boundaries'),
    ContrastRule('edge', 'bg-header', 3.0, '1.4.11', 'Functional control boundaries in the header'),
    ContrastRule('edge', 'surface-2', 3.0, '1.4.11', 'Functional control boundaries on cards'),
    ContrastRule('edge', 'bg-alt', 3.0, '1.4.11', 'Functional control boundaries on alternate surfaces'),
    ContrastRule('whatsapp-icon', 'whatsapp', 3.0, '1.4.11', 'WhatsApp floating button icon'),
    ContrastRule('whatsapp-icon', 'whatsapp-hover', 3.0, '1.4.11', 'WhatsApp floating button hover icon'),
    # The secondary button and menu-toggle hover surfaces use the translucent overlays in :root.
    ContrastRule('text', 'overlay-1', 4.5, '1.4.3', 'Secondary action text over its translucent surface', 'bg'),
    ContrastRule('accent', 'overlay-1', 4.5, '1.4.3', 'Secondary action hover text over its translucent surface', 'bg'),
    ContrastRule('edge', 'overlay-1', 3.0, '1.4.11', 'Secondary action boundary over its translucent surface', 'bg'),
    ContrastRule('text', 'overlay-2', 4.5, '1.4.3', 'Menu toggle on its translucent hover surface', 'bg-header'),
    ContrastRule('accent', 'overlay-2', 4.5, '1.4.11', 'Keyboard focus indicator over the translucent menu surface', 'bg-header'),
)

# The pairs of the looks (resources/design/looks/): checked only in a stylesheet that defines both tokens.
OPTIONAL_CONTRAST_RULES = tuple(
    ContrastRule(fg, bg, 4.5, '1.4.3', component) for fg, bg, component in (
        ('on-deep', 'deep', 'Text on the dark ground of a look'),
        ('on-pop', 'pop', 'Text on the bright ground of a look'),
        ('text', 'paper', 'Text on a sheet'),
        ('text-soft', 'paper', 'Secondary text on a sheet'),
        ('text-muted', 'paper', 'Muted text on a sheet'),
        ('text', 'tint-a', 'Timetable text'),
        ('text', 'tint-b', 'Timetable text'),
        ('text', 'tint-c', 'Timetable text'),
        ('text', 'tint-d', 'Timetable text'),
        ('film-text', 'film', 'Captions on film'),
    )
)


def _css_rules(css):
    """Yield flat CSS selector/declaration pairs, including rules inside media blocks."""
    clean = COMMENT_RE.sub('', css)
    for selector, body in re.findall(r'([^{}]+)\{([^{}]*)\}', clean, re.S):
        declarations = {}
        for declaration in body.split(';'):
            if ':' not in declaration:
                continue
            name, value = declaration.split(':', 1)
            declarations[name.strip().lower()] = value.strip()
        yield [item.strip() for item in selector.split(',')], declarations


def _root_tokens(css):
    roots = list(ROOT_RE.finditer(COMMENT_RE.sub('', css)))
    if len(roots) != 1:
        raise ValueError(f'stylesheet must contain exactly one :root block (found {len(roots)})')
    pairs = TOKEN_RE.findall(roots[0].group(1))
    tokens = {}
    duplicates = []
    for name, value in pairs:
        if name in tokens:
            duplicates.append(name)
        tokens[name] = value.strip()
    if duplicates:
        raise ValueError('tokens declared more than once: ' + ', '.join(sorted(set(duplicates))))
    return tokens


def _resolve(value, tokens, seen=()):
    value = value.strip()
    match = VAR_RE.fullmatch(value)
    if not match:
        return parse_color(value)
    name, fallback = match.groups()
    if name in seen:
        raise ValueError('cyclic token reference: ' + ' -> '.join((*seen, name)))
    if name not in tokens:
        if fallback:
            return _resolve(fallback, tokens, (*seen, name))
        raise ValueError(f'undefined colour token {name}')
    return _resolve(tokens[name], tokens, (*seen, name))


def _hex(rgba):
    return '#' + ''.join(f'{round(max(0, min(1, channel)) * 255):02X}' for channel in rgba[:3])


def _check_rule(rule, tokens, report):
    fg_name = '--' + rule.foreground
    bg_name = '--' + rule.background
    missing = [name for name in (fg_name, bg_name) if name not in tokens]
    if rule.backdrop:
        back_name = '--' + rule.backdrop
        if back_name not in tokens:
            missing.append(back_name)
    if missing:
        report.errors.append(f'{rule.component}: missing required colour token(s): {", ".join(missing)}')
        return
    try:
        fg = _resolve(tokens[fg_name], tokens)
        bg = _resolve(tokens[bg_name], tokens)
        back = _resolve(tokens['--' + rule.backdrop], tokens) if rule.backdrop else None
        surface, colour = (bg_name, bg) if back is None else (back_name, back)
        if colour[3] < 1:
            # One cause, one error: every pair on this surface would repeat it.
            message = (f'{surface} must be an opaque colour, without transparency (it is {tokens[surface]}): '
                       'the contrast of what is on it cannot be checked')
            if message not in report.errors:
                report.errors.append(message)
            return
        ratio = contrast_ratio(fg, bg, back)
        effective_bg = composite(bg, back) if bg[3] < 1 else bg
    except (ValueError, TypeError) as exc:
        report.errors.append(f'{rule.component}: cannot audit {fg_name}/{bg_name}: {exc}')
        return
    report.checked_pairs += 1
    if not meets_contrast(ratio, rule.minimum):
        report.errors.append(ContrastFailure(rule, ratio, tokens[fg_name], tokens[bg_name], _hex(effective_bg)))


def _audit_dark_bands(css, tokens, report):
    """Inspect the actual foreground/background pair declared by each theme's .dark-band rule."""
    rules = list(_css_rules(css))
    band = {}
    lead = {}
    for selectors, declarations in rules:
        if '.dark-band' in selectors:
            band.update(declarations)
        if '.dark-band .lead' in selectors:
            lead.update(declarations)
    if not band and not lead:
        return
    background_value = band.get('background-color') or band.get('background')
    if not background_value or background_value.lower() in ('none', 'transparent'):
        report.review_notes.append('.dark-band has no statically resolvable opaque background; inspect its rendered surface.')
        return
    # A filled button takes the accent as its background: on a band of that colour it disappears.
    if (_token_name(background_value) or background_value) in ('--accent', tokens.get('--accent')) and not any(
            '.dark-band .button.primary' in selectors for selectors, _ in rules):
        report.review_notes.append('.dark-band uses the accent, the background of a filled button, and has no '
                                   '.dark-band .button.primary rule: the button is invisible on it.')
    foreground_value = band.get('color', 'var(--text)')
    for label, colour_value in (('.dark-band text', foreground_value),
                                ('.dark-band lead text', lead.get('color', foreground_value))):
        try:
            foreground = _resolve(colour_value, tokens)
            background = _resolve(background_value, tokens)
            if background[3] < 1:
                raise ValueError('the band background is translucent; its underlying surface must be inspected')
            ratio = contrast_ratio(foreground, background)
        except ValueError as exc:
            report.review_notes.append(f'{label}: manual visual review required ({exc}).')
            continue
        report.checked_pairs += 1
        if not meets_contrast(ratio, 4.5):
            fg_label = _token_name(colour_value) or colour_value
            bg_label = _token_name(background_value) or background_value
            rule = ContrastRule(fg_label.lstrip('-'), bg_label.lstrip('-'), 4.5, '1.4.3', label)
            report.errors.append(ContrastFailure(rule, ratio, colour_value, background_value, _hex(background)))


def _token_name(value):
    match = VAR_RE.fullmatch(value.strip())
    return match.group(1) if match else None


def _split_css_top_level(value, delimiter=','):
    """Split a CSS value at delimiters outside functions and quoted strings."""
    parts, start, depth, quote = [], 0, 0, None
    escaped = False
    for index, char in enumerate(value):
        if quote:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in ('"', "'"):
            quote = char
        elif char == '(':
            depth += 1
        elif char == ')':
            depth = max(0, depth - 1)
        elif char == delimiter and depth == 0:
            parts.append(value[start:index].strip())
            start = index + 1
    parts.append(value[start:].strip())
    return parts


def _audit_supported_body_gradient(background, tokens, report):
    """Audit Legible's two-layer radial glow across every opacity combination.

    This deliberately supports only the documented body background contract:
    glow-1 over glow-2 over the opaque --bg surface. A conservative per-channel
    RGB envelope contains every possible opacity blend and overlap, including
    combinations the actual gradient geometry never produces. Other gradient
    syntaxes remain a manual-review case.
    """
    layers = _split_css_top_level(background)
    if len(layers) != 3:
        return False

    def is_glow_layer(layer, token):
        prefix = 'radial-gradient('
        if not layer.lower().startswith(prefix):
            return False
        depth = 0
        closing = None
        for index, character in enumerate(layer[len('radial-gradient'):], start=len('radial-gradient')):
            if character == '(':
                depth += 1
            elif character == ')':
                depth -= 1
                if depth == 0:
                    closing = index
                    break
        if closing is None:
            return False
        arguments = _split_css_top_level(layer[len(prefix):closing])
        return (
            len(arguments) == 3
            and re.fullmatch(r'var\(\s*' + re.escape(token) + r'\s*\)', arguments[1], re.I)
            and arguments[2].strip().lower() == 'transparent'
        )

    if not (is_glow_layer(layers[0], '--glow-1')
            and is_glow_layer(layers[1], '--glow-2')
            and re.fullmatch(r'var\(\s*--bg\s*\)', layers[2], re.I)):
        return False

    foreground_names = (
        '--text', '--text-soft', '--text-muted', '--accent',
        '--info-soft', '--success', '--warn',
    )
    required_names = (*foreground_names, '--bg', '--glow-1', '--glow-2')
    missing = [name for name in required_names if name not in tokens]
    if missing:
        report.errors.append(
            'body radial gradient cannot be audited; missing required colour token(s): '
            + ', '.join(missing)
        )
        return True

    try:
        resolved = {name: _resolve(tokens[name], tokens) for name in required_names}
        if any(colour[3] < 1 for colour in resolved.values()):
            raise ValueError('gradient, surface and text tokens must resolve to opaque colours')
    except (ValueError, TypeError) as exc:
        report.errors.append(f'body radial gradient cannot be audited: {exc}')
        return True

    base = resolved['--bg']
    glow_1 = resolved['--glow-1']
    glow_2 = resolved['--glow-2']

    # Every CSS result is a convex blend of these three opaque colours. Therefore
    # each rendered RGB channel is bounded by the per-channel minima/maxima below.
    # Relative luminance is monotonic in every sRGB channel, so these two synthetic
    # colours provide a conservative luminance envelope for every opacity/overlap.
    vertices = (base, glow_1, glow_2)
    lower_bound = tuple(min(colour[channel] for colour in vertices) for channel in range(3)) + (1.0,)
    upper_bound = tuple(max(colour[channel] for colour in vertices) for channel in range(3)) + (1.0,)
    minimum_background = relative_luminance(lower_bound)
    maximum_background = relative_luminance(upper_bound)

    gradient_description = 'radial-gradient(--glow-1 / --glow-2 / --bg)'
    for foreground_name in foreground_names:
        foreground = resolved[foreground_name]
        foreground_luminance = relative_luminance(foreground)
        if foreground_luminance < minimum_background:
            effective_background = lower_bound
            # The darkest possible background is the limiting case for dark text.
            high, low = minimum_background, foreground_luminance
        elif foreground_luminance > maximum_background:
            effective_background = upper_bound
            high, low = foreground_luminance, maximum_background
        else:
            report.errors.append(
                f'body radial gradient cannot be certified for {foreground_name}: '
                f'its luminance falls inside the conservative blend envelope '
                f'({_hex(lower_bound)}–{_hex(upper_bound)}); adjust the foreground or glow tokens '
                'so the full envelope remains at least 4.5:1 away.'
            )
            report.checked_pairs += 1
            continue

        actual = (high + 0.05) / (low + 0.05)
        report.checked_pairs += 1
        if not meets_contrast(actual, 4.5):
            rule = ContrastRule(
                foreground_name.lstrip('-'), 'body-gradient', 4.5, '1.4.3',
                f'Body radial-gradient background text ({foreground_name})',
                rationale='Uses a conservative per-channel luminance envelope for every blend of the two CSS glow layers.',
            )
            report.errors.append(ContrastFailure(
                rule, actual, tokens[foreground_name], gradient_description, _hex(effective_background)
            ))
    return True


def _review_unresolved_effects(css, tokens, report):
    """Audit Legible's supported body glows and flag other unresolved visual effects."""
    clean = COMMENT_RE.sub('', css)
    declarations_by_selector = {}
    for selectors, declarations in _css_rules(clean):
        for selector in selectors:
            merged = declarations_by_selector.setdefault(selector, {})
            merged.update(declarations)
    body = declarations_by_selector.get('body', {})
    background = body.get('background', '')
    background_image = body.get('background-image', '')
    gradient_pattern = r'(?:repeating-)?(?:linear|radial|conic)-gradient\s*\('
    background_has_gradient = bool(re.search(gradient_pattern, background, re.I))
    image_has_gradient = bool(re.search(gradient_pattern, background_image, re.I))
    if background_has_gradient:
        supported = _audit_supported_body_gradient(background, tokens, report)
        if not supported:
            report.review_notes.append(
                'body background contains a gradient outside the statically supported two-layer radial-glow contract; inspect rendered text contrast visually.'
            )
    if image_has_gradient:
        report.review_notes.append(
            'body background-image contains a gradient outside the supported background shorthand; inspect rendered text contrast visually.'
        )
    for selector, declarations in declarations_by_selector.items():
        image_value = declarations.get('background-image', '') + ' ' + declarations.get('background', '')
        if 'url(' in image_value.lower():
            report.review_notes.append(
                f'{selector}: background image may affect adjacent colour contrast; inspect the rendered component visually.'
            )


def audit_stylesheet(css, source='site.css'):
    """Audit the known semantic colour relationships in a Legible stylesheet.

    The returned ``errors`` are build-blocking. ``review_notes`` identify effects that static token
    analysis cannot prove (for example gradients and CSS background images) and are intentionally
    non-blocking until a visual review is performed.
    """
    report = AuditReport()
    try:
        tokens = _root_tokens(css)
    except ValueError as exc:
        report.errors.append(f'{source}: {exc}')
        return report

    for rule in CONTRAST_RULES:
        _check_rule(rule, tokens, report)
    for rule in OPTIONAL_CONTRAST_RULES:
        if '--' + rule.foreground in tokens and '--' + rule.background in tokens:
            _check_rule(rule, tokens, report)
    _audit_dark_bands(css, tokens, report)
    _review_unresolved_effects(css, tokens, report)
    return report


COLOUR_OUTSIDE_ROOT = 'colour outside :root:'
FOCUS_REMOVED = 'focus outline removed:'
PREFIXES = (COLOUR_OUTSIDE_ROOT, FOCUS_REMOVED)

# What is not CSS syntax: comments, strings and addresses. An address can hold `;`, `#fff` or a colour name.
_OPAQUE_RE = re.compile(r'''/\*.*?(?:\*/|\Z)|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|(?<=url\()[^)"']*''', re.S | re.I)
_LITERAL_RE = re.compile(r'#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{3,4})(?![\w-])'
                         r'|(?<![\w-])(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color|color-mix)\((?:[^()]|\([^()]*\))*\)', re.I)
_NAMED_COLOURS = (
    'aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood '
    'cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgray '
    'darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen '
    'darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue '
    'firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew '
    'hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan '
    'lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray '
    'lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine mediumblue '
    'mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred '
    'midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid '
    'palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple '
    'rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue '
    'slateblue slategray slategrey snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white '
    'whitesmoke yellow yellowgreen').split()
_NAMED_RE = re.compile(r'(?<![\w-])(?:' + '|'.join(_NAMED_COLOURS) + r')(?![\w(-])', re.I)
# The properties where a word such as `red` is a colour and not the name of a font, an animation or a grid area.
_COLOUR_PROPERTY_RE = re.compile(r'--|background|border|outline|fill|stroke|column-rule|filter|text-decoration|'
                                 r'text-emphasis|(?:-webkit-)?(?:box|text)-shadow|-webkit-text-|(?:[\w-]+-)?color$')
_NO_OUTLINE_RE = re.compile(r'(?:^|\s)(?:none|0(?:\.0+)?(?:px|r?em)?)(?=\s|!|$)', re.I)
_GROUPING_RULE_RE = re.compile(r'@(?!(?:-\w+-)?keyframes\b)', re.I)
_PRINT_RE = re.compile(r'@media\s+(?:only\s+)?print\b[^,]*$', re.I)
_WITHOUT_KEYBOARD_RE = re.compile(r':not\(\s*[:.]focus-visible\s*\)', re.I)


def _source_declarations(css):
    """Yield `(selector, property, value, line)` for each declaration a screen uses outside `:root`.

    It follows the braces, so a declaration inside @media or a nested rule keeps its selector. Paper has its own
    colours and no focus (@media print), and @property can only take a literal: neither is yielded."""
    blank = _OPAQUE_RE.sub(lambda match: re.sub(r'[^\n]', ' ', match.group()), css)
    preludes, start = [], 0
    for mark in re.finditer(r'[{};]', blank):
        chunk, begin, start = blank[start:mark.start()], start, mark.end()
        if mark.group() == '{':
            preludes.append(' '.join(COMMENT_RE.sub(' ', css[begin:mark.start()]).split()))
            continue
        name, colon, value = chunk.partition(':')
        selector = ' '.join(prelude for prelude in preludes if not _GROUPING_RULE_RE.match(prelude))
        if colon and selector and selector != ':root' and not any(map(_PRINT_RE.match, preludes)):
            line = css.count('\n', 0, begin + len(chunk) - len(chunk.lstrip())) + 1
            yield selector, name.strip().lower(), value.strip(), line
        if mark.group() == '}' and preludes:
            preludes.pop()


def _literal_colours(name, value):
    if 'mask' in name:  # the colours of a mask are only its transparency
        return []
    found = _LITERAL_RE.findall(value)
    if _COLOUR_PROPERTY_RE.match(name):
        found += _NAMED_RE.findall(_LITERAL_RE.sub(' ', value))
    return list(dict.fromkeys(' '.join(colour.split()) for colour in found))


def _removes_focus(selector, name, value):
    """`:focus:not(:focus-visible)` only takes the outline away from the mouse, so it does not count."""
    return (name in ('outline', 'outline-style', 'outline-width') and _NO_OUTLINE_RE.search(value)
            and not all(_WITHOUT_KEYBOARD_RE.search(part) for part in _split_css_top_level(selector)))


def stylesheet_findings(css, file='src/css/site.css'):
    """`(file, message, action)` tasks of a source stylesheet: one for each colour written outside `:root`, with every
    place that uses it, and one for all the rules that remove the focus outline."""
    colours, outlines = {}, []
    for selector, name, value, line in _source_declarations(css):
        for colour in _literal_colours(name, value):
            colours.setdefault(colour.lower(), (colour, []))[1].append(f'{selector} {{ {name} }} (line {line})')
        if _removes_focus(selector, name, value):
            outlines.append(f'{selector} {{ {name}: {value} }} (line {line})')
    found = [(file, f'{COLOUR_OUTSIDE_ROOT} {colour} in {", ".join(places)}; its contrast is not checked',
              'use a token of :root that already has that role (var(--text), var(--accent)...), so that the contrast '
              'audit covers it') for colour, places in colours.values()]
    if outlines:
        found.append((file, f'{FOCUS_REMOVED} {", ".join(outlines)}; whoever uses the keyboard may not see where they are',
                      'delete the declaration, or give the outline a visible style; a box-shadow alone disappears in '
                      'high-contrast mode'))
    return found


def format_failures(report, source='site.css'):
    """Human-readable blocking report suitable for build and theme CLI output."""
    lines = [f'ACCESSIBILITY: {source}', '']
    for index, finding in enumerate(report.errors, 1):
        if isinstance(finding, ContrastFailure):
            lines.append(f'✗ {index}.')
            lines.extend('  ' + line for line in finding.render().splitlines())
        else:
            lines.append(f'✗ {index}. {finding}')
        lines.append('')
    return '\n'.join(lines).rstrip()


def format_review_notes(report, source='site.css'):
    if not report.review_notes:
        return ''
    lines = [f'ACCESSIBILITY VISUAL REVIEW (non-blocking): {source}']
    lines.extend(f'  • {note}' for note in report.review_notes)
    return '\n'.join(lines)
