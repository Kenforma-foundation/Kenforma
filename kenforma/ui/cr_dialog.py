"""
kenforma.ui.cr_dialog
=====================
The small Mark-as-CR form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.cr_place.ControlledRadiusPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_cr_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.cr_place import ControlledRadiusPlacement


class ControlledRadiusDialog(QDialog):
    """Face plus the Y14.5 §1.8.2.1 controlled-radius note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as CR'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('crFaceNote')

        self._note = QLabel(
            'Adds controlled_radius=True to the last dimension on '
            'this face. The 3D overlay paints CR '
            '(Y14.5 §1.8.2.1). A diameter, linear, angular, '
            'ordinate, baseline, chain, origin, or hole '
            'dimension is refused — those are not a '
            'controlled radius. A spherical size is refused '
            'too: SR and CR are different letters.')
        self._note.setWordWrap(True)
        self._note.setObjectName('crNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def placement(self) -> Optional[ControlledRadiusPlacement]:
        try:
            return ControlledRadiusPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as CR needs a named face.')
            return
        super().accept()


def ask_cr_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-CR form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.cr_place.ControlledRadiusPlacement`.
    """
    dialog = ControlledRadiusDialog(parent, face=face, title='Mark as CR')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ControlledRadiusPlacement(face=face)
