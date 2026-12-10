"""
kenforma.ui.ors_dialog
======================
The small Mark-as-opposite-rim-span form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.ors_place.OppositeRimSpanPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_ors_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.ors_place import OppositeRimSpanPlacement


class OppositeRimSpanDialog(QDialog):
    """Face plus the Y14.5 #815 opposite-rim span."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as opposite-rim span'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('orsFaceNote')

        self._note = QLabel(
            'Rewrites the last HOLE DeclaredDimension '
            'on this face to DimensionKind.DIAMETER so the '
            '3D overlay paints the Y14.5 opposite-rim '
            'span (opposite-rim arrows, dimension line '
            'through the axis, ⌀ prefix; same single-face '
            'circular size as HOLE). The kind is still '
            'DIAMETER — #815 added no new author switch. '
            'A to= other face is refused. A linear '
            'location, an angle, a location stack, a '
            'radial size, or a diametral rim leader is '
            'refused. Other furniture stays put: the '
            'opposite-rim span replaces the hole-callout '
            'stack. The opposite-rim span stays #815. '
            'DIAMETRAL → DIAMETER stays #1319 through-line '
            'diameter; HOLE → DIAMETRAL stays #1392 '
            'circular leader; DIAMETER → DIAMETRAL stays '
            '#1384 rim leader; DIAMETRAL → HOLE stays '
            '#1325 hole callout. This row is the next '
            'unused sibling reverse after #1423 closed '
            'ordinate form\'s unused reverse (through-line '
            'diameter has no previous circular specialized '
            'kind; DIAMETER → ORDINATE is not honest). '
            'Declare dimension already offers DIAMETER as '
            'a new dimension; this row authors the '
            'opposite-rim span on an existing HOLE. Not a '
            'redo of #1423 shared-origin stack (ORDINATE → '
            'BASELINE), #1414 adjacent-feature line '
            '(BASELINE → CHAIN), #1407 origin arrowhead '
            '(CHAIN → ORIGIN), #1402 linear span '
            '(ANGULAR → LINEAR), #1392 circular leader '
            '(HOLE → DIAMETRAL), #1384 rim leader '
            '(DIAMETER → DIAMETRAL), #1379 arrowed span, '
            '#1372 dimension line, #1364 offset span, '
            '#1353 linear form, #1348 diametral form, '
            '#1339 radial, #1331 angular arc, #1325 hole '
            'callout (DIAMETRAL → HOLE), #1319 through-line '
            'diameter (DIAMETRAL → DIAMETER), #1309 '
            'ordinate form, #1300 baseline form, #1295 '
            'chain form, #1289 origin circle, #1252 '
            'diametral size, #1128 FCF diametral, #815 '
            'through-line overlay, or #808 hole-callout '
            'overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('orsNote')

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

    def placement(self) -> Optional[OppositeRimSpanPlacement]:
        try:
            return OppositeRimSpanPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as opposite-rim span needs a named face.')
            return
        super().accept()


def ask_ors_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-opposite-rim-span form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.ors_place.OppositeRimSpanPlacement`.
    """
    dialog = OppositeRimSpanDialog(
        parent, face=face, title='Mark as opposite-rim span')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return OppositeRimSpanPlacement(face=face)
