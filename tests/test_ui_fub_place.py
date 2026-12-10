"""
tests/test_ui_fub_place.py
=========================
The Mark-as-FCF-unit-basis payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``FcfUnitBasisPlacement``;
``fub_emit`` turns it into a ``unit_basis=True``
keyword on the last ``.tolerance``. What is here is the
record and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.fub_place import FcfUnitBasisPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = FcfUnitBasisPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'unit_basis'

    def test_it_strips_whitespace(self):
        got = FcfUnitBasisPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'unit_basis'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfUnitBasisPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfUnitBasisPlacement(face='   ')
