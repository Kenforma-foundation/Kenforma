"""
tests/test_ui_thr_place.py
==========================
The Mark-as-thru payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``ThruPlacement``;
``thr_emit`` turns it into a ``thru=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.thr_place import ThruPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ThruPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'THRU'

    def test_it_strips_whitespace(self):
        got = ThruPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'THRU'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ThruPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ThruPlacement(face='   ')
