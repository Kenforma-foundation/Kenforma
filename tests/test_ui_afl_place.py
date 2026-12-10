"""
tests/test_ui_afl_place.py
=========================
The Mark-as-adjacent-feature-line payload. Cloud
tier, no Qt.

The dialog (or a test) fills an
``AdjacentFeatureLinePlacement``; ``afl_emit``
turns it into ``DimensionKind.CHAIN``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.afl_place import AdjacentFeatureLinePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = AdjacentFeatureLinePlacement(face='Box.top')
        assert got.face == 'Box.top'
        assert got.label == 'adjacent-feature line'

    def test_it_strips_whitespace(self):
        got = AdjacentFeatureLinePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'adjacent-feature line'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AdjacentFeatureLinePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AdjacentFeatureLinePlacement(face='   ')
