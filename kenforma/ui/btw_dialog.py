"""
kenforma.ui.btw_dialog
======================
The small Mark-as-between form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.btw_place.BetweenPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_btw_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.btw_place import BetweenPlacement


class BetweenDialog(QDialog):
    """Face plus the Y14.5 §3.3.19 ↔ note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as between'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('btwFaceNote')

        self._note = QLabel(
            'Adds between=True to the last dimension on '
            'this face. The 3D overlay paints ↔ '
            '(Y14.5 §3.3.19). An ordinate, baseline, chain, '
            'origin, or hole dimension is refused — those '
            'are not a between note. Other furniture '
            'stays put: ↔ composes with nX, TYP, THRU, '
            'EQ SP, CF, × 45°, and the rest of the size / '
            'angle letters. Named extremities A and B after '
            '↔ are between_from / between_to in the source. '
            'Mark as between A/B authors that pair.')
        self._note.setWordWrap(True)
        self._note.setObjectName('btwNote')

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

    def placement(self) -> Optional[BetweenPlacement]:
        try:
            return BetweenPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as between needs a named face.')
            return
        super().accept()


def ask_btw_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-between form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.btw_place.BetweenPlacement`.
    """
    dialog = BetweenDialog(parent, face=face, title='Mark as between')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return BetweenPlacement(face=face)
