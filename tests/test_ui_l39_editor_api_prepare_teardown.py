"""
tests/test_ui_l39_editor_api_prepare_teardown.py
================================================
A KenformaEditor destroyed while QsciAPIs.prepare() runs does not crash.

``KenformaEditor._setup_autocomplete`` calls ``QsciAPIs.prepare()``,
which builds the completion list on a worker thread. An editor freed
inside that window (the unparented editor in
tests/test_ui_revolve_dialog.py::test_one_editor_undo_restores_the_source,
freed as the test returns) deleted the lexer and its APIs under the
running worker: the l35_07 gw7 SIGSEGV (serial offscreen base 6 of 54
file runs; fixed 0 of 45). The editor now connects ``destroyed`` to
``QsciAPIs.cancelPreparation``. QWidget emits ``destroyed`` before it
deletes its children, so the worker is stopped while the lexer is
whole. ``cancelPreparation`` is not a Qt slot, so PyQt calls it through
a Python proxy that Qt does not disconnect when the APIs die; the APIs
must stay a child of the lexer, a child of the editor (pinned below).

The crash is process-level, so the loop runs in a child process with
its own QApplication.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

_ROOT = Path(__file__).resolve().parent.parent

_CHILD = r"""
import sys
sys.path.insert(0, {root!r})
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from kenforma.ui.editor import KenformaEditor
for _ in range({n}):
    editor = KenformaEditor()
    editor.setText('x = 1\n')
    del editor
print('DONE')
"""


def test_editors_freed_mid_prepare_do_not_crash():
    _run_child(_CHILD)


_PARENTED = r"""
import sys
sys.path.insert(0, {root!r})
from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import QApplication, QWidget
app = QApplication.instance() or QApplication([])
from kenforma.ui.editor import KenformaEditor
for _ in range({n}):
    host = QWidget()
    KenformaEditor(host).setText('x = 1\n')
    host.deleteLater()
    del host
    # Only the DeferredDelete: with a full processEvents() here the
    # pin passes on main (0 of 30000 editors crashed without the
    # connect), so it would not catch a revert.
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
print('DONE')
"""


def _run_child(src: str) -> None:
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen',
               PYTHONPATH=str(_ROOT))
    proc = subprocess.run(
        [sys.executable, '-X', 'faulthandler', '-c',
         src.format(root=str(_ROOT), n=300)],
        cwd=str(_ROOT), env=env, capture_output=True, text=True,
        timeout=300)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-2000:]
    assert 'DONE' in out, out[-2000:]


def test_parented_editors_deleted_mid_prepare_do_not_crash():
    _run_child(_PARENTED)


def test_apis_outlive_the_editor_destroyed_signal():
    """The proxy calls a freed QsciAPIs if the APIs die first: keep them
    a grandchild of the editor, so ``destroyed`` reaches them whole."""
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from kenforma.ui.editor import KenformaEditor
    editor = KenformaEditor()
    try:
        assert editor._apis.parent() is editor._lexer
        assert editor._lexer.parent() is editor
        assert editor.lexer() is editor._lexer
        assert editor._lexer.apis() is editor._apis
    finally:
        editor.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
