"""
kenforma.ui.dp_dialog
=====================
The small Mark-as-deep form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.dp_place.DeepPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_dp_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.dp_place import DeepPlacement


class DeepDialog(QDialog):
    """Face plus the Y14.5 §1.8.7 depth / deep note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as deep'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('dpFaceNote')

        self._note = QLabel(
            'Adds depth=True to the last dimension on '
            'this face. The 3D overlay paints ↧ '
            '(Y14.5 §1.8.7). A diameter, radial, angular, '
            'ordinate, baseline, chain, origin, or hole '
            'dimension is refused — those are not a '
            'depth. A square size, a spherical size and a '
            'controlled radius are refused too: □, '
            'S⌀ / SR and CR are different letters from ↧.')
        self._note.setWordWrap(True)
        self._note.setObjectName('dpNote')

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

    def placement(self) -> Optional[DeepPlacement]:
        try:
            return DeepPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as deep needs a named face.')
            return
        super().accept()


def ask_dp_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-deep form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.dp_place.DeepPlacement`.
    """
    dialog = DeepDialog(parent, face=face, title='Mark as deep')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return DeepPlacement(face=face)
