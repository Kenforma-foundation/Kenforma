"""
tests/test_ui_pm_place.py
========================
The Mark-as-plus-minus payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``PlusMinusPlacement``;
``pm_emit`` turns it into a ``plus_minus=`` keyword
on the last ``.dimension``. What is here is the
record and its refusals — a named face and a
magnitude ≥ 0 are required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.pm_place import (
    DEFAULT_BAND, PlusMinusPlacement, as_plus_minus,
)
from kenforma.units import mm


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = PlusMinusPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.plus_minus == pytest.approx(DEFAULT_BAND)
        assert got.label == '\u00b10.1'

    def test_it_strips_whitespace(self):
        got = PlusMinusPlacement(face='  Box.top  ', plus_minus=0.2)
        assert got.face == 'Box.top'
        assert got.plus_minus == pytest.approx(0.2)
        assert got.label == '\u00b10.2'

    def test_zero_is_allowed(self):
        got = PlusMinusPlacement(face='Box.top', plus_minus=0.0)
        assert got.plus_minus == pytest.approx(0.0)
        assert got.label == '\u00b10'


class TestAsPlusMinus:

    def test_zero_is_the_floor(self):
        assert as_plus_minus(0) == 0.0
        assert as_plus_minus(0.1) == pytest.approx(0.1)

    def test_a_quantity_converts_to_millimetres(self):
        assert as_plus_minus(0.1 * mm) == pytest.approx(0.1)

    def test_a_negative_is_refused(self):
        with pytest.raises(ValueError, match='magnitude'):
            as_plus_minus(-0.1)

    def test_a_bool_is_refused(self):
        with pytest.raises(ValueError, match='not a flag'):
            as_plus_minus(True)


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            PlusMinusPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            PlusMinusPlacement(face='   ')

    def test_a_negative_band_is_refused(self):
        with pytest.raises(ValueError, match='magnitude'):
            PlusMinusPlacement(face='Box.top', plus_minus=-0.1)
