"""
kenforma.ui.oah_dialog
======================
The small Mark-as-origin-arrowhead form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.oah_place.OriginArrowheadPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_oah_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.oah_place import OriginArrowheadPlacement


class OriginArrowheadDialog(QDialog):
    """Face plus the Y14.5 #846 origin-arrowhead location."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as origin arrowhead'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('oahFaceNote')

        self._note = QLabel(
            'Rewrites the last CHAIN DeclaredDimension '
            'on this face to DimensionKind.ORIGIN so the '
            '3D overlay paints the Y14.5 origin arrowhead '
            '(open circle at the origin-end tip; same '
            'two-face location as CHAIN). The kind is '
            'still ORIGIN — #846 added no new author '
            'switch. A missing to= other face is refused. '
            'A circular size, an angle, a different '
            'location stack, a through-line diameter, '
            'or a hole callout is refused. Other '
            'furniture stays put: the origin arrowhead '
            'replaces the chain form. The origin '
            'arrowhead stays #846. LINEAR → ORIGIN '
            'stays #1289 origin circle; CHAIN → LINEAR '
            'stays #1364 offset span; ORIGIN → LINEAR '
            'stays #1353 linear form. This row is the '
            'first unused sibling reverse after #1402 '
            'closed the specialized → generic series. '
            'Declare dimension still omits ORIGIN as a '
            'new dimension; this row authors the origin '
            'arrowhead on an existing CHAIN. Not a redo '
            'of #1402 linear span (ANGULAR → LINEAR), '
            '#1392 circular leader, #1384 rim leader, '
            '#1379 arrowed span, #1372 dimension line, '
            '#1364 offset span, #1353 linear form, '
            '#1348 diametral form, #1339 radial, #1331 '
            'angular arc, #1325 hole callout, #1319 '
            'through-line diameter, #1309 ordinate form, '
            '#1300 baseline form, #1295 chain form '
            '(LINEAR → CHAIN), #1289 origin circle '
            '(LINEAR → ORIGIN), #1252 diametral size, '
            '#1128 FCF diametral, #846 origin overlay, '
            'or #834 chain overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('oahNote')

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

    def placement(self) -> Optional[OriginArrowheadPlacement]:
        try:
            return OriginArrowheadPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as origin arrowhead needs a named face.')
            return
        super().accept()


def ask_oah_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-origin-arrowhead form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.oah_place.OriginArrowheadPlacement`.
    """
    dialog = OriginArrowheadDialog(
        parent, face=face, title='Mark as origin arrowhead')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return OriginArrowheadPlacement(face=face)
