"""
kenforma.ui.cs_dialog
=====================
The small Mark-as-countersink form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.cs_place.CountersinkPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_cs_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.cs_place import CountersinkPlacement


class CountersinkDialog(QDialog):
    """Face plus the Y14.5 §6.3.13 countersink note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as countersink'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('csFaceNote')

        self._note = QLabel(
            'Adds countersink=True to the last dimension on '
            'this face. The 3D overlay paints ⌵ '
            '(Y14.5 §6.3.13). A linear, radial, angular, '
            'ordinate, baseline, chain, origin, or hole '
            'dimension is refused — those are not a '
            'countersink. A spherical size, a square size, '
            'a depth, a controlled radius and a counterbore '
            'are refused too: S⌀ / SR, □, ↧, CR and ⌴ '
            'are different letters from ⌵.')
        self._note.setWordWrap(True)
        self._note.setObjectName('csNote')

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

    def placement(self) -> Optional[CountersinkPlacement]:
        try:
            return CountersinkPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as countersink needs a named face.')
            return
        super().accept()


def ask_cs_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-countersink form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.cs_place.CountersinkPlacement`.
    """
    dialog = CountersinkDialog(parent, face=face, title='Mark as countersink')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return CountersinkPlacement(face=face)
