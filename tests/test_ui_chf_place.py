"""
tests/test_ui_chf_place.py
==========================
The Mark-as-chamfer payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``ChamferPlacement``;
``chf_emit`` turns it into a ``chamfer=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.chf_place import ChamferPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ChamferPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'CH'

    def test_it_strips_whitespace(self):
        got = ChamferPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'CH'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ChamferPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ChamferPlacement(face='   ')
