"""
tests/test_ui_tp_place.py
=========================
The Mark-as-taper payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``TaperPlacement``;
``tp_emit`` turns it into a ``taper=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.tp_place import TaperPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = TaperPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'TP'

    def test_it_strips_whitespace(self):
        got = TaperPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'TP'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            TaperPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            TaperPlacement(face='   ')
