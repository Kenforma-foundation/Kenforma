"""
kenforma.ui.le_dialog
=====================
The small Mark-as-leader-elbow form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.le_place.LeaderElbowPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_le_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.le_place import LeaderElbowPlacement


class LeaderElbowDialog(QDialog):
    """Face plus the Y14.5 §3.3.17 leader-elbow circle."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as leader-elbow'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('leFaceNote')

        self._note = QLabel(
            'Adds all_around=True to the last dimension on '
            'this face so the 3D overlay paints the open '
            'circle on the leader elbow (Y14.5 §3.3.17; '
            '3.2 mm, land 6 mm). The flag is still '
            'all_around= — #998 added no new author '
            'switch. An ordinate, baseline, chain, origin, '
            'or hole dimension is refused — those are not '
            'a leader-elbow circle. Other furniture stays '
            'put: the circle composes with nX, TYP, THRU, '
            'EQ SP, CF, ↔, ◎, × 45°, and the rest of the '
            'size / angle letters. The ↻ note is the same '
            'flag. Mark as double-circle authors the '
            'all-over pair from all_over=.')
        self._note.setWordWrap(True)
        self._note.setObjectName('leNote')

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

    def placement(self) -> Optional[LeaderElbowPlacement]:
        try:
            return LeaderElbowPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as leader-elbow needs a named face.')
            return
        super().accept()


def ask_le_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-leader-elbow form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.le_place.LeaderElbowPlacement`.
    """
    dialog = LeaderElbowDialog(
        parent, face=face, title='Mark as leader-elbow')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return LeaderElbowPlacement(face=face)
