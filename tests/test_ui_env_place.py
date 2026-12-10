"""
tests/test_ui_env_place.py
==========================
The Mark-as-envelope payload. Cloud tier, no Qt.

The dialog (or a test) fills an ``EnvelopePlacement``;
``env_emit`` turns it into an ``envelope=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.env_place import EnvelopePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = EnvelopePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == '\u24BA'

    def test_it_strips_whitespace(self):
        got = EnvelopePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '\u24BA'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            EnvelopePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            EnvelopePlacement(face='   ')
