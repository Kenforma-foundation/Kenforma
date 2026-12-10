"""#4348 Lead 2 Q1: one formatter for a computed sheet scale.

A numeric sheet scale used to print three ways: ``0.8`` in the title
block (``str(sheet.scale)``), ``1:1.25`` in the fit warning, and ``4:5``
from ``scale_string_for_ratio``. These pins hold the title-block slot,
the placed title-block run and the fit-warning words to the same
ISO 5455 / ASME Y14.1 spelling (1 on one side when that reads
cleanly), and keep a string the author typed exactly as written.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.document import Drawing
from kenforma.drawing.layout.lead_rulings import sheet_scale_words
from kenforma.drawing.layout.title_block import (
    slots_for_drawing,
    title_block_ink_right,
    title_block_placed_runs,
    title_block_text_width_mm,
)
from kenforma.drawing.sheet import Sheet
from kenforma.ui.drawing_preview_controller import _scale_words

NUMERIC = [
    # Rule 1: n < 1 and 1/n has at most 2 decimals → 1:x.
    (0.8, '1:1.25'),
    (0.4, '1:2.5'),
    (0.5, '1:2'),
    # Rule 2: n > 1 and n has at most 2 decimals → x:1 (never 1:0.4).
    (2.5, '2.5:1'),
    (5, '5:1'),
    (2.0, '2:1'),
    # n == 1.
    (1.0, '1:1'),
    # Rule 3: reduced integer pair, not longer than the 1:x .4g fallback.
    (0.75, '3:4'),
    (0.3, '3:10'),
    # Rule 4 / LOW-1: long reduced pairs keep the .4g fallback.
    (0.0123, '1:81.3'),
    (1234.5678, '1235:1'),
    # LOW-2: relative guard rejects 2:8527; fallback is 1:4263.
    (0.00023456, '1:4263'),
]


@pytest.mark.parametrize('value, words', NUMERIC)
def test_a_number_reads_as_the_ruled_spelling(value, words):
    assert sheet_scale_words(value) == words
    assert sheet_scale_words(value, Sheet.B(scale=value)) == words


@pytest.mark.parametrize('typed', ['1:1.25', '1:2.5', '2.5:1', '0.8', '1:2'])
def test_a_typed_string_stays_as_written(typed):
    assert sheet_scale_words(typed) == typed
    sheet = Sheet.B(scale=typed)
    assert slots_for_drawing(Drawing(sheet=sheet))['scale'] == typed
    assert _scale_words(typed, sheet) == typed


@pytest.mark.parametrize('value, words', NUMERIC)
def test_the_title_block_slot_prints_the_ratio_not_the_float(value, words):
    sheet = Sheet.B(scale=value)
    assert slots_for_drawing(Drawing(sheet=sheet))['scale'] == words


def test_the_placed_title_block_run_reads_1_to_1_25():
    drawing = Drawing(sheet=Sheet.B(scale=0.8))
    texts = [run.text for run in title_block_placed_runs(drawing)]
    assert '1:1.25' in texts
    assert '0.8' not in texts


@pytest.mark.parametrize('value, words', NUMERIC)
def test_the_fit_warning_and_the_title_block_agree(value, words):
    sheet = Sheet.B(scale=value)
    assert _scale_words(value, sheet) == words
    assert _scale_words(value, sheet) == (
        slots_for_drawing(Drawing(sheet=sheet))['scale'])


@pytest.mark.parametrize('value, words', [
    # Too small for the 10000 denominator: kept as 1:x, never '0:1',
    # and the side is a whole number, never '1:1e+07' (#4354 UXC LOW 2).
    (1e-7, '1:10000000'),
])
def test_a_ratio_the_formatter_cannot_reduce_keeps_a_one_side(value, words):
    assert sheet_scale_words(value) == words


@pytest.mark.parametrize('bad', [float('inf'), float('nan'), -0.5, 0.0])
def test_a_number_that_is_not_a_scale_is_not_reworded(bad):
    assert sheet_scale_words(bad) == str(bad)


# #4354 UXC LOW 1: a padded typed string prints the same in the
# title-block slot, the placed run and the fit warning.
@pytest.mark.parametrize('typed, words', [
    (' 1:2 ', '1:2'),
    ('\t2:1\n', '2:1'),
    ('  1:1.25', '1:1.25'),
])
def test_a_padded_typed_string_is_stripped_everywhere(typed, words):
    assert sheet_scale_words(typed) == words
    sheet = Sheet.B(scale=typed)
    drawing = Drawing(sheet=sheet)
    assert slots_for_drawing(drawing)['scale'] == words
    assert words in [run.text for run in title_block_placed_runs(drawing)]
    assert _scale_words(typed, sheet) == words


# #4354 UXC LOW 2: from 1e4 up a side is a whole number. These used to
# read '1:1e+06', '1e+06:1', '1e+07:1', '1:3.333e+04', and 12345.678
# read '6172839:500'.
EXTREME = [
    (1e-6, '1:1000000'),
    (1e6, '1000000:1'),
    (1e7, '10000000:1'),
    (1e4, '10000:1'),
    (1e-4, '1:10000'),
    (12345.678, '12346:1'),
    # Two-decimal, but the 1e4 whole-number cutoff takes priority
    # (UXC accepted this rounding; kills a 1e5-cutoff mutant).
    (12345.67, '12346:1'),
    (3e-5, '1:33333'),
    # Just under the line keeps its decimals.
    (9999.25, '9999.25:1'),
    (1 / 9999.5, '1:9999.5'),
    # .4g would print 1e+04; take the whole-number path (Drawings LOW-1).
    (9999.567, '10000:1'),
    (1 / 9999.567, '1:10000'),
]


@pytest.mark.parametrize('value, words', EXTREME)
def test_a_side_of_ten_thousand_or_more_is_a_whole_number(value, words):
    assert sheet_scale_words(value) == words
    assert 'e' not in sheet_scale_words(value)
    sheet = Sheet.B(scale=value)
    assert slots_for_drawing(Drawing(sheet=sheet))['scale'] == words
    assert _scale_words(value, sheet) == words


# C/D/E moved to tests/test_drawing_l39_scale_floor_cde.py: their SCALE
# floor is 3.0 mm (Andrew, 2026-11-24 ~15:35 CT), so the extreme
# rows there sit on the warn side.
@pytest.mark.parametrize('factory', ['A4', 'A3', 'B'])
@pytest.mark.parametrize('value', [1e-7, 1e7, 1e-6, 12345.678])
def test_a_whole_number_scale_fits_its_cell(factory, value):
    drawing = Drawing(sheet=getattr(Sheet, factory)(scale=value))
    words = sheet_scale_words(value)
    runs = [r for r in title_block_placed_runs(drawing) if r.key == 'scale']
    assert [r.text for r in runs] == [words]
    run = runs[0]
    # overflow=True is only set for identifier keys; SCALE logs
    # unwrapped and keeps overflow=False. Measure ink vs the 22 mm
    # SCALE cell budget instead (Drawings LOW-3 / QA2 FU-3).
    budget = title_block_ink_right(run.cell[2]) - run.x
    ink = title_block_text_width_mm(
        run.text, run.size_mm, capital=run.capital, bold=run.bold)
    assert ink <= budget
    assert budget == pytest.approx(22.0)
    assert run.size_mm >= 2.5


# QA2 A1 / Drawings LOW-2: a positive finite scale whose reciprocal
# is inf used to raise OverflowError from round(inf). The formatter
# keeps main's 1:inf spelling and does not raise. l39_350 (#4358 QA2
# LOW): Sheet now refuses such a scale where it is set, so it never
# reaches the title-block slot.
@pytest.mark.parametrize('value', [5e-324, 1e-320, 5e-309])
def test_a_subnormal_scale_keeps_inf_and_does_not_raise(value):
    words = '1:inf'
    assert sheet_scale_words(value) == words
    assert _scale_words(value, Sheet.B()) == words
    with pytest.raises(ValueError, match='Scale must be a positive number'):
        Sheet.B(scale=value)
