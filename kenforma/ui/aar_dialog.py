"""
kenforma.ui.aar_dialog
======================
The small Mark-as-angular-arc form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.aar_place.AngularArcPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_aar_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.aar_place import AngularArcPlacement


class AngularArcDialog(QDialog):
    """Face plus the Y14.5 §1.8.1 angular arc."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as angular arc'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('aarFaceNote')

        self._note = QLabel(
            'Rewrites the last LINEAR DeclaredDimension '
            'on this face to DimensionKind.ANGULAR so the '
            '3D overlay paints the Y14.5 §1.8.1 angular '
            'arc (vertex + rays + tessellated arc + '
            'tangent arrows; same two-face pair as '
            'LINEAR). The kind is still '
            'ANGULAR — #806 added no new author switch. '
            'A to= other face is required. A size, a '
            'location stack, a circular size, a '
            'through-line diameter, or a hole callout '
            'is refused. Other furniture stays '
            'put: the arc replaces the offset span. '
            'Parallel faces omit the arc rather than '
            'invent a chord. '
            'Declare dimension already offers ANGULAR as a '
            'new dimension; this row authors the '
            'arc on an existing LINEAR. '
            'Not a redo of #1325 hole callout, #1319 '
            'through-line diameter, #1309 '
            'ordinate form, #1300 baseline form, #1295 '
            'chain form, #1289 origin circle, or #806 '
            'angular-arc overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('aarNote')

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

    def placement(self) -> Optional[AngularArcPlacement]:
        try:
            return AngularArcPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as angular arc needs a named face.')
            return
        super().accept()


def ask_aar_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-angular-arc form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.aar_place.AngularArcPlacement`.
    """
    dialog = AngularArcDialog(
        parent, face=face, title='Mark as angular arc')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return AngularArcPlacement(face=face)
