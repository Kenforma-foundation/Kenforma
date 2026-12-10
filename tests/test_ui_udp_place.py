"""
tests/test_ui_udp_place.py
==========================
The Mark-as-unequally-disposed payload. Cloud tier, no Qt.

The dialog (or a test) fills an ``UnequallyDisposedPlacement``;
``udp_emit`` turns it into an ``unequally_disposed=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.udp_place import UnequallyDisposedPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = UnequallyDisposedPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == '\u24CA'

    def test_it_strips_whitespace(self):
        got = UnequallyDisposedPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '\u24CA'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            UnequallyDisposedPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            UnequallyDisposedPlacement(face='   ')
