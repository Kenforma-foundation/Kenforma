"""
kenforma.ui.lsp_dialog
======================
The small Mark-as-linear-span form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.lsp_place.LinearSpanPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_lsp_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.lsp_place import LinearSpanPlacement


class LinearSpanDialog(QDialog):
    """Face plus the Y14.5 #776 linear-span location."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as linear span'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('lspFaceNote')

        self._note = QLabel(
            'Rewrites the last ANGULAR DeclaredDimension '
            'on this face to DimensionKind.LINEAR so the '
            '3D overlay paints the Y14.5 linear span '
            '(arrowed offset span; same two-face location '
            'as ANGULAR). The kind is still LINEAR '
            '— #776 added no new author switch. A missing '
            'to= other face is refused. A circular size, '
            'a location stack, a through-line diameter, '
            'or a hole callout is refused. Other '
            'furniture stays put: the linear span '
            'replaces the angular arc. The linear '
            'span stays #776. #1331 already rewrites '
            'LINEAR → ANGULAR; this row is that kind '
            'rewrite the other way. Declare dimension '
            'already offers LINEAR as a new dimension; '
            'this row authors the linear span on an '
            'existing ANGULAR. Not a redo of #1392 '
            'circular leader (HOLE → DIAMETRAL), #1384 '
            'rim leader (DIAMETER → DIAMETRAL), #1379 '
            'arrowed span (ORDINATE → LINEAR), #1372 '
            'dimension line, #1364 offset span, #1353 '
            'linear form, #1348 diametral form, #1339 '
            'radial, #1331 angular arc, #1325 hole '
            'callout, #1319 through-line diameter, '
            '#1309 ordinate form, #1300 baseline form, '
            '#1295 chain form, #1289 origin circle, '
            '#1252 diametral size, #1128 FCF diametral, '
            '#806 angular-arc overlay, or #776 '
            'offset-span overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('lspNote')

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

    def placement(self) -> Optional[LinearSpanPlacement]:
        try:
            return LinearSpanPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as linear span needs a named face.')
            return
        super().accept()


def ask_lsp_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-linear-span form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.lsp_place.LinearSpanPlacement`.
    """
    dialog = LinearSpanDialog(
        parent, face=face, title='Mark as linear span')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return LinearSpanPlacement(face=face)
