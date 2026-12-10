"""#4423 UXC MED follow-up: the Smart Dimension box reads micrometre glyphs.

``75 um`` parsed, but ``75 µm`` (MICRO SIGN U+00B5), ``75 μm`` (GREEK
SMALL LETTER MU U+03BC) and ``75 micron`` got the generic 'Not a number
or a known name'. They now write ``75 * um`` like the ASCII suffix, as
the dialogs' _numeric_text already reads them. A number plus a word that
is not a unit now says to type the file unit instead of that word.

Round 1: MSG_UNIT is ``Type {number} {unit}, not {number} {token}.``;
the echoed token is capped at 40 with U+2026; ASCII unit words match
case-insensitively. Glyphs U+00B5 and U+03BC stay exact.

Round 2: fold ASCII case only when the unit token directly follows a
number, so a module constant such as ``M``, ``IN``, ``FT``, ``Deg`` or
``micron`` stays a name. ``examples/spur_gear.kenforma`` has
``M = 2 * mm``; typing ``M``, ``10 * M``, or ``M / 2`` must evaluate
(2, 20, 1 mm), not refuse. ``75 M`` is 75 metre; ``75 Mm`` / ``75 MM``
are 75 millimetre. Neither is mega.

=====  ===========================================  =====================
id     mutant                                       killed by
=====  ===========================================  =====================
R1     MSG_UNIT back to backticks / 'known unit'    test_an_unknown_unit_*
R2     token echo not capped / ASCII '...'          test_a_long_unknown_*
R3     ASCII units stay case-sensitive              test_mixed_case_unit_after_a_number_folds
R4     ``_canon_for`` always folds (no ``fold=``)   test_*fold_const*
R5     ``_TOKEN_ECHO_MAX = 41``                     test_forty_one_character_unknown_token_must_be_cut
=====  ===========================================  =====================
"""
from __future__ import annotations

import pytest

from kenforma.sketch import Sketch, SketchPlane
from kenforma.ui.sketch_constraint import OverlayLine
from kenforma.ui.sketch_dimension_infer import HoverChoice
from kenforma.ui.sketch_dimension_value import (
    MSG_NAME_CLASH, MSG_NAME_CLASH_FOLD, MSG_NUMBER, MSG_UNIT, ModuleConstant, module_constants,
    parse_dimension_value, units_to_import,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_smart_dimension import SmartDimensionSession
from kenforma.units import UnitSystem, mm
from tests.test_ui_l39_sketch_um_dimension import (
    _length_lines, _live_length, _open_session,
)

MICRO = '\u00b5m'
GREEK = '\u03bcm'
SPELLINGS = [MICRO, GREEK, 'micron', 'microns', 'micrometer',
             'micrometers', 'micrometre', 'micrometres', 'um']
MSG_NM_UM = 'Type 75 µm, not 75 nm.'
MSG_NM_MM = 'Type 75 mm, not 75 nm.'
MM_SOURCE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(50.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''


def _parse(text, file_unit='um', imported=('um',), constants=()):
    return parse_dimension_value(text, kind='length', file_unit=file_unit,
                                 angle_unit='degree', imported=imported,
                                 constants=constants)


def _open_mm_session():
    sk = Sketch(SketchPlane.XY, UnitSystem('mm', 'degree'), name='plate')
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(50.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L1')
    sk.constrain(sk.fixed_point(a), sk.horizontal(line))
    session = SmartDimensionSession(
        MM_SOURCE, place_on_standard('xy'), sk)
    overlay = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.05, 0.0))
    session.start([overlay])
    session.press(HoverChoice(), (0.025, 0.01))
    assert session.state == 'value', session.notice
    return session


@pytest.mark.parametrize('word', SPELLINGS)
@pytest.mark.parametrize('gap', ['', ' '])
def test_every_micrometre_spelling_writes_um(word, gap):
    parsed = _parse(f'75{gap}{word}')
    assert parsed.reason == ''
    assert parsed.written == '75 * um'
    assert parsed.quantity.to('meter').magnitude == pytest.approx(75e-6)


@pytest.mark.parametrize('word', [MICRO, GREEK, 'micron'])
def test_a_micrometre_glyph_in_a_mm_file_imports_um(word):
    parsed = _parse(f'75 {word}', file_unit='mm', imported=('mm',))
    assert parsed.reason == ''
    assert parsed.written == '75 * um'
    assert units_to_import(parsed.written, ('mm',)) == ('um',)


def test_a_glyph_mixes_with_other_terms():
    parsed = _parse(f'1 mm + 250 {MICRO}', imported=('mm', 'um'))
    assert parsed.reason == ''
    assert parsed.written == '1 * mm + 250 * um'
    assert parsed.quantity.to('meter').magnitude == pytest.approx(1.25e-3)


@pytest.mark.parametrize('word', [MICRO, GREEK, 'micron'])
def test_a_typed_glyph_commits_end_to_end_in_a_um_file(word):
    session = _open_session()
    session.set_value(f'75 {word}')
    assert session.parsed.written == '75 * um'
    edit = session.commit()
    assert _length_lines(edit.text) == [
        'sk.constrain(sk.length(L1) == 75 * um)']
    assert 'from kenforma.units import um, degree' in edit.text
    live = _live_length(edit.text)
    assert live.value.to('meter').magnitude == pytest.approx(75e-6)


@pytest.mark.parametrize('word', [MICRO, GREEK, 'micron'])
def test_a_typed_glyph_commits_end_to_end_in_a_mm_file(word):
    session = _open_mm_session()
    session.set_value(f'75 {word}')
    assert session.parsed.written == '75 * um'
    edit = session.commit()
    assert _length_lines(edit.text) == [
        'sk.constrain(sk.length(L1) == 75 * um)']
    assert 'from kenforma.units import mm, degree, um' in edit.text
    live = _live_length(edit.text)
    assert live.value.to('meter').magnitude == pytest.approx(75e-6)


@pytest.mark.parametrize('word', ['nm', 'foo', '\u00b5'])
@pytest.mark.parametrize('gap', ['', ' '])
def test_an_unknown_unit_word_is_named_in_the_tooltip(word, gap):
    parsed = _parse(f'75{gap}{word}')
    assert parsed.written == ''
    assert parsed.reason == MSG_UNIT.format(
        number='75', unit=MICRO, token=word)
    assert parsed.reason == f'Type 75 {MICRO}, not 75 {word}.'
    assert '`' not in parsed.reason


def test_an_unknown_unit_in_a_mm_file_names_mm():
    parsed = _parse('75 nm', file_unit='mm', imported=('mm',))
    assert parsed.reason == MSG_NM_MM
    assert parsed.reason == MSG_UNIT.format(
        number='75', unit='mm', token='nm')


def test_the_unknown_unit_tooltip_reaches_the_box():
    session = _open_session()
    session.set_value('75 nm')
    assert session.parsed.reason == MSG_NM_UM
    assert session.field_warning == MSG_NM_UM


def test_the_unknown_unit_tooltip_in_a_mm_file_names_mm():
    session = _open_mm_session()
    session.set_value('75 nm')
    assert session.parsed.reason == MSG_NM_MM
    assert session.field_warning == MSG_NM_MM


def test_a_long_unknown_token_is_capped_at_forty_with_ellipsis():
    word = 'n' * 41
    parsed = _parse(f'75 {word}')
    echo = 'n' * 39 + '\u2026'
    assert parsed.reason == MSG_UNIT.format(
        number='75', unit=MICRO, token=echo)
    assert parsed.reason == f'Type 75 {MICRO}, not 75 {echo}.'
    assert '\u2026' in parsed.reason
    assert '...' not in parsed.reason
    assert word not in parsed.reason
    assert len(echo) == 40


def test_forty_one_character_unknown_token_must_be_cut():
    """Kill MAX=41: a 41-character unknown word is cut, not echoed whole."""
    word = 'q' * 41
    assert len(word) == 41
    parsed = _parse(f'75 {word}')
    echo = 'q' * 39 + '\u2026'
    assert parsed.written == ''
    assert word not in parsed.reason
    assert '\u2026' in parsed.reason
    assert '...' not in parsed.reason
    assert parsed.reason == f'Type 75 {MICRO}, not 75 {echo}.'
    assert len(echo) == 40
    assert len(parsed.reason) < len(f'Type 75 {MICRO}, not 75 {word}.')


def test_a_forty_character_unknown_token_is_echoed_whole():
    word = 'n' * 40
    parsed = _parse(f'75 {word}')
    assert parsed.reason == f'Type 75 {MICRO}, not 75 {word}.'
    assert '\u2026' not in parsed.reason


@pytest.mark.parametrize('text, written', [
    ('75 MICRON', '75 * um'),
    ('75 Micron', '75 * um'),
    ('75 UM', '75 * um'),
    ('75 MM', '75 * mm'),
    ('75 mm', '75 * mm'),
])
def test_ascii_unit_words_match_case_insensitively(text, written):
    parsed = _parse(text)
    assert parsed.reason == ''
    assert parsed.written == written
    if written.endswith('um'):
        assert parsed.quantity.to('meter').magnitude == pytest.approx(75e-6)


def test_ascii_unit_words_in_a_mm_file_match_case_insensitively():
    parsed = _parse('75 MICRON', file_unit='mm', imported=('mm',))
    assert parsed.reason == ''
    assert parsed.written == '75 * um'
    assert units_to_import(parsed.written, ('mm',)) == ('um',)
    parsed_mm = _parse('75 MM', file_unit='mm', imported=('mm',))
    assert parsed_mm.written == '75 * mm'


def test_mixed_case_unit_after_a_number_folds():
    """Kill drop-`.lower()`: mixed-case unit words after a number fold.

    One test, not a parametrize, so this pin dies on its own if ASCII
    case-fold is removed. ``75 MM`` is millimetre (75e-3 m), not mega.
    """
    parsed_mm = _parse('75 MM', file_unit='mm', imported=('mm',))
    assert parsed_mm.reason == ''
    assert parsed_mm.written == '75 * mm'
    assert parsed_mm.quantity.to('meter').magnitude == pytest.approx(75e-3)
    parsed_um = _parse('75 MICRON')
    assert parsed_um.reason == ''
    assert parsed_um.written == '75 * um'
    assert parsed_um.quantity.to('meter').magnitude == pytest.approx(75e-6)
    parsed_um2 = _parse('75 Um')
    assert parsed_um2.reason == ''
    assert parsed_um2.written == '75 * um'
    assert parsed_um2.quantity.to('meter').magnitude == pytest.approx(75e-6)


def test_micro_sign_and_greek_mu_stay_exact():
    assert _parse(f'75 {MICRO}').written == '75 * um'
    assert _parse(f'75 {GREEK}').written == '75 * um'
    capital_mu = '\u039cm'
    parsed = _parse(f'75 {capital_mu}')
    assert parsed.written == ''
    assert parsed.reason == MSG_UNIT.format(
        number='75', unit=MICRO, token=capital_mu)


@pytest.mark.parametrize('text', ['foo', '75 * foo', '75 mm mm', '7 5', ''])
def test_other_refusals_keep_the_generic_sentence(text):
    assert _parse(text).reason == MSG_NUMBER


def test_a_number_then_a_constant_name_keeps_the_generic_sentence():
    gap = ModuleConstant('gap', 'length', 2 * mm)
    assert _parse('75 gap', constants=(gap,)).reason == MSG_NUMBER


def test_the_ascii_and_mm_paths_are_unchanged():
    assert _parse('75 um').written == '75 * um'
    assert _parse('75', file_unit='mm', imported=('mm',)).written == '75 * mm'
    assert _parse('2 in', file_unit='mm', imported=('mm',)).written == (
        '2 * inch')


# Round 2: ASCII case-fold only after a number. Bare M / IN / FT / Deg /
# micron stay names. 75 M is metre; 75 Mm and 75 MM are millimetre.
FOLD_CONST_SOURCE = '''\
from kenforma.units import mm, inch, degree
M = 2 * mm
IN = 5 * inch
FT = 3 * mm
Deg = 45 * degree
micron = 7 * mm
'''
CAPITAL_MU = '\u039cm'


def _fold_consts():
    return module_constants(FOLD_CONST_SOURCE)


def _parse_fold(text, kind='length'):
    return parse_dimension_value(
        text, kind=kind, file_unit='mm', angle_unit='degree',
        imported=('mm', 'inch', 'degree'), constants=_fold_consts())


@pytest.mark.parametrize('text, kind, written, unit, value', [
    ('M', 'length', 'M', 'mm', 2.0),
    ('IN', 'length', 'IN', 'inch', 5.0),
    ('FT', 'length', 'FT', 'mm', 3.0),
    ('Deg', 'angle', 'Deg', 'degree', 45.0),
    ('micron', 'length', 'micron', 'mm', 7.0),
])
def test_fold_const_bare_module_constants_stay_names(
        text, kind, written, unit, value):
    parsed = _parse_fold(text, kind=kind)
    assert parsed.reason == ''
    assert parsed.written == written
    assert parsed.quantity.to(unit).magnitude == pytest.approx(value)


@pytest.mark.parametrize('text, written, mm_value', [
    ('10 * M', '10 * M', 20.0),
    ('M / 2', 'M / 2', 1.0),
])
def test_fold_const_m_in_an_expression_stays_a_name(text, written, mm_value):
    parsed = _parse_fold(text)
    assert parsed.reason == ''
    assert parsed.written == written
    assert parsed.quantity.to('mm').magnitude == pytest.approx(mm_value)


def test_fold_const_unit_word_after_a_number_folds_not_mega():
    """Case-fold only after a number. 75 Mm / 75 MM are mm.

    Neither spelling is mega (75e6 m). With the M constant (2 mm) in the
    file, ``75 M`` refuses rather than silently skip the constant.
    """
    # #4427 FU: ``M = 2 * mm`` is in this file, so ``75 M`` now refuses
    # and names both readings (test_ui_l39_dimension_unit_name_clash.py).
    parsed_m = _parse_fold('75 M')
    assert parsed_m.written == ''
    assert parsed_m.reason.startswith('`M` is a name in this file.')
    parsed_mm = _parse_fold('75 MM')
    assert parsed_mm.reason == ''
    assert parsed_mm.written == '75 * mm'
    assert parsed_mm.quantity.to('meter').magnitude == pytest.approx(75e-3)
    parsed_mixed = _parse_fold('75 Mm')
    assert parsed_mixed.reason == ''
    assert parsed_mixed.written == '75 * mm'
    assert parsed_mixed.quantity.to('meter').magnitude == pytest.approx(75e-3)


@pytest.mark.parametrize('text, written, meter_value', [
    ('75 Um', '75 * um', 75e-6),
])
def test_fold_const_unit_after_a_number_still_folds(text, written, meter_value):
    parsed = _parse_fold(text)
    assert parsed.reason == ''
    assert parsed.written == written
    assert parsed.quantity.to('meter').magnitude == pytest.approx(meter_value)


def test_fold_const_micron_beside_a_micron_name_refuses():
    """#4447 case-fold FU, an intended change: ``75 Micron`` beside the
    ``micron`` constant refuses and names both paths, not a silent fold."""
    parsed = _parse_fold('75 Micron')
    assert parsed.written == ''
    assert parsed.reason == MSG_NAME_CLASH_FOLD.format(
        typed='Micron', name='micron', number='75', unit=MICRO)


def test_fold_const_capital_greek_mu_is_still_refused():
    parsed = _parse_fold(f'75 {CAPITAL_MU}')
    assert parsed.written == ''
    assert parsed.reason == MSG_UNIT.format(
        number='75', unit='mm', token=CAPITAL_MU)
