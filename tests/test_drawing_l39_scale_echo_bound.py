"""#4385 Drawings N1 + N2: form hint once, typed scale echo cut to 24.

N1: when the forwarded form sentence already says 'ratio like 1:2', the
Sheet verb hint is 'A plain number is a multiplier, like 0.5.' Other
refusals keep the shared hint.

N2: sheet.scale_echo cuts a typed scale longer than SCALE_ECHO_MAX (24)
to 23 characters plus an ellipsis, then repr. Every Scale refusal in
sheet.py, the Sheet verb, and the view-scale wrapper uses that helper,
so a pasted paragraph cannot push the status line off screen.

Qt-free; no display marker, no widget grabs.

=====  ===========================================  =====================
id     mutant                                       killed by
=====  ===========================================  =====================
M1     SCALE_ECHO_MAX not applied (repr)            test_scale_echo_cuts_*
                                                    test_parser_echoes_*
                                                    test_sheet_verb_long_*
M2     cut at 24 without ellipsis                   test_scale_echo_cuts_*
M3     commands startswith keeps full repr          test_sheet_verb_long_*
M4     _abc check keeps repr (echoed twice)         test_view_long_scale_*
M5     N1 hint always shared                        test_form_refusal_names_*
M6     N1 hint on every refusal                     test_parts_refusal_keeps_*
=====  ===========================================  =====================
"""

from __future__ import annotations

import pytest

from kenforma.drawing import commands
from kenforma.drawing._abc import View
from kenforma.drawing.sheet import (
    SCALE_ECHO_MAX, SCALE_REFUSAL, parse_scale_ratio, scale_echo)

FORM = 'must be a ratio like 1:2 or a number'
FORM_HINT = 'A plain number is a multiplier, like 0.5.'
SHARED_HINT = 'Type a ratio like 1:2 or a multiplier like 0.5.'
ELLIPSIS = '\u2026'

LONG_TYPED = [
    ('form', 'x' * 200),
    ('parts-numeric-den', '1:' + 'x' * 198),
    ('two-colons', '1:2:' + '3' * 196),
    ('parts-numeric-num', 'x' * 200 + ':1'),
    ('parts-positive', '-' + '1' * 199 + ':1'),
]


def _verb(scale):
    return commands._sheet('', None, None, {'size': 'B', 'scale': scale})


class _V(View):
    """The smallest View: nothing here projects anything."""

    def __init__(self, scale):
        self.part = None
        self.pos = (0.0, 0.0)
        self.scale = scale

    def endpoint(self, geom_ref, at='center'):
        raise NotImplementedError


def test_scale_echo_keeps_a_24_char_string_whole():
    text = 'a' * 24
    assert SCALE_ECHO_MAX == 24
    assert len(text) == SCALE_ECHO_MAX
    assert scale_echo(text) == repr(text)
    assert ELLIPSIS not in scale_echo(text)


def test_scale_echo_cuts_a_25_char_string():
    text = 'a' * 25
    cut = 'a' * 23 + ELLIPSIS
    assert len(cut) == SCALE_ECHO_MAX
    assert scale_echo(text) == repr(cut)
    assert scale_echo(text) != repr(text)
    assert scale_echo(text) != repr(text[:24])


@pytest.mark.parametrize('value', [0.5, 2, True], ids=repr)
def test_scale_echo_non_str_is_plain_repr(value):
    assert scale_echo(value) == repr(value)
    assert ELLIPSIS not in scale_echo(value)


@pytest.mark.parametrize('value', [v for _id, v in LONG_TYPED],
                         ids=[i for i, _v in LONG_TYPED])
def test_parser_echoes_the_cut_value_not_the_typed_text(value):
    echo = scale_echo(value)
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(value)
    text = str(info.value)
    assert echo in text
    assert value not in text


def test_sheet_verb_long_typed_scale_is_bounded():
    forty = _verb('x' * 40)
    four_hundred = _verb('x' * 400)
    assert isinstance(forty, commands.Refusal), forty
    assert isinstance(four_hundred, commands.Refusal), four_hundred
    line40 = f'{forty.message} {forty.hint}'
    line400 = f'{four_hundred.message} {four_hundred.hint}'
    assert len(line40) == len(line400)
    assert len(line40) <= 120
    echo = scale_echo('x' * 40)
    assert echo == scale_echo('x' * 400)
    # startswith must use the cut echo; a full-repr match falls through
    # to the SCALE_REFUSAL lead (M3).
    assert forty.message == f'Scale string {echo} {FORM}.'
    assert four_hundred.message == forty.message
    assert forty.hint == FORM_HINT
    assert SCALE_REFUSAL not in forty.message


def test_form_refusal_names_the_ratio_once():
    result = _verb('abc')
    assert isinstance(result, commands.Refusal), result
    line = f'{result.message} {result.hint}'
    assert line.count('ratio like 1:2') == 1
    assert result.hint == FORM_HINT
    assert result.message == f"Scale string 'abc' {FORM}."


def test_parts_refusal_keeps_the_shared_hint():
    result = _verb('1:0')
    assert isinstance(result, commands.Refusal), result
    assert result.hint == SHARED_HINT
    assert 'ratio like 1:2' not in result.message
    assert result.message == (
        "Scale string '1:0' parts must both be positive.")


def test_view_long_scale_echoes_the_cut_value_once():
    value = 'x' * 200
    echo = scale_echo(value)
    with pytest.raises(ValueError) as info:
        _V(value)._normalise_scale()
    text = str(info.value)
    assert text.count(echo) == 1
    assert value not in text
    assert text.startswith(
        "A view's scale is either a ratio string like '1:2'")
    assert f'Scale string {echo} {FORM}' in text


def test_written_body_keeps_the_full_typed_scale():
    typed = '1:' + '9' * 60
    result = _verb(typed)
    assert not isinstance(result, commands.Refusal), result
    body, summary = result
    assert f'_Sheet.B(scale={typed!r})' in body
    assert typed in body
    assert ELLIPSIS not in body
    assert summary == 'Set the sheet size and scale.'
