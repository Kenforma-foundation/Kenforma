"""Conic/Parabola dialog ghost uses the #4294 adaptive sampler.

The ghost was 48 evenly spaced parameter samples, so a wide parabola
or a mid-rho conic drew visible chords (up to ~4.6 px at a 4096 px
span) that the written curve does not have. It is now built by
``_adaptive_uv_polyline`` at the scale where the box holding the curve
spans 4096 px: chord error <= 0.25 px there, at any curve size.

l39_298 (#4305 UXC FU-4): the sampler accepts a span at 0.9 of the
0.25 px bound, because its three-sample estimate under-reads the true
error (0.2548 px on these cases on main 0473e6f9, 0.2635 px in the
seeded sweep). The pins now hold the 0.25 px bound itself.
"""
from __future__ import annotations

import math

import pytest

from kenforma.sketch._conic import conic_eval, parabola_eval, point_on_parabola
from kenforma.ui.product_conic import conic_preview, parabola_preview
from kenforma.ui.sketch_overlay import _adaptive_uv_polyline, _point_segment_dist

SPAN_PX = 4096.0
TOL_PX = 0.25


def _max_dev(poly, dense):
    return max(
        min(_point_segment_dist(p[0], p[1], a[0], a[1], b[0], b[1])
            for a, b in zip(poly, poly[1:]))
        for p in dense)


def _span(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return math.hypot(max(xs) - min(xs), max(ys) - min(ys))


CONICS = [
    (size, rho, apex)
    for size in (0.002, 0.1, 3.0)
    for rho in (0.1, 0.5, 0.8, 0.99)
    for apex in ((0.5, 1.0), (0.1, 0.4))
]


@pytest.mark.parametrize('size, rho, apex', CONICS)
def test_conic_ghost_chord_error_stays_sub_pixel(size, rho, apex):
    start, end = (0.0, 0.0), (size, 0.0)
    top = (apex[0] * size, apex[1] * size)
    (ghost,) = conic_preview(start, end, top, rho)
    dense = [conic_eval(start, top, end, rho, i / 2000) for i in range(2001)]
    px = SPAN_PX / _span((start, top, end))
    assert _max_dev(ghost, dense) * px <= TOL_PX
    assert ghost[0] == start and ghost[-1] == end
    assert 2 < len(ghost) <= 1024


PARABOLAS = [
    (size, focal, u)
    for size in (0.002, 0.1, 3.0)
    for focal in (0.01, 0.05, 0.5)
    for u in ((-1.0, 1.0), (0.1, 1.0), (-1.0, -0.3))
]


@pytest.mark.parametrize('size, focal, u', PARABOLAS)
def test_parabola_ghost_chord_error_stays_sub_pixel(size, focal, u):
    focus, vertex = (0.0, focal * size), (0.0, 0.0)
    u0, u1 = u[0] * size, u[1] * size
    (ghost,) = parabola_preview(focus, vertex, u0, u1)
    dense = [parabola_eval(focus, vertex, u0 + (u1 - u0) * i / 2000)
             for i in range(2001)]
    px = SPAN_PX / _span((dense[0], dense[-1], vertex))
    assert _max_dev(ghost, dense) * px <= TOL_PX
    assert ghost[0] == pytest.approx(dense[0], abs=1e-12)
    assert ghost[-1] == pytest.approx(dense[-1], abs=1e-12)
    assert all(point_on_parabola(focus, vertex, pt) for pt in ghost)


@pytest.mark.parametrize('k', (0.01, 7.0))
def test_ghost_point_count_does_not_depend_on_size(k):
    (a,) = conic_preview((0.0, 0.0), (0.1, 0.0), (0.05, 0.1), 0.5)
    (b,) = conic_preview((0.0, 0.0), (0.1 * k, 0.0), (0.05 * k, 0.1 * k), 0.5)
    assert len(a) == len(b)
    (c,) = parabola_preview((0.0, 0.005), (0.0, 0.0), -0.1, 0.1)
    (d,) = parabola_preview((0.0, 0.005 * k), (0.0, 0.0), -0.1 * k, 0.1 * k)
    assert len(c) == len(d)


def test_ghost_is_the_shared_sampler_at_the_4096_px_box_scale():
    start, end, top = (0.0, 0.0), (0.1, 0.0), (0.05, 0.1)
    want = _adaptive_uv_polyline(
        lambda t: conic_eval(start, top, end, 0.5, t),
        SPAN_PX / _span((start, top, end)))
    assert conic_preview(start, end, top, 0.5) == (tuple(want),)
    focus, vertex = (0.0, 0.005), (0.0, 0.0)

    def ev(t):
        return parabola_eval(focus, vertex, -0.1 + 0.2 * t)

    want = _adaptive_uv_polyline(ev, SPAN_PX / _span((ev(0.0), ev(1.0), vertex)))
    assert parabola_preview(focus, vertex, -0.1, 0.1) == (tuple(want),)


def test_refused_geometry_still_clears_the_ghost():
    assert conic_preview((0.0, 0.0), (0.0, 0.0), (0.0, 1.0), 0.5) == ()
    assert conic_preview((0.0, 0.0), (1.0, 0.0), (0.5, 0.0), 0.5) == ()
    assert parabola_preview((0.0, 0.0), (0.0, 0.0), -1.0, 1.0) == ()


def _sweep_cases():
    import random
    rng = random.Random(674)
    cases = []
    for _ in range(40):
        rho = rng.choice((0.01, 0.3, 0.6, 0.9, 0.97, 0.995, 0.999))
        cases.append(('conic', rho, rng.uniform(-0.5, 1.5),
                      rng.uniform(0.05, 2.0)))
    for _ in range(20):
        cases.append(('parabola', rng.uniform(0.002, 2.0),
                      rng.uniform(-3.0, 0.0), rng.uniform(0.05, 3.0)))
    # Keep only geometry the dialog accepts (a refused one has no ghost).
    return [c for c in cases if _sweep_ghost(c)]


def _sweep_ghost(case):
    kind, a, b, c = case
    if kind == 'conic':
        return conic_preview((0.0, 0.0), (1.0, 0.0), (b, c), a)
    return parabola_preview((0.0, a), (0.0, 0.0), b, b + c)


@pytest.mark.parametrize('case', _sweep_cases())
def test_seeded_sweep_holds_the_quarter_pixel_bound(case):
    kind, a, b, c = case
    if kind == 'conic':
        start, end, top = (0.0, 0.0), (1.0, 0.0), (b, c)
        (ghost,) = conic_preview(start, end, top, a)
        dense = [conic_eval(start, top, end, a, i / 3000)
                 for i in range(3001)]
        px = SPAN_PX / _span((start, top, end))
    else:
        focus, vertex = (0.0, a), (0.0, 0.0)
        u0, u1 = b, b + c
        (ghost,) = parabola_preview(focus, vertex, u0, u1)
        dense = [parabola_eval(focus, vertex, u0 + (u1 - u0) * i / 3000)
                 for i in range(3001)]
        px = SPAN_PX / _span((dense[0], dense[-1], vertex))
    assert _max_dev(ghost, dense) * px <= TOL_PX
