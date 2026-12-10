"""
tests/test_ui_dsz_place.py
=========================
The Mark-as-diametral-size payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``DiametralSizePlacement``; ``dsz_emit``
turns it into a ``diametral=True`` keyword
on the last ``.dimension``. What is here
is the record and its refusals — a named
face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.dsz_place import DiametralSizePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = DiametralSizePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'diametral size'

    def test_it_strips_whitespace(self):
        got = DiametralSizePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'diametral size'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DiametralSizePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DiametralSizePlacement(face='   ')
