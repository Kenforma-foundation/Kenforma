"""#4377 follow-ups: the Sheet verb uses the ratio-string sentence, and a
view's typed numeric string keeps its echo.

UXC uxc-4377-5566c5a4.md LOW 1: "commands.py:2358-2363 swallows every
ValueError / TypeError and always returns {SCALE_REFUSAL} Got
{str(scale)!r}., so '1e-400:0', '0:1e-400' and '1e-400:-1' show Scale
must be a positive number. Got '…'. on the status bar while
parse_scale_ratio / Sheet.B raise Scale string '…' parts must both be
positive." The verb now uses the parser's sentence (plus a full stop)
whenever it starts with "Scale string '<typed>' ", so it still quotes
what was typed. Every other refusal keeps the generic lead.

Drawings drawings-4377-5566c5a4.md LOW-1 (mutant M6 survived): nothing
pinned that a typed numeric string the parser re-prints as a float keeps
the view wrapper's "; got '0'" echo next to "got 0.0".
"""

from __future__ import annotations

import pytest

from kenforma.drawing import commands
from kenforma.drawing._abc import View
from kenforma.drawing.sheet import SCALE_REFUSAL, Sheet

HINT = 'Type a ratio like 1:2 or a multiplier like 0.5.'
FORM_HINT = 'A plain number is a multiplier, like 0.5.'
VIEW = ("A view's scale is either a ratio string like '1:2' — the form "
        'Sheet takes — or a multiplier like 0.5')

RATIO_REASON = [
    ('1e-400:0', "Scale string '1e-400:0' parts must both be positive."),
    ('0:1e-400', "Scale string '0:1e-400' parts must both be positive."),
    ('1e-400:-1', "Scale string '1e-400:-1' parts must both be positive."),
    ('1:0', "Scale string '1:0' parts must both be positive."),
    ('-1:2', "Scale string '-1:2' parts must both be positive."),
    ('1:2:3', "Scale string '1:2:3' must contain exactly one colon."),
    ('a:b', "Scale string 'a:b' parts must be numeric."),
    ('abc', "Scale string 'abc' must be a ratio like 1:2 or a number."),
]


def _verb(scale):
    return commands._sheet('', None, None, {'size': 'B', 'scale': scale})


@pytest.mark.parametrize('typed,message', RATIO_REASON, ids=repr)
def test_verb_uses_the_ratio_string_sentence(typed, message):
    result = _verb(typed)
    assert isinstance(result, commands.Refusal), result
    assert result.message == message
    # Form sentence already names the ratio; the hint only says what a
    # plain number means (#4385 Drawings N1). Other ratio reasons keep
    # the shared hint.
    assert result.hint == (FORM_HINT if 'ratio like 1:2' in message
                           else HINT)
    assert result.message.count(repr(typed)) == 1


@pytest.mark.parametrize('typed,message', RATIO_REASON, ids=repr)
def test_verb_sentence_is_the_api_sentence(typed, message):
    with pytest.raises(ValueError) as info:
        Sheet.B(scale=typed)
    assert _verb(typed).message == f'{info.value}.'


@pytest.mark.parametrize('typed', ['1e-400', '1:inf', 'inf', '0', '-1',
                                   '1e-400:1', 0, -1.5, float('nan')],
                         ids=repr)
def test_other_refusals_keep_the_generic_lead(typed):
    result = _verb(typed)
    assert isinstance(result, commands.Refusal), result
    assert result.message == f'{SCALE_REFUSAL} Got {str(typed)!r}.'
    assert result.hint == HINT


def test_status_line_reads_as_two_sentences():
    result = _verb('1e-400:0')
    assert f'{result.message} {result.hint}' == (
        "Scale string '1e-400:0' parts must both be positive. "
        'Type a ratio like 1:2 or a multiplier like 0.5.')


@pytest.mark.parametrize('good', ['1:2', 0.5, '2:1', '1e-9'], ids=repr)
def test_usable_scales_still_write(good):
    result = _verb(good)
    assert not isinstance(result, commands.Refusal), result


class _V(View):
    """The smallest View: nothing here projects anything."""

    def __init__(self, scale):
        self.part = None
        self.pos = (0.0, 0.0)
        self.scale = scale

    def endpoint(self, geom_ref, at='center'):
        raise NotImplementedError


@pytest.mark.parametrize('typed,reason', [
    ('0', 'Scale ratio must be positive, got 0.0'),
    ('-1', 'Scale ratio must be positive, got -1.0'),
    ('0.0', 'Scale ratio must be positive, got 0.0'),
], ids=repr)
def test_view_typed_number_string_keeps_its_echo(typed, reason):
    # The parser re-prints the float (got 0.0), not what was typed, so
    # the wrapper's "; got '0'" is the only echo of the typed text.
    with pytest.raises(ValueError) as info:
        _V(typed)._normalise_scale()
    assert str(info.value) == f"{VIEW}; got {typed!r}. {reason}"
