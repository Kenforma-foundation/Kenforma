"""l39_442 (#4452 FU-1/FU-2/FU-3): Smart Dimension case-fold copy.

FU-1/FU-3: an exact unit spelling after a number (``75 m``, ``2 in``,
``75 um``, ``75 meter``) beside a file name that matches it only up to ASCII
case (``M``, ``IN``, ``UM``, ``Meter``) still commits as the unit, but now
says so in a non-blocking note that names the other path.

FU-2: a case-folded unit word that matches a file name refuses with a
sentence that names the typed word and the file name it reads as.
"""
from __future__ import annotations

import pytest

from kenforma.ui.sketch_dimension_value import (
    MSG_FOLD_NOTE, MSG_NAME_CLASH, MSG_NAME_CLASH_FOLD, MSG_UNIT_NOT_NAME,
)
from kenforma.ui.sketch_smart_dimension import dimension_status_text
from tests.test_ui_l39_dimension_unit_name_clash import _parse
from tests.test_ui_l39_dimension_unit_name_clash import _session as _clash_session

TWINS = [
    # typed, constant line, file name, metres the unit means
    ('75 m', 'M = 3 * mm\n', 'M', 75.0),
    ('75 meter', 'Meter = 3 * mm\n', 'Meter', 75.0),
    ('2 in', 'IN = 3 * mm\n', 'IN', 2 * 0.0254),
    ('75 um', 'UM = 3 * mm\n', 'UM', 75e-6),
    ('75 mm', 'MM = 3 * mm\n', 'MM', 75e-3),
    ('2 inch', 'Inch = 3 * mm\n', 'Inch', 2 * 0.0254),
]


@pytest.mark.parametrize('text, consts, name, unit_m', TWINS)
def test_an_exact_unit_beside_a_same_letters_name_says_so(
        text, consts, name, unit_m):
    parsed = _parse(text, consts)
    number, token = text.split()
    assert parsed.reason == ''
    assert parsed.quantity.to('meter').magnitude == pytest.approx(unit_m)
    assert parsed.note == MSG_UNIT_NOT_NAME.format(
        number=number, token=token, name=name)
    assert parsed.note == (
        f'Read {number} {token} as the unit, not `{name}`. '
        f'Type {number} * {name} for the name.')


@pytest.mark.parametrize('text, consts, name, unit_m', TWINS)
def test_the_offered_name_path_reads_the_name(text, consts, name, unit_m):
    number = text.split()[0]
    by_name = _parse(f'{number} * {name}', consts)
    assert by_name.reason == ''
    assert by_name.note == ''
    assert by_name.quantity.to('meter').magnitude == pytest.approx(
        float(number) * 3e-3)


@pytest.mark.parametrize('text', ['75 m', '2 in', '75 um', '75 mm'])
def test_no_same_letters_name_no_note(text):
    parsed = _parse(text, 'W = 5 * mm\n')
    assert parsed.reason == ''
    assert parsed.note == ''


def test_an_exact_same_name_still_refuses_with_the_plain_clash():
    """The exact-spelling clash (``75 m`` beside ``m``) is unchanged."""
    parsed = _parse('75 m', 'm = 3 * mm\n')
    assert parsed.written == ''
    assert parsed.reason == MSG_NAME_CLASH.format(
        token='m', number='75', unit='meter')


def test_a_fold_names_the_typed_word_and_the_file_name():
    parsed = _parse('75 M', 'm = 11 * mm\n')
    assert parsed.written == ''
    assert parsed.reason == MSG_NAME_CLASH_FOLD.format(
        typed='M', name='m', number='75', unit='meter')
    assert parsed.reason == (
        '`M` reads as `m`, a name in this file. Type 75 * m for the name, '
        'or 75 meter for the unit.')


def test_a_fold_without_a_name_keeps_the_fold_note():
    parsed = _parse('75 M', 'W = 5 * mm\n')
    assert parsed.note == MSG_FOLD_NOTE.format(token='M', unit='m')


def test_the_session_shows_the_twin_note_and_commits_the_unit():
    session = _clash_session('M = 3 * mm\n')
    parsed = session.set_value('75 m')
    assert parsed.reason == ''
    assert session.field_warning == ''
    want = 'Read 75 m as the unit, not `M`. Type 75 * M for the name.'
    assert session.hint == want
    assert dimension_status_text(session) == want
    assert 'meter' in parsed.written


def test_the_first_note_wins():
    """A fold note already up is not replaced by a later twin note."""
    parsed = _parse('75 Mm + 2 in', 'IN = 3 * mm\n')
    assert parsed.reason == ''
    assert parsed.note == MSG_FOLD_NOTE.format(token='Mm', unit='mm')
    assert parsed.quantity.to('meter').magnitude == pytest.approx(
        0.075 + 2 * 0.0254)
