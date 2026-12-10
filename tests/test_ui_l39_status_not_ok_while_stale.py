"""#3087 M5 repro: the status bar must not say OK while the result is stale."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtWidgets import QApplication                     # noqa: E402

GOOD = ("from kenforma.units import mm\nfrom kenforma.part import Part\n\n"
        "part = Part(name='blank')\n")


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _status(window):
    return window._statusbar._msg_label.text()


@pytest.mark.parametrize('how', ['undo', 'redo'])
def test_status_is_not_ok_while_the_panel_is_stale(qapp, how):
    from ._ui_window import closing, without_gl
    from kenforma.ui.mainwindow import KenformaMainWindow

    with without_gl():
        window = KenformaMainWindow()
    try:
        window._editor.setText(GOOD)
        window._run_now()
        window._editor.insertAt('# edited\n', 0, 0)   # undoable buffer edit
        window._run_now()
        assert window._error_panel._state == 'ok'
        assert _status(window) == 'OK'
        from kenforma.ui.undo_scope import apply_editor_redo, apply_editor_undo
        assert apply_editor_undo(window._editor)     # editor Ctrl+Z
        window._after_editor_buffer_history()        # no Run yet
        if how == 'redo':
            window._run_now()
            assert _status(window) == 'OK'
            assert apply_editor_redo(window._editor)  # editor Ctrl+Shift+Z
            window._after_editor_buffer_history()
        qapp.processEvents()
        state = window._error_panel._state
        text = _status(window)
        assert not (text == 'OK' and state != 'ok'), (how, state, text)
        assert state == 'stale', (how, state, text)
    finally:
        closing(window, destroy=True)
