"""
kenforma.ui.ind_dialog
======================
The small Mark-as-independency form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.ind_place.IndependencyPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_ind_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.ind_place import IndependencyPlacement


class IndependencyDialog(QDialog):
    """Face plus the Y14.5 Ⓘ note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as independency'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('indFaceNote')

        self._note = QLabel(
            'Adds independency=True to the last feature-of-size '
            'dimension on this face so the 3D overlay paints '
            'Ⓘ (Y14.5 independency; Rule #1 does not apply). '
            'Declare dimension still writes the size without '
            'the note (#1057). An angular, ordinate, baseline, '
            'chain, origin, or hole dimension is refused — '
            'those are not an independency note. Other furniture '
            'stays put: Ⓘ composes with Ⓔ, Ⓕ, Ⓟ, nX, TYP, '
            'EQ SP, ◎, THRU, ST, ±, and the rest of the size '
            'letters. An FCF-cell Ⓘ stays later.')
        self._note.setWordWrap(True)
        self._note.setObjectName('indNote')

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

    def placement(self) -> Optional[IndependencyPlacement]:
        try:
            return IndependencyPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as independency needs a named face.')
            return
        super().accept()


def ask_ind_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-independency form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.ind_place.IndependencyPlacement`.
    """
    dialog = IndependencyDialog(parent, face=face, title='Mark as independency')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return IndependencyPlacement(face=face)
