"""
tests/test_ui_l39_other_unit_symbol.py
======================================
#4361 UXC r839_ follow-ups for the other-unit copy at the seven
``same_unit_only`` sites (``/workspace/reviews/uxc-4361-8936d630.md``).

* Ruling (b), LOW: a refused conversion names the converted value with
  the unit symbol ('-25.4 mm is -1 in.', '7 rad is about 401.07°.'), so
  there is no '-1 inches' number agreement to get wrong.
* LOW: Greek mu ``μm`` (U+03BC) and ``micron`` / ``microns`` are
  micrometres. Greek mu echoes as the micro sign ``µm`` (U+00B5);
  ``micron`` echoes as ``µm`` too (UXC r867_, l39_357).

Qt-free; no display marker, no widget grabs.

=====  ===========================================  =====================
id     mutant                                       killed by
=====  ===========================================  =====================
U1     prefix back to the unit word ('inches')      test_refused_*_symbol
U2     degree symbol spaced ('401.07 °')            test_refused_angle_*
U3     no Greek mu alias                            test_greek_mu_*
U4     no micron alias                              test_micron_*
U5     Greek mu echoed raw (U+03BC)                 test_greek_mu_*
=====  ===========================================  =====================
"""

from __future__ import annotations

import pytest

from kenforma.ui import product_component_circular_pattern as circular
from kenforma.ui import product_component_linear_pattern as linear
from kenforma.ui import product_inside_mate as inside
from kenforma.ui import product_path_mate as path
from kenforma.ui import product_sketch_pattern as sketch

GREEK_MU = '\u03bc'
MICRO_SIGN = '\u00b5'

LENGTH = {
    'linear_spacing': (lambda t, u='mm': linear.parse_spacing(t, unit=u),
                       'Spacing',
                       'Spacing must be more than 0. '
                       'Type the distance between copies, such as 50.'),
    'linear_spacing_2': (lambda t, u='mm': linear.parse_spacing_2(t, unit=u),
                         'Second spacing',
                         'Second spacing must be more than 0. '
                         'Type the distance between rows, such as 60.'),
    'inside_clearance': (lambda t, u='mm': inside.parse_clearance(t, unit=u),
                         'Clearance',
                         'Clearance must be 0 or more. Type a depth such as '
                         '2, or leave it empty for a flush nest.'),
    'sketch_spacing': (lambda t, u='mm': sketch.parse_spacing(t, u),
                       'Spacing',
                       'Spacing cannot be negative. '
                       'Tick Reverse direction instead.'),
}


@pytest.mark.parametrize('site', sorted(LENGTH))
@pytest.mark.parametrize('text,became', [
    ('-25.4 mm', '-1 in'),
    ('-1 ft', '-12 in'),
    ('-1 cm', 'about -0.3937 in'),
])
def test_refused_inch_conversion_uses_the_symbol(site, text, became):
    parse, _field, refusal = LENGTH[site]
    value, message = parse(text, 'inch')
    assert value is None
    assert message == f'{text} is {became}. {refusal}'
    assert 'inches' not in message


@pytest.mark.parametrize('site', sorted(LENGTH))
def test_refused_mm_conversion_keeps_mm(site):
    parse, _field, refusal = LENGTH[site]
    _value, message = parse('-1 cm')
    assert message == f'-1 cm is -10 mm. {refusal}'


@pytest.mark.parametrize('parse,tail', [
    (circular.parse_angle,
     ' Type 180 for a half circle, or leave it empty.'),
    (sketch.parse_angle, ''),
])
@pytest.mark.parametrize('text,became', [
    ('7 rad', 'about 401.07°'),
    ('-1 rad', 'about -57.296°'),
])
def test_refused_angle_conversion_uses_the_symbol(parse, tail, text, became):
    value, message = parse(text)
    assert value is None
    assert message == (
        f'{text} is {became}. Angle must be more than 0 and at most 360.'
        + tail)
    assert 'degrees.' not in message


@pytest.mark.parametrize('parse,tail', [
    (circular.parse_angle,
     ' Type 180 for a half circle, or leave it empty.'),
    (sketch.parse_angle, ''),
])
def test_same_unit_refusal_still_unprefixed(parse, tail):
    _value, message = parse('400 deg')
    assert message == 'Angle must be more than 0 and at most 360.' + tail


ALL_LENGTH = dict(LENGTH, path_point=(
    lambda t, u='mm': path.parse_mm(t, 'Point X'), 'Point X', None))


@pytest.mark.parametrize('site', sorted(ALL_LENGTH))
@pytest.mark.parametrize('typed', [f'5 {GREEK_MU}m', f'5{GREEK_MU}m'])
def test_greek_mu_is_micrometre(site, typed):
    parse, field, _refusal = ALL_LENGTH[site]
    value, message = parse(typed)
    assert value is None
    echo = typed.replace(GREEK_MU, MICRO_SIGN)
    assert message == f'{field} is in mm. Type 0.005 for {echo}.'
    assert GREEK_MU not in message


@pytest.mark.parametrize('site', sorted(LENGTH))
def test_greek_mu_refusal_prefix(site):
    parse, _field, refusal = LENGTH[site]
    _value, message = parse(f'-2 {GREEK_MU}m')
    assert message == f'-2 {MICRO_SIGN}m is -0.002 mm. {refusal}'


@pytest.mark.parametrize('site', sorted(ALL_LENGTH))
@pytest.mark.parametrize('typed,offer', [
    ('5 micron', '0.005'),
    ('5 microns', '0.005'),
    ('5 MICRON', '0.005'),
    ('0.4 micron', 'about 0.0004'),
])
def test_micron_is_micrometre(site, typed, offer):
    parse, field, _refusal = ALL_LENGTH[site]
    value, message = parse(typed)
    assert value is None
    echo = typed.split()[0] + ' ' + MICRO_SIGN + 'm'
    assert message == f'{field} is in mm. Type {offer} for {echo}.'


@pytest.mark.parametrize('parse', [circular.parse_angle, sketch.parse_angle])
@pytest.mark.parametrize('typed', [f'5 {GREEK_MU}m', '5 micron'])
def test_micrometre_in_an_angle_field_is_another_dimension(parse, typed):
    _value, message = parse(typed)
    assert message == 'Angle is in degrees. Type a number with no unit.'
