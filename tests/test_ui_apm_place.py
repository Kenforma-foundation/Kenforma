"""
tests/test_ui_apm_place.py
=========================
The Mark-as-asymmetric-plus/minus payload. Cloud
tier, no Qt.

The dialog (or a test) fills an
``AsymPlusMinusPlacement``; ``apm_emit`` turns it
into ``plus=`` / ``minus=`` keywords on the last
``.dimension``. What is here is the record and its
refusals — a named face and magnitudes ≥ 0 are
required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.apm_place import (
    DEFAULT_MINUS, DEFAULT_PLUS, AsymPlusMinusPlacement, as_band,
)
from kenforma.units import mm


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = AsymPlusMinusPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.plus == pytest.approx(DEFAULT_PLUS)
        assert got.minus == pytest.approx(DEFAULT_MINUS)
        assert got.label == '+0.1 / -0.05'

    def test_it_strips_whitespace(self):
        got = AsymPlusMinusPlacement(
            face='  Box.top  ', plus=0.2, minus=0.04)
        assert got.face == 'Box.top'
        assert got.plus == pytest.approx(0.2)
        assert got.minus == pytest.approx(0.04)
        assert got.label == '+0.2 / -0.04'

    def test_zero_is_allowed(self):
        got = AsymPlusMinusPlacement(face='Box.top', plus=0.0, minus=0.0)
        assert got.plus == pytest.approx(0.0)
        assert got.minus == pytest.approx(0.0)
        assert got.label == '+0 / -0'


class TestAsBand:

    def test_zero_is_the_floor(self):
        assert as_band(0, role='plus') == 0.0
        assert as_band(0.1, role='plus') == pytest.approx(0.1)

    def test_a_quantity_converts_to_millimetres(self):
        assert as_band(0.1 * mm, role='minus') == pytest.approx(0.1)

    def test_a_negative_is_refused(self):
        with pytest.raises(ValueError, match='magnitude'):
            as_band(-0.1, role='plus')

    def test_a_bool_is_refused(self):
        with pytest.raises(ValueError, match='not a flag'):
            as_band(True, role='plus')


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AsymPlusMinusPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AsymPlusMinusPlacement(face='   ')

    def test_a_negative_plus_is_refused(self):
        with pytest.raises(ValueError, match='magnitude'):
            AsymPlusMinusPlacement(face='Box.top', plus=-0.1)

    def test_a_negative_minus_is_refused(self):
        with pytest.raises(ValueError, match='magnitude'):
            AsymPlusMinusPlacement(face='Box.top', minus=-0.1)
