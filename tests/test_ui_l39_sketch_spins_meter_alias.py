"""l39_438: the metre alias ``m`` gets the metre spin in Corner, Offset, Text.

A ``meter as m`` (or ``import m``) file hands these dialogs the unit
``m``. Main keyed the 7-decimal / 1e-7 / 0.001-step metre spin on the
word ``meter`` only, so ``m`` opened at 4 decimals with a 0.1 mm floor:
a 12.3 µm fillet or offset seed was written back as 0.1 mm and a
12.3 µm text height as 0. Both spellings are metres, so both now get
the same spin. Other units keep their 4-decimal spin.
"""
from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                       # noqa: E402

from kenforma.ui import sketch_corner, sketch_offset          # noqa: E402
from kenforma.ui.sketch_corner_dialog import SketchCornerDialog  # noqa: E402
from kenforma.ui.sketch_offset_dialog import OffsetEntitiesDialog  # noqa: E402
from kenforma.ui.sketch_text_dialog import SketchTextDialog   # noqa: E402

_APP = QApplication.instance() or QApplication([])

SEED_M = 1.23e-05          # 12.3 µm: below main's 0.1 mm floor for ``m``


def _fillet(unit, seed=SEED_M):
    return SketchCornerDialog(kind='fillet', distance_m=seed, unit=unit)


def _chamfer(unit, seed=SEED_M):
    return SketchCornerDialog(kind='chamfer', distance_m=0.005, unit=unit,
                              distance2_m=seed)


def _offset(unit, seed=SEED_M):
    return OffsetEntitiesDialog(distance_m=seed, side='left', unit=unit)


def _text(unit, seed=SEED_M):
    return SketchTextDialog(text='A', height_m=seed, unit=unit)


SPINS = [
    ('fillet', _fillet, '_distance', lambda d: d.plan().distance_m),
    ('chamfer2', _chamfer, '_second', lambda d: d.plan().distance2_m),
    ('offset', _offset, '_distance', lambda d: d.plan().distance_m),
    ('text', _text, '_height', lambda d: d.params()['height']),
]
IDS = [row[0] for row in SPINS]


def _spec(spin):
    return (spin.decimals(), spin.minimum(), spin.maximum(),
            spin.singleStep())


@pytest.mark.parametrize('name,make,attr,read', SPINS, ids=IDS)
def test_alias_m_spin_is_the_meter_spin(name, make, attr, read):
    alias, word = make('m'), make('meter')
    assert _spec(getattr(alias, attr)) == _spec(getattr(word, attr))
    assert getattr(alias, attr).decimals() == 7


@pytest.mark.parametrize('name,make,attr,read', SPINS, ids=IDS)
def test_alias_m_keeps_a_micrometre_seed(name, make, attr, read):
    dialog = make('m')
    assert read(dialog) == pytest.approx(SEED_M, rel=1e-9)
    assert read(dialog) == read(make('meter'))


@pytest.mark.parametrize('name,make,attr,read', SPINS, ids=IDS)
def test_alias_m_typed_micrometres_are_kept(name, make, attr, read):
    dialog = make('m', seed=0.005)
    spin = getattr(dialog, attr)
    spin.lineEdit().setText('0.0000123')
    spin.interpretText()
    assert read(dialog) == pytest.approx(SEED_M, rel=1e-9)


@pytest.mark.parametrize('unit', ['mm', 'um', 'cm', 'inch', 'in'])
@pytest.mark.parametrize('name,make,attr,read', SPINS, ids=IDS)
def test_other_units_keep_the_four_decimal_spin(name, make, attr, read,
                                                unit):
    assert getattr(make(unit, seed=0.005), attr).decimals() == 4


@pytest.mark.parametrize('source', [
    'from kenforma.units import meter as m\n',
    'from kenforma.units import m\n',
])
def test_meter_as_m_file_reaches_the_meter_spin(source):
    corner_unit = sketch_corner.file_length_unit(source)
    offset_unit = sketch_offset.file_length_unit(source)
    # Corner keeps the file's own spelling (it writes ``* m``); Offset
    # reads the canonical word. Either way the spin is the metre spin.
    assert corner_unit == 'm'
    assert offset_unit in ('m', 'meter')
    fillet = _fillet(corner_unit)
    offset = _offset(offset_unit)
    assert fillet._distance.decimals() == 7
    assert offset._distance.decimals() == 7
    assert fillet.plan().distance_m == pytest.approx(SEED_M, rel=1e-9)
    assert offset.plan().distance_m == pytest.approx(SEED_M, rel=1e-9)
