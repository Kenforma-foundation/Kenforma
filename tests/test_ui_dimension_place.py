"""
tests/test_ui_dimension_place.py
================================
The Declare-dimension payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``DimensionPlacement``;
``dimension_emit`` turns it into a ``part.named_face(...).dimension``
insertion. What is here is the record and its refusals — a named
face is required, a location needs ``to=``, and basic does not
travel with a plus-minus band.
"""

from __future__ import annotations

import pytest

from kenforma.ui.dimension_place import (
    DEFAULT_ANGULAR, DEFAULT_NOMINAL, DimensionPlacement,
    default_kind, default_nominal, suggest_to_face,
)


class TestTheRecord:

    def test_it_keeps_a_named_face_and_to(self):
        got = DimensionPlacement(face='Boss.top', to='Boss.bottom')
        assert got.face == 'Boss.top'
        assert got.kind == 'LINEAR'
        assert got.nominal == DEFAULT_NOMINAL
        assert got.to == 'Boss.bottom'
        assert got.plus_minus is None
        assert not got.basic
        assert not got.is_single_face
        assert got.face_key == frozenset({'Boss.top', 'Boss.bottom'})

    def test_it_normalises_the_kind(self):
        got = DimensionPlacement(
            face='Cut1.wall', kind=' diametral ', nominal=9.931)
        assert got.kind == 'DIAMETRAL'
        assert got.is_single_face
        assert got.to == ''

    def test_it_keeps_a_plus_minus_band(self):
        got = DimensionPlacement(
            face='Boss.left', to='Boss.right', plus_minus=0.1)
        assert got.plus_minus == 0.1

    def test_it_keeps_basic(self):
        got = DimensionPlacement(
            face='Boss.left', to='Boss.right', basic=True)
        assert got.basic


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DimensionPlacement(face='', to='Boss.bottom')

    def test_unknown_kind(self):
        with pytest.raises(ValueError, match='nine DimensionKind'):
            DimensionPlacement(face='Boss.top', kind='WIDTH', to='x')

    def test_zero_nominal(self):
        with pytest.raises(ValueError, match='positive'):
            DimensionPlacement(face='Boss.top', to='Boss.bottom', nominal=0)

    def test_linear_needs_to(self):
        with pytest.raises(ValueError, match='to='):
            DimensionPlacement(face='Boss.top', kind='LINEAR')

    def test_diametral_refuses_to(self):
        with pytest.raises(ValueError, match='to='):
            DimensionPlacement(
                face='Cut1.wall', kind='DIAMETRAL', to='Boss.top')

    def test_same_face_twice(self):
        with pytest.raises(ValueError, match='two different faces'):
            DimensionPlacement(face='Boss.top', to='Boss.top')

    def test_basic_and_plus_minus(self):
        with pytest.raises(ValueError, match='basic'):
            DimensionPlacement(
                face='Boss.top', to='Boss.bottom',
                plus_minus=0.1, basic=True)

    def test_negative_plus_minus(self):
        with pytest.raises(ValueError, match='Plus-minus'):
            DimensionPlacement(
                face='Boss.top', to='Boss.bottom', plus_minus=-0.1)


class TestDefaults:

    def test_unknown_is_linear(self):
        assert default_kind('') == 'LINEAR'
        assert default_kind('planar') == 'LINEAR'

    def test_a_cylinder_is_diametral(self):
        assert default_kind('cylindrical') == 'DIAMETRAL'
        assert default_kind('cone') == 'DIAMETRAL'

    def test_angular_nominal_is_ninety(self):
        assert default_nominal('ANGULAR') == DEFAULT_ANGULAR

    def test_a_cylinder_radius_fills_diametral(self):
        assert default_nominal('DIAMETRAL', radius_mm=4.9655) == pytest.approx(
            9.931)

    def test_a_cylinder_radius_fills_radial(self):
        assert default_nominal('RADIAL', radius_mm=5.0) == pytest.approx(5.0)


class TestSuggestTo:

    def test_top_prefers_bottom(self):
        assert suggest_to_face(
            'Box.top', ('Box.side_0', 'Box.bottom', 'Lid.top')
        ) == 'Box.bottom'

    def test_sibling_when_no_opposite(self):
        assert suggest_to_face(
            'Box.side_0', ('Lid.top', 'Box.side_1')
        ) == 'Box.side_1'

    def test_empty_when_alone(self):
        assert suggest_to_face('Box.top', ()) == ''
