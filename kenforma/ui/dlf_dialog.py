"""
kenforma.ui.dlf_dialog
======================
The small Mark-as-diametral-form form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.dlf_place.DiametralFormPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_dlf_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.dlf_place import DiametralFormPlacement


class DiametralFormDialog(QDialog):
    """Face plus the Y14.5 §1.8.2 circular-leader diameter."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as diametral form'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('dlfFaceNote')

        self._note = QLabel(
            'Rewrites the last RADIAL DeclaredDimension '
            'on this face to DimensionKind.DIAMETRAL so the '
            '3D overlay paints the Y14.5 §1.8.2 circular '
            'leader (rim arrow + diameter prefix; same '
            'single-face circular size as RADIAL). The kind '
            'is still DIAMETRAL — #799 added no new author '
            'switch. A to= other face is refused. A linear '
            'location, an angle, a location stack, a '
            'through-line diameter, or a hole callout is '
            'refused. Other furniture stays put: the '
            'diameter prefix replaces the R prefix. The rim '
            'arrow stays #799. '
            'Declare dimension already offers DIAMETRAL as a '
            'new dimension; this row authors the '
            'circular leader on an existing RADIAL. '
            'Not a redo of #1339 radial, #1331 angular '
            'arc, #1325 hole callout, #1319 through-line '
            'diameter, #1309 ordinate form, #1300 baseline '
            'form, #1295 chain form, #1289 origin circle, '
            '#1252 diametral size, #1128 FCF diametral, or '
            '#799 circular-leader overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('dlfNote')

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

    def placement(self) -> Optional[DiametralFormPlacement]:
        try:
            return DiametralFormPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as diametral form needs a named face.')
            return
        super().accept()


def ask_dlf_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-diametral-form form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.dlf_place.DiametralFormPlacement`.
    """
    dialog = DiametralFormDialog(
        parent, face=face, title='Mark as diametral form')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return DiametralFormPlacement(face=face)
