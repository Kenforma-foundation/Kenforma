"""#4447 UXC LOWs: the fold name check ignored case, and a fold note could
replace a hint that was already up.

* With ``m = 11 * mm`` in the file, ``75 M`` folded to 75 m with only
  ``Read M as m.`` and never read ``m``. The same held for ``75 MICRON``
  beside ``micron``, ``2 In`` beside ``IN`` and ``75 MM`` beside ``Mm``.
  A name that matches the folded word up to ASCII case now refuses, the
  same way an exact-case name does (#4447), and names both paths. Both
  offered texts parse to what they say.
* A fold note is a status hint only when nothing else is set: editing a
  ``WIDTH`` dimension keeps ``Replaces WIDTH here only`` when the new
  value is ``3 IN``.

Offscreen; no display mark.
"""
from __future__ import annotations

import pytest

from kenforma.ui.sketch_dimension_value import (
    MSG_FOLD_NOTE, MSG_NAME_CLASH_FOLD, MSG_UNIT_NOT_NAME)
from kenforma.ui.sketch_smart_dimension import dimension_status_text
from tests.test_ui_l39_dimension_unit_name_clash import _parse
from tests.test_ui_l39_dimension_unit_name_clash import _session as _clash_session
from tests.test_ui_sketch_smart_dimension import SRC
from tests.test_ui_sketch_smart_dimension import _session as _edit_session

MICRO = '\u00b5m'

CASES = [
    # typed, constant line, file name, unit shown, name metres, unit metres
    ('75 M', 'm = 11 * mm\n', 'm', 'meter', 75 * 11e-3, 75.0),
    ('75 MICRON', 'micron = 3 * mm\n', 'micron', MICRO, 75 * 3e-3, 75e-6),
    ('2 In', 'IN = 3 * mm\n', 'IN', 'in', 2 * 3e-3, 2 * 0.0254),
    ('75 MM', 'Mm = 3 * mm\n', 'Mm', 'mm', 75 * 3e-3, 75e-3),
    ('75 Micron', 'MICRON = 3 * mm\n', 'MICRON', MICRO, 75 * 3e-3, 75e-6),
]


@pytest.mark.parametrize('text, consts, name, unit, name_m, unit_m', CASES)
def test_a_same_letters_name_refuses_the_fold(text, consts, name, unit,
                                              name_m, unit_m):
    parsed = _parse(text, consts)
    number = text.split()[0]
    assert parsed.written == ''
    assert parsed.note == ''
    typed = text.split()[1]
    # l39_442 (#4452 FU-2), an intended flip: the refusal names the typed
    # word and the file name it reads as.
    assert parsed.reason == MSG_NAME_CLASH_FOLD.format(
        typed=typed, name=name, number=number, unit=unit)
    assert parsed.reason == (
        f'`{typed}` reads as `{name}`, a name in this file. Type {number} '
        f'* {name} for the name, or {number} {unit} for the unit.')


@pytest.mark.parametrize('text, consts, name, unit, name_m, unit_m', CASES)
def test_both_offered_paths_mean_what_they_say(text, consts, name, unit,
                                               name_m, unit_m):
    number = text.split()[0]
    by_name = _parse(f'{number} * {name}', consts)
    assert by_name.reason == ''
    assert by_name.quantity.to('meter').magnitude == pytest.approx(name_m)
    by_unit = _parse(f'{number} {unit}', consts)
    assert by_unit.reason == ''
    # l39_442 (#4452 FU-1/FU-3), an intended flip: an exact unit spelling
    # beside a same-letters name commits as the unit and says so.
    want = MSG_UNIT_NOT_NAME.format(number=number, token=unit, name=name) if (
        unit.lower() == name.lower()) else ''
    assert by_unit.note == want
    assert by_unit.quantity.to('meter').magnitude == pytest.approx(unit_m)


@pytest.mark.parametrize('text, token, unit', [
    ('75 M', 'M', 'm'), ('75 MICRON', 'MICRON', 'micron'),
    ('2 In', 'In', 'in'), ('75 MM', 'MM', 'mm')])
def test_without_a_same_letters_name_the_fold_still_reads(text, token, unit):
    parsed = _parse(text, 'W = 5 * mm\n')
    assert parsed.reason == ''
    assert parsed.note == MSG_FOLD_NOTE.format(token=token, unit=unit)


def test_a_bare_name_still_types():
    parsed = _parse('M', 'm = 11 * mm\nM = 2 * mm\n')
    assert parsed.reason == ''
    assert parsed.quantity.to('meter').magnitude == pytest.approx(2e-3)


def test_two_same_letters_names_pick_a_stable_one():
    parsed = _parse('75 MM', 'mM = 4 * mm\nMm = 3 * mm\n')
    assert parsed.reason == MSG_NAME_CLASH_FOLD.format(
        typed='MM', name='Mm', number='75', unit='mm')


def test_the_session_refuses_and_the_status_line_says_why():
    session = _clash_session('m = 11 * mm\n')
    session.set_value('75 M')
    want = ('`M` reads as `m`, a name in this file. Type 75 * m for the '
            'name, or 75 meter for the unit.')
    assert session.field_warning == want
    assert dimension_status_text(session) == want


# --- the fold note does not replace a hint that is already up -------------

def _width_session():
    source = SRC.replace(
        '    return sk',
        '    sk.constrain(sk.length(L1) == WIDTH)\n    return sk')
    session = _edit_session(source)
    assert session.begin_edit(0) == 'WIDTH'
    return session


def test_the_replaces_hint_wins_over_a_fold_note():
    session = _width_session()
    parsed = session.set_value('3 IN')
    assert parsed.reason == ''
    assert parsed.note == 'Read IN as in.'
    assert session.hint == 'Replaces WIDTH here only'
    assert dimension_status_text(session) == 'Replaces WIDTH here only'


def test_an_exact_value_keeps_the_same_hint():
    session = _width_session()
    parsed = session.set_value('3 in')
    assert parsed.note == ''
    assert session.hint == 'Replaces WIDTH here only'
