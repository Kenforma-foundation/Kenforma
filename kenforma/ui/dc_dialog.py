"""
kenforma.ui.dc_dialog
=====================
The small Mark-as-double-circle form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.dc_place.DoubleCirclePlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_dc_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.dc_place import DoubleCirclePlacement


class DoubleCircleDialog(QDialog):
    """Face plus the Y14.5 §3.3.18 leader-elbow double circle."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as double-circle'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('dcFaceNote')

        self._note = QLabel(
            'Adds all_over=True to the last dimension on '
            'this face so the 3D overlay paints the double '
            'circle on the leader elbow (Y14.5 §3.3.18; '
            '3.2 mm outer, 1.8 mm inner, land 6 mm). The '
            'flag is still all_over= — #1001 added no new '
            'author switch. An ordinate, baseline, chain, '
            'origin, or hole dimension is refused — those '
            'are not a double circle. Other furniture stays '
            'put: the pair composes with nX, TYP, THRU, '
            'EQ SP, CF, ↔, ↻, ○, × 45°, and the rest of the '
            'size / angle letters. The ◎ note is the same '
            'flag. The single leader-elbow circle stays '
            'Mark as leader-elbow.')
        self._note.setWordWrap(True)
        self._note.setObjectName('dcNote')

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

    def placement(self) -> Optional[DoubleCirclePlacement]:
        try:
            return DoubleCirclePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as double-circle needs a named face.')
            return
        super().accept()


def ask_dc_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-double-circle form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.dc_place.DoubleCirclePlacement`.
    """
    dialog = DoubleCircleDialog(
        parent, face=face, title='Mark as double-circle')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return DoubleCirclePlacement(face=face)
