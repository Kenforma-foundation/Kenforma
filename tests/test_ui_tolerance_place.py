"""
tests/test_ui_tolerance_place.py
================================
The Declare-tolerance payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``TolerancePlacement``;
``tolerance_emit`` turns it into a ``part.named_face(...).tolerance``
insertion. What is here is the record and its refusals — a named
face is required, form takes no datums, and I/O/Q are not Y14.5
letters.
"""

from __future__ import annotations

import pytest

from kenforma.ui.tolerance_place import (
    DEFAULT_ZONE, TolerancePlacement, default_characteristic,
)


class TestTheRecord:

    def test_it_keeps_a_named_face_and_form(self):
        got = TolerancePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.characteristic == 'FLATNESS'
        assert got.zone == DEFAULT_ZONE
        assert got.datums == ()
        assert got.is_form

    def test_it_normalises_the_characteristic(self):
        got = TolerancePlacement(face='Boss.top', characteristic=' flatness ')
        assert got.characteristic == 'FLATNESS'

    def test_it_keeps_position_datums(self):
        got = TolerancePlacement(
            face='Cut1.wall', characteristic='POSITION',
            zone=0.1, diametral=True, datums=('A', 'B', 'C'))
        assert got.datums == ('A', 'B', 'C')
        assert got.diametral
        assert not got.is_form

    def test_it_parses_a_comma_list(self):
        got = TolerancePlacement(
            face='Cut1.wall', characteristic='POSITION',
            datums='a, b')
        assert got.datums == ('A', 'B')


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            TolerancePlacement(face='', characteristic='FLATNESS')

    def test_unknown_characteristic(self):
        with pytest.raises(ValueError, match='14 Y14.5'):
            TolerancePlacement(face='Boss.top', characteristic='ROUNDNESS')

    def test_zero_zone(self):
        with pytest.raises(ValueError, match='positive'):
            TolerancePlacement(face='Boss.top', zone=0)

    def test_form_refuses_datums(self):
        with pytest.raises(ValueError, match='form tolerance'):
            TolerancePlacement(
                face='Boss.top', characteristic='FLATNESS', datums=('A',))

    def test_diametral_flatness(self):
        with pytest.raises(ValueError, match='diametral'):
            TolerancePlacement(
                face='Boss.top', characteristic='FLATNESS', diametral=True)

    def test_reserved_datum_letter(self):
        with pytest.raises(ValueError, match='I, O and Q'):
            TolerancePlacement(
                face='Cut1.wall', characteristic='POSITION', datums=('I',))


class TestDefaultCharacteristic:

    def test_unknown_is_flatness(self):
        assert default_characteristic('') == 'FLATNESS'
        assert default_characteristic('planar') == 'FLATNESS'

    def test_a_cylinder_is_cylindricity(self):
        assert default_characteristic('cylindrical') == 'CYLINDRICITY'
        assert default_characteristic('cone') == 'CYLINDRICITY'
