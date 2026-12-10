"""Mirror Entities: one write, one undo, right-click event path. No KenformaGLViewport."""
from __future__ import annotations
import pytest
from ._qt import require_editor_qt
from ._ui_window import closing
require_editor_qt()
from PyQt6.QtCore import QEvent, QPointF, QSettings, Qt     # noqa: E402
from PyQt6.QtGui import QMouseEvent                         # noqa: E402
from PyQt6.QtWidgets import QApplication                    # noqa: E402
from kenforma.ui.context_menu import (                      # noqa: E402
    KEY_SKETCH_MIRROR, TIP_SKETCH_MIRROR, TIP_SKETCH_MIRROR_EMPTY,
    sketch_entity_entries,
)
from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.primary_icons import icon_for              # noqa: E402
from kenforma.ui.sketch_click import selection_key          # noqa: E402
from kenforma.ui.sketch_constraint import (                 # noqa: E402
    OverlayLine, hit_entity, overlay_entities,
)
from kenforma.ui.sketch_entity_feedback import (            # noqa: E402
    DEFAULT_PX_PER_M, menu_label_snapshot,
)
from kenforma.ui.sketch_mirror import ACTION_TEXT           # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard   # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay        # noqa: E402
from kenforma.ui.sketch_snap import SNAP_HIT_PX             # noqa: E402
pytestmark = pytest.mark.display
HALF = (
    "from kenforma.units import mm\nfrom kenforma.part import Part\n\n"
    "part = Part(name='plate')\n\n@part.sketch(part.XY_plane)\n"
    "def profile(sk):\n"
    "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
    "    B = sk.point(100.0 * mm, 0.0 * mm, name='B')\n"
    "    C = sk.point(0.0 * mm, 40.0 * mm, name='C')\n"
    "    L1 = sk.line(A, B, name='L1')\n"
    "    L5 = sk.line(A, C, name='L5')\n"
    "    sk.construction(L5, name='CL')\n"
    "    return sk\n")
@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])
def _win(tmp_path, monkeypatch):
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: QSettings(
        str(tmp_path / 'kenforma.ini'), QSettings.Format.IniFormat))
    window = KenformaMainWindow(); window.resize(800, 600)
    window._last_part = object(); window._run_now = lambda: None
    window._editor.setText(HALF); window._sketch_on_standard('xy')
    overlay = window._viewport._sketch_overlay()
    if overlay is None:
        overlay = SketchOverlay(); gl = getattr(window._viewport, '_gl_widget', None)
        if gl is None:
            class _GL: pass
            gl = _GL(); window._viewport._gl_widget = gl
        gl._overlay = overlay
    lines = [i for i in overlay_entities(window._editor.text(), place_on_standard('xy'))
             if isinstance(i, OverlayLine)]
    l1, cl = next(i for i in lines if i.name == 'L1'), next(i for i in lines if i.name == 'CL')
    window._viewport.set_overlay_lines((l1, cl))
    window._viewport.set_selected_overlay_lines((l1, cl))
    window._viewport._last_menu_overlay = l1
    return window, l1, cl
def _count(window):
    writes, real = [], window._editor.replace_spans
    def counted(edits, *, label, source_undo=None):
        writes.append(label)
        return real(edits, label=label, source_undo=source_undo)
    window._editor.replace_spans = counted
    return writes, real
def test_one_write_one_undo(qapp, tmp_path, monkeypatch):
    window, l1, cl = _win(tmp_path, monkeypatch)
    try:
        writes, real = _count(window)
        window._act_on_sketch_canvas(KEY_SKETCH_MIRROR)
        window._editor.replace_spans = real
        assert len(writes) == 1
        assert 'mirror_entities(sk, [L1], L5)' in window._editor.text()
        assert window._viewport.selected_overlay_lines == ()
        assert window._viewport._last_menu_overlay is None
        assert window._statusbar._msg_label.text() == 'Mirror L1 about L5.'
        window._refresh_undo_redo_actions()
        window._undo_action.trigger()
        assert window._editor.text() == HALF
        assert window._viewport.sketch_plane is not None
    finally:
        closing(window, destroy=True)
def test_right_click_event_path_enables_mirror(qapp, tmp_path, monkeypatch):
    window, l1, cl = _win(tmp_path, monkeypatch)
    try:
        window._set_sketch_tool('select')
        vp = window._viewport
        span = abs(l1.end_uv[0] - l1.start_uv[0])
        stroke = (l1.start_uv[0] + 0.30 * (l1.end_uv[0] - l1.start_uv[0]),
                  l1.start_uv[1] + 0.30 * (l1.end_uv[1] - l1.start_uv[1]))
        assert 0.30 * span * DEFAULT_PX_PER_M > SNAP_HIT_PX
        vp._sketch_px_per_m = lambda _uv, _pos=None: DEFAULT_PX_PER_M
        vp._uv_at_event = lambda event: stroke
        captured = []
        window._choose_from_menu = (
            lambda entries, at=None, toolbar=(): captured.append(entries) or None)
        gl, pos = vp._gl_widget, QPointF(80.0, 80.0)
        def _me(kind, buttons):
            return QMouseEvent(kind, pos, pos, Qt.MouseButton.RightButton,
                               buttons, Qt.KeyboardModifier.NoModifier)
        press, release = _me(QEvent.Type.MouseButtonPress, Qt.MouseButton.RightButton), _me(
            QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)
        try: QApplication.sendEvent(gl, press); QApplication.sendEvent(gl, release)
        except TypeError: vp.eventFilter(gl, press); vp.eventFilter(gl, release)
        if not captured: vp.eventFilter(gl, press); vp.eventFilter(gl, release)
        assert captured
        labels = menu_label_snapshot(captured[0])
        assert labels[1] == 'Move Entities' and '  Mirror Entities' in labels
        modify = next(g for g in captured[0] if getattr(g, 'title', None) == 'Modify')
        row = next(i for i in modify.entries if i.label == 'Mirror Entities')
        assert row.enabled is True
        writes, real = _count(window)
        window._act_on_viewport_entry(row, window._menu_target())
        window._editor.replace_spans = real
        assert len(writes) == 1
        assert 'mirror_entities(sk, [L1], L5)' in window._editor.text()
    finally:
        closing(window, destroy=True)


def _mirrored_copy(entities):
    return next(
        i for i in entities
        if isinstance(i, OverlayLine)
        and i.name not in {'L1', 'L5', 'CL'}
        and i.start_uv and i.end_uv
        and min(i.start_uv[0], i.end_uv[0]) < -1e-6)


def test_mirrored_copy_is_clickable_and_deletes_in_one_undo(
        qapp, tmp_path, monkeypatch):
    window, l1, cl = _win(tmp_path, monkeypatch)
    try:
        window._act_on_sketch_canvas(KEY_SKETCH_MIRROR)
        window._refresh_overlay_lines()
        entities = window._viewport.overlay_entities
        copy = _mirrored_copy(entities)
        mid = (
            0.5 * (copy.start_uv[0] + copy.end_uv[0]),
            0.5 * (copy.start_uv[1] + copy.end_uv[1]),
        )
        hit = hit_entity(mid, entities)
        assert selection_key(hit) == selection_key(copy)
        assert selection_key(hit)[0] == 'OverlayLine'
        entries = sketch_entity_entries(entity=copy, selected=(copy,))
        labels = menu_label_snapshot(entries)
        assert labels[1] == 'Move Entities' and '  Mirror Entities' in labels
        modify = next(g for g in entries if getattr(g, 'title', None) == 'Modify')
        assert [c.label for c in modify.entries][0:2] == [
            'Mirror Entities', 'Offset Entities']
        window._viewport.set_selected_overlay_lines((copy,))
        window._viewport._last_menu_overlay = copy
        writes, real = _count(window)
        window._delete_sketch_entity()
        window._editor.replace_spans = real
        assert len(writes) == 1
        assert not any(
            row.strip().startswith('mirror_entities(')
            for row in window._editor.text().splitlines())
        window._refresh_undo_redo_actions()
        window._undo_action.trigger()
        assert 'mirror_entities(sk, [L1], L5)' in window._editor.text()
        assert window._viewport.sketch_plane is not None
    finally:
        closing(window, destroy=True)


def _sketch_plane_menu(window):
    for top in window.menuBar().actions():
        menu = top.menu()
        if menu is None:
            continue
        for action in menu.actions():
            text = action.text().replace('&', '')
            if text.startswith('Sketch on'):
                return action.menu()
    return None


def test_sketch_on_plane_mirror_action(qapp, tmp_path, monkeypatch):
    window, l1, cl = _win(tmp_path, monkeypatch)
    try:
        action = window._sketch_mirror_action
        assert action.text() == ACTION_TEXT
        assert not action.icon().isNull()
        real = action.icon().pixmap(20, 20)
        fallback = icon_for('not_a_real_key').pixmap(20, 20)
        assert not real.isNull() and not fallback.isNull()
        assert real.toImage() != fallback.toImage()
        menu = _sketch_plane_menu(window)
        assert menu is not None
        acts = menu.actions()
        i = acts.index(window._sketch_construction_action)
        assert acts[i + 1] is window._sketch_mirror_action
        assert acts[i + 2] is window._sketch_offset_action
        window._viewport.set_selected_overlay_lines(())
        window._refresh_sketch_on_plane_actions()
        assert action.isEnabled() is False
        assert action.toolTip() == TIP_SKETCH_MIRROR_EMPTY
        window._viewport.set_selected_overlay_lines((l1, cl))
        window._refresh_sketch_on_plane_actions()
        assert action.isEnabled() is True
        assert action.toolTip() == TIP_SKETCH_MIRROR
        writes, real_write = _count(window)
        action.trigger()
        window._editor.replace_spans = real_write
        assert len(writes) == 1
        assert 'mirror_entities(sk, [L1], L5)' in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_mirrored_copy_viewport_hover_click_and_right_click(
        qapp, tmp_path, monkeypatch):
    window, l1, cl = _win(tmp_path, monkeypatch)
    try:
        window._act_on_sketch_canvas(KEY_SKETCH_MIRROR)
        window._refresh_overlay_lines()
        window._set_sketch_tool('select')
        vp = window._viewport
        entities = vp.overlay_entities
        copy = _mirrored_copy(entities)
        mid = (
            0.5 * (copy.start_uv[0] + copy.end_uv[0]),
            0.5 * (copy.start_uv[1] + copy.end_uv[1]),
        )
        span = abs(copy.end_uv[0] - copy.start_uv[0])
        assert 0.50 * span * DEFAULT_PX_PER_M > SNAP_HIT_PX
        vp._sketch_px_per_m = lambda _uv, _pos=None: DEFAULT_PX_PER_M
        vp._uv_at_event = lambda event: mid
        gl, pos = vp._gl_widget, QPointF(80.0, 80.0)
        move = QMouseEvent(
            QEvent.Type.MouseMove, pos, pos, Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        try:
            QApplication.sendEvent(gl, move)
        except TypeError:
            vp.eventFilter(gl, move)
        if vp.entity_hover is None:
            vp.eventFilter(gl, move)
        hover = vp.entity_hover
        assert hover is not None
        assert selection_key(hover.entity) == selection_key(copy)
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress, pos, pos, Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        release = QMouseEvent(
            QEvent.Type.MouseButtonRelease, pos, pos, Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        assert vp.eventFilter(gl, press) is True
        assert vp.eventFilter(gl, release) is True
        selected = [selection_key(i) for i in vp.selected_overlay_lines]
        assert selection_key(copy) in selected
        captured = []
        window._choose_from_menu = (
            lambda entries, at=None, toolbar=(): captured.append(entries) or None)
        rpress = QMouseEvent(
            QEvent.Type.MouseButtonPress, pos, pos, Qt.MouseButton.RightButton,
            Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier)
        rrelease = QMouseEvent(
            QEvent.Type.MouseButtonRelease, pos, pos, Qt.MouseButton.RightButton,
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        try:
            QApplication.sendEvent(gl, rpress)
            QApplication.sendEvent(gl, rrelease)
        except TypeError:
            vp.eventFilter(gl, rpress)
            vp.eventFilter(gl, rrelease)
        if not captured:
            vp.eventFilter(gl, rpress)
            vp.eventFilter(gl, rrelease)
        assert captured
        labels = menu_label_snapshot(captured[0])
        assert labels[1] == 'Move Entities' and '  Mirror Entities' in labels
    finally:
        closing(window, destroy=True)
