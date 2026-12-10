"""
kenforma.ui.drv_dialog
======================
The small Mark-as-derived form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.drv_place.DerivedPlacement`;
this widget only confirms the face. Tests that do not
need a dialog stub ``KenformaMainWindow._ask_drv_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.drv_place import DerivedPlacement


class DerivedDialog(QDialog):
    """Face plus the Y14.5 derived-feature flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as derived'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('drvFaceNote')

        self._note = QLabel(
            'Adds derived=True to the last size or location '
            'dimension on this face so a Y14.5 derived feature '
            '(axis / median plane / center point) can be authored. '
            'The face must already carry a dimension — Declare '
            'dimension authors the size; this row authors the flag. '
            'An angle is refused — derived features come from a '
            'size or location. A reference dimension is refused — '
            'informational parentheses are not a feature to derive '
            'from. The Drawings derived-feature furniture stays on '
            'Drawings Wave 175; this chrome does not claim that '
            'glyph.')
        self._note.setWordWrap(True)
        self._note.setObjectName('drvNote')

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

    def placement(self) -> Optional[DerivedPlacement]:
        try:
            return DerivedPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as derived needs a named face.')
            return
        super().accept()


def ask_drv_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-derived form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.drv_place.DerivedPlacement`.
    """
    dialog = DerivedDialog(
        parent, face=face, title='Mark as derived')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return DerivedPlacement(face=face)
