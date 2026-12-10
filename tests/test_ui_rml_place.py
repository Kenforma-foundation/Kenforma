"""
tests/test_ui_rml_place.py
=========================
The Mark-as-rim-leader payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``RimLeaderPlacement``; ``rml_emit``
turns it into ``DimensionKind.DIAMETRAL``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.rml_place import RimLeaderPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = RimLeaderPlacement(face='Cut1.wall')
        assert got.face == 'Cut1.wall'
        assert got.label == 'rim leader'

    def test_it_strips_whitespace(self):
        got = RimLeaderPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'rim leader'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            RimLeaderPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            RimLeaderPlacement(face='   ')
