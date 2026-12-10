"""
tests/test_ui_configuration_name_blur_popup.py
==============================================
#4540 UXC MED 1: a real QComboBox.showPopup() while the Configurations
dock name field is focused must not write the name.

showPopup delivers two FocusOut events: first PopupFocusReason with
focus still on configurationName (already ignored), then
OtherFocusReason onto the combo's QListView. OtherFocusReason is a
commit reason, so _commit_on_blur must also return when a popup is
active or the new focus widget lives in a Qt.Popup window.

Offscreen, no display mark, no widget grab. Imports
tests/_ui_window helpers only.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtCore import QSettings, Qt                       # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import (                                # noqa: E402
    QApplication, QComboBox, QLineEdit,
)

from kenforma.part import Material, Part                     # noqa: E402
from kenforma.part.configuration import (                    # noqa: E402
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.ui.configuration_panel import STATUS_ADD       # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.units import UnitSystem, degree, mm            # noqa: E402
from ._ui_window import closing, without_gl                  # noqa: E402


NAME = 'Wide'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'config-name-blur-popup.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        w = KenformaMainWindow()
    w.show()
    w.activateWindow()
    w._show_configurations_dock()
    qapp.processEvents()
    yield w
    closing(w, destroy=True)
    qapp.processEvents()


def _part():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='dock_block',
        material=Material.aluminum(),
    )
    part.add_configuration('Thin')
    stack = getattr(part, '_undo_stack', None)
    if stack is not None:
        stack.clear()
    return part


def _undo_len(part) -> int:
    return len(getattr(part, '_undo_stack', ()) or ())


def _popup_open(combo) -> bool:
    view = combo.view()
    return (
        QApplication.activePopupWidget() is not None
        or (view is not None and view.isVisible())
    )


def _open_popup(combo, qapp) -> None:
    for _attempt in range(6):
        combo.showPopup()
        for _ in range(12):
            qapp.processEvents()
            if _popup_open(combo):
                return
            QTest.qWait(16)
        combo.hidePopup()
        qapp.processEvents()
    pytest.fail('combo popup did not open')


def test_combo_show_popup_does_not_commit_the_name(window, qapp):
    panel = window._configuration_panel
    # In-memory add, same as the #4540 blur pins: a source write would
    # hide a commit that refused in the editor.
    panel.bind_source(None)
    panel.bind_apply(None)
    part = _part()
    panel.load(part)

    combo = QComboBox(panel)
    combo.setObjectName('plantedCombo')
    combo.addItems(['Alpha', 'Beta'])
    combo.move(8, 8)
    combo.show()
    other = QLineEdit(panel)
    other.setObjectName('blurTarget')
    other.move(8, 40)
    other.show()
    qapp.processEvents()

    panel.begin_add()
    qapp.processEvents()
    panel._name_edit.setText(NAME)
    panel._name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    assert QApplication.focusWidget() is panel._name_edit
    assert panel._name_edit.isVisible()

    seen = []
    panel.status_message.connect(seen.append)
    before = _undo_len(part)

    _open_popup(combo, qapp)

    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert _undo_len(part) == before
    assert panel._name_edit.isVisible()
    assert panel._name_edit.text() == NAME
    assert seen == []

    combo.hidePopup()
    qapp.processEvents()
    other.setFocus(Qt.FocusReason.MouseFocusReason)
    qapp.processEvents()

    assert NAME in part.configurations
    assert _undo_len(part) == before + 1
    assert seen == [STATUS_ADD.format(name=NAME)]
    assert panel._name_edit.isHidden()
