"""
tests/test_ui_ars_place.py
=========================
The Mark-as-arrowed-span payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``ArrowedSpanPlacement``; ``ars_emit``
turns it into ``DimensionKind.LINEAR``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.ars_place import ArrowedSpanPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ArrowedSpanPlacement(face='Box.top')
        assert got.face == 'Box.top'
        assert got.label == 'arrowed span'

    def test_it_strips_whitespace(self):
        got = ArrowedSpanPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'arrowed span'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ArrowedSpanPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ArrowedSpanPlacement(face='   ')
