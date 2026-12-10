"""
tests/test_ui_configuration_rename_same_name.py
===============================================
#4540 UXC MED (pre-existing on main): committing a rename to the same
name wrote nothing but the status bar said "Renamed configuration Thin
to Thin. ...". It now closes the field, writes nothing and says
'Name unchanged.'. A case-only change does not take the new path. Offscreen.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, Qt                          # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.part.configuration import (                    # noqa: E402
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.ui.configuration_panel import (                # noqa: E402
    STATUS_RENAME_UNCHANGED,
    ConfigurationPanel,
)

from .test_ui_l15_configuration_rename_delete import (       # noqa: E402
    _HOST,
    _bind_source_run,
    _cube,
    _run,
    _show,
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ConfigurationPanel()
    yield p
    p.close()
    p.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _held():
    return {'text': _HOST, 'apply_calls': [], 'undo': [], 'writes': 0,
            'part': _run(_HOST)}


def test_unchanged_literal():
    assert STATUS_RENAME_UNCHANGED == 'Name unchanged.'


@pytest.mark.parametrize('typed', ['Thin', '  Thin  '])
def test_same_name_writes_nothing_and_says_unchanged(panel, typed):
    held = _held()
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel)
    seen = []
    panel.status_message.connect(seen.append)
    rows = panel.row_names()
    panel.begin_rename('Thin')
    panel._name_edit.setText(typed)
    assert panel.commit_rename() is True
    assert held['writes'] == 0
    assert held['apply_calls'] == []
    assert held['text'] == _HOST
    assert panel.row_names() == rows
    assert panel._renaming is False
    assert panel._rename_old is None
    assert panel._name_edit.isHidden()
    assert panel._caption.isHidden()
    assert seen == ['Name unchanged.']
    assert not any(s.startswith('Renamed configuration') for s in seen)


def test_enter_on_same_name_is_the_same_path(panel):
    held = _held()
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel)
    seen = []
    panel.status_message.connect(seen.append)
    panel.begin_rename('Thin')
    QTest.keyClick(panel._name_edit, Qt.Key.Key_Return)
    assert held['writes'] == 0
    assert panel._name_edit.isHidden()
    assert seen == [STATUS_RENAME_UNCHANGED]


def test_case_only_change_is_not_the_unchanged_path(panel):
    """'THIN' is not the same name: it renames (#4542 LOW FU), not 'unchanged'."""
    held = _held()
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel)
    seen = []
    panel.status_message.connect(seen.append)
    panel.begin_rename('Thin')
    panel._name_edit.setText('THIN')
    assert panel.commit_rename() is True
    assert held['writes'] == 1
    assert panel._renaming is False
    assert 'THIN' in panel.row_names()
    assert STATUS_RENAME_UNCHANGED not in seen


def test_live_target_same_name_does_not_call_rename(panel):
    part = _cube()
    calls = []
    real = part.rename_configuration

    def spy(old, new):
        calls.append((old, new))
        return real(old, new)

    part.rename_configuration = spy
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    panel.begin_rename('Thin')
    assert panel.commit_rename() is True
    assert calls == []
    assert tuple(part.configurations) == (
        DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert seen == [STATUS_RENAME_UNCHANGED]


def test_same_name_hands_focus_to_the_tree(panel):
    held = _held()
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel)
    panel.activateWindow()
    panel.begin_rename('Thin')
    panel._name_edit.setFocus()
    QApplication.processEvents()
    if QApplication.focusWidget() is not panel._name_edit:
        pytest.skip('offscreen platform did not give the field focus')
    assert panel.commit_rename() is True
    QApplication.processEvents()
    assert QApplication.focusWidget() is panel._tree
