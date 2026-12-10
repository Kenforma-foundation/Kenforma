"""
tests/test_ui_ofs_place.py
=========================
The Mark-as-offset-span payload. Cloud
tier, no Qt.

The dialog (or a test) fills an
``OffsetSpanPlacement``; ``ofs_emit``
turns it into ``DimensionKind.LINEAR``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.ofs_place import OffsetSpanPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = OffsetSpanPlacement(face='Box.top')
        assert got.face == 'Box.top'
        assert got.label == 'offset span'

    def test_it_strips_whitespace(self):
        got = OffsetSpanPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'offset span'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            OffsetSpanPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            OffsetSpanPlacement(face='   ')
