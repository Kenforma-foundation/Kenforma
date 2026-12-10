"""
tests/test_ui_sketch_selection.py
=================================
#2958: a tree-selected sketch draws on its own plane.

Nine §4 names, one file. Drive ``itemSelectionChanged`` (not
``_draw_sketches(visible=True)``). Tests 2 and 3 assert independent
hard-coded world points. Only test 5 compares against
``sketch_frame_for_node``. B1–B3 and R1–R9.
"""

from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QAbstractItemView, QApplication, QPlainTextEdit,
)

from kenforma.color import ColorRegistry  # noqa: E402
from kenforma.geometry.face_frame import FaceFrame  # noqa: E402
from kenforma.geometry.sketch_frame import (  # noqa: E402
    SketchPlaneFrame, sketch_frame_for_node, sketch_plane_name,
)
from kenforma.part import FeatureNode, Material, Part, ReferencePlane  # noqa: E402
from kenforma.sketch import Sketch, SketchPlane  # noqa: E402
from kenforma.ui.gl.camera import OrbitCamera  # noqa: E402
from kenforma.ui.safe_camera import read_pose  # noqa: E402
from kenforma.ui.sketch_draw import SketchDraft  # noqa: E402
from kenforma.ui.sketch_entity_feedback import EntityHover  # noqa: E402
from kenforma.ui.sketch_normal_to import begin_entry, restore_entry  # noqa: E402
from kenforma.ui.sketch_on_plane import (  # noqa: E402
    SketchOnPlane, frame_from_face, place_on_offset, place_on_standard,
)
from kenforma.ui.sketch_overlay import (  # noqa: E402
    SketchOverlay, _build_projection, _project, plane_is_visible,
    set_plane_visible, sketch_color,
)
from kenforma.ui.viewport import KenformaViewport  # noqa: E402
from kenforma.units import UnitSystem, execute_kenforma_source, mm  # noqa: E402

W, H = 800, 600
REPO = Path(__file__).resolve().parents[1]
MUG = REPO / 'examples' / 'coffee_mug.kenforma'

# Hard-coded world oracles (SI metres). UX 5370718877 / note e4947af8.
# Not derived from sketch_frame_for_node (only test 5 uses that).
FINGER_HOLE_CENTER = (0.05715, 0.0, 0.0508)
FINGER_HOLE_PLUS_X = (0.065405, 0.0, 0.0508)
FINGER_HOLE_PLUS_Z = (0.05715, 0.0, 0.059055)
FINGER_HOLE_LYING = (0.05715, 0.0508, 0.03302)
HANDLE_CORNER_WORLD = (0.03556, -0.00508, 0.01778)
FACE_ORIGIN = (0.020, 0.020, 0.008)
FACE_AX_X = (1.0, 0.0, 0.0)
FACE_AX_Y = (0.0, 1.0, 0.0)
FACE_NORMAL = (0.0, 0.0, 1.0)
XZ_UV = (0.020, 0.030)
XZ_WORLD = (0.020, 0.0, 0.030)
SIT_WORLD = (0.020, 0.010, 0.030)


class _LineRecorder:
    """Test-only QPainter stand-in. A stroke is one ``drawLine``."""

    def __init__(self):
        self.strokes = []
        self._pen = None

    def setPen(self, pen):
        self._pen = pen

    def setBrush(self, *args):
        return None

    def setFont(self, *args):
        return None

    def setRenderHint(self, *args):
        return None

    def drawLine(self, *args):
        if len(args) == 4:
            x1, y1, x2, y2 = args
        elif len(args) == 2:
            a, b = args
            x1, y1 = a.x(), a.y()
            x2, y2 = b.x(), b.y()
        else:
            return
        self.strokes.append(((int(x1), int(y1), int(x2), int(y2)), self._pen))

    def drawPolyline(self, poly):
        # A curve is one polyline (#4334 FU-1): record it chord by chord.
        pts = [(p.x(), p.y()) for p in poly]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            self.drawLine(x1, y1, x2, y2)

    def drawPolygon(self, *args):
        return None

    def drawEllipse(self, *args):
        return None

    def drawText(self, *args):
        return None

    def fontMetrics(self):
        class _M:
            def horizontalAdvance(self, _t):
                return 10

            def ascent(self):
                return 8

            def descent(self):
                return 4

        return _M()

    def end(self):
        return None


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _park_camera(cam):
    """Copy of tests/test_ui_sketch_normal_to.py ``_park_camera`` :204-211."""
    cam.azimuth = 37.0
    cam.elevation = 21.0
    cam.distance = 0.42
    cam.target[0], cam.target[1], cam.target[2] = 0.01, 0.02, 0.03
    cam.view_up = (0.0, 0.1, 0.995)
    return read_pose(cam)


def _camera():
    cam = OrbitCamera()
    _park_camera(cam)
    return cam


def _square_part():
    part = Part(
        name='square',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='square')
    def square(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='square',
        )
        return sk

    square()
    return part


def _mug_part():
    ns = execute_kenforma_source(MUG.read_text(encoding='utf-8'))
    return ns['part']


def _face_plane():
    frame = SketchPlaneFrame(
        origin=FACE_ORIGIN,
        ax_x=FACE_AX_X,
        ax_y=FACE_AX_Y,
        normal=FACE_NORMAL,
    )
    return ReferencePlane('face', SketchPlane.XY, 0.0, frame)


def _face_plane_part():
    part = Part(
        name='face_pad',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    plane = _face_plane()
    a = 10.0 * mm
    zero = 0.0 * mm

    @part.sketch(plane, name='face_profile')
    def face_profile(sk):
        sk.polyline(
            [(zero, zero), (a, zero), (a, a), (zero, a)],
            name='face_outline',
        )
        return sk

    face_profile()
    return part


def _xz_line_part():
    part = Part(
        name='xz',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    u = 20.0 * mm
    v = 30.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XZ_plane, name='xz_line')
    def xz_line(sk):
        sk.polyline(
            [(zero, zero), (u, zero), (u, v), (zero, v)],
            name='xz_outline',
        )
        return sk

    xz_line()
    return part


def _xz_offset_sitting_part():
    part = Part(
        name='sit',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    plane = part.offset_plane(part.XZ_plane, offset=10.0 * mm)
    u = 20.0 * mm
    v = 30.0 * mm
    zero = 0.0 * mm

    @part.sketch(plane, name='sit_xz')
    def sit_xz(sk):
        p0 = sk.point(zero, zero, name='S0')
        p1 = sk.point(u, v, name='S1')
        sk.line(p0, p1, name='Lsit')
        return sk

    sit_xz()
    return part


def _window(vp, part):
    """Stand-in with ``_viewport``, ``_last_part``, and ``_gl`` (F1)."""
    return SimpleNamespace(
        _viewport=vp,
        _last_part=part,
        _gl=lambda: vp._gl_widget,
        _sketch_entry_session=None,
    )


def _placed_for(feat):
    frame = sketch_frame_for_node(feat)
    params = getattr(feat, 'params', None) or {}
    plane_obj = params.get('plane_obj')
    source_face = getattr(plane_obj, 'source_face', None)
    if source_face:
        return SketchOnPlane(str(source_face), frame, 'face')
    ident = sketch_plane_name(plane_obj) or getattr(feat, 'name', '')
    return SketchOnPlane(str(ident), frame, 'plane')


def _sit(window, placed, monkeypatch):
    """Sit through ``set_sketch_plane`` + ``begin_entry(window, placed)``."""
    monkeypatch.setenv('KENFORMA_REDUCE_MOTION', '1')
    window._viewport.set_sketch_plane(placed)
    begin_entry(window, placed)
    return placed


def _host(qapp, part, overlay, camera):
    vp = KenformaViewport()
    gl = SimpleNamespace(_overlay=overlay, camera=camera, _camera=camera)
    vp._part = part
    vp._gl_widget = gl
    overlay.set_camera(camera)
    overlay.load_part(part)
    overlay.resize(W, H)
    overlay._host_viewport = vp
    vp._load_feature_tree(part)
    return vp


def _show_tree(panel):
    panel.show()
    panel.resize(268, 640)
    panel._tree.resize(268, 560)
    QApplication.processEvents()


def _row(panel, name):
    for item, feature in panel._feature_rows():
        if feature.name == name:
            return item, feature
    raise AssertionError(f'no row for {name!r}')


def _select_name(panel, name):
    """Drive ``itemSelectionChanged`` for one row (SingleSelection)."""
    item, _feat = _row(panel, name)
    panel._tree.setCurrentItem(item)
    item.setSelected(True)
    QApplication.processEvents()


def _clear_via_changed(panel):
    """Clear-emitting ``itemSelectionChanged`` (not ``feature_selected``)."""
    panel._tree.clearSelection()
    panel._tree.setCurrentItem(None)
    QApplication.processEvents()


def _click_row(panel, name):
    item, _feat = _row(panel, name)
    rect = panel._tree.visualItemRect(item)
    QTest.mouseClick(
        panel._tree.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        rect.center(),
    )
    QApplication.processEvents()


def _rollback_handle(panel):
    for i in range(panel._tree.topLevelItemCount()):
        item = panel._tree.topLevelItem(i)
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == 'rollback_bar':
            return panel._tree.itemWidget(item, 1)
    raise AssertionError('no rollback bar handle')


def _empty_pt_below_last_feature(panel):
    last = None
    for item, _feat in panel._feature_rows():
        last = item
    assert last is not None
    tree = panel._tree
    rect = tree.visualItemRect(last)
    height = tree.viewport().height()
    for dy in range(8, 120, 4):
        pt = rect.center()
        y = min(rect.bottom() + dy, height - 2)
        pt.setY(y)
        if tree.itemAt(pt) is None:
            return pt
    raise AssertionError('no empty pixel below the last feature')


def _mvp(camera):
    return _build_projection(camera, W, H)


def _draw_sketches(overlay, camera):
    painter = _LineRecorder()
    overlay._draw_sketches(painter, _mvp(camera), W, H)
    return painter


def _peach_strokes(painter):
    peach = sketch_color('selected')
    out = []
    for seg, pen in painter.strokes:
        if pen is None:
            continue
        if abs(pen.widthF() - 2.5) < 1e-6 and pen.color() == peach:
            out.append(seg)
    return out


def _width_strokes(painter, width, color=None):
    out = []
    for seg, pen in painter.strokes:
        if pen is None:
            continue
        if abs(pen.widthF() - width) > 1e-6:
            continue
        if color is not None and pen.color() != color:
            continue
        out.append(seg)
    return out


def _feat(part, name):
    for feat in part.features:
        if feat.name == name:
            return feat
    raise AssertionError(f'no feature {name!r}')


def _project_world(xyz, camera):
    return _project(np.array(xyz, dtype=np.float64), _mvp(camera), W, H)


def _ends(strokes):
    out = []
    for x1, y1, x2, y2 in strokes:
        out.extend(((x1, y1), (x2, y2)))
    return out


def _hits_world(ends, xyz, camera, tol=1):
    expect = _project_world(xyz, camera)
    assert expect is not None
    return any(
        abs(px - expect[0]) <= tol and abs(py - expect[1]) <= tol
        for px, py in ends
    )


def _frames_close(left, right, tol=1e-9):
    for attr in ('origin', 'ax_x', 'ax_y'):
        a = getattr(left, attr)
        b = getattr(right, attr)
        if not all(abs(float(x) - float(y)) <= tol for x, y in zip(a, b)):
            return False
    return True


def _frames_equal(left, right, tol=1e-9):
    assert _frames_close(left, right, tol)


def test_tree_selection_draws_a_closed_polyline_and_deselect_clears_it(qapp):
    part = _square_part()
    feat = _feat(part, 'square')
    assert feat.visible is False
    camera = _camera()
    overlay = SketchOverlay()
    vp = _host(qapp, part, overlay, camera)
    tree = vp._feature_tree_widget

    _select_name(tree, 'square')
    assert feat.visible is False
    painted = _draw_sketches(overlay, camera)
    peach = _peach_strokes(painted)
    assert len(peach) == 4
    corners = (
        (0.0, 0.0, 0.0),
        (0.010, 0.0, 0.0),
        (0.010, 0.010, 0.0),
        (0.0, 0.010, 0.0),
    )
    ends = _ends(peach)
    for xyz in corners:
        assert _hits_world(ends, xyz, camera), xyz

    feat.visible = True
    painted = _draw_sketches(overlay, camera)
    peach = _peach_strokes(painted)
    assert len(peach) == 4
    assert len(painted.strokes) == 4

    _clear_via_changed(tree)
    assert feat.visible is True
    painted = _draw_sketches(overlay, camera)
    assert _peach_strokes(painted) == []
    from kenforma.ui.sketch_entity_feedback import NORMAL_STROKE_WIDTH
    teal = _width_strokes(painted, NORMAL_STROKE_WIDTH, sketch_color('active'))
    assert len(teal) == 4

    overlay.deleteLater()
    vp.deleteLater()


def test_mug_tree_selection_draws_four_sketches_finger_hole_on_xz(qapp):
    part = _mug_part()
    names = ('handle_profile', 'outer_profile', 'inner_bore', 'finger_hole')
    for name in names:
        assert _feat(part, name).visible is False
    camera = _camera()
    overlay = SketchOverlay()
    vp = _host(qapp, part, overlay, camera)
    tree = vp._feature_tree_widget

    counts = {}
    for name in names:
        _select_name(tree, name)
        painted = _draw_sketches(overlay, camera)
        peach = _peach_strokes(painted)
        counts[name] = len(peach)
        assert peach, name
        assert _feat(part, name).visible is False
    assert counts['handle_profile'] == 4
    assert counts['outer_profile'] == 4
    assert counts['inner_bore'] == 4
    assert counts['finger_hole'] >= 32

    _select_name(tree, 'finger_hole')
    painted = _draw_sketches(overlay, camera)
    ends = _ends(_peach_strokes(painted))
    assert _hits_world(ends, FINGER_HOLE_PLUS_X, camera)
    assert _hits_world(ends, FINGER_HOLE_PLUS_Z, camera)
    lying = _project_world(FINGER_HOLE_LYING, camera)
    expect_x = _project_world(FINGER_HOLE_PLUS_X, camera)
    if lying is not None and expect_x is not None:
        if abs(lying[0] - expect_x[0]) > 1 or abs(lying[1] - expect_x[1]) > 1:
            assert all(
                abs(px - lying[0]) > 1 or abs(py - lying[1]) > 1
                for px, py in ends
            )

    _clear_via_changed(tree)
    painted = _draw_sketches(overlay, camera)
    assert _peach_strokes(painted) == []
    for name in names:
        assert _feat(part, name).visible is False

    overlay.deleteLater()
    vp.deleteLater()


def test_xz_offset_and_face_planes_project_within_one_pixel(qapp, monkeypatch):
    camera = _camera()

    xz_part = _xz_line_part()
    xz_overlay = SketchOverlay()
    xz_vp = _host(qapp, xz_part, xz_overlay, camera)
    _select_name(xz_vp._feature_tree_widget, 'xz_line')
    painted = _draw_sketches(xz_overlay, camera)
    peach = _peach_strokes(painted)
    assert peach
    assert _hits_world(_ends(peach), XZ_WORLD, camera)

    mug = _mug_part()
    mug_overlay = SketchOverlay()
    mug_vp = _host(qapp, mug, mug_overlay, camera)
    _select_name(mug_vp._feature_tree_widget, 'handle_profile')
    painted = _draw_sketches(mug_overlay, camera)
    peach = _peach_strokes(painted)
    assert peach
    assert _hits_world(_ends(peach), HANDLE_CORNER_WORLD, camera)

    face_part = _face_plane_part()
    face_overlay = SketchOverlay()
    face_vp = _host(qapp, face_part, face_overlay, camera)
    _select_name(face_vp._feature_tree_widget, 'face_profile')
    painted = _draw_sketches(face_overlay, camera)
    peach = _peach_strokes(painted)
    assert peach
    ends = _ends(peach)
    assert _hits_world(ends, FACE_ORIGIN, camera)
    assert _hits_world(ends, (0.030, 0.030, 0.008), camera)

    sit = _xz_offset_sitting_part()
    sit_feat = _feat(sit, 'sit_xz')
    sit_feat.visible = True
    sit_overlay = SketchOverlay()
    sit_vp = _host(qapp, sit, sit_overlay, camera)
    _sit(_window(sit_vp, sit), _placed_for(sit_feat), monkeypatch)
    assert sit_overlay._active_frame is not None
    origin = tuple(float(c) for c in sit_overlay._active_frame.origin)
    assert origin == pytest.approx((0.0, 0.010, 0.0), abs=1e-9)
    committed = _draw_sketches(sit_overlay, camera)
    assert committed.strokes
    assert _hits_world(
        _ends(seg for seg, _pen in committed.strokes), SIT_WORLD, camera)
    sit_overlay.set_draft(SketchDraft('line', (0.0, 0.0), XZ_UV))
    draft = _LineRecorder()
    sit_overlay._draw_draft(draft, _mvp(camera), W, H)
    assert draft.strokes
    assert _hits_world(
        _ends(seg for seg, _pen in draft.strokes), SIT_WORLD, camera)

    sit_vp.clear_sketch_plane()
    for widget in (xz_overlay, mug_overlay, face_overlay, sit_overlay,
                   xz_vp, mug_vp, face_vp, sit_vp):
        widget.deleteLater()


def test_tree_deselect_and_unhover_restore_the_1_5_pen(qapp):
    part = Part(
        name='pen',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(zero, zero, name='A')
        b = sk.point(side, zero, name='B')
        sk.line(a, b, name='L0')
        return sk

    profile()
    sketch = part.features[0].params['sketch']
    line = next(iter(sketch._lines.values()))
    overlay = SketchOverlay()
    overlay.load_part(part)

    overlay.set_selected_names(['L0'])
    overlay.set_selected_names(())
    pen = overlay._entity_pen(sketch, line, suppressed=False)
    from kenforma.ui.sketch_entity_feedback import NORMAL_STROKE_WIDTH
    assert abs(pen.widthF() - NORMAL_STROKE_WIDTH) < 1e-6

    overlay.set_entity_hover(EntityHover(
        entity=line, badge='line', kind='line'))
    overlay.set_entity_hover(None)
    pen = overlay._entity_pen(sketch, line, suppressed=False)
    assert abs(pen.widthF() - NORMAL_STROKE_WIDTH) < 1e-6

    overlay.deleteLater()


def test_selected_frame_matches_the_sketch_entry_frame(qapp, monkeypatch):
    mug = _mug_part()
    xz = _xz_line_part()
    face = _face_plane_part()
    camera = _camera()

    xz_placed = place_on_standard('xz')
    handle_placed = place_on_offset('yz', 0.03556)
    face_frame = frame_from_face(FaceFrame(
        'plane', FACE_ORIGIN, normal=FACE_NORMAL))
    assert isinstance(xz_placed, SketchOnPlane)
    assert isinstance(handle_placed, SketchOnPlane)
    assert face_frame is not None
    face_placed = SketchOnPlane('face_profile', face_frame, 'face')

    # A wrong offset would fail the handle compare (not a circular
    # sketch_frame_for_node copy). YZ @ 0 is not handle_profile.
    handle_feat = _feat(mug, 'handle_profile')
    handle_kernel = sketch_frame_for_node(handle_feat)
    wrong = place_on_offset('yz', 0.0)
    assert isinstance(wrong, SketchOnPlane)
    assert handle_kernel is not None
    assert not _frames_close(wrong.frame, handle_kernel)

    cases = (
        (xz, 'xz_line', xz_placed),
        (mug, 'handle_profile', handle_placed),
        (face, 'face_profile', face_placed),
    )
    overlays = []
    viewports = []
    for part, name, placed in cases:
        overlay = SketchOverlay()
        vp = _host(qapp, part, overlay, camera)
        feat = _feat(part, name)
        window = _window(vp, part)
        _sit(window, placed, monkeypatch)
        sitting = overlay._active_frame
        kernel = sketch_frame_for_node(feat)
        assert sitting is not None
        assert kernel is not None
        _frames_equal(placed.frame, kernel)
        _frames_equal(sitting, kernel)
        overlays.append(overlay)
        viewports.append(vp)

    for vp in viewports:
        vp.clear_sketch_plane()
    for widget in overlays + viewports:
        widget.deleteLater()


def test_selecting_another_sketch_moves_the_highlight_and_deselect_clears_it(
        qapp):
    part = _mug_part()
    camera = _camera()
    overlay = SketchOverlay()
    vp = _host(qapp, part, overlay, camera)
    tree = vp._feature_tree_widget
    assert tree._tree.selectionMode() == (
        QAbstractItemView.SelectionMode.SingleSelection)

    _show_tree(tree)
    _click_row(tree, 'outer_profile')
    painted = _draw_sketches(overlay, camera)
    peach = _peach_strokes(painted)
    assert len(peach) == 4
    assert overlay._selected_sketches == {'outer_profile'}

    _click_row(tree, 'finger_hole')
    painted = _draw_sketches(overlay, camera)
    peach = _peach_strokes(painted)
    assert len(peach) >= 32
    assert overlay._selected_sketches == {'finger_hole'}
    assert 'outer_profile' not in overlay._selected_sketches

    _click_row(tree, 'MugBody')
    painted = _draw_sketches(overlay, camera)
    assert _peach_strokes(painted) == []
    assert overlay._selected_sketches == set()

    _click_row(tree, 'finger_hole')
    assert overlay._selected_sketches == {'finger_hole'}
    pt = _empty_pt_below_last_feature(tree)
    assert tree._tree.itemAt(pt) is None
    QTest.mouseClick(
        tree._tree.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        pt,
    )
    QApplication.processEvents()
    painted = _draw_sketches(overlay, camera)
    assert _peach_strokes(painted) == []
    assert overlay._selected_sketches == set()

    _click_row(tree, 'finger_hole')
    assert overlay._selected_sketches == {'finger_hole'}
    handle = _rollback_handle(tree)
    handle_pt = handle.rect().center()
    vp_pt = tree._tree.viewport().mapFromGlobal(handle.mapToGlobal(handle_pt))
    tree._clear_selection_if_empty(vp_pt)
    assert overlay._selected_sketches == {'finger_hole'}
    handle.mousePressEvent(None)
    assert tree.is_rollback_dragging is True
    assert overlay._selected_sketches == {'finger_hole'}
    bar_pt = _empty_pt_below_last_feature(tree)
    assert tree._tree.itemAt(bar_pt) is None
    QTest.mouseClick(
        tree._tree.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        bar_pt,
    )
    QApplication.processEvents()
    assert overlay._selected_sketches == {'finger_hole'}
    tree.finish_rollback_drag()

    overlay.deleteLater()
    vp.deleteLater()


def test_tree_selection_moves_no_camera_writes_nothing_and_respects_sketch_mode(
        qapp, monkeypatch):
    part = _square_part()
    other = Part(
        name='other',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @other.sketch(other.XZ_plane, name='other_xz')
    def other_xz(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='other_outline',
        )
        return sk

    other_xz()
    part._features.append(_feat(other, 'other_xz'))

    camera = OrbitCamera()
    overlay = SketchOverlay()
    vp = _host(qapp, part, overlay, camera)
    tree = vp._feature_tree_widget
    editor = QPlainTextEdit()
    editor.setPlainText('part = Part()\n')
    editor.text = editor.toPlainText
    vp._editor = editor

    def _chrome_undo_stack():
        return tree.chrome_undo

    window = SimpleNamespace(
        _viewport=vp,
        _last_part=part,
        _editor=editor,
        _gl=lambda: vp._gl_widget,
        _chrome_undo_stack=_chrome_undo_stack,
        _sketch_entry_session=None,
    )

    undo_before = list(getattr(part, '_undo_stack', ()))
    text_before = editor.toPlainText()
    vis_before = {f.name: bool(f.visible) for f in part.features}
    plane_before = plane_is_visible(part.XY_plane)
    cam = window._gl()._camera
    pose0 = read_pose(cam)

    _select_name(tree, 'square')
    assert read_pose(cam) == pose0
    assert window._editor.text() == text_before
    stack = window._chrome_undo_stack()
    if stack is not None:
        assert stack.kinds == ()
    assert list(getattr(part, '_undo_stack', ())) == undo_before
    assert {f.name: bool(f.visible) for f in part.features} == vis_before
    assert plane_is_visible(part.XY_plane) == plane_before

    set_plane_visible(part.XY_plane, False)
    assert plane_is_visible(part.XY_plane) is False
    painted = _draw_sketches(overlay, camera)
    assert len(_peach_strokes(painted)) == 4

    _clear_via_changed(tree)
    assert read_pose(cam) == pose0
    assert window._editor.text() == text_before
    if stack is not None:
        assert stack.kinds == ()
    assert list(getattr(part, '_undo_stack', ())) == undo_before

    sit = _feat(part, 'square')
    _sit(window, _placed_for(sit), monkeypatch)
    session = window._sketch_entry_session
    assert session is not None
    vis_copy = copy.deepcopy(session.visibility)
    cam_copy = session.camera
    _select_name(tree, 'other_xz')
    assert window._sketch_entry_session.visibility == vis_copy
    assert window._sketch_entry_session.camera == cam_copy
    painted = _draw_sketches(overlay, camera)
    assert _peach_strokes(painted) == []
    from kenforma.ui.theme import current_theme
    theme = current_theme()
    selected = sketch_color('selected')
    assert (selected.red(), selected.green(), selected.blue(),
            selected.alpha()) == theme.rgba8('selection', 230)
    dim = sketch_color('inactive')
    from kenforma.ui.theme import INACTIVE_SKETCH_ALPHA
    assert (dim.red(), dim.green(), dim.blue(), dim.alpha()) == (
        theme.rgba8('sketch_under_defined', INACTIVE_SKETCH_ALPHA))
    from kenforma.ui.sketch_entity_feedback import NORMAL_STROKE_WIDTH
    dimmed = _width_strokes(painted, NORMAL_STROKE_WIDTH, dim)
    assert len(dimmed) == 4

    camera.azimuth = 12.0
    orbited = read_pose(cam)
    set_plane_visible(part.XY_plane, True)
    restore_entry(window)
    assert read_pose(cam) == orbited
    assert orbited != cam_copy
    assert plane_is_visible(part.XY_plane) == vis_copy.planes.get(
        'XY_plane', vis_copy.planes.get(part.XY_plane.name))

    vp.clear_sketch_plane()
    overlay.deleteLater()
    vp.deleteLater()


def test_rollback_hides_sketches_below_the_bar(qapp):
    part = _mug_part()
    part.rollback_to('Handle')
    camera = _camera()
    overlay = SketchOverlay()
    vp = _host(qapp, part, overlay, camera)
    tree = vp._feature_tree_widget

    _select_name(tree, 'handle_profile')
    painted = _draw_sketches(overlay, camera)
    assert len(_peach_strokes(painted)) == 4

    _select_name(tree, 'finger_hole')
    painted = _draw_sketches(overlay, camera)
    assert _peach_strokes(painted) == []
    assert painted.strokes == []

    overlay.deleteLater()
    vp.deleteLater()


def test_sketch_with_no_frame_is_skipped(qapp):
    part = Part(
        name='ghost',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm
    sketch = Sketch(plane=SketchPlane.XY, units=part.units, name='ghost')
    sketch._plane = None
    sketch.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='ghost_outline',
    )

    class _Unplaceable:
        name = 'nope'
        plane = None
        value = 'nope'

    node = FeatureNode(
        name='ghost',
        kind='sketch',
        params={'plane_obj': _Unplaceable(), 'sketch': sketch},
    )
    node.visible = True
    part._features.append(node)
    assert sketch_frame_for_node(node) is None

    camera = _camera()
    overlay = SketchOverlay()
    vp = _host(qapp, part, overlay, camera)
    called = []

    def _boom(*_a, **_k):
        called.append(True)
        raise AssertionError('_sketch_z_offset was called')

    overlay._sketch_z_offset = _boom
    _select_name(vp._feature_tree_widget, 'ghost')
    painted = _draw_sketches(overlay, camera)
    assert painted.strokes == []
    assert called == []

    overlay.deleteLater()
    vp.deleteLater()


def test_edit_sketch_strokes_follow_solver_state(qapp):
    """QA1: Edit Sketch ink is fully / under / over, not a single active."""
    import inspect
    from kenforma.ui.sketch_constraint import OverlayLine
    from kenforma.ui.sketch_dof import DofSession
    from kenforma.ui.theme import current_theme

    src = inspect.getsource(SketchOverlay._draw_committed_entities)
    assert '_entity_pen_cache(None' not in src
    assert '_stroke_sketch' in src

    units = UnitSystem('mm', 'degree')
    zero = 0.0 * mm
    side = 40.0 * mm

    fully = Sketch(plane=SketchPlane.XY, units=units, name='fully')
    fa = fully.point(zero, zero, name='A')
    fb = fully.point(side, zero, name='B')
    fline = fully.line(fa, fb, name='L1')
    fully.constrain(
        fully.coincident(fa, fully.origin),
        fully.horizontal(fline),
        fully.length(fline) == side,
    )

    under = Sketch(plane=SketchPlane.XY, units=units, name='under')
    ua = under.point(zero, zero, name='A')
    ub = under.point(side, zero, name='B')
    under.line(ua, ub, name='L1')

    over = Sketch(plane=SketchPlane.XY, units=units, name='over')
    oa = over.point(zero, zero, name='A')
    ob = over.point(side, zero, name='B')
    over.line(oa, ob, name='L1')
    over.constrain(
        over.horizontal(over.get_entity('L1')),
        over.horizontal(over.get_entity('L1')),
    )

    def _key(sketch):
        session = DofSession(clock=lambda: 0.0)
        session.select_sketch(sketch)
        session.flush()
        overlay = SketchOverlay()
        overlay._dof_session = session
        item = OverlayLine(
            name='L1', start_name='A', end_name='B',
            start_uv=(0.0, 0.0), end_uv=(0.04, 0.0),
        )
        key = overlay._entity_color_key(sketch, item, suppressed=False)
        pen = overlay._entity_pen_cache(sketch, suppressed=False)(item)
        overlay.deleteLater()
        return key, pen.color()

    full_key, full_color = _key(fully)
    under_key, under_color = _key(under)
    over_key, over_color = _key(over)
    theme = current_theme()
    assert full_key == 'well_constrained'
    assert under_key == 'underconstrained'
    assert over_key == 'overconstrained'
    assert (full_color.red(), full_color.green(), full_color.blue()) == (
        theme.rgb8('sketch_fully_defined'))
    assert (under_color.red(), under_color.green(), under_color.blue()) == (
        theme.rgb8('sketch_under_defined'))
    assert (over_color.red(), over_color.green(), over_color.blue()) == (
        theme.rgb8('error'))
    assert full_color.getRgb()[:3] != under_color.getRgb()[:3]
