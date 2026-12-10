"""
tests/test_ui_dia_place.py
=========================
The Mark-as-diametral payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``DiametralPlacement``;
``dia_emit`` turns it into a ``diametral=True`` keyword
on the last FCF zone. What is here is the record and
its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.dia_place import DiametralPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = DiametralPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'diametral'

    def test_it_strips_whitespace(self):
        got = DiametralPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'diametral'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DiametralPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DiametralPlacement(face='   ')
