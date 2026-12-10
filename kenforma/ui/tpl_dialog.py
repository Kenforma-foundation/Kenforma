"""
kenforma.ui.tpl_dialog
======================
The small Mark-as-tangent-plane form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.tpl_place.TangentPlanePlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_tpl_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.tpl_place import TangentPlanePlacement


class TangentPlaneDialog(QDialog):
    """Face plus the Y14.5 Ⓣ note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as tangent plane'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('tplFaceNote')

        self._note = QLabel(
            'Adds tangent_plane=True to the last size or angle '
            'dimension on this face so the 3D overlay paints '
            'Ⓣ (Y14.5 tangent plane). '
            'Declare dimension still writes the size without '
            'the note (#1062). An ordinate, baseline, '
            'chain, origin, or hole dimension is refused — '
            'those are not a tangent-plane note. Other furniture '
            'stays put: Ⓣ composes with Ⓔ, Ⓕ, Ⓟ, Ⓘ, nX, TYP, '
            'EQ SP, ◎, THRU, ST, ±, and the rest of the size '
            'letters. An angle is allowed. An FCF-cell Ⓣ stays '
            'later.')
        self._note.setWordWrap(True)
        self._note.setObjectName('tplNote')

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

    def placement(self) -> Optional[TangentPlanePlacement]:
        try:
            return TangentPlanePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as tangent plane needs a named face.')
            return
        super().accept()


def ask_tpl_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-tangent-plane form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.tpl_place.TangentPlanePlacement`.
    """
    dialog = TangentPlaneDialog(parent, face=face, title='Mark as tangent plane')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return TangentPlanePlacement(face=face)
