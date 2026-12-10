"""
tests/test_ui_l39_other_unit_followups.py
=========================================
#4357 UXC r830_ follow-ups for the other-unit copy at the seven
``same_unit_only`` sites (``/workspace/reviews/uxc-4357-3c590dd3.md``).

* Ruling (c): a refused conversion says what the typed value became:
  ``{typed} is {about }{converted} {unit}. {site's range phrase}``.
* Amendment to (a): a valid value that would round to 0 at the field's
  decimals is offered at one significant figure, never in exponent
  form, and typing that offer is accepted.
* LOW: ``um`` echoes as ``µm``. LOW (UI r829_): feet convert at 304.8.

Qt-free; no display marker, no widget grabs.

=====  ==============================================  ====================
id     mutant                                          killed by
=====  ==============================================  ====================
S1     refused conversion without its prefix           test_refused_*
S2     rounds-to-0 offer back to ``about {value:.3g}`` test_one_sig_fig
S3     one-sig-fig offer in exponent form              test_never_exponent
S4     typed ``um`` echoed raw                         test_um_echoes_*
S6     foot size 300 instead of 304.8                  test_feet_*
=====  ==============================================  ====================
"""

from __future__ import annotations

import pytest

from kenforma.ui import product_component_circular_pattern as circular
from kenforma.ui import product_component_linear_pattern as linear
from kenforma.ui import product_inside_mate as inside
from kenforma.ui import product_path_mate as path
from kenforma.ui import product_sketch_pattern as sketch

LENGTH = {
    'linear_spacing': (lambda t: linear.parse_spacing(t, unit='mm'),
                       'Spacing'),
    'linear_spacing_2': (lambda t: linear.parse_spacing_2(t, unit='mm'),
                         'Second spacing'),
    'inside_clearance': (lambda t: inside.parse_clearance(t, unit='mm'),
                         'Clearance'),
    'path_point': (lambda t: path.parse_mm(t, 'Point X'), 'Point X'),
    'sketch_spacing': (lambda t: sketch.parse_spacing(t, 'mm'), 'Spacing'),
}


@pytest.mark.parametrize('site,text,expected', [
    ('linear_spacing', '0 cm',
     '0 cm is 0 mm. Spacing must be more than 0. '
     'Type the distance between copies, such as 50.'),
    ('linear_spacing_2', '0 m',
     '0 m is 0 mm. Second spacing must be more than 0. '
     'Type the distance between rows, such as 60.'),
    ('sketch_spacing', '0 cm', '0 cm is 0 mm. Spacing must be greater than 0.'),
    ('sketch_spacing', '-2 um',
     '-2 µm is -0.002 mm. Spacing cannot be negative. '
     'Tick Reverse direction instead.'),
])
def test_refused_conversion_says_what_it_became(site, text, expected):
    value, message = LENGTH[site][0](text)
    assert value is None
    assert message == expected


@pytest.mark.parametrize('parse,text,expected', [
    (circular.parse_angle, '400 deg',
     'Angle must be more than 0 and at most 360. '
     'Type 180 for a half circle, or leave it empty.'),
    (sketch.parse_angle, '7 rad',
     '7 rad is about 401.07°. Angle must be more than 0 and at most 360.'),
])
def test_refused_angle_prefix_only_when_converted(parse, text, expected):
    value, message = parse(text)
    assert value is None
    assert message == expected


@pytest.mark.parametrize('site', sorted(LENGTH))
@pytest.mark.parametrize('text,offer', [
    ('0.4 µm', '0.0004'),
    ('0.47 µm', '0.0005'),
])
def test_one_sig_fig_offer_is_accepted(site, text, offer):
    parse, field = LENGTH[site]
    value, message = parse(text)
    assert value is None
    assert message == f'{field} is in mm. Type about {offer} for {text}.'
    taken, note = parse(offer)
    assert taken is not None and note == ''


@pytest.mark.parametrize('site', sorted(LENGTH))
def test_never_exponent(site):
    parse, field = LENGTH[site]
    _value, message = parse('0.0000004 cm')
    assert message == (
        f'{field} is in mm. Type about 0.000004 for 0.0000004 cm.')
    assert 'e-' not in message


def test_inch_field_one_sig_fig():
    _value, message = linear.parse_spacing('0.4 µm', unit='inch')
    assert message == 'Spacing is in inches. Type about 0.00002 for 0.4 µm.'


@pytest.mark.parametrize('site', sorted(LENGTH))
@pytest.mark.parametrize('text,echo', [('5 um', '5 µm'), ('5um', '5µm'),
                                       ('5 µm', '5 µm')])
def test_um_echoes_as_micro_sign(site, text, echo):
    parse, field = LENGTH[site]
    value, message = parse(text)
    assert value is None
    assert message == f'{field} is in mm. Type 0.005 for {echo}.'


@pytest.mark.parametrize('site', sorted(LENGTH))
def test_feet_convert_at_304_8(site):
    parse, field = LENGTH[site]
    value, message = parse('1 ft')
    assert value is None
    assert message == f'{field} is in mm. Type 304.8 for 1 ft.'


def test_feet_in_an_inch_field():
    _value, message = linear.parse_spacing('2 ft', unit='inch')
    assert message == 'Spacing is in inches. Type 24 for 2 ft.'
