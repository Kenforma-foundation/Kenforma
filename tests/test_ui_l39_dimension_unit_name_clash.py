"""#4427 follow-ups: a unit word after a number that is also a file name.

* ``75 MM`` / ``75 Mm`` still read as millimetre (Lead's ruling), but the
  status line now says so: ``Read MM as mm.`` A caps-lock slip is named,
  not hidden.
* The fold no longer beats a same-lettered module name. With ``M = 2 * mm``
  in the file, ``75 M`` used to write ``75 * meter`` and ignore ``M``. It now
  refuses and names both readings.
* A unit name that the file rebinds (``um = 13 * mm``) used to evaluate as
  75 x the constant (0.975 m) for ``75 um`` / ``75 µm`` / ``75 MICRON``.
  It now refuses and names the clash; the source is not written.

Offscreen and Qt-free; no display mark.
"""
from __future__ import annotations

import pytest

from kenforma.sketch import Sketch, SketchPlane
from kenforma.ui.sketch_constraint import OverlayLine
from kenforma.ui.sketch_dimension_infer import HoverChoice
from kenforma.ui.sketch_dimension_value import (
    MSG_FOLD_NOTE, MSG_NAME_CLASH, MSG_UNIT_SHADOWED, module_constants,
    parse_dimension_value,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_smart_dimension import (
    SmartDimensionSession, dimension_status_text,
)
from kenforma.units import UnitSystem, mm
from tests.test_ui_l39_sketch_um_dimension import _length_lines, _live_length

MICRO = '\u00b5m'
HEAD = 'from kenforma.units import mm, degree\n'
BODY = '''\
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(50.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''


def _source(consts=''):
    return HEAD + consts + BODY


def _parse(text, consts='', kind='length'):
    return parse_dimension_value(
        text, kind=kind, file_unit='mm', angle_unit='degree',
        imported=('mm', 'degree'),
        constants=module_constants(_source(consts)))


def _session(consts=''):
    sk = Sketch(SketchPlane.XY, UnitSystem('mm', 'degree'), name='plate')
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(50.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L1')
    sk.constrain(sk.fixed_point(a), sk.horizontal(line))
    session = SmartDimensionSession(_source(consts), place_on_standard('xy'),
                                    sk)
    session.start([OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.05, 0.0))])
    session.press(HoverChoice(), (0.025, 0.01))
    assert session.state == 'value', session.notice
    return session


# --- 1. the case-fold is named --------------------------------------------

@pytest.mark.parametrize('text, token, unit, written, metres', [
    ('75 MM', 'MM', 'mm', '75 * mm', 75e-3),
    ('75 Mm', 'Mm', 'mm', '75 * mm', 75e-3),
    ('75 M', 'M', 'm', '75 * meter', 75.0),
    ('75 MICRON', 'MICRON', 'micron', '75 * um', 75e-6),
    ('2 IN', 'IN', 'in', '2 * inch', 0.0508),
])
def test_a_folded_unit_is_named_in_a_note(text, token, unit, written, metres):
    parsed = _parse(text)
    assert parsed.reason == ''
    assert parsed.written == written
    assert parsed.quantity.to('meter').magnitude == pytest.approx(metres)
    assert parsed.note == MSG_FOLD_NOTE.format(token=token, unit=unit)
    assert parsed.note == f'Read {token} as {unit}.'


@pytest.mark.parametrize('text', ['75 mm', '75 micron', f'75 {MICRO}',
                                  '75', '2 in', '1 mm + 250 um'])
def test_an_exact_spelling_has_no_note(text):
    parsed = _parse(text)
    assert parsed.reason == ''
    assert parsed.note == ''


def test_the_note_reaches_the_status_line_and_the_commit_is_75_mm():
    session = _session()
    session.set_value('75 MM')
    assert session.field_warning == ''
    assert dimension_status_text(session) == 'Read MM as mm.'
    edit = session.commit()
    assert _length_lines(edit.text) == ['sk.constrain(sk.length(L1) == 75 * mm)']
    assert _live_length(edit.text).value.to('meter').magnitude == \
        pytest.approx(75e-3)


def test_the_note_clears_when_the_text_is_exact():
    session = _session()
    session.set_value('75 MM')
    session.set_value('75 mm')
    assert dimension_status_text(session) != 'Read MM as mm.'


# --- 2. the fold does not beat a same-lettered name -----------------------

@pytest.mark.parametrize('consts, text, token, unit', [
    ('M = 2 * mm\n', '75 M', 'M', 'm'),
    ('Mm = 9 * mm\n', '75 Mm', 'Mm', 'mm'),
    ('UM = 8 * mm\n', '75 UM', 'UM', MICRO),
    ('Micron = 7 * mm\n', '75 Micron', 'Micron', MICRO),
    ('IN = 5 * mm\n', '2 IN', 'IN', 'in'),
])
def test_a_unit_word_that_is_a_file_name_refuses(consts, text, token, unit):
    parsed = _parse(text, consts)
    number = text.split()[0]
    assert parsed.written == ''
    assert parsed.reason == MSG_NAME_CLASH.format(
        token=token, number=number, unit=unit)
    assert parsed.reason == (
        f'`{token}` is a name in this file. Type {number} * {token} for the '
        f'name, or {number} {unit} for the unit.')


@pytest.mark.parametrize('consts, text, mm_value', [
    ('M = 2 * mm\n', '75 * M', 150.0),
    ('M = 2 * mm\n', 'M', 2.0),
    ('Mm = 9 * mm\n', 'Mm / 3', 3.0),
])
def test_the_name_itself_still_types(consts, text, mm_value):
    parsed = _parse(text, consts)
    assert parsed.reason == ''
    assert parsed.quantity.to('mm').magnitude == pytest.approx(mm_value)


def test_the_unit_spelling_still_types_next_to_a_same_lettered_name():
    parsed = _parse('75 m', 'M = 2 * mm\n')
    assert parsed.reason == ''
    assert parsed.written == '75 * meter'


def test_a_clash_refuses_in_the_session_and_leaves_the_source():
    session = _session('M = 2 * mm\n')
    before = session._source
    session.set_value('75 M')
    want = MSG_NAME_CLASH.format(token='M', number='75', unit='m')
    assert session.field_warning == want
    assert dimension_status_text(session) == want
    refusal = session.commit()
    assert getattr(refusal, 'message', None) == want or str(refusal) == want
    assert session._source == before


# --- 3. a unit name the file rebinds is not written ----------------------

@pytest.mark.parametrize('consts, text, name, token', [
    ('um = 13 * mm\n', '75 um', 'um', 'um'),
    ('um = 13 * mm\n', f'75 {MICRO}', 'um', MICRO),
    ('um = 13 * mm\n', '75 MICRON', 'um', 'MICRON'),
    ('um = 13 * mm\n', '75 micron', 'um', 'micron'),
    ('ft = 19 * mm\n', "75 '", 'ft', "'"),
    ('ft = 19 * mm\n', '75 FOOT', 'ft', 'FOOT'),
    ('cm = 3 * mm\n', '75 CM', 'cm', 'CM'),
])
def test_a_shadowed_unit_name_refuses(consts, text, name, token):
    parsed = _parse(text, consts)
    assert parsed.written == ''
    assert parsed.quantity is None
    want = MSG_UNIT_SHADOWED.format(name=name, number='75', token=token)
    assert parsed.reason == want
    assert parsed.reason == (f'`{name}` is a name in this file, so 75 {token} '
                             f'would use it. Rename `{name}` to type {token}.')


def test_main_wrote_75_times_the_constant():
    # The trap this closes: the written ``75 * um`` builds as 75 x 13 mm.
    text = _source('um = 13 * mm\n').replace(
        "    return sk\n",
        "    sk.constrain(sk.length(L1) == 75 * um)\n    return sk\n")
    assert _live_length(text).value.to('meter').magnitude == \
        pytest.approx(0.975)


def test_a_shadowed_unit_refuses_in_the_session():
    session = _session('um = 13 * mm\n')
    before = session._source
    session.set_value(f'75 {MICRO}')
    assert session.field_warning.startswith('`um` is a name in this file')
    session.commit()
    assert session._source == before
    assert '== 75 * um' not in session._source


def test_other_units_are_unaffected_by_a_shadowed_one():
    parsed = _parse('75 mm + 2 in', 'um = 13 * mm\n')
    assert parsed.reason == ''
    assert parsed.quantity.to('mm').magnitude == pytest.approx(125.8)


@pytest.mark.parametrize('consts, text, kind, unit', [
    ('m = 5 * mm\n', '75 m', 'length', 'meter'),
    # l39_444: an angle-valued rad keeps the name offer live (5 * mm made
    # ``1 * rad`` a length, so that offer is now dropped as dead).
    ('rad = 5 * degree\n', '1 rad', 'angle', 'radian'),
])
def test_the_clash_advice_names_a_spelling_that_types(consts, text, kind, unit):
    """r1045_ HIGH: the offered unit spelling must not be the clashing name."""
    parsed = _parse(text, consts, kind=kind)
    number = text.split()[0]
    assert parsed.reason == (
        f'`{text.split()[1]}` is a name in this file. Type {number} * '
        f'{text.split()[1]} for the name, or {number} {unit} for the unit.')
    advice = _parse(f'{number} {unit}', consts, kind=kind)
    assert advice.reason == ''
    assert advice.written == f'{number} * {unit}'
