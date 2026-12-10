"""
kenforma.ui.ars_dialog
======================
The small Mark-as-arrowed-span form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.ars_place.ArrowedSpanPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_ars_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.ars_place import ArrowedSpanPlacement


class ArrowedSpanDialog(QDialog):
    """Face plus the Y14.5 #776 arrowed-span linear location."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as arrowed span'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('arsFaceNote')

        self._note = QLabel(
            'Rewrites the last ORDINATE DeclaredDimension '
            'on this face to DimensionKind.LINEAR so the '
            '3D overlay paints the Y14.5 arrowed span '
            '(sheet-style dimension line off the features; '
            'same two-face location as ORDINATE). The kind '
            'is still LINEAR — #776 added no new author '
            'switch. A missing to= other face is refused. '
            'A circular size, an angle, an origin, a '
            'chain, a baseline, a through-line '
            'diameter, or a hole callout is refused. '
            'Other furniture stays put: the arrowed span '
            'replaces the feature leader. The '
            'arrowed span stays #776. '
            'Declare dimension already offers LINEAR as a '
            'new dimension; this row authors the '
            'arrowed span on an existing ORDINATE. '
            'Not a redo of #1372 dimension line (BASELINE → '
            'LINEAR on the same #776 span), #1364 '
            'offset span (CHAIN → LINEAR), #1353 '
            'linear form (ORIGIN → LINEAR), #1348 '
            'diametral form, #1339 radial, #1331 '
            'angular arc, #1325 hole callout, #1319 '
            'through-line diameter, #1309 ordinate form, '
            '#1300 baseline form, #1295 chain form, '
            '#1289 origin circle, #1252 diametral size, '
            '#1128 FCF diametral, #821 ordinate overlay, '
            'or #776 offset-span overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('arsNote')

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

    def placement(self) -> Optional[ArrowedSpanPlacement]:
        try:
            return ArrowedSpanPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as arrowed span needs a named face.')
            return
        super().accept()


def ask_ars_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-arrowed-span form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.ars_place.ArrowedSpanPlacement`.
    """
    dialog = ArrowedSpanDialog(
        parent, face=face, title='Mark as arrowed span')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ArrowedSpanPlacement(face=face)
