"""#4392 Drawings NOTE-1 / NOTE-2: the scale echo is bounded after repr.

NOTE-1: SCALE_ECHO_MAX cut characters before ``repr``, so escapes grew
the echo (24 x '\\x00' gave a 191-character Sheet verb line). The echo
is now at most SCALE_ECHO_MAX + 2 characters with quotes and escapes.

NOTE-2: a non-str value was never cut, so ``parse_scale_ratio(10**400)``
and the view-scale wrapper echoed all 401 digits. A long ``repr`` now
shows its head and an ellipsis.

Qt-free; no display marker.

=====  ===========================================  =====================
id     mutant                                       killed by
=====  ===========================================  =====================
M1     cut on characters only (no repr bound)       test_escaped_*
                                                    test_sheet_verb_escaped_*
M2     non-str repr never cut                       test_long_int_*
                                                    test_view_long_int_*
M3     int path 'got {scale}' left raw              test_negative_long_int_*
M4     short plain string cut anyway                test_plain_24_*
=====  ===========================================  =====================
"""

from __future__ import annotations

import pytest

from kenforma.drawing import commands
from kenforma.drawing._abc import View
from kenforma.drawing.sheet import (
    SCALE_ECHO_MAX, SCALE_REFUSAL, parse_scale_ratio, scale_echo)

ELLIPSIS = '\u2026'
LIMIT = SCALE_ECHO_MAX + 2
ESCAPED = [
    ('nul24', '\x00' * 24),
    ('tab13', '\t' * 13),
    ('newlines', '1:\n2\n3\n4\n5\n6\n7\n8\n9\n0\n1'),
    ('backslash', '\\' * 20),
    ('both-quotes', '\'"' * 12),
]


def _verb(scale):
    return commands._sheet('', None, None, {'size': 'B', 'scale': scale})


class _V(View):
    """The smallest View: nothing here projects anything."""

    def __init__(self, scale):
        self.name = 'V'
        self.pos = (0.0, 0.0)
        self.scale = scale

    def endpoint(self, geom_ref, at='center'):
        raise NotImplementedError


def test_plain_24_char_string_is_whole():
    text = 'a' * SCALE_ECHO_MAX
    assert scale_echo(text) == repr(text)
    assert len(scale_echo(text)) == LIMIT


@pytest.mark.parametrize('value', [v for _i, v in ESCAPED],
                         ids=[i for i, _v in ESCAPED])
def test_escaped_string_echo_fits_after_repr(value):
    echo = scale_echo(value)
    assert len(repr(value)) > LIMIT
    assert len(echo) <= LIMIT, echo
    assert echo.endswith(ELLIPSIS + "'") or echo.endswith(ELLIPSIS + '"')
    # The echo is the repr of a head of what was typed.
    shown = echo[1:-2].encode().decode('unicode_escape')
    assert value.startswith(shown), (value, shown)


@pytest.mark.parametrize('value', [v for _i, v in ESCAPED],
                         ids=[i for i, _v in ESCAPED])
def test_sheet_verb_escaped_scale_is_bounded(value):
    result = _verb(value)
    assert isinstance(result, commands.Refusal), result
    echo = scale_echo(value)
    assert echo in result.message
    assert repr(value) not in result.message
    assert len(f'{result.message} {result.hint}') <= 120


@pytest.mark.parametrize('value', [10 ** 400, -(10 ** 400), 2 ** 2000])
def test_long_int_echo_is_cut(value):
    echo = scale_echo(value)
    assert len(echo) == LIMIT
    assert echo == repr(value)[:LIMIT - 1] + ELLIPSIS


def test_long_int_parse_refusal_is_bounded():
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(10 ** 400)
    assert str(info.value) == (
        f'{SCALE_REFUSAL} Got {scale_echo(10 ** 400)}.')
    assert len(str(info.value)) < 80


def test_negative_long_int_refusal_is_bounded():
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(-(10 ** 400))
    assert str(info.value) == (
        f'Scale ratio must be positive, got {scale_echo(-(10 ** 400))}')
    assert len(str(info.value)) < 80


def test_short_numbers_keep_their_repr():
    for value in (0.5, 2, -1, True, 1e-308):
        assert scale_echo(value) == repr(value)
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(-1)
    assert str(info.value) == 'Scale ratio must be positive, got -1'


def test_view_long_int_echoes_once_and_bounded():
    value = 10 ** 400
    echo = scale_echo(value)
    with pytest.raises(ValueError) as info:
        _V(value)._normalise_scale()
    text = str(info.value)
    assert text.count(echo) == 1
    assert str(value) not in text
    assert len(text) < 220
