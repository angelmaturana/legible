#!/usr/bin/env python3
"""legible: one brand colour worn by an edition of a look (`design.py look <name> --brand "#RRGGBB"`).

Standard library only. An edition is a set of tokens with roles: the neutrals, the accent of links and buttons, the
deep ground and the pop ground. The brand colour takes those roles where it can be read there; where it cannot, it
keeps its hue and changes its lightness just enough. The contrast maths live in accessibility.py, and the result goes
through the same audit as any other edition before anything is written.
"""
import colorsys
import re

import accessibility

HEX = re.compile(r'#[0-9A-Fa-f]{6}')
GROUNDS = ('--bg', '--bg-header', '--bg-alt', '--surface-2')
TEXTS = ('--text', '--text-soft', '--text-muted')
NEUTRALS = (*TEXTS, *GROUNDS, '--line', '--nav-line', '--edge', '--glow-1', '--glow-2', '--paper',
            '--glaze', '--glaze-in', '--glaze-lit', '--grid')
INK = '#101010'
# A little over what WCAG asks (4.5 for text, 3 for edges), so that rounding never lands below it.
TEXT, EDGE, DEEP = 4.6, 3.1, 6.5
LIGHT, WHITISH = .4, .85     # relative luminance: too light for links on white; too light to be a colour on white


def _hls(colour):
    return colorsys.rgb_to_hls(*(int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)))


def _hex(hue, lightness, saturation):
    rgb = colorsys.hls_to_rgb(hue, min(1, max(0, lightness)), min(1, saturation))
    return '#' + ''.join(f'{round(channel * 255):02X}' for channel in rgb)


def _reads(colour, others, ratio):
    return all(accessibility.contrast_ratio(colour, other) >= ratio for other in others)


def is_light(colour, limit=LIGHT):
    return accessibility.relative_luminance(colour) > limit


def _until(colour, others, ratio, darker):
    """`colour` with its hue, darker or lighter step by step until it reads on (or under) every one of `others`."""
    hue, lightness, saturation = _hls(colour)
    if _reads(colour, others, ratio):
        return colour
    for step in range(1, 101):
        moved = lightness * (1 - step / 100) if darker else lightness + (1 - lightness) * step / 100
        candidate = _hex(hue, moved, saturation)
        if _reads(candidate, others, ratio):
            return candidate
    return '#000000' if darker else '#FFFFFF'


def _under(overlay, ground):
    """The solid colour that a translucent overlay makes on a ground."""
    return accessibility._hex(accessibility.composite(accessibility.parse_color(overlay),
                                                      accessibility.parse_color(ground)))


def _same_family(one, other):
    gap = abs(_hls(one)[0] - _hls(other)[0])
    return min(gap, 1 - gap) < .1


def wear(tokens, brand, main_pop=False):
    """The tokens of an edition ({name: value}) wearing `brand` (#RRGGBB). Fonts, sizes and the scheme do not change.

    `main_pop`: the look uses the pop as the ground of its hero, not as a touch of another colour."""
    new, dark = dict(tokens), tokens['color-scheme'] == 'dark'
    hue, _, saturation = _hls(brand)
    vivid = saturation > .15

    def tinted(colour):
        _, lightness, own = _hls(colour)
        return _hex(hue, lightness, own * (.9 if vivid else .2))

    for name in NEUTRALS:
        if HEX.fullmatch(tokens.get(name, '')):
            new[name] = tinted(tokens[name])
    grounds = [new[name] for name in GROUNDS]
    for name in TEXTS:
        new[name] = _until(new[name], grounds, TEXT, darker=not dark)
    new['--edge'] = _until(new['--edge'], grounds, EDGE, darker=not dark)

    # Links and buttons. A light brand cannot be read as a link on white, and darkened it is another colour (yellow
    # turns olive): the links go almost black and the brand is kept, exact, for the pop ground.
    link = _hex(hue, .13, .06) if is_light(brand) and not dark else brand
    grounds += [new['--paper'], _under(tokens['--overlay-1'], new['--bg']),
                _under(tokens['--overlay-2'], new['--bg-header'])]
    accent = new['--accent'] = _until(link, grounds, TEXT, darker=not dark)
    white = _reads('#FFFFFF', [accent], TEXT)
    new['--accent-text'] = '#FFFFFF' if white else INK
    link_hue, lightness, own = _hls(accent)
    new['--accent-hi'] = _hex(link_hue, lightness * .82 if white else lightness + (1 - lightness) * .25, own)

    # The pop ground. The exact brand when dark text reads on it, or when the pop is the main ground of the page.
    # Otherwise a pop of the accent's family takes the brand's hue, and one of another family (the yellow plate on a
    # blue wall) stays: it is there to stand out.
    if is_light(tokens['--on-pop']) or (main_pop and not _reads(INK, [brand], TEXT)):
        new['--pop'], new['--on-pop'] = accent, new['--accent-text']
    elif _reads(INK, [brand], TEXT):
        new['--pop'], new['--on-pop'] = brand, INK
    elif vivid and _same_family(tokens['--pop'], tokens['--accent']):
        new['--on-pop'] = tinted(tokens['--on-pop'])
        _, lightness, own = _hls(tokens['--pop'])
        pop = _hex(hue, lightness, min(own, saturation, .75))     # maroon does not turn pink, nor green neon
        new['--pop'] = _until(pop, [new['--on-pop']], TEXT, darker=False)

    # The deep ground: the brand, dark enough for its text, and for the pop where the edition sets one on the other.
    if is_light(tokens['--on-deep']):
        deep = _until(link, [tokens['--on-deep']], DEEP, darker=True)
        if not main_pop and _reads(tokens['--pop'], [tokens['--deep']], TEXT):
            deep = _until(deep, [new['--pop']], TEXT, darker=True)
        new['--deep'] = deep
    else:
        new['--deep'], new['--on-deep'] = tinted(tokens['--deep']), tinted(tokens['--on-deep'])
    return new
