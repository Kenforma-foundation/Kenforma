"""
#3390 — unconsumed sketches stay drawn and pickable after Exit Sketch.

Through the real window route: create a sketch, draw, Exit Sketch.
Consumed sketches stay hidden. A user-set eye hide or show wins.
Display-marked and listed in QUICK_XVFB_EXTRA so hardware quick's
xvfb step runs the pixel pin.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                     # noqa: E402
from PyQt6.QtGui import QColor, QKeyEvent, QMouseEvent, QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget                # noqa: E402

from kenforma.ui.gl.camera import OrbitCamera                    # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow            # noqa: E402
from kenforma.ui.sketch_normal_to import (                       # noqa: E402
    look_pose_for_plane,
    write_pose_with_up,
)
from kenforma.ui.sketch_overlay import (                         # noqa: E402
    SketchOverlay, _build_projection, _project, sketch_color,
)
from kenforma.geometry.sketch_frame import sketch_plane_frame    # noqa: E402

pytestmark = pytest.mark.display

W, H = 800, 600

BLANK = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='blank')
"""

CONSUMED = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(profile, depth=8.0 * mm, name='Pad')
"""

UNCONSUMED = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk
"""

UNCONSUMED_CALLED = UNCONSUMED + "\nprofile()\n"

TWO_UNCONSUMED = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def keep(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='keep_outline',
    )
    return sk

@part.sketch(part.XY_plane)
def other(sk):
    sk.polyline(
        [(zero, zero), (20*mm, zero), (20*mm, 20*mm), (zero, 20*mm)],
        name='other_outline',
    )
    return sk
"""

TWO_XY = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def keep(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='keep_outline',
    )
    return sk
keep()

@part.sketch(part.XY_plane)
def rename_me(sk):
    sk.polyline(
        [(zero, zero), (20*mm, zero), (20*mm, 20*mm), (zero, 20*mm)],
        name='other_outline',
    )
    return sk
rename_me()
"""


class _LineRecorder:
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


class StubGL(QWidget):
    def __init__(self):
        super().__init__()
        self._overlay = SketchOverlay()
        self._camera = OrbitCamera()
        self._overlay.set_camera(self._camera)
        self._overlay.resize(W, H)
        pose = look_pose_for_plane(sketch_plane_frame('XY'), distance=0.12)
        if pose is not None:
            write_pose_with_up(self._camera, pose)
            self._camera.target[0] = 0.01
            self._camera.target[1] = 0.0
            self._camera.target[2] = 0.0

    def set_highlight_face(self, instance_idx, face=None):
        return True

    def clear_highlight_face(self):
        return None


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import QSettings

    settings_file = tmp_path / 'kenforma.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setenv('KENFORMA_REDUCE_MOTION', '1')
    w = KenformaMainWindow()
    _bind_stub_gl(w)
    yield w
    closing(w, destroy=True)


def _bind_stub_gl(window):
    stub = StubGL()
    window._viewport._gl_widget = stub
    stub._overlay._host_viewport = window._viewport
    return stub


def _overlay(window):
    return window._viewport._gl_widget._overlay


def _look_down(window):
    overlay = _overlay(window)
    camera = window._viewport._gl_widget._camera
    overlay.set_camera(camera)
    overlay.resize(W, H)
    part = getattr(window, '_last_part', None)
    if part is not None:
        overlay.load_part(part)
        window._viewport._part = part
    return overlay, camera


def _draw_line(window, start, end):
    session = window._viewport._draw_session
    assert session is not None
    session.press(start, (0.0, 0.0))
    session.move(end, (80.0, 60.0))
    stroke = session.release(end, (80.0, 60.0))
    assert stroke is not None and stroke.kind == 'line'
    window._viewport.sketchDrawn.emit(stroke)
    return stroke


def _strokes(overlay, camera):
    painter = _LineRecorder()
    overlay._draw_sketches(painter, _build_projection(camera, W, H), W, H)
    return painter.strokes


def _feat(part, kind='sketch'):
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') == kind:
            return feat
    return None


def test_exit_sketch_keeps_an_unconsumed_sketch_drawn_and_pickable(window):
    """Create sketch, draw, Exit Sketch — the stroke stays pickable."""
    window._editor.setText(BLANK)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_draw_mode is True
    _draw_line(window, (0.0, 0.0), (0.02, 0.0))
    assert window._editor.text().count('sk.line(') == 1
    window._exit_sketch()
    assert window._viewport.sketch_plane is None

    overlay, camera = _look_down(window)
    strokes = _strokes(overlay, camera)
    assert strokes
    segs = list(overlay._drawn_sketch_segments(
        _build_projection(camera, W, H), W, H))
    assert segs
    name, x1, y1, x2, y2 = segs[0]
    mid = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
    picked = overlay.pick_idle_sketch(mid[0], mid[1])
    assert picked == name
    assert window._viewport.pick_idle_sketch(mid[0], mid[1]) == name


def test_exit_sketch_keeps_a_consumed_sketch_hidden(window):
    window._editor.setText(CONSUMED)
    window._run_now()
    feat = _feat(window._last_part)
    assert feat is not None
    assert feat.visible is False
    window._sketch_on_standard('xy')
    window._finish_sketch_entry_camera()
    window._exit_sketch()
    overlay, camera = _look_down(window)
    feat = _feat(window._last_part)
    assert feat is not None
    assert feat.visible is False
    assert _strokes(overlay, camera) == []
    assert overlay.pick_idle_sketch(W / 2, H / 2) is None


def test_user_hide_of_an_unconsumed_sketch_survives_exit(window):
    window._editor.setText(UNCONSUMED_CALLED)
    window._run_now()
    overlay, camera = _look_down(window)
    feat = _feat(window._last_part)
    assert feat is not None
    assert feat.visible is True
    tree = window._viewport._feature_tree_widget
    tree._apply_visibility(feat, False, record=True)
    assert feat.visible is False
    window._sketch_on_standard('xy')
    window._finish_sketch_entry_camera()
    window._exit_sketch()
    overlay, camera = _look_down(window)
    feat = _feat(window._last_part)
    assert feat.visible is False
    assert _strokes(overlay, camera) == []


def test_user_show_of_a_consumed_sketch_survives_exit(window):
    window._editor.setText(CONSUMED)
    window._run_now()
    feat = _feat(window._last_part)
    tree = window._viewport._feature_tree_widget
    tree._apply_visibility(feat, True, record=True)
    assert feat.visible is True
    window._sketch_on_standard('xy')
    window._finish_sketch_entry_camera()
    window._exit_sketch()
    overlay, camera = _look_down(window)
    feat = _feat(window._last_part)
    assert feat.visible is True
    assert _strokes(overlay, camera)


def test_unconsumed_sketch_paints_normal_ink_after_exit(window):
    """T3: Exit leaves normal sketch colour, not dimmed, not sitting."""
    window._editor.setText(BLANK)
    window._sketch_on_standard('xy')
    _draw_line(window, (0.0, 0.0), (0.02, 0.0))
    window._exit_sketch()
    overlay, camera = _look_down(window)
    from kenforma.ui.sketch_overlay import set_plane_visible

    part = window._last_part
    if part is not None:
        for plane in (part.XY_plane, part.XZ_plane, part.YZ_plane):
            set_plane_visible(plane, False)
    overlay.set_sketch_relations_visible(False)
    assert overlay._active_frame is None
    strokes = _strokes(overlay, camera)
    assert strokes
    ink = sketch_color('underconstrained')
    dimmed = sketch_color('inactive')
    for _seg, pen in strokes:
        assert pen is not None
        assert _near(pen.color(), ink)
        assert pen.color().alpha() > 120
        assert pen.color().alpha() != dimmed.alpha()
    pixmap = QPixmap(W, H)
    pixmap.fill(QColor(16, 18, 24))
    overlay.render(pixmap)
    image = pixmap.toImage()
    found = 0
    for y in range(0, H, 2):
        for x in range(0, W, 2):
            color = image.pixelColor(x, y)
            if _near(color, ink):
                found += 1
    assert found >= 4


def _near(color, expected, slop=40):
    return (
        abs(color.red() - expected.red()) <= slop
        and abs(color.green() - expected.green()) <= slop
        and abs(color.blue() - expected.blue()) <= slop
        and color.alpha() > 20
    )


def _mouse(kind, x, y, button=Qt.MouseButton.LeftButton, buttons=None):
    if buttons is None:
        buttons = (
            Qt.MouseButton.LeftButton
            if kind != QEvent.Type.MouseButtonRelease
            else Qt.MouseButton.NoButton)
    pos = QPointF(float(x), float(y))
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def _assert_idle_visible(window):
    assert window._viewport.sketch_plane is None
    overlay, camera = _look_down(window)
    segs = list(overlay._drawn_sketch_segments(
        _build_projection(camera, W, H), W, H))
    assert segs
    return overlay, camera, segs


def _sit_and_draw(window, source=BLANK):
    window._editor.setText(source)
    if source != BLANK:
        window._run_now()
    window._sketch_on_standard('xy')
    window._finish_sketch_entry_camera()
    _draw_line(window, (0.0, 0.0), (0.02, 0.0))


def test_exit_button_keeps_idle_sketch_visible(window):
    _sit_and_draw(window)
    window._clear_sketch_on_plane()
    _assert_idle_visible(window)


def test_esc_then_exit_keeps_idle_sketch_visible(window):
    """Esc never leaves the sketch; the real exit still leaves it drawn."""
    _sit_and_draw(window)
    window._enter_sketch_select()
    setter = getattr(window._viewport, 'set_selected_overlay_lines', None)
    if callable(setter):
        setter(())
    esc = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Escape,
        Qt.KeyboardModifier.NoModifier)
    window.keyPressEvent(esc)
    assert window._viewport.sketch_plane is not None
    window._exit_sketch()
    _assert_idle_visible(window)


def test_confirm_corner_keeps_idle_sketch_visible(window):
    _sit_and_draw(window)
    window._confirm_corner()
    _assert_idle_visible(window)


def test_double_click_empty_exits_and_keeps_idle_sketch_visible(window):
    _sit_and_draw(window)
    window._enter_sketch_select()
    gl = window._viewport._gl_widget
    event = _mouse(QEvent.Type.MouseButtonDblClick, 8.0, 8.0)
    assert window._viewport.eventFilter(gl, event) is True
    _assert_idle_visible(window)


def test_switching_feature_exits_and_keeps_idle_sketch_visible(window):
    from kenforma.part import FeatureNode

    _sit_and_draw(window)
    part = window._last_part
    part._features.append(FeatureNode(
        name='Pad', kind='extrude', params={'sketch': 'other'}))
    window._on_feature_selected('Pad')
    assert window._viewport.sketch_plane is None
    _assert_idle_visible(window)


def test_click_to_select_uses_real_mouse_events(window):
    """T1: eventFilter press+release on a stroke selects; a 8 px drag does not."""
    _sit_and_draw(window)
    window._exit_sketch()
    overlay, camera, segs = _assert_idle_visible(window)
    name, x1, y1, x2, y2 = segs[0]
    mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    gl = window._viewport._gl_widget
    overlay.set_selected_sketches(())
    window._viewport.eventFilter(gl, _mouse(
        QEvent.Type.MouseButtonPress, mx, my))
    window._viewport.eventFilter(gl, _mouse(
        QEvent.Type.MouseButtonRelease, mx, my))
    assert name in (getattr(overlay, '_selected_sketches', set()) or set())

    overlay.set_selected_sketches(())
    window._viewport.eventFilter(gl, _mouse(
        QEvent.Type.MouseButtonPress, mx, my))
    window._viewport.eventFilter(gl, _mouse(
        QEvent.Type.MouseButtonRelease, mx + 8.0, my))
    assert name not in (getattr(overlay, '_selected_sketches', set()) or set())


def test_face_click_is_not_taken_as_idle_sketch(window):
    window._editor.setText(CONSUMED)
    window._run_now()
    overlay, camera = _look_down(window)
    gl = window._viewport._gl_widget
    overlay.set_selected_sketches(())
    window._viewport.eventFilter(gl, _mouse(
        QEvent.Type.MouseButtonPress, 12.0, 12.0))
    window._viewport.eventFilter(gl, _mouse(
        QEvent.Type.MouseButtonRelease, 12.0, 12.0))
    assert overlay.pick_idle_sketch(12.0, 12.0) is None
    assert not (getattr(overlay, '_selected_sketches', set()) or set())


def test_tree_and_viewport_show_hide(window):
    from kenforma.ui.context_menu import (
        IDLE_SKETCH, KEY_SKETCH_VISIBILITY, Target,
    )

    window._editor.setText(UNCONSUMED_CALLED)
    window._run_now()
    feat = _feat(window._last_part)
    tree = window._viewport._feature_tree_widget
    actions = {key: label for key, label in tree._context_actions(feat)}
    assert actions['hide'] == 'Hide'
    tree._toggle_visibility(feat, tree._eye_button_for(feat))
    overlay, camera = _look_down(window)
    assert feat.visible is False
    assert _strokes(overlay, camera) == []

    target = Target(IDLE_SKETCH, identifier=feat.name)
    rows = window._entries_for_target(target)
    assert any(getattr(row, 'key', '') == KEY_SKETCH_VISIBILITY for row in rows)
    hide_row = next(
        row for row in rows
        if getattr(row, 'key', '') == KEY_SKETCH_VISIBILITY)
    window._act_on_viewport_entry(hide_row, target)
    overlay, camera = _look_down(window)
    feat = _feat(window._last_part)
    assert feat.visible is True
    assert _strokes(overlay, camera)


def test_hide_survives_rename_of_peer_on_same_plane(window):
    window._editor.setText(TWO_XY)
    window._run_now()
    keep = _feat(window._last_part)
    assert keep.name == 'keep'
    tree = window._viewport._feature_tree_widget
    tree._apply_visibility(keep, False, record=True)
    rewritten = TWO_XY.replace('def rename_me', 'def other').replace(
        'rename_me()', 'other()')
    window._editor.setText(rewritten)
    window._run_now()
    keep = _feat(window._last_part)
    other = None
    for feat in window._last_part.features:
        if feat.kind == 'sketch' and feat.name == 'other':
            other = feat
    assert keep.visible is False
    assert other is not None and other.visible is True


def test_hide_survives_save_new_and_reopen(window, tmp_path):
    window._editor.setText(UNCONSUMED_CALLED)
    window._run_now()
    feat = _feat(window._last_part)
    tree = window._viewport._feature_tree_widget
    tree._apply_visibility(feat, False, record=True)
    path = tmp_path / 'hidden.kenforma'
    path.write_text(UNCONSUMED_CALLED, encoding='utf-8')
    window._file_path = path
    from kenforma.ui.sketch_normal_to import persist_user_sketch_visibility
    persist_user_sketch_visibility(window)
    window._file_path = None
    window._reset_document_tree_state()
    window._load_file(path)
    feat = _feat(window._last_part)
    assert feat is not None
    assert feat.visible is False
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera) == []


def test_consumer_delete_and_override_survive_rerun(window):
    window._editor.setText(CONSUMED)
    window._run_now()
    feat = _feat(window._last_part)
    assert feat.visible is False
    window._editor.setText(UNCONSUMED_CALLED)
    window._run_now()
    feat = _feat(window._last_part)
    assert feat.visible is True
    tree = window._viewport._feature_tree_widget
    tree._apply_visibility(feat, False, record=True)
    window._run_now()
    feat = _feat(window._last_part)
    assert feat.visible is False
    window._editor.setText(CONSUMED)
    window._run_now()
    feat = _feat(window._last_part)
    assert feat.visible is False


def test_hidden_sketch_is_not_pickable_while_row_selected(window):
    """N3: a hidden row must not stay pickable just because it is selected."""
    window._editor.setText(UNCONSUMED_CALLED)
    window._run_now()
    overlay, camera = _look_down(window)
    feat = _feat(window._last_part)
    overlay.set_selected_sketches((feat.name,))
    tree = window._viewport._feature_tree_widget
    tree._apply_visibility(feat, False, record=True)
    overlay, camera = _look_down(window)
    segs = list(overlay._drawn_sketch_segments(
        _build_projection(camera, W, H), W, H))
    assert segs == []
    assert overlay.pick_idle_sketch(W / 2, H / 2) is None


def test_exit_qaction_keeps_idle_sketch_visible(window):
    """QA2: the real Exit Sketch QAction."""
    _sit_and_draw(window)
    window._sketch_clear_action.trigger()
    _assert_idle_visible(window)


def test_ring_west_keeps_idle_sketch_visible(window):
    """QA2: ring-west is KEY_SKETCH_EXIT, the same exit as the confirm corner."""
    from kenforma.ui.context_menu import KEY_SKETCH_EXIT

    _sit_and_draw(window)
    slots = window._viewport_ring_entries()
    west = slots[6]
    assert getattr(west, 'key', '') == KEY_SKETCH_EXIT
    window._act_on_viewport_entry(west)
    _assert_idle_visible(window)


def test_enter_key_keeps_idle_sketch_visible(window):
    """QA2: Key_Return leaves the sketch and keeps it drawn."""
    _sit_and_draw(window)
    window._enter_sketch_select()
    event = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Return,
        Qt.KeyboardModifier.NoModifier)
    window.keyPressEvent(event)
    _assert_idle_visible(window)


def test_tree_context_menu_hide_and_show(window, monkeypatch):
    """QA2: Hide/Show through the tree's real context-menu dispatch."""
    from PyQt6.QtWidgets import QMenu

    window._editor.setText(UNCONSUMED_CALLED)
    window._run_now()
    feat = _feat(window._last_part)
    tree = window._viewport._feature_tree_widget
    item = tree._item_for_name(feat.name)
    assert item is not None
    pos = tree._tree.visualItemRect(item).center()

    def _exec_visibility(menu, *args, **kwargs):
        for act in menu.actions():
            if act.text() in ('Hide', 'Show'):
                return act
        return None

    monkeypatch.setattr(QMenu, 'exec', _exec_visibility)
    tree._on_context_menu(pos)
    feat = _feat(window._last_part)
    assert feat.visible is False
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera) == []
    tree._on_context_menu(pos)
    feat = _feat(window._last_part)
    assert feat.visible is True
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera)


def test_extrude_after_exit_hides_the_consumed_sketch(window):
    """QA2: sit, draw, Exit, append an extrude, F5 — consumed hides."""
    window._editor.setText(UNCONSUMED)
    window._run_now()
    window._sketch_on_standard('xy')
    window._finish_sketch_entry_camera()
    _draw_line(window, (0.0, 0.0), (0.02, 0.0))
    window._exit_sketch()
    _assert_idle_visible(window)
    text = window._editor.text()
    assert 'part.extrude(' not in text
    window._editor.setText(
        text.rstrip()
        + "\n\npart.extrude(profile, depth=8.0 * mm, name='Pad')\n")
    window._run_action.trigger()
    feat = _feat(window._last_part)
    assert feat is not None
    assert feat.visible is False
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera) == []


def test_hide_survives_write_file_and_reopen(window, tmp_path):
    """QA2: `_write_file` itself persists. Reopen in a fresh window, not New."""
    window._editor.setText(UNCONSUMED_CALLED)
    window._run_now()
    feat = _feat(window._last_part)
    tree = window._viewport._feature_tree_widget
    tree._apply_visibility(feat, False, record=True)
    path = tmp_path / 'hidden.kenforma'
    window._file_path = path
    err = window._write_file(path)
    assert err is None

    other = KenformaMainWindow()
    _bind_stub_gl(other)
    try:
        other._load_file(path)
        feat = _feat(other._last_part)
        assert feat is not None
        assert feat.visible is False
        overlay, camera = _look_down(other)
        assert _strokes(overlay, camera) == []
    finally:
        closing(other, destroy=True)


def test_hide_follows_the_body_when_a_sketch_is_inserted_above(window):
    """B4: hide A, insert a sketch on A's old line, F5 — A stays hidden."""
    before = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def keep(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='keep_outline',
    )
    return sk
keep()
"""
    after = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def other(sk):
    sk.polyline(
        [(zero, zero), (20*mm, zero), (20*mm, 20*mm), (zero, 20*mm)],
        name='other_outline',
    )
    return sk
other()

@part.sketch(part.XY_plane)
def keep(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='keep_outline',
    )
    return sk
keep()
"""
    from kenforma.ui.sketch_normal_to import sketch_identity

    window._editor.setText(before)
    window._run_now()
    keep = _feat(window._last_part)
    assert keep.name == 'keep'
    ident_keep = sketch_identity(keep, source=before, name='keep')
    tree = window._viewport._feature_tree_widget
    tree._apply_visibility(keep, False, record=True)
    window._editor.setText(after)
    window._run_action.trigger()
    keep = None
    other = None
    for feat in window._last_part.features:
        if feat.kind != 'sketch':
            continue
        if feat.name == 'keep':
            keep = feat
        elif feat.name == 'other':
            other = feat
    assert keep is not None and other is not None
    ident_other = sketch_identity(other, source=after, name='other')
    ident_keep_after = sketch_identity(keep, source=after, name='keep')
    assert ident_keep[0] == ident_other[0]
    assert ident_keep[0] != ident_keep_after[0]
    assert keep.visible is False
    assert other.visible is True


def test_undo_redo_of_extrude_restores_visibility(window):
    """T4: Ctrl+Z shows the consumed sketch again; Ctrl+Y hides it."""
    window._editor.setText(UNCONSUMED)
    window._run_now()
    window._sketch_on_standard('xy')
    window._finish_sketch_entry_camera()
    _draw_line(window, (0.0, 0.0), (0.02, 0.0))
    window._exit_sketch()
    _assert_idle_visible(window)
    before = window._editor.text()
    added = "\n\npart.extrude(profile, depth=8.0 * mm, name='Pad')\n"
    err = window._editor.replace_spans(
        [(len(before), len(before), '', added)],
        label='extrude',
        source_undo=getattr(window, '_source_undo', None),
    )
    assert err is None
    window._run_action.trigger()
    feat = _feat(window._last_part)
    assert feat is not None
    assert feat.visible is False
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera) == []

    assert window._apply_source_undo() is True
    assert 'part.extrude(' not in window._editor.text()
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera)

    assert window._apply_source_undo(redo=True) is True
    feat = _feat(window._last_part)
    assert feat is not None
    assert feat.visible is False
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera) == []


def test_hide_survives_edit_sketch_draw(window):
    """B5: hide A, Edit Sketch, draw, Exit — hide follows the new identity."""
    from kenforma.ui.sketch_normal_to import (
        sketch_identity, user_sketch_visibility,
    )

    window._editor.setText(UNCONSUMED_CALLED)
    window._run_now()
    feat = _feat(window._last_part)
    old_ident = sketch_identity(
        feat, source=window._editor.text(), name=feat.name)
    tree = window._viewport._feature_tree_widget
    tree._apply_visibility(feat, False, record=True)
    assert old_ident in window._viewport._user_sketch_visibility
    assert window._edit_feature(feat.name) is True
    window._finish_sketch_entry_camera()
    _draw_line(window, (0.0, 0.0), (0.02, 0.0))
    window._exit_sketch()
    feat = _feat(window._last_part)
    assert feat is not None
    assert feat.visible is False
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera) == []
    new_ident = sketch_identity(
        feat, source=window._editor.text(), name=feat.name)
    assert new_ident != old_ident
    store = user_sketch_visibility(window)
    assert store.get(new_ident) is False
    assert old_ident not in store


def test_show_of_consumed_survives_edit_sketch_draw(window):
    """B5: show a consumed sketch, Edit Sketch, draw, Exit — still shown."""
    from kenforma.ui.sketch_normal_to import (
        sketch_identity, user_sketch_visibility,
    )

    window._editor.setText(CONSUMED)
    window._run_now()
    feat = _feat(window._last_part)
    old_ident = sketch_identity(
        feat, source=window._editor.text(), name=feat.name)
    tree = window._viewport._feature_tree_widget
    tree._apply_visibility(feat, True, record=True)
    assert old_ident in window._viewport._user_sketch_visibility
    assert window._edit_feature(feat.name) is True
    window._finish_sketch_entry_camera()
    _draw_line(window, (0.0, 0.0), (0.02, 0.0))
    window._exit_sketch()
    feat = _feat(window._last_part)
    assert feat is not None
    assert feat.visible is True
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera)
    new_ident = sketch_identity(
        feat, source=window._editor.text(), name=feat.name)
    assert new_ident != old_ident
    store = user_sketch_visibility(window)
    assert store.get(new_ident) is True
    assert old_ident not in store


def _idle_tree_row(window, name='profile'):
    tree = window._viewport._feature_tree_widget
    row = tree.idle_row_named(name)
    assert row is not None, f'no idle tree row for {name!r}'
    return tree, row


def test_uncalled_sketch_has_a_tree_row_and_eye(window):
    """#3416: an unconsumed plane sketch is listed with an eye."""
    from kenforma.ui.scratchpad import SESSION_ONLY

    window._editor.setText(UNCONSUMED)
    window._run_now()
    tree, row = _idle_tree_row(window)
    assert row.visible is True
    eye = tree._eye_button_for(row)
    assert eye is not None
    assert SESSION_ONLY not in eye.toolTip()
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera)


def test_hide_then_show_via_tree_eye(window):
    """#3416: hide, then re-show via the tree eye."""
    window._editor.setText(UNCONSUMED)
    window._run_now()
    tree, row = _idle_tree_row(window)
    tree._toggle_visibility(row, tree._eye_button_for(row))
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera) == []
    tree, row = _idle_tree_row(window)
    assert row.visible is False
    tree._toggle_visibility(row, tree._eye_button_for(row))
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera)
    tree, row = _idle_tree_row(window)
    assert row.visible is True


def test_hide_then_show_via_show_all(window):
    """#3416: hide, then re-show via View ▸ Sketches Show All."""
    window._editor.setText(UNCONSUMED)
    window._run_now()
    tree, row = _idle_tree_row(window)
    tree._toggle_visibility(row, tree._eye_button_for(row))
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera) == []
    window._sketches_show_all_action.trigger()
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera)
    tree, row = _idle_tree_row(window)
    assert row.visible is True


def test_hide_survives_reopen_then_show_all(window, tmp_path):
    """#3416: hide, reopen, still hidden; Show All brings it back."""
    window._editor.setText(UNCONSUMED)
    window._run_now()
    tree, row = _idle_tree_row(window)
    tree._toggle_visibility(row, tree._eye_button_for(row))
    path = tmp_path / 'hidden.kenforma'
    window._file_path = path
    err = window._write_file(path)
    assert err is None

    other = KenformaMainWindow()
    _bind_stub_gl(other)
    try:
        other._load_file(path)
        tree, row = _idle_tree_row(other)
        assert row.visible is False
        overlay, camera = _look_down(other)
        assert _strokes(overlay, camera) == []
        other._sketches_show_all_action.trigger()
        overlay, camera = _look_down(other)
        assert _strokes(overlay, camera)
        tree, row = _idle_tree_row(other)
        assert row.visible is True
    finally:
        closing(other, destroy=True)


def test_fit_includes_an_unconsumed_sketch(window):
    """#3416: Fit frames an uncalled sketch that has no solid."""
    window._editor.setText(UNCONSUMED)
    window._run_now()
    bounds = window._fit_bounds_with_sketches()
    assert bounds is not None
    lo, hi = bounds
    assert hi[0] - lo[0] >= 0.03
    assert hi[1] - lo[1] >= 0.03


def test_view_menu_offers_one_sketches_toggle(window):
    from kenforma.ui.sketch_normal_to import SKETCHES_MENU_LABEL

    action = window._sketches_visible_action
    assert action.text() == SKETCHES_MENU_LABEL
    assert action.isCheckable() is True
    assert window._sketches_show_all_action is action
    assert window._sketches_hide_all_action is action
    window._editor.setText(UNCONSUMED)
    window._run_now()
    assert action.isChecked() is True
    action.trigger()
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera) == []
    assert action.isChecked() is False
    action.trigger()
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera)
    assert action.isChecked() is True


def test_retoggle_sketches_does_not_restore_per_sketch_eye(window):
    """QA2 nit: View ▸ Sketches off/on does not restore a prior eye hide."""
    window._editor.setText(TWO_UNCONSUMED)
    window._run_now()
    tree, row = _idle_tree_row(window, 'other')
    tree._toggle_visibility(row, tree._eye_button_for(row))
    overlay, camera = _look_down(window)
    mvp = _build_projection(camera, W, H)
    names = {seg[0] for seg in overlay._drawn_sketch_segments(mvp, W, H)}
    assert 'other' not in names
    assert 'keep' in names
    action = window._sketches_visible_action
    action.trigger()
    action.trigger()
    overlay, camera = _look_down(window)
    mvp = _build_projection(camera, W, H)
    names = {seg[0] for seg in overlay._drawn_sketch_segments(mvp, W, H)}
    assert names >= {'keep', 'other'}


def test_eye_hide_adds_no_undo_step(window):
    """Tree-eye hide stays outside chrome and Part undo."""
    window._editor.setText(UNCONSUMED)
    window._run_now()
    tree, row = _idle_tree_row(window)
    chrome = tree.chrome_undo
    part = window._last_part
    kinds = list(chrome.kinds)
    depth = list(part._undo_stack)
    tree._toggle_visibility(row, tree._eye_button_for(row))
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera) == []
    assert list(chrome.kinds) == kinds
    assert list(part._undo_stack) == depth


def test_show_all_leaves_a_consumed_feature_sketch_hidden(window):
    """A3: Show All must not force a consumed feature sketch visible."""
    from kenforma.ui.sketch_normal_to import (
        override_for_sketch,
        user_sketch_visibility,
    )

    window._editor.setText(CONSUMED)
    window._run_now()
    feat = _feat(window._last_part)
    assert feat is not None
    assert feat.visible is False
    window._sketches_show_all_action.trigger()
    feat = _feat(window._last_part)
    assert feat.visible is False
    assert override_for_sketch(window, feat) is None
    assert user_sketch_visibility(window) == {}
    overlay, camera = _look_down(window)
    assert _strokes(overlay, camera) == []


def test_fit_to_view_moves_the_camera(window):
    """A4: Fit through ``_fit_to_view`` must move target and distance."""
    import numpy as np

    window._editor.setText(UNCONSUMED)
    window._run_now()
    stub = window._viewport._gl_widget
    cam = stub._camera
    cam.target = np.array([8.0, 7.0, 6.0], dtype=float)
    cam.distance = 15.0
    before_target = tuple(float(v) for v in cam.target)
    before_distance = float(cam.distance)

    def fit_bounds(lo, hi):
        cam.fit(lo, hi, margin=2.2, min_span=0.005)
        return True

    stub.fit_bounds = fit_bounds
    stub.fit_scene = lambda: False
    stub.scene_bounds = lambda: None
    window._fit_to_view()
    after_target = tuple(float(v) for v in cam.target)
    after_distance = float(cam.distance)
    assert after_target != before_target
    assert after_distance != before_distance


def _kind_source(name, body):
    return f"""\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')

@part.sketch(part.XY_plane)
def {name}(sk):
{body}
    return sk

{name}()
"""


_KIND_BODIES = {
    'arc_sk': """\
    c = sk.point(20.0 * mm, 20.0 * mm, name='C')
    sk.arc(c, 8.0 * mm, 0.0, 180.0)
""",
    'ellipse_sk': """\
    c = sk.point(20.0 * mm, 20.0 * mm, name='C')
    sk.ellipse(c, 12.0 * mm, 6.0 * mm, 0.0)
""",
    'spline_sk': """\
    sk.curve_points([
        (0.0 * mm, 40.0 * mm),
        (10.0 * mm, 45.0 * mm),
        (20.0 * mm, 40.0 * mm),
    ])
""",
    'slot_sk': """\
    a = sk.point(40.0 * mm, 10.0 * mm, name='SA')
    b = sk.point(60.0 * mm, 10.0 * mm, name='SB')
    p1 = sk.point(40.0 * mm, 14.0 * mm, name='P1')
    p2 = sk.point(60.0 * mm, 14.0 * mm, name='P2')
    p3 = sk.point(60.0 * mm, 6.0 * mm, name='P3')
    p4 = sk.point(40.0 * mm, 6.0 * mm, name='P4')
    sk.line(p4, p3)
    sk.line(p2, p1)
    sk.arc(a, 4.0 * mm, 90.0, 180.0)
    sk.arc(b, 4.0 * mm, -90.0, 180.0)
""",
    'point_sk': """\
    sk.point(15.0 * mm, 12.0 * mm, name='P')
""",
}

# UV metres on the curve itself — not segs[0], not a centre cross, not a wall.
_KIND_CLICK_UV = {
    'arc_sk': (0.020, 0.028),      # top of the 180° arc
    'ellipse_sk': (0.032, 0.020),  # +major-axis vertex
    'spline_sk': (0.010, 0.045),   # middle interpolation node
    'slot_sk': (0.036, 0.010),     # left cap apex (slot arc end)
    'point_sk': (0.015, 0.012),
}

# Families whose segment loops must be skipped for the miss proof.
# Slot also drops _arcs: the cap is stroked twice (arc + stadium).
# Lines stay, so a wall click would still pass that proof.
_KIND_SKIP = {
    'arc_sk': ('arc',),
    'ellipse_sk': ('ellipse',),
    'spline_sk': ('spline',),
    'slot_sk': ('slot', 'arc'),
    'point_sk': ('point',),
}


def _screen_of_uv(camera, u, v):
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_draw import world_from_uv
    import numpy as np

    world = world_from_uv(sketch_plane_frame('XY'), float(u), float(v))
    screen = _project(np.array(world), _build_projection(camera, W, H), W, H)
    assert screen is not None
    return float(screen[0]), float(screen[1])


def _pick_without_kinds(overlay, x, y, skip):
    """``pick_idle_sketch`` with the named segment families suppressed."""
    from kenforma.ui import sketch_normal_to as snt

    orig = overlay._sketch_screen_segments
    orig_slots = snt._slot_centres
    skip = frozenset(skip)

    def wrapped(name, sketch, frame, mvp, w, h):
        saved = {}
        try:
            if 'arc' in skip:
                saved['_arcs'] = sketch._arcs
                sketch._arcs = {}
            if 'ellipse' in skip:
                saved['_ellipses'] = sketch._ellipses
                sketch._ellipses = {}
            if 'spline' in skip:
                saved['_curves'] = sketch._curves
                sketch._curves = {}
            if 'point' in skip:
                saved['_points'] = sketch._points
                sketch._points = {}
            if 'slot' in skip:
                snt._slot_centres = lambda _sk: []
            yield from orig(name, sketch, frame, mvp, w, h)
        finally:
            for attr, val in saved.items():
                setattr(sketch, attr, val)
            snt._slot_centres = orig_slots

    overlay._sketch_screen_segments = wrapped
    try:
        return overlay.pick_idle_sketch(x, y)
    finally:
        overlay._sketch_screen_segments = orig


def test_idle_pick_covers_each_entity_kind_on_its_own_sketch(window):
    """A2: click the curve itself. Miss when that kind's picking is off."""
    for name, body in _KIND_BODIES.items():
        window._editor.setText(_kind_source(name, body))
        window._run_now()
        overlay, camera = _look_down(window)
        mvp = _build_projection(camera, W, H)
        segs = list(overlay._drawn_sketch_segments(mvp, W, H))
        assert segs, f'{name} emitted no pick segments'
        assert {seg[0] for seg in segs} == {name}
        sx, sy = _screen_of_uv(camera, *_KIND_CLICK_UV[name])
        assert overlay.pick_idle_sketch(sx, sy) == name, (
            f'{name} was not pickable on its curve')
        assert _pick_without_kinds(overlay, sx, sy, _KIND_SKIP[name]) is None, (
            f'{name} still picked with { _KIND_SKIP[name] } disabled')


def test_unconnected_half_arcs_do_not_grow_pickable_stadium_walls(window):
    """A3: empty space between two free semicircles is not a slot pick."""
    src = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')

@part.sketch(part.XY_plane)
def profile(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(80.0 * mm, 80.0 * mm, name='B')
    sk.arc(a, 5.0 * mm, 0.0, 180.0)
    sk.arc(b, 5.0 * mm, 0.0, 180.0)
    return sk

profile()
"""
    window._editor.setText(src)
    window._run_now()
    overlay, camera = _look_down(window)
    mvp = _build_projection(camera, W, H)
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_draw import world_from_uv
    import numpy as np

    mid = world_from_uv(sketch_plane_frame('XY'), 0.04, 0.04)
    screen = _project(np.array(mid), mvp, W, H)
    assert screen is not None
    assert overlay.pick_idle_sketch(screen[0], screen[1]) is None


def test_origin_click_does_not_pick_an_idle_sketch(window):
    """B1: the origin mark is not an idle-sketch pick target."""
    window._editor.setText(_kind_source('point_sk', _KIND_BODIES['point_sk']))
    window._run_now()
    overlay, camera = _look_down(window)
    mvp = _build_projection(camera, W, H)
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_draw import world_from_uv
    import numpy as np

    origin = world_from_uv(sketch_plane_frame('XY'), 0.0, 0.0)
    screen = _project(np.array(origin), mvp, W, H)
    assert screen is not None
    assert overlay.pick_idle_sketch(screen[0], screen[1]) is None
