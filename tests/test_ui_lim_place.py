"""
tests/test_ui_lim_place.py
=========================
The Mark-as-limit payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``LimitPlacement``;
``lim_emit`` turns it into a ``limit=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.lim_place import LimitPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = LimitPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'limit'

    def test_it_strips_whitespace(self):
        got = LimitPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'limit'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            LimitPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            LimitPlacement(face='   ')
