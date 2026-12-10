"""
tests/test_ui_cr_place.py
=========================
The Mark-as-CR payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``ControlledRadiusPlacement``;
``cr_emit`` turns it into a ``controlled_radius=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.cr_place import ControlledRadiusPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ControlledRadiusPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'CR'

    def test_it_strips_whitespace(self):
        got = ControlledRadiusPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'CR'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ControlledRadiusPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ControlledRadiusPlacement(face='   ')
