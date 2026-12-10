"""
Offset Entities on a window: menu, live preview, one undo.

Display-marked so hardware quick's xvfb step runs the dialog preview
and the write. Does not import KenformaGLViewport.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import (
    closing, hold_reusable_main_window, reset_main_window,
)

require_editor_qt()

from PyQt6.QtCore import QEventLoop, QSettings, QTimer      # noqa: E402
from PyQt6.QtWidgets import QApplication                    # noqa: E402

from kenforma.ui.context_menu import (                      # noqa: E402
    KEY_SKETCH_OFFSET, TIP_SKETCH_OFFSET, TIP_SKETCH_OFFSET_EMPTY,
)
from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.picking import Refusal                     # noqa: E402
from kenforma.ui.sketch_constraint import (                 # noqa: E402
    OverlayLine, overlay_entities,
)
from kenforma.ui.sketch_offset import (                     # noqa: E402
    ACTION_TEXT, DEFAULT_DISTANCE_M, OffsetPlan, WINDOW_TITLE,
    commit_offset, preview_polylines,
)
from kenforma.ui.sketch_offset_dialog import (              # noqa: E402
    PREVIEW_DEBOUNCE_MS, OffsetEntitiesDialog,
)
from kenforma.ui.sketch_on_plane import place_on_standard   # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay        # noqa: E402

pytestmark = pytest.mark.display


RECT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    return sk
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


def _sit(window, source=RECT):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    _ensure_overlay(window._viewport)


def _lines(source):
    placed = place_on_standard('xy')
    return tuple(
        item for item in overlay_entities(source, placed)
        if isinstance(item, OverlayLine)
    )


def _wait_ms(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def test_toolbar_offset_writes_one_undo(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        action = window._sketch_offset_action
        assert action.text() == ACTION_TEXT
        assert action.shortcut().isEmpty()
        lines = _lines(window._editor.text())
        window._viewport.set_overlay_lines(lines)
        window._viewport.set_selected_overlay_lines(lines)
        window._refresh_sketch_on_plane_actions()
        assert action.toolTip() == TIP_SKETCH_OFFSET
        window._ask_sketch_offset = (
            lambda **_kwargs: OffsetPlan(distance_m=0.002, side='outward'))
        writes = []
        real = window._editor.replace_spans

        def counted(edits, *, label, source_undo=None):
            writes.append(label)
            return real(edits, label=label, source_undo=source_undo)

        window._editor.replace_spans = counted
        action.trigger()
        window._editor.replace_spans = real
        assert writes == ['Offset 4 entities outward by 2.0 * mm.']
        assert 'from kenforma.sketch.offset import offset_entities' in (
            window._editor.text())
        assert "offset_entities(sk, [L1, L2, L3, L4], 2.0 * mm, side='outward')" in (
            window._editor.text())
        window._refresh_undo_redo_actions()
        window._undo_action.trigger()
        assert window._editor.text() == RECT
        assert window._viewport.sketch_plane is not None
    finally:
        closing(window, destroy=True)


def test_offset_action_is_disabled_without_a_selection(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._viewport.set_selected_overlay_lines(())
        window._refresh_sketch_on_plane_actions()
        action = window._sketch_offset_action
        assert action.isEnabled() is False
        assert action.toolTip() == TIP_SKETCH_OFFSET_EMPTY
        lines = _lines(window._editor.text())
        window._viewport.set_overlay_lines(lines)
        window._viewport.set_selected_overlay_lines(lines)
        window._refresh_sketch_on_plane_actions()
        assert action.isEnabled() is True
        assert action.toolTip() == TIP_SKETCH_OFFSET
    finally:
        closing(window, destroy=True)


def test_preview_is_debounced(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    seen = []

    def on_change(distance_m, side):
        seen.append((distance_m, side))

    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=on_change)
    try:
        assert dialog.windowTitle() == WINDOW_TITLE
        assert dialog._distance_label.text() == 'Distance (mm)'
        assert dialog._reverse.text() == 'Reverse'
        assert dialog._reverse.isChecked() is False
        assert dialog._reverse.objectName() == 'offsetReverse'
        assert len(seen) == 1
        seen.clear()
        for value in (2.5, 3.0, 3.5, 4.0, 4.5):
            dialog._distance.setValue(value)
        assert seen == []
        _wait_ms(PREVIEW_DEBOUNCE_MS + 30)
        assert len(seen) == 1
        assert seen[0][0] == pytest.approx(0.0045)
        assert seen[0][1] == 'outward'
    finally:
        dialog.deleteLater()


def test_collapse_is_refused_with_no_edit(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        lines = _lines(window._editor.text())
        window._viewport.set_overlay_lines(lines)
        window._viewport.set_selected_overlay_lines(lines)

        def on_change(distance_m, side):
            return preview_polylines(lines, distance_m, side)

        dialog = OffsetEntitiesDialog(
            None, distance_m=0.011, side='inward', unit='mm',
            on_change=on_change)
        try:
            assert dialog._message.objectName() == 'offsetMessage'
            assert dialog._message.text() == 'inward offset collapses a segment'
            assert dialog._ok.isEnabled() is False
        finally:
            dialog.deleteLater()
        got = commit_offset(
            window._editor.text(), window._viewport.sketch_plane,
            lines, 0.011, 'inward')
        assert isinstance(got, Refusal)
        assert got.message == 'inward offset collapses a segment'
        assert window._editor.text() == RECT
    finally:
        closing(window, destroy=True)


def test_cancel_clears_the_preview_and_writes_nothing(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        lines = _lines(window._editor.text())
        window._viewport.set_overlay_lines(lines)
        window._viewport.set_selected_overlay_lines(lines)
        overlay = _ensure_overlay(window._viewport)
        overlay.set_offset_preview((((0.0, 0.0), (0.04, 0.0)),))
        window._ask_sketch_offset = lambda **_kwargs: None
        window._start_sketch_offset()
        assert overlay.offset_preview == ()
        assert window._editor.text() == RECT
        window._clear_sketch_on_plane()
        assert overlay.offset_preview == ()
    finally:
        closing(window, destroy=True)


def test_dialog_flip_updates_the_overlay_preview(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        lines = _lines(window._editor.text())
        window._viewport.set_overlay_lines(lines)
        window._viewport.set_selected_overlay_lines(lines)
        overlay = _ensure_overlay(window._viewport)
        expected_out = preview_polylines(lines, 0.002, 'outward')
        expected_in = preview_polylines(lines, 0.002, 'inward')
        assert not isinstance(expected_out, Refusal), expected_out
        assert not isinstance(expected_in, Refusal), expected_in
        assert expected_out != expected_in

        def ask(*, distance_m, side, unit, on_change):
            dialog = OffsetEntitiesDialog(
                window, distance_m=distance_m, side=side, unit=unit,
                on_change=on_change)
            try:
                assert overlay.offset_preview == expected_out
                dialog._reverse.setChecked(True)
                _wait_ms(PREVIEW_DEBOUNCE_MS + 30)
                assert overlay.offset_preview == expected_in
                dialog.reject()
            finally:
                dialog.deleteLater()
            return None

        window._ask_sketch_offset = ask
        window._start_sketch_offset()
        assert overlay.offset_preview == ()
    finally:
        closing(window, destroy=True)


def test_key_sketch_offset_dispatches_start_sketch_offset(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        called = []
        window._start_sketch_offset = lambda: called.append(True)
        assert window._act_on_sketch_canvas(KEY_SKETCH_OFFSET) is True
        assert called == [True]
    finally:
        closing(window, destroy=True)
