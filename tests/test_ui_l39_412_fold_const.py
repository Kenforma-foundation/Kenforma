"""Round 2 pin for #4427: fold ASCII unit case only after a number.

``examples/spur_gear.kenforma`` has ``M = 2 * mm``. Round 1 folded every
name token in ``_rewrite``, so ``M``, ``10 * M``, and ``M / 2`` refused
('Not a number or a known name'; ``10 * M`` became ``10 * * meter``).
The same for constants named ``IN``, ``FT``, ``Deg`` and ``micron``.

Case-fold applies only to a unit word after a number: ``75 M`` is
75 metre, ``75 Mm`` and ``75 MM`` are 75 millimetre. Neither is mega.
"""
from __future__ import annotations

import pytest

from kenforma.ui.sketch_dimension_value import (
    MSG_NAME_CLASH, MSG_NAME_CLASH_FOLD, MSG_UNIT, module_constants, parse_dimension_value,
)

FOLD_CONST_SOURCE = '''\
from kenforma.units import mm, inch, degree
M = 2 * mm
IN = 5 * inch
FT = 3 * mm
Deg = 45 * degree
micron = 7 * mm
'''
CAPITAL_MU = '\u039cm'
MICRO = '\u00b5m'


def _consts():
    return module_constants(FOLD_CONST_SOURCE)


def _parse(text, kind='length', file_unit='mm'):
    return parse_dimension_value(
        text, kind=kind, file_unit=file_unit, angle_unit='degree',
        imported=('mm', 'inch', 'degree'), constants=_consts())


@pytest.mark.parametrize('text, kind, written, unit, value', [
    ('M', 'length', 'M', 'mm', 2.0),
    ('IN', 'length', 'IN', 'inch', 5.0),
    ('FT', 'length', 'FT', 'mm', 3.0),
    ('Deg', 'angle', 'Deg', 'degree', 45.0),
    ('micron', 'length', 'micron', 'mm', 7.0),
    ('10 * M', 'length', '10 * M', 'mm', 20.0),
    ('M / 2', 'length', 'M / 2', 'mm', 1.0),
])
def test_fold_const_bare_names_stay_names(text, kind, written, unit, value):
    parsed = _parse(text, kind=kind)
    assert parsed.reason == ''
    assert parsed.written == written
    assert parsed.quantity.to(unit).magnitude == pytest.approx(value)


def test_fold_const_unit_word_after_a_number_folds_not_mega():
    """``75 Mm`` / ``75 MM`` are millimetre, never mega; ``75 M`` meets ``M``."""
    # #4427 FU: ``M = 2 * mm`` is in this file, so ``75 M`` now refuses
    # and names both readings (test_ui_l39_dimension_unit_name_clash.py).
    parsed_m = _parse('75 M')
    assert parsed_m.written == ''
    assert parsed_m.reason.startswith('`M` is a name in this file.')
    parsed_mm = _parse('75 MM')
    assert parsed_mm.reason == ''
    assert parsed_mm.written == '75 * mm'
    assert parsed_mm.quantity.to('meter').magnitude == pytest.approx(75e-3)
    parsed_mixed = _parse('75 Mm')
    assert parsed_mixed.reason == ''
    assert parsed_mixed.written == '75 * mm'
    assert parsed_mixed.quantity.to('meter').magnitude == pytest.approx(75e-3)


@pytest.mark.parametrize('text, written, meter_value', [
    ('75 Um', '75 * um', 75e-6),
])
def test_fold_const_micron_and_um_after_a_number_still_fold(
        text, written, meter_value):
    parsed = _parse(text)
    assert parsed.reason == ''
    assert parsed.written == written
    assert parsed.quantity.to('meter').magnitude == pytest.approx(meter_value)


def test_fold_const_capital_greek_mu_refused():
    parsed = _parse(f'75 {CAPITAL_MU}')
    assert parsed.written == ''
    assert parsed.reason == MSG_UNIT.format(
        number='75', unit='mm', token=CAPITAL_MU)


def test_mixed_case_unit_after_a_number_folds_on_its_own():
    """Kill drop-`.lower()` on its own: mixed-case after a number folds."""
    parsed_mm = _parse('75 MM')
    assert parsed_mm.reason == ''
    assert parsed_mm.written == '75 * mm'
    assert parsed_mm.quantity.to('meter').magnitude == pytest.approx(75e-3)
    parsed_um = _parse('75 UM', file_unit='um')
    assert parsed_um.reason == ''
    assert parsed_um.written == '75 * um'
    assert parsed_um.quantity.to('meter').magnitude == pytest.approx(75e-6)


@pytest.mark.parametrize('text, file_unit', [
    ('75 Micron', 'mm'), ('75 MICRON', 'um')])
def test_fold_const_micron_beside_a_micron_name_refuses(text, file_unit):
    """#4447 case-fold FU, an intended change: ``micron = 7 * mm`` is a
    name in this file, so ``75 Micron`` / ``75 MICRON`` no longer fold to
    the unit silently; they refuse and name both paths."""
    parsed = _parse(text, file_unit=file_unit)
    assert parsed.written == ''
    assert parsed.reason == MSG_NAME_CLASH_FOLD.format(
        typed=text.split()[1], name='micron', number='75', unit=MICRO)


def test_forty_one_character_unknown_token_must_be_cut():
    """Kill MAX=41: a 41-character unknown word is cut, not echoed whole."""
    word = 'z' * 41
    assert len(word) == 41
    parsed = _parse(f'75 {word}', file_unit='um')
    echo = 'z' * 39 + '\u2026'
    assert parsed.written == ''
    assert word not in parsed.reason
    assert '\u2026' in parsed.reason
    assert parsed.reason == f'Type 75 {MICRO}, not 75 {echo}.'
    assert len(echo) == 40
