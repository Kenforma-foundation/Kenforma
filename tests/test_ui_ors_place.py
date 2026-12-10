"""
tests/test_ui_ors_place.py
=========================
The Mark-as-opposite-rim-span payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``OppositeRimSpanPlacement``; ``ors_emit``
turns it into ``DimensionKind.DIAMETER``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.ors_place import OppositeRimSpanPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = OppositeRimSpanPlacement(face='Cut1.wall')
        assert got.face == 'Cut1.wall'
        assert got.label == 'opposite-rim span'

    def test_it_strips_whitespace(self):
        got = OppositeRimSpanPlacement(face='  Cut1.wall  ')
        assert got.face == 'Cut1.wall'
        assert got.label == 'opposite-rim span'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            OppositeRimSpanPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            OppositeRimSpanPlacement(face='   ')
