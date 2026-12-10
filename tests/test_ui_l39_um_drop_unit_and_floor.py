"""Micrometre fields name µm in the drop-unit and floor copy (#4406 UXC FUs).

The drop-unit sentence read ``Enter a number (um) without the unit.``;
the Move Face floor named millimetres in a µm document. The field
parenthetical is µm; the word after ``not`` is the typed token.
Other units keep their copy.
"""

from __future__ import annotations

import pytest

from kenforma.ui._numeric_text import unit_suffix_hint
from kenforma.ui.product_face_moves import (
    MIN_DISTANCE,
    _distance_refusal,
    min_distance_message,
)

DROP = 'Enter a number ({unit}) without the unit. Type 5, not {text}.'


@pytest.mark.parametrize('field', ['um', 'µm', 'UM'])
@pytest.mark.parametrize('typed', ['5 um', '5 \u03bcm', '5 \u00b5m', '5 microns'])
def test_a_um_field_reads_as_micro_sign(field, typed):
    message = unit_suffix_hint(typed, field, same_unit_only=True)
    assert message == DROP.format(unit='\u00b5m', text=typed)


@pytest.mark.parametrize('field, typed', [
    ('mm', '5 mm'), ('mm', '5 \u03bcm'), ('inch', '5 in'), ('in', '5 inch'),
    ('cm', '5 cm'), ('m', '5 meter'),
])
def test_other_fields_keep_their_copy(field, typed):
    message = unit_suffix_hint(typed, field)
    assert message == DROP.format(unit=field, text=typed)


def test_the_floor_names_um_in_a_um_document():
    assert min_distance_message('um') == 'Distance must be at least 1 \u00b5m.'
    assert _distance_refusal('um')(0.5) == 'Distance must be at least 1 \u00b5m.'


@pytest.mark.parametrize('unit', ['mm', 'cm', 'm', 'meter', 'inch', 'in'])
def test_the_floor_is_unchanged_in_other_units(unit):
    assert min_distance_message(unit) == MIN_DISTANCE
    assert MIN_DISTANCE == 'Distance must be at least 0.001 mm.'


def test_a_legal_um_distance_is_not_refused():
    assert _distance_refusal('um')(1.0) == ''
