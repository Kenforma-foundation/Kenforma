"""Sketch enter/exit must not wipe chrome undo (#3336).

Hide a body (chrome records it), enter a sketch, exit the sketch,
Ctrl+Z / Edit ▸ Undo must restore the body. On main,
``_reset_sketch_history_depths(clear_shared=True)`` clears
``ChromeUndoStack`` on sketch enter (``_sync_sketch_draw_mode``) and
again on ``_exit_sketch``, so the hide cannot be undone.

Round 2: a sketch session that changed the source is one shared undo
step. Ctrl+Z after exit restores the pre-sketch buffer; the next
Ctrl+Z undoes the hide. Empty enter/exit pushes nothing.

Round 3: the Edit-menu tooltip names the same seq ``_history_step``
will apply (chrome Hide, not leftover ``Undo Sketch``). A chrome
push also drops leftover QScintilla redo so menu / Ctrl+Y / toolbar
Redo agree and none writes the sketched buffer back.

Round 4: the sitting-sketch floor gates only the Undo key. After
two in-sketch strokes and Ctrl+Z twice, Edit ▸ Redo and the Redo
key are both on; triggering the key twice restores both ``sk.line(``.

Round 5: a toolbar Undo of typed text enables toolbar Redo and
the Redo key immediately. Round 3 gated editor redo on
``_typed_redo_seq``; the QScintilla undo refreshed before that
seq moved.

Offscreen, no GL, no display marker. Real KenformaMainWindow.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.sketch_draw import SketchStroke  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

BLANK = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='blank')
"""


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-3336-sketch-exit-chrome-undo.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._run_now_after_sketch_edit = lambda: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    built._auto_run_cb.setChecked(False)
    built._last_part = object()
    qapp.processEvents()
    yield built
    closing(built)
    qapp.processEvents()


def _hide_body(window, body=None):
    tree = window._viewport._feature_tree_widget
    if body is None:
        body = SimpleNamespace(visible=True)
    tree._apply_visibility(body, False, record=True)
    return body, window._chrome_undo_stack()


def _prepare_blank(window):
    window._editor.setText(BLANK)
    window._last_part = object()
    return window._editor.text()


def _enter_xy(window):
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    assert window._viewport.sketch_draw_mode is True


def _draw_line(window):
    window._on_sketch_drawn(SketchStroke('line', (0.0, 0.0), (0.02, 0.0)))
    assert 'sk.line(' in window._editor.text()


def test_sketch_exit_keeps_chrome_undo(window):
    body, stack = _hide_body(window)
    assert body.visible is False
    assert stack.can_undo
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    window._exit_sketch()
    assert stack.can_undo
    window._undo()
    assert body.visible is True


def test_sketch_enter_keeps_chrome_undo(window):
    body, stack = _hide_body(window)
    assert body.visible is False
    assert stack.can_undo
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    assert stack.can_undo
    assert body.visible is False
    window._exit_sketch()
    assert stack.can_undo
    window._undo()
    assert body.visible is True


def test_sketch_session_undo_restores_pre_sketch_then_hide(window):
    pre = _prepare_blank(window)
    body, stack = _hide_body(window)
    _enter_xy(window)
    _draw_line(window)
    sketched = window._editor.text()
    window._exit_sketch()
    assert window._viewport.sketch_plane is None
    assert window._undo_action.isEnabled()
    window._undo()
    assert window._editor.text() == pre
    assert 'sk.line(' not in window._editor.text()
    assert body.visible is False
    assert stack.can_undo
    window._undo()
    assert body.visible is True
    assert window._editor.text() == pre
    assert sketched != pre


def test_sketch_session_redo_restores_the_sketch(window):
    pre = _prepare_blank(window)
    body, _stack = _hide_body(window)
    _enter_xy(window)
    _draw_line(window)
    sketched = window._editor.text()
    window._exit_sketch()
    window._undo()
    assert window._editor.text() == pre
    assert body.visible is False
    assert window._redo_action.isEnabled()
    window._redo()
    assert window._editor.text() == sketched
    assert 'sk.line(' in window._editor.text()
    assert body.visible is False


def test_empty_sketch_session_keeps_hide_next(window):
    pre = _prepare_blank(window)
    body, stack = _hide_body(window)
    _enter_xy(window)
    window._exit_sketch()
    assert window._editor.text() == pre
    assert stack.can_undo
    assert window._undo_action.isEnabled()
    window._undo()
    assert body.visible is True
    assert window._editor.text() == pre


def test_interleave_hide_sketch_hide_undoes_newest_first(window):
    pre = _prepare_blank(window)
    body_a, _stack = _hide_body(window)
    _enter_xy(window)
    _draw_line(window)
    sketched = window._editor.text()
    window._exit_sketch()
    body_b, stack = _hide_body(window)
    assert body_a.visible is False
    assert body_b.visible is False
    assert stack.can_undo
    window._undo()
    assert body_b.visible is True
    assert body_a.visible is False
    assert window._editor.text() == sketched
    window._undo()
    assert window._editor.text() == pre
    assert body_a.visible is False
    assert body_b.visible is True
    window._undo()
    assert body_a.visible is True
    assert body_b.visible is True
    assert window._editor.text() == pre


def test_new_close_open_clear_chrome_undo(window, tmp_path, monkeypatch):
    monkeypatch.setattr(window, '_confirm_discard', lambda: True)
    body, stack = _hide_body(window)
    assert body.visible is False
    assert stack.can_undo
    window.new_document()
    assert not window._chrome_undo_stack().can_undo

    body, stack = _hide_body(window)
    assert stack.can_undo
    window.close_document()
    assert not window._chrome_undo_stack().can_undo

    body, stack = _hide_body(window)
    assert stack.can_undo
    path = tmp_path / 'l39-3336-open.kenforma'
    path.write_text(BLANK, encoding='utf-8')
    monkeypatch.setattr(
        'kenforma.ui.mainwindow.QFileDialog.getOpenFileName',
        lambda *a, **k: (str(path), ''),
    )
    window.open_document()
    assert not window._chrome_undo_stack().can_undo


def test_hide_b_tooltip_is_not_undo_sketch(window):
    """(a) Hide A, sketch, Hide B: tooltip is not Undo Sketch; Ctrl+Z undoes B."""
    _prepare_blank(window)
    body_a, _stack = _hide_body(window)
    _enter_xy(window)
    _draw_line(window)
    window._exit_sketch()
    body_b, _stack = _hide_body(window)
    window._refresh_undo_redo_actions()
    assert 'Undo Sketch' not in window._undo_action.toolTip()
    window._undo()
    assert body_b.visible is True
    assert body_a.visible is False


def test_redo_after_session_and_hide_is_not_redo_sketch(window):
    """(b) Undo the session then the Hide: tooltip is not Redo Sketch; Ctrl+Y re-hides."""
    pre = _prepare_blank(window)
    body, _stack = _hide_body(window)
    _enter_xy(window)
    _draw_line(window)
    window._exit_sketch()
    window._undo()
    assert window._editor.text() == pre
    window._undo()
    assert body.visible is True
    window._refresh_undo_redo_actions()
    assert 'Redo Sketch' not in window._redo_action.toolTip()
    window._redo()
    assert body.visible is False
    assert window._editor.text() == pre
    assert 'sk.line(' not in window._editor.text()


def test_hide_after_session_undo_disables_all_redo(window, monkeypatch):
    """(c) Undo the session, then Hide: menu / key / toolbar Redo are off.

    Triggering the key slot must not write ``sk.line(`` back.
    """
    pre = _prepare_blank(window)
    _hide_body(window)
    _enter_xy(window)
    _draw_line(window)
    window._exit_sketch()
    window._undo()
    assert window._editor.text() == pre
    assert 'sk.line(' not in window._editor.text()
    _hide_body(window)
    monkeypatch.setattr(window, '_editor_is_focused', lambda: True)
    window._refresh_undo_redo_actions()
    assert not window._redo_action.isEnabled()
    assert not window._redo_key_action.isEnabled()
    assert not window._redo_toolbar_action.isEnabled()
    window._redo_key_action.trigger()
    window._redo_from_keyboard()
    assert 'sk.line(' not in window._editor.text()
    assert window._editor.text() == pre


def test_three_strokes_undo_as_one_session_step(window):
    """(d) Three strokes in one sitting, one Ctrl+Z removes all three."""
    pre = _prepare_blank(window)
    _enter_xy(window)
    window._on_sketch_drawn(SketchStroke('line', (0.0, 0.0), (0.02, 0.0)))
    window._on_sketch_drawn(SketchStroke('line', (0.0, 0.01), (0.02, 0.01)))
    window._on_sketch_drawn(SketchStroke('line', (0.0, 0.02), (0.02, 0.02)))
    assert window._editor.text().count('sk.line(') == 3
    window._exit_sketch()
    window._undo()
    assert window._editor.text() == pre
    assert window._editor.text().count('sk.line(') == 0


def test_sitting_floor_redo_key_restores_both_strokes(window):
    """(e) Two strokes, Ctrl+Z twice: Redo key is on and restores both.

    Round 3 gated the Redo key with ``not floor and menu_redo``, so
    at the sitting floor Edit ▸ Redo stayed on while Ctrl+Y was a
    no-op. The floor gates only Undo; the Redo key follows the menu.
    """
    _prepare_blank(window)
    _enter_xy(window)
    window._on_sketch_drawn(SketchStroke('line', (0.0, 0.0), (0.02, 0.0)))
    window._on_sketch_drawn(SketchStroke('line', (0.0, 0.01), (0.02, 0.01)))
    assert window._editor.text().count('sk.line(') == 2
    window._undo()
    window._undo()
    assert window._editor.text().count('sk.line(') == 0
    window._refresh_undo_redo_actions()
    assert window._redo_action.isEnabled()
    assert window._redo_key_action.isEnabled()
    window._redo_key_action.trigger()
    assert window._editor.text().count('sk.line(') == 1
    window._redo_key_action.trigger()
    assert window._editor.text().count('sk.line(') == 2


def test_toolbar_undo_of_typed_text_enables_redo_immediately(
        window, monkeypatch):
    """(f) Toolbar Undo of typed text enables Redo with no later refresh.

    Round 3 gated editor redo on ``_typed_redo_seq``. The QScintilla
    undo refreshes the actions before that seq moves, so toolbar Redo
    and the Redo key stayed off until a later refresh.
    """
    monkeypatch.setattr(window, '_editor_is_focused', lambda: True)
    _prepare_blank(window)
    window._editor.insert('x')
    window._commit_typed_history()
    assert window._typed_seq
    window._undo_toolbar_action.trigger()
    assert window._redo_toolbar_action.isEnabled()
    assert window._redo_key_action.isEnabled()
