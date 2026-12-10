"""
tests/test_ui_ind_place.py
==========================
The Mark-as-independency payload. Cloud tier, no Qt.

The dialog (or a test) fills an ``IndependencyPlacement``;
``ind_emit`` turns it into an ``independency=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.ind_place import IndependencyPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = IndependencyPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == '\u24BE'

    def test_it_strips_whitespace(self):
        got = IndependencyPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '\u24BE'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            IndependencyPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            IndependencyPlacement(face='   ')
