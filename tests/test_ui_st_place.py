"""
tests/test_ui_st_place.py
=========================
The Mark-as-ST payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``StatisticalPlacement``;
``st_emit`` turns it into a ``statistical=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.st_place import StatisticalPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = StatisticalPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'ST'

    def test_it_strips_whitespace(self):
        got = StatisticalPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'ST'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            StatisticalPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            StatisticalPlacement(face='   ')
