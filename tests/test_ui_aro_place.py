"""
tests/test_ui_aro_place.py
=========================
The Mark-as-arrows-outside payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``ArrowsOutsidePlacement``;
``aro_emit`` turns it into a ``arrows_outside=True`` keyword
on the last ``.dimension``. What is here is the record
and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.aro_place import ArrowsOutsidePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ArrowsOutsidePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'arrows_outside'

    def test_it_strips_whitespace(self):
        got = ArrowsOutsidePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'arrows_outside'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ArrowsOutsidePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ArrowsOutsidePlacement(face='   ')
