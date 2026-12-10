"""#4358 follow-up: the title-block SCALE value floor on C/D/E sheets.

Andrew, 2026-11-24 ~15:35 CT (card answer, verbatim): "SCALE floor
after #4358: yes, raise the title-block SCALE value floor to 3.0 mm
on C/D/E ASME, keep 2.5 mm on A/B and ISO, as its own Drawings unit
in title_block.py".

The floor is the provisional table's "values at least 2.5 mm on A/B
and 3 mm on C/D/E" (Lead, 2026-09-25), unverified against the
standard text. Every realistic spelling still fits its 22 mm cell
above 3 mm. Only extreme ratios stop at 3.0 mm and log the existing
"does not fit its cell" warning.

=====  ==========================================  ==========================
id     mutant                                      killed by
=====  ==========================================  ==========================
F1     SCALE branch removed (2.5 mm everywhere)    ``test_the_scale_floor_*``
F2     floor 3.0 on every ASME size                ``test_the_scale_floor_*``
F3     floor 3.0 on ISO sheets too                 ``test_the_scale_floor_*``
F4     branch keyed to the raised set, not SCALE   ``test_other_value_*``
F5     floor value 2.5 kept (constant mutant)      ``test_an_extreme_*``
=====  ==========================================  ==========================
"""
from __future__ import annotations

import logging

import pytest

from kenforma.drawing.document import Drawing
from kenforma.drawing.layout.lead_rulings import sheet_scale_words
from kenforma.drawing.layout.title_block import (
    title_block_ink_right,
    title_block_letter_floor_mm,
    title_block_placed_runs,
    title_block_text_width_mm,
)
from kenforma.drawing.sheet import Sheet

ASME_FLOOR = [('A', 2.5), ('B', 2.5), ('C', 3.0), ('D', 3.0), ('E', 3.0)]
ISO = ['A4', 'A3', 'A2', 'A1', 'A0']


def _scale_run(drawing):
    runs = [r for r in title_block_placed_runs(drawing) if r.key == 'scale']
    assert len(runs) == 1
    return runs[0]


def _ink_and_budget(run):
    budget = title_block_ink_right(run.cell[2]) - run.x
    ink = title_block_text_width_mm(
        run.text, run.size_mm, capital=run.capital, bold=run.bold)
    return ink, budget


@pytest.mark.parametrize('factory, floor', ASME_FLOOR)
def test_the_scale_floor_is_3_mm_on_asme_c_d_e(factory, floor):
    sheet = getattr(Sheet, factory)()
    assert title_block_letter_floor_mm(sheet, 'scale') == floor


@pytest.mark.parametrize('factory', ISO)
def test_the_scale_floor_stays_2_5_mm_on_iso(factory):
    sheet = getattr(Sheet, factory)()
    assert title_block_letter_floor_mm(sheet, 'scale') == 2.5


@pytest.mark.parametrize('factory', ['C', 'D', 'E'])
def test_the_scale_floor_follows_the_standard_not_the_letter(factory):
    # A first-angle C/D/E sheet is ISO: it keeps 2.5 mm.
    sheet = getattr(Sheet, factory)(projection='first_angle')
    assert title_block_letter_floor_mm(sheet, 'scale') == 2.5


@pytest.mark.parametrize('factory', ['C', 'D', 'E'])
@pytest.mark.parametrize('key, floor', [
    ('projection', 2.5), ('author', 2.5), ('date', 2.5),
    ('sheet', 2.5), ('title', 6.0),
])
def test_other_value_floors_do_not_move(factory, key, floor):
    sheet = getattr(Sheet, factory)()
    want = floor if key == 'title' and factory in ('D', 'E') else (
        3.0 if key == 'title' else floor)
    assert title_block_letter_floor_mm(sheet, key) == want


@pytest.mark.parametrize('factory', ['C', 'D', 'E'])
@pytest.mark.parametrize('value', [0.8, 12.35, 100.25, 12345.678])
def test_a_realistic_scale_still_fits_above_3_mm(factory, value, caplog):
    drawing = Drawing(sheet=getattr(Sheet, factory)(scale=value))
    with caplog.at_level(logging.WARNING):
        run = _scale_run(drawing)
    assert run.text == sheet_scale_words(value)
    ink, budget = _ink_and_budget(run)
    assert budget == pytest.approx(22.0)
    assert ink <= budget
    assert run.size_mm >= 3.0
    assert 'does not fit its cell' not in caplog.text


@pytest.mark.parametrize('factory', ['C', 'D', 'E'])
@pytest.mark.parametrize('value', [1e-7, 1e7, 1e-6])
def test_an_extreme_scale_stops_at_3_mm_and_warns(factory, value, caplog):
    drawing = Drawing(sheet=getattr(Sheet, factory)(scale=value))
    with caplog.at_level(logging.WARNING):
        run = _scale_run(drawing)
    assert run.text == sheet_scale_words(value)
    assert run.size_mm == pytest.approx(3.0)
    ink, budget = _ink_and_budget(run)
    assert ink > budget
    assert 'title block scale does not fit its cell' in caplog.text
