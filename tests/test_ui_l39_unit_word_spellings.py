"""
tests/test_ui_l39_unit_word_spellings.py
========================================
#4369 UXC follow-ups on spelled-out unit words in
``kenforma.ui._numeric_text`` (``/workspace/reviews/uxc-4369-b5bac332.md``).

* UXC LOW 1: the SI spellings ``micrometre`` / ``micrometres`` are
  micrometres, like ``micrometer(s)``; they echo as the canonical ``µm``.
* UXC LOW 2: spelled-out names of the field's own unit drop the unit
  like the symbol does: ``25 millimeters`` / ``25 millimetres`` in a mm
  field, ``5 meters`` / ``5 metres`` in a m field. The same words in a
  field of another length unit get the converted offer, echoed as typed
  (the ``inches`` / ``degrees`` precedent).

Near-miss words still get the no-unit sentence (centimetre and foot
words moved to ``test_ui_l39_cm_ft_unit_words.py``, #4373 FU). Qt-free;
no display marker, no widget grabs.

=====  ===========================================  =====================
id     mutant                                       killed by
=====  ===========================================  =====================
M1     no micrometre / micrometres alias            test_micrometre_*
M2     no millimetre-family aliases                 test_own_mm_word_*
M3     no metre-family aliases                      test_own_m_word_*
M4     millimetre words mapped to m                 test_mm_word_offer_*
=====  ===========================================  =====================
"""

from __future__ import annotations

import pytest

from kenforma.ui import product_component_linear_pattern as linear
from kenforma.ui import product_inside_mate as inside
from kenforma.ui import product_path_mate as path
from kenforma.ui import product_sketch_pattern as sketch

SITES = {
    'linear_spacing': (lambda t, u='mm': linear.parse_spacing(t, unit=u),
                       'Spacing', ''),
    'inside_clearance': (lambda t, u='mm': inside.parse_clearance(t, unit=u),
                         'Clearance', ''),
    'sketch_spacing': (lambda t, u='mm': sketch.parse_spacing(t, u),
                       'Spacing', ''),
    'path_point': (lambda t, u='mm': path.parse_mm(t, 'Point X'),
                   'Point X', 'Point X: '),
}
UNIT_SITES = ('linear_spacing', 'inside_clearance', 'sketch_spacing')

MM_WORDS = ('millimeter', 'millimeters', 'millimetre', 'millimetres',
            'Millimetres', 'MILLIMETERS')
M_WORDS = ('meter', 'meters', 'metre', 'metres', 'Metres')


@pytest.mark.parametrize('site', sorted(SITES))
@pytest.mark.parametrize('word', ('micrometre', 'micrometres', 'Micrometres'))
def test_micrometre_is_micrometre_in_a_mm_field(site, word):
    parse, field, _lead = SITES[site]
    value, message = parse(f'5 {word}')
    assert value is None
    assert message == f'{field} is in mm. Type 0.005 for 5 µm.'


@pytest.mark.parametrize('site', UNIT_SITES)
@pytest.mark.parametrize('word', ('micrometre', 'micrometres'))
def test_micrometre_drops_the_unit_in_a_um_field(site, word):
    parse, _field, _lead = SITES[site]
    value, message = parse(f'5 {word}', 'um')
    assert value is None
    # #4406 UXC: the field reads as µm; the word after 'not' is as typed.
    assert message == ('Enter a number (µm) without the unit. '
                       f'Type 5, not 5 {word}.')


@pytest.mark.parametrize('site', sorted(SITES))
@pytest.mark.parametrize('word', MM_WORDS)
def test_own_mm_word_drops_the_unit(site, word):
    parse, _field, lead = SITES[site]
    value, message = parse(f'25 {word}')
    assert value is None
    assert message == (f'{lead}Enter a number (mm) without the unit. '
                       f'Type 25, not 25 {word}.')


@pytest.mark.parametrize('site', UNIT_SITES)
@pytest.mark.parametrize('word', M_WORDS)
def test_own_m_word_drops_the_unit(site, word):
    parse, _field, _lead = SITES[site]
    value, message = parse(f'5 {word}', 'm')
    assert value is None
    assert message == ('Enter a number (m) without the unit. '
                       f'Type 5, not 5 {word}.')


@pytest.mark.parametrize('site', UNIT_SITES)
@pytest.mark.parametrize('word', M_WORDS)
def test_m_word_offer_in_a_mm_field(site, word):
    parse, field, _lead = SITES[site]
    value, message = parse(f'5 {word}')
    assert value is None
    assert message == f'{field} is in mm. Type 5000 for 5 m.'


@pytest.mark.parametrize('site', UNIT_SITES)
@pytest.mark.parametrize('typed,unit,offer', [
    ('25 millimeters', 'inch', 'inches. Type about 0.9843'),
    ('1 millimetre', 'inch', 'inches. Type about 0.0394'),
    ('1 millimetres', 'um', 'µm. Type 1000'),
    ('2 millimetres', 'm', 'm. Type 0.002'),
])
def test_mm_word_offer_in_another_length_field(site, typed, unit, offer):
    parse, field, _lead = SITES[site]
    value, message = parse(typed, unit)
    assert value is None
    number = typed.split()[0]
    assert message == f'{field} is in {offer} for {number} mm.'


@pytest.mark.parametrize('site', UNIT_SITES)
@pytest.mark.parametrize('typed', ('25 millimetres', '5 metres'))
def test_length_words_in_an_angle_field_get_no_offer(site, typed):
    parse, field, _lead = SITES[site]
    value, message = parse(typed, 'deg')
    assert value is None
    assert message == f'{field} is in degrees. Type a number with no unit.'


@pytest.mark.parametrize('site', UNIT_SITES)
@pytest.mark.parametrize('typed', ('5 millimetress', '5 metr', '5 feets',
                                   '2 centimetrs'))
def test_other_words_are_unchanged(site, typed):
    parse, field, _lead = SITES[site]
    value, message = parse(typed)
    assert value is None
    assert message == f'{field} is in mm. Type a number with no unit.'
