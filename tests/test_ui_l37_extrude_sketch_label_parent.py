"""
tests/test_ui_l37_extrude_sketch_label_parent.py
================================================
Extrude dialog sketch label is a child of the dialog (UI #4001 F-1 class).

``ExtrudeDialog`` built ``extrudeSketchName`` as a parentless ``QLabel``
and added it to the form only when a sketch name was given. Without one,
the label stayed a hidden top-level widget for as long as the Python
wrapper lived, so a closed extrude dialog left a top-level behind.
Display tier, no grab.

Behaviour mutant table:

=====  =================================================  ===================================================
id     mutant                                             pin
=====  =================================================  ===================================================
P1     ``_sketch`` built without the dialog parent        ``test_unnamed_dialog_leaves_no_label_top_level``
P2     drop the ``hide()`` of the unplaced label          ``test_unnamed_dialog_label_is_hidden_child``
P3     always lay the sketch row out                      ``test_unnamed_dialog_label_is_hidden_child``
=====  =================================================  ===================================================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtWidgets import QApplication, QLabel  # noqa: E402

from kenforma.ui.extrude_dialog import ExtrudeDialog  # noqa: E402

from ._ui_window import _flush_deferred_delete  # noqa: E402

_NAME = 'extrudeSketchName'


@pytest.fixture
def app():
    yield QApplication.instance() or QApplication([])


def _label_tops(app):
    return [
        w for w in app.topLevelWidgets()
        if isinstance(w, QLabel) and w.objectName() == _NAME]


def _close(dialog):
    dialog.close()
    dialog.deleteLater()
    _flush_deferred_delete()


def test_unnamed_dialog_leaves_no_label_top_level(app):
    before = len(_label_tops(app))
    dialog = ExtrudeDialog(None)
    try:
        dialog.show()
        QApplication.processEvents()
        assert len(_label_tops(app)) == before
    finally:
        _close(dialog)
    # The Python wrapper is still alive here; nothing may wait for GC.
    assert len(_label_tops(app)) == before


def test_unnamed_dialog_label_is_hidden_child(app):
    dialog = ExtrudeDialog(None)
    try:
        dialog.show()
        QApplication.processEvents()
        label = dialog._sketch
        assert label.parent() is dialog
        assert label.isHidden()
        assert not label.isVisible()
        assert label.text() == ''
    finally:
        _close(dialog)


def test_named_dialog_shows_the_sketch_row(app):
    dialog = ExtrudeDialog(None, sketch_name='Sketch1')
    try:
        dialog.show()
        QApplication.processEvents()
        label = dialog._sketch
        assert label.parent() is dialog
        assert label.isVisible()
        assert label.text() == 'Sketch1'
        assert label.height() > 0
        assert _label_tops(app) == []
    finally:
        _close(dialog)
