"""
tests/test_ui_l39_micro_unit_aliases.py
=======================================
#4365 follow-ups on the micrometre words in ``kenforma.ui._numeric_text``
(``/workspace/reviews/ui-4365-87a6386a.md`` r866_,
``/workspace/reviews/uxc-4365-87a6386a.md`` r867_).

* UXC r867_ LOW: ``micrometer`` / ``micrometers`` are micrometres, as
  ``meter`` is a metre. ``mic``, ``microm`` and ``micronss`` stay unknown.
* UXC r867_ LOW: every micrometre word echoes as the canonical ``µm``.
* UI r866_ LOW: in a µm field, ``5 microns`` gets the drop-the-unit hint,
  as ``5 um`` does. Only the field's own unit: in a mm field the
  micrometre words still get the converted offer, never 'Type 5'.
* UI r866_ test-only FU: refused conversions into ft, rad and µm fields
  carry their unit symbol (r866_ mutants m7, m8, m9).

Qt-free; no display marker, no widget grabs.

=====  ===========================================  =====================
id     mutant                                       killed by
=====  ===========================================  =====================
M1     no micrometer / micrometers alias            test_micrometer_*
M2     no own-unit alias fallback                   test_own_unit_*
M3     fallback takes any known unit                test_other_unit_word*
M4     echo maps only um and Greek mu               test_micrometre_*_echo
M5     um symbol ' um'                              test_refused_into_um
M6     radian symbol ' radians'                     test_refused_into_rad
M7     ft symbol ' feet'                            test_refused_into_ft
=====  ===========================================  =====================
"""

from __future__ import annotations

import pytest

from kenforma.ui import _numeric_text as numeric
from kenforma.ui import product_component_circular_pattern as circular
from kenforma.ui import product_component_linear_pattern as linear
from kenforma.ui import product_inside_mate as inside
from kenforma.ui import product_path_mate as path
from kenforma.ui import product_sketch_pattern as sketch

MICRO_SIGN = '\u00b5'

SITES = {
    'linear_spacing': (lambda t, u='mm': linear.parse_spacing(t, unit=u),
                       'Spacing',
                       'Spacing must be more than 0. '
                       'Type the distance between copies, such as 50.'),
    'inside_clearance': (lambda t, u='mm': inside.parse_clearance(t, unit=u),
                         'Clearance',
                         'Clearance must be 0 or more. Type a depth such as '
                         '2, or leave it empty for a flush nest.'),
    'sketch_spacing': (lambda t, u='mm': sketch.parse_spacing(t, u),
                       'Spacing',
                       'Spacing cannot be negative. '
                       'Tick Reverse direction instead.'),
}
MM_SITES = dict(SITES, path_point=(
    lambda t, u='mm': path.parse_mm(t, 'Point X'), 'Point X', None))


@pytest.mark.parametrize('site', sorted(MM_SITES))
@pytest.mark.parametrize('typed,offer', [
    ('5 micrometer', '0.005'),
    ('5 micrometers', '0.005'),
    ('5MICROMETERS', '0.005'),
    ('0.4 micrometer', 'about 0.0004'),
])
def test_micrometer_is_micrometre(site, typed, offer):
    parse, field, _refusal = MM_SITES[site]
    value, message = parse(typed)
    assert value is None
    number = typed.lower().split('micrometer')[0]
    assert message == f'{field} is in mm. Type {offer} for {number}µm.'


@pytest.mark.parametrize('site', sorted(MM_SITES))
@pytest.mark.parametrize('typed,echo', [
    ('5 micron', '5 µm'),
    ('5 microns', '5 µm'),
    ('5micron', '5µm'),
    ('5 micrometer', '5 µm'),
    ('5 \u03bcm', '5 µm'),
    ('5 um', '5 µm'),
])
def test_micrometre_words_share_one_echo(site, typed, echo):
    parse, field, _refusal = MM_SITES[site]
    _value, message = parse(typed)
    assert message == f'{field} is in mm. Type 0.005 for {echo}.'
    assert 'micro' not in message


@pytest.mark.parametrize('site', sorted(SITES))
def test_refused_micrometre_words_echo_as_um(site):
    parse, _field, refusal = SITES[site]
    _value, message = parse('-2 micrometers')
    assert message == f'-2 µm is -0.002 mm. {refusal}'


@pytest.mark.parametrize('site', sorted(SITES))
@pytest.mark.parametrize('typed', [
    '5 um', '5 microns', '5 micron', '5 micrometer', '5 \u03bcm', '5 µm'])
def test_own_unit_word_drops_the_unit_in_a_um_field(site, typed):
    parse, _field, _refusal = SITES[site]
    value, message = parse(typed, 'um')
    assert value is None
    # #4406 UXC: the field reads as µm; the word after 'not' is as typed.
    assert message == (
        f'Enter a number (µm) without the unit. Type 5, not {typed}.')


@pytest.mark.parametrize('site', sorted(SITES))
def test_own_unit_word_refusal_is_unprefixed_in_a_um_field(site):
    parse, _field, refusal = SITES[site]
    _value, message = parse('-1 micron', 'um')
    assert message == refusal


@pytest.mark.parametrize('typed', ['5 microns', '5 micrometer', '5 meter'])
def test_other_unit_word_gets_no_drop_the_unit_hint(typed):
    # A word of another unit would make 'Type 5' the wrong size.
    assert numeric.unit_suffix_hint(typed, 'mm') is None
    assert numeric.unit_suffix_hint(typed, 'mm', same_unit_only=True) is None


def test_other_unit_word_in_a_metre_field_is_its_own_unit():
    assert numeric.unit_suffix_hint('5 meter', 'm', same_unit_only=True) == (
        'Enter a number (m) without the unit. Type 5, not 5 meter.')


@pytest.mark.parametrize('typed', ['5 mic', '5 microm', '5 micronss'])
@pytest.mark.parametrize('unit,word', [('mm', 'mm'), ('um', 'µm')])
def test_near_miss_words_stay_unknown(typed, unit, word):
    _value, message = linear.parse_spacing(typed, unit=unit)
    assert message == f'Spacing is in {word}. Type a number with no unit.'


@pytest.mark.parametrize('parse', [circular.parse_angle, sketch.parse_angle])
@pytest.mark.parametrize('typed', ['5 micrometer', '5 micrometers'])
def test_micrometer_in_an_angle_field_is_another_dimension(parse, typed):
    _value, message = parse(typed)
    assert message == 'Angle is in degrees. Type a number with no unit.'


@pytest.mark.parametrize('site', sorted(SITES))
@pytest.mark.parametrize('text,became', [
    ('-1 mm', '-1000 µm'),
    ('-1 in', '-25400 µm'),
])
def test_refused_into_um_uses_the_symbol(site, text, became):
    parse, _field, refusal = SITES[site]
    _value, message = parse(text, 'um')
    assert message == f'{text} is {became}. {refusal}'


@pytest.mark.parametrize('site', sorted(SITES))
@pytest.mark.parametrize('text,became', [
    ('-1 mm', 'about -0.00328 ft'),
    ('-1 in', 'about -0.08333 ft'),
    ('-1 micron', 'about -0.000003 ft'),
])
def test_refused_into_ft_uses_the_symbol(site, text, became):
    parse, _field, refusal = SITES[site]
    _value, message = parse(text, 'ft')
    echo = text.replace(' micron', ' µm')
    assert message == f'{echo} is {became}. {refusal}'


def test_refused_into_rad_uses_the_symbol():
    message = numeric.other_unit_hint(
        '-90 deg', 'Angle', 'rad',
        refusal=lambda v: 'Angle must be more than 0.' if v <= 0 else '')
    assert message == '-90 deg is about -1.5708 rad. Angle must be more than 0.'
