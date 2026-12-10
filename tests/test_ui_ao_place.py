"""
tests/test_ui_ao_place.py
=========================
The Mark-as-all-over payload. Cloud tier, no Qt.

The dialog (or a test) fills an ``AllOverPlacement``;
``ao_emit`` turns it into a ``all_over=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.ao_place import AllOverPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = AllOverPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == '◎'

    def test_it_strips_whitespace(self):
        got = AllOverPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '◎'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AllOverPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AllOverPlacement(face='   ')
