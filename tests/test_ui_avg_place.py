"""
tests/test_ui_avg_place.py
=========================
The Mark-as-average payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``AveragePlacement``;
``avg_emit`` turns it into a ``average=True`` keyword
on the last ``.dimension``. What is here is the record
and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.avg_place import AveragePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = AveragePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'average'

    def test_it_strips_whitespace(self):
        got = AveragePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'average'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AveragePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AveragePlacement(face='   ')
