"""
kenforma.ui.present_dialog
==========================
The small Place-PMI-here form — X / Y / Z in millimetres, plus
the face the menu just picked (chrome; it stays put). Not a
SolidWorks annotation-drag clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.present_place.PresentPlacement`; this widget
only collects the triple. Tests that do not need a dialog stub
``KenformaMainWindow._ask_present_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from kenforma.ui.present_place import DEFAULT_TEXT, PresentPlacement


class PresentDialog(QDialog):
    """Text-point millimetres plus the named face."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', x: float = DEFAULT_TEXT[0],
                 y: float = DEFAULT_TEXT[1], z: float = DEFAULT_TEXT[2],
                 title: str = 'Place PMI here'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('presentFaceNote')

        self._x = self._coord_edit(x, 'presentX', 'X (mm)')
        self._y = self._coord_edit(y, 'presentY', 'Y (mm)')
        self._z = self._coord_edit(z, 'presentZ', 'Z (mm)')

        self._note = QLabel(
            'Chains .present_at onto the last dimension or '
            'tolerance on this face. Coordinates are millimetres.')
        self._note.setWordWrap(True)
        self._note.setObjectName('presentNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('X (mm)', self._x)
        form.addRow('Y (mm)', self._y)
        form.addRow('Z (mm)', self._z)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _coord_edit(self, value: float, name: str, placeholder: str) -> QLineEdit:
        field = QLineEdit()
        field.setPlaceholderText(placeholder)
        field.setText(f'{float(value):g}')
        field.setObjectName(name)
        return field

    def placement(self) -> Optional[PresentPlacement]:
        try:
            return PresentPlacement(
                face=self._face or 'x',
                x=float(self._x.text().strip()),
                y=float(self._y.text().strip()),
                z=float(self._z.text().strip()),
            )
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'X, Y and Z must be finite numbers (millimetres).')
            return
        super().accept()


def ask_present_place(parent: Optional[QWidget], face: str, *,
                      x: float = DEFAULT_TEXT[0],
                      y: float = DEFAULT_TEXT[1],
                      z: float = DEFAULT_TEXT[2]):
    """Modal Place-PMI-here form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.present_place.PresentPlacement`.
    """
    dialog = PresentDialog(
        parent,
        face=face,
        x=x if x is not None else DEFAULT_TEXT[0],
        y=y if y is not None else DEFAULT_TEXT[1],
        z=z if z is not None else DEFAULT_TEXT[2],
        title='Place PMI here',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return PresentPlacement(face=face, x=got.x, y=got.y, z=got.z)
