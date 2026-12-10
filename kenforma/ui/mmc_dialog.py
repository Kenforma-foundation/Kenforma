"""
kenforma.ui.mmc_dialog
======================
The small Mark-as-MMC/LMC form — the face the
menu just picked (chrome; it stays put) and MMC
vs LMC. Not a SolidWorks annotation Property
Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.mmc_place.MmcPlacement`; this
widget only confirms the face and the modifier.
Tests that do not need a dialog stub
``KenformaMainWindow._ask_mmc_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QRadioButton, QVBoxLayout, QWidget,
)

from kenforma.ui.mmc_place import MmcPlacement


class MmcDialog(QDialog):
    """Face plus the Y14.5 MMC / LMC zone modifier."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', kind: str = 'MMC',
                 title: str = 'Mark as MMC / LMC'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('mmcFaceNote')

        self._mmc = QRadioButton('MMC')
        self._mmc.setObjectName('mmcMmc')
        self._lmc = QRadioButton('LMC')
        self._lmc.setObjectName('mmcLmc')
        if (kind or '').strip().lower() in ('lmc', 'l', 'least'):
            self._lmc.setChecked(True)
        else:
            self._mmc.setChecked(True)

        kind_row = QHBoxLayout()
        kind_row.addWidget(self._mmc)
        kind_row.addWidget(self._lmc)
        kind_row.addStretch(1)

        self._note = QLabel(
            'Adds modifier=Modifier.MMC or modifier=Modifier.LMC '
            'to the last FCF zone on this face so a Y14.5 MMC (Ⓜ) '
            'or LMC (Ⓛ) material condition can be authored. '
            'The face must already carry a tolerance — Declare '
            'tolerance authors the frame at RFS; this row authors '
            'the zone modifier. The Drawings Ⓜ / Ⓛ furniture '
            'stays on Drawings; this chrome does not claim that '
            'glyph. Not a redo of Mark as average or Mark as '
            'unit-basis.')
        self._note.setWordWrap(True)
        self._note.setObjectName('mmcNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Modifier', kind_row)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _selected_kind(self) -> str:
        if self._lmc.isChecked():
            return 'LMC'
        return 'MMC'

    def placement(self) -> Optional[MmcPlacement]:
        try:
            return MmcPlacement(
                face=self._face or 'x', kind=self._selected_kind())
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as MMC / LMC needs a named face.')
            return
        super().accept()


def ask_mmc_place(parent: Optional[QWidget], face: str, *,
                  kind: str = 'MMC'):
    """Modal Mark-as-MMC/LMC form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.mmc_place.MmcPlacement`.
    """
    dialog = MmcDialog(
        parent, face=face, kind=kind, title='Mark as MMC / LMC')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return MmcPlacement(face=face, kind=got.kind)
