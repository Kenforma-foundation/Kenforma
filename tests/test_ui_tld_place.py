"""
tests/test_ui_tld_place.py
=========================
The Mark-as-through-line-diameter payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``ThroughLineDiameterPlacement``; ``tld_emit``
turns it into ``DimensionKind.DIAMETER``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.tld_place import ThroughLineDiameterPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ThroughLineDiameterPlacement(face='Cut1.wall')
        assert got.face == 'Cut1.wall'
        assert got.label == 'through-line diameter'

    def test_it_strips_whitespace(self):
        got = ThroughLineDiameterPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'through-line diameter'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ThroughLineDiameterPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ThroughLineDiameterPlacement(face='   ')
