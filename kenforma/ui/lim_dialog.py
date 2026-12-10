"""
kenforma.ui.lim_dialog
======================
The small Mark-as-limit form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.lim_place.LimitPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_lim_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.lim_place import LimitPlacement


class LimitDialog(QDialog):
    """Face plus the Y14.5 §1.7.5 high-low note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as limit'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('limFaceNote')

        self._note = QLabel(
            'Adds limit=True to the last dimension on '
            'this face. The 3D overlay letters the '
            'Y14.5 §1.7.5 high-low dash (5.100-4.900) '
            'and a divider (#858). That plus-minus '
            'band is required; a nominal without '
            'bounds is not a limit. Not MAX / MIN '
            '(#875) and not arrows outside (#1142).')
        self._note.setWordWrap(True)
        self._note.setObjectName('limNote')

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

    def placement(self) -> Optional[LimitPlacement]:
        try:
            return LimitPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as limit needs a named face.')
            return
        super().accept()


def ask_lim_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-limit form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.lim_place.LimitPlacement`.
    """
    dialog = LimitDialog(parent, face=face, title='Mark as limit')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return LimitPlacement(face=face)
