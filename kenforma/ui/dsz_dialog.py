"""
kenforma.ui.dsz_dialog
======================
The small Mark-as-diametral-size form — the face
the menu just picked (chrome; it stays put). Not
a SolidWorks annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.dsz_place.DiametralSizePlacement`;
this widget only confirms the face. Tests that do
not need a dialog stub
``KenformaMainWindow._ask_dsz_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.dsz_place import DiametralSizePlacement


class DiametralSizeDialog(QDialog):
    """Face plus the Y14.5 diametral-size (⌀) flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as diametral size'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('dszFaceNote')

        self._note = QLabel(
            'Adds diametral=True to the last DeclaredDimension '
            'on this face so a Y14.5 diametral (⌀) size form '
            'can be authored. The face must already carry a '
            'dimension — Declare dimension authors the size; '
            'this row authors the prefix. LINEAR, RADIAL, '
            'DIAMETER, DIAMETRAL, and ANGULAR take the mark; '
            'a location stack or a hole callout is refused. '
            'DIAMETER / DIAMETRAL already letter ⌀; the flag '
            'does not double-letter. The Drawings ⌀ furniture '
            'stays on Drawings; this chrome does not claim '
            'that glyph. Not a redo of Mark as diametral on '
            'an FCF zone (#1128) or Mark as asymmetric '
            'plus/minus (#1239). DualBrep / CADFS parked; '
            'Decision 9 held.')
        self._note.setWordWrap(True)
        self._note.setObjectName('dszNote')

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

    def placement(self) -> Optional[DiametralSizePlacement]:
        try:
            return DiametralSizePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as diametral size needs a named face.')
            return
        super().accept()


def ask_dsz_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-diametral-size form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.dsz_place.DiametralSizePlacement`.
    """
    dialog = DiametralSizeDialog(
        parent, face=face, title='Mark as diametral size')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return DiametralSizePlacement(face=face)
