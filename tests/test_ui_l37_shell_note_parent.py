"""
tests/test_ui_l37_shell_note_parent.py
======================================
Shell dialog read-only notes are children of the dialog (UI #4001 F-1).

``ShellDialog`` built ``shellOpeningsNote`` and ``shellFaceThicknessNote``
as parentless ``QLabel`` objects and added them to the form only when the
field is read-only. On a writable dialog they stayed hidden top-level
widgets for as long as the Python wrapper lived, so a closed shell dialog
left two top-levels behind (the l7 leak #4001's per-test snapshot saw).
Display tier, no grab.

Behaviour mutant table:

=====  =====================================================  ======================================================
id     mutant                                                 pin
=====  =====================================================  ======================================================
P1     ``_openings_note`` built without the dialog parent     ``test_writable_dialog_leaves_no_note_top_levels``
P2     ``_override_note`` built without the dialog parent     ``test_writable_dialog_leaves_no_note_top_levels``
P3     drop the ``hide()`` of an unplaced note                ``test_writable_dialog_notes_are_hidden_children``
=====  =====================================================  ======================================================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtWidgets import QApplication, QLabel  # noqa: E402

from kenforma.ui.shell_dialog import ShellDialog  # noqa: E402

from ._ui_window import _flush_deferred_delete  # noqa: E402

_NOTES = ('shellOpeningsNote', 'shellFaceThicknessNote')


@pytest.fixture
def app():
    yield QApplication.instance() or QApplication([])


def _note_tops(app):
    return sorted(
        w.objectName() for w in app.topLevelWidgets()
        if isinstance(w, QLabel) and w.objectName() in _NOTES)


def _close(dialog):
    dialog.close()
    dialog.deleteLater()
    _flush_deferred_delete()


def test_writable_dialog_leaves_no_note_top_levels(app):
    before = _note_tops(app)
    dialog = ShellDialog(None, thickness=2.0)
    try:
        dialog.show()
        QApplication.processEvents()
        assert _note_tops(app) == before
    finally:
        _close(dialog)
    # The Python wrapper is still alive here; nothing may wait for GC.
    assert _note_tops(app) == before


def test_writable_dialog_notes_are_hidden_children(app):
    dialog = ShellDialog(None, thickness=2.0)
    try:
        dialog.show()
        QApplication.processEvents()
        for note in (dialog._openings_note, dialog._override_note):
            assert note.parent() is dialog
            assert note.isHidden()
            assert not note.isVisible()
    finally:
        _close(dialog)


def test_read_only_dialog_shows_both_notes_in_the_form(app):
    dialog = ShellDialog(
        None, thickness=2.0,
        openings_writable=False, face_thickness_writable=False)
    try:
        dialog.show()
        QApplication.processEvents()
        for note in (dialog._openings_note, dialog._override_note):
            assert note.parent() is dialog
            assert note.isVisible()
            assert note.height() > 0
        assert _note_tops(app) == []
    finally:
        _close(dialog)
