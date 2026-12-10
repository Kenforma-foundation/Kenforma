"""
tests/test_ui_dtt_place.py
==========================
The Mark-as-datum-target payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``DatumTargetPlacement``;
``dtt_emit`` turns it into a ``part.named_face(...).datum_target``
insertion. What is here is the record and its refusals — a
named face is required, the index is one-based, and the
area is omitted (a point) or a positive millimetre diameter.
"""

from __future__ import annotations

import pytest

from kenforma.ui.dtt_place import (
    DatumTargetPlacement, next_target_index,
)


class TestTheRecord:

    def test_it_keeps_a_named_face_and_a_point(self):
        got = DatumTargetPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.index == 1
        assert got.area is None
        assert got.is_point is True
        assert got.label == '1'

    def test_it_keeps_an_area_diameter(self):
        got = DatumTargetPlacement(face='Boss.top', index=2, area=6.0)
        assert got.index == 2
        assert got.area == pytest.approx(6.0)
        assert got.is_point is False
        assert got.label == '2 \u23006.000'

    def test_it_strips_whitespace(self):
        got = DatumTargetPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'

    def test_empty_area_string_is_a_point(self):
        got = DatumTargetPlacement(face='Boss.top', area='')
        assert got.is_point is True
        assert got.area is None


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DatumTargetPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DatumTargetPlacement(face='   ')

    def test_index_zero_is_refused(self):
        with pytest.raises(ValueError, match='one-based'):
            DatumTargetPlacement(face='Boss.top', index=0)

    def test_a_negative_index_is_refused(self):
        with pytest.raises(ValueError, match='one-based'):
            DatumTargetPlacement(face='Boss.top', index=-1)

    def test_a_bool_index_is_refused(self):
        with pytest.raises(ValueError, match='integer'):
            DatumTargetPlacement(face='Boss.top', index=True)

    def test_a_float_index_is_refused(self):
        with pytest.raises(ValueError, match='integer'):
            DatumTargetPlacement(face='Boss.top', index=1.5)

    def test_zero_area_is_refused(self):
        with pytest.raises(ValueError, match='positive'):
            DatumTargetPlacement(face='Boss.top', area=0)

    def test_a_negative_area_is_refused(self):
        with pytest.raises(ValueError, match='positive'):
            DatumTargetPlacement(face='Boss.top', area=-6.0)

    def test_a_bool_area_is_refused(self):
        with pytest.raises(ValueError, match='millimetres'):
            DatumTargetPlacement(face='Boss.top', area=True)


class TestNextIndex:

    def test_first_is_one(self):
        assert next_target_index(()) == 1

    def test_it_skips_used(self):
        assert next_target_index([1]) == 2
        assert next_target_index([1, 2]) == 3
        assert next_target_index([1, 3]) == 2
