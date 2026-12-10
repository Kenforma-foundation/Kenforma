"""
tests/test_ui_dlf_place.py
=========================
The Mark-as-diametral-form payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``DiametralFormPlacement``; ``dlf_emit``
turns it into ``DimensionKind.DIAMETRAL``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.dlf_place import DiametralFormPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = DiametralFormPlacement(face='Cut1.wall')
        assert got.face == 'Cut1.wall'
        assert got.label == 'diametral form'

    def test_it_strips_whitespace(self):
        got = DiametralFormPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'diametral form'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DiametralFormPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DiametralFormPlacement(face='   ')
