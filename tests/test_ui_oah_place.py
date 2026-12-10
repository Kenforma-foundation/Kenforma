"""
tests/test_ui_oah_place.py
=========================
The Mark-as-origin-arrowhead payload. Cloud
tier, no Qt.

The dialog (or a test) fills an
``OriginArrowheadPlacement``; ``oah_emit``
turns it into ``DimensionKind.ORIGIN``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.oah_place import OriginArrowheadPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = OriginArrowheadPlacement(face='Box.top')
        assert got.face == 'Box.top'
        assert got.label == 'origin arrowhead'

    def test_it_strips_whitespace(self):
        got = OriginArrowheadPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'origin arrowhead'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            OriginArrowheadPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            OriginArrowheadPlacement(face='   ')
