"""
tests/test_ui_frf_place.py
=========================
The Mark-as-FCF-reference payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``FcfReferencePlacement``;
``frf_emit`` turns it into a ``reference=True``
keyword on the last ``.tolerance``. What is here is the
record and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.frf_place import FcfReferencePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = FcfReferencePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'reference'

    def test_it_strips_whitespace(self):
        got = FcfReferencePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'reference'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfReferencePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfReferencePlacement(face='   ')
