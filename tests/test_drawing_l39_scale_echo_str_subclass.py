"""l39_404: a numpy or other str-subclass scale echoes the plain string.

#4413 Drawings NOTE-2: parse_scale_ratio(np.str_('1:0')) said
"Scale string np.str_('1:0') parts must both be positive".
"""
import numpy as np
import pytest

from kenforma.drawing.sheet import SCALE_ECHO_MAX, parse_scale_ratio, scale_echo


class _MyStr(str):
    def __repr__(self):
        return '_MyStr(...)'


@pytest.mark.parametrize('value, echo', [
    (np.str_('1:0'), "'1:0'"),
    (np.str_('abc'), "'abc'"),
    (np.str_(''), "''"),
    (_MyStr('1:0'), "'1:0'"),
])
def test_str_subclasses_echo_plain_string(value, echo):
    assert scale_echo(value) == echo


@pytest.mark.parametrize('value', ['1:0', 'abc', '', 'x' * 80])
def test_numpy_str_echo_equals_builtin_str_echo(value):
    assert scale_echo(np.str_(value)) == scale_echo(value)


def test_long_numpy_str_stays_bounded():
    text = scale_echo(np.str_('x' * 80))
    assert len(text) <= SCALE_ECHO_MAX + 2
    assert text.endswith("\u2026'")


@pytest.mark.parametrize('value, reason', [
    ('1:0', 'parts must both be positive'),
    ('abc', 'must be a ratio like 1:2 or a number'),
    ('1:2:3', 'must contain exactly one colon'),
    ('a:b', 'parts must be numeric'),
])
@pytest.mark.parametrize('wrap', [np.str_, _MyStr], ids=['np_str', 'subclass'])
def test_api_sentence_matches_builtin_str(value, reason, wrap):
    with pytest.raises(ValueError) as plain:
        parse_scale_ratio(value)
    with pytest.raises(ValueError) as wrapped:
        parse_scale_ratio(wrap(value))
    msg = str(wrapped.value)
    assert msg == str(plain.value)
    assert reason in msg
    assert "Scale string '%s'" % value in msg
    assert 'np.str_' not in msg and '_MyStr' not in msg


def test_numpy_str_still_accepts():
    assert parse_scale_ratio(np.str_('1:2')) == 0.5
    assert parse_scale_ratio(_MyStr('2:1')) == 2.0


def test_float_and_int_unwrap_unchanged():
    assert scale_echo(np.float64(-1.0)) == '-1.0'
    assert scale_echo(True) == 'True'
