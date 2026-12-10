"""
kenforma.ui.rml_dialog
======================
The small Mark-as-rim-leader form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.rml_place.RimLeaderPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_rml_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.rml_place import RimLeaderPlacement


class RimLeaderDialog(QDialog):
    """Face plus the Y14.5 #799 rim-leader circular size."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as rim leader'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('rmlFaceNote')

        self._note = QLabel(
            'Rewrites the last DIAMETER DeclaredDimension '
            'on this face to DimensionKind.DIAMETRAL so the '
            '3D overlay paints the Y14.5 rim leader '
            '(rim arrow + ⌀ prefix; same single-face circular '
            'size as DIAMETER). The kind is still DIAMETRAL '
            '— #799 added no new author switch. A present '
            'to= other face is refused. A linear location, '
            'an angle, a location stack, a radial size, or '
            'a hole callout is refused. Other furniture '
            'stays put: the rim leader replaces the '
            'through-line. The rim leader stays #799. '
            'Declare dimension already offers DIAMETRAL as a '
            'new dimension; this row authors the '
            'rim leader on an existing DIAMETER. '
            'Not a redo of #1379 arrowed span (ORDINATE → '
            'LINEAR), #1372 dimension line, #1364 '
            'offset span, #1353 linear form, #1348 '
            'diametral form (RADIAL → DIAMETRAL on the '
            'same #799 overlay), #1339 radial, #1331 '
            'angular arc, #1325 hole callout, #1319 '
            'through-line diameter, #1309 ordinate form, '
            '#1300 baseline form, #1295 chain form, '
            '#1289 origin circle, #1252 diametral size, '
            '#1128 FCF diametral, #815 through-line '
            'overlay, or #799 circular-leader overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('rmlNote')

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

    def placement(self) -> Optional[RimLeaderPlacement]:
        try:
            return RimLeaderPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as rim leader needs a named face.')
            return
        super().accept()


def ask_rml_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-rim-leader form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.rml_place.RimLeaderPlacement`.
    """
    dialog = RimLeaderDialog(
        parent, face=face, title='Mark as rim leader')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return RimLeaderPlacement(face=face)
