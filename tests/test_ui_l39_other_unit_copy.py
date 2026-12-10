"""
tests/test_ui_l39_other_unit_copy.py
====================================
Another unit in a one-unit field: say the converted number, never accept it.

UXC copy ruling (``/workspace/reviews/uxc-4349-a49298f9.md:131-139``,
2026-11-24 08:20 CT) for every ``same_unit_only`` site, plus #4353 UXC
r822_: a same-unit hint never offers a number the field then refuses,
and the Sketch Pattern Angle hint names the unit as its ``(°)`` label.

Seven pins per site; every row also pins ``value is None`` (OK stays off,
nothing is written). Qt-free; no display marker, no widget grabs.

=====  ==============================================  ====================
id     mutant                                          killed by
=====  ==============================================  ====================
U0     main (no other-unit copy, no range fold)        most rows
U1     ``other_unit_hint`` returns ``None``            other_unit_* / *_word
U2     same-unit ``refusal`` ignored                   same_unit_refused
U3     no ``about`` for an inexact value               other_unit_about
U4     other-unit ``refusal`` ignored                  other_unit_refused
U5     dimension check dropped                         other_dimension
U6     ``isalpha`` guard dropped                       test_a_superscript_*
U7     Sketch Angle hint unit back to ``'degrees'``    sketch_angle same_unit_hint
S1     refused conversion without its prefix (r830_ c) other_unit_refused
S5     Component Angle hint unit back to ``'degree'``  circular_angle same_unit_hint
=====  ==============================================  ====================
"""

from __future__ import annotations

import pytest

from kenforma.ui import product_component_circular_pattern as circular
from kenforma.ui import product_component_linear_pattern as linear
from kenforma.ui import product_inside_mate as inside
from kenforma.ui import product_path_mate as path
from kenforma.ui import product_sketch_pattern as sketch
from kenforma.ui._numeric_text import other_unit_hint

PARSE = {
    'linear_spacing': lambda t: linear.parse_spacing(t, unit='mm'),
    'linear_spacing_inch': lambda t: linear.parse_spacing(t, unit='inch'),
    'linear_spacing_2': lambda t: linear.parse_spacing_2(t, unit='mm'),
    'inside_clearance': lambda t: inside.parse_clearance(t, unit='mm'),
    'circular_angle': circular.parse_angle,
    'path_point': lambda t: path.parse_mm(t, 'Point X'),
    'sketch_spacing': lambda t: sketch.parse_spacing(t, 'mm'),
    'sketch_angle': sketch.parse_angle,
}

ROWS = [
    ('linear_spacing', 'same_unit_hint', '50 mm',
     'Enter a number (mm) without the unit. Type 50, not 50 mm.'),
    ('linear_spacing', 'same_unit_refused', '-5 mm',
     'Spacing must be more than 0. Type the distance between copies, such as 50.'),
    ('linear_spacing', 'other_unit_exact', '10 cm',
     'Spacing is in mm. Type 100 for 10 cm.'),
    ('linear_spacing', 'other_unit_about', '1 in',
     'Spacing is in mm. Type 25.4 for 1 in.'),
    ('linear_spacing', 'other_unit_refused', '-1 cm',
     '-1 cm is -10 mm. '
     'Spacing must be more than 0. Type the distance between copies, such as 50.'),
    ('linear_spacing', 'unknown_word', '50 apples',
     'Spacing is in mm. Type a number with no unit.'),
    ('linear_spacing', 'other_dimension', '5 rad',
     'Spacing is in mm. Type a number with no unit.'),
    ('linear_spacing_inch', 'same_unit_hint', '2 in',
     'Enter a number (inch) without the unit. Type 2, not 2 in.'),
    ('linear_spacing_inch', 'same_unit_refused', '0 in',
     'Spacing must be more than 0. Type the distance between copies, such as 50.'),
    ('linear_spacing_inch', 'other_unit_exact', '25.4 mm',
     'Spacing is in inches. Type 1 for 25.4 mm.'),
    ('linear_spacing_inch', 'other_unit_about', '1 cm',
     'Spacing is in inches. Type about 0.3937 for 1 cm.'),
    ('linear_spacing_inch', 'other_unit_refused', '-25.4 mm',
     '-25.4 mm is -1 in. '
     'Spacing must be more than 0. Type the distance between copies, such as 50.'),
    ('linear_spacing_inch', 'unknown_word', '2 apples',
     'Spacing is in inches. Type a number with no unit.'),
    ('linear_spacing_inch', 'other_dimension', '1 deg',
     'Spacing is in inches. Type a number with no unit.'),
    ('linear_spacing_2', 'same_unit_hint', '60 mm',
     'Enter a number (mm) without the unit. Type 60, not 60 mm.'),
    ('linear_spacing_2', 'same_unit_refused', '0 mm',
     'Second spacing must be more than 0. Type the distance between rows, such as 60.'),
    ('linear_spacing_2', 'other_unit_exact', '5 cm',
     'Second spacing is in mm. Type 50 for 5 cm.'),
    ('linear_spacing_2', 'other_unit_about', '0.5 in',
     'Second spacing is in mm. Type 12.7 for 0.5 in.'),
    ('linear_spacing_2', 'other_unit_refused', '-5 cm',
     '-5 cm is -50 mm. '
     'Second spacing must be more than 0. Type the distance between rows, such as 60.'),
    ('linear_spacing_2', 'unknown_word', '60 apples',
     'Second spacing is in mm. Type a number with no unit.'),
    ('linear_spacing_2', 'other_dimension', '60 deg',
     'Second spacing is in mm. Type a number with no unit.'),
    ('inside_clearance', 'same_unit_hint', '2 mm',
     'Enter a number (mm) without the unit. Type 2, not 2 mm.'),
    ('inside_clearance', 'same_unit_refused', '-2 mm',
     'Clearance must be 0 or more. Type a depth such as 2, or leave it empty for a flush nest.'),
    ('inside_clearance', 'other_unit_exact', '0.2 cm',
     'Clearance is in mm. Type 2 for 0.2 cm.'),
    ('inside_clearance', 'other_unit_about', '0.1 in',
     'Clearance is in mm. Type 2.54 for 0.1 in.'),
    ('inside_clearance', 'other_unit_refused', '-0.2 cm',
     '-0.2 cm is -2 mm. '
     'Clearance must be 0 or more. Type a depth such as 2, or leave it empty for a flush nest.'),
    ('inside_clearance', 'unknown_word', '2 apples',
     'Clearance is in mm. Type a number with no unit.'),
    ('inside_clearance', 'other_dimension', '2 deg',
     'Clearance is in mm. Type a number with no unit.'),
    ('circular_angle', 'same_unit_hint', '90 deg',
     'Enter a number (°) without the unit. Type 90, not 90 deg.'),
    ('circular_angle', 'same_unit_refused', '400 deg',
     'Angle must be more than 0 and at most 360. Type 180 for a half circle, or leave it empty.'),
    ('circular_angle', 'other_unit_exact', '1 rad',
     'Angle is in degrees. Type about 57.296 for 1 rad.'),
    ('circular_angle', 'other_unit_about', '0.5 rad',
     'Angle is in degrees. Type about 28.648 for 0.5 rad.'),
    ('circular_angle', 'other_unit_refused', '7 rad',
     '7 rad is about 401.07°. '
     'Angle must be more than 0 and at most 360. Type 180 for a half circle, or leave it empty.'),
    ('circular_angle', 'unknown_word', '90 apples',
     'Angle is in degrees. Type a number with no unit.'),
    ('circular_angle', 'other_dimension', '90 mm',
     'Angle is in degrees. Type a number with no unit.'),
    ('path_point', 'same_unit_hint', '5 mm',
     'Point X: Enter a number (mm) without the unit. Type 5, not 5 mm.'),
    ('path_point', 'same_unit_refused', '-5 mm',
     'Point X: Enter a number (mm) without the unit. Type -5, not -5 mm.'),
    ('path_point', 'other_unit_exact', '1 cm',
     'Point X is in mm. Type 10 for 1 cm.'),
    ('path_point', 'other_unit_about', '0.1 in',
     'Point X is in mm. Type 2.54 for 0.1 in.'),
    ('path_point', 'other_unit_refused', '-1 cm',
     'Point X is in mm. Type -10 for -1 cm.'),
    ('path_point', 'unknown_word', '5 apples',
     'Point X is in mm. Type a number with no unit.'),
    ('path_point', 'other_dimension', '5 deg',
     'Point X is in mm. Type a number with no unit.'),
    ('sketch_spacing', 'same_unit_hint', '10 mm',
     'Enter a number (mm) without the unit. Type 10, not 10 mm.'),
    ('sketch_spacing', 'same_unit_refused', '-10 mm',
     'Spacing cannot be negative. Tick Reverse direction instead.'),
    ('sketch_spacing', 'other_unit_exact', '1 cm',
     'Spacing is in mm. Type 10 for 1 cm.'),
    ('sketch_spacing', 'other_unit_about', '1 in',
     'Spacing is in mm. Type 25.4 for 1 in.'),
    ('sketch_spacing', 'other_unit_refused', '-1 cm',
     '-1 cm is -10 mm. '
     'Spacing cannot be negative. Tick Reverse direction instead.'),
    ('sketch_spacing', 'unknown_word', '10 apples',
     'Spacing is in mm. Type a number with no unit.'),
    ('sketch_spacing', 'other_dimension', '10 deg',
     'Spacing is in mm. Type a number with no unit.'),
    ('sketch_angle', 'same_unit_hint', '30 deg',
     'Enter a number (°) without the unit. Type 30, not 30 deg.'),
    ('sketch_angle', 'same_unit_refused', '400 deg',
     'Angle must be more than 0 and at most 360.'),
    ('sketch_angle', 'other_unit_exact', '1 rad',
     'Angle is in degrees. Type about 57.296 for 1 rad.'),
    ('sketch_angle', 'other_unit_about', '0.5 rad',
     'Angle is in degrees. Type about 28.648 for 0.5 rad.'),
    ('sketch_angle', 'other_unit_refused', '-1 rad',
     '-1 rad is about -57.296°. '
     'Angle must be more than 0 and at most 360.'),
    ('sketch_angle', 'unknown_word', '30 apples',
     'Angle is in degrees. Type a number with no unit.'),
    ('sketch_angle', 'other_dimension', '30 mm',
     'Angle is in degrees. Type a number with no unit.'),
]


@pytest.mark.parametrize(
    'site,pin,text,expected', ROWS,
    ids=[f'{site}-{pin}' for site, pin, _text, _expected in ROWS])
def test_another_unit_says_the_number_and_never_accepts(
        site, pin, text, expected):
    value, message = PARSE[site](text)
    assert value is None
    assert message == expected


@pytest.mark.parametrize('site', sorted(PARSE))
def test_a_superscript_is_not_a_unit(site):
    value, message = PARSE[site]('10\u00b2')
    assert value is None
    assert 'with no unit' not in message
    assert other_unit_hint('10\u00b2', 'Spacing', 'mm') is None


def test_the_unit_is_quoted_as_typed():
    assert other_unit_hint('10CM', 'Spacing', 'mm') == (
        'Spacing is in mm. Type 100 for 10CM.')
    assert other_unit_hint('10cm', 'Spacing', 'mm') == (
        'Spacing is in mm. Type 100 for 10cm.')


def test_a_bare_number_still_parses_at_every_site():
    for site, text, value in (
            ('linear_spacing', '50', 50.0),
            ('inside_clearance', '2', 2.0),
            ('circular_angle', '90', 90.0),
            ('path_point', '5', 5.0),
            ('sketch_angle', '30', 30.0)):
        assert PARSE[site](text) == (value, '')
