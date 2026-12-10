"""Sketch Fillet / Chamfer on a window: dialog, one undo."""

import math
from pathlib import Path

import pytest
from ._qt import require_editor_qt
from ._ui_window import closing
require_editor_qt()
from PyQt6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt  # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent              # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.sketch_constraint import (                 # noqa: E402
    OverlayLine, OverlayPoint, overlay_entities)
from kenforma.ui.sketch_corner import (                     # noqa: E402
    CornerPlan, preview_d1_anchor, preview_d2_anchor, prompt_for)
from kenforma.ui.sketch_corner_dialog import (              # noqa: E402
    SketchCornerDialog, _ANGLE, _EQUAL, _TWO)
from kenforma.ui.sketch_on_plane import place_on_standard   # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay, sketch_color  # noqa: E402
from kenforma.ui.statusbar import KenformaStatusBar         # noqa: E402
from tests.test_ui_sketch_corner import RECT                # noqa: E402

pytestmark = pytest.mark.display
_OVERSIZE = (
    "Line 'L2' cannot take a 25 mm chamfer; the longest chamfer on 'L2' "
    "is 20 mm. Change the size or pick another corner.")
_OVERSIZE_FILLET = _OVERSIZE.replace('chamfer', 'fillet')

@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])

def _window(tmp_path, monkeypatch):
    store = QSettings(str(tmp_path / 'kenforma.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    window = KenformaMainWindow()
    window.resize(800, 600)
    window._last_part = object()
    window._run_now = lambda: None
    return window

def _lines(*names):
    found = [item for item in overlay_entities(RECT, place_on_standard('xy'))
             if isinstance(item, OverlayLine)]
    return tuple(item for item in found if not names or item.name in names)

def _entities(*names):
    found = overlay_entities(RECT, place_on_standard('xy'))
    return tuple(item for item in found if not names or item.name in names)

def _mid(line):
    return (
        (line.start_uv[0] + line.end_uv[0]) / 2.0,
        (line.start_uv[1] + line.end_uv[1]) / 2.0,
    )

def _status(window):
    return window._statusbar._msg_label.text()

def _sit_empty(window):
    window._editor.setText(RECT)
    window._sketch_on_standard('xy')
    if window._viewport._sketch_overlay() is None:
        gl = getattr(window._viewport, '_gl_widget', None) or type('GL', (), {})()
        window._viewport._gl_widget = gl
        gl._overlay = SketchOverlay()
    window._viewport.set_overlay_lines(_entities())
    window._viewport.set_selected_overlay_lines(())
    window._viewport._last_menu_overlay = None

def _track_writes(window):
    writes, real = [], window._editor.replace_spans
    window._editor.replace_spans = (
        lambda edits, *, label, source_undo=None: (
            writes.append(label) or real(
                edits, label=label, source_undo=source_undo)))
    return writes

def test_fillet_writes_one_undo(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        window._editor.setText(RECT)
        window._sketch_on_standard('xy')
        if window._viewport._sketch_overlay() is None:
            gl = getattr(window._viewport, '_gl_widget', None) or type('GL', (), {})()
            window._viewport._gl_widget = gl
            gl._overlay = SketchOverlay()
        window._viewport.set_overlay_lines(_lines())
        window._viewport.set_selected_overlay_lines(_lines('L1', 'L2'))
        window._ask_sketch_corner = (
            lambda **_k: CornerPlan(kind='fillet', distance_m=0.005))
        writes, real = [], window._editor.replace_spans
        window._editor.replace_spans = (
            lambda edits, *, label, source_undo=None: (
                writes.append(label) or real(
                    edits, label=label, source_undo=source_undo)))
        window._start_sketch_corner('fillet')
        assert writes == ['Fillet L1 / L2 radius 5.0 * mm.']
        assert 'sk.fillet(L1, L2, 5.0 * mm)' in window._editor.text()
        window._refresh_undo_redo_actions()
        window._undo_action.trigger()
        assert window._editor.text() == RECT
    finally:
        closing(window, destroy=True)

def test_empty_selection_arms_fillet_without_error(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit_empty(window)
        window._start_sketch_corner('fillet')
        assert window._viewport.corner_kind == 'fillet'
        assert _status(window) == prompt_for('fillet')
        assert not _status(window).startswith('✗')
        assert window._editor.text() == RECT
        assert dict(window._sketch_tool_actions)['auto'].isChecked() is False
    finally:
        closing(window, destroy=True)

def test_vertex_click_opens_dialog_and_ok_is_one_undo(
        qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit_empty(window)
        window._ask_sketch_corner = (
            lambda **_k: CornerPlan(kind='fillet', distance_m=0.005))
        writes = _track_writes(window)
        window._start_sketch_corner('fillet')
        vertex = next(
            item for item in window._viewport.overlay_entities
            if isinstance(item, OverlayPoint) and item.name == 'B')
        window._viewport.pick_overlay_corner(vertex.uv)
        assert writes == ['Fillet L1 / L2 radius 5.0 * mm.']
        assert 'sk.fillet(L1, L2, 5.0 * mm)' in window._editor.text()
        assert window._viewport.corner_kind is None
        assert _status(window) == 'Fillet L1 / L2 radius 5.0 * mm.'
        window._refresh_undo_redo_actions()
        window._undo_action.trigger()
        assert window._editor.text() == RECT
    finally:
        closing(window, destroy=True)

def test_two_meeting_lines_open_dialog_and_ok_is_one_undo(
        qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit_empty(window)
        window._ask_sketch_corner = (
            lambda **_k: CornerPlan(kind='fillet', distance_m=0.005))
        writes = _track_writes(window)
        window._start_sketch_corner('fillet')
        l1, l2 = (
            next(item for item in window._viewport.overlay_entities
                 if isinstance(item, OverlayLine) and item.name == name)
            for name in ('L1', 'L2'))
        window._viewport.pick_overlay_corner(_mid(l1))
        assert window._viewport.corner_kind == 'fillet'
        assert writes == []
        assert _status(window) == prompt_for('fillet', 1)
        window._viewport.pick_overlay_corner(_mid(l2))
        assert writes == ['Fillet L1 / L2 radius 5.0 * mm.']
        assert 'sk.fillet(L1, L2, 5.0 * mm)' in window._editor.text()
        assert _status(window) == 'Fillet L1 / L2 radius 5.0 * mm.'
        window._refresh_undo_redo_actions()
        window._undo_action.trigger()
        assert window._editor.text() == RECT
    finally:
        closing(window, destroy=True)

def test_two_lines_that_do_not_meet_stay_armed(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit_empty(window)
        window._ask_sketch_corner = lambda **_k: None
        window._start_sketch_corner('fillet')
        l1, l3 = (
            next(item for item in window._viewport.overlay_entities
                 if isinstance(item, OverlayLine) and item.name == name)
            for name in ('L1', 'L3'))
        window._viewport.pick_overlay_corner(_mid(l1))
        window._viewport.pick_overlay_corner(_mid(l3))
        assert window._viewport.corner_kind == 'fillet'
        assert _status(window).startswith('✗')
        assert 'do not meet' in _status(window)
        assert window._editor.text() == RECT
        assert window._viewport.corner_picks[0].name == 'L1'
    finally:
        closing(window, destroy=True)

def test_esc_cancels_armed_fillet_without_writing(
        qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit_empty(window)
        window._start_sketch_corner('fillet')
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._editor.text() == RECT
        assert window._viewport.corner_kind is None
        assert window._viewport.sketch_plane is not None
        assert window._viewport.sketch_tool == 'select'
    finally:
        closing(window, destroy=True)

def test_dialog_cancel_replaces_the_armed_prompt(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit_empty(window)
        window._ask_sketch_corner = lambda **_k: None
        window._start_sketch_corner('fillet')
        vertex = next(
            item for item in window._viewport.overlay_entities
            if isinstance(item, OverlayPoint) and item.name == 'B')
        window._viewport.pick_overlay_corner(vertex.uv)
        assert window._viewport.corner_kind is None
        assert _status(window) == 'Select. The sketch stays up.'
        assert window._editor.text() == RECT
        assert prompt_for('fillet') not in _status(window)
    finally:
        closing(window, destroy=True)

def test_right_click_line_seeds_the_session(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit_empty(window)
        line = next(
            item for item in _entities()
            if isinstance(item, OverlayLine) and item.name == 'L1')
        window._viewport._last_menu_overlay = line
        window._start_sketch_corner('fillet')
        assert window._viewport.corner_kind == 'fillet'
        assert [item.name for item in window._viewport.corner_picks] == ['L1']
        assert _status(window) == prompt_for('fillet', 1)
        assert window._editor.text() == RECT
    finally:
        closing(window, destroy=True)

def test_preselected_lines_that_do_not_meet_refuse_and_clear(
        qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit_empty(window)
        window._viewport.set_selected_overlay_lines(_lines('L1', 'L3'))
        window._start_sketch_corner('fillet')
        assert _status(window).startswith('✗')
        assert 'do not meet' in _status(window)
        assert window._viewport.selected_overlay_lines == ()
        assert window._editor.text() == RECT
        assert window._viewport.corner_kind == 'fillet'
    finally:
        closing(window, destroy=True)

def test_corner_and_smart_dimension_cannot_both_be_armed(
        qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit_empty(window)
        assert window._start_smart_dimension() is True
        assert window._viewport.smart_dimension is True
        assert window._viewport.corner_kind is None
        assert window._viewport._corner_session is None
        window._start_sketch_corner('fillet')
        assert window._viewport.corner_kind == 'fillet'
        assert window._viewport._corner_session is not None
        assert window._viewport.smart_dimension is False
        assert window._start_smart_dimension() is True
        assert window._viewport.smart_dimension is True
        assert window._viewport.corner_kind is None
        assert window._viewport._corner_session is None
    finally:
        closing(window, destroy=True)

def test_right_click_while_armed_cancels_like_esc(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit_empty(window)
        window._start_sketch_corner('fillet')
        menus = []
        window._viewport.viewport_menu_requested.connect(menus.append)
        window._viewport._right_phase = 'pending'
        window._viewport._right_press = QPoint(20, 20)
        event = QMouseEvent(
            QEvent.Type.MouseButtonRelease, QPointF(20.0, 20.0),
            Qt.MouseButton.RightButton, Qt.MouseButton.RightButton,
            Qt.KeyboardModifier.NoModifier)
        assert window._viewport._right_button_event(event) is True
        assert menus == []
        assert window._editor.text() == RECT
        assert window._viewport.corner_kind is None
        assert window._viewport.sketch_plane is not None
        assert window._viewport.sketch_tool == 'select'
        assert _status(window) == 'Select. The sketch stays up.'
    finally:
        closing(window, destroy=True)

def test_right_click_vertex_still_opens_dialog(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit_empty(window)
        vertex = next(
            item for item in _entities()
            if isinstance(item, OverlayPoint) and item.name == 'B')
        window._viewport._last_menu_overlay = vertex
        window._ask_sketch_corner = (
            lambda **_k: CornerPlan(kind='fillet', distance_m=0.005))
        writes = _track_writes(window)
        window._start_sketch_corner('fillet')
        assert window._viewport.corner_kind is None
        assert writes == ['Fillet L1 / L2 radius 5.0 * mm.']
        assert 'sk.fillet(L1, L2, 5.0 * mm)' in window._editor.text()
    finally:
        closing(window, destroy=True)

def test_chamfer_and_fillet_oversize_and_second_unit(qapp):
    l1, l2 = _lines('L1', 'L2')
    chamfer = SketchCornerDialog(
        None, kind='chamfer', distance_m=0.003, unit='mm', walls=(l1, l2))
    fillet = SketchCornerDialog(
        None, kind='fillet', distance_m=0.005, unit='mm', walls=(l1, l2))
    try:
        ok_c = chamfer._buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert chamfer._first_caption.text() == 'Distance 1 (mm)'
        assert chamfer._second.isHidden() is True
        assert chamfer._second_caption.isHidden() is True
        chamfer._mode.setCurrentText(_TWO)
        assert chamfer._second.isHidden() is False
        assert chamfer._second_caption.text() == 'Distance 2 (mm)'
        chamfer._mode.setCurrentText(_ANGLE)
        assert chamfer._second.isHidden() is False
        assert chamfer._second_caption.text() == 'Angle (°)'
        chamfer._mode.setCurrentText(_EQUAL)
        assert chamfer._second.isHidden() is True
        assert chamfer._second_caption.isHidden() is True
        chamfer._mode.setCurrentText(_TWO)
        chamfer._distance.setValue(25.0)
        chamfer._second.setValue(25.0)
        assert ok_c.isEnabled() is False and chamfer._limit.text() == _OVERSIZE
        chamfer._distance.setValue(3.0)
        chamfer._second.setValue(3.0)
        assert ok_c.isEnabled() is True
        ok_f = fillet._buttons.button(QDialogButtonBox.StandardButton.Ok)
        fillet._distance.setValue(25.0)
        assert ok_f.isEnabled() is False and fillet._limit.text() == _OVERSIZE_FILLET
        fillet._distance.setValue(5.0)
        assert ok_f.isEnabled() is True
    finally:
        chamfer.deleteLater()
        fillet.deleteLater()

def test_run_ok_does_not_overwrite_a_held_error(qapp):
    bar = KenformaStatusBar()
    bar.show_error("Line 'L0' already exists in sketch")
    result = type('R', (), {
        'errors': [], 'warnings': [], 'assembly_solve_result': None,
        'sketch_results': [], 'run_time': 0.01, 'classification': None,
    })()
    bar.update_from_result(result)
    assert "already exists" in bar._msg_label.text() != 'OK'
    bar.update_from_result(result)
    assert bar._msg_label.text() == 'OK'
    bar.deleteLater()


def test_chamfer_flip_swaps_d1_wall(qapp):
    l1, l2 = _lines('L1', 'L2')
    changes = []
    chamfer = SketchCornerDialog(
        None, kind='chamfer', distance_m=0.003, unit='mm', walls=(l1, l2),
        on_change=changes.append)
    fillet = SketchCornerDialog(
        None, kind='fillet', distance_m=0.005, unit='mm', walls=(l1, l2))
    try:
        assert chamfer._flip.objectName() == 'chamferFlip'
        assert chamfer._flip.text() == 'Flip'
        assert chamfer._flip.isHidden() is True
        assert fillet._flip is None
        chamfer._mode.setCurrentText(_TWO)
        assert chamfer._flip.isHidden() is False
        assert chamfer.plan().flip is False
        d1_a = preview_d1_anchor(l1, l2, chamfer.plan())
        d2_a = preview_d2_anchor(l1, l2, chamfer.plan())
        assert d1_a is not None
        assert abs(d1_a[1] - 0.0) < 1e-9
        assert d2_a is not None
        assert abs(d2_a[0] - 0.040) < 1e-9
        changes.clear()
        chamfer._flip.setChecked(True)
        assert chamfer.plan().flip is True
        assert changes and changes[-1].flip is True
        d1_b = preview_d1_anchor(l1, l2, chamfer.plan())
        d2_b = preview_d2_anchor(l1, l2, chamfer.plan())
        assert d1_b is not None
        assert abs(d1_b[0] - 0.040) < 1e-9
        assert d2_b is not None
        assert abs(d2_b[1] - 0.0) < 1e-9
        chamfer._mode.setCurrentText(_EQUAL)
        assert chamfer._flip.isHidden() is True
        chamfer._mode.setCurrentText(_ANGLE)
        assert chamfer._flip.isHidden() is False
    finally:
        chamfer.deleteLater()
        fillet.deleteLater()


def test_corner_preview_uses_preview_colours(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        window._editor.setText(RECT)
        window._sketch_on_standard('xy')
        if window._viewport._sketch_overlay() is None:
            gl = getattr(window._viewport, '_gl_widget', None) or type('GL', (), {})()
            window._viewport._gl_widget = gl
            gl._overlay = SketchOverlay()
        window._viewport.set_overlay_lines(_lines())
        window._viewport.set_selected_overlay_lines(_lines('L1', 'L2'))
        overlay = window._viewport._sketch_overlay()
        seen = {}

        def ask(**_kwargs):
            seen['corner'] = overlay.corner_preview()
            seen['offset'] = overlay.offset_preview
            return None

        window._ask_sketch_corner = ask
        window._start_sketch_corner('chamfer')
        kept, cut, _d1, _d2 = seen['corner']
        assert kept and cut
        assert seen['offset'] == ()
        assert overlay.offset_preview == ()
        cleared_kept, cleared_cut, cleared_d1, cleared_d2 = overlay.corner_preview()
        assert cleared_kept == ()
        assert cleared_cut == ()
        assert cleared_d1 is None
        assert cleared_d2 is None
    finally:
        closing(window, destroy=True)


def test_corner_preview_paint_colours(qapp):
    import numpy as np
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_dimension import dimension_halo_rgba
    from kenforma.ui.sketch_dimension_paint import _HALO_OFFSETS
    from kenforma.ui.sketch_draw import world_from_uv
    from kenforma.ui.sketch_overlay import SketchOverlay, _build_projection, _project
    from kenforma.ui.sketch_trim_preview import REMOVE_STROKE_WIDTH

    class _Recorder:
        def __init__(self):
            self._pen = None
            self.lines = []
            self.texts = []

        def setPen(self, pen):
            self._pen = pen

        def setBrush(self, *_args):
            return None

        def setFont(self, *_args):
            return None

        def font(self):
            from PyQt6.QtGui import QFont
            return QFont()

        def drawLine(self, *args):
            if len(args) == 4:
                x1, y1, x2, y2 = args
            elif len(args) == 2:
                start, end = args
                x1, y1, x2, y2 = start.x(), start.y(), end.x(), end.y()
            else:
                line = args[0]
                x1, y1, x2, y2 = line.x1(), line.y1(), line.x2(), line.y2()
            self.lines.append((self._pen, float(x1), float(y1), float(x2), float(y2)))

        def drawPolyline(self, poly):
            # A kept chain is one polyline (#4334 FU-1); record each chord.
            pts = [(p.x(), p.y()) for p in poly]
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                self.drawLine(x1, y1, x2, y2)

        def drawText(self, *args):
            self.texts.append((self._pen, args[-1] if args else ''))

    class _PaintCamera:
        def __init__(self):
            import numpy as np
            self._pos = np.array([0.02, -0.12, 0.16], dtype=np.float64)
            self.target = np.array([0.02, 0.0, 0.0], dtype=np.float64)
            self.fov = 35.0
            self.distance = 0.22

        def position(self):
            return self._pos

    def _rgba(pen):
        color = pen.color()
        return (color.red(), color.green(), color.blue(), color.alpha())

    overlay = SketchOverlay()
    overlay.resize(400, 300)
    try:
        overlay.set_camera(_PaintCamera())
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        overlay.set_corner_preview(
            (((0.0, 0.0), (0.037, 0.0)),),
            cut=(((0.040, 0.0), (0.037, 0.0)),),
            d1=(0.0385, 0.0),
            d2=((0.040, 0.0015), 'D2'),
        )
        painter = _Recorder()
        mvp = _build_projection(overlay._camera, overlay.width(), overlay.height())
        overlay._draw_corner_preview(painter, mvp, overlay.width(), overlay.height())
        remove = (
            sketch_color('trim_remove').red(), sketch_color('trim_remove').green(),
            sketch_color('trim_remove').blue(), sketch_color('trim_remove').alpha())
        selected = (
            sketch_color('selected').red(), sketch_color('selected').green(),
            sketch_color('selected').blue(), sketch_color('selected').alpha())
        active = (
            sketch_color('active').red(), sketch_color('active').green(),
            sketch_color('active').blue(), sketch_color('active').alpha())
        under = (
            sketch_color('underconstrained').red(),
            sketch_color('underconstrained').green(),
            sketch_color('underconstrained').blue(),
            sketch_color('underconstrained').alpha())
        frame = overlay._active_frame
        width, height = overlay.width(), overlay.height()

        def _px(uv):
            world = world_from_uv(frame, float(uv[0]), float(uv[1]))
            spot = _project(np.array(world), mvp, width, height)
            assert spot is not None
            return spot

        cut_a, cut_b = _px((0.040, 0.0)), _px((0.037, 0.0))
        kept_a, kept_b = _px((0.0, 0.0)), _px((0.037, 0.0))

        def _same_span(x1, y1, x2, y2, first, second, tol=0.5):
            return (
                (math.hypot(x1 - first[0], y1 - first[1]) <= tol
                 and math.hypot(x2 - second[0], y2 - second[1]) <= tol)
                or (math.hypot(x1 - second[0], y1 - second[1]) <= tol
                    and math.hypot(x2 - first[0], y2 - first[1]) <= tol))

        remove_spans = [
            (x1, y1, x2, y2)
            for pen, x1, y1, x2, y2 in painter.lines
            if _rgba(pen) == remove and pen.widthF() == REMOVE_STROKE_WIDTH]
        assert remove_spans
        for span in remove_spans:
            assert _same_span(*span, cut_a, cut_b)
        for pen, x1, y1, x2, y2 in painter.lines:
            if _same_span(x1, y1, x2, y2, kept_a, kept_b):
                assert not (
                    _rgba(pen) == remove
                    and pen.widthF() == REMOVE_STROKE_WIDTH)
        line_colours = [_rgba(pen) for pen, _x1, _y1, _x2, _y2 in painter.lines]
        assert selected in line_colours
        assert active not in line_colours
        assert under not in line_colours
        captions = [text for _pen, text in painter.texts]
        assert 'D1' in captions
        assert 'D2' in captions
        halo = dimension_halo_rgba()
        for caption in ('D1', 'D2'):
            group = [pen for pen, text in painter.texts if text == caption]
            assert len(group) == len(_HALO_OFFSETS) + 1
            for pen in group[:len(_HALO_OFFSETS)]:
                assert _rgba(pen) == halo
            assert _rgba(group[-1]) == selected
    finally:
        overlay.deleteLater()


def test_chamfer_mode_keeps_dialog_size_and_ok(qapp):
    from PyQt6.QtCore import QPoint
    l1, l2 = _lines('L1', 'L2')
    chamfer = SketchCornerDialog(
        None, kind='chamfer', distance_m=0.003, unit='mm', walls=(l1, l2))
    try:
        chamfer.show()
        qapp.processEvents()
        sizes = []
        oks = []
        for mode in (_EQUAL, _TWO, _ANGLE, _EQUAL, _TWO):
            chamfer._mode.setCurrentText(mode)
            qapp.processEvents()
            sizes.append((chamfer.width(), chamfer.height()))
            ok = chamfer._buttons.button(QDialogButtonBox.StandardButton.Ok)
            pos = ok.mapTo(chamfer, QPoint(0, 0))
            oks.append((pos.x(), pos.y()))
        assert len(set(sizes)) == 1
        assert len(set(oks)) == 1
        assert chamfer._second.sizePolicy().retainSizeWhenHidden() is True
        assert chamfer._second_caption.sizePolicy().retainSizeWhenHidden() is True
    finally:
        chamfer.close()
        chamfer.deleteLater()


def test_chamfer_mode_keeps_typed_second_values(qapp):
    chamfer = SketchCornerDialog(None, kind='chamfer', distance_m=0.003, unit='mm')
    try:
        chamfer._mode.setCurrentText(_TWO)
        chamfer._second.setValue(7.0)
        chamfer._mode.setCurrentText(_ANGLE)
        chamfer._mode.setCurrentText(_TWO)
        assert chamfer._second.value() == pytest.approx(7.0)
        chamfer._mode.setCurrentText(_ANGLE)
        chamfer._second.setValue(30.0)
        chamfer._mode.setCurrentText(_TWO)
        chamfer._second.setValue(8.0)
        chamfer._mode.setCurrentText(_ANGLE)
        assert chamfer._second.value() == pytest.approx(30.0)
        chamfer._mode.setCurrentText(_TWO)
        assert chamfer._second.value() == pytest.approx(8.0)
    finally:
        chamfer.deleteLater()


def test_chamfer_angle_open_range_refuses_with_angle_message(qapp):
    import math

    from kenforma.ui.sketch_corner import preview_parts

    l1, l2 = _lines('L1', 'L2')
    chamfer = SketchCornerDialog(
        None, kind='chamfer', distance_m=0.003, unit='mm', walls=(l1, l2))
    try:
        chamfer._mode.setCurrentText(_ANGLE)
        assert chamfer._second.minimum() > 0.0
        assert chamfer._second.maximum() < 180.0
        chamfer._second.setValue(180.0)
        assert chamfer._second.value() < 180.0
        chamfer._second.setValue(0.0)
        assert chamfer._second.value() > 0.0
        wall = preview_parts(
            l1, l2, CornerPlan(kind='chamfer', distance_m=0.025))
        assert str(wall) == _OVERSIZE
        refused = preview_parts(
            l1, l2, CornerPlan(
                kind='chamfer', distance_m=0.003, angle_rad=math.pi))
        assert str(refused) == (
            'Chamfer angle must be at least 0.1° and less than 180°. '
            'Enter an angle in that open range.')
        assert str(refused) != str(wall)
    finally:
        chamfer.deleteLater()


def test_chamfer_angle_mode_misses_and_near_zero(qapp):
    kernel = 'That chamfer does not meet the second line.'
    miss = (
        'At this corner the chamfer angle must be between 0.1° and 81.4°.')
    miss_flip = (
        'At this corner the chamfer angle must be between 0.1° and 81.4°. '
        'Change the angle or Flip.')
    miss_flipped = (
        'At this corner the chamfer angle must be between 0.1° and 85.7°.')
    generic = (
        'Chamfer angle must be at least 0.1° and less than 180°. '
        'Enter an angle in that open range.')
    l1, l2 = _lines('L1', 'L2')
    chamfer = SketchCornerDialog(
        None, kind='chamfer', distance_m=0.003, unit='mm', walls=(l1, l2))
    try:
        chamfer._mode.setCurrentText(_ANGLE)
        ok = chamfer._buttons.button(QDialogButtonBox.StandardButton.Ok)
        for deg in (90.0, 120.0, 180.0):
            chamfer._second.setValue(deg)
            assert ok.isEnabled() is False
            assert chamfer._limit.text() == miss
            assert kernel not in chamfer._limit.text()
            assert '0.0001' not in chamfer._limit.text()
            assert '* degree' not in chamfer._limit.text()
        chamfer._second.setValue(85.0)
        assert ok.isEnabled() is False
        assert chamfer._limit.text() == miss_flip
        chamfer._second.setValue(0.0)
        assert ok.isEnabled() is False
        assert chamfer._limit.text() == generic
        assert '0.0001' not in chamfer._limit.text()
        chamfer._flip.setChecked(True)
        chamfer._second.setValue(90.0)
        assert ok.isEnabled() is False
        assert chamfer._limit.text() == miss_flipped
        assert 'Flip' not in chamfer._limit.text()
    finally:
        chamfer.deleteLater()
