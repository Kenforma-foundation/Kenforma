"""
tests/test_ui_eqsp_place.py
===========================
The Mark-as-EQ-SP payload. Cloud tier, no Qt.

The dialog (or a test) fills an ``EquallySpacedPlacement``;
``eqsp_emit`` turns it into a ``equally_spaced=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.eqsp_place import EquallySpacedPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = EquallySpacedPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'EQ SP'

    def test_it_strips_whitespace(self):
        got = EquallySpacedPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'EQ SP'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            EquallySpacedPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            EquallySpacedPlacement(face='   ')
