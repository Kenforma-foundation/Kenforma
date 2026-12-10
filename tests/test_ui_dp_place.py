"""
tests/test_ui_dp_place.py
=========================
The Mark-as-deep payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``DeepPlacement``;
``dp_emit`` turns it into a ``depth=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.dp_place import DeepPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = DeepPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'DP'

    def test_it_strips_whitespace(self):
        got = DeepPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'DP'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DeepPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DeepPlacement(face='   ')
