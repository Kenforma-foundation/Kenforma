"""
tests/test_ui_cfc_place.py
==========================
The Mark-as-composite-FCF payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``CompositeFcfPlacement``;
``cfc_emit`` turns it into ``composite=`` / ``composite_datums=``
keywords on the last ``.tolerance``. What is here is the
record and its refusals — a named face is required, the
lower zone is a positive number of millimetres, and
optional datum letters follow the same A–Z / I/O/Q
grammar as a frame.
"""

from __future__ import annotations

import pytest

from kenforma.ui.cfc_place import CompositeFcfPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face_and_a_zone(self):
        got = CompositeFcfPlacement(face='Boss.top', zone=0.1)
        assert got.face == 'Boss.top'
        assert got.zone == pytest.approx(0.1)
        assert got.diametral is False
        assert got.datums == ()
        assert got.label == '// 0.100'

    def test_it_keeps_a_diametral_zone_and_datums(self):
        got = CompositeFcfPlacement(
            face='Boss.top', zone=0.1, diametral=True, datums=('A',))
        assert got.diametral is True
        assert got.datums == ('A',)
        assert got.label == '// \u23000.100 A'

    def test_it_strips_whitespace(self):
        got = CompositeFcfPlacement(face='  Box.top  ', zone=0.1)
        assert got.face == 'Box.top'

    def test_it_parses_datum_letters_from_a_string(self):
        got = CompositeFcfPlacement(
            face='Boss.top', zone=0.1, datums='A, B')
        assert got.datums == ('A', 'B')
        assert got.label == '// 0.100 A B'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            CompositeFcfPlacement(face='', zone=0.1)

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            CompositeFcfPlacement(face='   ', zone=0.1)

    def test_zero_zone_is_refused(self):
        with pytest.raises(ValueError, match='positive'):
            CompositeFcfPlacement(face='Boss.top', zone=0)

    def test_a_negative_zone_is_refused(self):
        with pytest.raises(ValueError, match='positive'):
            CompositeFcfPlacement(face='Boss.top', zone=-0.1)

    def test_a_bool_zone_is_refused(self):
        with pytest.raises(ValueError, match='millimetres'):
            CompositeFcfPlacement(face='Boss.top', zone=True)

    def test_i_is_reserved(self):
        with pytest.raises(ValueError, match='I'):
            CompositeFcfPlacement(
                face='Boss.top', zone=0.1, datums=('I',))

    def test_duplicate_datums_are_refused(self):
        with pytest.raises(ValueError, match='distinct'):
            CompositeFcfPlacement(
                face='Boss.top', zone=0.1, datums=('A', 'A'))
