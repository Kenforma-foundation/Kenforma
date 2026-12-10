"""l39_358: a typed scale that underflows to 0.0 gets the same
'Scale must be a positive number.' lead from Sheet / the API as from the
Sheet verb, and the verb hint leaves its examples unquoted
(#4362 UXC r861_ LOW-1 and LOW-2).

Before, ``Sheet.B(scale='1e-400')`` raised 'Scale ratio must be positive,
got 0.0' while the Scale field said 'Scale must be a positive number.'.
A typed zero keeps its older wording; only text that names a non-zero
number changes.
"""

from __future__ import annotations

import pytest

from kenforma.drawing import commands
from kenforma.drawing.sheet import SCALE_REFUSAL, Sheet, parse_scale_ratio

HINT = 'Type a ratio like 1:2 or a multiplier like 0.5.'

#: Text naming a non-zero number that float() reads as 0.0.
UNDERFLOW = ['1e-400', '-1e-400', ' 1E-400 ', '0.5e-400', '9e-999',
             '1e-400:1', '1:1e-400', '1e-400:1e-400']
#: Typed zeros keep their pre-existing sentences, byte for byte.
ZERO_WORDS = [
    ('0', 'Scale ratio must be positive, got 0.0'),
    ('0.0', 'Scale ratio must be positive, got 0.0'),
    ('0e5', 'Scale ratio must be positive, got 0.0'),
    ('0E5', 'Scale ratio must be positive, got 0.0'),
    ('-0', 'Scale ratio must be positive, got -0.0'),
    (0, 'Scale ratio must be positive, got 0'),
    ('0:1', "Scale string '0:1' parts must both be positive"),
    ('1:0e9', "Scale string '1:0e9' parts must both be positive"),
]


@pytest.mark.parametrize('bad', UNDERFLOW, ids=repr)
def test_parse_underflow_leads_with_scale_refusal(bad):
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(bad)
    assert str(info.value) == f'{SCALE_REFUSAL} Got {bad!r}.'


@pytest.mark.parametrize('bad', UNDERFLOW, ids=repr)
def test_sheet_underflow_matches_the_verb(bad):
    with pytest.raises(ValueError) as info:
        Sheet.B(scale=bad)
    assert str(info.value).startswith(SCALE_REFUSAL)
    result = commands._sheet('', None, None, {'size': 'B', 'scale': bad})
    assert isinstance(result, commands.Refusal), result
    assert result.message == f'{SCALE_REFUSAL} Got {bad!r}.'
    assert str(info.value) == result.message


@pytest.mark.parametrize('zero,words', ZERO_WORDS, ids=repr)
def test_typed_zero_keeps_its_wording(zero, words):
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(zero)
    assert str(info.value) == words


@pytest.mark.parametrize('good,value', [('1e-300', 1e-300), ('1:1e300', 1e-300),
                                        ('5:10', 0.5)], ids=repr)
def test_tiny_but_representable_scales_still_parse(good, value):
    assert parse_scale_ratio(good) == pytest.approx(value)


def test_verb_hint_leaves_examples_unquoted():
    result = commands._sheet('', None, None, {'size': 'A', 'scale': '1:inf'})
    assert isinstance(result, commands.Refusal), result
    assert result.hint == HINT
    assert "'" not in result.hint
