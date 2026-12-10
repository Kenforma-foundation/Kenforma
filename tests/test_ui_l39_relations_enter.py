"""
tests/test_ui_l39_relations_enter.py
====================================
Enter on the sketch Relations dock's lists stays in the dock; it no
longer reaches the main window and finishes the sketch.

Item views ignore Return / Enter, so on main the key goes on to the
dock's parents. ``KenformaMainWindow.keyPressEvent`` reads an Enter that
reaches it while a sketch plane sits as "commit the pending tool or
exit the sketch", so pressing Enter on a relation row (or an Entities
row) ends the sketch the user is constraining. Neither list has an
Enter action, so the panel's existing list filters now accept the key
and stop it. Delete on the Relations list is unchanged.

Two pins: a plain host widget records any key that escapes the panel,
and a real main window (no GL; sketch-active and the commit/exit hooks
patched on the instance) records whether Enter on either list asks it
to exit the sketch. Offscreen, no grab; the window is destroyed in the
test that built it.

Behaviour mutant table:

=====  ==============================================  ==============================================
id     mutant                                          pin
=====  ==============================================  ==============================================
E1     Relations filter lets Enter go on               ``test_enter_stays_in_the_panel[relations]``
E2     Entities list not watched for keys              ``test_enter_stays_in_the_panel[entities]``
E3     both (main)                                     ``test_enter_on_a_list_does_not_exit_the_sketch``
E4     Enter branch also swallows Delete               ``test_delete_still_deletes_the_selected_rows``
E5     a list filter stops every key                   ``test_other_keys_still_reach_the_host``
E6     Escape stopped on a list                        ``test_other_keys_still_reach_the_host``,
                                                       ``test_escape_on_a_list_still_cancels_the_sketch``
E7     only unmodified Enter stopped                   ``test_enter_stays_in_the_panel[*-kp]``
=====  ==============================================  ==============================================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtCore import Qt                                   # noqa: E402
from PyQt6.QtTest import QTest                                # noqa: E402
from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication, QVBoxLayout, QWidget,
)

from kenforma.ui.sketch_relation_panel import (               # noqa: E402
    SketchRelationsPanel,
)

LISTS = {'relations': '_list', 'entities': '_entities'}
KP = Qt.KeyboardModifier.KeypadModifier
NONE = Qt.KeyboardModifier.NoModifier
KEYS = [
    pytest.param(Qt.Key.Key_Return, NONE, id='return'),
    pytest.param(Qt.Key.Key_Enter, NONE, id='enter'),
    pytest.param(Qt.Key.Key_Enter, KP, id='kp'),
]
OTHER = [
    pytest.param(Qt.Key.Key_Escape, NONE, id='esc'),
    pytest.param(Qt.Key.Key_Up, NONE, id='up'),
    pytest.param(Qt.Key.Key_Delete, NONE, id='del'),
    pytest.param(Qt.Key.Key_Backspace, NONE, id='bs'),
    pytest.param(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier, id='ctrl-z'),
]


class _Host(QWidget):
    """Stands in for the main window; records keys that reach it."""

    def __init__(self):
        super().__init__()
        self.keys = []
        self.panel = SketchRelationsPanel()
        QVBoxLayout(self).addWidget(self.panel)

    def keyPressEvent(self, event):
        self.keys.append(event.key())
        super().keyPressEvent(event)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def host(qapp):
    h = _Host()
    yield h
    h.close()
    h.deleteLater()
    QApplication.processEvents()


@pytest.mark.parametrize('key,mod', KEYS)
@pytest.mark.parametrize('which', sorted(LISTS))
def test_enter_stays_in_the_panel(host, which, key, mod):
    QTest.keyClick(getattr(host.panel, LISTS[which]), key, mod)
    assert host.keys == []


@pytest.mark.parametrize('key,mod', OTHER)
@pytest.mark.parametrize('which', sorted(LISTS))
def test_other_keys_still_reach_the_host(host, which, key, mod):
    # Empty lists, nothing selected: the lists have no use for these.
    QTest.keyClick(getattr(host.panel, LISTS[which]), key, mod)
    assert key in host.keys


def test_delete_still_deletes_the_selected_rows(host, monkeypatch):
    heard = []
    host.panel.delete_requested.connect(lambda: heard.append('delete'))
    monkeypatch.setattr(host.panel, 'selected_rows', lambda: ['row'])
    QTest.keyClick(host.panel._list, Qt.Key.Key_Delete)
    assert heard == ['delete']


def test_enter_on_a_list_does_not_exit_the_sketch(qapp):
    from ._ui_window import closing, without_gl
    from kenforma.ui.mainwindow import KenformaMainWindow

    with without_gl():
        window = KenformaMainWindow()
    try:
        calls = []
        window._sketch_canvas_active = lambda: True
        window._consume_enter_for_sketch_tool = lambda: False
        window._exit_sketch = lambda: calls.append('exit')
        panel = window._relations_panel
        for name in sorted(LISTS):
            QTest.keyClick(getattr(panel, LISTS[name]), Qt.Key.Key_Return)
            QApplication.processEvents()
        assert calls == []
        # The hooks are live: Enter on the window itself still exits.
        QTest.keyClick(window, Qt.Key.Key_Return)
        assert calls == ['exit']
    finally:
        closing(window, destroy=True)


def test_escape_on_a_list_still_cancels_the_sketch(qapp):
    from ._ui_window import closing, without_gl
    from kenforma.ui.mainwindow import KenformaMainWindow

    with without_gl():
        window = KenformaMainWindow()
    try:
        calls = []
        window._smart_dimension_escape = lambda: False
        window._cancel_sketch_on_plane = lambda: calls.append('cancel') or True
        panel = window._relations_panel
        for name in sorted(LISTS):
            QTest.keyClick(getattr(panel, LISTS[name]), Qt.Key.Key_Escape)
            QApplication.processEvents()
        assert calls == ['cancel', 'cancel']
    finally:
        closing(window, destroy=True)
