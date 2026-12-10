"""The sketch overlay draws and idle-picks conics, parabolas and style splines.

``sk.conic``, ``sk.parabola`` and ``sk.style_spline`` are shipped, but the
overlay's paint loop and its idle-pick segments covered only lines,
arcs, circles, ellipses, text, ``_curves`` and slots. A sketch made of
these curves showed nothing in the viewport and could not be clicked.
Each curve now draws as one UV polyline and yields pick segments.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtGui import QPixmap                              # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.part import Material, Part                     # noqa: E402
from kenforma.sketch._conic import parabola_eval             # noqa: E402
from kenforma.units import UnitSystem, degree, mm            # noqa: E402
from kenforma.ui.sketch_overlay import (                     # noqa: E402
    SketchOverlay, _build_projection, _point_segment_dist, _project,
    _shaped_curve_evaluator, _shaped_curve_samples, _uv_px_per_m,
)
import kenforma.ui.sketch_overlay as overlay_mod             # noqa: E402

# Focus 5 mm above the vertex at (50, 0) mm; ends 10 mm either side.
_FOCUS_MM = (50.0, 5.0)
_VERTEX_MM = (50.0, 0.0)

# 1× — 1000 device px per millimetre of sketch UV (1 px / µm). A
# 32-sample conic already exceeds 0.5 px here; 8× is eight times that.
_VIEW_PX_PER_M_1X = 1_000_000.0
_MAX_DEV_PX = 0.5


class _Camera:
    def __init__(self):
        self._pos = np.array((0.06, 0.0, 0.3), dtype=np.float64)
        self.target = np.array((0.06, 0.0, 0.0), dtype=np.float64)
        self.fov = 45.0
        self.distance = 0.3

    def position(self):
        return self._pos


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def overlay(qapp):
    w = SketchOverlay()
    w.resize(400, 300)
    yield w
    w.deleteLater()


def _parabola_end_mm(u_mm):
    focus = tuple(c / 1000.0 for c in _FOCUS_MM)
    vertex = tuple(c / 1000.0 for c in _VERTEX_MM)
    x, y = parabola_eval(focus, vertex, u_mm / 1000.0)
    return x * 1000.0, y * 1000.0


def _part():
    p = Part(units=UnitSystem(length=mm, angle=degree), name='shaped',
             material=Material.aluminum())
    lo = _parabola_end_mm(-10.0)
    hi = _parabola_end_mm(10.0)

    @p.sketch(p.XY_plane, name='shaped')
    def shaped(sk):
        s = sk.point(0 * mm, 0 * mm, name='S')
        e = sk.point(20 * mm, 0 * mm, name='E')
        a = sk.point(10 * mm, 10 * mm, name='A')
        sk.conic(s, e, a, rho=0.5, name='CN1')
        f = sk.point(_FOCUS_MM[0] * mm, _FOCUS_MM[1] * mm, name='F')
        v = sk.point(_VERTEX_MM[0] * mm, _VERTEX_MM[1] * mm, name='V')
        p0 = sk.point(lo[0] * mm, lo[1] * mm, name='P0')
        p1 = sk.point(hi[0] * mm, hi[1] * mm, name='P1')
        sk.parabola(f, v, p0, p1, name='PB1')
        poles = [sk.point(x * mm, y * mm, name=f'Q{i}') for i, (x, y) in
                 enumerate(((90, 0), (100, 10), (110, -10), (120, 0)))]
        sk.style_spline(poles, degree=3, name='SS1')
        return sk
    shaped()
    p.features[0].visible = True
    return p


def _sketch(part):
    return part.features[0].params['sketch']


def _part_px_per_m(overlay, part):
    from kenforma.geometry.sketch_frame import sketch_frame_for_node

    w, h = overlay.width(), overlay.height()
    mvp = _build_projection(overlay._camera, w, h)
    frame = sketch_frame_for_node(part.features[0])
    return _uv_px_per_m(mvp, w, h, frame)


def _curve_named(sketch, name):
    for group in (
        getattr(sketch, '_conics', None) or {},
        getattr(sketch, '_parabolas', None) or {},
        getattr(sketch, '_style_splines', None) or {},
    ):
        if name in group:
            return group[name]
    raise KeyError(name)


def _max_polyline_deviation_m(samples, eval_at, n=800):
    """Max UV-metre distance from ``eval_at`` to the sample polyline."""
    worst = 0.0
    segs = list(zip(samples, samples[1:]))
    if not segs:
        return float('inf')
    for i in range(n + 1):
        t = i / n
        pt = eval_at(t)
        x, y = float(pt[0]), float(pt[1])
        d = min(
            _point_segment_dist(x, y, a[0], a[1], b[0], b[1])
            for a, b in segs)
        if d > worst:
            worst = d
    return worst


def _chains_match(chain, samples):
    return (
        len(chain) == len(samples)
        and all(math.isclose(a[0], b[0], abs_tol=1e-12)
                and math.isclose(a[1], b[1], abs_tol=1e-12)
                for a, b in zip(chain, samples))
    )


def test_every_shaped_curve_yields_its_samples():
    sketch = _sketch(_part())
    rows = {curve.name: samples for curve, samples in
            _shaped_curve_samples(sketch)}
    assert sorted(rows) == ['CN1', 'PB1', 'SS1']
    conic = rows['CN1']
    assert conic[0] == pytest.approx((0.0, 0.0), abs=1e-9)
    assert conic[-1] == pytest.approx((0.020, 0.0), abs=1e-9)
    # rho 0.5 through apex (10, 10) mm peaks at y 5 mm.
    assert 0.0049 < max(y for _x, y in conic) <= 0.005 + 1e-12
    para = rows['PB1']
    assert para[0] == pytest.approx(
        tuple(c / 1000.0 for c in _parabola_end_mm(-10.0)), abs=1e-9)
    assert para[-1] == pytest.approx(
        tuple(c / 1000.0 for c in _parabola_end_mm(10.0)), abs=1e-9)
    spline = rows['SS1']
    assert spline[0] == pytest.approx((0.090, 0.0), abs=1e-9)
    assert spline[-1] == pytest.approx((0.120, 0.0), abs=1e-9)


def test_paint_strokes_each_shaped_curve(overlay):
    part = _part()
    overlay.set_camera(_Camera())
    overlay.load_part(part)
    expected = {curve.name: samples for curve, samples in
                _shaped_curve_samples(_sketch(part), _part_px_per_m(overlay, part))}
    stroked = []
    real = overlay._stroke_uv_polyline

    def record(painter, mvp, w, h, samples, frame):
        stroked.append([(float(u), float(v)) for u, v in samples])
        return real(painter, mvp, w, h, samples, frame)

    overlay._stroke_uv_polyline = record
    pixmap = QPixmap(overlay.size())
    pixmap.fill()
    overlay.render(pixmap)
    for name, samples in expected.items():
        assert any(_chains_match(chain, samples) for chain in stroked), name


def test_idle_pick_segments_trace_each_shaped_curve(overlay):
    part = _part()
    overlay.set_camera(_Camera())
    overlay.load_part(part)
    w, h = overlay.width(), overlay.height()
    mvp = _build_projection(overlay._camera, w, h)
    segs = [s for s in overlay._drawn_sketch_segments(mvp, w, h)
            if s[0] == 'shaped']
    ends = [(s[1], s[2]) for s in segs] + [(s[3], s[4]) for s in segs]
    px_per_m = _part_px_per_m(overlay, part)
    for curve, samples in _shaped_curve_samples(_sketch(part), px_per_m):
        u, v = samples[len(samples) // 2]
        at = _project(np.array((u, v, 0.0)), mvp, w, h)
        assert at is not None, curve.name
        assert any(math.hypot(x - at[0], y - at[1]) < 0.5
                   for x, y in ends), curve.name


@pytest.mark.parametrize('name', ['CN1', 'PB1', 'SS1'])
@pytest.mark.parametrize('view_scale', [1.0, 8.0])
def test_painted_polyline_stays_within_half_px(overlay, name, view_scale):
    """Adaptive tessellation: max chord error <= 0.5 px at 1× and 8×."""
    part = _part()
    sketch = _sketch(part)
    px_per_m = _VIEW_PX_PER_M_1X * float(view_scale)
    expected = {curve.name: samples for curve, samples in
                _shaped_curve_samples(sketch, px_per_m)}
    samples = expected[name]
    stroked = []
    real_stroke = overlay._stroke_uv_polyline
    real_scale = overlay_mod._uv_px_per_m

    def record(painter, mvp, w, h, chain, frame):
        stroked.append([(float(u), float(v)) for u, v in chain])
        return real_stroke(painter, mvp, w, h, chain, frame)

    overlay._stroke_uv_polyline = record
    overlay_mod._uv_px_per_m = lambda *args, **kwargs: px_per_m
    try:
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        pixmap = QPixmap(overlay.size())
        pixmap.fill()
        overlay.render(pixmap)
    finally:
        overlay._stroke_uv_polyline = real_stroke
        overlay_mod._uv_px_per_m = real_scale

    assert any(_chains_match(chain, samples) for chain in stroked), name
    curve = _curve_named(sketch, name)
    eval_at = _shaped_curve_evaluator(curve)
    assert eval_at is not None, name
    worst_m = _max_polyline_deviation_m(samples, eval_at)
    assert worst_m * px_per_m <= _MAX_DEV_PX, (
        f'{name} @ {view_scale:g}x: {worst_m * px_per_m:.3f} px > '
        f'{_MAX_DEV_PX} px ({len(samples)} samples)'
    )


def test_shaped_sample_cache_log_buckets_and_fifo_cap():
    """Orbit/zoom must not mint a cache slot per ``round(px, 1)`` frame."""
    sketch = _sketch(_part())
    cache = overlay_mod._SHAPED_SAMPLE_CACHE
    saved = dict(cache)
    try:
        cache.clear()
        in_bucket = [round(900.0 + i * 0.1, 1) for i in range(50)]
        assert len(set(in_bucket)) == 50
        for scale in in_bucket:
            list(_shaped_curve_samples(sketch, scale))
        n_bucket = len(cache)
        assert n_bucket <= 6, n_bucket
        cache.clear()
        many = [round(100.0 + i * 0.1, 1) for i in range(2000)]
        assert len(set(many)) == 2000
        for scale in many:
            list(_shaped_curve_samples(sketch, scale))
        n_many = len(cache)
        assert n_many <= 512, n_many
    finally:
        cache.clear()
        cache.update(saved)
