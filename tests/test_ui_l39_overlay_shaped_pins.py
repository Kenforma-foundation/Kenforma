"""Pins for the shaped-curve sample cache, view scale, pick and pen.

The sketch overlay tessellates conics, parabolas and style splines
at the upper edge of a log2 scale bucket (4 per doubling) and keeps
the polylines in a FIFO capped at 256 entries. These tests pin the
parts the first round left open: the cap is reached and evicts the
oldest key, the 0.25 px chord bound holds for a scale at the bottom
of a bucket, the scale comes from the real camera, idle-pick uses
the painted polyline, and each curve is stroked with its own pen.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtGui import QPixmap                              # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.geometry.sketch_frame import sketch_frame_for_node  # noqa: E402
from kenforma.ui.sketch_overlay import (                     # noqa: E402
    SketchOverlay, _build_projection, _project, _project_float,
    _shaped_curve_evaluator, _shaped_curve_samples, _uv_px_per_m,
)
import kenforma.ui.sketch_overlay as overlay_mod             # noqa: E402

from .test_ui_l39_overlay_shaped_curves import (             # noqa: E402
    _Camera, _curve_named, _max_polyline_deviation_m, _part, _sketch,
)

_CHORD_PX = 0.25
_CACHE_CAP = 256
_NAMES = ('CN1', 'PB1', 'SS1')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def overlay(qapp):
    w = SketchOverlay()
    w.resize(400, 300)
    yield w
    w.deleteLater()


@pytest.fixture
def clean_cache():
    cache = overlay_mod._SHAPED_SAMPLE_CACHE
    saved = dict(cache)
    cache.clear()
    try:
        yield cache
    finally:
        cache.clear()
        cache.update(saved)


def test_fifo_cache_reaches_cap_and_evicts_oldest(clean_cache):
    """3000 scales over 9 decades mint ~360 keys; exactly 256 remain."""
    sketch = _sketch(_part())
    scales = [10.0 ** (2.0 + 9.0 * i / 2999) for i in range(3000)]
    for scale in scales:
        list(_shaped_curve_samples(sketch, scale))
    assert len(clean_cache) == _CACHE_CAP
    buckets = [key[1] for key in clean_cache]
    first = overlay_mod._shaped_bucket_index(scales[0])
    last = overlay_mod._shaped_bucket_index(scales[-1])
    assert last in buckets
    assert first not in buckets


def test_four_buckets_per_doubling(clean_cache):
    """One doubling of scale mints 4 polylines per curve, not 1 or 8."""
    sketch = _sketch(_part())
    for i in range(400):
        list(_shaped_curve_samples(sketch, 1024.0 * 2.0 ** (i / 400)))
    assert len(clean_cache) == 4 * len(_NAMES)


@pytest.mark.parametrize('bucket', [40, 46, 52, 58, 64, 70, 76])
def test_lower_edge_polyline_holds_chord_bound_at_upper_edge(
        clean_cache, bucket):
    """First frame at the bottom of a bucket; reuse at the top stays <= 0.25 px."""
    sketch = _sketch(_part())
    lo = 2.0 ** (bucket / 4) * (1.0 + 1e-9)
    hi = 2.0 ** ((bucket + 1) / 4) * (1.0 - 1e-9)
    first = {c.name: s for c, s in _shaped_curve_samples(sketch, lo)}
    reused = {c.name: s for c, s in _shaped_curve_samples(sketch, hi)}
    for name in _NAMES:
        assert reused[name] is first[name], name
        eval_at = _shaped_curve_evaluator(_curve_named(sketch, name))
        dev_px = _max_polyline_deviation_m(first[name], eval_at, n=1500) * hi
        assert dev_px <= _CHORD_PX + 1e-6, (
            f'{name} bucket {bucket}: {dev_px:.4f} px')


def _frame_mvp(overlay, part, camera):
    overlay.set_camera(camera)
    overlay.load_part(part)
    w, h = overlay.width(), overlay.height()
    mvp = _build_projection(overlay._camera, w, h)
    return mvp, w, h, sketch_frame_for_node(part.features[0])


def test_view_scale_comes_from_the_camera(overlay):
    """px/m matches a projected 10 mm span and halves at twice the distance."""
    part = _part()
    mvp, w, h, frame = _frame_mvp(overlay, part, _Camera())
    near = _uv_px_per_m(mvp, w, h, frame)
    a = _project_float(np.array((0.05, 0.0, 0.0)), mvp, w, h)
    b = _project_float(np.array((0.06, 0.0, 0.0)), mvp, w, h)
    span_px = math.hypot(b[0] - a[0], b[1] - a[1])
    assert near * 0.010 == pytest.approx(span_px, rel=0.01)
    far_cam = _Camera()
    far_cam._pos = np.array((0.06, 0.0, 0.6), dtype=np.float64)
    far_cam.distance = 0.6
    mvp2, w2, h2, frame2 = _frame_mvp(overlay, part, far_cam)
    far = _uv_px_per_m(mvp2, w2, h2, frame2)
    assert far / near == pytest.approx(0.5, rel=0.02)


def _render_recording(overlay, part):
    stroked = []
    real = overlay._stroke_uv_polyline

    def record(painter, mvp, w, h, samples, frame):
        pen = painter.pen()
        if pen.style() == Qt.PenStyle.SolidLine:
            stroked.append((
                [(float(u), float(v)) for u, v in samples],
                pen.color().name(), pen.widthF()))
        return real(painter, mvp, w, h, samples, frame)

    overlay._stroke_uv_polyline = record
    try:
        pixmap = QPixmap(overlay.size())
        pixmap.fill()
        overlay.render(pixmap)
    finally:
        overlay._stroke_uv_polyline = real
    return stroked


def _near_camera():
    cam = _Camera()
    cam._pos = np.array((0.06, 0.0, 0.06), dtype=np.float64)
    cam.distance = 0.06
    return cam


def _is_point_cross(seg):
    """A sketch point's 8 px pick cross arm (horizontal or vertical)."""
    dx, dy = abs(seg[3] - seg[1]), abs(seg[4] - seg[2])
    return (dx, dy) in ((8.0, 0.0), (0.0, 8.0))


def test_idle_pick_segments_are_the_painted_polyline(overlay):
    """Every pick segment is a consecutive pair of a painted chain.

    Zoomed 5x in so the view scale (~12000 px/m) sits several buckets
    away from the 2000 px/m fallback: a path that drops the scale
    tessellates differently from the other.
    """
    part = _part()
    mvp, w, h, frame = _frame_mvp(overlay, part, _near_camera())
    assert _uv_px_per_m(mvp, w, h, frame) > 8000.0
    chains = [c for c, _col, _wid in _render_recording(overlay, part)]
    expected = []
    for chain in chains:
        pts = [_project(np.array((u, v, 0.0)), mvp, w, h) for u, v in chain]
        expected += [(p, q) for p, q in zip(pts, pts[1:]) if p and q]
    segs = [s for s in overlay._drawn_sketch_segments(mvp, w, h)
            if s[0] == 'shaped']
    # Curve strokes come first, in paint order; point crosses follow.
    curve_segs, rest = segs[:len(expected)], segs[len(expected):]
    for seg, (p, q) in zip(curve_segs, expected):
        assert math.hypot(seg[1] - p[0], seg[2] - p[1]) < 0.5
        assert math.hypot(seg[3] - q[0], seg[4] - q[1]) < 0.5
    assert len(curve_segs) == len(expected)
    assert rest and all(_is_point_cross(seg) for seg in rest)


def test_each_shaped_curve_strokes_with_its_entity_pen(overlay):
    """A selected conic paints in the selected pen; the others do not."""
    part = _part()
    sketch = _sketch(part)
    _frame_mvp(overlay, part, _Camera())
    overlay._selected_names = {'CN1'}
    rows = _render_recording(overlay, part)
    pen_for = overlay._entity_pen_cache(sketch, suppressed=False)
    by_name = {}
    for curve, samples in _shaped_curve_samples(
            sketch, _uv_px_per_m(*_frame_mvp(overlay, part, _Camera()))):
        for chain, colour, width in rows:
            if chain == [(float(u), float(v)) for u, v in samples]:
                by_name[curve.name] = (colour, width)
    assert sorted(by_name) == sorted(_NAMES)
    for name in _NAMES:
        pen = pen_for(_curve_named(sketch, name))
        assert by_name[name] == (pen.color().name(), pen.widthF()), name
    assert by_name['CN1'] != by_name['PB1']
    assert by_name['CN1'][1] > by_name['PB1'][1]
