"""
tests/test_ui_cs_place.py
=========================
The Mark-as-countersink payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``CountersinkPlacement``;
``cs_emit`` turns it into a ``countersink=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.cs_place import CountersinkPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = CountersinkPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'CS'

    def test_it_strips_whitespace(self):
        got = CountersinkPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'CS'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            CountersinkPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            CountersinkPlacement(face='   ')
