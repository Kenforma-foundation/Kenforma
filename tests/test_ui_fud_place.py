"""
tests/test_ui_fud_place.py
=========================
The Mark-as-FCF-unequally-disposed payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``FcfUnequallyDisposedPlacement``;
``fud_emit`` turns it into an ``unequally_disposed=True``
keyword on the last ``.tolerance``. What is here is the
record and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.fud_place import FcfUnequallyDisposedPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = FcfUnequallyDisposedPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'unequally_disposed'

    def test_it_strips_whitespace(self):
        got = FcfUnequallyDisposedPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'unequally_disposed'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfUnequallyDisposedPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfUnequallyDisposedPlacement(face='   ')
