"""
kenforma.ui.nts_dialog
======================
The small Mark-as-not-to-scale form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.nts_place.NtsPlacement`; this widget
only confirms the face. Tests that do not need a dialog stub
``KenformaMainWindow._ask_nts_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.nts_place import NtsPlacement


class NtsDialog(QDialog):
    """Face plus the Y14.5 §1.7.12 underline note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as not to scale'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('ntsFaceNote')

        self._note = QLabel(
            'Adds not_to_scale=True to the last dimension on '
            'this face. The 3D overlay underlines the printed '
            'value (Y14.5 §1.7.12).')
        self._note.setWordWrap(True)
        self._note.setObjectName('ntsNote')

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

    def placement(self) -> Optional[NtsPlacement]:
        try:
            return NtsPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as not to scale needs a named face.')
            return
        super().accept()


def ask_nts_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-not-to-scale form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.nts_place.NtsPlacement`.
    """
    dialog = NtsDialog(parent, face=face, title='Mark as not to scale')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return NtsPlacement(face=face)
