"""Pins: Count 0/negative and Angle 360 / >360 / negative with literal refusals."""
from kenforma.ui.product_component_circular_pattern import (
    ANGLE_RANGE,
    COUNT_NUMBER,
    parse_angle,
    parse_count,
)


def test_count_zero_and_negative_refuse():
    for text in ('0', '-1', '-5', '-2.0'):
        value, error = parse_count(text)
        assert value is None, text
        assert error == COUNT_NUMBER, (text, error)


def test_angle_zero_negative_and_over_360_refuse():
    for text in ('0', '-1', '-90', '-0.1', '361', '400', '720', '360.1'):
        value, error = parse_angle(text)
        assert value is None, text
        assert error == ANGLE_RANGE, (text, error)


def test_angle_360_and_empty_are_ok():
    value, error = parse_angle('360')
    assert value == 360.0 and error == ''
    value, error = parse_angle('360.0')
    assert value == 360.0 and error == ''
    value, error = parse_angle('')
    assert value is None and error == ''
