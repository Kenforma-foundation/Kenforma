"""
tests/test_ui_tpl_place.py
==========================
The Mark-as-tangent-plane payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``TangentPlanePlacement``;
``tpl_emit`` turns it into a ``tangent_plane=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.tpl_place import TangentPlanePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = TangentPlanePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == '\u24C9'

    def test_it_strips_whitespace(self):
        got = TangentPlanePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '\u24C9'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            TangentPlanePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            TangentPlanePlacement(face='   ')
