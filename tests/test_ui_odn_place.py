"""
tests/test_ui_odn_place.py
=========================
The Mark-as-ordinate-form payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``OrdinateFormPlacement``; ``odn_emit``
turns it into ``DimensionKind.ORDINATE``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.odn_place import OrdinateFormPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = OrdinateFormPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'ordinate form'

    def test_it_strips_whitespace(self):
        got = OrdinateFormPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'ordinate form'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            OrdinateFormPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            OrdinateFormPlacement(face='   ')
