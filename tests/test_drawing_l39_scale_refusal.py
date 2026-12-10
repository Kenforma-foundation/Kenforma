"""l39_350: a sheet scale that is not a usable number is refused where
it is set (#4358 QA2 LOW / Planner r851_ MEDIUM follow-up).

Before, ``parse_scale_ratio`` returned NaN, inf or 0.0 for
``float('nan')``, ``'inf'``, ``'1:inf'``, ``'1e200:1e-200'`` and so on,
``Sheet`` accepted them, and the Sheet verb wrote them into the source.
Now each one raises ``ValueError`` led by 'Scale must be a positive
number.' and the verb refuses with that line before writing.
"""

from __future__ import annotations

import pytest

from kenforma.drawing import commands
from kenforma.drawing.sheet import (
    SCALE_REFUSAL, Sheet, parse_scale_ratio, scale_echo)

NAN = float('nan')
INF = float('inf')

#: Values main accepted and that now raise.
NEWLY_REFUSED = [
    NAN, INF, 'nan', 'inf', 'Infinity', '1:inf', 'inf:1', 'nan:1', '1:nan',
    '1e-200:1e200', '1e200:1e-200', '1e308:1e-308', 5e-324, 1e-320,
    5e-309, 10 ** 400,
]
#: Values main already refused; the verb now refuses them before writing.
ALREADY_REFUSED = [0, -1, -INF, '0:1', '1:0', '-1:2', '1e-400:1', 'abc',
                   '1:2:3']
GOOD = [('1:2', 0.5), (0.5, 0.5), ('2', 2.0), ('2:1', 2.0),
        (1e-308, 1e-308), ('1:1e308', 1e-308), ('1e-9', 1e-9)]


def test_refusal_copy():
    assert SCALE_REFUSAL == 'Scale must be a positive number.'


@pytest.mark.parametrize('bad', NEWLY_REFUSED, ids=repr)
def test_parse_refuses_unusable_scale(bad):
    with pytest.raises(ValueError, match=r'^Scale must be a positive number\.'):
        parse_scale_ratio(bad)


@pytest.mark.parametrize('bad', NEWLY_REFUSED, ids=repr)
def test_sheet_refuses_unusable_scale(bad):
    with pytest.raises(ValueError, match='Scale must be a positive number'):
        Sheet.A(scale=bad)


@pytest.mark.parametrize('bad', ALREADY_REFUSED, ids=repr)
def test_existing_refusals_unchanged(bad):
    with pytest.raises(ValueError):
        parse_scale_ratio(bad)


@pytest.mark.parametrize('good,value', GOOD, ids=repr)
def test_usable_scales_unchanged(good, value):
    assert parse_scale_ratio(good) == pytest.approx(value)
    Sheet.A(scale=good)


@pytest.mark.parametrize('bad', NEWLY_REFUSED + ALREADY_REFUSED + [True],
                         ids=repr)
def test_sheet_verb_refuses_before_writing(bad):
    result = commands._sheet('', None, None, {'size': 'A', 'scale': bad})
    assert isinstance(result, commands.Refusal), result
    echo = scale_echo(str(bad))
    if str(bad) in ('0:1', '1:0', '-1:2', 'abc', '1:2:3', 'True'):
        # A ratio-string reason is used as-is (#4377 UXC LOW).
        assert result.message.startswith(f'Scale string {echo} ')
    else:
        assert result.message == f'{SCALE_REFUSAL} Got {echo}.'
    if 'ratio like 1:2' in result.message:
        # Form sentence already names the ratio (#4385 Drawings N1).
        assert result.hint == 'A plain number is a multiplier, like 0.5.'
    else:
        assert result.hint == (
            'Type a ratio like 1:2 or a multiplier like 0.5.')


@pytest.mark.parametrize('good', ['1:2', 0.5, '2:1', '1e-9'], ids=repr)
def test_sheet_verb_still_writes_a_usable_scale(good):
    result = commands._sheet('', None, None, {'size': 'B', 'scale': good})
    assert not isinstance(result, commands.Refusal), result
    body, summary = result
    assert f'_Sheet.B(scale={str(good)!r})' in body
    assert summary == 'Set the sheet size and scale.'


def test_unknown_size_still_wins():
    result = commands._sheet('', None, None, {'size': 'Q', 'scale': 'inf'})
    assert result.message == "Unknown sheet size 'Q'."
