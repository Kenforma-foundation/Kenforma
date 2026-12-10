"""
kenforma.ui.thr_dialog
======================
The small Mark-as-thru form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.thr_place.ThruPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_thr_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.thr_place import ThruPlacement


class ThruDialog(QDialog):
    """Face plus the Y14.5 hole-callout THRU note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as thru'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('thrFaceNote')

        self._note = QLabel(
            'Adds thru=True to the last dimension on '
            'this face. The 3D overlay paints THRU '
            '(Y14.5 hole-callout). A linear, radial, angular, '
            'ordinate, baseline, chain, origin, or hole '
            'dimension is refused — those are not a '
            'through-hole note. A spherical size, a square size, '
            'a depth, a controlled radius, a counterbore, '
            'a countersink, a spotface, a taper, a slope and '
            'a chamfer are refused too: '
            'S⌀ / SR, □, ↧, CR, ⌴, ⌵, SF, ⌲, ⌓ and × 45° are '
            'different letters from THRU.')
        self._note.setWordWrap(True)
        self._note.setObjectName('thrNote')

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

    def placement(self) -> Optional[ThruPlacement]:
        try:
            return ThruPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as thru needs a named face.')
            return
        super().accept()


def ask_thr_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-thru form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.thr_place.ThruPlacement`.
    """
    dialog = ThruDialog(parent, face=face, title='Mark as thru')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ThruPlacement(face=face)
