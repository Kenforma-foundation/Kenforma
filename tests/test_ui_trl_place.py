"""
tests/test_ui_trl_place.py
==========================
The Mark-as-translation payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``TranslationPlacement``;
``trl_emit`` turns it into a ``translation=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.trl_place import TranslationPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = TranslationPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == '\u25B6'

    def test_it_strips_whitespace(self):
        got = TranslationPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '\u25B6'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            TranslationPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            TranslationPlacement(face='   ')
