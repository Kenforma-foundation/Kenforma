"""
kenforma.ui.dmmc_dialog
=======================
The small Mark-as-datum-MMC/LMC form — the face
the menu just picked (chrome; it stays put) and
MMC vs LMC. Not a SolidWorks annotation Property
Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.dmmc_place.DatumMmcPlacement`;
this widget only confirms the face and the
modifier. Tests that do not need a dialog stub
``KenformaMainWindow._ask_dmmc_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QRadioButton, QVBoxLayout, QWidget,
)

from kenforma.ui.dmmc_place import DatumMmcPlacement


class DatumMmcDialog(QDialog):
    """Face plus the Y14.5 MMC / LMC datum modifier."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', kind: str = 'MMC',
                 title: str = 'Mark as datum MMC / LMC'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('dmmcFaceNote')

        self._mmc = QRadioButton('MMC')
        self._mmc.setObjectName('dmmcMmc')
        self._lmc = QRadioButton('LMC')
        self._lmc.setObjectName('dmmcLmc')
        if (kind or '').strip().lower() in ('lmc', 'l', 'least'):
            self._lmc.setChecked(True)
        else:
            self._mmc.setChecked(True)

        kind_row = QHBoxLayout()
        kind_row.addWidget(self._mmc)
        kind_row.addWidget(self._lmc)
        kind_row.addStretch(1)

        self._note = QLabel(
            'Adds DatumReference(..., Modifier.MMC) or '
            'DatumReference(..., Modifier.LMC) on the last '
            'FCF datum on this face so a Y14.5 datum MMC (Ⓜ) '
            'or LMC (Ⓛ) material condition can be authored. '
            'Independent of the zone MMC / LMC mark — a frame '
            'can carry both. The face must already carry a '
            'tolerance with datums= — Declare tolerance '
            'authors the frame with bare letters; this row '
            'authors the last-datum modifier. The Drawings '
            'Ⓜ / Ⓛ furniture stays on Drawings; this chrome '
            'does not claim that glyph. Not a redo of Mark as '
            'MMC / LMC or Mark as diametral.')
        self._note.setWordWrap(True)
        self._note.setObjectName('dmmcNote')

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

    def placement(self) -> Optional[DatumMmcPlacement]:
        try:
            return DatumMmcPlacement(
                face=self._face or 'x', kind=self._selected_kind())
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as datum MMC / LMC needs a named face.')
            return
        super().accept()


def ask_dmmc_place(parent: Optional[QWidget], face: str, *,
                   kind: str = 'MMC'):
    """Modal Mark-as-datum-MMC/LMC form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.dmmc_place.DatumMmcPlacement`.
    """
    dialog = DatumMmcDialog(
        parent, face=face, kind=kind, title='Mark as datum MMC / LMC')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return DatumMmcPlacement(face=face, kind=got.kind)
