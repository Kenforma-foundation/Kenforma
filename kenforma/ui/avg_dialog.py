"""
kenforma.ui.avg_dialog
======================
The small Mark-as-average form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.avg_place.AveragePlacement`;
this widget only confirms the face. Tests that do not
need a dialog stub ``KenformaMainWindow._ask_avg_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.avg_place import AveragePlacement


class AverageDialog(QDialog):
    """Face plus the Y14.5 average flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as average'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('avgFaceNote')

        self._note = QLabel(
            'Adds average=True to the last size or location '
            'dimension on this face so a Y14.5 average (AVG) '
            'size or location can be authored. '
            'The face must already carry a dimension — Declare '
            'dimension authors the size; this row authors the flag. '
            'An angle is refused — average comes from a '
            'size or location. A reference dimension is refused — '
            'informational parentheses are not a size to put on an '
            'average. The Drawings average furniture stays on '
            'Drawings Wave 177; this chrome does not claim that '
            'glyph.')
        self._note.setWordWrap(True)
        self._note.setObjectName('avgNote')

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

    def placement(self) -> Optional[AveragePlacement]:
        try:
            return AveragePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as average needs a named face.')
            return
        super().accept()


def ask_avg_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-average form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.avg_place.AveragePlacement`.
    """
    dialog = AverageDialog(
        parent, face=face, title='Mark as average')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return AveragePlacement(face=face)
