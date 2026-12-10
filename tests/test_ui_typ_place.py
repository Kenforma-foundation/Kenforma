"""
tests/test_ui_typ_place.py
==========================
The Mark-as-TYP payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``TypicalPlacement``;
``typ_emit`` turns it into a ``typical=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.typ_place import TypicalPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = TypicalPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'TYP'

    def test_it_strips_whitespace(self):
        got = TypicalPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'TYP'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            TypicalPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            TypicalPlacement(face='   ')
