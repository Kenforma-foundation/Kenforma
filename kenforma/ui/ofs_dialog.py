"""
kenforma.ui.ofs_dialog
======================
The small Mark-as-offset-span form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.ofs_place.OffsetSpanPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_ofs_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.ofs_place import OffsetSpanPlacement


class OffsetSpanDialog(QDialog):
    """Face plus the Y14.5 #776 offset-span linear location."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as offset span'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('ofsFaceNote')

        self._note = QLabel(
            'Rewrites the last CHAIN DeclaredDimension '
            'on this face to DimensionKind.LINEAR so the '
            '3D overlay paints the Y14.5 offset span '
            '(sheet-style dimension line off the features; '
            'same two-face location as CHAIN). The kind '
            'is still LINEAR — #776 added no new author '
            'switch. A missing to= other face is refused. '
            'A circular size, an angle, an origin, a '
            'baseline, an ordinate, a through-line '
            'diameter, or a hole callout is refused. '
            'Other furniture stays put: the offset span '
            'replaces the adjacent-feature line. The '
            'offset span stays #776. '
            'Declare dimension already offers LINEAR as a '
            'new dimension; this row authors the '
            'offset span on an existing CHAIN. '
            'Not a redo of #1353 linear form (ORIGIN → '
            'LINEAR on the same #776 span), #1348 '
            'diametral form, #1339 radial, #1331 '
            'angular arc, #1325 hole callout, #1319 '
            'through-line diameter, #1309 ordinate form, '
            '#1300 baseline form, #1295 chain form, '
            '#1289 origin circle, #1252 diametral size, '
            '#1128 FCF diametral, #834 chain overlay, '
            'or #776 offset-span overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('ofsNote')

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

    def placement(self) -> Optional[OffsetSpanPlacement]:
        try:
            return OffsetSpanPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as offset span needs a named face.')
            return
        super().accept()


def ask_ofs_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-offset-span form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.ofs_place.OffsetSpanPlacement`.
    """
    dialog = OffsetSpanDialog(
        parent, face=face, title='Mark as offset span')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return OffsetSpanPlacement(face=face)
