"""
tests/test_ui_hcs_place.py
=========================
The Mark-as-hole-callout payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``HoleCalloutPlacement``; ``hcs_emit``
turns it into ``DimensionKind.HOLE``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.hcs_place import HoleCalloutPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = HoleCalloutPlacement(face='Cut1.wall')
        assert got.face == 'Cut1.wall'
        assert got.label == 'hole callout'

    def test_it_strips_whitespace(self):
        got = HoleCalloutPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'hole callout'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            HoleCalloutPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            HoleCalloutPlacement(face='   ')
