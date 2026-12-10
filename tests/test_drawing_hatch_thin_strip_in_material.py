"""Thin-section solid fill stays inside the material (#4235 Drawings FU1).

``generate_hatch_segments`` fills a corridor too thin for two hatch
lines with a quad built from the probe edge's thickness. On a stepped
bar the quad overhangs the thinner arms, so some fill strokes land in
air, and the ``_in_material`` filter drops them. No pin covered that
filter: dropping it left every hatch test green (#4235 Drawings review,
mutant "Drop the `_in_material` filter on thin-strip fill strokes:
survives"). These pins check the output against an independent
point-in-polygon test, not against ``_in_material`` itself.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.view._hatching import generate_hatch_segments

# A 60 mm bar: 0.4 mm arms either side of a 1.2 mm middle (x 20..40).
# The middle's thin-fill quad is built 1.2 mm tall over the whole
# straight bottom run, so it overhangs both 0.4 mm arms.
STEPPED_BAR = [
    (0.0, 0.0), (60.0, 0.0), (60.0, 0.4), (40.0, 0.4),
    (40.0, 1.2), (20.0, 1.2), (20.0, 0.4), (0.0, 0.4),
]


def _inside(poly, point) -> bool:
    """Even-odd ray cast; independent of the product's helpers."""
    x, y = point
    hit = False
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i], poly[i - 1]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def _mid(seg):
    (x0, y0), (x1, y1) = seg
    return (0.5 * (x0 + x1), 0.5 * (y0 + y1))


@pytest.mark.parametrize('spacing', [2.0, 2.5, 3.0])
@pytest.mark.parametrize('angle', [45.0, 30.0])
def test_no_thin_fill_stroke_lands_outside_a_stepped_bar(angle, spacing):
    segs = generate_hatch_segments(STEPPED_BAR, angle_deg=angle,
                                   spacing_mm=spacing)
    outside = [s for s in segs if not _inside(STEPPED_BAR, _mid(s))]
    assert outside == [], f'{len(outside)} of {len(segs)} strokes in air'


@pytest.mark.parametrize('spacing', [2.0, 2.5, 3.0])
def test_no_stroke_rises_above_a_thin_arm(spacing):
    """Literal form of the same rule: nothing left of x = 20 mm or right
    of x = 40 mm sits above the 0.4 mm arm top."""
    segs = generate_hatch_segments(STEPPED_BAR, spacing_mm=spacing)
    for seg in segs:
        mx, my = _mid(seg)
        if mx < 20.0 or mx > 40.0:
            assert my <= 0.4 + 1e-9, (seg, my)


def test_thin_arms_are_still_filled():
    """Guard: the filter must not drop the arms' own fill."""
    segs = generate_hatch_segments(STEPPED_BAR)
    mids = [_mid(s) for s in segs]
    left = [m for m in mids if m[0] < 20.0]
    right = [m for m in mids if m[0] > 40.0]
    assert len(left) >= 20, len(left)
    assert len(right) >= 20, len(right)
