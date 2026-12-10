"""
tests/test_ui_l13_stl_seed_filter_pins.py
========================================
L13 #6: pin STL Arabic-Indic, superscript, and comma input, and
the Cosmetic Thread metric/UN seed filters.

Copy pins are the literals written here. Pure tests; no Qt.
"""

from __future__ import annotations

from kenforma.ui.product_cosmetic_thread import nearest_seed_spec
from kenforma.ui.product_stl_export import (
    parse_angular_text,
    parse_linear_text,
)


LINEAR_INVALID = 'Linear deflection must be a positive number in mm.'
ANGULAR_INVALID = (
    'Angular deflection must be a positive number of degrees, at most 180.'
)


def test_stl_arabic_indic_deflection_folds_to_ascii():
    assert parse_linear_text('٢٫٥', custom=True) == (2.5, None)
    assert parse_angular_text('٢٫٥') == (2.5, None)
    assert parse_angular_text('٤٥') == (45.0, None)


def test_stl_superscript_and_underscore_are_refused():
    assert parse_linear_text('10²', custom=True) == (None, LINEAR_INVALID)
    assert parse_linear_text('10²', custom=True) == (
        None, 'Linear deflection must be a positive number in mm.')
    assert parse_angular_text('10²') == (None, ANGULAR_INVALID)
    assert parse_angular_text('10²') == (
        None,
        'Angular deflection must be a positive number of degrees, at most 180.',
    )
    assert parse_angular_text('1_0') == (None, ANGULAR_INVALID)
    assert parse_angular_text('1_0') == (
        None,
        'Angular deflection must be a positive number of degrees, at most 180.',
    )


def test_stl_zero_comma_and_strip_only_decimal_comma_echo():
    assert parse_linear_text('0,0', custom=True) == (None, LINEAR_INVALID)
    assert parse_linear_text('0,0', custom=True) == (
        None, 'Linear deflection must be a positive number in mm.')
    assert parse_angular_text('200,5') == (
        None, 'Use a point for decimals: 200.5, not 200,5.')
    assert parse_linear_text(' 2,5 ', custom=True) == (
        None, 'Use a point for decimals: 2.5, not 2,5.')


def test_mm_hole_5_11_seeds_m6x1_not_un():
    assert nearest_seed_spec(
        5.11, internal=True, length_unit='mm') == 'M6x1'


def test_inch_hole_5_0_seeds_quarter_20_not_metric():
    assert nearest_seed_spec(
        5.0, internal=True, length_unit='inch') == '1/4-20'


def test_inch_hole_6_8_seeds_5_16_18_not_metric():
    assert nearest_seed_spec(
        6.8, internal=True, length_unit='inch') == '5/16-18'


def test_inch_hole_8_5_seeds_3_8_16_not_metric():
    assert nearest_seed_spec(
        8.5, internal=True, length_unit='in') == '3/8-16'
