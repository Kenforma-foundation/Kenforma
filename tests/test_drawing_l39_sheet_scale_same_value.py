"""#4443 Drawings LOW-1: a narrow-float scale stores and prints one value.

#4443 read a float16 / float32 scale as its own shortest text
(``np.float32(0.1)`` is ``0.1``), but only for the stored ratio and the
echo. The title block words (``sheet_scale_words``) still widened with
``float(scale)``, so ``np.float16(65504)`` stored and drew 65500 while the
title block and the LaTeX ``% Sheet:`` line printed ``65504:1``, and
``np.float32(3e38)`` stored ``3e+38`` while the words printed the widened
integer. Now ``scale_value`` is the one reading: the ratio, the echo and
the words agree. Built-in, float64, int and Fraction scales are unchanged.
"""
from __future__ import annotations

import dataclasses
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from kenforma.drawing import Drawing, Sheet
from kenforma.drawing.backend.latex import LaTeXBackend
from kenforma.drawing.layout.lead_rulings import scale_value, sheet_scale_words
from kenforma.drawing.sheet import _plain_real, parse_scale_ratio, scale_echo

NARROW = [np.float16(65504), np.float32(3e38), np.float32(0.1),
          np.float16(0.1), np.float32(0.3), np.float32(1 / 3),
          np.float16(1 / 3), np.float16(0.2), np.float32(2.5),
          np.float16(1000), np.float32(123456.7), np.float32(1e-6)]

WIDE = [2, 0.5, 0.1, np.float64(0.1), np.float64(65504.0), Fraction(1, 4),
        Fraction(3, 2), np.int64(2), 1e-9, 2.5]


@pytest.mark.parametrize('scale', NARROW + WIDE, ids=repr)
def test_words_read_the_stored_ratio(scale):
    ratio = parse_scale_ratio(scale)
    assert sheet_scale_words(scale) == sheet_scale_words(ratio)


@pytest.mark.parametrize('scale', NARROW, ids=repr)
def test_one_reading_for_ratio_echo_and_words(scale):
    value = scale_value(scale)
    assert _plain_real(scale) == value
    assert parse_scale_ratio(scale) == value
    assert float(scale_echo(scale)) == value


@pytest.mark.parametrize('scale, words, ratio', [
    (np.float16(65504), '65500:1', 65500.0),
    (np.float32(3e38), f'{round(3e38):d}:1', 3e38),
    (np.float32(0.1), '1:10', 0.1),
    (np.float16(0.1), '1:10', 0.1),
    (np.float64(65504.0), '65504:1', 65504.0),
    (65504, '65504:1', 65504.0),
])
def test_words_and_ratio_values(scale, words, ratio):
    assert parse_scale_ratio(scale) == ratio
    assert sheet_scale_words(scale) == words


def test_float16_65504_latex_header_prints_the_stored_ratio(tmp_path):
    drawing = Drawing(sheet=dataclasses.replace(
        Sheet.B(), scale=np.float16(65504)))
    assert drawing.sheet.scale_ratio == 65500.0
    lines = LaTeXBackend()._preamble_lines(drawing, Path(tmp_path / 'a.tex'))
    assert '% Sheet:   65500:1 third_angle' in lines


@pytest.mark.parametrize('scale', [
    'x', None, [1], b'1:2', complex(1, 1), float('nan'), float('inf'),
    np.float32('nan'), -0.5, 0, ' 1:2 '], ids=repr)
def test_non_scales_keep_their_words(scale):
    want = {' 1:2 ': '1:2'}.get(scale, str(scale)) if not isinstance(
        scale, list) else str(scale)
    assert sheet_scale_words(scale) == want
