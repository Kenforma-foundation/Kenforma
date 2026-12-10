"""
tests/test_ui_sq_place.py
=========================
The Mark-as-square payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``SquarePlacement``;
``sq_emit`` turns it into a ``square=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.sq_place import SquarePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = SquarePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'SQ'

    def test_it_strips_whitespace(self):
        got = SquarePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'SQ'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            SquarePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            SquarePlacement(face='   ')
