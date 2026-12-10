"""
kenforma.ui.udo_dialog
======================
The small Mark-as-unequally-disposed-offset form — the
face the menu just picked (chrome; it stays put) and
the amount after Ⓤ. Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.udo_place.UnequallyDisposedOffsetPlacement`;
this widget only confirms the face and the amount.
Tests that do not need a dialog stub
``KenformaMainWindow._ask_udo_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from kenforma.ui.udo_place import (
    DEFAULT_OFFSET, UnequallyDisposedOffsetPlacement,
)


class UnequallyDisposedOffsetDialog(QDialog):
    """Face plus the Y14.5 amount after Ⓤ."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', offset: float = DEFAULT_OFFSET,
                 title: str = 'Mark as unequally disposed offset'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('udoFaceNote')

        self._offset = QLineEdit()
        self._offset.setPlaceholderText('Offset (mm, ≥ 0)')
        self._offset.setText(f'{float(offset):g}')
        self._offset.setObjectName('udoOffset')

        self._note = QLabel(
            'Adds unequally_disposed_offset=N * mm to the last '
            'size or angle dimension on this face so the 3D '
            'overlay letters the amount after Ⓤ (Y14.5 '
            'unequally disposed profile). D7 #1082 already '
            'paints that leftover. Mark as unequally disposed '
            '(#1074) only writes the bool — this row writes '
            'the amount. Magnitude ≥ 0; 0 is unilateral '
            'inside. An ordinate, baseline, chain, origin, '
            'or hole dimension is refused — those are not '
            'an unequally-disposed note. A glyph-only Ⓤ '
            'on the same call stays put: the amount sits '
            'after it. Not Mark as limit (#1148).')
        self._note.setWordWrap(True)
        self._note.setObjectName('udoNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Offset (mm)', self._offset)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _parsed_offset(self):
        text = self._offset.text().strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if value < 0.0:
            return None
        return value

    def placement(self) -> Optional[UnequallyDisposedOffsetPlacement]:
        offset = self._parsed_offset()
        if offset is None:
            return None
        try:
            return UnequallyDisposedOffsetPlacement(
                face=self._face or 'x', offset=offset)
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as unequally disposed offset needs a named '
                'face and a magnitude ≥ 0 after Ⓤ.')
            return
        super().accept()


def ask_udo_place(parent: Optional[QWidget], face: str, *,
                  offset: float = DEFAULT_OFFSET):
    """Modal Mark-as-unequally-disposed-offset form. None if cancelled.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.udo_place.UnequallyDisposedOffsetPlacement`.
    """
    dialog = UnequallyDisposedOffsetDialog(
        parent, face=face, offset=offset,
        title='Mark as unequally disposed offset')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return UnequallyDisposedOffsetPlacement(face=face, offset=got.offset)
