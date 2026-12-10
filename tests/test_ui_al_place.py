"""
tests/test_ui_al_place.py
=========================
The Mark-as-arc-length payload. Cloud tier, no Qt.

The dialog (or a test) fills an ``ArcLengthPlacement``;
``al_emit`` turns it into an ``arc_length=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.al_place import ArcLengthPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ArcLengthPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'ARC'

    def test_it_strips_whitespace(self):
        got = ArcLengthPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'ARC'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ArcLengthPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ArcLengthPlacement(face='   ')
