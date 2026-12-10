"""Dashed curves stay dashed all the way round (#4334 UXC FU-1).

Sketch overlay painters stroked tessellated curves one chord at a time
with ``drawLine``, and Qt restarts the dash pattern on every
``drawLine``. A curve's chords are shorter than one dash, so a dashed
circle painted solid: ghost curves (Sketch Pattern, Offset, Face Curves,
Silhouette) read as real geometry, and construction (DashDot) and
conflict (dash) circles, arcs, ellipses and splines lost their cue, as
did the draft circle and the kept fillet chain. ``_stroke_spots``
strokes one ``drawPolyline`` per unbroken run, so the dash phase runs
round the curve.

The pin paints a real 90-chord circle of radius 30 px into a QImage
through each painter's own pen, in both palettes at 96 and 144 DPI, and
counts the gaps on a ring scan. A per-chord stroke paints 0 or 1 there.
"""

from __future__ import annotations

import math

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QColor, QImage, QPainter, QPen  # noqa: E402

from kenforma.ui import sketch_draw  # noqa: E402
from kenforma.ui import sketch_overlay as so  # noqa: E402
from kenforma.ui.theme import PALETTE_A, PALETTE_B  # noqa: E402

SIZE = 100
CENTRE = (50.0, 50.0)
RADIUS_PX = 30.0
CHORDS = 90                 # 2.1 px chords: shorter than any dash
MIN_GAPS = 8
BACKGROUND = QColor(17, 17, 27)


def _circle(radius=RADIUS_PX, chords=CHORDS):
    cx, cy = CENTRE
    return (tuple(
        (cx + radius * math.cos(2.0 * math.pi * i / chords),
         cy + radius * math.sin(2.0 * math.pi * i / chords))
        for i in range(chords + 1)),)


def _line():
    return (((10.0, 90.0), (90.0, 90.0)),)


def _ring_gaps(image, dpr=1.0, radius=RADIUS_PX, band=1.5) -> int:
    """Runs of background along a 360-sample ring around the centre.

    At each degree the sample is the strongest ink contrast within
    ``band`` px of the ring. A sample under half the ring's peak is a
    gap: antialiasing and the pen's square caps leave about 1.5 px of
    background between 1.5 px dashes, rarely an exact fill pixel.
    """
    cx, cy = CENTRE[0] * dpr, CENTRE[1] * dpr
    radius, band = radius * dpr, band * dpr
    contrast = []
    for step in range(360):
        a = math.radians(step)
        best = 0
        for k in range(-3, 4):
            r = radius + band * k / 3.0
            x = int(round(cx + r * math.cos(a)))
            y = int(round(cy + r * math.sin(a)))
            ink = QColor(image.pixel(x, y))
            best = max(best,
                       abs(ink.red() - BACKGROUND.red()),
                       abs(ink.green() - BACKGROUND.green()),
                       abs(ink.blue() - BACKGROUND.blue()))
        contrast.append(best)
    peak = max(contrast)
    assert peak > 60, 'nothing was painted on the ring'
    clear = [value < peak / 2 for value in contrast]
    if not any(clear):
        return 0
    start = clear.index(False)
    runs, inside = 0, False
    for i in range(360):
        here = clear[(start + i) % 360]
        if here and not inside:
            runs += 1
        inside = here
    return runs


def _paint(overlay, draw, dpr=1.0) -> QImage:
    side = int(round(SIZE * dpr))
    image = QImage(side, side, QImage.Format.Format_ARGB32)
    image.setDevicePixelRatio(dpr)
    image.fill(BACKGROUND)
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw(painter, None, SIZE, SIZE)
    finally:
        painter.end()
    return image


@pytest.fixture
def overlay(qapp, monkeypatch):
    # _project returns whole pixels, as the real one does.
    monkeypatch.setattr(
        so, '_project', lambda world, *_a: (int(world[0]), int(world[1])))
    monkeypatch.setattr(
        sketch_draw, 'world_from_uv', lambda _f, u, v: (u, v, 0.0))
    widget = so.SketchOverlay()
    widget._active_frame = object()
    yield widget
    widget.deleteLater()


def _palette(monkeypatch, palette):
    table = dict(so._SKETCH_RGBA)
    table.update(so.sketch_rgba_for_theme(palette))
    monkeypatch.setattr(so, '_SKETCH_RGBA', table)


def _entity_draw(overlay, role, **style):
    """Stroke the circle the way committed arcs, ellipses and splines go."""
    from kenforma.ui.sketch_entity_feedback import (
        CONSTRUCTION_STROKE_WIDTH, NORMAL_STROKE_WIDTH)
    width = (CONSTRUCTION_STROKE_WIDTH if role == 'construction'
             else NORMAL_STROKE_WIDTH)
    pen = overlay._style_pen(role, width, **style)

    def draw(painter, mvp, w, h):
        painter.setPen(pen)
        overlay._stroke_uv_polyline(
            painter, mvp, w, h, _circle()[0], overlay._active_frame)
    return draw


def _draft_circle(overlay):
    from types import SimpleNamespace
    draft = SimpleNamespace(
        kind='circle', radius=RADIUS_PX, start=CENTRE,
        end=(CENTRE[0] + RADIUS_PX, CENTRE[1]))

    def draw(painter, mvp, w, h):
        overlay._draw_draft(painter, mvp, w, h, draft=draft)
    return draw


SLOTS = ['linked', 'linked-emphasis', 'linked-dim', 'offset',
         'construction', 'conflict', 'draft-circle', 'corner-kept']


def _slot_draw(overlay, slot):
    circle = _circle()
    if slot == 'offset':
        overlay.set_offset_preview(circle)
        return overlay._draw_offset_preview
    if slot == 'linked-dim':
        overlay.set_linked_preview((), circle)
        return overlay._draw_linked_preview
    if slot.startswith('linked'):
        overlay.set_linked_preview(
            circle, emphasized=(slot == 'linked-emphasis'))
        return overlay._draw_linked_preview
    if slot == 'construction':
        return _entity_draw(overlay, 'construction', dashed=True)
    if slot == 'conflict':
        return _entity_draw(overlay, 'conflict', pattern='dash')
    if slot == 'draft-circle':
        return _draft_circle(overlay)
    overlay.set_corner_preview(circle)
    return overlay._draw_corner_preview


@pytest.mark.parametrize('dpr', [1.0, 1.5], ids=['dpi96', 'dpi144'])
@pytest.mark.parametrize('palette', [PALETTE_A, PALETTE_B], ids=['A', 'B'])
@pytest.mark.parametrize('slot', SLOTS)
def test_a_dashed_circle_is_dashed_all_the_way_round(
        overlay, monkeypatch, palette, slot, dpr):
    _palette(monkeypatch, palette)
    image = _paint(overlay, _slot_draw(overlay, slot), dpr)
    assert _ring_gaps(image, dpr) >= MIN_GAPS


def test_the_ring_scan_sees_a_solid_circle_as_solid(overlay):
    image = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32)
    image.fill(BACKGROUND)
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(so.QPen(so.sketch_color('driven'), 1.5,
                               Qt.PenStyle.SolidLine))
        painter.drawEllipse(
            int(CENTRE[0] - RADIUS_PX), int(CENTRE[1] - RADIUS_PX),
            int(2 * RADIUS_PX), int(2 * RADIUS_PX))
    finally:
        painter.end()
    assert _ring_gaps(image) == 0


class _Rec:
    def __init__(self):
        self.calls = []

    def setPen(self, pen):
        self._pen = QPen(pen)
        self.calls.append(('pen', pen.style(), pen.widthF()))

    def setBrush(self, *_a):
        pass

    def drawPolyline(self, poly):
        self.calls.append(('poly', [(p.x(), p.y()) for p in poly]))

    def drawLine(self, *a):
        self.calls.append(('line', a))

    def pen(self):
        return getattr(self, '_pen', None) or QPen()

    def fillRect(self, rect, _brush):
        self.calls.append(('rect', (rect.x(), rect.y(), rect.width(),
                                    rect.height())))


def test_the_points_and_the_straight_dash_are_unchanged(overlay):
    """Same vertices, same pen: one stroke per chain."""
    rec = _Rec()
    overlay.set_offset_preview(_line())
    overlay._draw_offset_preview(rec, None, SIZE, SIZE)
    assert rec.calls == [
        ('pen', Qt.PenStyle.DashLine, 1.5),
        ('poly', [(10.0, 90.0), (90.0, 90.0)]),
    ]


def test_off_screen_points_still_join_and_a_lone_point_draws_nothing(
        overlay, monkeypatch):
    """Main skips a point that does not project and joins across it;
    a chain with one visible point draws nothing. Both stay."""
    monkeypatch.setattr(
        so, '_project',
        lambda world, *_a: (None if world[0] < 0
                            else (int(world[0]), int(world[1]))))
    rec = _Rec()
    overlay.set_offset_preview((
        ((10.0, 10.0), (-5.0, 10.0), (30.0, 10.0)),
        ((-1.0, 0.0), (40.0, 40.0)),
    ))
    overlay._draw_offset_preview(rec, None, SIZE, SIZE)
    assert rec.calls == [
        ('pen', Qt.PenStyle.DashLine, 1.5),
        ('poly', [(10.0, 10.0), (30.0, 10.0)]),
    ]


def test_a_spot_that_does_not_project_splits_the_run():
    """The old ``if a and b`` loops skipped a chord at a missing spot;
    the helper ends the run there, and a lone spot draws nothing."""
    rec = _Rec()
    so._stroke_spots(rec, [(1, 1), (2, 2), None, (3, 3), (4, 4), None,
                           (5, 5)])
    assert rec.calls == [
        ('poly', [(1.0, 1.0), (2.0, 2.0)]),
        ('poly', [(3.0, 3.0), (4.0, 4.0)]),
    ]


def test_a_draft_spline_breaks_where_a_sample_does_not_project(
        overlay, monkeypatch):
    """Through a real draft painter: no chord across the missing spot."""
    from types import SimpleNamespace
    monkeypatch.setattr(
        so, '_project',
        lambda world, *_a: (None if 40.0 < world[0] < 60.0
                            else (int(world[0]), int(world[1]))))
    rec = _Rec()
    overlay._draw_draft(rec, None, SIZE, SIZE, draft=SimpleNamespace(
        kind='spline', points=((10.0, 50.0), (50.0, 60.0), (90.0, 50.0)),
        end=None))
    polys = [call[1] for call in rec.calls if call[0] == 'poly']
    assert not [call for call in rec.calls if call[0] == 'line']
    assert len(polys) == 2
    assert all(x <= 40.0 for x, _y in polys[0])
    assert all(x >= 60.0 for x, _y in polys[1])


# ── #4337 follow-ups: one-pixel curves and a pin per stroke site ─────────────

def test_a_run_on_one_pixel_is_one_pixel_aligned_square():
    """Qt paints nothing for a polyline of identical points; the run is
    one square of the pen's width, rounded to whole pixels and snapped
    to the grid (UI r756_ M1, #4344 UXC FU)."""
    rec = _Rec()
    rec.setPen(QPen(QColor(255, 255, 255), 1.5))
    so._stroke_spots(rec, [(5, 5), (5, 5), (5, 5), None, (6, 6), (6, 6),
                           (7, 6)])
    assert rec.calls[1:] == [
        ('rect', (4.0, 4.0, 2.0, 2.0)),
        ('poly', [(6.0, 6.0), (6.0, 6.0), (7.0, 6.0)]),
    ]
    rec = _Rec()
    rec.setPen(QPen(QColor(255, 255, 255), 0.0))   # cosmetic: one pixel
    so._stroke_spots(rec, [(5, 5), (5, 5)])
    assert rec.calls[1:] == [('rect', (5.0, 5.0, 1.0, 1.0))]


TINY_SLOTS = ['linked', 'offset', 'draft-circle', 'corner-kept']


@pytest.mark.parametrize('dpr', [1.0, 1.5], ids=['dpi96', 'dpi144'])
@pytest.mark.parametrize('slot', TINY_SLOTS)
def test_a_curve_under_one_pixel_still_paints_a_dot(overlay, slot, dpr):
    """A preview whose every spot projects to the one pixel (50, 50)."""
    centre = (50.5, 50.5)
    circle = (tuple(
        (centre[0] + 0.2 * math.cos(2.0 * math.pi * i / CHORDS),
         centre[1] + 0.2 * math.sin(2.0 * math.pi * i / CHORDS))
        for i in range(CHORDS + 1)),)
    if slot == 'draft-circle':
        from types import SimpleNamespace
        draft = SimpleNamespace(kind='circle', radius=0.2, start=centre,
                                end=(centre[0] + 0.2, centre[1]))

        def draw(painter, mvp, w, h):
            overlay._draw_draft(painter, mvp, w, h, draft=draft)
    elif slot == 'offset':
        overlay.set_offset_preview(circle)
        draw = overlay._draw_offset_preview
    elif slot == 'linked':
        overlay.set_linked_preview(circle)
        draw = overlay._draw_linked_preview
    else:
        overlay.set_corner_preview(circle)
        draw = overlay._draw_corner_preview
    image = _paint(overlay, draw, dpr)
    inked = 0
    for y in range(image.height()):
        for x in range(image.width()):
            if QColor(image.pixel(x, y)) != BACKGROUND:
                inked += 1
    assert inked > 0


class _Strokes:
    """A real QPainter that also records each drawPolyline's length."""

    def __init__(self, real):
        self.real = real
        self.polylines = []

    def __getattr__(self, name):
        return getattr(self.real, name)

    def drawPolyline(self, poly):
        self.polylines.append(len(poly))
        self.real.drawPolyline(poly)


def _site_sketch(overlay):
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm
    part = Part(name='p778', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        origin = sk.point(50.0 * mm, 50.0 * mm, name='O')
        sk.circle(origin, 30.0 * mm, name='C1')
        return sk
    sk = profile()

    def draw(painter, mvp, w, h):
        overlay._draw_sketch_entities(painter, mvp, w, h, sk, None)
    return draw


def _site_sitting(overlay, kind):
    from kenforma.ui.sketch_constraint import OverlayCircle
    circle = OverlayCircle('C1', 'O', radius=0.03, center_uv=(0.05, 0.05))
    if kind == 'arc':
        circle = OverlayCircle('A1', 'O', radius=0.03,
                               center_uv=(0.05, 0.05), kind='arc')
        object.__setattr__(circle, 'start_angle', 0.0)
        object.__setattr__(circle, 'sweep_angle', 5.0)
    overlay.set_committed_entities((circle,))
    return overlay._draw_committed_entities


def _site_trim(overlay):
    from kenforma.ui.sketch_trim_preview import PreviewSpan, TrimPreview
    overlay.set_trim_preview(TrimPreview(tool='trim', action='remove', spans=(
        PreviewSpan('arc', center=(0.05, 0.05), radius=0.03,
                    start_angle=0.0, sweep_angle=5.5),)))
    return overlay._draw_trim_preview


def _site_draft(overlay, **fields):
    from types import SimpleNamespace
    draft = SimpleNamespace(**fields)

    def draw(painter, mvp, w, h):
        overlay._draw_draft(painter, mvp, w, h, draft=draft)
    return draw


HEXAGON = [(0.05 + 0.03 * math.cos(k * math.pi / 3),
            0.05 + 0.03 * math.sin(k * math.pi / 3)) for k in range(6)]

STROKE_SITES = {
    'sketch-circle': _site_sketch,
    'sitting-arc': lambda ov: _site_sitting(ov, 'arc'),
    'sitting-circle': lambda ov: _site_sitting(ov, 'circle'),
    'trim-arc': _site_trim,
    'circumcircle': lambda ov: _site_draft(
        ov, kind='regular_polygon', radius=0.03, start=(0.05, 0.05),
        end=(0.08, 0.05), points=HEXAGON),
    'slot': lambda ov: _site_draft(
        ov, kind='slot', start=(0.02, 0.05), mid=(0.08, 0.05),
        end=(0.08, 0.06), radius=0.01),
    'draft-ellipse': lambda ov: _site_draft(
        ov, kind='ellipse', start=(0.05, 0.05), mid=(0.08, 0.05),
        end=(0.05, 0.07)),
    'draft-arc': lambda ov: _site_draft(
        ov, kind='arc', start=(0.05, 0.05), mid=(0.08, 0.05),
        end=(0.05, 0.08), radius=0.03, start_angle=0.0, sweep_angle=4.5),
}


@pytest.mark.parametrize('site', sorted(STROKE_SITES))
def test_each_stroke_site_draws_its_curve_as_one_run(
        overlay, monkeypatch, site):
    """UI r756_ FU-2: a revert of any one site to the chord loop paints
    its curve as separate drawLine chords and no long polyline."""
    monkeypatch.setattr(
        so, '_project',
        lambda world, *_a: (int(float(world[0]) * 1000.0),
                            int(float(world[1]) * 1000.0)))
    draw = STROKE_SITES[site](overlay)
    image = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32)
    image.fill(BACKGROUND)
    painter = QPainter(image)
    strokes = _Strokes(painter)
    try:
        draw(strokes, None, SIZE, SIZE)
    finally:
        painter.end()
    assert strokes.polylines and max(strokes.polylines) >= 5


# ── #4344 UXC FU: every role keeps a one-pixel mark, at its line's peak ──────

ROLES = ['committed', 'construction', 'conflict', 'draft', 'linked',
         'offset', 'corner-kept']


def _role_draw(overlay, role, radius, centre=(50.5, 50.5)):
    from types import SimpleNamespace
    from kenforma.ui.sketch_entity_feedback import (
        CONSTRUCTION_STROKE_WIDTH, NORMAL_STROKE_WIDTH)
    circle = tuple(
        (centre[0] + radius * math.cos(2.0 * math.pi * i / CHORDS),
         centre[1] + radius * math.sin(2.0 * math.pi * i / CHORDS))
        for i in range(CHORDS + 1))
    if role in ('committed', 'construction', 'conflict'):
        key = {'committed': 'active'}.get(role, role)
        width = (CONSTRUCTION_STROKE_WIDTH if role == 'construction'
                 else NORMAL_STROKE_WIDTH)
        pen = overlay._style_pen(key, width, dashed=role == 'construction',
                                 pattern='dash' if role == 'conflict' else '')

        def draw(painter, mvp, w, h):
            painter.setPen(pen)
            overlay._stroke_uv_polyline(
                painter, mvp, w, h, circle, overlay._active_frame)
        return draw
    if role == 'draft':
        draft = SimpleNamespace(kind='circle', radius=radius, start=centre,
                                end=(centre[0] + radius, centre[1]))

        def draw(painter, mvp, w, h):
            overlay._draw_draft(painter, mvp, w, h, draft=draft)
        return draw
    if role == 'linked':
        overlay.set_linked_preview((circle,))
        return overlay._draw_linked_preview
    if role == 'offset':
        overlay.set_offset_preview((circle,))
        return overlay._draw_offset_preview
    overlay.set_corner_preview((circle,))
    return overlay._draw_corner_preview


def _ink(image):
    """(inked pixels, peak channel delta over BACKGROUND)."""
    inked = peak = 0
    for y in range(image.height()):
        for x in range(image.width()):
            c = QColor(image.pixel(x, y))
            if c != BACKGROUND:
                inked += 1
                peak = max(peak, abs(c.red() - BACKGROUND.red()),
                           abs(c.green() - BACKGROUND.green()),
                           abs(c.blue() - BACKGROUND.blue()))
    return inked, peak


@pytest.mark.parametrize('dpr', [1.0, 1.5], ids=['dpi96', 'dpi144'])
@pytest.mark.parametrize('role', ROLES)
def test_a_one_pixel_curve_keeps_a_mark_at_its_line_peak(overlay, role, dpr):
    """MED: committed, construction and conflict no longer vanish under
    half a pixel while their previews stay dots. LOW: the mark's peak is
    the peak of the same pen's curve at r = 0.50 (no 100 -> 179 pop)."""
    for radius in (0.2, 0.45):
        inked, peak = _ink(_paint(overlay, _role_draw(overlay, role, radius),
                                  dpr))
        line_inked, line_peak = _ink(_paint(
            overlay, _role_draw(overlay, role, 0.5), dpr))
        assert inked >= 4 and line_inked > 0
        assert peak == line_peak


@pytest.mark.parametrize('dpr', [1.0, 1.5], ids=['dpi96', 'dpi144'])
def test_construction_mark_stays_fainter_than_committed(overlay, dpr):
    """Construction keeps its lower contrast at one pixel too."""
    _c_inked, committed = _ink(_paint(
        overlay, _role_draw(overlay, 'committed', 0.2), dpr))
    _k_inked, construction = _ink(_paint(
        overlay, _role_draw(overlay, 'construction', 0.2), dpr))
    assert 0 < construction < committed
