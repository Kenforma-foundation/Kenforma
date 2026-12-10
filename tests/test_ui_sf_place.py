"""
tests/test_ui_sf_place.py
=========================
The Mark-as-spotface payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``SpotfacePlacement``;
``sf_emit`` turns it into a ``spotface=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.sf_place import SpotfacePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = SpotfacePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'SF'

    def test_it_strips_whitespace(self):
        got = SpotfacePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'SF'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            SpotfacePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            SpotfacePlacement(face='   ')
