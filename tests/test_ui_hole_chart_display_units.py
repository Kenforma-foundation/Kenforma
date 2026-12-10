"""
tests/test_ui_hole_chart_display_units.py
========================================
Hole Wizard slot chart lengths in the actual document unit.

Chart rows store inches. The form must convert that physical length
into mm / cm / m / inch / in / ft — not millimetres relabelled as
centimetres, and not inches relabelled as feet. Custom typed sizes
are already magnitudes in the selected unit and must not be scaled
again.

Offscreen Qt. Production commit is ``pick_session.commit`` →
``apply_placement``; a recording host stands in for the window.
"""

from __future__ import annotations

import os
from dataclasses import fields
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QColor, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox  # noqa: E402

from kenforma.hole import hole_spec  # noqa: E402
from kenforma.hole_data import (  # noqa: E402
    ISO_CBORE_MM, ISO_CLEARANCE_MM, UN_CBORE_IN, UN_CLEARANCE_IN,
)
from kenforma.ui.feature_edit import HoleEdit  # noqa: E402
from kenforma.ui.hole_dialog import (  # noqa: E402
    ANGLE_TIP, CUSTOM_SIZE_LIMIT, LENGTH_TIP, PREVIEW_TIP, SIZE_TIP,
    SLOT_EDIT_READONLY, HoleDialog, _head_diameter, hole_dialog_for_edit,
)
from kenforma.ui.hole_emit import apply_placement  # noqa: E402
from kenforma.ui.hole_place import (  # noqa: E402
    HolePlacement, SLOT_HOLE_KINDS, overall_slot_length, slot_bore_diameter,
)
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.pick_session import close_for_run, start  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A_NAME, PALETTE_B_NAME, current_theme, set_current_theme,
)
from kenforma.units import Q_  # noqa: E402


FACE = 'Plate.top'
DISPLAY_UNITS = ('mm', 'cm', 'm', 'inch', 'in', 'ft')
PINT_NAME = {
    'mm': 'millimeter',
    'cm': 'centimeter',
    'm': 'meter',
    'inch': 'inch',
    'in': 'inch',
    'ft': 'foot',
}
# ISO 273:1979 medium / ASME B18.2.8-1999 normal — table millimetres
# and inches, not the UI conversion helper under test.
M8_MEDIUM_MM = ISO_CLEARANCE_MM[8.0][1]
M8_FINE_MM = ISO_CLEARANCE_MM[8.0][0]
M8_COARSE_MM = ISO_CLEARANCE_MM[8.0][2]
M8_CBORE_MM = ISO_CBORE_MM[8.0][0]
QUARTER_NORMAL_IN = UN_CLEARANCE_IN[0.2500][1]
QUARTER_CBORE_IN = UN_CBORE_IN[0.2500][0]
PLACEMENT_FIELDS = {
    'face', 'kind', 'size', 'through', 'depth', 'thread', 'hand',
    'center', 'name', 'fit', 'standard', 'points', 'length', 'angle', 'unit',
}

PLATE_MM = '''\
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    half = 20.0 * mm
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='plate')
    return sk

part.extrude(outline, depth=10.0 * mm, name='Plate')
'''
PLATE_CM = '''\
from kenforma.units import UnitSystem, cm, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(name='plate', units=UnitSystem('cm', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    half = 2.0 * cm
    sk.polyline(
        [(-half, -half), (half, -half), (half, half), (-half, half)],
        name='plate')
    return sk

part.extrude(outline, depth=1.0 * cm, name='Plate')
'''


def _si_from_inches(inches: float) -> float:
    """Chart inches → SI metres via pint. Independent of the UI helper."""
    return Q_(float(inches), 'inch').to('meter').magnitude


def _display_from_si(si_m: float, unit: str) -> float:
    return Q_(float(si_m), 'meter').to(PINT_NAME[unit]).magnitude


def _display_from_chart_inches(inches: float, unit: str) -> float:
    return _display_from_si(_si_from_inches(inches), unit)


def _display_from_mm(mm_value: float, unit: str) -> float:
    return _display_from_si(float(mm_value) / 1000.0, unit)


def _overall_text(overall: float, spacing: float, bore: float, unit: str) -> str:
    return (
        f'Overall length {overall:g} {unit} '
        f'(centre-to-centre {spacing:g} {unit} '
        f'+ bore Ø {bore:g} {unit})'
    )


def _select_kind(dialog, kind):
    idx = dialog._kind.findData(kind)
    assert idx >= 0, kind
    dialog._kind.setCurrentIndex(idx)


def _select_fit(dialog, fit):
    idx = dialog._fit.findData(fit)
    assert idx >= 0, fit
    dialog._fit.setCurrentIndex(idx)


def _fill_slot(dialog, *, kind='slot', length='16', angle='0', size=None):
    _select_kind(dialog, kind)
    if size is not None:
        dialog._size.setCurrentText(size)
    dialog._length.setText(str(length))
    dialog._angle.setText(str(angle))


def _place_dialog(qtbot, *, unit='mm', host=None, **kwargs):
    source = kwargs.pop('source', None)
    live_source = kwargs.pop('live_source', None)
    live_faces = kwargs.pop('live_faces', None)
    if host is not None:
        source = host.source if source is None else source
        live_source = host.live_source if live_source is None else live_source
        live_faces = host.live_faces if live_faces is None else live_faces
    dialog = HoleDialog(
        None, face=FACE, unit=unit, source=source,
        live_source=live_source, live_faces=live_faces, **kwargs)
    qtbot.addWidget(dialog)
    dialog.show()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    if host is not None:
        def _commit():
            host.commit(dialog.placement())
        start(dialog, pick_filter=dialog.filter_hit,
              on_preview=dialog.preview_hit, on_commit=_commit)
    return dialog


def _apply_theme_palette(widget, theme):
    pal = QPalette()
    bg = QColor(theme.panels)
    fg = QColor(theme.panel_text)
    muted = QColor(theme.panel_text_secondary)
    pal.setColor(QPalette.ColorRole.Window, bg)
    pal.setColor(QPalette.ColorRole.Base, bg)
    pal.setColor(QPalette.ColorRole.WindowText, fg)
    pal.setColor(QPalette.ColorRole.Text, fg)
    pal.setColor(QPalette.ColorRole.PlaceholderText, muted)
    pal.setColor(QPalette.ColorRole.Button, bg)
    pal.setColor(QPalette.ColorRole.ButtonText, fg)
    widget.setPalette(pal)
    widget.setAutoFillBackground(True)
    widget._preview.setPalette(pal)
    widget._preview.setAutoFillBackground(True)
    widget.update()
    widget._preview.update()


def _shot(widget, name, qtbot):
    app = QApplication.instance()
    widget.show()
    widget.adjustSize()
    widget.resize(max(widget.width(), 520), max(widget.height(), 640))
    if app is not None:
        app.processEvents()
    qtbot.wait(20)
    pix = widget.grab()
    assert not pix.isNull()
    path = f'/tmp/batch-i-hole-units-{name}.png'
    assert pix.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


class RecordingHost:
    """Production emit/undo boundary without constructing the window."""

    def __init__(self, source: str, faces=(FACE,)):
        self.source = source
        self.faces = list(faces)
        self.writes: list = []
        self.undos: list = []
        self.placements: list = []
        self.callbacks = 0

    def live_source(self):
        return self.source

    def live_faces(self):
        return tuple(self.faces)

    def commit(self, placement):
        self.callbacks += 1
        self.placements.append(placement)
        result = apply_placement(self.source, placement)
        self.undos.append(self.source)
        self.writes.append(result)
        if not hasattr(result, 'text'):
            return result
        self.source = result.text
        return result

    def undo(self):
        if not self.undos:
            return
        self.source = self.undos.pop()
        if self.writes:
            self.writes.pop()


def test_pinned_chart_table_oracles():
    assert M8_MEDIUM_MM == 9.0
    assert M8_FINE_MM == 8.4
    assert M8_COARSE_MM == 10.0
    assert M8_CBORE_MM == 14.0
    assert QUARTER_NORMAL_IN == 0.281
    assert QUARTER_CBORE_IN == 0.438
    m8 = hole_spec('M8', kind='simple', fit='medium')
    assert _display_from_chart_inches(m8.bore_dia, 'mm') == pytest.approx(9.0)
    quarter = hole_spec('1/4-20', kind='simple', fit='normal')
    assert _display_from_chart_inches(quarter.bore_dia, 'inch') == pytest.approx(
        0.281)


@pytest.mark.parametrize('kind', SLOT_HOLE_KINDS)
@pytest.mark.parametrize('unit', DISPLAY_UNITS)
def test_m8_chart_bore_matches_si_oracle(kind, unit):
    row = hole_spec('M8', kind=kind, fit='medium')
    si_m = _si_from_inches(row.bore_dia)
    expected = _display_from_si(si_m, unit)
    got = slot_bore_diameter(kind, 'M8', unit=unit, fit='medium')
    assert got == pytest.approx(expected)
    assert got == pytest.approx(_display_from_mm(M8_MEDIUM_MM, unit))
    if unit == 'mm':
        assert got == pytest.approx(9.0)


@pytest.mark.parametrize('kind', SLOT_HOLE_KINDS)
@pytest.mark.parametrize('unit', DISPLAY_UNITS)
def test_quarter_twenty_chart_bore_matches_si_oracle(kind, unit):
    row = hole_spec('1/4-20', kind=kind, fit='normal')
    si_m = _si_from_inches(row.bore_dia)
    expected = _display_from_si(si_m, unit)
    got = slot_bore_diameter(kind, '1/4-20', unit=unit, fit='normal')
    assert got == pytest.approx(expected)
    inch_oracle = Q_(QUARTER_NORMAL_IN, 'inch').to(PINT_NAME[unit]).magnitude
    assert got == pytest.approx(inch_oracle)
    if unit in ('inch', 'in'):
        assert got == pytest.approx(0.281)


@pytest.mark.parametrize('kind', ('counterbore_slot', 'countersink_slot'))
@pytest.mark.parametrize('unit', DISPLAY_UNITS)
def test_headed_chart_matches_si_oracle(kind, unit):
    row = hole_spec('M8', kind=kind, fit='medium')
    inches = (row.counterbore_dia if kind == 'counterbore_slot'
              else row.countersink_dia)
    assert inches is not None
    expected = _display_from_chart_inches(inches, unit)
    got = _head_diameter(kind, 'M8', unit=unit, fit='medium')
    assert got == pytest.approx(expected)
    if kind == 'counterbore_slot':
        assert got == pytest.approx(_display_from_mm(M8_CBORE_MM, unit))
        if unit == 'mm':
            assert got == pytest.approx(14.0)


def test_unknown_unit_refuses_chart_scale():
    assert slot_bore_diameter('slot', 'M8', unit='parsec') is None
    assert slot_bore_diameter('slot', 'M8', unit='yard') is None
    assert slot_bore_diameter('slot', 'M8', unit='') is None
    assert _head_diameter('counterbore_slot', 'M8', unit='parsec',
                          fit='medium') is None
    custom = slot_bore_diameter('slot', '12', unit='parsec')
    assert custom == pytest.approx(12.0)


def test_custom_numeric_size_is_not_scaled():
    for unit in DISPLAY_UNITS:
        assert slot_bore_diameter('slot', '12', unit=unit) == pytest.approx(12.0)
        assert slot_bore_diameter('slot', '0.37', unit=unit) == pytest.approx(0.37)


@pytest.mark.parametrize('unit,size,fit,spacing', (
    ('cm', 'M8', 'medium', 1.6),
    ('m', 'M8', 'medium', 0.016),
    ('ft', '1/4-20', 'normal', 0.5),
))
@pytest.mark.parametrize('kind', SLOT_HOLE_KINDS)
def test_dialog_overall_and_schematic_use_document_unit(
        qtbot, unit, size, fit, spacing, kind):
    dialog = _place_dialog(qtbot, unit=unit)
    _fill_slot(dialog, kind=kind, length=f'{spacing:g}', size=size)
    _select_fit(dialog, fit)
    qtbot.wait(10)
    bore = slot_bore_diameter(kind, size, unit=unit, fit=fit)
    assert bore is not None and bore > 0.0
    row = hole_spec(size, kind=kind, fit=fit)
    assert bore == pytest.approx(_display_from_chart_inches(row.bore_dia, unit))
    overall = overall_slot_length(spacing, bore)
    preview = dialog._preview
    assert preview.centre_spacing() == pytest.approx(spacing)
    assert preview.bore_diameter() == pytest.approx(bore)
    assert preview.overall_length() == pytest.approx(overall)
    assert preview.overall_length() != preview.centre_spacing()
    assert dialog._overall.text() == _overall_text(overall, spacing, bore, unit)
    assert dialog._length_unit.text() == unit
    head = _head_diameter(kind, size, unit=unit, fit=fit) or 0.0
    assert preview.head_diameter() == pytest.approx(head)
    if kind != 'slot':
        assert head > bore
        assert preview.head_diameter() / preview.bore_diameter() == pytest.approx(
            head / bore)
    mm_bore = slot_bore_diameter(kind, size, unit='mm', fit=fit)
    assert preview.bore_diameter() / mm_bore == pytest.approx(
        _display_from_mm(1.0, unit))


def test_cm_and_mm_schematic_ratios_are_physically_equivalent(qtbot):
    cm = _place_dialog(qtbot, unit='cm')
    mm = _place_dialog(qtbot, unit='mm')
    _fill_slot(cm, kind='counterbore_slot', length='1.6', size='M8')
    _fill_slot(mm, kind='counterbore_slot', length='16', size='M8')
    qtbot.wait(10)
    assert cm._preview.bore_diameter() == pytest.approx(0.9)
    assert mm._preview.bore_diameter() == pytest.approx(9.0)
    assert cm._preview.head_diameter() == pytest.approx(1.4)
    assert mm._preview.head_diameter() == pytest.approx(14.0)
    assert cm._preview.overall_length() == pytest.approx(2.5)
    assert mm._preview.overall_length() == pytest.approx(25.0)
    assert cm._preview.overall_length() / cm._preview.bore_diameter() == (
        pytest.approx(mm._preview.overall_length() / mm._preview.bore_diameter()))
    assert cm._preview.head_diameter() / cm._preview.bore_diameter() == (
        pytest.approx(mm._preview.head_diameter() / mm._preview.bore_diameter()))
    assert '2.5 cm' in cm._overall.text()
    assert '0.9 cm' in cm._overall.text()
    assert '25' in mm._overall.text()
    assert '9' in mm._overall.text()
    # Canonical chart note stays mm/in; overall is the document unit.
    assert 'mm' in cm._head.text().lower()
    assert 'cm' in cm._overall.text()


def test_custom_slot_size_stays_in_input_unit(qtbot):
    dialog = _place_dialog(qtbot, unit='cm')
    _fill_slot(dialog, kind='slot', length='2', size='1.2')
    qtbot.wait(10)
    assert dialog._preview.bore_diameter() == pytest.approx(1.2)
    assert dialog._preview.overall_length() == pytest.approx(3.2)
    assert '1.2 cm' in dialog._overall.text()
    assert dialog._preview.bore_diameter() != pytest.approx(12.0)
    assert dialog._preview.bore_diameter() != pytest.approx(0.12)
    _fill_slot(dialog, kind='slot', length='2', size='M8')
    qtbot.wait(10)
    assert dialog._preview.bore_diameter() == pytest.approx(0.9)
    assert dialog._preview.overall_length() == pytest.approx(2.9)


def test_fit_change_refreshes_scale(qtbot):
    dialog = _place_dialog(qtbot, unit='cm')
    _fill_slot(dialog, kind='slot', length='1.6', size='M8')
    _select_fit(dialog, 'medium')
    qtbot.wait(10)
    assert dialog._preview.bore_diameter() == pytest.approx(0.9)
    stale = dialog._preview.overall_length()
    _select_fit(dialog, 'fine')
    qtbot.wait(10)
    assert dialog._preview.bore_diameter() == pytest.approx(
        _display_from_mm(M8_FINE_MM, 'cm'))
    assert dialog._preview.overall_length() != pytest.approx(stale)
    _select_fit(dialog, 'coarse')
    qtbot.wait(10)
    assert dialog._preview.bore_diameter() == pytest.approx(
        _display_from_mm(M8_COARSE_MM, 'cm'))
    assert dialog._preview.overall_length() == pytest.approx(
        overall_slot_length(1.6, 1.0))


def test_invalid_custom_head_size_clears_schematic_and_recovers(qtbot):
    dialog = _place_dialog(qtbot, unit='cm')
    _fill_slot(dialog, kind='counterbore_slot', length='1.6', size='M8')
    qtbot.wait(10)
    assert dialog._preview._valid is True
    assert dialog._preview.head_diameter() == pytest.approx(1.4)
    dialog._size.setCurrentText('8')
    qtbot.wait(10)
    assert dialog._preview._valid is False
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._status.text() == CUSTOM_SIZE_LIMIT
    dialog._size.setCurrentText('M8')
    qtbot.wait(10)
    assert dialog._preview._valid is True
    assert dialog._preview.bore_diameter() == pytest.approx(0.9)
    assert dialog._preview.head_diameter() == pytest.approx(1.4)
    dialog._size.setCurrentText('not-a-fastener')
    qtbot.wait(10)
    assert dialog._preview._valid is False
    assert 'Overall length =' in dialog._overall.text()


def test_cancel_preview_leaves_source_model_dirty_and_undo(qtbot):
    host = RecordingHost(PLATE_CM)
    before = host.source
    dialog = _place_dialog(qtbot, unit='cm', host=host, source=PLATE_CM)
    try:
        _fill_slot(dialog, kind='slot', length='1.6', size='M8')
        dialog.add_point(0.0, 0.0)
        qtbot.wait(10)
        assert dialog._preview._valid is True
        assert host.callbacks == 0
        assert host.writes == []
        assert host.source == before
        qtbot.keyClick(dialog, Qt.Key.Key_Escape)
        qtbot.wait(10)
        assert host.callbacks == 0
        assert host.undos == []
        assert host.source == before
        assert dialog.result() == QDialog.DialogCode.Rejected
    finally:
        close_for_run()

    host = RecordingHost(PLATE_CM)
    before = host.source
    dialog = _place_dialog(qtbot, unit='cm', host=host, source=PLATE_CM)
    try:
        _fill_slot(dialog, kind='counterbore_slot', length='1.6', size='M8')
        dialog.add_point(0.0, 0.0)
        box = dialog.findChild(QDialogButtonBox)
        box.button(QDialogButtonBox.StandardButton.Cancel).click()
        qtbot.wait(10)
        assert host.callbacks == 0
        assert host.source == before
    finally:
        close_for_run()


def test_accepted_form_keeps_placement_schema_and_commits_once(qtbot):
    host = RecordingHost(PLATE_CM)
    dialog = _place_dialog(qtbot, unit='cm', host=host, source=PLATE_CM)
    try:
        _fill_slot(dialog, kind='slot', length='1.6', angle='15', size='M8')
        dialog.add_point(0.2, 0.1)
        dialog.accept()
        qtbot.wait(10)
        assert host.callbacks == 1
        placement = host.placements[0]
        assert {f.name for f in fields(placement)} == PLACEMENT_FIELDS
        assert placement == HolePlacement(
            face=FACE, kind='slot', size='M8', through=True,
            fit='medium', standard='ISO', center=(0.2, 0.1),
            points=((0.2, 0.1),), length=1.6, angle=15.0, unit='cm')
        assert isinstance(host.writes[0], SourceEdit)
        assert "kind='slot'" in host.source
        assert "size='M8'" in host.source
        assert 'length=1.6 * cm' in host.source
        host.undo()
        assert host.source == PLATE_CM
    finally:
        close_for_run()


def test_tooltips_and_keyboard_traversal(qtbot):
    dialog = _place_dialog(qtbot, unit='cm')
    _fill_slot(dialog, kind='slot', length='1.6', size='M8')
    assert dialog._length.toolTip() == LENGTH_TIP
    assert dialog._angle.toolTip() == ANGLE_TIP
    assert dialog._size.toolTip() == SIZE_TIP
    assert dialog._preview.toolTip() == PREVIEW_TIP
    chain = []
    widget = dialog._standard
    seen = {id(widget)}
    for _ in range(40):
        widget = widget.nextInFocusChain()
        if widget is None or id(widget) in seen:
            break
        seen.add(id(widget))
        chain.append(widget)
    assert dialog._kind in chain
    assert dialog._size in chain
    assert dialog._fit in chain
    assert dialog._length in chain
    assert dialog._angle in chain
    ok = dialog._buttons.button(QDialogButtonBox.StandardButton.Ok)
    cancel = dialog._buttons.button(QDialogButtonBox.StandardButton.Cancel)
    assert ok in chain
    assert cancel in chain
    dialog._standard.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.keyClick(dialog._standard, Qt.Key.Key_Tab)
    qtbot.keyClick(dialog._kind, Qt.Key.Key_Tab)


def test_legacy_slot_edit_is_read_only(qtbot):
    edit = SimpleNamespace(
        name='Slot', kind='slot', size='M8', through=True, depth=None,
        hand='right', face=FACE, fit=None, center=(0.0, 0.0),
        thread=None, length=16.0, angle=30.0)
    dialog = hole_dialog_for_edit(None, edit, unit='mm')
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(10)
    assert dialog._kind.currentData() == 'slot'
    assert not dialog._kind.isEnabled()
    assert dialog._warning.text() == SLOT_EDIT_READONLY
    assert not dialog._length.isEnabled()
    ok = dialog._buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert ok is not None and not ok.isEnabled()
    assert dialog._preview.bore_diameter() == pytest.approx(9.0)
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted

    circular = HoleEdit(
        name='Mount', kind='simple', size='M8', through=True, face=FACE)
    locked = hole_dialog_for_edit(None, circular, unit='mm')
    qtbot.addWidget(locked)
    assert locked._kind.findData('slot') < 0


def test_offscreen_theme_screenshots(qtbot):
    shots = []
    previous = current_theme().name
    try:
        for theme_name in (PALETTE_A_NAME, PALETTE_B_NAME):
            theme = set_current_theme(theme_name, settings=None)
            cases = (
                ('cm-slot', 'cm', 'slot', '1.6', 'M8'),
                ('mm-slot', 'mm', 'slot', '16', 'M8'),
                ('counterbore-slot', 'cm', 'counterbore_slot', '1.6', 'M8'),
            )
            for label, unit, kind, length, size in cases:
                dialog = _place_dialog(qtbot, unit=unit)
                _fill_slot(dialog, kind=kind, length=length, size=size)
                _apply_theme_palette(dialog, theme)
                qtbot.wait(10)
                if unit == 'cm' and kind == 'slot':
                    assert dialog._preview.bore_diameter() == pytest.approx(0.9)
                    assert '0.9 cm' in dialog._overall.text()
                if unit == 'mm':
                    assert dialog._preview.bore_diameter() == pytest.approx(9.0)
                    assert '9' in dialog._overall.text()
                if kind == 'counterbore_slot':
                    assert dialog._preview.head_diameter() == pytest.approx(1.4)
                shots.append(_shot(dialog, f'{label}-{theme_name}', qtbot))
                dialog.close()
    finally:
        set_current_theme(previous, settings=None)
    assert len(shots) == 6
    for path in shots:
        assert os.path.getsize(path) > 100
