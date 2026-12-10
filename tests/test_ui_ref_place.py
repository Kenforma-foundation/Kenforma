"""
tests/test_ui_ref_place.py
=========================
The Mark-as-reference payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``ReferencePlacement``;
``ref_emit`` turns it into a ``reference=True`` keyword
on the last ``.dimension``. What is here is the record
and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.ref_place import ReferencePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ReferencePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'reference'

    def test_it_strips_whitespace(self):
        got = ReferencePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'reference'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ReferencePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ReferencePlacement(face='   ')
