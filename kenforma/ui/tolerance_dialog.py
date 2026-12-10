"""
kenforma.ui.tolerance_dialog
============================
The small Declare-tolerance form — characteristic, zone, optional
datums, plus the face the menu just picked (chrome; it stays put).
Not a SolidWorks Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.tolerance_place.TolerancePlacement`; this
widget only collects the fields. Tests that do not need a dialog
stub ``KenformaMainWindow._ask_tolerance_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from kenforma.ui.tolerance_place import (
    CHARACTERISTIC_NAMES, DEFAULT_ZONE, DIAMETRAL_CHARACTERISTICS,
    FORM_CHARACTERISTICS, TolerancePlacement,
)


class ToleranceDialog(QDialog):
    """Characteristic, zone, optional datums, plus the named face."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', characteristic: str = 'FLATNESS',
                 zone: float = DEFAULT_ZONE, diametral: bool = False,
                 datums=(), title: str = 'Declare tolerance'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('toleranceFaceNote')

        self._characteristic = QComboBox()
        self._characteristic.addItems(list(CHARACTERISTIC_NAMES))
        name = (characteristic or 'FLATNESS').strip().upper()
        if name in CHARACTERISTIC_NAMES:
            self._characteristic.setCurrentText(name)
        self._characteristic.setObjectName('toleranceCharacteristic')
        self._characteristic.currentTextChanged.connect(
            self._sync_optional_fields)

        self._zone = QLineEdit()
        self._zone.setPlaceholderText('Zone (positive number)')
        self._zone.setText(f'{float(zone):g}')
        self._zone.setObjectName('toleranceZone')

        self._diametral = QCheckBox('Diametral zone (⌀)')
        self._diametral.setChecked(bool(diametral))
        self._diametral.setObjectName('toleranceDiametral')

        if isinstance(datums, str):
            datum_text = datums
        else:
            datum_text = ', '.join(str(letter) for letter in (datums or ()))
        self._datums = QLineEdit()
        self._datums.setPlaceholderText('Datums (A, B, C) — form takes none')
        self._datums.setText(datum_text)
        self._datums.setObjectName('toleranceDatums')

        self._note = QLabel(
            'Form (flatness / cylindricity) cites no datums. '
            'Position may take up to three letters. '
            'Mark as composite FCF authors the Y14.5 stacked '
            'lower segment on a face that already carries a '
            'tolerance. '
            'Mark as FCF translation authors '
            'translation=True on that last tolerance '
            '(the FCF-cell triangle stays on Drawings). '
            'Mark as FCF unequally disposed authors '
            'unequally_disposed=True on that last '
            'tolerance (D7 FCF-cell Ⓤ already ships '
            '#1156; not a redo of #1074 dimension bool, '
            '#1154 offset, or #1085 translation). '
            'Mark as FCF unequally disposed offset '
            'authors unequally_disposed_offset= on '
            'that last tolerance (D7 FCF-cell amount '
            'already ships #1161; not a redo of '
            '#1154 dimension offset, #1160 FCF bool, '
            'or #1161 FCF-cell amount). '
            'Mark as FCF tangent plane authors '
            'tangent_plane=True on that last '
            'tolerance (Drawings D7 FCF '
            'tangent-plane furniture is the sibling '
            'seat; not a redo of #1069 Mark as '
            'tangent plane or #1166 FCF unequally '
            'disposed offset). '
            'Mark as FCF derived authors '
            'derived=True on that last '
            'tolerance (Drawings D7 FCF '
            'derived furniture is the sibling '
            'seat; not a redo of #1104 Mark as '
            'derived or #1173 FCF tangent '
            'plane). '
            'Mark as FCF unit-basis authors '
            'unit_basis=True on that last '
            'tolerance (Drawings D7 FCF '
            'unit-basis furniture is the sibling '
            'seat; not a redo of #1110 Mark as '
            'unit-basis or #1179 FCF '
            'derived). '
            'Mark as FCF average authors '
            'average=True on that last '
            'tolerance (Drawings D7 FCF '
            'average furniture is the sibling '
            'seat; not a redo of #1116 Mark as '
            'average or #1184 FCF '
            'unit-basis). '
            'Mark as FCF reference authors '
            'reference=True on that last '
            'tolerance (Drawings D7 FCF '
            'reference furniture is the sibling '
            'seat; not a redo of #1091 Mark as '
            'reference or #1192 FCF '
            'average). '
            'Mark as FCF basic authors '
            'basic=True on that last '
            'tolerance (Drawings D7 FCF '
            'basic furniture is the sibling '
            'seat; not a redo of #1097 Mark as '
            'basic or #1198 FCF '
            'reference). '
            'Mark as MMC / LMC authors '
            'modifier=Modifier.MMC or '
            'modifier=Modifier.LMC on that last FCF '
            'zone (the Drawings Ⓜ / Ⓛ furniture '
            'stays on Drawings). '
            'Mark as diametral authors '
            'diametral=True on that last FCF '
            'zone (the Drawings ⌀ furniture '
            'stays on Drawings). '
            'Mark as datum MMC / LMC authors '
            'DatumReference.modifier MMC / LMC '
            'on that last FCF datum '
            '(independent of the zone MMC / '
            'LMC mark; the Drawings Ⓜ / Ⓛ '
            'furniture stays on Drawings). '
            'Mark as arrows outside authors '
            'arrows_outside=True on the last '
            'DeclaredDimension of a face that '
            'already carries a dimension (the '
            'Drawings narrow-span furniture '
            'stays on Drawings). '
            'Mark as limit authors '
            'limit=True on the last '
            'DeclaredDimension of a face that '
            'already carries a plus-minus '
            'dimension (Y14.5 §1.7.5 high-low; '
            'D7 overlay #858 already paints '
            'the dash; not MAX/MIN #875; not '
            'arrows-outside #1142). '
            'Mark as unequally disposed offset '
            'authors unequally_disposed_offset= '
            'on the last size or angle on a '
            'face (the amount after Ⓤ; D7 '
            '#1082 already letters it; not a '
            'redo of #1074 bool-only; not '
            'Mark as limit #1148). '
            'Mark as plus-minus authors '
            'plus_minus= on the last '
            'DeclaredDimension of a face that '
            'already carries a dimension (the '
            'PlusMinus stamp D7 #745 / OCC '
            '#751 already consume; not a redo '
            'of #1217 hand toggle or #1203 '
            'FCF basic). '
            'Mark as asymmetric plus/minus '
            'authors plus= / minus= on the last '
            'DeclaredDimension of a face that '
            'already carries a dimension (the '
            'asymmetric PlusMinus stamp the '
            'kernel already consumes; not a '
            'redo of #1225 plus-minus, #1217 '
            'hand toggle, or #1203 FCF basic). '
            'Mark as diametral size authors '
            'diametral=True on the last '
            'DeclaredDimension of a face that '
            'already carries a size or angle '
            '(the ⌀ size-form stamp the kernel '
            'already consumes; not a redo of '
            '#1128 FCF diametral or #1239 '
            'asymmetric plus/minus). '
            'Mark as MMC / LMC size authors '
            'mmc=True or lmc=True on the last '
            'DeclaredDimension of a face that '
            'already carries a size or angle '
            '(the Ⓜ / Ⓛ size note the kernel '
            'already consumes; not a redo of '
            '#1122 FCF MMC / LMC, #1252 '
            'diametral size, #1239 asymmetric '
            'plus/minus, or #1225 plus-minus). '
            'Mark as ST hexagon authors '
            'statistical=True on the last '
            'DeclaredDimension of a face that '
            'already carries a plus-minus '
            'dimension (the hexagonal enclosure '
            'around ST the overlay already '
            'paints; not a redo of #887 Mark as '
            'ST, #1013 CF hexagon, #1274 MMC / '
            'LMC size, #1252 diametral size, '
            '#1122 FCF MMC / LMC, or #1128 '
            'FCF diametral). '
            'Mark as origin circle rewrites '
            'the last LINEAR DeclaredDimension '
            'of a face that already carries a '
            'two-face location to '
            'DimensionKind.ORIGIN (the Y14.5 '
            '§1.8.12 origin circle the overlay '
            'already paints; not a redo of '
            '#1285 ST hexagon, #1274 MMC / '
            'LMC size, #887 Mark as ST, or '
            '#1013 CF hexagon). '
            'Mark as chain form rewrites '
            'the last LINEAR DeclaredDimension '
            'of a face that already carries a '
            'two-face location to '
            'DimensionKind.CHAIN (the Y14.5 '
            '§1.8.14 chain form the overlay '
            'already paints; not a redo of '
            '#1289 origin circle, #1285 ST '
            'hexagon, #846 origin overlay, or '
            '#834 chain overlay). '
            'Mark as baseline form rewrites '
            'the last LINEAR DeclaredDimension '
            'of a face that already carries a '
            'two-face location to '
            'DimensionKind.BASELINE (the Y14.5 '
            '§1.8.15 baseline form the overlay '
            'already paints; not a redo of '
            '#1295 chain form, #1289 origin '
            'circle, #834 chain overlay, or '
            '#830 baseline overlay). '
            'Mark as ordinate form rewrites '
            'the last LINEAR DeclaredDimension '
            'of a face that already carries a '
            'two-face location to '
            'DimensionKind.ORDINATE (the Y14.5 '
            '§1.8.16 ordinate form the overlay '
            'already paints; not a redo of '
            '#1300 baseline form, #1295 chain '
            'form, #1289 origin circle, or '
            '#821 ordinate overlay). '
            'Mark as through-line diameter '
            'rewrites the last DIAMETRAL '
            'DeclaredDimension of a face that '
            'already carries a single-face '
            'circular size to '
            'DimensionKind.DIAMETER (the Y14.5 '
            '§1.8.2 through-line the overlay '
            'already paints; not a redo of '
            '#1309 ordinate form, #1300 '
            'baseline form, #1295 chain form, '
            '#1289 origin circle, #1252 '
            'diametral size, #1128 FCF '
            'diametral, or #815 through-line '
            'overlay). '
            'Mark as hole callout rewrites '
            'the last DIAMETRAL '
            'DeclaredDimension of a face that '
            'already carries a single-face '
            'circular size to '
            'DimensionKind.HOLE (the Y14.5 '
            'hole-callout stack the overlay '
            'already paints; not a redo of '
            '#1319 through-line diameter, '
            '#1309 ordinate form, #1300 '
            'baseline form, #1295 chain form, '
            '#1289 origin circle, #1252 '
            'diametral size, #1128 FCF '
            'diametral, Place hole, Mark as '
            'thru / counterbore / countersink '
            '/ spotface, or #808 hole-callout '
            'overlay). '
            'Mark as angular arc rewrites '
            'the last LINEAR '
            'DeclaredDimension of a face that '
            'already carries a two-face '
            'location to '
            'DimensionKind.ANGULAR (the Y14.5 '
            '§1.8.1 angular arc the overlay '
            'already paints; not a redo of '
            '#1325 hole callout, #1319 '
            'through-line diameter, #1309 '
            'ordinate form, #1300 baseline '
            'form, #1295 chain form, #1289 '
            'origin circle, or #806 '
            'angular-arc overlay). '
            'Mark as radial rewrites '
            'the last DIAMETRAL '
            'DeclaredDimension of a face that '
            'already carries a single-face '
            'circular size to '
            'DimensionKind.RADIAL (the Y14.5 '
            '§1.8.2 circular leader the overlay '
            'already paints; not a redo of '
            '#1331 angular arc, #1325 hole '
            'callout, #1319 through-line '
            'diameter, #1309 ordinate form, '
            '#1300 baseline form, #1295 chain '
            'form, #1289 origin circle, #1252 '
            'diametral size, #1128 FCF '
            'diametral, or #799 circular-leader '
            'overlay). '
            'Mark as diametral form rewrites '
            'the last RADIAL '
            'DeclaredDimension of a face that '
            'already carries a single-face '
            'circular size to '
            'DimensionKind.DIAMETRAL (the Y14.5 '
            '§1.8.2 circular leader the overlay '
            'already paints; not a redo of '
            '#1339 radial, #1331 angular arc, '
            '#1325 hole callout, #1319 '
            'through-line diameter, #1309 '
            'ordinate form, #1300 baseline '
            'form, #1295 chain form, #1289 '
            'origin circle, #1252 diametral '
            'size, #1128 FCF diametral, or #799 '
            'circular-leader overlay). '
            'Mark as linear form rewrites '
            'the last ORIGIN '
            'DeclaredDimension of a face that '
            'already carries a two-face '
            'origin location to '
            'DimensionKind.LINEAR (the Y14.5 '
            'offset span the overlay '
            'already paints; not a redo of '
            '#1348 diametral form, #1339 radial, '
            '#1331 angular arc, #1325 hole '
            'callout, #1319 through-line '
            'diameter, #1309 ordinate form, '
            '#1300 baseline form, #1295 chain '
            'form, #1289 origin circle, #1252 '
            'diametral size, #1128 FCF '
            'diametral, #846 origin overlay, or '
            '#776 offset-span overlay). '
            'Mark as offset span rewrites '
            'the last CHAIN '
            'DeclaredDimension of a face that '
            'already carries a two-face '
            'chain location to '
            'DimensionKind.LINEAR (the Y14.5 '
            'offset span the overlay '
            'already paints; not a redo of '
            '#1353 linear form, #1348 diametral '
            'form, #1339 radial, #1331 angular '
            'arc, #1325 hole callout, #1319 '
            'through-line diameter, #1309 '
            'ordinate form, #1300 baseline '
            'form, #1295 chain form, #1289 '
            'origin circle, #1252 diametral '
            'size, #1128 FCF diametral, #834 '
            'chain overlay, or #776 offset-span '
            'overlay). '
            'Mark as dimension line rewrites '
            'the last BASELINE '
            'DeclaredDimension of a face that '
            'already carries a two-face '
            'baseline location to '
            'DimensionKind.LINEAR (the Y14.5 '
            'dimension line the overlay '
            'already paints; not a redo of '
            '#1364 offset span, #1353 linear '
            'form, #1348 diametral form, #1339 '
            'radial, #1331 angular arc, #1325 '
            'hole callout, #1319 through-line '
            'diameter, #1309 ordinate form, '
            '#1300 baseline form, #1295 chain '
            'form, #1289 origin circle, #1252 '
            'diametral size, #1128 FCF '
            'diametral, #830 baseline overlay, '
            'or #776 offset-span overlay). '
            'Mark as arrowed span rewrites '
            'the last ORDINATE '
            'DeclaredDimension of a face that '
            'already carries a two-face '
            'ordinate location to '
            'DimensionKind.LINEAR (the Y14.5 '
            'arrowed span the overlay '
            'already paints; not a redo of '
            '#1372 dimension line, #1364 '
            'offset span, #1353 linear form, '
            '#1348 diametral form, #1339 '
            'radial, #1331 angular arc, #1325 '
            'hole callout, #1319 through-line '
            'diameter, #1309 ordinate form, '
            '#1300 baseline form, #1295 chain '
            'form, #1289 origin circle, #1252 '
            'diametral size, #1128 FCF '
            'diametral, #821 ordinate overlay, '
            'or #776 offset-span overlay). '
            'Mark as rim leader rewrites '
            'the last DIAMETER '
            'DeclaredDimension of a face that '
            'already carries a single-face '
            'through-line diameter to '
            'DimensionKind.DIAMETRAL (the Y14.5 '
            'rim leader the overlay '
            'already paints; not a redo of '
            '#1379 arrowed span, #1372 '
            'dimension line, #1364 offset '
            'span, #1353 linear form, #1348 '
            'diametral form, #1339 radial, '
            '#1331 angular arc, #1325 hole '
            'callout, #1319 through-line '
            'diameter, #1309 ordinate form, '
            '#1300 baseline form, #1295 chain '
            'form, #1289 origin circle, #1252 '
            'diametral size, #1128 FCF '
            'diametral, #815 through-line '
            'overlay, or #799 circular-leader '
            'overlay). '
            'Mark as circular leader rewrites '
            'the last HOLE '
            'DeclaredDimension of a face that '
            'already carries a single-face '
            'hole callout to '
            'DimensionKind.DIAMETRAL (the Y14.5 '
            'circular leader the overlay '
            'already paints; not a redo of '
            '#1384 rim leader, #1379 '
            'arrowed span, #1372 dimension '
            'line, #1364 offset span, #1353 '
            'linear form, #1348 diametral '
            'form, #1339 radial, #1331 '
            'angular arc, #1325 hole callout, '
            '#1319 through-line diameter, '
            '#1309 ordinate form, #1300 '
            'baseline form, #1295 chain form, '
            '#1289 origin circle, #1252 '
            'diametral size, #1128 FCF '
            'diametral, #808 hole-callout '
            'overlay, or #799 circular-leader '
            'overlay). '
            'Mark as linear span rewrites '
            'the last ANGULAR '
            'DeclaredDimension of a face that '
            'already carries a two-face '
            'angular arc to '
            'DimensionKind.LINEAR (the Y14.5 '
            'linear span the overlay '
            'already paints; not a redo of '
            '#1392 circular leader, #1384 '
            'rim leader, #1379 arrowed span, '
            '#1372 dimension line, #1364 '
            'offset span, #1353 linear form, '
            '#1348 diametral form, #1339 '
            'radial, #1331 angular arc, '
            '#1325 hole callout, #1319 '
            'through-line diameter, #1309 '
            'ordinate form, #1300 baseline '
            'form, #1295 chain form, #1289 '
            'origin circle, #1252 diametral '
            'size, #1128 FCF diametral, #806 '
            'angular-arc overlay, or #776 '
            'offset-span overlay). '
            'Mark as origin arrowhead rewrites '
            'the last CHAIN '
            'DeclaredDimension of a face that '
            'already carries a two-face '
            'chain location to '
            'DimensionKind.ORIGIN (the Y14.5 '
            'origin arrowhead the overlay '
            'already paints; not a redo of '
            '#1402 linear span, #1392 '
            'circular leader, #1384 rim '
            'leader, #1379 arrowed span, '
            '#1372 dimension line, #1364 '
            'offset span, #1353 linear form, '
            '#1348 diametral form, #1339 '
            'radial, #1331 angular arc, '
            '#1325 hole callout, #1319 '
            'through-line diameter, #1309 '
            'ordinate form, #1300 baseline '
            'form, #1295 chain form, #1289 '
            'origin circle, #1252 diametral '
            'size, #1128 FCF diametral, #846 '
            'origin overlay, or #834 chain '
            'overlay). '
            'Mark as adjacent-feature line rewrites '
            'the last BASELINE '
            'DeclaredDimension of a face that '
            'already carries a two-face '
            'baseline location to '
            'DimensionKind.CHAIN (the Y14.5 '
            'adjacent-feature line the overlay '
            'already paints; not a redo of '
            '#1407 origin arrowhead, #1402 '
            'linear span, #1392 circular '
            'leader, #1384 rim leader, #1379 '
            'arrowed span, #1372 dimension '
            'line, #1364 offset span, #1353 '
            'linear form, #1348 diametral '
            'form, #1339 radial, #1331 '
            'angular arc, #1325 hole callout, '
            '#1319 through-line diameter, '
            '#1309 ordinate form, #1300 '
            'baseline form, #1295 chain form, '
            '#1289 origin circle, #1252 '
            'diametral size, #1128 FCF '
            'diametral, #846 origin overlay, '
            '#834 chain overlay, or #830 '
            'baseline overlay). '
            'Mark as shared-origin stack rewrites '
            'the last ORDINATE '
            'DeclaredDimension of a face that '
            'already carries a two-face '
            'ordinate location to '
            'DimensionKind.BASELINE (the Y14.5 '
            'shared-origin stack the overlay '
            'already paints; not a redo of '
            '#1414 adjacent-feature line, #1407 '
            'origin arrowhead, #1402 linear '
            'span, #1392 circular leader, #1384 '
            'rim leader, #1379 arrowed span, '
            '#1372 dimension line, #1364 '
            'offset span, #1353 linear form, '
            '#1348 diametral form, #1339 '
            'radial, #1331 angular arc, '
            '#1325 hole callout, #1319 '
            'through-line diameter, #1309 '
            'ordinate form, #1300 baseline '
            'form, #1295 chain form, #1289 '
            'origin circle, #1252 diametral '
            'size, #1128 FCF diametral, #846 '
            'origin overlay, #834 chain overlay, '
            '#830 baseline overlay, or #821 '
            'ordinate overlay). '
            'Mark as opposite-rim span rewrites '
            'the last HOLE '
            'DeclaredDimension of a face that '
            'already carries a single-face '
            'hole callout to '
            'DimensionKind.DIAMETER (the Y14.5 '
            'opposite-rim span the overlay '
            'already paints; not a redo of '
            '#1423 shared-origin stack, #1414 '
            'adjacent-feature line, #1407 '
            'origin arrowhead, #1402 linear '
            'span, #1392 circular leader, #1384 '
            'rim leader, #1379 arrowed span, '
            '#1372 dimension line, #1364 '
            'offset span, #1353 linear form, '
            '#1348 diametral form, #1339 '
            'radial, #1331 angular arc, '
            '#1325 hole callout, #1319 '
            'through-line diameter, #1309 '
            'ordinate form, #1300 baseline '
            'form, #1295 chain form, #1289 '
            'origin circle, #1252 diametral '
            'size, #1128 FCF diametral, #815 '
            'through-line overlay, or #808 '
            'hole-callout overlay).')
        self._note.setWordWrap(True)
        self._note.setObjectName('toleranceNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Characteristic', self._characteristic)
        form.addRow('Zone', self._zone)
        form.addRow('', self._diametral)
        form.addRow('Datums', self._datums)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)
        self._sync_optional_fields(self._characteristic.currentText())

    def _sync_optional_fields(self, name: str = '') -> None:
        name = (name or self._characteristic.currentText() or '').upper()
        form = name in FORM_CHARACTERISTICS
        self._datums.setEnabled(not form)
        self._diametral.setEnabled(name in DIAMETRAL_CHARACTERISTICS)
        if form:
            self._datums.clear()
        if name not in DIAMETRAL_CHARACTERISTICS:
            self._diametral.setChecked(False)

    def placement(self) -> Optional[TolerancePlacement]:
        try:
            zone = float(self._zone.text().strip())
        except ValueError:
            return None
        try:
            return TolerancePlacement(
                face=self._face or 'x',
                characteristic=self._characteristic.currentText(),
                zone=zone,
                diametral=self._diametral.isChecked(),
                datums=self._datums.text(),
            )
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Zone must be positive. Form takes no datums; '
                'I, O and Q are not Y14.5 letters.')
            return
        super().accept()


def ask_tolerance_place(parent: Optional[QWidget], face: str, *,
                        characteristic: str = 'FLATNESS',
                        zone: float = DEFAULT_ZONE,
                        diametral: bool = False,
                        datums=()):
    """Modal Declare-tolerance form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.tolerance_place.TolerancePlacement`.
    """
    dialog = ToleranceDialog(
        parent,
        face=face,
        characteristic=characteristic or 'FLATNESS',
        zone=zone if zone is not None else DEFAULT_ZONE,
        diametral=diametral,
        datums=datums or (),
        title='Declare tolerance',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return TolerancePlacement(
        face=face,
        characteristic=got.characteristic,
        zone=got.zone,
        diametral=got.diametral,
        datums=got.datums,
    )
