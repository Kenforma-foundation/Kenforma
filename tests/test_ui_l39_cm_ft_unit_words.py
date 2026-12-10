"""
tests/test_ui_l39_cm_ft_unit_words.py
=====================================
#4373 follow-up (UI FU, ``/workspace/reviews/ui-4373-55faa8d8.md:26``;
UXC LOW D2, ``/workspace/reviews/uxc-4373-55faa8d8.md:61``): the
symbols ``cm`` and ``ft`` are already units in
``kenforma.ui._numeric_text``, so their words are too.
``centimeter(s)`` / ``centimetre(s)`` read as cm and ``foot`` / ``feet``
as ft: the field's own unit word drops the unit, another length field
offers the converted number (echoed as typed), an angle field keeps the
no-unit sentence, and near-misses are unchanged. Qt-free; no display
marker, no widget grabs.

=====  ===========================================  =====================
id     mutant                                       killed by
=====  ===========================================  =====================
M1     no centimetre-family aliases                 test_cm_word_*
M2     no foot / feet aliases                       test_ft_word_*
M3     foot words mapped to inch                    test_ft_word_offer_*
M4     centimetre words mapped to m                 test_cm_word_offer_*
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
                       'Spacing'),
    'inside_clearance': (lambda t, u='mm': inside.parse_clearance(t, unit=u),
                         'Clearance'),
    'sketch_spacing': (lambda t, u='mm': sketch.parse_spacing(t, u),
                       'Spacing'),
    'path_point': (lambda t, u='mm': path.parse_mm(t, 'Point X'),
                   'Point X'),
}
UNIT_SITES = ('linear_spacing', 'inside_clearance', 'sketch_spacing')

CM_WORDS = ('centimeter', 'centimeters', 'centimetre', 'centimetres',
            'Centimetres', 'CENTIMETERS')
FT_WORDS = ('foot', 'feet', 'Feet', 'FOOT')


@pytest.mark.parametrize('site', sorted(SITES))
@pytest.mark.parametrize('word', CM_WORDS)
def test_cm_word_offer_in_a_mm_field(site, word):
    parse, field = SITES[site]
    value, message = parse(f'10 {word}')
    assert value is None
    assert message == f'{field} is in mm. Type 100 for 10 cm.'


@pytest.mark.parametrize('site', sorted(SITES))
@pytest.mark.parametrize('word', FT_WORDS)
def test_ft_word_offer_in_a_mm_field(site, word):
    parse, field = SITES[site]
    value, message = parse(f'3 {word}')
    assert value is None
    assert message == f'{field} is in mm. Type 914.4 for 3 ft.'


@pytest.mark.parametrize('site', UNIT_SITES)
@pytest.mark.parametrize('word', CM_WORDS)
def test_cm_word_drops_the_unit_in_a_cm_field(site, word):
    parse, _field = SITES[site]
    value, message = parse(f'10 {word}', 'cm')
    assert value is None
    assert message == ('Enter a number (cm) without the unit. '
                       f'Type 10, not 10 {word}.')


@pytest.mark.parametrize('site', UNIT_SITES)
@pytest.mark.parametrize('word', FT_WORDS)
def test_ft_word_drops_the_unit_in_a_ft_field(site, word):
    parse, _field = SITES[site]
    value, message = parse(f'3 {word}', 'ft')
    assert value is None
    assert message == ('Enter a number (ft) without the unit. '
                       f'Type 3, not 3 {word}.')


@pytest.mark.parametrize('site', UNIT_SITES)
@pytest.mark.parametrize('typed,unit,offer', [
    ('10 centimetres', 'inch', 'inches. Type about 3.937'),
    ('2 centimetres', 'um', 'µm. Type 20000'),
    ('25 centimeters', 'm', 'm. Type 0.25'),
    ('10 centimetres', 'ft', 'feet. Type about 0.32808'),
])
def test_cm_word_offer_in_another_length_field(site, typed, unit, offer):
    parse, field = SITES[site]
    value, message = parse(typed, unit)
    assert value is None
    number = typed.split()[0]
    assert message == f'{field} is in {offer} for {number} cm.'


@pytest.mark.parametrize('site', UNIT_SITES)
@pytest.mark.parametrize('typed,unit,offer', [
    ('3 feet', 'inch', 'inches. Type 36'),
    ('3 feet', 'm', 'm. Type 0.9144'),
    ('3 feet', 'cm', 'cm. Type 91.44'),
    ('1 foot', 'inch', 'inches. Type 12'),
])
def test_ft_word_offer_in_another_length_field(site, typed, unit, offer):
    parse, field = SITES[site]
    value, message = parse(typed, unit)
    assert value is None
    number = typed.split()[0]
    assert message == f'{field} is in {offer} for {number} ft.'


@pytest.mark.parametrize('site', UNIT_SITES)
@pytest.mark.parametrize('typed', ('10 centimetres', '3 feet', '2 foot'))
def test_cm_ft_words_in_an_angle_field_get_no_offer(site, typed):
    parse, field = SITES[site]
    value, message = parse(typed, 'deg')
    assert value is None
    assert message == f'{field} is in degrees. Type a number with no unit.'


@pytest.mark.parametrize('site', sorted(SITES))
@pytest.mark.parametrize('typed', ('5 feets', '2 centimetrs', '3 foots',
                                   '1 centi'))
def test_near_miss_words_are_unchanged(site, typed):
    parse, field = SITES[site]
    value, message = parse(typed)
    assert value is None
    assert message == f'{field} is in mm. Type a number with no unit.'
