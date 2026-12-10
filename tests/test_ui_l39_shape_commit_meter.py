"""
Typed sketch lengths in a metre file are metres (l39_410).

``kenforma.units`` spells the metre ``meter``; a metre file reads
``from kenforma.units import meter`` (or ``meter as m``) and
``display_length_unit`` returns ``'meter'``. ``sketch_emit._M_PER_UNIT``
had only the dead key ``'m'``, so typing 25 in a metre file drew 25 mm
(1000x too short) and the Fillet/Chamfer, Offset Entities and Text
dialogs fell back to millimetres. With ``'meter': 1.0`` those dialogs
open in metres, so they show 7 decimals (0.1 µm), step 0.001 and an
Offset minimum of 1e-7: a millimetre-sized seed round-trips instead of
rounding to 0.1 mm. Captions read ``(m)``. Offscreen, no display marker.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QCoreApplication, QEvent, Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel              # noqa: E402

from kenforma.ui import sketch_emit                           # noqa: E402
from kenforma.ui.picking import Refusal                       # noqa: E402
from kenforma.ui.sketch_corner_dialog import SketchCornerDialog  # noqa: E402
from kenforma.ui.sketch_draw import TOOL_CENTERLINE, TOOL_LINE  # noqa: E402
from kenforma.ui.sketch_offset_dialog import OffsetEntitiesDialog  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard     # noqa: E402
from kenforma.ui.sketch_text_dialog import SketchTextDialog   # noqa: E402
from kenforma.units import execute_kenforma_source            # noqa: E402

from .test_ui_sketch_typed_length import _Window, _type_length  # noqa: E402

_APP = QApplication.instance() or QApplication([])
METER = 'from kenforma.units import meter\n'
METER_AS_M = 'from kenforma.units import meter as m\n'
BLANK_METER = '''\
from kenforma.units import meter
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    return sk
'''


@pytest.fixture(autouse=True)
def _flush_deferred_delete():
    """Delete this test's deleteLater() widgets before the next test.

    Without it each test's dialogs pile up as zombies for the whole
    xdist worker (the #4469 crash class). Teardown only; no timing.
    """
    yield
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _close(value, expected):
    return value == pytest.approx(expected, rel=1e-12, abs=0.0)


def _labels(dialog):
    return [w.text() for w in dialog.findChildren(QLabel)]


# -- the table ---------------------------------------------------------------

def test_table_has_meter():
    assert sketch_emit._M_PER_UNIT['meter'] == 1.0
    for unit, scale in (('m', 1.0), ('cm', 0.01), ('mm', 0.001),
                        ('um', 1e-6), ('inch', 0.0254), ('in', 0.0254)):
        assert sketch_emit._M_PER_UNIT[unit] == scale


# -- typed length (mainwindow _shape_commit_length) --------------------------

@pytest.mark.parametrize('source,literal', [
    (METER, '25.0 * meter'), (METER_AS_M, '25.0 * m')])
@pytest.mark.parametrize('tool', [TOOL_LINE, TOOL_CENTERLINE])
def test_typed_25_in_meter_file_is_25_metres(tool, source, literal):
    window = _Window(unit='meter', tool=tool)
    window._editor._text = source
    assert window._file_length_unit() == 'meter'
    _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
    (value_m,) = window._viewport._draw_session.applied
    assert _close(value_m, 25.0)
    assert not _close(value_m, 0.025)
    assert sketch_emit._length_text(value_m, 'meter', source) == literal


@pytest.mark.parametrize('unit,expected', [
    ('mm', 0.025), ('inch', 0.635), ('um', 25e-6)])
def test_typed_length_other_units_unchanged(unit, expected):
    window = _Window(unit=unit)
    _type_length(window, Qt.Key.Key_2, Qt.Key.Key_5, Qt.Key.Key_Return)
    (value_m,) = window._viewport._draw_session.applied
    assert _close(value_m, expected)


# -- Text: apply_text + dialog -----------------------------------------------

def test_apply_text_in_meter_file_writes_meter():
    got = sketch_emit.apply_text(
        BLANK_METER, place_on_standard('xy'),
        {'text': 'KF', 'at': (0.010, 0.005), 'height': 0.005,
         'unit': 'meter'})
    assert not isinstance(got, Refusal), got
    line = ("sk.text('KF', at=(0.01 * meter, 0.005 * meter), "
            "height=0.005 * meter)")
    assert line in got.text
    assert '* mm' not in got.text
    execute_kenforma_source(got.text)


@pytest.mark.parametrize('seed_m', [0.00375, 0.005, 0.00005])
def test_text_dialog_meter_seed_round_trips(seed_m):
    dialog = SketchTextDialog(text='A', height_m=seed_m, unit='meter')
    try:
        assert dialog._height.decimals() == 7
        assert dialog._height.singleStep() == 0.001
        assert _close(dialog.params()['height'], seed_m)
        assert dialog.params()['unit'] == 'meter'
        labels = _labels(dialog)
        assert 'Height (m)' in labels
        assert 'Height (meter)' not in labels
        assert 'Height (mm)' not in labels
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize('unit,caption', [
    ('mm', 'Height (mm)'), ('inch', 'Height (inch)'),
    ('um', 'Height (\u00b5m)')])
def test_text_dialog_other_units_unchanged(unit, caption):
    dialog = SketchTextDialog(text='A', height_m=0.0254, unit=unit)
    try:
        assert dialog._height.decimals() == 4
        assert dialog._height.singleStep() == 0.5
        assert caption in _labels(dialog)
    finally:
        dialog.deleteLater()


# -- Fillet / Chamfer dialog --------------------------------------------------

@pytest.mark.parametrize('seed_m', [0.01234, 0.00025, 0.00005])
def test_fillet_dialog_meter_seed_round_trips(seed_m):
    dialog = SketchCornerDialog(kind='fillet', distance_m=seed_m, unit='meter')
    try:
        assert dialog._distance.decimals() == 7
        assert dialog._distance.singleStep() == 0.001
        assert dialog._first_caption.text() == 'Radius (m)'
        assert _close(dialog.plan().distance_m, seed_m)
    finally:
        dialog.deleteLater()


def test_chamfer_dialog_meter_two_distances_round_trip():
    dialog = SketchCornerDialog(
        kind='chamfer', distance_m=0.01234, distance2_m=0.00025,
        unit='meter')
    try:
        assert dialog._first_caption.text() == 'Distance 1 (m)'
        assert dialog._mode.currentText() == 'Two distances'
        assert dialog._second_caption.text() == 'Distance 2 (m)'
        assert dialog._second.decimals() == 7
        plan = dialog.plan()
        assert _close(plan.distance_m, 0.01234)
        assert _close(plan.distance2_m, 0.00025)
        dialog._mode.setCurrentText('Distance and angle')
        assert dialog._second.decimals() == 4
        dialog._mode.setCurrentText('Two distances')
        assert dialog._second.decimals() == 7
        assert _close(dialog.plan().distance2_m, 0.00025)
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize('unit,caption,seed_m', [
    ('mm', 'Radius (mm)', 0.01234), ('inch', 'Radius (inch)', 0.0254),
    ('um', 'Radius (\u00b5m)', 5e-6)])
def test_fillet_dialog_other_units_unchanged(unit, caption, seed_m):
    dialog = SketchCornerDialog(kind='fillet', distance_m=seed_m, unit=unit)
    try:
        assert dialog._distance.decimals() == 4
        assert dialog._distance.singleStep() == 0.5
        assert dialog._first_caption.text() == caption
        assert _close(dialog.plan().distance_m, seed_m)
    finally:
        dialog.deleteLater()


# -- Offset Entities dialog ---------------------------------------------------

@pytest.mark.parametrize('seed_m', [0.00005, 0.01234, 0.0001])
def test_offset_dialog_meter_seed_round_trips(seed_m):
    dialog = OffsetEntitiesDialog(distance_m=seed_m, side='left', unit='meter')
    try:
        assert dialog._distance.decimals() == 7
        assert dialog._distance.singleStep() == 0.001
        assert dialog._distance.minimum() == 1e-7
        assert dialog._distance_label.text() == 'Distance (m)'
        for tip in (dialog._distance.toolTip(),
                    dialog._distance_label.toolTip()):
            assert '(m)' in tip
            assert '(meter)' not in tip
        assert _close(dialog.plan().distance_m, seed_m)
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize('unit,label', [
    ('mm', 'Distance (mm)'), ('inch', 'Distance (inch)'),
    ('um', 'Distance (\u00b5m)')])
def test_offset_dialog_other_units_unchanged(unit, label):
    dialog = OffsetEntitiesDialog(distance_m=0.0254, side='left', unit=unit)
    try:
        assert dialog._distance.decimals() == 4
        assert dialog._distance.minimum() == 0.0001
        assert dialog._distance.singleStep() == 0.5
        assert dialog._distance_label.text() == label
        assert _close(dialog.plan().distance_m, 0.0254)
    finally:
        dialog.deleteLater()
