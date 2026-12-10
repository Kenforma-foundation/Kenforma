"""
tests/test_ui_btw_place.py
=========================
The Mark-as-between payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``BetweenPlacement``;
``btw_emit`` turns it into a ``between=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.btw_place import BetweenPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = BetweenPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == '↔'

    def test_it_strips_whitespace(self):
        got = BetweenPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '↔'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            BetweenPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            BetweenPlacement(face='   ')
