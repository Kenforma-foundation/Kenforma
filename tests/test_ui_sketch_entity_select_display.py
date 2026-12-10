"""
Click-to-select sketch entities through the viewport event filter.

Display-marked and listed in QUICK_XVFB_EXTRA. Does not import
KenformaGLViewport. Selection is UI state only: no source write.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._ui_window import (
    closing, hold_reusable_main_window, reset_main_window,
)

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, QSettings, Qt         # noqa: E402
from PyQt6.QtGui import QMouseEvent                             # noqa: E402
from PyQt6.QtWidgets import QApplication                        # noqa: E402

from kenforma.ui.context_menu import (                          # noqa: E402
    KEY_SKETCH_MIRROR, SKETCH_ENTITY, Target,
)
from kenforma.ui.mainwindow import KenformaMainWindow           # noqa: E402
from kenforma.ui.sketch_constraint import (                     # noqa: E402
    OverlayLine, overlay_entities,
)
from kenforma.ui.sketch_entity_feedback import (                # noqa: E402
    DEFAULT_PX_PER_M, HOVER_STROKE_RGBA, HOVER_STROKE_WIDTH,
    SELECTED_STROKE_WIDTH, EntityHover, menu_leaves,
)
from kenforma.ui.sketch_on_plane import place_on_standard       # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay            # noqa: E402
from kenforma.ui.sketch_snap import SNAP_HIT_PX                 # noqa: E402

pytestmark = pytest.mark.display


SOURCE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    C = sk.point(0.0 * mm, 20.0 * mm, name='C')
    D = sk.point(40.0 * mm, 20.0 * mm, name='D')
    L2 = sk.line(C, D, name='L2')
    E = sk.point(10.0 * mm, -10.0 * mm, name='E')
    F = sk.point(10.0 * mm, 30.0 * mm, name='F')
    L3 = sk.line(E, F, name='L3')
    CL = sk.construction(L3, name='CL')
    return sk
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module', autouse=True)
def _hold_shared_window(qapp, tmp_path_factory):
    global _SHARED_WINDOW
    root = tmp_path_factory.mktemp('kf')
    with hold_reusable_main_window(settings_dir=root, home=root) as window:
        window._viewport.viewport_menu_requested.disconnect()
        _SHARED_WINDOW = window
        yield
    _SHARED_WINDOW = None


_SHARED_WINDOW = None


def _window(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    settings_file = tmp_path / 'kenforma.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    window = _SHARED_WINDOW
    reset_main_window(window)
    window.resize(800, 600)
    window._last_part = object()
    window._run_now = lambda: None
    return window


def _ensure_overlay(viewport):
    overlay = viewport._sketch_overlay()
    if overlay is not None:
        return overlay
    overlay = SketchOverlay()
    gl = getattr(viewport, '_gl_widget', None)
    if gl is None:
        class _GL:
            pass
        gl = _GL()
        viewport._gl_widget = gl
    gl._overlay = overlay
    return overlay


def _sit(window):
    window._editor.setText(SOURCE)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    _ensure_overlay(window._viewport)
    entities = overlay_entities(SOURCE, place_on_standard('xy'))
    window._viewport.set_overlay_lines(entities)
    window._enter_sketch_select()
    viewport = window._viewport
    viewport._sketch_px_per_m = lambda _uv, _pos=None: DEFAULT_PX_PER_M
    viewport._gl_widget._camera = None
    return entities


def _named(entities, name):
    return next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.name == name)


def _stroke(line, t=0.30):
    start = (float(line.start_uv[0]), float(line.start_uv[1]))
    end = (float(line.end_uv[0]), float(line.end_uv[1]))
    point = (
        start[0] + t * (end[0] - start[0]),
        start[1] + t * (end[1] - start[1]),
    )
    span = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
    assert t * span * DEFAULT_PX_PER_M > SNAP_HIT_PX
    return point


def _mouse(kind, pos, button=Qt.MouseButton.NoButton,
           buttons=Qt.MouseButton.NoButton,
           mods=Qt.KeyboardModifier.NoModifier):
    return QMouseEvent(kind, pos, pos, button, buttons, mods)


def _click(viewport, uv, *, button=Qt.MouseButton.LeftButton,
           mods=Qt.KeyboardModifier.NoModifier, pos=None):
    if pos is None:
        pos = QPointF(80.0, 80.0)
    viewport._uv_at_event = lambda _event: uv
    gl = viewport._gl_widget
    press = _mouse(
        QEvent.Type.MouseButtonPress, pos, button, button, mods)
    release = _mouse(
        QEvent.Type.MouseButtonRelease, pos, button,
        Qt.MouseButton.NoButton, mods)
    assert viewport.eventFilter(gl, press) is True
    assert viewport.eventFilter(gl, release) is True


def _names(viewport):
    return [item.name for item in viewport.selected_overlay_lines]


def test_left_click_selects_one_entity_and_highlights_it(
        qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        entities = _sit(window)
        line = _named(entities, 'L1')
        other = _named(entities, 'L2')
        viewport = window._viewport
        overlay = viewport._sketch_overlay()
        before = window._editor.text()
        _click(viewport, _stroke(line))
        assert _names(viewport) == ['L1']
        assert window._editor.text() == before
        assert 'L1' in overlay._selected_names
        selected = overlay._entity_pen(None, line, suppressed=False)
        assert selected.widthF() == SELECTED_STROKE_WIDTH
        overlay.set_entity_hover(EntityHover(
            entity=other, badge='line', kind='line'))
        hover = overlay._entity_pen(None, other, suppressed=False)
        assert hover.widthF() == HOVER_STROKE_WIDTH
        assert (
            hover.color().red(), hover.color().green(),
            hover.color().blue(), hover.color().alpha()
        ) == HOVER_STROKE_RGBA
        assert hover.color() != selected.color()
    finally:
        closing(window, destroy=True)


def test_ctrl_click_toggles_and_shift_click_adds(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        entities = _sit(window)
        first = _named(entities, 'L1')
        second = _named(entities, 'L2')
        viewport = window._viewport
        _click(viewport, _stroke(first))
        _click(
            viewport, _stroke(second),
            mods=Qt.KeyboardModifier.ShiftModifier, pos=QPointF(120.0, 80.0))
        assert set(_names(viewport)) == {'L1', 'L2'}
        _click(
            viewport, _stroke(first),
            mods=Qt.KeyboardModifier.ControlModifier, pos=QPointF(80.0, 120.0))
        assert _names(viewport) == ['L2']
        _click(
            viewport, _stroke(first),
            mods=Qt.KeyboardModifier.ControlModifier, pos=QPointF(80.0, 160.0))
        assert set(_names(viewport)) == {'L2', 'L1'}
    finally:
        closing(window, destroy=True)


def test_empty_click_clears_the_selection(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        entities = _sit(window)
        viewport = window._viewport
        _click(viewport, _stroke(_named(entities, 'L1')))
        assert _names(viewport) == ['L1']
        _click(viewport, (1.0, 1.0), pos=QPointF(240.0, 20.0))
        assert viewport.selected_overlay_lines == ()
    finally:
        closing(window, destroy=True)


def test_right_click_keeps_or_replaces_the_selection(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        entities = _sit(window)
        first = _named(entities, 'L1')
        second = _named(entities, 'L2')
        viewport = window._viewport
        _click(viewport, _stroke(first))
        _click(
            viewport, _stroke(second),
            mods=Qt.KeyboardModifier.ShiftModifier, pos=QPointF(120.0, 80.0))
        assert set(_names(viewport)) == {'L1', 'L2'}
        _click(
            viewport, _stroke(first), button=Qt.MouseButton.RightButton,
            pos=QPointF(80.0, 200.0))
        assert set(_names(viewport)) == {'L1', 'L2'}
        _click(
            viewport, _stroke(_named(entities, 'L3'), t=0.50),
            button=Qt.MouseButton.RightButton, pos=QPointF(200.0, 80.0))
        assert _names(viewport) == ['CL']
    finally:
        closing(window, destroy=True)


def test_mirror_entities_enables_after_clicking_lines_and_a_centerline(
        qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        entities = _sit(window)
        first = _named(entities, 'L1')
        second = _named(entities, 'L2')
        axis = _named(entities, 'L3')
        viewport = window._viewport
        viewport._last_menu_overlay = first
        target = Target(SKETCH_ENTITY, identifier=first.key)
        before = {
            item.key: item
            for item in menu_leaves(window._entries_for_target(target))
        }
        assert before[KEY_SKETCH_MIRROR].enabled is False
        _click(viewport, _stroke(first))
        _click(
            viewport, _stroke(second),
            mods=Qt.KeyboardModifier.ShiftModifier, pos=QPointF(120.0, 80.0))
        _click(
            viewport, _stroke(axis, t=0.50),
            mods=Qt.KeyboardModifier.ShiftModifier, pos=QPointF(160.0, 80.0))
        assert set(_names(viewport)) == {'L1', 'L2', 'CL'}
        viewport._last_menu_overlay = first
        leaves = {
            item.key: item
            for item in menu_leaves(window._entries_for_target(target))
        }
        assert leaves[KEY_SKETCH_MIRROR].enabled is True
        assert window._editor.text() == SOURCE
    finally:
        closing(window, destroy=True)


def test_leaving_select_does_not_steal_the_gizmo(qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        _sit(window)
        viewport = window._viewport
        assert viewport.sketch_tool == 'select'
        window._exit_sketch()
        assert viewport.sketch_plane is None
        reached = []
        real = viewport._gizmo_event

        def _spy(event):
            reached.append(event)
            return real(event)

        viewport._gizmo_event = _spy
        viewport.set_gizmo_mode(True)
        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(80.0, 80.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        assert viewport.eventFilter(viewport._gl_widget, press) is True
        assert reached
    finally:
        closing(window, destroy=True)


def test_alt_left_does_not_consume_or_change_the_selection(
        qapp, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    try:
        entities = _sit(window)
        viewport = window._viewport
        line = _named(entities, 'L1')
        _click(viewport, _stroke(line))
        assert _names(viewport) == ['L1']
        pos = QPointF(80.0, 80.0)
        viewport._uv_at_event = lambda _event: _stroke(line)
        press = _mouse(
            QEvent.Type.MouseButtonPress, pos,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.AltModifier)
        assert viewport.eventFilter(viewport._gl_widget, press) is False
        assert _names(viewport) == ['L1']
    finally:
        closing(window, destroy=True)


def test_set_overlay_lines_drops_a_gone_entity_from_the_selection(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_click import mirror_ready

    window = _window(tmp_path, monkeypatch)
    try:
        entities = _sit(window)
        first = _named(entities, 'L1')
        second = _named(entities, 'L2')
        axis = _named(entities, 'L3')
        viewport = window._viewport
        _click(viewport, _stroke(first))
        _click(
            viewport, _stroke(second),
            mods=Qt.KeyboardModifier.ShiftModifier, pos=QPointF(120.0, 80.0))
        _click(
            viewport, _stroke(axis, t=0.50),
            mods=Qt.KeyboardModifier.ShiftModifier, pos=QPointF(160.0, 80.0))
        assert set(_names(viewport)) == {'L1', 'L2', 'CL'}
        assert mirror_ready(viewport.selected_overlay_lines) is True
        kept = tuple(
            item for item in entities
            if getattr(item, 'name', None) != 'L2')
        viewport.set_overlay_lines(kept)
        assert 'L2' not in _names(viewport)
        assert set(_names(viewport)) == {'L1', 'CL'}
        assert mirror_ready(viewport.selected_overlay_lines) is True
    finally:
        closing(window, destroy=True)


def test_switching_sketch_clears_the_other_sketch_selection(
        qapp, tmp_path, monkeypatch):
    """QA2 N1: sketch B never keeps sketch A's L1."""
    window = _window(tmp_path, monkeypatch)
    try:
        entities = _sit(window)
        viewport = window._viewport
        _click(viewport, _stroke(_named(entities, 'L1')))
        assert _names(viewport) == ['L1']
        viewport.set_sketch_plane(place_on_standard('xy'))
        assert _names(viewport) == ['L1']
        viewport.set_sketch_plane(place_on_standard('xz'))
        assert viewport.selected_overlay_lines == ()
        assert viewport._last_menu_overlay is None
        viewport.set_overlay_lines(entities)
        assert viewport.selected_overlay_lines == ()
    finally:
        closing(window, destroy=True)
