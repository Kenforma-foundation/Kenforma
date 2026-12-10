"""
tests/test_ui_fav_place.py
=========================
The Mark-as-FCF-average payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``FcfAveragePlacement``;
``fav_emit`` turns it into a ``average=True``
keyword on the last ``.tolerance``. What is here is the
record and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.fav_place import FcfAveragePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = FcfAveragePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'average'

    def test_it_strips_whitespace(self):
        got = FcfAveragePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'average'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfAveragePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfAveragePlacement(face='   ')
