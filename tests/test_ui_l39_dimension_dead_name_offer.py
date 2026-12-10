"""l39_444 (#4457 UXC LOW-1 / LOW-2, #4452 FU-4): Smart Dimension copy.

LOW-2: the clash, fold and twin sentences offer ``{number} * {name}`` for
the name. When that value is the wrong dimension or out of range (``45 *
deg`` is 450° beside ``deg = 10 * degree``), Enter would refuse it, so the
sentence drops the dead offer and says why. The unit offer is unchanged.

LOW-1: the micro sign and Greek mu (``75 µm``) beside ``UM`` / ``Um`` get
the same twin note as ASCII ``75 um``.
"""
from __future__ import annotations

import pytest

from kenforma.ui.sketch_dimension_value import (
    MSG_NAME_CLASH, MSG_NAME_CLASH_DEAD, MSG_NAME_CLASH_FOLD,
    MSG_NAME_CLASH_FOLD_DEAD, MSG_UNIT_NOT_NAME, MSG_UNIT_NOT_NAME_DEAD,
)
from kenforma.ui.sketch_smart_dimension import dimension_status_text
from tests.test_ui_l39_dimension_unit_name_clash import _parse
from tests.test_ui_l39_dimension_unit_name_clash import _session as _clash_session

MICRO = '\u00b5m'
MU = '\u03bcm'

# --- LOW-2: a dead name offer is dropped ------------------------------------

DEAD_CLASH = [
    # typed, constant line, kind, unit offered, why
    ('45 deg', 'deg = 10 * degree\n', 'angle', '\u00b0',
     'is 450\u00b0, not between 0\u00b0 and 180\u00b0'),
    ('18 deg', 'deg = 10 * degree\n', 'angle', '\u00b0',
     'is 180\u00b0, not between 0\u00b0 and 180\u00b0'),
    ('1 rad', 'rad = 5 * mm\n', 'angle', 'radian', 'is a length'),
    ('75 m', 'm = -5 * mm\n', 'length', 'meter', 'is not more than 0'),
    ('75 m', 'm = 3 * degree\n', 'length', 'meter', 'is an angle'),
]


@pytest.mark.parametrize('text, consts, kind, unit, why', DEAD_CLASH)
def test_a_dead_name_offer_is_dropped_from_the_clash(
        text, consts, kind, unit, why):
    number, token = text.split()
    parsed = _parse(text, consts, kind=kind)
    assert parsed.written == ''
    assert parsed.reason == MSG_NAME_CLASH_DEAD.format(
        token=token, number=number, unit=unit, why=why)
    assert parsed.reason == (
        f'`{token}` is a name in this file, but {number} * {token} {why}. '
        f'Type {number} {unit} for the unit.')
    assert 'for the name' not in parsed.reason


@pytest.mark.parametrize('text, consts, kind, unit, why', DEAD_CLASH)
def test_the_dropped_offer_really_is_refused(text, consts, kind, unit, why):
    number, token = text.split()
    assert _parse(f'{number} * {token}', consts, kind=kind).reason != ''


@pytest.mark.parametrize('text, consts, kind, unit, why', DEAD_CLASH)
def test_the_kept_unit_offer_still_types(text, consts, kind, unit, why):
    number = text.split()[0]
    advice = _parse(f'{number} {unit}', consts, kind=kind)
    assert advice.reason == ''


@pytest.mark.parametrize('typed', ['DEG', 'Deg'])
def test_a_dead_name_offer_is_dropped_from_the_fold(typed):
    parsed = _parse(f'45 {typed}', 'deg = 10 * degree\n', kind='angle')
    assert parsed.written == ''
    assert parsed.reason == MSG_NAME_CLASH_FOLD_DEAD.format(
        typed=typed, name='deg', number='45', unit='\u00b0',
        why='is 450\u00b0, not between 0\u00b0 and 180\u00b0')
    assert parsed.reason == (
        f'`{typed}` reads as `deg`, a name in this file, but 45 * deg is '
        '450\u00b0, not between 0\u00b0 and 180\u00b0. Type 45 \u00b0 for '
        'the unit.')


@pytest.mark.parametrize('consts, typed', [
    ('DEG = 10 * degree\n', '45 deg'),
    ('M = -3 * mm\n', '75 m'),
    ('M = 3 * degree\n', '75 m'),
])
def test_a_dead_name_offer_is_dropped_from_the_twin_note(consts, typed):
    number, token = typed.split()
    name = consts.split()[0]
    kind = 'angle' if token == 'deg' else 'length'
    parsed = _parse(typed, consts, kind=kind)
    assert parsed.reason == ''
    assert parsed.note == MSG_UNIT_NOT_NAME_DEAD.format(
        number=number, token=token, name=name)
    assert parsed.note == f'Read {number} {token} as the unit, not `{name}`.'


@pytest.mark.parametrize('text, consts, kind, unit', [
    ('45 deg', 'deg = 1 * degree\n', 'angle', '\u00b0'),
    ('75 m', 'm = 5 * mm\n', 'length', 'meter'),
])
def test_a_live_name_offer_is_kept_in_the_clash(text, consts, kind, unit):
    number, token = text.split()
    parsed = _parse(text, consts, kind=kind)
    assert parsed.reason == MSG_NAME_CLASH.format(
        token=token, number=number, unit=unit)


def test_a_live_name_offer_is_kept_in_the_fold():
    parsed = _parse('45 DEG', 'deg = 1 * degree\n', kind='angle')
    assert parsed.reason == MSG_NAME_CLASH_FOLD.format(
        typed='DEG', name='deg', number='45', unit='\u00b0')


def test_a_live_name_offer_is_kept_in_the_twin_note():
    parsed = _parse('45 deg', 'DEG = 1 * degree\n', kind='angle')
    assert parsed.note == MSG_UNIT_NOT_NAME.format(
        number='45', token='deg', name='DEG')


def test_the_session_refuses_with_the_dead_offer_dropped():
    session = _clash_session('m = -5 * mm\n')
    before = session._source
    session.set_value('75 m')
    want = ('`m` is a name in this file, but 75 * m is not more than 0. '
            'Type 75 meter for the unit.')
    assert session.field_warning == want
    session.commit()
    assert session._source == before


# --- LOW-1: µm / μm beside a same-letters name ------------------------------

@pytest.mark.parametrize('symbol', [MICRO, MU])
@pytest.mark.parametrize('name', ['UM', 'Um', 'uM'])
def test_a_micro_symbol_beside_a_same_letters_name_says_so(symbol, name):
    parsed = _parse(f'75 {symbol}', f'{name} = 3 * mm\n')
    assert parsed.reason == ''
    assert parsed.written == '75 * um'
    assert parsed.quantity.to('meter').magnitude == pytest.approx(75e-6)
    assert parsed.note == MSG_UNIT_NOT_NAME.format(
        number='75', token=symbol, name=name)
    assert parsed.note == (
        f'Read 75 {symbol} as the unit, not `{name}`. '
        f'Type 75 * {name} for the name.')


@pytest.mark.parametrize('symbol', [MICRO, MU])
def test_a_micro_symbol_without_a_twin_has_no_note(symbol):
    parsed = _parse(f'75 {symbol}', 'W = 5 * mm\n')
    assert parsed.reason == ''
    assert parsed.note == ''


def test_a_micro_symbol_beside_um_still_refuses_as_shadowed():
    parsed = _parse(f'75 {MICRO}', 'um = 13 * mm\n')
    assert parsed.written == ''
    assert parsed.reason.startswith('`um` is a name in this file, so')


def test_the_session_shows_the_micro_twin_note_and_commits_the_unit():
    session = _clash_session('UM = 3 * mm\n')
    parsed = session.set_value(f'75 {MICRO}')
    assert parsed.reason == ''
    assert session.field_warning == ''
    want = f'Read 75 {MICRO} as the unit, not `UM`. Type 75 * UM for the name.'
    assert session.hint == want
    assert dimension_status_text(session) == want
    assert 'um' in parsed.written
