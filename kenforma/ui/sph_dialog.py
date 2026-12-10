"""
kenforma.ui.sph_dialog
======================
The small Mark-as-spherical form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.sph_place.SphericalPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_sph_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.sph_place import SphericalPlacement


class SphericalDialog(QDialog):
    """Face plus the Y14.5 §1.8.1 / §1.8.2.5 spherical-size note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as spherical'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('sphFaceNote')

        self._note = QLabel(
            'Adds spherical=True to the last dimension on '
            'this face. The 3D overlay paints S⌀ or SR '
            '(Y14.5 §1.8.1 / §1.8.2.5). A linear, angular, '
            'ordinate, baseline, chain, origin, or hole '
            'dimension is refused — those are not a '
            'spherical size.')
        self._note.setWordWrap(True)
        self._note.setObjectName('sphNote')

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

    def placement(self) -> Optional[SphericalPlacement]:
        try:
            return SphericalPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as spherical needs a named face.')
            return
        super().accept()


def ask_sph_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-spherical form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.sph_place.SphericalPlacement`.
    """
    dialog = SphericalDialog(parent, face=face, title='Mark as spherical')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return SphericalPlacement(face=face)
