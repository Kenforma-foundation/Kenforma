"""
kenforma.ui.st_dialog
=====================
The small Mark-as-ST form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.st_place.StatisticalPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_st_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.st_place import StatisticalPlacement


class StatisticalDialog(QDialog):
    """Face plus the Y14.5 §2.17 ST note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as ST'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('stFaceNote')

        self._note = QLabel(
            'Adds statistical=True to the last dimension on '
            'this face. The 3D overlay letters ST after the '
            'plus-minus band (Y14.5 §2.17). That band is '
            'required; a nominal without bounds is not '
            'statistical.')
        self._note.setWordWrap(True)
        self._note.setObjectName('stNote')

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

    def placement(self) -> Optional[StatisticalPlacement]:
        try:
            return StatisticalPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as ST needs a named face.')
            return
        super().accept()


def ask_st_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-ST form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.st_place.StatisticalPlacement`.
    """
    dialog = StatisticalDialog(parent, face=face, title='Mark as ST')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return StatisticalPlacement(face=face)
