"""
tests/test_ui_nts_place.py
==========================
The Mark-as-not-to-scale payload. Cloud tier, no Qt.

The dialog (or a test) fills an ``NtsPlacement``;
``nts_emit`` turns it into a ``not_to_scale=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.nts_place import NtsPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = NtsPlacement(face='Boss.top')
        assert got.face == 'Boss.top'

    def test_it_strips_whitespace(self):
        got = NtsPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            NtsPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            NtsPlacement(face='   ')
