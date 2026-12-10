"""
tests/test_ui_udo_place.py
=========================
The Mark-as-unequally-disposed-offset payload. Cloud
tier, no Qt.

The dialog (or a test) fills an
``UnequallyDisposedOffsetPlacement``; ``udo_emit`` turns
it into an ``unequally_disposed_offset=`` keyword.
What is here is the record and its refusals — a named
face and a magnitude ≥ 0 are required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.udo_place import (
    DEFAULT_OFFSET, UnequallyDisposedOffsetPlacement, as_offset,
)
from kenforma.units import mm


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = UnequallyDisposedOffsetPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.offset == pytest.approx(DEFAULT_OFFSET)
        assert got.label == '\u24CA 0.1'

    def test_it_strips_whitespace(self):
        got = UnequallyDisposedOffsetPlacement(
            face='  Box.top  ', offset=0.2)
        assert got.face == 'Box.top'
        assert got.offset == pytest.approx(0.2)
        assert got.label == '\u24CA 0.2'

    def test_zero_is_unilateral_inside(self):
        got = UnequallyDisposedOffsetPlacement(
            face='Box.top', offset=0.0)
        assert got.offset == pytest.approx(0.0)
        assert got.label == '\u24CA 0'


class TestAsOffset:

    def test_zero_is_the_floor(self):
        assert as_offset(0) == 0.0
        assert as_offset(0.1) == pytest.approx(0.1)

    def test_a_quantity_converts_to_millimetres(self):
        assert as_offset(0.1 * mm) == pytest.approx(0.1)

    def test_a_negative_is_refused(self):
        with pytest.raises(ValueError, match='magnitude'):
            as_offset(-0.1)

    def test_a_bool_is_refused(self):
        with pytest.raises(ValueError, match='not a flag'):
            as_offset(True)


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            UnequallyDisposedOffsetPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            UnequallyDisposedOffsetPlacement(face='   ')

    def test_a_negative_offset_is_refused(self):
        with pytest.raises(ValueError, match='magnitude'):
            UnequallyDisposedOffsetPlacement(
                face='Box.top', offset=-0.1)
