"""
tests/test_ui_fs_place.py
=========================
The Mark-as-free-state payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``FreeStatePlacement``;
``fs_emit`` turns it into a ``free_state=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.fs_place import FreeStatePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = FreeStatePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == '\u24BB'

    def test_it_strips_whitespace(self):
        got = FreeStatePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '\u24BB'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FreeStatePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FreeStatePlacement(face='   ')
