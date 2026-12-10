"""#4383 UXC FU-1: the scale form sentence leads with the example.

UXC uxc-4383-c6e6945a.md follow-up 1 (LOW): the Sheet verb status for a
typed 'abc' is "Scale string 'abc' must be in the form
"numerator:denominator" or a numeric value. Type a ratio like 1:2 or a
multiplier like 0.5." (132 characters); at 26 px in a 1400x900 window
the hint tail "or a multiplier like 0.5." is clipped. UXC's fix: shorten
the parser sentence on both surfaces to "Scale string 'abc' must be a
ratio like 1:2 or a number." Shortening the verb only would reopen the
API/verb wording split #4383 closed, so the parser sentence changes and
the verb keeps forwarding it.
"""

from __future__ import annotations

import pytest

from kenforma.drawing import commands
from kenforma.drawing.sheet import Sheet, parse_scale_ratio

HINT = 'A plain number is a multiplier, like 0.5.'
FORM = 'must be a ratio like 1:2 or a number'
# UXC r890_: the old 'abc' line was 132 characters (advance 1689 px vs
# 1390 visible at 26 px / 1400); the proposed line is about 1298 px and
# fits. The longest #4377 parts line ('1e-400:-1', 103 characters) fits
# too. Pin the shorter line to within a few characters of that.
OLD_ABC_LINE_LEN = 132
MAX_FORM_LINE_LEN = 106

NOT_A_NUMBER = ['abc', 'True', 'nonsense', 'one to two', '']


def _verb(scale):
    return commands._sheet('', None, None, {'size': 'B', 'scale': scale})


@pytest.mark.parametrize('typed', NOT_A_NUMBER, ids=repr)
def test_parser_leads_with_the_example(typed):
    with pytest.raises(ValueError) as info:
        parse_scale_ratio(typed)
    assert str(info.value) == f'Scale string {typed!r} {FORM}'


@pytest.mark.parametrize('typed', NOT_A_NUMBER, ids=repr)
def test_sheet_api_says_the_same(typed):
    with pytest.raises(ValueError) as info:
        Sheet.B(scale=typed)
    assert str(info.value) == f'Scale string {typed!r} {FORM}'


@pytest.mark.parametrize('typed', NOT_A_NUMBER, ids=repr)
def test_verb_status_line(typed):
    result = _verb(typed)
    assert isinstance(result, commands.Refusal), result
    assert result.message == f'Scale string {typed!r} {FORM}.'
    assert result.hint == HINT
    assert result.message.count(repr(typed)) == 1
    assert '..' not in result.message


@pytest.mark.parametrize('typed', ['abc', 'True'], ids=repr)
def test_form_line_is_about_as_short_as_the_parts_lines(typed):
    result = _verb(typed)
    line = f'{result.message} {result.hint}'
    assert line == f'Scale string {typed!r} {FORM}. {HINT}'
    assert len(line) <= MAX_FORM_LINE_LEN < OLD_ABC_LINE_LEN, (
        len(line), line)


def test_the_old_formal_wording_is_gone():
    result = _verb('abc')
    for word in ('numerator', 'denominator', 'in the form',
                 'numeric value'):
        assert word not in result.message
