"""#4459 MED/LOW follow-ups: a dead unit offer is dropped and a minus is kept.

When ``N unit`` clashes with a file name, the refusal offers ``N * name``
for the name and ``N unit`` for the unit. #4459 drops a name offer Enter
would refuse; this drops a unit offer Enter would refuse too (a length
unit in an angle field, 0, an angle out of range) and says why. A unary
minus stays on the echoed number (``-2 m`` echoed ``2``). No Qt.
"""

from __future__ import annotations

import pytest

from kenforma.ui.sketch_dimension_value import (
    module_constants, parse_dimension_value)

SOURCE = (
    'from kenforma.units import mm, degree\n'
    'm = 5 * mm\n'
    'M = 3 * mm\n'
    'rad = 0.1 * degree\n'
    'RAD = 0.1 * degree\n'
    'deg = 10 * degree\n'
)
SOURCE_DEG1 = (
    'from kenforma.units import mm, degree\n'
    'deg = 1 * degree\n'
)


def _parse(text: str, kind: str, source: str = SOURCE, imported=()):
    return parse_dimension_value(
        text, kind=kind, file_unit='mm', angle_unit='degree',
        constants=module_constants(source), imported=imported)


def _reason(text: str, kind: str, source: str = SOURCE) -> str:
    result = _parse(text, kind, source)
    assert result.written is None or result.reason
    return result.reason


def _type_offers(reason: str):
    """Formulae after ``Type `` that Enter should accept (not a next-step)."""
    if 'Type ' not in reason:
        return
    offer = reason.split('Type ', 1)[1]
    for piece in offer.replace(', or ', ';').split(';'):
        piece = piece.split(' for the ')[0].strip().rstrip('.')
        if not piece or ' is ' in piece:
            continue
        if piece[:1] not in '0123456789.' and not (
                piece.startswith('-') and piece[1:2].isdigit()):
            continue
        yield piece


CASES = [
    # Unit offer dead, name offer live: keep only the name offer.
    ('500 rad', 'angle',
     '`rad` is a name in this file. Type 500 * rad for the name; '
     '500 radian is 28647.9\u00b0, not between 0\u00b0 and 180\u00b0.'),
    ('500 Rad', 'angle',
     '`Rad` reads as `RAD`, a name in this file. Type 500 * RAD for the '
     'name; 500 radian is 28647.9\u00b0, not between 0\u00b0 and 180\u00b0.'),
    # Both offers dead: neither is offered; next step names the field.
    ('75 m', 'angle',
     '`m` is a name in this file. 75 * m and 75 meter are lengths. '
     'Type an angle between 0\u00b0 and 180\u00b0.'),
    ('75 M', 'angle',
     '`M` is a name in this file. 75 * M and 75 meter are lengths. '
     'Type an angle between 0\u00b0 and 180\u00b0.'),
    # The unit spelling offered is never itself a file name.
    ('0.5 Rad', 'angle',
     '`Rad` reads as `RAD`, a name in this file. Type 0.5 * RAD for the '
     'name, or 0.5 radian for the unit.'),
    ('0 m', 'length',
     '`m` is a name in this file. 0 * m and 0 meter are not more than 0. '
     'Type a length more than 0.'),
    # #4459 LOW: a unary minus is echoed.
    ('-3 m', 'length',
     '`m` is a name in this file. -3 * m and -3 meter are not more than 0. '
     'Type a length more than 0.'),
    ('- 3 m', 'length',
     '`m` is a name in this file. -3 * m and -3 meter are not more than 0. '
     'Type a length more than 0.'),
    ('-2 rad', 'angle',
     '`rad` is a name in this file. -2 * rad is -0.2\u00b0, and -2 radian '
     'is -114.592\u00b0, not between 0\u00b0 and 180\u00b0. Type an angle '
     'between 0\u00b0 and 180\u00b0.'),
    # Live offers are unchanged.
    ('3 m', 'length',
     '`m` is a name in this file. Type 3 * m for the name, or 3 meter for '
     'the unit.'),
    ('5 deg', 'angle',
     '`deg` is a name in this file. Type 5 * deg for the name, or 5 \u00b0 '
     'for the unit.'),
    ('45 deg', 'angle',
     '`deg` is a name in this file, but 45 * deg is 450\u00b0, not between '
     '0\u00b0 and 180\u00b0. Type 45 \u00b0 for the unit.'),
    # A binary minus is not a sign.
    ('5 - 2 m', 'length',
     '`m` is a name in this file. Type 2 * m for the name, or 2 meter for '
     'the unit.'),
    # UXC HIGH-1: an even run of minuses is plus, matching the writer
    # (``--5 m`` writes ``- - 5 * meter`` and commits +5). Offers stay live.
    ('--5 m', 'length',
     '`m` is a name in this file. Type 5 * m for the name, or 5 meter for '
     'the unit.'),
    ('- -5 m', 'length',
     '`m` is a name in this file. Type 5 * m for the name, or 5 meter for '
     'the unit.'),
    ('---5 m', 'length',
     '`m` is a name in this file. -5 * m and -5 meter are not more than 0. '
     'Type a length more than 0.'),
    # A minus after an operator is still unary.
    ('2 * -5 m', 'length',
     '`m` is a name in this file. -5 * m and -5 meter are not more than 0. '
     'Type a length more than 0.'),
    # 0° both-dead, including the DEG fold (deg = 10 * degree).
    ('0 deg', 'angle',
     '`deg` is a name in this file. 0 * deg and 0 \u00b0 are 0\u00b0, not '
     'between 0\u00b0 and 180\u00b0. Type an angle between 0\u00b0 and '
     '180\u00b0.'),
    ('0 Deg', 'angle',
     '`Deg` reads as `deg`, a name in this file. 0 * deg and 0 \u00b0 are '
     '0\u00b0, not between 0\u00b0 and 180\u00b0. Type an angle between '
     '0\u00b0 and 180\u00b0.'),
    ('0 DEG', 'angle',
     '`DEG` reads as `deg`, a name in this file. 0 * deg and 0 \u00b0 are '
     '0\u00b0, not between 0\u00b0 and 180\u00b0. Type an angle between '
     '0\u00b0 and 180\u00b0.'),
]


@pytest.mark.parametrize('text, kind, expected', CASES,
                         ids=[f'{c[0]}|{c[1]}' for c in CASES])
def test_clash_reason(text, kind, expected):
    assert _reason(text, kind) == expected


DEG1_CASES = [
    ('180 deg', 'angle',
     '`deg` is a name in this file. 180 * deg and 180 \u00b0 are 180\u00b0, '
     'not between 0\u00b0 and 180\u00b0. Type an angle between 0\u00b0 and '
     '180\u00b0.'),
    ('180 Deg', 'angle',
     '`Deg` reads as `deg`, a name in this file. 180 * deg and 180 \u00b0 '
     'are 180\u00b0, not between 0\u00b0 and 180\u00b0. Type an angle '
     'between 0\u00b0 and 180\u00b0.'),
    ('180 DEG', 'angle',
     '`DEG` reads as `deg`, a name in this file. 180 * deg and 180 \u00b0 '
     'are 180\u00b0, not between 0\u00b0 and 180\u00b0. Type an angle '
     'between 0\u00b0 and 180\u00b0.'),
]


@pytest.mark.parametrize('text, kind, expected', DEG1_CASES,
                         ids=[f'{c[0]}|{c[1]}' for c in DEG1_CASES])
def test_clash_reason_deg1(text, kind, expected):
    assert _reason(text, kind, SOURCE_DEG1) == expected


def test_double_minus_without_name_clash_writes_plus_five_metres():
    result = parse_dimension_value(
        '--5 m', kind='length', file_unit='mm', angle_unit='degree',
        constants=())
    assert result.written == '- - 5 * meter'
    assert result.reason == ''
    assert result.quantity.to('meter').magnitude == pytest.approx(5.0)


def test_double_minus_times_name_commits_plus():
    result = _parse('--5 * m', 'length')
    assert result.written == '- - 5 * m'
    assert result.reason == ''
    assert result.quantity.to('meter').magnitude == pytest.approx(0.025)


GRID_NUMBERS = ('---5', '--5', '-5', '0', '0.5', '5', '75', '500')
GRID_TOKENS = ('m', 'M', 'rad', 'Rad', 'deg')


def _assert_type_offers_commit(reason, kind, constants):
    checked = 0
    for piece in _type_offers(reason):
        again = parse_dimension_value(
            piece.replace('\u00b0', 'degree'), kind=kind,
            file_unit='mm', angle_unit='degree', constants=constants,
            imported=('mm', 'degree'))
        assert again.written and not again.reason, (
            piece, again.reason)
        checked += 1
    return checked


@pytest.mark.parametrize('kind', ('length', 'angle'))
def test_no_offer_left_is_refused(kind):
    """Every ``Type ...`` offer left in a clash reason is accepted by Enter."""
    constants = module_constants(SOURCE)
    checked = 0
    for number in GRID_NUMBERS:
        for token in GRID_TOKENS:
            reason = _reason(f'{number} {token}', kind)
            checked += _assert_type_offers_commit(reason, kind, constants)
    assert checked


@pytest.mark.parametrize('text, kind, expected', CASES + DEG1_CASES,
                         ids=[f'{c[0]}|{c[1]}' for c in CASES + DEG1_CASES])
def test_pinned_type_offers_commit(text, kind, expected):
    source = SOURCE_DEG1 if (text, kind, expected) in DEG1_CASES else SOURCE
    constants = module_constants(source)
    reason = _reason(text, kind, source)
    assert reason == expected
    _assert_type_offers_commit(reason, kind, constants)
