"""
tests/test_ui_nx_place.py
=========================
The Mark-as-nX payload. Cloud tier, no Qt.

The dialog (or a test) fills an ``NxPlacement``;
``nx_emit`` turns it into a ``places=N`` keyword.
What is here is the record and its refusals — a
named face and a count of two or more are required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.nx_place import MIN_PLACES, NxPlacement, as_places


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = NxPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.places == MIN_PLACES
        assert got.label == '2X'

    def test_it_strips_whitespace(self):
        got = NxPlacement(face='  Box.top  ', places=4)
        assert got.face == 'Box.top'
        assert got.places == 4
        assert got.label == '4X'

    def test_four_places_is_4x(self):
        got = NxPlacement(face='Box.top', places=4)
        assert got.places == 4
        assert got.label == '4X'


class TestAsPlaces:

    def test_two_is_the_floor(self):
        assert as_places(2) == 2
        assert as_places(4) == 4

    def test_one_is_not_repetitive(self):
        with pytest.raises(ValueError, match='1X is not repetitive'):
            as_places(1)

    def test_a_bool_is_refused(self):
        with pytest.raises(ValueError, match='integer count'):
            as_places(True)

    def test_a_float_is_refused(self):
        with pytest.raises(ValueError, match='not a size'):
            as_places(4.0)


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            NxPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            NxPlacement(face='   ')

    def test_one_place_is_refused(self):
        with pytest.raises(ValueError, match='1X is not repetitive'):
            NxPlacement(face='Box.top', places=1)
