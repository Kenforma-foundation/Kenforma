"""
tests/test_ui_drv_place.py
=========================
The Mark-as-derived payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``DerivedPlacement``;
``drv_emit`` turns it into a ``derived=True`` keyword
on the last ``.dimension``. What is here is the record
and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.drv_place import DerivedPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = DerivedPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'derived'

    def test_it_strips_whitespace(self):
        got = DerivedPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'derived'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DerivedPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DerivedPlacement(face='   ')
