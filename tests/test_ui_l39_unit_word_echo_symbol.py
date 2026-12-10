"""
tests/test_ui_l39_unit_word_echo_symbol.py
=========================================
#4373 UXC r876_ D1 LOW (re-noted on #4376): a converted-unit offer
or refusal prefix echoes millimetre / centimetre / metre / foot words
as their symbol, the same way micrometre words already echo as ``µm``.

Qt-free; no display marker, no widget grabs.

=====  ===========================================  =====================
id     mutant                                       killed by
=====  ===========================================  =====================
M1     ``_typed_echo`` back to the µm-only body     test_length_word_*
M2     typed symbols canonicalised (``M`` → ``m``)  test_typed_symbol_*
M3     inch words canonicalised to ``in``           test_inch_and_angle_*
M4     original spacing dropped (a space added)     test_echo_keeps_spacing
M5     ``um`` maps to ``um`` not ``µm``             test_micrometre_*
=====  ===========================================  =====================
"""

from __future__ import annotations

import pytest

from kenforma.ui._numeric_text import (
    CONVERTED_PREFIX,
    OTHER_UNIT_HINT,
    _UNIT_KIND,
    other_unit_hint,
    unit_suffix_hint,
)

# Spelled-out millimetre / centimetre / metre / foot tokens in
# ``_UNIT_KIND`` (not the symbols themselves).
_LENGTH_WORDS = sorted(
    (token, kind)
    for token, kind in _UNIT_KIND.items()
    if kind in ('mm', 'cm', 'm', 'ft') and token not in ('mm', 'cm', 'm', 'ft')
)
_SYMBOL = {'mm': 'mm', 'cm': 'cm', 'm': 'm', 'ft': 'ft'}
# Another length unit so the offer / prefix path runs (own-unit words
# take the drop-unit hint instead).
_OTHER_UNIT = {'mm': 'inch', 'cm': 'mm', 'm': 'mm', 'ft': 'mm'}
_OFFER = {
    'mm': ('inches', 'about 0.1969'),
    'cm': ('mm', '50'),
    'm': ('mm', '5000'),
    'ft': ('mm', '1524'),
}
_REFUSED = {
    'mm': 'about -0.1969 in',
    'cm': '-50 mm',
    'm': '-5000 mm',
    'ft': '-1524 mm',
}


def test_every_length_word_family_is_pinned():
    assert {kind for _token, kind in _LENGTH_WORDS} == {'mm', 'cm', 'm', 'ft'}
    assert _LENGTH_WORDS


@pytest.mark.parametrize('token,kind', _LENGTH_WORDS)
def test_length_word_echoes_as_symbol_in_other_unit_hint(token, kind):
    hint = other_unit_hint(f'5 {token}', 'Depth', _OTHER_UNIT[kind])
    unit_word, value = _OFFER[kind]
    assert hint == OTHER_UNIT_HINT.format(
        field='Depth', unit=unit_word, value=value,
        text=f'5 {_SYMBOL[kind]}',
    )


@pytest.mark.parametrize('token,kind', _LENGTH_WORDS)
def test_length_word_echoes_as_symbol_in_converted_prefix(token, kind):
    hint = other_unit_hint(
        f'-5 {token}', 'Depth', _OTHER_UNIT[kind],
        refusal=lambda _: 'no.',
    )
    assert hint == CONVERTED_PREFIX.format(
        text=f'-5 {_SYMBOL[kind]}',
        value=_REFUSED[kind],
    ) + 'no.'


@pytest.mark.parametrize('typed,unit_word,value', [
    ('5 M', 'inches', 'about 196.8504'),
    ('2 FT', 'inches', '24'),
    ('5 mm', 'inches', 'about 0.1969'),
])
def test_typed_symbols_echo_as_typed(typed, unit_word, value):
    hint = other_unit_hint(typed, 'Depth', 'inch')
    assert hint == OTHER_UNIT_HINT.format(
        field='Depth', unit=unit_word, value=value, text=typed,
    )


@pytest.mark.parametrize('typed,field,unit,unit_word,value', [
    ('1 inch', 'Depth', 'mm', 'mm', '25.4'),
    ('2 inches', 'Depth', 'mm', 'mm', '50.8'),
    ('90 degrees', 'Angle', 'rad', 'radians', 'about 1.5708'),
])
def test_inch_and_angle_words_echo_as_typed(
        typed, field, unit, unit_word, value):
    hint = other_unit_hint(typed, field, unit)
    assert hint == OTHER_UNIT_HINT.format(
        field=field, unit=unit_word, value=value, text=typed,
    )


@pytest.mark.parametrize('typed', [
    '5 um',
    '5 \u03bcm',
    '5 micron',
    '5 microns',
    '5 micrometre',
])
def test_micrometre_spellings_echo_as_um(typed):
    hint = other_unit_hint(typed, 'Depth', 'mm')
    assert hint == OTHER_UNIT_HINT.format(
        field='Depth', unit='mm', value='0.005', text='5 µm',
    )


def test_drop_unit_hint_keeps_the_typed_word():
    hint = unit_suffix_hint('25 millimetres', 'mm')
    assert hint == (
        'Enter a number (mm) without the unit. '
        'Type 25, not 25 millimetres.')


def test_echo_keeps_original_spacing():
    hint = other_unit_hint('25millimetres', 'Depth', 'inch')
    assert hint == OTHER_UNIT_HINT.format(
        field='Depth', unit='inches', value='about 0.9843', text='25mm',
    )
    assert '25 mm' not in hint
