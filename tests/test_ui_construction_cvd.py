"""Construction ink clears the CVD floors (UXC ruling 2026-11-23, #4311 FU-1).

Under protanopia the Offset ghost ('active' = sketch_under_defined @200) and
the old construction mauve collapsed to the same pale blue (CIEDE2000 5.06 on
Palette A, 2.77 on Palette B). Construction is retinted, not 'active', and
drawn opaque (@255) so the painted stroke and the 0.7-cap cue both clear
3:1. Floors: CIEDE2000 >= 15 in normal vision and >= 10 under Machado,
Oliveira & Fernandes 2009 protanopia / deuteranopia / tritanopia at
severity 1.0, and WCAG >= 3:1 on the viewport backgrounds. No Qt widgets.
"""

from __future__ import annotations

import math

import pytest

from kenforma.ui.sketch_overlay import _role_leg_alpha, sketch_rgba_for_theme
from kenforma.ui.sketch_trim_preview import GROW_STROKE_RGBA
from kenforma.ui.theme import (
    INACTIVE_SKETCH_ALPHA,
    PALETTE_A,
    PALETTE_B,
    composite_hex,
    contrast_ratio,
    tinted_plane_hex,
)

PALETTES = [PALETTE_A, PALETTE_B]
IDS = ['A', 'B']

CONSTRUCTION_RETINT = {'A': '#AE8B47', 'B': '#D74BF2'}
CUE_ALPHA = 176
CUE_CAP = 178
STROKE_ALPHA = 255
FLOOR_NORMAL = 15.0
FLOOR_CVD = 10.0
VISIONS = ('normal', 'protanopia', 'deuteranopia', 'tritanopia')


def _rgb(hex_):
    h = hex_.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb):
    return '#%02X%02X%02X' % tuple(int(round(c)) for c in rgb[:3])


def _lin(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _lab(hex_):
    r, g, b = (_lin(c) for c in _rgb(hex_))
    x = r * 0.4124564 + g * 0.3575761 + b * 0.1804375
    y = r * 0.2126729 + g * 0.7151522 + b * 0.0721750
    z = r * 0.0193339 + g * 0.1191920 + b * 0.9503041

    def f(t):
        if t > (6 / 29) ** 3:
            return t ** (1 / 3)
        return (1 / 3) * ((29 / 6) ** 2) * t + 4 / 29

    fx, fy, fz = f(x / 0.95047), f(y / 1.0), f(z / 1.08883)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def ciede2000(hex1, hex2):
    """Sharma, Wu & Dalal 2005."""
    L1, a1, b1 = _lab(hex1)
    L2, a2, b2 = _lab(hex2)
    cbar = (math.hypot(a1, b1) + math.hypot(a2, b2)) / 2.0
    g = 0.5 * (1 - math.sqrt(cbar ** 7 / (cbar ** 7 + 25 ** 7)))
    ap1, ap2 = (1 + g) * a1, (1 + g) * a2
    cp1, cp2 = math.hypot(ap1, b1), math.hypot(ap2, b2)
    h1 = 0.0 if cp1 == 0 else math.degrees(math.atan2(b1, ap1)) % 360
    h2 = 0.0 if cp2 == 0 else math.degrees(math.atan2(b2, ap2)) % 360
    dl, dc = L2 - L1, cp2 - cp1
    if cp1 * cp2 == 0:
        dh = 0.0
    else:
        d = h2 - h1
        if d > 180:
            d -= 360
        elif d < -180:
            d += 360
        dh = 2 * math.sqrt(cp1 * cp2) * math.sin(math.radians(d) / 2)
    lp, cp = (L1 + L2) / 2, (cp1 + cp2) / 2
    if cp1 * cp2 == 0:
        hp = h1 + h2
    elif abs(h1 - h2) <= 180:
        hp = (h1 + h2) / 2
    elif h1 + h2 < 360:
        hp = (h1 + h2 + 360) / 2
    else:
        hp = (h1 + h2 - 360) / 2
    t = (1 - 0.17 * math.cos(math.radians(hp - 30))
         + 0.24 * math.cos(math.radians(2 * hp))
         + 0.32 * math.cos(math.radians(3 * hp + 6))
         - 0.20 * math.cos(math.radians(4 * hp - 63)))
    dth = 30 * math.exp(-(((hp - 275) / 25) ** 2))
    rc = 2 * math.sqrt(cp ** 7 / (cp ** 7 + 25 ** 7))
    sl = 1 + (0.015 * (lp - 50) ** 2) / math.sqrt(20 + (lp - 50) ** 2)
    sc = 1 + 0.045 * cp
    sh = 1 + 0.015 * cp * t
    rt = -math.sin(math.radians(2 * dth)) * rc
    dl, dc, dh = dl / sl, dc / sc, dh / sh
    return math.sqrt(dl ** 2 + dc ** 2 + dh ** 2 + rt * dc * dh)


# Machado, Oliveira & Fernandes 2009, severity 1.0, linear sRGB
# (tritanopia from the authors' Table 1 tritanomaly endpoint).
_MACHADO = {
    'protanopia': ((0.152286, 1.052583, -0.204868),
                   (0.114503, 0.786281, 0.099216),
                   (-0.003882, -0.048116, 1.051998)),
    'deuteranopia': ((0.367322, 0.860646, -0.227968),
                     (0.280085, 0.672501, 0.047413),
                     (-0.011820, 0.042940, 0.968881)),
    'tritanopia': ((1.255528, -0.076749, -0.178779),
                   (-0.078411, 0.930809, 0.147602),
                   (0.004733, 0.691367, 0.303900)),
}


def simulate(hex_, kind):
    if kind == 'normal':
        return hex_
    lin = [_lin(c) for c in _rgb(hex_)]
    out = []
    for row in _MACHADO[kind]:
        v = max(0.0, min(1.0, sum(m * c for m, c in zip(row, lin))))
        if v <= 0.0031308:
            out.append(round(12.92 * v * 255))
        else:
            out.append(round((1.055 * v ** (1 / 2.4) - 0.055) * 255))
    return _hex(out)


def de_vision(hex1, hex2, kind):
    return ciede2000(simulate(hex1, kind), simulate(hex2, kind))


def _floor(kind):
    return FLOOR_NORMAL if kind == 'normal' else FLOOR_CVD


def _plane(palette):
    return tinted_plane_hex(palette, palette.hex('gradient_bottom'))


def _construction_inks(palette):
    """Construction as painted (opaque @255) and as the theme hex."""
    table = sketch_rgba_for_theme(palette)
    rgba = table['construction']
    assert rgba[3] == STROKE_ALPHA
    opaque = _hex(rgba)
    return {'stroke': composite_hex(opaque, _plane(palette), rgba[3]),
            'opaque': opaque}


def _neighbours(palette):
    """Every ink that sits next to a construction line, from the live code."""
    table = sketch_rgba_for_theme(palette)
    plane = _plane(palette)

    def painted(key):
        rgba = table[key]
        return composite_hex(_hex(rgba), plane, rgba[3])

    return {
        'sage_driven': palette.hex('dimension_driven'),
        'offset_active@200': painted('active'),
        'under_defined_opaque': palette.hex('sketch_under_defined'),
        'fully_defined': palette.hex('sketch_fully_defined'),
        'well_constrained@220': painted('well_constrained'),
        'error_opaque': palette.hex('error'),
        'error_stroke@220': painted('overconstrained'),
        'trim_grow': _hex(GROW_STROKE_RGBA),
        'selection': palette.hex('selection'),
        'hover': palette.hex('hover'),
        'driving': palette.hex('dimension_driving'),
        'inactive@140': composite_hex(
            palette.hex('sketch_under_defined'), plane, INACTIVE_SKETCH_ALPHA),
        'inference': _hex(table['inference']),
        'dangling_peach': _hex(table['dangling']),
        'axis_x': _hex(table['axis_x']),
        'accent': palette.hex('accent'),
        'edges': palette.hex('edges'),
    }


@pytest.mark.parametrize('palette,key', list(zip(PALETTES, IDS)), ids=IDS)
def test_construction_is_the_cvd_retint_hex(palette, key):
    assert palette.construction == CONSTRUCTION_RETINT[key]
    table = sketch_rgba_for_theme(palette)
    assert table['construction'] == palette.rgba8('construction', STROKE_ALPHA)
    for corridor in ('mate_corridor', 'mate_corridor_active',
                     'mate_corridor_gap'):
        assert table[corridor][:3] == palette.rgb8('construction')
    # The Offset ghost keeps the under-defined teal; 'active' is not retinted.
    assert table['active'] == palette.rgba8('sketch_under_defined', 200)
    top, bottom = palette.hex('gradient_top'), palette.hex('gradient_bottom')
    assert _role_leg_alpha(
        palette.hex('construction'), STROKE_ALPHA, (top, bottom)) == CUE_ALPHA
    assert round(STROKE_ALPHA * 0.7) == CUE_CAP


@pytest.mark.parametrize('palette', PALETTES, ids=IDS)
@pytest.mark.parametrize('kind', VISIONS)
def test_construction_clears_the_cvd_floor_against_every_neighbour(
        palette, kind):
    inks = _construction_inks(palette)
    floor = _floor(kind)
    failures = []
    for name, other in _neighbours(palette).items():
        d = min(de_vision(inks['stroke'], other, kind),
                de_vision(inks['opaque'], other, kind))
        if d < floor:
            failures.append(f'{palette.name} {kind} construction vs {name}: '
                            f'dE {d:.2f} < {floor}')
    assert not failures, '\n'.join(failures)


@pytest.mark.parametrize('palette', PALETTES, ids=IDS)
@pytest.mark.parametrize('kind', ('protanopia', 'deuteranopia'))
def test_offset_ghost_and_construction_stay_apart_under_red_green_cvd(
        palette, kind):
    """The pair FU-1 fixes: old 5.06 / 2.77 under protanopia."""
    inks = _construction_inks(palette)
    offset = _neighbours(palette)['offset_active@200']
    d_stroke = de_vision(inks['stroke'], offset, kind)
    d_opaque = de_vision(inks['opaque'], offset, kind)
    assert min(d_stroke, d_opaque) >= FLOOR_CVD, (kind, d_stroke, d_opaque)


@pytest.mark.parametrize('palette', PALETTES, ids=IDS)
def test_construction_is_3_to_1_on_every_viewport_background(palette):
    inks = _construction_inks(palette)
    bottom = palette.hex('gradient_bottom')
    top = palette.hex('gradient_top')
    plane_bottom = tinted_plane_hex(palette, bottom)
    plane_top = tinted_plane_hex(palette, top)
    cue_top = composite_hex(inks['opaque'], top, CUE_ALPHA)
    cue_bottom = composite_hex(inks['opaque'], bottom, CUE_ALPHA)
    cue_plane = composite_hex(inks['opaque'], plane_bottom, CUE_ALPHA)
    checks = {
        'opaque/gradient_bottom': (inks['opaque'], bottom),
        'opaque/gradient_top': (inks['opaque'], top),
        'opaque/plane_over_bottom': (inks['opaque'], plane_bottom),
        'opaque/plane_over_top': (inks['opaque'], plane_top),
        'stroke/plane_over_bottom': (inks['stroke'], plane_bottom),
        'cue@176/gradient_top': (cue_top, top),
        'cue@176/gradient_bottom': (cue_bottom, bottom),
        'cue@176/plane_over_bottom': (cue_plane, plane_bottom),
        'cue@178/gradient_top': (
            composite_hex(inks['opaque'], top, CUE_CAP), top),
        'cue@178/gradient_bottom': (
            composite_hex(inks['opaque'], bottom, CUE_CAP), bottom),
        'cue@178/plane_over_bottom': (
            composite_hex(inks['opaque'], plane_bottom, CUE_CAP),
            plane_bottom),
    }
    failures = [f'{palette.name} {name}: {contrast_ratio(fg, bg):.2f}'
                for name, (fg, bg) in checks.items()
                if contrast_ratio(fg, bg) < 3.0]
    assert not failures, '\n'.join(failures)


def test_dE_helper_matches_the_ruling_figures():
    """Guards the colour maths: ruling r685 Offset-vs-construction numbers."""
    old_a = composite_hex('#E0A0D0', _plane(PALETTE_A), 220)
    offset_a = _neighbours(PALETTE_A)['offset_active@200']
    assert de_vision(old_a, offset_a, 'protanopia') == pytest.approx(
        5.06, abs=0.01)
    new_a = composite_hex('#C44574', _plane(PALETTE_A), 220)
    assert de_vision(new_a, offset_a, 'protanopia') == pytest.approx(
        29.06, abs=0.01)
    old_b = composite_hex('#F0A6DC', _plane(PALETTE_B), 220)
    offset_b = _neighbours(PALETTE_B)['offset_active@200']
    assert de_vision(old_b, offset_b, 'protanopia') == pytest.approx(
        2.77, abs=0.01)
