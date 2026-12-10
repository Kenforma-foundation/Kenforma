"""
kenforma.ui.msz_dialog
======================
The small Mark-as-MMC/LMC-size form — the face
the menu just picked (chrome; it stays put) and
MMC vs LMC. Not a SolidWorks annotation Property
Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.msz_place.MmcSizePlacement`;
this widget only confirms the face and the
circled letter. Tests that do not need a dialog
stub ``KenformaMainWindow._ask_msz_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QRadioButton, QVBoxLayout, QWidget,
)

from kenforma.ui.msz_place import MmcSizePlacement


class MmcSizeDialog(QDialog):
    """Face plus the Y14.5 MMC / LMC size (Ⓜ / Ⓛ) flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', kind: str = 'MMC',
                 title: str = 'Mark as MMC / LMC size'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('mszFaceNote')

        self._mmc = QRadioButton('MMC')
        self._mmc.setObjectName('mszMmc')
        self._lmc = QRadioButton('LMC')
        self._lmc.setObjectName('mszLmc')
        if (kind or '').strip().lower() in ('lmc', 'l', 'least'):
            self._lmc.setChecked(True)
        else:
            self._mmc.setChecked(True)

        kind_row = QHBoxLayout()
        kind_row.addWidget(self._mmc)
        kind_row.addWidget(self._lmc)
        kind_row.addStretch(1)

        self._note = QLabel(
            'Adds mmc=True or lmc=True to the last DeclaredDimension '
            'on this face so a Y14.5 MMC (Ⓜ) or LMC (Ⓛ) size '
            'note can be authored. The face must already carry a '
            'dimension — Declare dimension authors the size; this '
            'row authors the circled letter. LINEAR, RADIAL, '
            'DIAMETER, DIAMETRAL, and ANGULAR take the mark; a '
            'location stack or a hole callout is refused. The '
            'Drawings Ⓜ / Ⓛ furniture stays on Drawings; this '
            'chrome does not claim that glyph. Not a redo of '
            'Mark as MMC / LMC on an FCF zone (#1122), Mark as '
            'diametral size (#1252), Mark as asymmetric '
            'plus/minus (#1239), or Mark as plus-minus (#1225). '
            'DualBrep / CADFS parked; Decision 9 held.')
        self._note.setWordWrap(True)
        self._note.setObjectName('mszNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Condition', kind_row)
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

    def placement(self) -> Optional[MmcSizePlacement]:
        try:
            return MmcSizePlacement(
                face=self._face or 'x', kind=self._selected_kind())
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as MMC / LMC size needs a named face.')
            return
        super().accept()


def ask_msz_place(parent: Optional[QWidget], face: str, *,
                  kind: str = 'MMC'):
    """Modal Mark-as-MMC/LMC-size form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.msz_place.MmcSizePlacement`.
    """
    dialog = MmcSizeDialog(
        parent, face=face, kind=kind, title='Mark as MMC / LMC size')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return MmcSizePlacement(face=face, kind=got.kind)
