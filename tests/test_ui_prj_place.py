"""
tests/test_ui_prj_place.py
==========================
The Mark-as-projected payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``ProjectedPlacement``;
``prj_emit`` turns it into a ``projected=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.prj_place import ProjectedPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ProjectedPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == '\u24C5'

    def test_it_strips_whitespace(self):
        got = ProjectedPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '\u24C5'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ProjectedPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ProjectedPlacement(face='   ')
