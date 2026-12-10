"""
kenforma.ui.color_dialog
========================
The small Paint-this-face form — hex, a swatch, a system picker,
plus the face the menu just picked (chrome; it stays put). Not a
SolidWorks appearance-manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.color_place.ColorPlacement`; this widget
only collects the hex. Tests that do not need a dialog stub
``KenformaMainWindow._ask_color_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QColorDialog, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from kenforma.ui.color_place import DEFAULT_HEX, ColorPlacement, normalize_hex


class ColorDialog(QDialog):
    """Hex plus the named face, with a live swatch and a picker."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', hex: str = DEFAULT_HEX,
                 title: str = 'Paint this face'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('colorFaceNote')

        self._hex = QLineEdit()
        self._hex.setPlaceholderText('#rrggbb')
        try:
            start = normalize_hex(hex or DEFAULT_HEX)
        except ValueError:
            start = DEFAULT_HEX
        self._hex.setText(start)
        self._hex.setObjectName('colorHex')
        self._hex.setMaxLength(7)
        self._hex.textChanged.connect(self._sync_swatch)

        self._swatch = QLabel()
        self._swatch.setFixedSize(28, 22)
        self._swatch.setObjectName('colorSwatch')

        self._pick = QPushButton('Pick…')
        self._pick.setObjectName('colorPick')
        self._pick.clicked.connect(self._pick_color)

        hex_row = QHBoxLayout()
        hex_row.addWidget(self._hex, 1)
        hex_row.addWidget(self._swatch)
        hex_row.addWidget(self._pick)

        self._note = QLabel(
            'Writes part.named_face(...).set_color into the '
            '.kenforma. STEP CAF carries the paint.')
        self._note.setWordWrap(True)
        self._note.setObjectName('colorNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Colour', hex_row)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)
        self._sync_swatch(self._hex.text())

    def _sync_swatch(self, text: str = '') -> None:
        try:
            hex_value = normalize_hex(text or self._hex.text())
        except ValueError:
            hex_value = ''
        if hex_value:
            self._swatch.setStyleSheet(
                f'background: {hex_value}; border: 1px solid #444;')
        else:
            self._swatch.setStyleSheet(
                'background: transparent; border: 1px dashed #888;')

    def _pick_color(self) -> None:
        current = QColor(self._hex.text() or DEFAULT_HEX)
        if not current.isValid():
            current = QColor(DEFAULT_HEX)
        chosen = QColorDialog.getColor(current, self, 'Paint this face')
        if not chosen.isValid():
            return
        self._hex.setText(
            '#{0:02x}{1:02x}{2:02x}'.format(
                chosen.red(), chosen.green(), chosen.blue()))

    def placement(self) -> Optional[ColorPlacement]:
        try:
            return ColorPlacement(face=self._face or 'x', hex=self._hex.text())
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Colour must be a 6-digit hex (#rrggbb).')
            return
        super().accept()


def ask_color_place(parent: Optional[QWidget], face: str, *,
                    hex: str = DEFAULT_HEX):
    """Modal Paint-this-face form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.color_place.ColorPlacement`.
    """
    dialog = ColorDialog(
        parent,
        face=face,
        hex=hex or DEFAULT_HEX,
        title='Paint this face',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ColorPlacement(face=face, hex=got.hex)
