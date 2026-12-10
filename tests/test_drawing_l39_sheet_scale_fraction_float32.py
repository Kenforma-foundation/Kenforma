"""#4433 follow-ups: Fraction extremes, float32 echo, SCALE text in metadata.

Value pins for the l39_427 bundle (Drawings LOW-1/LOW-2/NOTE-1/NOTE-2 and
UXC LOW on #4433):

* ``Fraction(10**400)`` refuses with the SCALE_REFUSAL ValueError and an
  exact, cut echo instead of a bare OverflowError.
* ``Fraction(1, 10**400)`` is positive: it refuses like ``5e-324`` with its
  true value, never "got 0.0".
* ``np.float32(0.1)`` parses and echoes as 0.1, not its float64 widening.
* The LaTeX header comment prints the same SCALE text as the title block
  (``sheet_scale_words``). SVG ``<desc>`` and PDF Subject follow once
  #4098 and #4088 (which hold svg.py and pdf.py) are closed.
"""
from __future__ import annotations

import dataclasses
import re
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from kenforma.drawing import Drawing, Sheet
from kenforma.drawing.backend.latex import LaTeXBackend
from kenforma.drawing.layout.lead_rulings import sheet_scale_words
from kenforma.drawing.sheet import (
    SCALE_ECHO_MAX,
    SCALE_REFUSAL,
    parse_scale_ratio,
    scale_echo,
)

HUGE = Fraction(10 ** 400)
TINY = Fraction(1, 10 ** 400)


def test_huge_fraction_refuses_with_value_error_and_cut_echo():
    echo = scale_echo(HUGE)
    # Same head-and-ellipsis echo as the builtin int 10**400.
    assert echo == scale_echo(10 ** 400)
    assert echo == '1' + '0' * (SCALE_ECHO_MAX) + '\u2026'
    with pytest.raises(ValueError) as err:
        parse_scale_ratio(HUGE)
    assert str(err.value) == f'{SCALE_REFUSAL} Got {echo}.'


def test_tiny_positive_fraction_refuses_like_denormal_with_true_value():
    echo = scale_echo(TINY)
    assert echo == '1/1' + '0' * (SCALE_ECHO_MAX - 2) + '\u2026'
    with pytest.raises(ValueError) as err:
        parse_scale_ratio(TINY)
    assert str(err.value) == f'{SCALE_REFUSAL} Got {echo}.'
    assert 'got 0.0' not in str(err.value)


def test_tiny_negative_fraction_says_positive_with_true_value():
    echo = scale_echo(-TINY)
    assert echo.startswith('-1/1000')
    with pytest.raises(ValueError) as err:
        parse_scale_ratio(-TINY)
    assert str(err.value) == f'Scale ratio must be positive, got {echo}'


@pytest.mark.parametrize('value, ratio, echo', [
    (np.float32(0.1), 0.1, '0.1'),
    (np.float32(0.3), 0.3, '0.3'),
    (np.float16(0.1), 0.1, '0.1'),
    (np.float32(0.5), 0.5, '0.5'),
    (np.float64(0.1), 0.1, '0.1'),
    (Fraction(1, 4), 0.25, '0.25'),
    (0.1, 0.1, '0.1'),
])
def test_narrow_floats_parse_and_echo_at_their_own_precision(value, ratio,
                                                             echo):
    assert parse_scale_ratio(value) == ratio
    assert scale_echo(value) == echo


def test_negative_float32_refusal_echo_is_not_widened():
    with pytest.raises(ValueError) as err:
        parse_scale_ratio(np.float32(-0.1))
    assert str(err.value) == 'Scale ratio must be positive, got -0.1'


def test_float32_nan_still_refused():
    with pytest.raises(ValueError) as err:
        parse_scale_ratio(np.float32('nan'))
    assert str(err.value) == f'{SCALE_REFUSAL} Got nan.'


class _StrLie(str):
    def __str__(self):
        return 'LIE'


_SCALES = [Fraction(1, 4), np.float32(0.1), 0.5, 2, '1:2', _StrLie('1:5')]


def _drawing(scale):
    return Drawing(sheet=dataclasses.replace(Sheet.B(), scale=scale))


@pytest.mark.parametrize('scale', _SCALES, ids=repr)
def test_latex_header_prints_title_block_scale(scale, tmp_path):
    drawing = _drawing(scale)
    words = sheet_scale_words(drawing.sheet.scale, drawing.sheet)
    lines = LaTeXBackend()._preamble_lines(drawing, Path(tmp_path / 'a.tex'))
    assert f'% Sheet:   {words} third_angle' in lines


def test_metadata_words_values():
    assert [sheet_scale_words(s) for s in _SCALES] == [
        '1:4', '1:10', '1:2', '2:1', '1:2', '1:5']
