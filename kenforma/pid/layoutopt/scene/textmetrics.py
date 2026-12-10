# SPDX-License-Identifier: AGPL-3.0-only
"""Glyph ink metrics from the bundled DejaVu Sans (kenforma/sketch/fonts).

The font files are resolved relative to the ``kenforma`` package, never from a
system path. fontTools is imported on first use.
"""

from __future__ import annotations

from pathlib import Path

FONT_DIR = Path(__file__).resolve().parents[3] / 'sketch' / 'fonts'
_FONT_FILES = {'regular': 'DejaVuSans.ttf', 'bold': 'DejaVuSans-Bold.ttf'}

_fonts = {}


def _font_path(bold: bool = False) -> Path:
    """Path of the bundled DejaVu Sans (bold falls back to regular)."""
    for key in (('bold', 'regular') if bold else ('regular',)):
        p = FONT_DIR / _FONT_FILES[key]
        if p.is_file():
            return p
    raise FileNotFoundError(f'DejaVu Sans not found in {FONT_DIR}')


def _load(bold=False):
    key = 'bold' if bold else 'regular'
    if key in _fonts:
        return _fonts[key]
    from fontTools.ttLib import TTFont
    path = _font_path(bold)
    font = TTFont(str(path))
    glyf = font['glyf'] if 'glyf' in font else None
    _fonts[key] = (font.getBestCmap(), font['hmtx'], font['head'].unitsPerEm, glyf)
    return _fonts[key]


def text_width(s, size_pt, bold=False):
    """Advance width of s in typographic points at size_pt."""
    s = s or ''
    cmap, hmtx, units, _glyf = _load(bold)
    acc = 0
    for ch in s:
        name = cmap.get(ord(ch), '.notdef')
        acc += hmtx[name][0]
    return acc / units * float(size_pt)


def text_ink_range(s, size_pt, bold=False):
    """(xmin, xmax) of the glyph ink box relative to a start-anchor origin, in pt.

    xmin may be slightly negative (left side bearing). Empty string -> (0, 0).
    """
    s = s or ''
    if not s:
        return 0.0, 0.0
    cmap, hmtx, units, glyf = _load(bold)
    x = 0.0
    lo = hi = None
    size = float(size_pt)
    for ch in s:
        name = cmap.get(ord(ch), '.notdef')
        ax, lsb = hmtx[name]
        ax_pt = ax / units * size
        if glyf is not None and name in glyf:
            g = glyf[name]
            # composites expose xMin after ensureDecompiled
            try:
                xmin, xmax = g.xMin, g.xMax
            except Exception:
                xmin, xmax = lsb, ax
            a = x + xmin / units * size
            b = x + xmax / units * size
        else:
            a = x + lsb / units * size
            b = x + ax_pt
        lo = a if lo is None else min(lo, a)
        hi = b if hi is None else max(hi, b)
        x += ax_pt
    return (0.0 if lo is None else lo, 0.0 if hi is None else hi)


def ink_box(s, origin_x, size_pt, bold=False, anchor='start'):
    """Page-x (left, right) of the ink, given the SVG text x and text-anchor."""
    lo, hi = text_ink_range(s, size_pt, bold)
    adv = text_width(s, size_pt, bold)
    if anchor == 'middle':
        origin_x = origin_x - adv / 2.0
    elif anchor in {'end', 'right'}:
        origin_x = origin_x - adv
    return origin_x + lo, origin_x + hi


