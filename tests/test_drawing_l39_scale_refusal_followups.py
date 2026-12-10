"""
tests/test_drawing_l39_scale_refusal_followups.py
=================================================
#4370 (l39_358) QA2 LOW follow-ups (PASS comment 7155239442):

* FU-1: a ratio with one underflow side and one side typed as zero or
  negative (``'1e-400:0'``, ``'0:1e-400'``) keeps the specific
  'parts must both be positive' sentence; an underflow beside a
  positive side keeps the SCALE_REFUSAL lead.
* FU-2: the view-scale wrapper in ``kenforma/drawing/_abc.py`` echoes
  the value once. When the parser's reason already names it
  (``... Got '1e-400'.``), the wrapper's own '; got ...' is dropped.
* FU-3 (UXC r874_ LOW 2): the Sheet verb's status line echoes what
  was typed, ``Scale must be a positive number. Got '1e-400'.``, the
  same sentence ``Sheet.B(scale='1e-400')`` raises.

Qt-free; no display marker, no widget grabs.

=====  ===========================================  =====================
id     mutant                                       killed by
=====  ===========================================  =====================
M1     underflow checked before the typed-zero side  test_typed_zero_side_*
M2     typed-zero check ignores the underflow test   test_underflow_beside_*
M3     wrapper always appends '; got ...'            test_view_*_once
M4     wrapper never appends '; got ...'             test_view_type_error_*
M5     verb message without the Got echo             test_verb_echo*
=====  ===========================================  =====================
"""

from __future__ import annotations

import pytest

from kenforma.drawing import commands
from kenforma.drawing._abc import View
from kenforma.drawing.sheet import Sheet, parse_scale_ratio

LEAD = 'Scale must be a positive number.'
HINT = 'Type a ratio like 1:2 or a multiplier like 0.5.'
VIEW = ("A view's scale is either a ratio string like '1:2' — the form "
        'Sheet takes — or a multiplier like 0.5')

#: One side underflows, the other is typed as zero or negative.
TYPED_ZERO_SIDE = ['1e-400:0', '0:1e-400', '1e-400:-1', '-1:1e-400',
                   '1e-400:0e9', '-1e-400:0', '0.0:9e-999']
#: One side underflows, the other is a usable positive number.
UNDERFLOW_BESIDE_POSITIVE = ['1e-400:1', '1:1e-400', '-1e-400:1',
                             '1e-400:1e-400']


@pytest.mark.parametrize('bad', TYPED_ZERO_SIDE, ids=repr)
def test_typed_zero_side_keeps_the_parts_sentence(bad):
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(bad)
    assert str(info.value) == f'Scale string {bad!r} parts must both be positive'


@pytest.mark.parametrize('bad', TYPED_ZERO_SIDE, ids=repr)
def test_typed_zero_side_is_still_refused_by_sheet_and_verb(bad):
    with pytest.raises(ValueError, match='parts must both be positive'):
        Sheet.B(scale=bad)
    result = commands._sheet('', None, None, {'size': 'B', 'scale': bad})
    assert isinstance(result, commands.Refusal), result


@pytest.mark.parametrize('bad', UNDERFLOW_BESIDE_POSITIVE, ids=repr)
def test_underflow_beside_a_positive_side_keeps_the_lead(bad):
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(bad)
    assert str(info.value) == f'{LEAD} Got {bad!r}.'


@pytest.mark.parametrize('typed', ['1e-400', '0', '1:inf', ' 1E-400 ',
                                   '1e-400:1'], ids=repr)
def test_verb_echoes_what_was_typed(typed):
    result = commands._sheet('', None, None, {'size': 'A', 'scale': typed})
    assert isinstance(result, commands.Refusal), result
    assert result.message == f'{LEAD} Got {typed!r}.'
    assert result.hint == HINT


@pytest.mark.parametrize('typed', ['1e-400', '1:inf', 'inf', '1e200:1e-200',
                                   '-1e-400'], ids=repr)
def test_verb_echo_matches_the_api_sentence(typed):
    with pytest.raises(ValueError) as info:
        Sheet.B(scale=typed)
    result = commands._sheet('', None, None, {'size': 'B', 'scale': typed})
    assert isinstance(result, commands.Refusal), result
    assert result.message == str(info.value)


def test_verb_echo_literal():
    result = commands._sheet('', None, None, {'size': 'A', 'scale': '1e-400'})
    assert result.message == "Scale must be a positive number. Got '1e-400'."


class _V(View):
    """The smallest View: nothing here projects anything."""

    def __init__(self, scale):
        self.part = None
        self.pos = (0.0, 0.0)
        self.scale = scale

    def endpoint(self, geom_ref, at='center'):
        raise NotImplementedError


def _view(scale):
    return _V(scale)


@pytest.mark.parametrize('bad,reason', [
    ('1e-400', "Scale must be a positive number. Got '1e-400'."),
    ('1:inf', "Scale must be a positive number. Got '1:inf'."),
    ('1:0', "Scale string '1:0' parts must both be positive"),
    ('nonsense', "Scale string 'nonsense' must be a ratio like 1:2 "
                 'or a number'),
], ids=repr)
def test_view_names_the_value_once(bad, reason):
    with pytest.raises(ValueError) as info:
        _view(bad)._normalise_scale()
    assert str(info.value) == f'{VIEW}. {reason}'
    assert str(info.value).count(repr(bad)) == 1


@pytest.mark.parametrize('bad,reason', [
    (0, 'Scale ratio must be positive, got 0'),
    (-1, 'Scale ratio must be positive, got -1'),
    (5e-324, 'Scale must be a positive number. Got 5e-324.'),
], ids=repr)
def test_view_number_named_by_the_reason_once(bad, reason):
    with pytest.raises(ValueError) as info:
        _view(bad)._normalise_scale()
    assert str(info.value) == f'{VIEW}. {reason}'


def test_view_type_error_keeps_its_got():
    with pytest.raises(TypeError) as info:
        _view([1, 2])._normalise_scale()
    assert str(info.value) == (f'{VIEW}; got [1, 2]. '
                               'Scale must be str or numeric, got list')


def test_view_wrapper_keeps_the_quoted_ratio():
    # A view scale is a Python argument, so the API sentence keeps the
    # quoted string literal '1:2' (pinned in test_drawing_view_scale.py).
    with pytest.raises(ValueError) as info:
        _view('1e-400')._normalise_scale()
    assert "'1:2'" in str(info.value)
