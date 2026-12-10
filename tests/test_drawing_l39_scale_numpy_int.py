"""l39_416: a numpy integer scale is a number, not a wrong type.

Before this, ``Sheet.A(scale=np.int64(2))`` raised ``TypeError: Scale
must be str or numeric, got int64`` although ``np.float64(2.0)`` was
accepted (#4421 UXC MED, #4413 FU). A negative one echoed
``np.int64(-2)``. Also a ``str`` subclass that overrides ``__str__``
echoed that return value instead of the text that was parsed (#4421
UXC LOW).
"""
from fractions import Fraction

import numpy as np
import pytest

from kenforma.drawing import Sheet
from kenforma.drawing.sheet import parse_scale_ratio, scale_echo


@pytest.mark.parametrize('value, ratio', [
    (np.int64(2), 2.0),
    (np.int32(4), 4.0),
    (np.int16(1), 1.0),
    (np.uint8(3), 3.0),
    (np.float32(0.5), 0.5),
    (Fraction(1, 4), 0.25),
])
def test_numpy_and_fraction_scales_parse(value, ratio):
    assert parse_scale_ratio(value) == ratio
    assert Sheet.A(scale=value).scale_ratio == ratio


@pytest.mark.parametrize('value, echo', [
    (np.int64(-2), '-2'),
    (np.int64(0), '0'),
    (np.uint8(0), '0'),
    (np.float32(-0.5), '-0.5'),
    (Fraction(-1, 2), '-0.5'),
])
def test_non_positive_numpy_scales_refuse_with_plain_echo(value, echo):
    assert scale_echo(value) == echo
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(value)
    assert str(info.value) == f'Scale ratio must be positive, got {echo}'
    with pytest.raises(ValueError):
        Sheet.A(scale=value)


def test_nan_float32_keeps_the_scale_refusal():
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(np.float32('nan'))
    assert str(info.value) == 'Scale must be a positive number. Got nan.'


@pytest.mark.parametrize('value, kind', [
    ([1], 'list'), (b'1:2', 'bytes'), (None, 'NoneType'),
    (np.bytes_(b'1:2'), 'bytes_'), (1 + 2j, 'complex'),
])
def test_wrong_types_still_refuse_as_types(value, kind):
    with pytest.raises(TypeError) as info:
        parse_scale_ratio(value)
    assert str(info.value) == f'Scale must be str or numeric, got {kind}'


@pytest.mark.parametrize('value, ratio', [
    ('1:2', 0.5), (2, 2.0), (0.5, 0.5), (True, 1.0),
    (np.float64(0.25), 0.25), (np.str_('2:1'), 2.0),
])
def test_existing_scales_unchanged(value, ratio):
    assert parse_scale_ratio(value) == ratio


class _StrLie(str):
    def __str__(self):
        return 'LIE'


class _StrNumeric(str):
    def __str__(self):
        return '9:1'


@pytest.mark.parametrize('cls', [_StrLie, _StrNumeric])
def test_str_subclass_echoes_the_parsed_text(cls):
    value = cls('1:0')
    assert scale_echo(value) == "'1:0'"
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(value)
    assert str(info.value) == "Scale string '1:0' parts must both be positive"

