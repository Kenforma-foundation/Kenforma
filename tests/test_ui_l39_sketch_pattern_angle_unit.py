"""
tests/test_ui_l39_sketch_pattern_angle_unit.py
==============================================
Circular Sketch Pattern's Angle field says to drop a typed degree unit,
and the Spacing hint names the unit as its label does.

#4349 UXC r811_ LOWs: '30 deg' / '30°' in Angle still read "Enter an
angle in degrees." although the user typed degrees; the inch Spacing
hint said "(inch)" under a "&Spacing (in)" label. parse_angle now gives
the same-unit hint; parse_spacing names the unit with unit_label. Both
fields still refuse. Qt-free.

=====  ======================================  ===========================
id     mutant                                  killed by
=====  ======================================  ===========================
A0     main (no angle hint, '(inch)')          every pin below
A1     same_unit_only dropped on the angle     ``test_radians_*``
A2     raw unit name in the Spacing hint       ``test_the_inch_*``
=====  ======================================  ===========================
"""

from __future__ import annotations

import pytest

from kenforma.ui.product_sketch_pattern import (
    ANGLE_RANGE,
    NEED_ANGLE,
    parse_angle,
    parse_spacing,
    unit_label,
)


@pytest.mark.parametrize('text, number', [
    ('30 deg', '30'),
    ('30deg', '30'),
    ('30°', '30'),
    ('90 degrees', '90'),
    ('22.5 DEG', '22.5'),
])
def test_a_degree_suffix_says_to_drop_the_unit(text, number):
    assert parse_angle(text) == (
        None,
        f'Enter a number (°) without the unit. '
        f'Type {number}, not {text}.')


@pytest.mark.parametrize('text, words', [
    ('1 rad', 'Angle is in degrees. Type about 57.296 for 1 rad.'),
    ('0.5 radians', 'Angle is in degrees. Type about 28.648 for 0.5 radians.'),
    ('30 mm', 'Angle is in degrees. Type a number with no unit.'),
])
def test_radians_or_a_length_get_the_other_unit_copy(text, words):
    # UXC copy ruling 08:20 CT: the converted number, never accepted.
    assert parse_angle(text) == (None, words)


@pytest.mark.parametrize('text, expected', [
    ('abc', (None, NEED_ANGLE)),
    ('', (None, NEED_ANGLE)),
    ('400', (None, ANGLE_RANGE)),
    ('90', (90.0, '')),
])
def test_other_angle_text_reads_as_before(text, expected):
    assert parse_angle(text) == expected


def test_the_inch_hint_names_the_unit_as_the_label_does():
    assert unit_label('inch') == 'in'
    assert parse_spacing('2.5 in', 'inch') == (
        None, 'Enter a number (in) without the unit. Type 2.5, not 2.5 in.')
    assert parse_spacing('1"', 'inch') == (
        None, 'Enter a number (in) without the unit. Type 1, not 1".')


def test_the_mm_hint_is_unchanged():
    assert parse_spacing('10 mm', 'mm') == (
        None, 'Enter a number (mm) without the unit. Type 10, not 10 mm.')
