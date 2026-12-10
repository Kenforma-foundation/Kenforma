# SPDX-License-Identifier: AGPL-3.0-only
"""Text measurement from the bundled DejaVu Sans fonts (fontTools).

Widths are advance widths, which bound the glyph ink on the left and right
for the characters a P&ID uses. Heights follow the cap/descender split the
layout checks use for an ink box: 0.72 of the size above the baseline and
0.16 below (0.24 when the text has descenders).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

CAP = 0.72
DESC = 0.16
DESC_LOW = 0.24
_LOW = frozenset('gjpqy,;()[]{}|/_')

FONT_DIR = Path(__file__).resolve().parent.parent.parent / 'sketch' / 'fonts'


@lru_cache(maxsize=2)
def _advances(bold: bool) -> tuple[dict[int, float], float]:
    from kenforma.pid.deps import require_fonttools

    TTFont = require_fonttools()
    name = 'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'
    font = TTFont(str(FONT_DIR / name))
    upm = float(font['head'].unitsPerEm)
    cmap = font.getBestCmap()
    hmtx = font['hmtx']
    table = {code: hmtx[glyph][0] / upm for code, glyph in cmap.items() if code < 0x3000}
    fallback = hmtx[cmap[ord('M')]][0] / upm
    font.close()
    return table, fallback


def text_width(text: str, size: float, bold: bool = False) -> float:
    """Advance width of ``text`` at ``size`` pt."""
    table, fallback = _advances(bold)
    return sum(table.get(ord(ch), fallback) for ch in text) * size


def text_box(
    text: str, x: float, y: float, size: float, anchor: str = 'start', bold: bool = False,
) -> tuple[float, float, float, float]:
    """Ink-style box ``(x0, y0, x1, y1)`` of one line of text with its baseline at ``y``."""
    width = text_width(text, size, bold)
    if anchor == 'middle':
        x0 = x - width / 2.0
    elif anchor == 'end':
        x0 = x - width
    else:
        x0 = x
    desc = DESC_LOW if any(ch in _LOW for ch in text) else DESC
    return (x0, y - CAP * size, x0 + width, y + desc * size)
