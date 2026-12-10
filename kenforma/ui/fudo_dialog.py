"""
kenforma.ui.fudo_dialog
=======================
The small Mark-as-FCF-unequally-disposed-offset form —
the face the menu just picked (chrome; it stays put)
and the amount after FCF Ⓤ. Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.fudo_place.FcfUnequallyDisposedOffsetPlacement`;
this widget only confirms the face and the amount.
Tests that do not need a dialog stub
``KenformaMainWindow._ask_fudo_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from kenforma.ui.fudo_place import (
    DEFAULT_OFFSET, FcfUnequallyDisposedOffsetPlacement,
)


class FcfUnequallyDisposedOffsetDialog(QDialog):
    """Face plus the Y14.5 FCF/tolerance amount after Ⓤ."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', offset: float = DEFAULT_OFFSET,
                 title: str = 'Mark as FCF unequally disposed offset'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('fudoFaceNote')

        self._offset = QLineEdit()
        self._offset.setPlaceholderText('Offset (mm, ≥ 0)')
        self._offset.setText(f'{float(offset):g}')
        self._offset.setObjectName('fudoOffset')

        self._note = QLabel(
            'Adds unequally_disposed_offset=N * mm to the last '
            'tolerance on this face so FCF/tolerance unequally '
            'disposed offset can be authored. The face must '
            'already carry a tolerance — Declare tolerance '
            'authors the frame; this row authors the amount. '
            'Mark as FCF unequally disposed still writes the '
            'bool (#1160). Mark as unequally disposed offset '
            'still writes the amount on a size or angle '
            '(#1154). D7 FCF-cell amount already ships '
            '(#1161); this chrome does not claim that glyph. '
            'Magnitude ≥ 0; 0 is unilateral inside. A '
            'glyph-only FCF Ⓤ on the same call stays put: '
            'the amount sits after it. Other furniture stays '
            'put: the amount composes with datums=, '
            'composite=, tangent_plane=, translation=, and '
            'present_at. Not a redo of #1154, #1160, or '
            '#1161. DualBrep / CADFS parked; Decision 9 '
            'held.')
        self._note.setWordWrap(True)
        self._note.setObjectName('fudoNote')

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

    def placement(self) -> Optional[FcfUnequallyDisposedOffsetPlacement]:
        offset = self._parsed_offset()
        if offset is None:
            return None
        try:
            return FcfUnequallyDisposedOffsetPlacement(
                face=self._face or 'x', offset=offset)
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as FCF unequally disposed offset needs a named '
                'face and a magnitude ≥ 0 after Ⓤ.')
            return
        super().accept()


def ask_fudo_place(parent: Optional[QWidget], face: str, *,
                   offset: float = DEFAULT_OFFSET):
    """Modal Mark-as-FCF-unequally-disposed-offset form. None if cancelled.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.fudo_place.FcfUnequallyDisposedOffsetPlacement`.
    """
    dialog = FcfUnequallyDisposedOffsetDialog(
        parent, face=face, offset=offset,
        title='Mark as FCF unequally disposed offset')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return FcfUnequallyDisposedOffsetPlacement(face=face, offset=got.offset)
