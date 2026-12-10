"""
kenforma.ui.crl_dialog
======================
The small Mark-as-circular-leader form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.crl_place.CircularLeaderPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_crl_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.crl_place import CircularLeaderPlacement


class CircularLeaderDialog(QDialog):
    """Face plus the Y14.5 #799 circular-leader circular size."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as circular leader'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('crlFaceNote')

        self._note = QLabel(
            'Rewrites the last HOLE DeclaredDimension '
            'on this face to DimensionKind.DIAMETRAL so the '
            '3D overlay paints the Y14.5 circular leader '
            '(rim arrow + ⌀ prefix; same single-face circular '
            'size as HOLE). The kind is still DIAMETRAL '
            '— #799 added no new author switch. A present '
            'to= other face is refused. A linear location, '
            'an angle, a location stack, a through-line '
            'diameter, or a radial size is refused. Other '
            'furniture stays put: the circular leader '
            'replaces the hole-callout stack. The circular '
            'leader stays #799. Declare dimension already '
            'offers DIAMETRAL as a new dimension; this row '
            'authors the circular leader on an existing '
            'HOLE. Not a redo of #1384 rim leader '
            '(DIAMETER → DIAMETRAL), #1379 arrowed span '
            '(ORDINATE → LINEAR), #1372 dimension line, '
            '#1364 offset span, #1353 linear form, #1348 '
            'diametral form (RADIAL → DIAMETRAL on the '
            'same #799 overlay), #1339 radial, #1331 '
            'angular arc, #1325 hole callout, #1319 '
            'through-line diameter, #1309 ordinate form, '
            '#1300 baseline form, #1295 chain form, '
            '#1289 origin circle, #1252 diametral size, '
            '#1128 FCF diametral, #808 hole-callout '
            'overlay, or #799 circular-leader overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('crlNote')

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

    def placement(self) -> Optional[CircularLeaderPlacement]:
        try:
            return CircularLeaderPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as circular leader needs a named face.')
            return
        super().accept()


def ask_crl_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-circular-leader form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.crl_place.CircularLeaderPlacement`.
    """
    dialog = CircularLeaderDialog(
        parent, face=face, title='Mark as circular leader')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return CircularLeaderPlacement(face=face)
