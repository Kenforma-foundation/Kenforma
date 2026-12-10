"""
kenforma.ui.sos_dialog
======================
The small Mark-as-shared-origin-stack form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.sos_place.SharedOriginStackPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_sos_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.sos_place import SharedOriginStackPlacement


class SharedOriginStackDialog(QDialog):
    """Face plus the Y14.5 #830 shared-origin stack."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as shared-origin stack'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('sosFaceNote')

        self._note = QLabel(
            'Rewrites the last ORDINATE DeclaredDimension '
            'on this face to DimensionKind.BASELINE so the '
            '3D overlay paints the Y14.5 shared-origin '
            'stack (level offset, inward arrows, absolute '
            'printed value; same two-face location as '
            'ORDINATE). The kind is still BASELINE — #830 '
            'added no new author switch. A missing to= '
            'other face is refused. A circular size, an '
            'angle, a different location stack, a '
            'through-line diameter, or a hole callout is '
            'refused. Other furniture stays put: the '
            'shared-origin stack replaces the ordinate '
            'form. The shared-origin stack stays #830. '
            'LINEAR → BASELINE stays #1300 baseline form; '
            'BASELINE → LINEAR stays #1372 dimension line; '
            'ORDINATE → LINEAR stays #1379 arrowed span; '
            'BASELINE → CHAIN stays #1414 adjacent-feature '
            'line; CHAIN → ORIGIN stays #1407 origin '
            'arrowhead. This row is the next unused '
            'sibling reverse after #1414 closed baseline '
            'form\'s unused reverse. Declare dimension '
            'already offers BASELINE as a new dimension; '
            'this row authors the shared-origin stack on '
            'an existing ORDINATE. Not a redo of #1414 '
            'adjacent-feature line (BASELINE → CHAIN), '
            '#1407 origin arrowhead (CHAIN → ORIGIN), '
            '#1402 linear span (ANGULAR → LINEAR), #1392 '
            'circular leader, #1384 rim leader, #1379 '
            'arrowed span (ORDINATE → LINEAR), #1372 '
            'dimension line (BASELINE → LINEAR), #1364 '
            'offset span, #1353 linear form, #1348 '
            'diametral form, #1339 radial, #1331 angular '
            'arc, #1325 hole callout, #1319 through-line '
            'diameter, #1309 ordinate form (LINEAR → '
            'ORDINATE), #1300 baseline form (LINEAR → '
            'BASELINE), #1295 chain form, #1289 origin '
            'circle, #1252 diametral size, #1128 FCF '
            'diametral, #846 origin overlay, #834 chain '
            'overlay, #830 baseline overlay, or #821 '
            'ordinate overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('sosNote')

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

    def placement(self) -> Optional[SharedOriginStackPlacement]:
        try:
            return SharedOriginStackPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as shared-origin stack needs a named face.')
            return
        super().accept()


def ask_sos_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-shared-origin-stack form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.sos_place.SharedOriginStackPlacement`.
    """
    dialog = SharedOriginStackDialog(
        parent, face=face, title='Mark as shared-origin stack')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return SharedOriginStackPlacement(face=face)
