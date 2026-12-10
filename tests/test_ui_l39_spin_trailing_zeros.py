"""l39_426: corner / offset / text spins show no insignificant zeros.

A metre file opens these spins at 7 decimals, so a 5 mm seed read
``0.0050000``. The shared private ``TrimmedDoubleSpinBox`` trims the
shown text only (``0.005``, ``12.5``, ``0``). Pins: the value Qt parses
from typed text, the stored value and the plan the dialog hands on are
exactly a plain ``QDoubleSpinBox``'s; size hints are a plain spin's;
typing ``1.50`` is not rewritten under the cursor.
"""
from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QCoreApplication, QEvent, QLocale  # noqa: E402
from PyQt6.QtTest import QTest                                # noqa: E402
from PyQt6.QtWidgets import QApplication, QDoubleSpinBox      # noqa: E402

from kenforma.ui._trimmed_spin import TrimmedDoubleSpinBox    # noqa: E402
from kenforma.ui.sketch_corner_dialog import SketchCornerDialog  # noqa: E402
from kenforma.ui.sketch_offset_dialog import OffsetEntitiesDialog  # noqa: E402
from kenforma.ui.sketch_text_dialog import SketchTextDialog   # noqa: E402

_APP = QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _flush_deferred_delete():
    """Delete this test's deleteLater() widgets before the next test.

    Without it each test's dialogs pile up as zombies for the whole
    xdist worker (the #4469 crash class). Teardown only; no timing.
    """
    yield
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _fillet(unit):
    return SketchCornerDialog(kind='fillet', distance_m=0.005, unit=unit)


def _chamfer(unit):
    return SketchCornerDialog(kind='chamfer', distance_m=0.005, unit=unit,
                              distance2_m=0.005)


def _offset(unit):
    return OffsetEntitiesDialog(distance_m=0.005, side='left', unit=unit)


def _text(unit):
    return SketchTextDialog(text='A', height_m=0.005, unit=unit)


# (factory, spin attribute, plan reader giving the stored SI value)
SPINS = [
    ('fillet', _fillet, '_distance',
     lambda d: d.plan().distance_m),
    ('chamfer2', _chamfer, '_second',
     lambda d: d.plan().distance2_m),
    ('offset', _offset, '_distance',
     lambda d: d.plan().distance_m),
    ('text', _text, '_height',
     lambda d: d.params()['height']),
]
TYPED = ['0.0050000', '0.0000001', '12.5', '0']


def _plain_like(spin):
    """A plain QDoubleSpinBox configured exactly like ``spin``."""
    plain = QDoubleSpinBox()
    plain.setFont(spin.font())
    plain.setLocale(spin.locale())
    plain.setDecimals(spin.decimals())
    plain.setRange(spin.minimum(), spin.maximum())
    plain.setSingleStep(spin.singleStep())
    plain.setValue(spin.value())
    return plain


def _type_in(spin, text):
    editor = spin.lineEdit()
    editor.setText(text)
    spin.interpretText()
    return spin.value()


def _trim(text):
    if '.' in text:
        text = text.rstrip('0').rstrip('.')
    return text or '0'


def test_spins_use_the_trimmed_class():
    for _name, make, attr, _read in SPINS:
        for unit in ('meter', 'mm'):
            dialog = make(unit)
            try:
                assert isinstance(getattr(dialog, attr), TrimmedDoubleSpinBox)
            finally:
                dialog.deleteLater()
    dialog = _text('mm')
    try:
        assert isinstance(dialog._angle, TrimmedDoubleSpinBox)
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize('name,make,attr,read', SPINS,
                         ids=[s[0] for s in SPINS])
def test_meter_seed_shows_trimmed(name, make, attr, read):
    dialog = make('meter')
    try:
        spin = getattr(dialog, attr)
        assert spin.decimals() == 7
        assert spin.text() == '0.005'
        assert spin.cleanText() == '0.005'
        assert read(dialog) == 0.005
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize('typed', TYPED)
@pytest.mark.parametrize('unit', ['meter', 'mm'])
@pytest.mark.parametrize('name,make,attr,read', SPINS,
                         ids=[s[0] for s in SPINS])
def test_typed_value_matches_a_plain_spin(name, make, attr, read, unit,
                                          typed):
    dialog = make(unit)
    try:
        spin = getattr(dialog, attr)
        plain = _plain_like(spin)
        got = _type_in(spin, typed)
        want = _type_in(plain, typed)
        assert repr(got) == repr(want)
        assert spin.text() == _trim(plain.text())
        # The shown text parses back to the same stored value.
        assert spin.valueFromText(spin.text()) == got
        # The dialog hands on the typed value in SI, unchanged.
        assert read(dialog) == got * dialog._scale
        plain.deleteLater()
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize('typed,shown', [
    ('0.0050000', '0.005'), ('0.0000001', '0.0000001'),
    ('12.5', '12.5'), ('0', '0.005')])  # below min: Qt keeps the value
def test_offset_meter_plan_round_trip(typed, shown):
    dialog = _offset('meter')
    try:
        _type_in(dialog._distance, typed)
        assert dialog._distance.text() == shown
        assert repr(dialog.plan().distance_m) == repr(
            float(QDoubleSpinBox.valueFromText(dialog._distance, shown)))
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize('typed,shown', [
    ('0.0050000', '0.005'), ('0.0000001', '0.0000001'),
    ('12.5', '12.5'), ('0', '0')])
def test_text_meter_height_round_trip(typed, shown):
    dialog = _text('meter')
    try:
        _type_in(dialog._height, typed)
        assert dialog._height.text() == shown
        assert dialog.params()['height'] == float(shown)
    finally:
        dialog.deleteLater()


def test_text_angle_and_mm_trim():
    dialog = _text('mm')
    try:
        assert dialog._height.text() == '5'
        assert dialog._angle.text() == '0'
        dialog._angle.setValue(-12.5)
        assert dialog._angle.text() == '-12.5'
    finally:
        dialog.deleteLater()


def test_negative_zero_and_locale_point():
    dialog = _text('mm')
    try:
        dialog._angle.setValue(-0.0)
        assert dialog._angle.text() == '0'
        dialog._angle.setValue(-0.00001)
        assert dialog._angle.text() == '0'
    finally:
        dialog.deleteLater()
    spin = TrimmedDoubleSpinBox()
    try:
        spin.setLocale(QLocale(QLocale.Language.German))
        spin.setDecimals(7)
        spin.setRange(0.0, 1e6)
        spin.setValue(12.5)
        assert spin.text() == '12,5'
        assert repr(_type_in(spin, '0,0050000')) == repr(0.005)
        assert spin.text() == '0,005'
    finally:
        spin.deleteLater()


@pytest.mark.parametrize('unit', ['meter', 'mm'])
@pytest.mark.parametrize('name,make,attr,read', SPINS,
                         ids=[s[0] for s in SPINS])
def test_size_hints_match_a_plain_spin(name, make, attr, read, unit):
    dialog = make(unit)
    try:
        spin = getattr(dialog, attr)
        plain = _plain_like(spin)
        assert spin.sizeHint() == plain.sizeHint()
        assert spin.minimumSizeHint() == plain.minimumSizeHint()
        plain.deleteLater()
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize('unit', ['meter', 'mm'])
@pytest.mark.parametrize('name,make,attr,read', SPINS,
                         ids=[s[0] for s in SPINS])
def test_mid_edit_text_is_not_rewritten(name, make, attr, read, unit):
    dialog = make(unit)
    try:
        dialog.show()
        spin = getattr(dialog, attr)
        editor = spin.lineEdit()
        spin.setFocus()
        editor.selectAll()
        QTest.keyClicks(editor, '1.50')
        QApplication.processEvents()
        assert editor.text() == '1.50'
        assert editor.cursorPosition() == 4
        assert spin.value() == 1.5
        QTest.keyClicks(editor, '0')
        QApplication.processEvents()
        assert editor.text() == '1.500'
        assert editor.cursorPosition() == 5
    finally:
        dialog.hide()
        dialog.deleteLater()
