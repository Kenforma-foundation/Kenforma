"""
tests/test_ui_rad_place.py
=========================
The Mark-as-radial payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``RadialPlacement``; ``rad_emit``
turns it into ``DimensionKind.RADIAL``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.rad_place import RadialPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = RadialPlacement(face='Cut1.wall')
        assert got.face == 'Cut1.wall'
        assert got.label == 'radial'

    def test_it_strips_whitespace(self):
        got = RadialPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'radial'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            RadialPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            RadialPlacement(face='   ')
