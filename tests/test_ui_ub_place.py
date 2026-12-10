"""
tests/test_ui_ub_place.py
========================
The Mark-as-unit-basis payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``UnitBasisPlacement``;
``ub_emit`` turns it into a ``unit_basis=True`` keyword
on the last ``.dimension``. What is here is the record
and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.ub_place import UnitBasisPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = UnitBasisPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'unit_basis'

    def test_it_strips_whitespace(self):
        got = UnitBasisPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'unit_basis'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            UnitBasisPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            UnitBasisPlacement(face='   ')
