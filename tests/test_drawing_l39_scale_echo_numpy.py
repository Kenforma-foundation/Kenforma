"""l39_399: a numpy scalar scale echoes the plain number (#4402 QA2 FU-1)."""
import numpy as np
import pytest

from kenforma.drawing.sheet import parse_scale_ratio, scale_echo


class _MyFloat(float):
    def __repr__(self):
        return '_MyFloat(...)'


class _MyInt(int):
    def __repr__(self):
        return '_MyInt(...)'


@pytest.mark.parametrize('value, echo', [
    (np.float64(-1.0), '-1.0'),
    (np.float64(0.0), '0.0'),
    (np.float64(float('nan')), 'nan'),
    (np.float64(float('inf')), 'inf'),
    (_MyFloat(-2.5), '-2.5'),
    (_MyInt(-3), '-3'),
])
def test_float_and_int_subclasses_echo_plain_number(value, echo):
    assert scale_echo(value) == echo


@pytest.mark.parametrize('value, echo', [
    (-1.0, '-1.0'), (-3, '-3'), (True, 'True'), (False, 'False'),
    ('1:0', "'1:0'"),
])
def test_builtin_values_echo_unchanged(value, echo):
    assert scale_echo(value) == echo


def test_huge_int_subclass_stays_bounded():
    text = scale_echo(_MyInt(10 ** 400))
    assert len(text) <= 26 and text.endswith('\u2026')
    assert text.startswith('1000')


@pytest.mark.parametrize('value', [np.float64(-1.0), _MyFloat(-1.0)])
def test_api_sentence_has_no_type_repr(value):
    with pytest.raises(ValueError) as exc:
        parse_scale_ratio(value)
    msg = str(exc.value)
    assert 'got -1.0' in msg
    assert 'np.float64' not in msg and '_MyFloat' not in msg


def test_numpy_scalar_still_accepts():
    assert parse_scale_ratio(np.float64(0.5)) == 0.5
