"""
Create-dimension toggle on a typed length.

Display-marked so hardware quick's xvfb step runs the menu action
and the Line / Centerline / centre-rectangle pins. Does not import
KenformaGLViewport.
"""

from __future__ import annotations

import math

import pytest

from ._qt import require_editor_qt
from ._ui_auto_off_no_save import arm_dirty_named, count_saves
from ._ui_window import (
    closing, hold_reusable_main_window, reset_main_window,
)

require_editor_qt()

from PyQt6.QtCore import QEvent, QSettings, Qt              # noqa: E402
from PyQt6.QtGui import QKeyEvent                           # noqa: E402
from PyQt6.QtWidgets import QApplication                    # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.picking import Refusal                     # noqa: E402
from kenforma.ui.sketch_draw import (                       # noqa: E402
    CLICK_PX, TOOL_CENTERLINE, TOOL_CENTER_RECTANGLE, TOOL_CIRCLE,
    TOOL_LINE,
)
from kenforma.ui.sketch_overlay import SketchOverlay        # noqa: E402
from kenforma.ui.sketch_typed_dimension import (            # noqa: E402
    CREATE_DIMENSION_LABEL,
    CREATE_DIMENSION_NO_TARGET,
    CREATE_DIMENSION_OVERDEFINE,
    CREATE_DIMENSION_PARSE_ERROR,
    CREATE_DIMENSION_STATUS_ON,
    CREATE_DIMENSION_TIP,
)

pytestmark = pytest.mark.display


BLANK = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module', autouse=True)
def _hold_shared_window(qapp, tmp_path_factory):
    global _SHARED_WINDOW
    with hold_reusable_main_window(
            settings_dir=tmp_path_factory.mktemp('kf')) as window:
        _SHARED_WINDOW = window
        yield
    _SHARED_WINDOW = None


_SHARED_WINDOW = None


def _isolate_settings(tmp_path, monkeypatch):
    settings_file = tmp_path / 'kenforma.ini'
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)

    def _settings(self):
        return store

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    return settings_file


def _window():
    window = _SHARED_WINDOW
    reset_main_window(window)
    window.resize(800, 600)
    window._last_part = object()
    window._run_now = lambda: None
    window._refresh_sketch_on_plane_actions()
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


def _sit(window, source=BLANK):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    return _ensure_overlay(window._viewport)


def _key(key, mods=Qt.KeyboardModifier.NoModifier):
    return QKeyEvent(QEvent.Type.KeyPress, key, mods)


def _press_key(window, key, mods=Qt.KeyboardModifier.NoModifier):
    return window._viewport_key_filter.eventFilter(
        window._viewport, _key(key, mods))


def _type_length(window, *keys):
    for key in keys:
        assert _press_key(window, key) is True


def _turn_on(window):
    action = window._create_dimension_action
    assert action.isEnabled() is True
    action.trigger()
    assert window._create_dimension is True
    assert action.isChecked() is True


def _aim(session, degrees):
    rad = math.radians(degrees)
    session.move((math.cos(rad), math.sin(rad)), (40.0, 40.0))


def _start_line(window, degrees=None):
    window._set_sketch_tool(TOOL_LINE)
    session = window._viewport._draw_session
    session.press((0.0, 0.0), (0.0, 0.0))
    session.release((0.0, 0.0), (0.0, 0.0))
    assert session.length_stage is True
    if degrees is not None:
        _aim(session, degrees)
    return session


def _lengths(text):
    return [
        line for line in text.splitlines()
        if 'sk.constrain(sk.length(' in line
    ]


def test_toggle_defaults_off_and_pins_label_tooltip(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        action = window._create_dimension_action
        assert action.isEnabled() is False
        _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        assert action.text() == CREATE_DIMENSION_LABEL
        assert action.text() == 'Create dimension'
        assert action.toolTip() == CREATE_DIMENSION_TIP
        assert action.toolTip() == (
            'When on, a typed length also writes a driving length '
            'constraint.')
        assert action.isChecked() is False
        assert action.isEnabled() is True
        assert window._create_dimension is False
        _turn_on(window)
        assert window._statusbar._msg_label.text() == CREATE_DIMENSION_STATUS_ON
        assert window._statusbar._msg_label.text() == 'Create dimension on'
        window._set_sketch_tool(TOOL_CIRCLE)
        assert action.isEnabled() is False
        window._set_sketch_tool(TOOL_LINE)
        assert action.isEnabled() is True
        window._exit_sketch()
        assert action.isEnabled() is False
        store = window._settings()
        assert store.contains('createDimension') is False
        assert store.contains('create_dimension') is False
    finally:
        closing(window, destroy=True)


def test_typed_length_off_writes_no_constraint(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        session = _start_line(window)
        before = window._editor.text()
        _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
        written = window._editor.text()
        assert [
            line for line in written.splitlines() if 'sk.line(' in line
        ] == ['    line = sk.line(A, B)']
        assert 'sk.constrain(sk.length(' not in written
        assert session.end_chain() is True
        window._undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_typed_length_on_writes_driving_length_and_one_undo(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        _turn_on(window)
        assert window._statusbar._msg_label.text() == 'Create dimension on'
        session = _start_line(window)
        before = window._editor.text()
        _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
        written = window._editor.text()
        assert [
            line for line in written.splitlines() if 'sk.line(' in line
        ] == ['    line = sk.line(A, B)']
        assert _lengths(written) == [
            '    sk.constrain(sk.length(line) == 25 * mm)']
        assert session.end_chain() is True
        window._undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


@pytest.mark.parametrize('degrees', [30, 137])
def test_typed_line_off_axis_writes_length_on_its_handle(
        qapp, tmp_path, monkeypatch, degrees):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        _turn_on(window)
        session = _start_line(window, degrees)
        _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
        written = window._editor.text()
        assert _lengths(written) == [
            '    sk.constrain(sk.length(line) == 25 * mm)']
        session.end_chain()
    finally:
        closing(window, destroy=True)


def test_typed_centerline_off_axis_writes_length_on_its_handle(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        _turn_on(window)
        window._set_sketch_tool(TOOL_CENTERLINE)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        _aim(session, 30)
        _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
        assert _lengths(window._editor.text()) == [
            '    sk.constrain(sk.length(line) == 25 * mm)']
        session.end_chain()
    finally:
        closing(window, destroy=True)


def test_typed_chain_second_segment_gets_its_own_dimension(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        _turn_on(window)
        session = _start_line(window, 30)
        _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
        assert session.length_stage is True
        _aim(session, 137)
        _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
        assert _lengths(window._editor.text()) == [
            '    sk.constrain(sk.length(line) == 25 * mm)',
            '    sk.constrain(sk.length(line_2) == 25 * mm)',
        ]
        session.end_chain()
    finally:
        closing(window, destroy=True)


def test_centerline_typed_length_on_writes_driving_length(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        _turn_on(window)
        window._set_sketch_tool(TOOL_CENTERLINE)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        before = window._editor.text()
        _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
        written = window._editor.text()
        assert [
            line for line in written.splitlines() if 'sk.line(' in line
        ] == ['    line = sk.line(A, B)']
        assert _lengths(written) == [
            '    sk.constrain(sk.length(line) == 25 * mm)']
        assert session.end_chain() is True
        window._undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_centre_rectangle_typed_length_on_writes_length_on_l1(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_CENTER_RECTANGLE)
        _turn_on(window)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        before = window._editor.text()
        _type_length(window, Qt.Key.Key_2, Qt.Key.Key_0, Qt.Key.Key_Return)
        assert _lengths(window._editor.text()) == [
            '    sk.constrain(sk.length(L1) == 20 * mm)']
        window._undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_mouse_commit_with_toggle_on_writes_no_constraint(
        qapp, tmp_path, monkeypatch):
    """A click-drag is not a typed length. Toggle ON must not add one."""
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        _turn_on(window)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.move((0.025, 0.0), (CLICK_PX + 2.0, 0.0))
        stroke = session.release((0.025, 0.0), (CLICK_PX + 2.0, 0.0))
        assert stroke is not None
        window._viewport.sketchDrawn.emit(stroke)
        written = window._editor.text()
        assert [
            line for line in written.splitlines() if 'sk.line(' in line
        ] == ['    line = sk.line(A, B)']
        assert 'sk.constrain(sk.length(' not in written
    finally:
        closing(window, destroy=True)


def test_leading_zero_shows_parse_error_status(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        _turn_on(window)
        session = _start_line(window)
        _type_length(
            window, Qt.Key.Key_0, Qt.Key.Key_2, Qt.Key.Key_5,
            Qt.Key.Key_Return)
        assert 'sk.constrain(sk.length(' not in window._editor.text()
        assert window._statusbar._msg_label.text() == (
            f'✗ {CREATE_DIMENSION_PARSE_ERROR}')
        assert window._statusbar._msg_label.text() == (
            '✗ Create dimension: not created (invalid number).')
        session.end_chain()
    finally:
        closing(window, destroy=True)


def test_none_path_shows_no_target_status(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        _turn_on(window)
        monkeypatch.setattr(
            'kenforma.ui.sketch_typed_dimension.apply_typed_length_constraint',
            lambda *args, **kwargs: None)
        _start_line(window)
        _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
        assert window._statusbar._msg_label.text() == (
            f'✗ {CREATE_DIMENSION_NO_TARGET}')
        assert window._statusbar._msg_label.text() == (
            '✗ Create dimension: not created (no target).')
    finally:
        closing(window, destroy=True)


def test_refusal_path_shows_overdefine_status(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        _turn_on(window)
        monkeypatch.setattr(
            'kenforma.ui.sketch_typed_dimension.apply_typed_length_constraint',
            lambda *args, **kwargs: Refusal(
                CREATE_DIMENSION_OVERDEFINE, 'already dimensioned'))
        _start_line(window)
        _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
        assert window._statusbar._msg_label.text() == (
            f'✗ {CREATE_DIMENSION_OVERDEFINE}')
        assert window._statusbar._msg_label.text() == (
            '✗ Create dimension: not created (over-defines the sketch).')
    finally:
        closing(window, destroy=True)


def test_auto_off_typed_length_on_does_not_write_the_file(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        path = arm_dirty_named(window, tmp_path, BLANK, auto=False)
        window._last_part = object()
        window._sketch_on_standard('xy')
        _ensure_overlay(window._viewport)
        window._set_sketch_tool(TOOL_LINE)
        _turn_on(window)
        session = _start_line(window)
        before = path.read_bytes()
        mtime = path.stat().st_mtime_ns
        saves = count_saves(window, monkeypatch)
        _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
        assert 'sk.constrain(sk.length(line) == 25 * mm)' in window._editor.text()
        assert path.read_bytes() == before
        assert path.stat().st_mtime_ns == mtime
        assert saves == []
        assert window._dirty is True
        session.end_chain()
    finally:
        closing(window, destroy=True)


EXTRUDE_FED = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\n"
    "part = Part(name='pad')\n"
    "@part.sketch(part.XY_plane)\n"
    "def profile(sk):\n"
    "    A = sk.point(0.0 * mm, 0.0 * mm)\n"
    "    B = sk.point(40.0 * mm, 0.0 * mm)\n"
    "    C = sk.point(40.0 * mm, 20.0 * mm)\n"
    "    D = sk.point(0.0 * mm, 20.0 * mm)\n"
    "    sk.line(A, B); sk.line(B, C); sk.line(C, D); sk.line(D, A)\n"
    "    return sk\n"
    "part.extrude(profile, depth=8.0 * mm, name='Pad')\n"
)


# Edit diverged replaces the sticky not-created status on hw quick
# xvfb across unrelated PRs (hw 41367083910, 41371418038); passes on
# the real display in main full 41366669456.
@pytest.mark.quarantine(issue="#3613")
def test_not_created_status_sticks_after_real_auto_run_on_extrude(
        qapp, tmp_path, monkeypatch):
    """#3303 X1: show_error survives the real auto-run of an extrude-fed sketch."""
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    del window._run_now
    try:
        window._editor.setText(EXTRUDE_FED)
        window._run_now()
        QApplication.processEvents()
        window._sketch_on_standard('xy')
        window._set_sketch_tool(TOOL_LINE)
        _turn_on(window)
        session = _start_line(window)
        _type_length(
            window, Qt.Key.Key_0, Qt.Key.Key_2, Qt.Key.Key_5,
            Qt.Key.Key_Return)
        QApplication.processEvents()
        assert window._statusbar._msg_label.text() == (
            '✗ Create dimension: not created (invalid number).')
        assert window._statusbar._msg_label.text() == (
            f'✗ {CREATE_DIMENSION_PARSE_ERROR}')
        session.end_chain()
    finally:
        closing(window, destroy=True)
