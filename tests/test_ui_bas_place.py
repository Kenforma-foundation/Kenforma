"""
tests/test_ui_bas_place.py
=========================
The Mark-as-basic payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``BasicPlacement``;
``bas_emit`` turns it into a ``basic=True`` keyword
on the last ``.dimension``. What is here is the record
and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.bas_place import BasicPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = BasicPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'basic'

    def test_it_strips_whitespace(self):
        got = BasicPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'basic'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            BasicPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            BasicPlacement(face='   ')
