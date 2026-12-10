"""
tests/test_ui_sketch_overlay_widget.py
======================================
Widget-tier tests for the sketch overlay.

Kept apart from ``tests/test_ui_sketch_overlay.py``, which imports no Qt
and therefore runs on the cloud tier too. This file drives the painting
path: the overlay is rendered into a pixmap offscreen, which executes
``paintEvent`` and the three ``_draw_*`` methods for real. An exception
in any of them would otherwise only be seen by a user with the overlay
switched on.
"""

from __future__ import annotations

import numpy as np
import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtGui import QPixmap                              # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.units import UnitSystem, inch, degree          # noqa: E402
from kenforma.part import Part, Material                     # noqa: E402
from kenforma.solver import ConstraintSystemStatus           # noqa: E402
from kenforma.ui.sketch_overlay import (                     # noqa: E402
    SketchOverlay, reset_plane_visibility, set_plane_visible,
)
from kenforma.ui.sketch_snap import SNAP_OFF_CHIP             # noqa: E402

pytestmark = pytest.mark.display


class _Camera:
    """The OrbitCamera surface the overlay uses: position(), target, fov
    and distance. Kept faithful — a double missing ``fov`` makes
    ``_build_projection`` raise, which is how the abort below was
    found. Missing ``distance`` is no longer fatal: chrome size
    helpers fall back."""

    def __init__(self, pos=(4.0, 4.0, 6.0), target=(0.0, 0.0, 0.0), fov=45.0,
                 distance=8.0):
        self._pos = np.array(pos, dtype=np.float64)
        self.target = np.array(target, dtype=np.float64)
        self.fov = fov
        self.distance = distance

    def position(self):
        return self._pos


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def part():
    p = Part(units=UnitSystem(length=inch, angle=degree), name='overlay',
             material=Material.aluminum())

    @p.sketch(p.XY_plane, name='profile')
    def profile(sk):
        sk.polyline([
            (0 * inch, 0 * inch), (2 * inch, 0 * inch),
            (2 * inch, 1 * inch), (0 * inch, 1 * inch),
        ])
        return sk
    p.extrude(profile, depth=0.5 * inch, name='Boss1')

    @p.sketch(p.XY_plane, name='hole')
    def hole(sk):
        centre = sk.point(1 * inch, 0.5 * inch, name='hole_centre')
        sk.circle(center=centre, radius=0.2 * inch)
        return sk
    p.cut_extrude(hole, depth=0.5 * inch, name='Cut1')
    return p


@pytest.fixture
def overlay(qapp):
    w = SketchOverlay()
    w.resize(400, 300)
    yield w
    w.deleteLater()


def _paint(widget) -> QPixmap:
    """Render the widget, running its real paintEvent."""
    pixmap = QPixmap(widget.size())
    pixmap.fill()
    widget.render(pixmap)
    return pixmap


class _TextRecorder:
    """Stand-in painter that records ``drawText`` labels."""

    def __init__(self, texts):
        self.texts = texts

    def setPen(self, *args):
        return None

    def drawText(self, *args):
        if args:
            self.texts.append(args[-1])

    def fontMetrics(self):
        class _M:
            def horizontalAdvance(self, text):
                return 8 * len(str(text))

            def ascent(self):
                return 10

            def height(self):
                return 14

        return _M()


# ── State ─────────────────────────────────────────────────────────────────────

class TestState:

    def test_a_fresh_overlay_has_nothing_to_draw(self, overlay):
        assert overlay._part is None
        assert overlay._camera is None

    def test_load_part_stores_it(self, overlay, part):
        overlay.load_part(part)
        assert overlay._part is part

    def test_clear_drops_it(self, overlay, part):
        overlay.load_part(part)
        overlay.clear()
        assert overlay._part is None

    def test_set_camera_stores_it(self, overlay):
        camera = _Camera()
        overlay.set_camera(camera)
        assert overlay._camera is camera

    def test_it_is_transparent_to_the_mouse(self, overlay):
        """It sits on top of the GL viewport; swallowing clicks would
        break orbiting."""
        from PyQt6.QtCore import Qt
        assert overlay.testAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents)


# ── Painting ──────────────────────────────────────────────────────────────────

class TestPainting:

    def test_painting_with_nothing_loaded_is_a_no_op(self, overlay):
        _paint(overlay)          # must not raise

    def test_painting_without_a_camera_is_a_no_op(self, overlay, part):
        overlay.load_part(part)
        _paint(overlay)          # must not raise

    def test_painting_a_part_runs_the_draw_path(self, overlay, part):
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        _paint(overlay)          # exercises paintEvent and every _draw_*

    def test_painting_coincident_to_origin_draws_glyphs(self, overlay):
        """Coincident to sk.origin paints chips; Origin bind missed does not."""
        from kenforma.color import ColorRegistry
        from kenforma.geometry.sketch_frame import sketch_plane_frame

        part = Part(
            name='plate',
            units=UnitSystem(length=inch, angle=degree),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def profile(sk):
            p1 = sk.point(0.8 * inch, 0.2 * inch, name='P1')
            sk.constrain(sk.coincident(p1, sk.origin))
            return sk

        profile()
        feat = next(
            item for item in part.features
            if getattr(item, 'kind', '') == 'sketch')
        overlay.set_camera(_Camera(
            pos=(0.01, 0.0025, 0.08),
            target=(0.01, 0.0025, 0.0),
            distance=0.08))
        overlay.load_part(part)
        overlay.set_sketch_frame(
            sketch_plane_frame('XY'), 'profile', feature=feat)
        _paint(overlay)
        hits = overlay.relation_hits
        names = {name for hit in hits for name in hit.entity_names}
        assert hits
        assert 'P1' in names
        assert any(hit.kind == 'coincident' for hit in hits)

    def test_painting_a_picked_plane_runs_the_frame_path(self, overlay):
        """U1 item 4: the overlay sits on the picked frame even when
        no Part is loaded — the frame is the thing being drawn."""
        from kenforma.geometry.sketch_frame import sketch_plane_frame

        overlay.set_camera(_Camera())
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        assert overlay.sketch_frame is not None
        assert overlay.sketch_frame_label == 'XY'
        _paint(overlay)
        overlay.clear_sketch_frame()
        assert overlay.sketch_frame is None

    def test_painting_a_selected_line_runs_the_highlight_path(
            self, overlay, part):
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        overlay.set_selected_names(['L0', 'L1'])
        _paint(overlay)
        overlay.set_selected_names(())
        overlay.clear_sketch_frame()

    def test_painting_a_selected_circle_and_point_runs_the_highlight_path(
            self, overlay, part):
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        overlay.set_selected_names(['hole_centre', 'C1'])
        _paint(overlay)
        overlay.set_selected_names(())

    def test_painting_a_draft_line_runs_the_draft_path(self, overlay):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.ui.sketch_draw import SketchDraft

        overlay.set_camera(_Camera())
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        overlay.set_draft(SketchDraft('line', (0.0, 0.0), (0.02, 0.01)))
        assert overlay.draft is not None
        _paint(overlay)
        overlay.set_hv_inference('horizontal')
        assert overlay.hv_inference == 'H'
        _paint(overlay)
        overlay.clear_draft()
        assert overlay.draft is None
        overlay.set_snap_off(True)
        assert overlay.snap_off is True
        _paint(overlay)
        assert overlay.snap_off_chip_rect.isValid()
        overlay.set_snap_off(False)
        assert overlay.snap_off is False
        _paint(overlay)
        assert not overlay.snap_off_chip_rect.isValid()

    def test_snap_off_chip_paints_only_while_sitting(self, overlay, part):
        """#3144 B1: no chip without a sketch frame; sitting paints it."""
        from kenforma.geometry.sketch_frame import sketch_plane_frame

        overlay.set_camera(_Camera())
        overlay.load_part(part)
        overlay.set_snap_off(True)
        assert overlay.snap_off is True
        _paint(overlay)
        assert not overlay.snap_off_chip_rect.isValid()
        texts = []
        overlay._draw_snap_off(_TextRecorder(texts))
        assert SNAP_OFF_CHIP not in texts

        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        _paint(overlay)
        assert overlay.snap_off_chip_rect.isValid()
        texts = []
        overlay._draw_snap_off(_TextRecorder(texts))
        assert SNAP_OFF_CHIP in texts

    def test_painting_committed_file_lines_runs_the_sitting_path(self, overlay):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.ui.sketch_constraint import OverlayLine

        overlay.set_camera(_Camera())
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        overlay.set_committed_entities((
            OverlayLine(name='L1', start_name='A', end_name='B',
                        start_uv=(0.0, 0.0), end_uv=(0.02, 0.0)),
            OverlayLine(name='L2', start_name='B', end_name='C',
                        start_uv=(0.02, 0.0), end_uv=(0.02, 0.02)),
        ))
        assert len(overlay.committed_entities) == 2
        _paint(overlay)
        overlay.set_committed_entities(())
        assert overlay.committed_entities == ()

    def test_painting_a_draft_arc_runs_the_draft_path(self, overlay):
        import math
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.ui.sketch_draw import SketchDraft

        overlay.set_camera(_Camera())
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        overlay.set_draft(SketchDraft(
            'arc', (0.0, 0.0), (0.0, 0.02), mid=(0.02, 0.0),
            start_angle=0.0, sweep_angle=math.pi / 2))
        _paint(overlay)

    def test_painting_a_draft_rectangle_runs_the_draft_path(self, overlay):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.ui.sketch_draw import SketchDraft

        overlay.set_camera(_Camera())
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        overlay.set_draft(SketchDraft('rectangle', (0.0, 0.0), (0.02, 0.01)))
        _paint(overlay)

    def test_painting_a_draft_polygon_runs_the_draft_path(self, overlay):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.ui.sketch_draw import SketchDraft

        overlay.set_camera(_Camera())
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        overlay.set_draft(SketchDraft(
            'polygon', (0.0, 0.0), (0.01, 0.02),
            points=((0.0, 0.0), (0.02, 0.0))))
        _paint(overlay)

    def test_painting_a_draft_slot_runs_the_draft_path(self, overlay):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.ui.sketch_draw import SketchDraft

        overlay.set_camera(_Camera())
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        overlay.set_draft(SketchDraft(
            'slot', (0.0, 0.0), (0.0, 0.01), mid=(0.02, 0.0)))
        _paint(overlay)

    def test_painting_a_draft_spline_runs_the_draft_path(self, overlay):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.ui.sketch_draw import SketchDraft

        overlay.set_camera(_Camera())
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        overlay.set_draft(SketchDraft(
            'spline', (0.0, 0.0), (0.01, 0.02),
            points=((0.0, 0.0), (0.02, 0.0))))
        _paint(overlay)

    def test_painting_a_draft_ellipse_runs_the_draft_path(self, overlay):
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.ui.sketch_draw import SketchDraft

        overlay.set_camera(_Camera())
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        overlay.set_draft(SketchDraft(
            'ellipse', (0.0, 0.0), (0.0, 0.01), mid=(0.02, 0.0),
            start_angle=0.0))
        _paint(overlay)

    def test_painting_a_part_with_an_arc_runs_the_arc_path(self, overlay, qapp):
        p = Part(units=UnitSystem(length=inch, angle=degree), name='arcpart',
                 material=Material.aluminum())

        @p.sketch(p.XY_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.arc(o, 1 * inch, 0 * degree, 90 * degree, name='A1')
            a = sk.point(0 * inch, 0 * inch, name='A')
            b = sk.point(2 * inch, 0 * inch, name='B')
            c = sk.point(2 * inch, 1 * inch, name='C')
            d = sk.point(0 * inch, 1 * inch, name='D')
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.line(d, a)
            return sk
        profile()  # register the sketch; no extrude needed
        p.features[0].visible = True
        overlay.set_camera(_Camera())
        overlay.load_part(p)
        _paint(overlay)

    def test_painting_a_part_with_a_curve_runs_the_curve_path(self, overlay, qapp):
        p = Part(units=UnitSystem(length=inch, angle=degree), name='curvepart',
                 material=Material.aluminum())

        @p.sketch(p.XY_plane, name='profile')
        def profile(sk):
            sk.curve_points([
                (0 * inch, 0 * inch),
                (1 * inch, 0.5 * inch),
                (2 * inch, 0 * inch),
            ])
            return sk
        profile()
        p.features[0].visible = True
        overlay.set_camera(_Camera())
        overlay.load_part(p)
        _paint(overlay)

    def test_painting_a_part_with_an_ellipse_runs_the_ellipse_path(
            self, overlay, qapp):
        p = Part(units=UnitSystem(length=inch, angle=degree), name='ellpart',
                 material=Material.aluminum())

        @p.sketch(p.XY_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.ellipse(o, 2 * inch, 1 * inch, 0 * degree, name='E1')
            return sk
        profile()
        p.features[0].visible = True
        overlay.set_camera(_Camera())
        overlay.load_part(p)
        _paint(overlay)

    def test_painting_with_planes_visible_runs_the_plane_path(self, overlay,
                                                              part):
        reset_plane_visibility()
        try:
            for plane in (part.XY_plane, part.XZ_plane, part.YZ_plane):
                set_plane_visible(plane, True)
            overlay.set_camera(_Camera())
            overlay.load_part(part)
            _paint(overlay)
        finally:
            reset_plane_visibility()

    def test_painting_with_a_suppressed_feature(self, overlay, part):
        """Suppressed sketches draw in the inactive colour rather than
        being skipped, so the branch needs exercising."""
        part.features[0].suppressed = True
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        _paint(overlay)

    def test_painting_with_a_rollback_runs_the_rollback_bar(self, overlay,
                                                            part):
        part.rollback_to(part.features[1])
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        _paint(overlay)

    def test_painting_at_zero_size_is_a_no_op(self, overlay, part):
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        overlay.resize(0, 0)
        _paint(overlay)          # must not raise

    def test_painting_from_behind_the_geometry(self, overlay, part):
        """Every projected point is clipped; the draw code has to cope
        with _project returning None for all of them."""
        overlay.set_camera(_Camera(pos=(0.0, 0.0, -0.0005),
                                   target=(0.0, 0.0, -1.0)))
        overlay.load_part(part)
        _paint(overlay)

    def test_a_part_with_no_sketches_paints(self, overlay, qapp):
        bare = Part(units=UnitSystem(length=inch, angle=degree), name='bare',
                    material=Material.aluminum())
        overlay.set_camera(_Camera())
        overlay.load_part(bare)
        _paint(overlay)

    def test_disabling_the_overlay_skips_painting(self, overlay, part):
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        overlay._enabled = False
        _paint(overlay)          # returns early


class TestConstraintStatusChrome:

    def test_load_part_chip_reads_dof_left_and_underconstrained_status(
            self, overlay, part):
        """The chip string changed. The status already on screen stays."""
        from kenforma.ui.sketch_dof import DofSession
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        hole = next(
            f.params['sketch'] for f in part.features
            if f.kind == 'sketch' and f.name == 'hole')
        # #3073: frozen clock (the #2868 helper). Automatic flush
        # stops when the real clock passes AUTOMATIC_DIAGNOSIS_BUDGET_S.
        session = DofSession(clock=lambda: 0.0)
        overlay._dof_session = session
        session.load_part(hole)
        session.flush()
        status, label = overlay.constraint_chrome
        assert status is ConstraintSystemStatus.UNDERCONSTRAINED
        assert label == '3 DOF left'
        _paint(overlay)

    def test_pinning_well_constrained_paints_the_chip(self, overlay, part):
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        overlay.set_constraint_status(ConstraintSystemStatus.WELL_CONSTRAINED)
        status, label = overlay.constraint_chrome
        assert status is ConstraintSystemStatus.WELL_CONSTRAINED
        assert label == 'Fully constrained'
        _paint(overlay)

    def test_pinning_overconstrained_paints_the_chip(self, overlay, part):
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        overlay.set_constraint_status(ConstraintSystemStatus.OVERCONSTRAINED)
        status, label = overlay.constraint_chrome
        assert status is ConstraintSystemStatus.OVERCONSTRAINED
        assert label == 'Over-defined'
        _paint(overlay)

    def test_unknown_is_silent(self, overlay, part):
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        overlay.set_constraint_status(ConstraintSystemStatus.UNKNOWN)
        status, label = overlay.constraint_chrome
        assert status is ConstraintSystemStatus.UNKNOWN
        assert label == ''
        _paint(overlay)

    def test_clear_drops_the_chrome(self, overlay, part):
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        overlay.set_constraint_status(ConstraintSystemStatus.OVERCONSTRAINED)
        overlay.clear()
        status, label = overlay.constraint_chrome
        assert status is ConstraintSystemStatus.UNKNOWN
        assert label == ''

    def test_committed_entities_paint_under_the_status_coloured_sketches(
            self, overlay, part):
        """Teal committed entities first; status colours (incl. over-constrained
        red) paint on top via ``_draw_sketches``."""
        order = []
        real_committed = overlay._draw_committed_entities
        real_sketches = overlay._draw_sketches

        def committed(*args, **kwargs):
            order.append('committed')
            return real_committed(*args, **kwargs)

        def sketches(*args, **kwargs):
            order.append('sketches')
            return real_sketches(*args, **kwargs)

        overlay._draw_committed_entities = committed
        overlay._draw_sketches = sketches
        overlay.set_camera(_Camera())
        overlay.load_part(part)
        overlay.set_constraint_status(ConstraintSystemStatus.OVERCONSTRAINED)
        overlay.set_committed_entities(())
        _paint(overlay)
        assert 'committed' in order
        assert 'sketches' in order
        assert order.index('committed') < order.index('sketches')


class TestADrawFailureDoesNotKillTheApp:
    """Regression, and the reason this file exists.

    PyQt6 calls qFatal when an exception escapes a virtual override, so
    an exception inside paintEvent aborts the process — no traceback, no
    chance to recover. A camera object missing one attribute was enough
    to do it. The overlay is decoration over the 3D view; a bad frame is
    survivable, a crash is not.
    """

    def test_a_camera_missing_an_attribute_costs_a_frame_not_the_process(
            self, overlay, part):
        class Incomplete:
            target = np.zeros(3)
            distance = 8.0

            def position(self):
                return np.array([4.0, 4.0, 6.0])
            # no `fov` — ``_build_projection`` still raises; missing
            # ``distance`` is caught by the chrome-size helpers.

        overlay.set_camera(Incomplete())
        overlay.load_part(part)
        _paint(overlay)          # must return, not abort

    def test_a_camera_that_raises_costs_a_frame_not_the_process(
            self, overlay, part):
        """The projection runs inside paintEvent too, so the guard has
        to cover it — a raising camera aborted the process just as a
        malformed one did."""
        class Exploding:
            target = np.zeros(3)
            fov = 45.0
            distance = 8.0

            def position(self):
                raise RuntimeError('camera is broken')

        overlay.set_camera(Exploding())
        overlay.load_part(part)
        _paint(overlay)          # must return, not abort

    def test_the_failure_is_logged_rather_than_swallowed(self, overlay, part,
                                                          caplog):
        class Incomplete:
            target = np.zeros(3)
            distance = 8.0

            def position(self):
                return np.array([4.0, 4.0, 6.0])

        overlay.set_camera(Incomplete())
        overlay.load_part(part)
        with caplog.at_level('ERROR', logger='kenforma.sketch_overlay'):
            _paint(overlay)
        assert any('draw failed' in r.message for r in caplog.records)
