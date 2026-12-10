"""
kenforma.ui.cfc_dialog
======================
The small Mark-as-composite-FCF form — the face the menu
just picked plus the tighter lower zone, optional ⌀, and
optional lower-segment datums. Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.cfc_place.CompositeFcfPlacement`; this
widget collects the zone and the optional letters. Tests
that do not need a dialog stub
``KenformaMainWindow._ask_cfc_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
    QLineEdit, QVBoxLayout, QWidget,
)

from kenforma.ui._numeric_text import normalize_numeric_text
from kenforma.ui.cfc_place import CompositeFcfPlacement


class CompositeFcfDialog(QDialog):
    """Face plus the Y14.5 composite lower zone and optional datums."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', zone: float = 0.1,
                 diametral: bool = False, datums=(),
                 upper: Optional[float] = None,
                 title: str = 'Mark as composite FCF'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face
        self._upper = upper

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('cfcFaceNote')

        self._zone = QLineEdit()
        self._zone.setPlaceholderText('Lower zone (tighter, mm)')
        self._zone.setText(_zone_field(zone))
        self._zone.setObjectName('cfcZone')

        self._diametral = QCheckBox('Diametral zone (⌀)')
        self._diametral.setChecked(bool(diametral))
        self._diametral.setObjectName('cfcDiametral')

        if isinstance(datums, str):
            datum_text = datums
        else:
            datum_text = ', '.join(str(letter) for letter in (datums or ()))
        self._datums = QLineEdit()
        self._datums.setPlaceholderText(
            'Lower datums (A) — optional, usually shorter')
        self._datums.setText(datum_text)
        self._datums.setObjectName('cfcDatums')

        self._note = QLabel(
            'Adds composite= / composite_datums= to the last '
            'tolerance on this face so the 3D overlay paints '
            'the Y14.5 stacked feature-control frame (#1029). '
            'The face must already carry a tolerance — Declare '
            'tolerance authors the upper segment (#765); this '
            'row authors the lower, tighter zone. A looser '
            'lower zone is refused. Leave the datums blank '
            'for a lower segment with no reference frame; '
            'I, O, Q are reserved. Other furniture stays put: '
            'the keywords compose with datums=, present_at, '
            'and a datum target on the same face.')
        self._note.setWordWrap(True)
        self._note.setObjectName('cfcNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Lower zone mm', self._zone)
        form.addRow('', self._diametral)
        form.addRow('Lower datums', self._datums)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def placement(self) -> Optional[CompositeFcfPlacement]:
        zone = _parsed_zone(self._zone.text())
        if zone is None:
            return None
        if self._upper is not None and zone > self._upper:
            return None
        try:
            return CompositeFcfPlacement(
                face=self._face or 'x',
                zone=zone,
                diametral=self._diametral.isChecked(),
                datums=self._datums.text(),
            )
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as composite FCF needs a named face and a '
                'positive lower zone no looser than the upper '
                'segment. Datum letters are A–Z (not I/O/Q).')
            return
        super().accept()


def ask_cfc_place(parent: Optional[QWidget], face: str, *,
                  zone: float = 0.1, diametral: bool = False,
                  datums=(), upper: Optional[float] = None):
    """Modal Mark-as-composite-FCF form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.cfc_place.CompositeFcfPlacement`.
    """
    dialog = CompositeFcfDialog(
        parent, face=face, zone=zone, diametral=diametral,
        datums=datums, upper=upper, title='Mark as composite FCF')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return CompositeFcfPlacement(
        face=face,
        zone=got.zone,
        diametral=got.diametral,
        datums=got.datums,
    )


def _parsed_zone(text: str):
    text = normalize_numeric_text(text)
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _zone_field(zone: float) -> str:
    text = f'{float(zone):.3f}'.rstrip('0').rstrip('.')
    return text if text else '0'
