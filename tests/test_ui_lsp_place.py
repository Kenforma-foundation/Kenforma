"""
tests/test_ui_lsp_place.py
=========================
The Mark-as-linear-span payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``LinearSpanPlacement``; ``lsp_emit``
turns it into ``DimensionKind.LINEAR``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.lsp_place import LinearSpanPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = LinearSpanPlacement(face='Box.top')
        assert got.face == 'Box.top'
        assert got.label == 'linear span'

    def test_it_strips_whitespace(self):
        got = LinearSpanPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'linear span'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            LinearSpanPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            LinearSpanPlacement(face='   ')
