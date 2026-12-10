"""
kenforma.ui.afl_dialog
======================
The small Mark-as-adjacent-feature-line form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.afl_place.AdjacentFeatureLinePlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_afl_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.afl_place import AdjacentFeatureLinePlacement


class AdjacentFeatureLineDialog(QDialog):
    """Face plus the Y14.5 #834 adjacent-feature line."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as adjacent-feature line'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('aflFaceNote')

        self._note = QLabel(
            'Rewrites the last BASELINE DeclaredDimension '
            'on this face to DimensionKind.CHAIN so the '
            '3D overlay paints the Y14.5 adjacent-feature '
            'line (end-to-end siblings at one offset; same '
            'two-face location as BASELINE). The kind is '
            'still CHAIN — #834 added no new author '
            'switch. A missing to= other face is refused. '
            'A circular size, an angle, a different '
            'location stack, a through-line diameter, '
            'or a hole callout is refused. Other '
            'furniture stays put: the adjacent-feature '
            'line replaces the baseline form. The '
            'adjacent-feature line stays #834. LINEAR → '
            'CHAIN stays #1295 chain form; BASELINE → '
            'LINEAR stays #1372 dimension line; CHAIN → '
            'LINEAR stays #1364 offset span; CHAIN → '
            'ORIGIN stays #1407 origin arrowhead. This '
            'row is the next unused sibling reverse after '
            '#1407 closed chain form\'s unused reverse. '
            'Declare dimension already offers CHAIN as a '
            'new dimension; this row authors the adjacent-'
            'feature line on an existing BASELINE. Not a '
            'redo of #1407 origin arrowhead (CHAIN → '
            'ORIGIN), #1402 linear span (ANGULAR → '
            'LINEAR), #1392 circular leader, #1384 rim '
            'leader, #1379 arrowed span, #1372 dimension '
            'line (BASELINE → LINEAR), #1364 offset span, '
            '#1353 linear form, #1348 diametral form, '
            '#1339 radial, #1331 angular arc, #1325 hole '
            'callout, #1319 through-line diameter, #1309 '
            'ordinate form, #1300 baseline form (LINEAR → '
            'BASELINE), #1295 chain form (LINEAR → '
            'CHAIN), #1289 origin circle (LINEAR → '
            'ORIGIN), #1252 diametral size, #1128 FCF '
            'diametral, #846 origin overlay, #834 chain '
            'overlay, or #830 baseline overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('aflNote')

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

    def placement(self) -> Optional[AdjacentFeatureLinePlacement]:
        try:
            return AdjacentFeatureLinePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as adjacent-feature line needs a named face.')
            return
        super().accept()


def ask_afl_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-adjacent-feature-line form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.afl_place.AdjacentFeatureLinePlacement`.
    """
    dialog = AdjacentFeatureLineDialog(
        parent, face=face, title='Mark as adjacent-feature line')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return AdjacentFeatureLinePlacement(face=face)
