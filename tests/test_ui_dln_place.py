"""
tests/test_ui_dln_place.py
=========================
The Mark-as-dimension-line payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``DimensionLinePlacement``; ``dln_emit``
turns it into ``DimensionKind.LINEAR``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.dln_place import DimensionLinePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = DimensionLinePlacement(face='Box.top')
        assert got.face == 'Box.top'
        assert got.label == 'dimension line'

    def test_it_strips_whitespace(self):
        got = DimensionLinePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'dimension line'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DimensionLinePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DimensionLinePlacement(face='   ')
