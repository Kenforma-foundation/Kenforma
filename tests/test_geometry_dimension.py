"""
tests/test_geometry_dimension.py
================================
D7 dimensions-only dataset — declaring size/location dimensions
on a part.

``kenforma/geometry/dimension.py``, ``NamedFace.dimension``,
``Part.dimensions``. Pure Python: part building and face
propagation need no OCC.

A dimension is a fact about the geometry, not of a sheet — Q2's
argument one object after ``Tolerance``. Two sheets that disagree
about a 40 mm width are two sheets one of which is wrong.

What this file is not
---------------------
It does not write STEP. The CAF / inspect half lives in
``test_step_dimensions``. Presentation PMI in 3D is
``test_geometry_presentation``. Plus-minus *graphics* live
in ``test_geometry_presentation_view``.
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.dimension import (
    DeclaredDimension,
    DimensionAlreadyDeclaredError,
    DimensionError,
    DimensionKind,
    PlusMinus,
    dimension_snippet,
    plus_minus_matches_tolerance,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _plate(name='plate') -> Part:
    part = Part(name=name, units=UnitSystem('mm', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def base(sk):
        A = sk.point(0.0 * mm,  0.0 * mm)
        B = sk.point(40.0 * mm, 0.0 * mm)
        C = sk.point(40.0 * mm, 40.0 * mm)
        D = sk.point(0.0 * mm,  40.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2),   sk.vertical(L4),
            sk.length(L1) == 40.0 * mm,
            sk.length(L2) == 40.0 * mm,
        )
        return sk

    part.extrude(base, depth=5.0 * mm, name='Boss1')
    return part


class TestDeclaring:

    def test_a_part_that_declares_nothing_has_an_empty_table(self):
        assert _plate().dimensions == ()

    def test_a_linear_width_is_on_the_part(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')

        (declared,) = part.dimensions
        assert type(declared) is DeclaredDimension
        assert declared.kind is DimensionKind.LINEAR
        assert declared.face_ids == ('Boss1.top', 'Boss1.bottom')
        assert declared.nominal == pytest.approx(5.0)

    def test_a_quantity_is_stored_in_millimetres(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 9.931 * mm)

        assert part.dimensions[0].nominal == pytest.approx(9.931)

    def test_a_bare_number_is_accepted_as_display_units(self):
        """ToleranceZone already takes 0.05; the dataset matches."""
        part = _plate()
        part.named_face('Boss1.top').dimension(DimensionKind.DIAMETRAL, 10)

        assert part.dimensions[0].nominal == pytest.approx(10.0)

    def test_the_same_kind_on_the_same_faces_is_refused(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')

        with pytest.raises(DimensionAlreadyDeclaredError, match='LINEAR'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 6.0 * mm, to='Boss1.bottom')

    def test_the_reverse_face_order_is_the_same_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')

        with pytest.raises(DimensionAlreadyDeclaredError):
            part.named_face('Boss1.bottom').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.top')

    def test_a_size_kind_refuses_to(self):
        part = _plate()
        with pytest.raises(ValueError, match='to='):
            part.named_face('Boss1.top').dimension(
                DimensionKind.DIAMETRAL, 10.0, to='Boss1.bottom')

    def test_a_linear_kind_requires_to(self):
        part = _plate()
        with pytest.raises(ValueError, match='to='):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0)

    def test_clear_drops_that_kind(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(DimensionKind.DIAMETRAL, 10)
        part.named_face('Boss1.top').dimension(DimensionKind.RADIAL, 5)
        part.clear_dimension('Boss1.top', DimensionKind.DIAMETRAL)

        assert [d.kind for d in part.dimensions] == [DimensionKind.RADIAL]

    def test_clear_without_kind_drops_every_row_naming_the_face(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0, to='Boss1.bottom')
        part.named_face('Boss1.top').dimension(DimensionKind.DIAMETRAL, 10)
        part.clear_dimension('Boss1.bottom')

        assert [d.kind for d in part.dimensions] == [DimensionKind.DIAMETRAL]

    def test_a_face_without_a_part_cannot_carry_one(self):
        from kenforma.geometry import FaceRegistry, FaceStatus, NamedFace

        registry = FaceRegistry()
        face = registry.add(NamedFace(
            identifier='orphan.top',
            status=FaceStatus.ACTIVE,
            created_by='x',
        ))
        with pytest.raises(DimensionError, match='owning Part'):
            face.dimension(DimensionKind.DIAMETRAL, 10)


class TestTheRecord:

    def test_kind_accepts_its_value_string(self):
        record = DeclaredDimension(kind='linear', face_ids=('A', 'B'),
                                   nominal=40.0)
        assert record.kind is DimensionKind.LINEAR

    def test_empty_faces_are_refused(self):
        with pytest.raises(ValueError, match='named-face'):
            DeclaredDimension(kind=DimensionKind.LINEAR, face_ids=())

    def test_str_names_the_kind_and_the_faces(self):
        record = DeclaredDimension(
            kind=DimensionKind.LINEAR,
            face_ids=('Boss1.top', 'Boss1.bottom'),
            nominal=5.0,
        )
        text = str(record)
        assert 'LINEAR' in text
        assert '5' in text
        assert 'Boss1.top' in text


class TestPlusMinus:

    def test_a_bilateral_band_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)

        (declared,) = part.dimensions
        assert isinstance(declared.plus_minus, PlusMinus)
        assert declared.plus_minus.plus == pytest.approx(0.1)
        assert declared.plus_minus.minus == pytest.approx(0.1)
        assert declared.plus_minus.is_bilateral
        assert '±0.100' in declared.as_text()
        assert '+/-0.100' in declared.as_text(ascii_only=True)
        assert 'plus_minus=0.1' in dimension_snippet(declared)

    def test_asymmetric_bounds_use_plus_and_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus=0.1 * mm, minus=0.05 * mm)

        band = part.dimensions[0].plus_minus
        assert band.plus == pytest.approx(0.1)
        assert band.minus == pytest.approx(0.05)
        assert not band.is_bilateral
        assert '+0.100 / -0.050' in part.dimensions[0].as_text()

    def test_a_negative_magnitude_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='magnitude'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0, to='Boss1.bottom',
                plus_minus=-0.1)

    def test_plus_minus_and_plus_together_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not both'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0, to='Boss1.bottom',
                plus_minus=0.1, plus=0.2)

    def test_omitting_the_band_leaves_none(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].plus_minus is None

    def test_matching_uses_upper_and_lower_not_the_glyph(self):
        """A duck-typed sheet band — geometry tests stay off the
        drawing annotation types. Same magnitudes, same hold."""

        class _Band:
            def __init__(self, plus, minus):
                self.plus, self.minus = plus, minus

            def upper_bound(self, value):
                return value + self.plus

            def lower_bound(self, value):
                return value - self.minus

        band = PlusMinus(plus=0.1, minus=0.05)
        assert plus_minus_matches_tolerance(band, _Band(0.1, 0.05))
        assert not plus_minus_matches_tolerance(band, _Band(0.1, 0.1))
        assert not plus_minus_matches_tolerance(band, None)

    def test_render_limits_is_high_dash_low(self):
        band = PlusMinus(plus=0.1, minus=0.1)
        assert band.render_limits(5.0) == '5.100-4.900'
        asymmetric = PlusMinus(plus=0.1, minus=0.05)
        assert asymmetric.render_limits(5.0) == '5.100-4.950'


class TestBasic:
    """Y14.5 §1.3.23 theoretically exact — part table, not the sheet."""

    def test_basic_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True)

        (declared,) = part.dimensions
        assert declared.basic is True
        assert declared.plus_minus is None
        assert 'BASIC' in declared.as_text()
        assert 'basic=True' in dimension_snippet(declared)

    def test_omitting_basic_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].basic is False
        assert 'BASIC' not in part.dimensions[0].as_text()

    def test_basic_and_a_plus_minus_band_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='theoretically exact'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                basic=True, plus_minus=0.1 * mm)

    def test_a_hand_built_record_refuses_the_same_pair(self):
        with pytest.raises(ValueError, match='theoretically exact'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                plus_minus=PlusMinus(plus=0.1, minus=0.1),
                basic=True,
            )


class TestOrigin:
    """Y14.5 §1.8.12 dimension origin — part table, not the sheet."""

    def test_origin_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.side_3').dimension(
            DimensionKind.ORIGIN, 40.0 * mm, to='Boss1.side_1')

        (declared,) = part.dimensions
        assert declared.kind is DimensionKind.ORIGIN
        assert declared.face_ids == ('Boss1.side_3', 'Boss1.side_1')
        assert declared.nominal == pytest.approx(40.0)
        assert 'ORIGIN' in declared.as_text()
        assert 'DimensionKind.ORIGIN' in dimension_snippet(declared)

    def test_origin_requires_to(self):
        part = _plate()
        with pytest.raises(ValueError, match='to='):
            part.named_face('Boss1.side_3').dimension(
                DimensionKind.ORIGIN, 40.0)

    def test_origin_and_linear_on_the_same_faces_are_two_kinds(self):
        part = _plate()
        part.named_face('Boss1.side_3').dimension(
            DimensionKind.LINEAR, 40.0 * mm, to='Boss1.side_1')
        part.named_face('Boss1.side_3').dimension(
            DimensionKind.ORIGIN, 40.0 * mm, to='Boss1.side_1')
        assert [d.kind for d in part.dimensions] == [
            DimensionKind.LINEAR, DimensionKind.ORIGIN,
        ]


class TestReference:
    """Y14.5 §1.7.6 informational — part table, not the sheet."""

    def test_reference_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            reference=True)

        (declared,) = part.dimensions
        assert declared.reference is True
        assert declared.basic is False
        assert declared.plus_minus is None
        assert 'REF' in declared.as_text()
        assert 'BASIC' not in declared.as_text()
        assert 'reference=True' in dimension_snippet(declared)

    def test_omitting_reference_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].reference is False
        assert 'REF' not in part.dimensions[0].as_text()

    def test_reference_and_a_plus_minus_band_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='information only'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                reference=True, plus_minus=0.1 * mm)

    def test_reference_and_basic_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='theoretically exact'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                basic=True, reference=True)

    def test_a_hand_built_record_refuses_the_same_pairs(self):
        with pytest.raises(ValueError, match='information only'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                plus_minus=PlusMinus(plus=0.1, minus=0.1),
                reference=True,
            )
        with pytest.raises(ValueError, match='theoretically exact'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                basic=True,
                reference=True,
            )


class TestLimit:
    """Y14.5 §1.7.5 high-low limits — part table, not the sheet."""

    def test_limit_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, limit=True)

        (declared,) = part.dimensions
        assert declared.limit is True
        assert declared.basic is False
        assert declared.reference is False
        assert declared.plus_minus is not None
        assert 'LIMIT' in declared.as_text()
        assert '5.100-4.900' in declared.as_text()
        assert '±' not in declared.as_text()
        assert 'limit=True' in dimension_snippet(declared)
        assert 'plus_minus=0.1' in dimension_snippet(declared)

    def test_omitting_limit_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        assert part.dimensions[0].limit is False
        assert 'LIMIT' not in part.dimensions[0].as_text()
        assert '±0.100' in part.dimensions[0].as_text()

    def test_limit_without_a_band_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='plus-minus band'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                limit=True)

    def test_limit_and_basic_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='theoretically exact'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                plus_minus=0.1 * mm, basic=True, limit=True)

    def test_limit_and_reference_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='information only'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                plus_minus=0.1 * mm, reference=True, limit=True)

    def test_a_hand_built_record_refuses_the_same_pairs(self):
        with pytest.raises(ValueError, match='plus-minus band'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                limit=True,
            )
        with pytest.raises(ValueError, match='theoretically exact'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                plus_minus=PlusMinus(plus=0.1, minus=0.1),
                basic=True,
                limit=True,
            )
        with pytest.raises(ValueError, match='information only'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                plus_minus=PlusMinus(plus=0.1, minus=0.1),
                reference=True,
                limit=True,
            )


class TestNotToScale:
    """Y14.5 §1.7.12 not-to-scale — part table, not the sheet."""

    def test_not_to_scale_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            not_to_scale=True)

        (declared,) = part.dimensions
        assert declared.not_to_scale is True
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.plus_minus is None
        assert 'NTS' in declared.as_text()
        assert 'BASIC' not in declared.as_text()
        assert 'not_to_scale=True' in dimension_snippet(declared)

    def test_omitting_not_to_scale_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].not_to_scale is False
        assert 'NTS' not in part.dimensions[0].as_text()

    def test_not_to_scale_keeps_a_plus_minus_band(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, not_to_scale=True)
        (declared,) = part.dimensions
        assert declared.not_to_scale is True
        assert declared.plus_minus is not None
        assert declared.plus_minus.is_bilateral
        assert '±0.100' in declared.as_text()
        assert 'NTS' in declared.as_text()
        assert 'plus_minus=0.1' in dimension_snippet(declared)
        assert 'not_to_scale=True' in dimension_snippet(declared)

    def test_not_to_scale_and_basic_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='theoretically exact'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                basic=True, not_to_scale=True)

    def test_not_to_scale_and_reference_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='information only'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                reference=True, not_to_scale=True)

    def test_not_to_scale_and_limit_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='stacks inspected'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                plus_minus=0.1 * mm, limit=True, not_to_scale=True)

    def test_a_hand_built_record_refuses_the_same_pairs(self):
        with pytest.raises(ValueError, match='theoretically exact'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                basic=True,
                not_to_scale=True,
            )
        with pytest.raises(ValueError, match='information only'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                reference=True,
                not_to_scale=True,
            )
        with pytest.raises(ValueError, match='stacks inspected'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                plus_minus=PlusMinus(plus=0.1, minus=0.1),
                limit=True,
                not_to_scale=True,
            )


class TestSingleLimit:
    """Y14.5 §5.5 single-limit — part table, not the sheet."""

    def test_maximum_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            maximum=True)

        (declared,) = part.dimensions
        assert declared.maximum is True
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert declared.plus_minus is None
        assert 'MAX' in declared.as_text()
        assert 'MIN' not in declared.as_text()
        assert 'BASIC' not in declared.as_text()
        assert 'maximum=True' in dimension_snippet(declared)

    def test_minimum_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            minimum=True)

        (declared,) = part.dimensions
        assert declared.minimum is True
        assert declared.maximum is False
        assert declared.plus_minus is None
        assert 'MIN' in declared.as_text()
        assert 'MAX' not in declared.as_text()
        assert 'minimum=True' in dimension_snippet(declared)

    def test_omitting_single_limit_leaves_both_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].maximum is False
        assert part.dimensions[0].minimum is False
        assert 'MAX' not in part.dimensions[0].as_text()
        assert 'MIN' not in part.dimensions[0].as_text()

    def test_maximum_and_minimum_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='MAX or MIN'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                maximum=True, minimum=True)

    def test_single_limit_and_plus_minus_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='plus-minus band'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                plus_minus=0.1 * mm, maximum=True)
        with pytest.raises(ValueError, match='plus-minus band'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                plus_minus=0.1 * mm, minimum=True)

    def test_single_limit_and_basic_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='theoretically exact'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                basic=True, maximum=True)

    def test_single_limit_and_reference_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='information only'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                reference=True, minimum=True)

    def test_single_limit_and_limit_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='stacks inspected'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                plus_minus=0.1 * mm, limit=True, maximum=True)

    def test_single_limit_and_not_to_scale_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not-to-scale'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                not_to_scale=True, minimum=True)

    def test_a_hand_built_record_refuses_the_same_pairs(self):
        with pytest.raises(ValueError, match='MAX or MIN'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                maximum=True,
                minimum=True,
            )
        with pytest.raises(ValueError, match='plus-minus band'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                plus_minus=PlusMinus(plus=0.1, minus=0.1),
                maximum=True,
            )
        with pytest.raises(ValueError, match='theoretically exact'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                basic=True,
                maximum=True,
            )
        with pytest.raises(ValueError, match='information only'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                reference=True,
                minimum=True,
            )
        with pytest.raises(ValueError, match='stacks inspected'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                plus_minus=PlusMinus(plus=0.1, minus=0.1),
                limit=True,
                maximum=True,
            )
        with pytest.raises(ValueError, match='not-to-scale'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                not_to_scale=True,
                minimum=True,
            )


class TestRepetitive:
    """Y14.5 §1.8.13 nX — part table, not the sheet."""

    def test_places_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4)

        (declared,) = part.dimensions
        assert declared.places == 4
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert '4X' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)

    def test_omitting_places_leaves_none(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].places is None
        assert 'X ' not in part.dimensions[0].as_text()
        assert 'places=' not in dimension_snippet(part.dimensions[0])

    def test_places_composes_with_maximum(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, maximum=True)
        (declared,) = part.dimensions
        assert declared.places == 4
        assert declared.maximum is True
        assert '4X' in declared.as_text()
        assert 'MAX' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'maximum=True' in dimension_snippet(declared)

    def test_places_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=3)
        (declared,) = part.dimensions
        assert declared.places == 3
        assert declared.plus_minus is not None
        assert '3X' in declared.as_text()

    def test_one_place_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='two or more'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                places=1)

    def test_zero_and_negative_places_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='two or more'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                places=0)
        with pytest.raises(ValueError, match='two or more'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                places=-2)

    def test_a_bool_or_size_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='integer count'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                places=True)
        with pytest.raises(ValueError, match='integer count'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                places=4.0)
        with pytest.raises(ValueError, match='integer count'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                places=4 * mm)

    def test_a_hand_built_record_refuses_the_same(self):
        with pytest.raises(ValueError, match='two or more'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                places=1,
            )
        with pytest.raises(ValueError, match='integer count'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                places=True,
            )


class TestStatistical:
    """Y14.5 §2.17 ST — part table, not the sheet."""

    def test_statistical_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True)

        (declared,) = part.dimensions
        assert declared.statistical is True
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert declared.plus_minus is not None
        assert 'ST' in declared.as_text()
        assert '±0.100' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'plus_minus=0.1' in dimension_snippet(declared)

    def test_omitting_statistical_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        assert part.dimensions[0].statistical is False
        assert 'ST' not in part.dimensions[0].as_text()
        assert 'statistical=' not in dimension_snippet(part.dimensions[0])

    def test_statistical_without_a_band_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='plus-minus band'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                statistical=True)

    def test_statistical_and_basic_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='theoretically exact'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                basic=True, statistical=True)

    def test_statistical_and_reference_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='information only'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                reference=True, statistical=True)

    def test_statistical_and_single_limit_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='single-limit'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                maximum=True, statistical=True)
        with pytest.raises(ValueError, match='single-limit'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                minimum=True, statistical=True)

    def test_statistical_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, places=4, statistical=True)
        (declared,) = part.dimensions
        assert declared.statistical is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'ST' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'statistical=True' in dimension_snippet(declared)

    def test_statistical_composes_with_limit(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, limit=True, statistical=True)
        (declared,) = part.dimensions
        assert declared.statistical is True
        assert declared.limit is True
        assert 'LIMIT' in declared.as_text()
        assert 'ST' in declared.as_text()
        assert '5.100-4.900' in declared.as_text()

    def test_statistical_composes_with_not_to_scale(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, not_to_scale=True, statistical=True)
        (declared,) = part.dimensions
        assert declared.statistical is True
        assert declared.not_to_scale is True
        assert 'NTS' in declared.as_text()
        assert 'ST' in declared.as_text()

    def test_a_hand_built_record_refuses_the_same_pairs(self):
        with pytest.raises(ValueError, match='plus-minus band'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                statistical=True,
            )
        with pytest.raises(ValueError, match='theoretically exact'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                basic=True,
                statistical=True,
            )
        with pytest.raises(ValueError, match='information only'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                reference=True,
                statistical=True,
            )
        with pytest.raises(ValueError, match='single-limit'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                maximum=True,
                statistical=True,
            )


class TestArcLength:
    """Y14.5 §1.8.11 arc length — part table, not the sheet."""

    def test_arc_length_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arc_length=True)

        (declared,) = part.dimensions
        assert declared.arc_length is True
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'ARC' in declared.as_text()
        assert 'arc_length=True' in dimension_snippet(declared)

    def test_omitting_arc_length_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].arc_length is False
        assert 'ARC' not in part.dimensions[0].as_text()
        assert 'arc_length=' not in dimension_snippet(part.dimensions[0])

    def test_arc_length_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, arc_length=True)
        (declared,) = part.dimensions
        assert declared.arc_length is True
        assert declared.plus_minus is not None
        assert 'ARC' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_arc_length_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, arc_length=True)
        (declared,) = part.dimensions
        assert declared.arc_length is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'ARC' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'arc_length=True' in dimension_snippet(declared)

    def test_arc_length_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True, arc_length=True)
        (declared,) = part.dimensions
        assert declared.arc_length is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'ARC' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'arc_length=True' in dimension_snippet(declared)

    def test_arc_length_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, arc_length=True)
        (declared,) = part.dimensions
        assert declared.arc_length is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'ARC' in declared.as_text()

    def test_angular_arc_length_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='included angle'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                arc_length=True)

    def test_a_hand_built_record_refuses_angular(self):
        with pytest.raises(ValueError, match='included angle'):
            DeclaredDimension(
                kind=DimensionKind.ANGULAR,
                face_ids=('Boss1.top', 'Boss1.right'),
                nominal=90.0,
                arc_length=True,
            )


class TestSpherical:
    """Y14.5 §1.8.1 / §1.8.2.5 spherical size — part table, not the sheet."""

    def test_spherical_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm, spherical=True)

        (declared,) = part.dimensions
        assert declared.spherical is True
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'SPH' in declared.as_text()
        assert 'spherical=True' in dimension_snippet(declared)

    def test_omitting_spherical_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        assert part.dimensions[0].spherical is False
        assert 'SPH' not in part.dimensions[0].as_text()
        assert 'spherical=' not in dimension_snippet(part.dimensions[0])

    def test_spherical_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm,
            plus_minus=0.1 * mm, spherical=True)
        (declared,) = part.dimensions
        assert declared.spherical is True
        assert declared.plus_minus is not None
        assert 'SPH' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_spherical_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm, places=4, spherical=True)
        (declared,) = part.dimensions
        assert declared.spherical is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'SPH' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'spherical=True' in dimension_snippet(declared)

    def test_spherical_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm,
            plus_minus=0.1 * mm, statistical=True, spherical=True)
        (declared,) = part.dimensions
        assert declared.spherical is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'SPH' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'spherical=True' in dimension_snippet(declared)

    def test_spherical_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm, basic=True, spherical=True)
        (declared,) = part.dimensions
        assert declared.spherical is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'SPH' in declared.as_text()

    def test_spherical_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm,
            arc_length=True, spherical=True)
        (declared,) = part.dimensions
        assert declared.spherical is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'SPH' in declared.as_text()

    def test_a_radial_may_be_spherical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, spherical=True)
        (declared,) = part.dimensions
        assert declared.kind is DimensionKind.RADIAL
        assert declared.spherical is True
        assert 'SPH' in declared.as_text()

    def test_a_through_line_diameter_may_be_spherical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 9.0 * mm, spherical=True)
        (declared,) = part.dimensions
        assert declared.kind is DimensionKind.DIAMETER
        assert declared.spherical is True

    def test_a_linear_spherical_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a spherical size'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                spherical=True)

    def test_an_angular_spherical_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a spherical size'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                spherical=True)

    def test_a_hand_built_record_refuses_a_location(self):
        with pytest.raises(ValueError, match='not a spherical size'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                spherical=True,
            )
        with pytest.raises(ValueError, match='not a spherical size'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=9.0,
                spherical=True,
            )
        with pytest.raises(ValueError, match='not a spherical size'):
            DeclaredDimension(
                kind=DimensionKind.ORDINATE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                spherical=True,
            )


class TestControlledRadius:
    """Y14.5 §1.8.2.1 controlled radius — part table, not the sheet."""

    def test_controlled_radius_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, controlled_radius=True)

        (declared,) = part.dimensions
        assert declared.controlled_radius is True
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'CR' in declared.as_text()
        assert 'controlled_radius=True' in dimension_snippet(declared)

    def test_omitting_controlled_radius_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        assert part.dimensions[0].controlled_radius is False
        assert ' CR' not in part.dimensions[0].as_text()
        assert 'controlled_radius=' not in dimension_snippet(
            part.dimensions[0])

    def test_controlled_radius_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm,
            plus_minus=0.1 * mm, controlled_radius=True)
        (declared,) = part.dimensions
        assert declared.controlled_radius is True
        assert declared.plus_minus is not None
        assert 'CR' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_controlled_radius_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, places=4,
            controlled_radius=True)
        (declared,) = part.dimensions
        assert declared.controlled_radius is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'CR' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'controlled_radius=True' in dimension_snippet(declared)

    def test_controlled_radius_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm,
            plus_minus=0.1 * mm, statistical=True,
            controlled_radius=True)
        (declared,) = part.dimensions
        assert declared.controlled_radius is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'CR' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'controlled_radius=True' in dimension_snippet(declared)

    def test_controlled_radius_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, basic=True,
            controlled_radius=True)
        (declared,) = part.dimensions
        assert declared.controlled_radius is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'CR' in declared.as_text()

    def test_controlled_radius_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm,
            arc_length=True, controlled_radius=True)
        (declared,) = part.dimensions
        assert declared.controlled_radius is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'CR' in declared.as_text()

    def test_a_spherical_controlled_radius_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='both spherical and'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.RADIAL, 4.5 * mm,
                spherical=True, controlled_radius=True)

    def test_a_diametral_controlled_radius_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a controlled radius'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.DIAMETRAL, 9.0 * mm,
                controlled_radius=True)

    def test_a_through_line_controlled_radius_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a controlled radius'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.DIAMETER, 9.0 * mm,
                controlled_radius=True)

    def test_a_linear_controlled_radius_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a controlled radius'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                controlled_radius=True)

    def test_an_angular_controlled_radius_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a controlled radius'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                controlled_radius=True)

    def test_a_hand_built_record_refuses_a_size_that_is_not_a_radius(self):
        with pytest.raises(ValueError, match='not a controlled radius'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=9.0,
                controlled_radius=True,
            )
        with pytest.raises(ValueError, match='not a controlled radius'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=9.0,
                controlled_radius=True,
            )
        with pytest.raises(ValueError, match='both spherical and'):
            DeclaredDimension(
                kind=DimensionKind.RADIAL,
                face_ids=('Cut1.wall',),
                nominal=4.5,
                spherical=True,
                controlled_radius=True,
            )


class TestSquare:
    """Y14.5 §6.3.16 square size — part table, not the sheet."""

    def test_square_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            square=True)

        (declared,) = part.dimensions
        assert declared.square is True
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'SQ' in declared.as_text()
        assert 'square=True' in dimension_snippet(declared)

    def test_omitting_square_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].square is False
        assert ' SQ' not in part.dimensions[0].as_text()
        assert 'square=' not in dimension_snippet(part.dimensions[0])

    def test_square_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, square=True)
        (declared,) = part.dimensions
        assert declared.square is True
        assert declared.plus_minus is not None
        assert 'SQ' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_square_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, square=True)
        (declared,) = part.dimensions
        assert declared.square is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'SQ' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'square=True' in dimension_snippet(declared)

    def test_square_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True, square=True)
        (declared,) = part.dimensions
        assert declared.square is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'SQ' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'square=True' in dimension_snippet(declared)

    def test_square_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, square=True)
        (declared,) = part.dimensions
        assert declared.square is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'SQ' in declared.as_text()

    def test_square_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arc_length=True, square=True)
        (declared,) = part.dimensions
        assert declared.square is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'SQ' in declared.as_text()

    def test_a_radial_square_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a square size'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.RADIAL, 4.5 * mm, square=True)

    def test_a_diametral_square_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a square size'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.DIAMETRAL, 9.0 * mm, square=True)

    def test_a_through_line_square_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a square size'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.DIAMETER, 9.0 * mm, square=True)

    def test_an_angular_square_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a square size'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                square=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_linear(self):
        with pytest.raises(ValueError, match='not a square size'):
            DeclaredDimension(
                kind=DimensionKind.RADIAL,
                face_ids=('Cut1.wall',),
                nominal=4.5,
                square=True,
            )
        with pytest.raises(ValueError, match='not a square size'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=9.0,
                square=True,
            )
        with pytest.raises(ValueError, match='not a square size'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                square=True,
            )
        with pytest.raises(ValueError, match='not a spherical size'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                spherical=True,
                square=True,
            )
        with pytest.raises(ValueError, match='not a controlled radius'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                controlled_radius=True,
                square=True,
            )


class TestDepth:
    """Y14.5 §1.8.7 depth / deep — part table, not the sheet."""

    def test_depth_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            depth=True)

        (declared,) = part.dimensions
        assert declared.depth is True
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'DP' in declared.as_text()
        assert 'depth=True' in dimension_snippet(declared)

    def test_omitting_depth_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].depth is False
        assert ' DP' not in part.dimensions[0].as_text()
        assert 'depth=' not in dimension_snippet(part.dimensions[0])

    def test_depth_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, depth=True)
        (declared,) = part.dimensions
        assert declared.depth is True
        assert declared.plus_minus is not None
        assert 'DP' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_depth_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, depth=True)
        (declared,) = part.dimensions
        assert declared.depth is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'DP' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'depth=True' in dimension_snippet(declared)

    def test_depth_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True, depth=True)
        (declared,) = part.dimensions
        assert declared.depth is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'DP' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'depth=True' in dimension_snippet(declared)

    def test_depth_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, depth=True)
        (declared,) = part.dimensions
        assert declared.depth is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'DP' in declared.as_text()

    def test_depth_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arc_length=True, depth=True)
        (declared,) = part.dimensions
        assert declared.depth is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'DP' in declared.as_text()

    def test_a_radial_depth_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a depth'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.RADIAL, 4.5 * mm, depth=True)

    def test_a_diametral_depth_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a depth'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.DIAMETRAL, 9.0 * mm, depth=True)

    def test_a_through_line_depth_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a depth'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.DIAMETER, 9.0 * mm, depth=True)

    def test_an_angular_depth_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a depth'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                depth=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_linear(self):
        with pytest.raises(ValueError, match='not a depth'):
            DeclaredDimension(
                kind=DimensionKind.RADIAL,
                face_ids=('Cut1.wall',),
                nominal=4.5,
                depth=True,
            )
        with pytest.raises(ValueError, match='not a depth'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=9.0,
                depth=True,
            )
        with pytest.raises(ValueError, match='not a depth'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                depth=True,
            )
        with pytest.raises(ValueError, match='not a spherical size'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                spherical=True,
                depth=True,
            )
        with pytest.raises(ValueError, match='not a controlled radius'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                controlled_radius=True,
                depth=True,
            )
        with pytest.raises(ValueError, match='both square and'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                square=True,
                depth=True,
            )


class TestCounterbore:
    """Y14.5 §6.3.12 counterbore — part table, not the sheet."""

    def test_counterbore_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm, counterbore=True)

        (declared,) = part.dimensions
        assert declared.counterbore is True
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'CB' in declared.as_text()
        assert 'counterbore=True' in dimension_snippet(declared)

    def test_omitting_counterbore_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm)
        assert part.dimensions[0].counterbore is False
        assert ' CB' not in part.dimensions[0].as_text()
        assert 'counterbore=' not in dimension_snippet(part.dimensions[0])

    def test_counterbore_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm,
            plus_minus=0.1 * mm, counterbore=True)
        (declared,) = part.dimensions
        assert declared.counterbore is True
        assert declared.plus_minus is not None
        assert 'CB' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_counterbore_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm, places=4, counterbore=True)
        (declared,) = part.dimensions
        assert declared.counterbore is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'CB' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'counterbore=True' in dimension_snippet(declared)

    def test_counterbore_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm,
            plus_minus=0.1 * mm, statistical=True, counterbore=True)
        (declared,) = part.dimensions
        assert declared.counterbore is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'CB' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'counterbore=True' in dimension_snippet(declared)

    def test_counterbore_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm, basic=True, counterbore=True)
        (declared,) = part.dimensions
        assert declared.counterbore is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'CB' in declared.as_text()

    def test_counterbore_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm,
            arc_length=True, counterbore=True)
        (declared,) = part.dimensions
        assert declared.counterbore is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'CB' in declared.as_text()

    def test_a_through_line_counterbore_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm, counterbore=True)
        (declared,) = part.dimensions
        assert declared.counterbore is True
        assert declared.kind is DimensionKind.DIAMETER
        assert 'CB' in declared.as_text()

    def test_a_linear_counterbore_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a counterbore'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 14.0 * mm, to='Boss1.bottom',
                counterbore=True)

    def test_a_radial_counterbore_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a counterbore'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.RADIAL, 4.5 * mm, counterbore=True)

    def test_an_angular_counterbore_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a counterbore'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                counterbore=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_diametral(self):
        with pytest.raises(ValueError, match='not a counterbore'):
            DeclaredDimension(
                kind=DimensionKind.RADIAL,
                face_ids=('Cut1.wall',),
                nominal=4.5,
                counterbore=True,
            )
        with pytest.raises(ValueError, match='not a counterbore'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=9.0,
                counterbore=True,
            )
        with pytest.raises(ValueError, match='not a counterbore'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=14.0,
                counterbore=True,
            )
        with pytest.raises(ValueError, match='not a counterbore'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=14.0,
                counterbore=True,
            )
        with pytest.raises(ValueError, match='both spherical and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=14.0,
                spherical=True,
                counterbore=True,
            )
        with pytest.raises(ValueError, match='not a square size'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=14.0,
                square=True,
                counterbore=True,
            )
        with pytest.raises(ValueError, match='not a depth'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=14.0,
                depth=True,
                counterbore=True,
            )
        with pytest.raises(ValueError, match='not a controlled radius'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=14.0,
                controlled_radius=True,
                counterbore=True,
            )


class TestCountersink:
    """Y14.5 §6.3.13 countersink — part table, not the sheet."""

    def test_countersink_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm, countersink=True)

        (declared,) = part.dimensions
        assert declared.countersink is True
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'CS' in declared.as_text()
        assert 'countersink=True' in dimension_snippet(declared)

    def test_omitting_countersink_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm)
        assert part.dimensions[0].countersink is False
        assert ' CS' not in part.dimensions[0].as_text()
        assert 'countersink=' not in dimension_snippet(part.dimensions[0])

    def test_countersink_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm,
            plus_minus=0.1 * mm, countersink=True)
        (declared,) = part.dimensions
        assert declared.countersink is True
        assert declared.plus_minus is not None
        assert 'CS' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_countersink_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm, places=4, countersink=True)
        (declared,) = part.dimensions
        assert declared.countersink is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'CS' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'countersink=True' in dimension_snippet(declared)

    def test_countersink_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm,
            plus_minus=0.1 * mm, statistical=True, countersink=True)
        (declared,) = part.dimensions
        assert declared.countersink is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'CS' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'countersink=True' in dimension_snippet(declared)

    def test_countersink_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm, basic=True, countersink=True)
        (declared,) = part.dimensions
        assert declared.countersink is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'CS' in declared.as_text()

    def test_countersink_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm,
            arc_length=True, countersink=True)
        (declared,) = part.dimensions
        assert declared.countersink is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'CS' in declared.as_text()

    def test_a_through_line_countersink_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm, countersink=True)
        (declared,) = part.dimensions
        assert declared.countersink is True
        assert declared.kind is DimensionKind.DIAMETER
        assert 'CS' in declared.as_text()

    def test_a_linear_countersink_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a countersink'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 16.0 * mm, to='Boss1.bottom',
                countersink=True)

    def test_a_radial_countersink_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a countersink'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.RADIAL, 4.5 * mm, countersink=True)

    def test_an_angular_countersink_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a countersink'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                countersink=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_diametral(self):
        with pytest.raises(ValueError, match='not a countersink'):
            DeclaredDimension(
                kind=DimensionKind.RADIAL,
                face_ids=('Cut1.wall',),
                nominal=4.5,
                countersink=True,
            )
        with pytest.raises(ValueError, match='not a countersink'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=9.0,
                countersink=True,
            )
        with pytest.raises(ValueError, match='not a countersink'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=16.0,
                countersink=True,
            )
        with pytest.raises(ValueError, match='not a countersink'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=16.0,
                countersink=True,
            )
        with pytest.raises(ValueError, match='both spherical and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                spherical=True,
                countersink=True,
            )
        with pytest.raises(ValueError, match='not a square size'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                square=True,
                countersink=True,
            )
        with pytest.raises(ValueError, match='not a depth'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                depth=True,
                countersink=True,
            )
        with pytest.raises(ValueError, match='not a controlled radius'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                controlled_radius=True,
                countersink=True,
            )
        with pytest.raises(ValueError, match='both counterbore and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                counterbore=True,
                countersink=True,
            )


class TestSpotface:
    """Y14.5 hole-callout SF — part table, not the sheet."""

    def test_spotface_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm, spotface=True)

        (declared,) = part.dimensions
        assert declared.spotface is True
        assert declared.countersink is False
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'SF' in declared.as_text()
        assert 'spotface=True' in dimension_snippet(declared)

    def test_omitting_spotface_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm)
        assert part.dimensions[0].spotface is False
        assert ' SF' not in part.dimensions[0].as_text()
        assert 'spotface=' not in dimension_snippet(part.dimensions[0])

    def test_spotface_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm,
            plus_minus=0.1 * mm, spotface=True)
        (declared,) = part.dimensions
        assert declared.spotface is True
        assert declared.plus_minus is not None
        assert 'SF' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_spotface_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm, places=4, spotface=True)
        (declared,) = part.dimensions
        assert declared.spotface is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'SF' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'spotface=True' in dimension_snippet(declared)

    def test_spotface_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm,
            plus_minus=0.1 * mm, statistical=True, spotface=True)
        (declared,) = part.dimensions
        assert declared.spotface is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'SF' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'spotface=True' in dimension_snippet(declared)

    def test_spotface_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm, basic=True, spotface=True)
        (declared,) = part.dimensions
        assert declared.spotface is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'SF' in declared.as_text()

    def test_spotface_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm,
            arc_length=True, spotface=True)
        (declared,) = part.dimensions
        assert declared.spotface is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'SF' in declared.as_text()

    def test_a_through_line_spotface_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 14.0 * mm, spotface=True)
        (declared,) = part.dimensions
        assert declared.spotface is True
        assert declared.kind is DimensionKind.DIAMETER
        assert 'SF' in declared.as_text()

    def test_a_linear_spotface_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a spotface'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 14.0 * mm, to='Boss1.bottom',
                spotface=True)

    def test_a_radial_spotface_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a spotface'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.RADIAL, 4.5 * mm, spotface=True)

    def test_an_angular_spotface_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a spotface'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                spotface=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_diametral(self):
        with pytest.raises(ValueError, match='not a spotface'):
            DeclaredDimension(
                kind=DimensionKind.RADIAL,
                face_ids=('Cut1.wall',),
                nominal=4.5,
                spotface=True,
            )
        with pytest.raises(ValueError, match='not a spotface'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=9.0,
                spotface=True,
            )
        with pytest.raises(ValueError, match='not a spotface'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=14.0,
                spotface=True,
            )
        with pytest.raises(ValueError, match='not a spotface'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=14.0,
                spotface=True,
            )
        with pytest.raises(ValueError, match='both spherical and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=14.0,
                spherical=True,
                spotface=True,
            )
        with pytest.raises(ValueError, match='not a square size'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=14.0,
                square=True,
                spotface=True,
            )
        with pytest.raises(ValueError, match='not a depth'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=14.0,
                depth=True,
                spotface=True,
            )
        with pytest.raises(ValueError, match='not a controlled radius'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=14.0,
                controlled_radius=True,
                spotface=True,
            )
        with pytest.raises(ValueError, match='both counterbore and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=14.0,
                counterbore=True,
                spotface=True,
            )
        with pytest.raises(ValueError, match='both countersink and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=14.0,
                countersink=True,
                spotface=True,
            )


class TestTaper:
    """Y14.5 §2.13 conical taper — part table, not the sheet."""

    def test_taper_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm, taper=True)

        (declared,) = part.dimensions
        assert declared.taper is True
        assert declared.spotface is False
        assert declared.countersink is False
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'TP' in declared.as_text()
        assert 'taper=True' in dimension_snippet(declared)

    def test_omitting_taper_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm)
        assert part.dimensions[0].taper is False
        assert ' TP' not in part.dimensions[0].as_text()
        assert 'taper=' not in dimension_snippet(part.dimensions[0])

    def test_taper_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm,
            plus_minus=0.1 * mm, taper=True)
        (declared,) = part.dimensions
        assert declared.taper is True
        assert declared.plus_minus is not None
        assert 'TP' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_taper_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm, places=4, taper=True)
        (declared,) = part.dimensions
        assert declared.taper is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'TP' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'taper=True' in dimension_snippet(declared)

    def test_taper_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm,
            plus_minus=0.1 * mm, statistical=True, taper=True)
        (declared,) = part.dimensions
        assert declared.taper is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'TP' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'taper=True' in dimension_snippet(declared)

    def test_taper_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm, basic=True, taper=True)
        (declared,) = part.dimensions
        assert declared.taper is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'TP' in declared.as_text()

    def test_taper_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm,
            arc_length=True, taper=True)
        (declared,) = part.dimensions
        assert declared.taper is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'TP' in declared.as_text()

    def test_a_through_line_taper_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 16.0 * mm, taper=True)
        (declared,) = part.dimensions
        assert declared.taper is True
        assert declared.kind is DimensionKind.DIAMETER
        assert 'TP' in declared.as_text()

    def test_a_linear_taper_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a taper'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 16.0 * mm, to='Boss1.bottom',
                taper=True)

    def test_a_radial_taper_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a taper'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.RADIAL, 4.5 * mm, taper=True)

    def test_an_angular_taper_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a taper'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                taper=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_diametral(self):
        with pytest.raises(ValueError, match='not a taper'):
            DeclaredDimension(
                kind=DimensionKind.RADIAL,
                face_ids=('Cut1.wall',),
                nominal=4.5,
                taper=True,
            )
        with pytest.raises(ValueError, match='not a taper'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=9.0,
                taper=True,
            )
        with pytest.raises(ValueError, match='not a taper'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=16.0,
                taper=True,
            )
        with pytest.raises(ValueError, match='not a taper'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=16.0,
                taper=True,
            )
        with pytest.raises(ValueError, match='both spherical and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                spherical=True,
                taper=True,
            )
        with pytest.raises(ValueError, match='not a square size'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                square=True,
                taper=True,
            )
        with pytest.raises(ValueError, match='not a depth'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                depth=True,
                taper=True,
            )
        with pytest.raises(ValueError, match='not a controlled radius'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                controlled_radius=True,
                taper=True,
            )
        with pytest.raises(ValueError, match='both counterbore and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                counterbore=True,
                taper=True,
            )
        with pytest.raises(ValueError, match='both countersink and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                countersink=True,
                taper=True,
            )
        with pytest.raises(ValueError, match='both spotface and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                spotface=True,
                taper=True,
            )


class TestSlope:
    """Y14.5 §2.14 slope — part table, not the sheet."""

    def test_slope_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            slope=True)

        (declared,) = part.dimensions
        assert declared.slope is True
        assert declared.taper is False
        assert declared.spotface is False
        assert declared.countersink is False
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'SL' in declared.as_text()
        assert 'slope=True' in dimension_snippet(declared)

    def test_omitting_slope_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].slope is False
        assert ' SL' not in part.dimensions[0].as_text()
        assert 'slope=' not in dimension_snippet(part.dimensions[0])

    def test_slope_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, slope=True)
        (declared,) = part.dimensions
        assert declared.slope is True
        assert declared.plus_minus is not None
        assert 'SL' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_slope_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, slope=True)
        (declared,) = part.dimensions
        assert declared.slope is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'SL' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'slope=True' in dimension_snippet(declared)

    def test_slope_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True, slope=True)
        (declared,) = part.dimensions
        assert declared.slope is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'SL' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'slope=True' in dimension_snippet(declared)

    def test_slope_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, slope=True)
        (declared,) = part.dimensions
        assert declared.slope is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'SL' in declared.as_text()

    def test_slope_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arc_length=True, slope=True)
        (declared,) = part.dimensions
        assert declared.slope is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'SL' in declared.as_text()

    def test_a_radial_slope_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a slope'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.RADIAL, 4.5 * mm, slope=True)

    def test_a_diametral_slope_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a slope'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.DIAMETRAL, 9.0 * mm, slope=True)

    def test_a_through_line_slope_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a slope'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.DIAMETER, 9.0 * mm, slope=True)

    def test_an_angular_slope_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a slope'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                slope=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_linear(self):
        with pytest.raises(ValueError, match='not a slope'):
            DeclaredDimension(
                kind=DimensionKind.RADIAL,
                face_ids=('Cut1.wall',),
                nominal=4.5,
                slope=True,
            )
        with pytest.raises(ValueError, match='not a slope'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=9.0,
                slope=True,
            )
        with pytest.raises(ValueError, match='not a slope'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                slope=True,
            )
        with pytest.raises(ValueError, match='not a slope'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                taper=True,
                slope=True,
            )
        with pytest.raises(ValueError, match='not a spherical size'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                spherical=True,
                slope=True,
            )
        with pytest.raises(ValueError, match='both square and'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                square=True,
                slope=True,
            )
        with pytest.raises(ValueError, match='both depth and'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                depth=True,
                slope=True,
            )
        with pytest.raises(ValueError, match='not a controlled radius'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                controlled_radius=True,
                slope=True,
            )


class TestChamfer:
    """Y14.5 §4.5.16.1 45° chamfer note — part table, not the sheet."""

    def test_chamfer_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            chamfer=True)

        (declared,) = part.dimensions
        assert declared.chamfer is True
        assert declared.slope is False
        assert declared.taper is False
        assert declared.spotface is False
        assert declared.countersink is False
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'CH' in declared.as_text()
        assert 'chamfer=True' in dimension_snippet(declared)

    def test_omitting_chamfer_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].chamfer is False
        assert ' CH' not in part.dimensions[0].as_text()
        assert 'chamfer=' not in dimension_snippet(part.dimensions[0])

    def test_chamfer_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, chamfer=True)
        (declared,) = part.dimensions
        assert declared.chamfer is True
        assert declared.plus_minus is not None
        assert 'CH' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_chamfer_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            places=4, chamfer=True)
        (declared,) = part.dimensions
        assert declared.chamfer is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'CH' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'chamfer=True' in dimension_snippet(declared)

    def test_chamfer_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True, chamfer=True)
        (declared,) = part.dimensions
        assert declared.chamfer is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'CH' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'chamfer=True' in dimension_snippet(declared)

    def test_chamfer_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            basic=True, chamfer=True)
        (declared,) = part.dimensions
        assert declared.chamfer is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'CH' in declared.as_text()

    def test_chamfer_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            arc_length=True, chamfer=True)
        (declared,) = part.dimensions
        assert declared.chamfer is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'CH' in declared.as_text()

    def test_a_radial_chamfer_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a chamfer'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.RADIAL, 4.5 * mm, chamfer=True)

    def test_a_diametral_chamfer_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a chamfer'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.DIAMETRAL, 9.0 * mm, chamfer=True)

    def test_a_through_line_chamfer_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a chamfer'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.DIAMETER, 9.0 * mm, chamfer=True)

    def test_an_angular_chamfer_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a chamfer'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                chamfer=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_linear(self):
        with pytest.raises(ValueError, match='not a chamfer'):
            DeclaredDimension(
                kind=DimensionKind.RADIAL,
                face_ids=('Cut1.wall',),
                nominal=4.5,
                chamfer=True,
            )
        with pytest.raises(ValueError, match='not a chamfer'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=9.0,
                chamfer=True,
            )
        with pytest.raises(ValueError, match='not a chamfer'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=5.0,
                chamfer=True,
            )
        with pytest.raises(ValueError, match='not a chamfer'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=16.0,
                taper=True,
                chamfer=True,
            )
        with pytest.raises(ValueError, match='not a spherical size'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=2.0,
                spherical=True,
                chamfer=True,
            )
        with pytest.raises(ValueError, match='both square and'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=2.0,
                square=True,
                chamfer=True,
            )
        with pytest.raises(ValueError, match='both depth and'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=2.0,
                depth=True,
                chamfer=True,
            )
        with pytest.raises(ValueError, match='not a controlled radius'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=2.0,
                controlled_radius=True,
                chamfer=True,
            )
        with pytest.raises(ValueError, match='both slope and'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=2.0,
                slope=True,
                chamfer=True,
            )


class TestThru:
    """Y14.5 hole-callout THRU — part table, not the sheet."""

    def test_thru_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True)

        (declared,) = part.dimensions
        assert declared.thru is True
        assert declared.chamfer is False
        assert declared.slope is False
        assert declared.taper is False
        assert declared.spotface is False
        assert declared.countersink is False
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'THRU' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)

    def test_omitting_thru_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm)
        assert part.dimensions[0].thru is False
        assert ' THRU' not in part.dimensions[0].as_text()
        assert 'thru=' not in dimension_snippet(part.dimensions[0])

    def test_thru_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, thru=True)
        (declared,) = part.dimensions
        assert declared.thru is True
        assert declared.plus_minus is not None
        assert 'THRU' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_thru_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, places=4, thru=True)
        (declared,) = part.dimensions
        assert declared.thru is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'THRU' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'thru=True' in dimension_snippet(declared)

    def test_thru_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            plus_minus=0.1 * mm, statistical=True, thru=True)
        (declared,) = part.dimensions
        assert declared.thru is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'THRU' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'thru=True' in dimension_snippet(declared)

    def test_thru_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, basic=True, thru=True)
        (declared,) = part.dimensions
        assert declared.thru is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'THRU' in declared.as_text()

    def test_thru_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            arc_length=True, thru=True)
        (declared,) = part.dimensions
        assert declared.thru is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'THRU' in declared.as_text()

    def test_a_through_line_thru_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETER, 8.0 * mm, thru=True)
        (declared,) = part.dimensions
        assert declared.thru is True
        assert declared.kind is DimensionKind.DIAMETER
        assert 'THRU' in declared.as_text()

    def test_a_linear_thru_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a thru'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 8.0 * mm, to='Boss1.bottom',
                thru=True)

    def test_a_radial_thru_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a thru'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.RADIAL, 4.5 * mm, thru=True)

    def test_an_angular_thru_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a thru'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                thru=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_diametral(self):
        with pytest.raises(ValueError, match='not a thru'):
            DeclaredDimension(
                kind=DimensionKind.RADIAL,
                face_ids=('Cut1.wall',),
                nominal=4.5,
                thru=True,
            )
        with pytest.raises(ValueError, match='not a thru'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                thru=True,
            )
        with pytest.raises(ValueError, match='not a thru'):
            DeclaredDimension(
                kind=DimensionKind.LINEAR,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                thru=True,
            )
        with pytest.raises(ValueError, match='not a thru'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                thru=True,
            )
        with pytest.raises(ValueError, match='not a chamfer'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=8.0,
                chamfer=True,
                thru=True,
            )
        with pytest.raises(ValueError, match='both spherical and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=8.0,
                spherical=True,
                thru=True,
            )
        with pytest.raises(ValueError, match='not a square size'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=8.0,
                square=True,
                thru=True,
            )
        with pytest.raises(ValueError, match='not a depth'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=8.0,
                depth=True,
                thru=True,
            )
        with pytest.raises(ValueError, match='not a controlled radius'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=8.0,
                controlled_radius=True,
                thru=True,
            )
        with pytest.raises(ValueError, match='both counterbore and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=8.0,
                counterbore=True,
                thru=True,
            )
        with pytest.raises(ValueError, match='both countersink and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=8.0,
                countersink=True,
                thru=True,
            )
        with pytest.raises(ValueError, match='both spotface and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=8.0,
                spotface=True,
                thru=True,
            )
        with pytest.raises(ValueError, match='both taper and'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=8.0,
                taper=True,
                thru=True,
            )
        with pytest.raises(ValueError, match='not a slope'):
            DeclaredDimension(
                kind=DimensionKind.DIAMETRAL,
                face_ids=('Cut1.wall',),
                nominal=8.0,
                slope=True,
                thru=True,
            )


class TestTypical:
    """Y14.5 §1.8.13 typical — part table, not the sheet."""

    def test_typical_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True)

        (declared,) = part.dimensions
        assert declared.typical is True
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.slope is False
        assert declared.taper is False
        assert declared.spotface is False
        assert declared.countersink is False
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'TYP' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)

    def test_omitting_typical_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].typical is False
        assert ' TYP' not in part.dimensions[0].as_text()
        assert 'typical=' not in dimension_snippet(part.dimensions[0])

    def test_typical_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, typical=True)
        (declared,) = part.dimensions
        assert declared.typical is True
        assert declared.plus_minus is not None
        assert 'TYP' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_typical_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, typical=True)
        (declared,) = part.dimensions
        assert declared.typical is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'TYP' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'typical=True' in dimension_snippet(declared)

    def test_typical_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True, typical=True)
        (declared,) = part.dimensions
        assert declared.typical is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'TYP' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'typical=True' in dimension_snippet(declared)

    def test_typical_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, typical=True)
        (declared,) = part.dimensions
        assert declared.typical is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'TYP' in declared.as_text()

    def test_typical_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arc_length=True, typical=True)
        (declared,) = part.dimensions
        assert declared.typical is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'TYP' in declared.as_text()

    def test_typical_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True, typical=True)
        (declared,) = part.dimensions
        assert declared.typical is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'TYP' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'typical=True' in dimension_snippet(declared)

    def test_typical_composes_with_chamfer(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            chamfer=True, typical=True)
        (declared,) = part.dimensions
        assert declared.typical is True
        assert declared.chamfer is True
        assert 'CH' in declared.as_text()
        assert 'TYP' in declared.as_text()

    def test_a_diametral_typical_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, typical=True)
        (declared,) = part.dimensions
        assert declared.typical is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'TYP' in declared.as_text()

    def test_a_radial_typical_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, typical=True)
        (declared,) = part.dimensions
        assert declared.typical is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'TYP' in declared.as_text()

    def test_an_angular_typical_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            typical=True)
        (declared,) = part.dimensions
        assert declared.typical is True
        assert declared.kind is DimensionKind.ANGULAR
        assert 'TYP' in declared.as_text()

    def test_an_ordinate_typical_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not typical'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                typical=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size(self):
        with pytest.raises(ValueError, match='not typical'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                typical=True,
            )
        with pytest.raises(ValueError, match='not typical'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                typical=True,
            )
        with pytest.raises(ValueError, match='not typical'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                typical=True,
            )
        with pytest.raises(ValueError, match='not typical'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                typical=True,
            )


class TestEquallySpaced:
    """Y14.5 §1.8.13 equally spaced — part table, not the sheet."""

    def test_equally_spaced_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            equally_spaced=True)

        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.typical is False
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.slope is False
        assert declared.taper is False
        assert declared.spotface is False
        assert declared.countersink is False
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'EQ SP' in declared.as_text()
        assert 'equally_spaced=True' in dimension_snippet(declared)

    def test_omitting_equally_spaced_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].equally_spaced is False
        assert ' EQ SP' not in part.dimensions[0].as_text()
        assert 'equally_spaced=' not in dimension_snippet(
            part.dimensions[0])

    def test_equally_spaced_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, equally_spaced=True)
        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.plus_minus is not None
        assert 'EQ SP' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_equally_spaced_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, equally_spaced=True)
        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'EQ SP' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'equally_spaced=True' in dimension_snippet(declared)

    def test_equally_spaced_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True, equally_spaced=True)
        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'EQ SP' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'equally_spaced=True' in dimension_snippet(declared)

    def test_equally_spaced_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, equally_spaced=True)
        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'EQ SP' in declared.as_text()

    def test_equally_spaced_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arc_length=True, equally_spaced=True)
        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'EQ SP' in declared.as_text()

    def test_equally_spaced_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, equally_spaced=True)
        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'EQ SP' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)
        assert 'equally_spaced=True' in dimension_snippet(declared)

    def test_equally_spaced_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True,
            equally_spaced=True)
        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'EQ SP' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'equally_spaced=True' in dimension_snippet(declared)

    def test_equally_spaced_composes_with_chamfer(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            chamfer=True, equally_spaced=True)
        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.chamfer is True
        assert 'CH' in declared.as_text()
        assert 'EQ SP' in declared.as_text()

    def test_a_diametral_equally_spaced_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, equally_spaced=True)
        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'EQ SP' in declared.as_text()

    def test_a_radial_equally_spaced_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, equally_spaced=True)
        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'EQ SP' in declared.as_text()

    def test_an_angular_equally_spaced_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            equally_spaced=True)
        (declared,) = part.dimensions
        assert declared.equally_spaced is True
        assert declared.kind is DimensionKind.ANGULAR
        assert 'EQ SP' in declared.as_text()

    def test_an_ordinate_equally_spaced_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not equally spaced'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                equally_spaced=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size(self):
        with pytest.raises(ValueError, match='not equally spaced'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                equally_spaced=True,
            )
        with pytest.raises(ValueError, match='not equally spaced'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                equally_spaced=True,
            )
        with pytest.raises(ValueError, match='not equally spaced'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                equally_spaced=True,
            )
        with pytest.raises(ValueError, match='not equally spaced'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                equally_spaced=True,
            )


class TestContinuousFeature:
    """Y14.5 §2.7.5 continuous feature — part table, not the sheet."""

    def test_continuous_feature_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            continuous_feature=True)

        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.equally_spaced is False
        assert declared.typical is False
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.slope is False
        assert declared.taper is False
        assert declared.spotface is False
        assert declared.countersink is False
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'CF' in declared.as_text()
        assert 'continuous_feature=True' in dimension_snippet(declared)

    def test_omitting_continuous_feature_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].continuous_feature is False
        assert ' CF' not in part.dimensions[0].as_text()
        assert 'continuous_feature=' not in dimension_snippet(
            part.dimensions[0])

    def test_continuous_feature_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.plus_minus is not None
        assert 'CF' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_continuous_feature_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'CF' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'continuous_feature=True' in dimension_snippet(declared)

    def test_continuous_feature_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True,
            continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'CF' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'continuous_feature=True' in dimension_snippet(declared)

    def test_continuous_feature_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'CF' in declared.as_text()

    def test_continuous_feature_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arc_length=True, continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'CF' in declared.as_text()

    def test_continuous_feature_composes_with_equally_spaced(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            equally_spaced=True, continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.equally_spaced is True
        assert 'EQ SP' in declared.as_text()
        assert 'CF' in declared.as_text()
        assert 'equally_spaced=True' in dimension_snippet(declared)
        assert 'continuous_feature=True' in dimension_snippet(declared)

    def test_continuous_feature_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'CF' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)
        assert 'continuous_feature=True' in dimension_snippet(declared)

    def test_continuous_feature_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True,
            continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'CF' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'continuous_feature=True' in dimension_snippet(declared)

    def test_continuous_feature_composes_with_chamfer(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            chamfer=True, continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.chamfer is True
        assert 'CH' in declared.as_text()
        assert 'CF' in declared.as_text()

    def test_a_diametral_continuous_feature_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'CF' in declared.as_text()

    def test_a_radial_continuous_feature_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'CF' in declared.as_text()

    def test_an_angular_continuous_feature_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            continuous_feature=True)
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.kind is DimensionKind.ANGULAR
        assert 'CF' in declared.as_text()

    def test_an_ordinate_continuous_feature_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a continuous feature'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                continuous_feature=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size(self):
        with pytest.raises(ValueError, match='not a continuous feature'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                continuous_feature=True,
            )
        with pytest.raises(ValueError, match='not a continuous feature'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                continuous_feature=True,
            )
        with pytest.raises(ValueError, match='not a continuous feature'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                continuous_feature=True,
            )
        with pytest.raises(ValueError, match='not a continuous feature'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                continuous_feature=True,
            )


class TestBetween:
    """Y14.5 §3.3.19 between — part table, not the sheet."""

    def test_between_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between=True)

        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.continuous_feature is False
        assert declared.equally_spaced is False
        assert declared.typical is False
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.slope is False
        assert declared.taper is False
        assert declared.spotface is False
        assert declared.countersink is False
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'BETWEEN' in declared.as_text()
        assert 'between=True' in dimension_snippet(declared)

    def test_omitting_between_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].between is False
        assert ' BETWEEN' not in part.dimensions[0].as_text()
        assert 'between=' not in dimension_snippet(part.dimensions[0])

    def test_between_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.plus_minus is not None
        assert 'BETWEEN' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_between_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'BETWEEN' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'between=True' in dimension_snippet(declared)

    def test_between_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True,
            between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'BETWEEN' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'between=True' in dimension_snippet(declared)

    def test_between_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'BETWEEN' in declared.as_text()

    def test_between_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arc_length=True, between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'BETWEEN' in declared.as_text()

    def test_between_composes_with_continuous_feature(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            continuous_feature=True, between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.continuous_feature is True
        assert 'CF' in declared.as_text()
        assert 'BETWEEN' in declared.as_text()
        assert 'continuous_feature=True' in dimension_snippet(declared)
        assert 'between=True' in dimension_snippet(declared)

    def test_between_composes_with_equally_spaced(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            equally_spaced=True, between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.equally_spaced is True
        assert 'EQ SP' in declared.as_text()
        assert 'BETWEEN' in declared.as_text()
        assert 'equally_spaced=True' in dimension_snippet(declared)
        assert 'between=True' in dimension_snippet(declared)

    def test_between_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'BETWEEN' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)
        assert 'between=True' in dimension_snippet(declared)

    def test_between_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True,
            between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'BETWEEN' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'between=True' in dimension_snippet(declared)

    def test_between_composes_with_chamfer(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            chamfer=True, between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.chamfer is True
        assert 'CH' in declared.as_text()
        assert 'BETWEEN' in declared.as_text()

    def test_a_diametral_between_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'BETWEEN' in declared.as_text()

    def test_a_radial_between_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'BETWEEN' in declared.as_text()

    def test_an_angular_between_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.kind is DimensionKind.ANGULAR
        assert 'BETWEEN' in declared.as_text()

    def test_an_ordinate_between_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not between'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                between=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size(self):
        with pytest.raises(ValueError, match='not between'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                between=True,
            )
        with pytest.raises(ValueError, match='not between'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                between=True,
            )
        with pytest.raises(ValueError, match='not between'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                between=True,
            )
        with pytest.raises(ValueError, match='not between'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                between=True,
            )


class TestBetweenExtremities:
    """Y14.5 §3.3.19 named extremities after ↔ — part table."""

    def test_named_extremities_are_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between=True, between_from='A', between_to='B')

        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.between_from == 'A'
        assert declared.between_to == 'B'
        assert 'BETWEEN A/B' in declared.as_text()
        assert 'between=True' in dimension_snippet(declared)
        assert "between_from='A'" in dimension_snippet(declared)
        assert "between_to='B'" in dimension_snippet(declared)

    def test_the_pair_implies_between(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between_from='A', between_to='B')
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.between_from == 'A'
        assert declared.between_to == 'B'
        assert 'BETWEEN A/B' in declared.as_text()

    def test_letters_normalise_to_upper_case(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between_from='c', between_to='d')
        (declared,) = part.dimensions
        assert declared.between_from == 'C'
        assert declared.between_to == 'D'
        assert 'BETWEEN C/D' in declared.as_text()

    def test_bare_between_has_no_extremities(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between=True)
        (declared,) = part.dimensions
        assert declared.between is True
        assert declared.between_from is None
        assert declared.between_to is None
        assert 'BETWEEN A/B' not in declared.as_text()
        assert ' BETWEEN' in declared.as_text()
        assert 'between_from=' not in dimension_snippet(declared)

    def test_a_lone_extremity_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='both extremities'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                between_from='A')
        with pytest.raises(ValueError, match='both extremities'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                between=True, between_to='B')

    def test_the_same_letter_twice_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='distinct'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                between_from='A', between_to='A')

    def test_reserved_letters_are_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='between_from'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                between_from='I', between_to='B')
        with pytest.raises(ValueError, match='between_to'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                between_from='A', between_to='O')

    def test_a_non_letter_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='between_from'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                between_from='1', between_to='B')
        with pytest.raises(ValueError, match='between_from'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                between_from=1, between_to='B')

    def test_extremities_compose_with_continuous_feature(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            continuous_feature=True, between_from='A', between_to='B')
        (declared,) = part.dimensions
        assert declared.continuous_feature is True
        assert declared.between is True
        assert 'CF' in declared.as_text()
        assert 'BETWEEN A/B' in declared.as_text()

    def test_an_ordinate_with_extremities_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not between'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                between_from='A', between_to='B')

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size(self):
        with pytest.raises(ValueError, match='not between'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                between_from='A',
                between_to='B',
            )


class TestAllAround:
    """Y14.5 §3.3.17 all around — part table, not the sheet."""

    def test_all_around_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_around=True)

        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.between is False
        assert declared.continuous_feature is False
        assert declared.equally_spaced is False
        assert declared.typical is False
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.slope is False
        assert declared.taper is False
        assert declared.spotface is False
        assert declared.countersink is False
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'ALL AROUND' in declared.as_text()
        assert 'all_around=True' in dimension_snippet(declared)

    def test_omitting_all_around_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].all_around is False
        assert ' ALL AROUND' not in part.dimensions[0].as_text()
        assert 'all_around=' not in dimension_snippet(part.dimensions[0])

    def test_all_around_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.plus_minus is not None
        assert 'ALL AROUND' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_all_around_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'ALL AROUND' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'all_around=True' in dimension_snippet(declared)

    def test_all_around_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True,
            all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'ALL AROUND' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'all_around=True' in dimension_snippet(declared)

    def test_all_around_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'ALL AROUND' in declared.as_text()

    def test_all_around_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arc_length=True, all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'ALL AROUND' in declared.as_text()

    def test_all_around_composes_with_between(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between=True, all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.between is True
        assert 'BETWEEN' in declared.as_text()
        assert 'ALL AROUND' in declared.as_text()
        assert 'between=True' in dimension_snippet(declared)
        assert 'all_around=True' in dimension_snippet(declared)

    def test_all_around_composes_with_continuous_feature(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            continuous_feature=True, all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.continuous_feature is True
        assert 'CF' in declared.as_text()
        assert 'ALL AROUND' in declared.as_text()
        assert 'continuous_feature=True' in dimension_snippet(declared)
        assert 'all_around=True' in dimension_snippet(declared)

    def test_all_around_composes_with_equally_spaced(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            equally_spaced=True, all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.equally_spaced is True
        assert 'EQ SP' in declared.as_text()
        assert 'ALL AROUND' in declared.as_text()
        assert 'equally_spaced=True' in dimension_snippet(declared)
        assert 'all_around=True' in dimension_snippet(declared)

    def test_all_around_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'ALL AROUND' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)
        assert 'all_around=True' in dimension_snippet(declared)

    def test_all_around_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True,
            all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'ALL AROUND' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'all_around=True' in dimension_snippet(declared)

    def test_all_around_composes_with_chamfer(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            chamfer=True, all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.chamfer is True
        assert 'CH' in declared.as_text()
        assert 'ALL AROUND' in declared.as_text()

    def test_a_diametral_all_around_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'ALL AROUND' in declared.as_text()

    def test_a_radial_all_around_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'ALL AROUND' in declared.as_text()

    def test_an_angular_all_around_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            all_around=True)
        (declared,) = part.dimensions
        assert declared.all_around is True
        assert declared.kind is DimensionKind.ANGULAR
        assert 'ALL AROUND' in declared.as_text()

    def test_an_ordinate_all_around_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not all around'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                all_around=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size(self):
        with pytest.raises(ValueError, match='not all around'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                all_around=True,
            )
        with pytest.raises(ValueError, match='not all around'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                all_around=True,
            )
        with pytest.raises(ValueError, match='not all around'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                all_around=True,
            )
        with pytest.raises(ValueError, match='not all around'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                all_around=True,
            )


class TestAllOver:
    """Y14.5 §3.3.18 all over — part table, not the sheet."""

    def test_all_over_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_over=True)

        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.all_around is False
        assert declared.between is False
        assert declared.continuous_feature is False
        assert declared.equally_spaced is False
        assert declared.typical is False
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.slope is False
        assert declared.taper is False
        assert declared.spotface is False
        assert declared.countersink is False
        assert declared.counterbore is False
        assert declared.depth is False
        assert declared.square is False
        assert declared.controlled_radius is False
        assert declared.spherical is False
        assert declared.arc_length is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.maximum is False
        assert declared.minimum is False
        assert declared.basic is False
        assert declared.reference is False
        assert declared.limit is False
        assert declared.not_to_scale is False
        assert 'ALL OVER' in declared.as_text()
        assert 'all_over=True' in dimension_snippet(declared)

    def test_omitting_all_over_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].all_over is False
        assert ' ALL OVER' not in part.dimensions[0].as_text()
        assert 'all_over=' not in dimension_snippet(part.dimensions[0])

    def test_all_over_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.plus_minus is not None
        assert 'ALL OVER' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_all_over_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'ALL OVER' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'all_over=True' in dimension_snippet(declared)

    def test_all_over_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True,
            all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'ALL OVER' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'all_over=True' in dimension_snippet(declared)

    def test_all_over_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'ALL OVER' in declared.as_text()

    def test_all_over_composes_with_arc_length(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arc_length=True, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.arc_length is True
        assert 'ARC' in declared.as_text()
        assert 'ALL OVER' in declared.as_text()

    def test_all_over_composes_with_all_around(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_around=True, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.all_around is True
        assert 'ALL AROUND' in declared.as_text()
        assert 'ALL OVER' in declared.as_text()
        assert 'all_around=True' in dimension_snippet(declared)
        assert 'all_over=True' in dimension_snippet(declared)

    def test_all_over_composes_with_between(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between=True, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.between is True
        assert 'BETWEEN' in declared.as_text()
        assert 'ALL OVER' in declared.as_text()
        assert 'between=True' in dimension_snippet(declared)
        assert 'all_over=True' in dimension_snippet(declared)

    def test_all_over_composes_with_continuous_feature(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            continuous_feature=True, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.continuous_feature is True
        assert 'CF' in declared.as_text()
        assert 'ALL OVER' in declared.as_text()
        assert 'continuous_feature=True' in dimension_snippet(declared)
        assert 'all_over=True' in dimension_snippet(declared)

    def test_all_over_composes_with_equally_spaced(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            equally_spaced=True, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.equally_spaced is True
        assert 'EQ SP' in declared.as_text()
        assert 'ALL OVER' in declared.as_text()
        assert 'equally_spaced=True' in dimension_snippet(declared)
        assert 'all_over=True' in dimension_snippet(declared)

    def test_all_over_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'ALL OVER' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)
        assert 'all_over=True' in dimension_snippet(declared)

    def test_all_over_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True,
            all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'ALL OVER' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'all_over=True' in dimension_snippet(declared)

    def test_all_over_composes_with_chamfer(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
            chamfer=True, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.chamfer is True
        assert 'CH' in declared.as_text()
        assert 'ALL OVER' in declared.as_text()

    def test_a_diametral_all_over_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'ALL OVER' in declared.as_text()

    def test_a_radial_all_over_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'ALL OVER' in declared.as_text()

    def test_an_angular_all_over_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            all_over=True)
        (declared,) = part.dimensions
        assert declared.all_over is True
        assert declared.kind is DimensionKind.ANGULAR
        assert 'ALL OVER' in declared.as_text()

    def test_an_ordinate_all_over_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not all over'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                all_over=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size(self):
        with pytest.raises(ValueError, match='not all over'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                all_over=True,
            )
        with pytest.raises(ValueError, match='not all over'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                all_over=True,
            )
        with pytest.raises(ValueError, match='not all over'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                all_over=True,
            )
        with pytest.raises(ValueError, match='not all over'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                all_over=True,
            )


class TestEnvelope:
    """Y14.5 §2.7.1 envelope — part table, not the sheet."""

    def test_envelope_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            envelope=True)

        (declared,) = part.dimensions
        assert declared.envelope is True
        assert declared.all_over is False
        assert declared.all_around is False
        assert declared.between is False
        assert declared.continuous_feature is False
        assert declared.equally_spaced is False
        assert declared.typical is False
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert 'ENVELOPE' in declared.as_text()
        assert 'envelope=True' in dimension_snippet(declared)

    def test_omitting_envelope_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].envelope is False
        assert ' ENVELOPE' not in part.dimensions[0].as_text()
        assert 'envelope=' not in dimension_snippet(part.dimensions[0])

    def test_envelope_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, envelope=True)
        (declared,) = part.dimensions
        assert declared.envelope is True
        assert declared.plus_minus is not None
        assert 'ENVELOPE' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_envelope_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, envelope=True)
        (declared,) = part.dimensions
        assert declared.envelope is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'ENVELOPE' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'envelope=True' in dimension_snippet(declared)

    def test_envelope_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True,
            envelope=True)
        (declared,) = part.dimensions
        assert declared.envelope is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'ENVELOPE' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'envelope=True' in dimension_snippet(declared)

    def test_envelope_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, envelope=True)
        (declared,) = part.dimensions
        assert declared.envelope is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'ENVELOPE' in declared.as_text()

    def test_envelope_composes_with_all_over(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_over=True, envelope=True)
        (declared,) = part.dimensions
        assert declared.envelope is True
        assert declared.all_over is True
        assert 'ALL OVER' in declared.as_text()
        assert 'ENVELOPE' in declared.as_text()
        assert 'all_over=True' in dimension_snippet(declared)
        assert 'envelope=True' in dimension_snippet(declared)

    def test_envelope_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, envelope=True)
        (declared,) = part.dimensions
        assert declared.envelope is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'ENVELOPE' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)
        assert 'envelope=True' in dimension_snippet(declared)

    def test_envelope_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True,
            envelope=True)
        (declared,) = part.dimensions
        assert declared.envelope is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'ENVELOPE' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'envelope=True' in dimension_snippet(declared)

    def test_a_diametral_envelope_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, envelope=True)
        (declared,) = part.dimensions
        assert declared.envelope is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'ENVELOPE' in declared.as_text()

    def test_a_radial_envelope_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, envelope=True)
        (declared,) = part.dimensions
        assert declared.envelope is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'ENVELOPE' in declared.as_text()

    def test_an_angular_envelope_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not envelope'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                envelope=True)

    def test_an_ordinate_envelope_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not envelope'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                envelope=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size(self):
        with pytest.raises(ValueError, match='not envelope'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                envelope=True,
            )
        with pytest.raises(ValueError, match='not envelope'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                envelope=True,
            )
        with pytest.raises(ValueError, match='not envelope'):
            DeclaredDimension(
                kind=DimensionKind.ANGULAR,
                face_ids=('Boss1.top', 'Boss1.right'),
                nominal=90.0,
                envelope=True,
            )


class TestFreeState:
    """Y14.5 free-state — part table, not the sheet."""

    def test_free_state_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            free_state=True)

        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.envelope is False
        assert declared.all_over is False
        assert declared.all_around is False
        assert declared.between is False
        assert declared.continuous_feature is False
        assert declared.equally_spaced is False
        assert declared.typical is False
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert 'FREE STATE' in declared.as_text()
        assert 'free_state=True' in dimension_snippet(declared)

    def test_omitting_free_state_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].free_state is False
        assert ' FREE STATE' not in part.dimensions[0].as_text()
        assert 'free_state=' not in dimension_snippet(part.dimensions[0])

    def test_free_state_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.plus_minus is not None
        assert 'FREE STATE' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_free_state_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'FREE STATE' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'free_state=True' in dimension_snippet(declared)

    def test_free_state_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True,
            free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'FREE STATE' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'free_state=True' in dimension_snippet(declared)

    def test_free_state_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'FREE STATE' in declared.as_text()

    def test_free_state_composes_with_envelope(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            envelope=True, free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.envelope is True
        assert 'ENVELOPE' in declared.as_text()
        assert 'FREE STATE' in declared.as_text()
        assert 'envelope=True' in dimension_snippet(declared)
        assert 'free_state=True' in dimension_snippet(declared)

    def test_free_state_composes_with_all_over(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_over=True, free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.all_over is True
        assert 'ALL OVER' in declared.as_text()
        assert 'FREE STATE' in declared.as_text()
        assert 'all_over=True' in dimension_snippet(declared)
        assert 'free_state=True' in dimension_snippet(declared)

    def test_free_state_composes_with_all_around(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_around=True, free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.all_around is True
        assert 'ALL AROUND' in declared.as_text()
        assert 'FREE STATE' in declared.as_text()

    def test_free_state_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'FREE STATE' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)
        assert 'free_state=True' in dimension_snippet(declared)

    def test_free_state_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True,
            free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'FREE STATE' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'free_state=True' in dimension_snippet(declared)

    def test_a_diametral_free_state_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'FREE STATE' in declared.as_text()

    def test_a_radial_free_state_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'FREE STATE' in declared.as_text()

    def test_an_angular_free_state_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            free_state=True)
        (declared,) = part.dimensions
        assert declared.free_state is True
        assert declared.kind is DimensionKind.ANGULAR
        assert 'FREE STATE' in declared.as_text()

    def test_an_ordinate_free_state_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not free state'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                free_state=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size_or_angle(self):
        with pytest.raises(ValueError, match='not free state'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                free_state=True,
            )
        with pytest.raises(ValueError, match='not free state'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                free_state=True,
            )
        with pytest.raises(ValueError, match='not free state'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                free_state=True,
            )
        with pytest.raises(ValueError, match='not free state'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                free_state=True,
            )


class TestProjected:
    """Y14.5 projected tolerance zone — part table, not the sheet."""

    def test_projected_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            projected=True)

        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.free_state is False
        assert declared.envelope is False
        assert declared.all_over is False
        assert declared.all_around is False
        assert declared.between is False
        assert declared.continuous_feature is False
        assert declared.equally_spaced is False
        assert declared.typical is False
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert 'PROJECTED' in declared.as_text()
        assert 'projected=True' in dimension_snippet(declared)

    def test_omitting_projected_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].projected is False
        assert ' PROJECTED' not in part.dimensions[0].as_text()
        assert 'projected=' not in dimension_snippet(part.dimensions[0])

    def test_projected_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.plus_minus is not None
        assert 'PROJECTED' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_projected_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'projected=True' in dimension_snippet(declared)

    def test_projected_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True,
            projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'projected=True' in dimension_snippet(declared)

    def test_projected_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()

    def test_projected_composes_with_envelope(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            envelope=True, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.envelope is True
        assert 'ENVELOPE' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()
        assert 'envelope=True' in dimension_snippet(declared)
        assert 'projected=True' in dimension_snippet(declared)

    def test_projected_composes_with_free_state(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            free_state=True, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.free_state is True
        assert 'FREE STATE' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()
        assert 'free_state=True' in dimension_snippet(declared)
        assert 'projected=True' in dimension_snippet(declared)

    def test_projected_composes_with_all_over(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_over=True, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.all_over is True
        assert 'ALL OVER' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()
        assert 'all_over=True' in dimension_snippet(declared)
        assert 'projected=True' in dimension_snippet(declared)

    def test_projected_composes_with_all_around(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_around=True, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.all_around is True
        assert 'ALL AROUND' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()

    def test_projected_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)
        assert 'projected=True' in dimension_snippet(declared)

    def test_projected_composes_with_equally_spaced(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            equally_spaced=True, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.equally_spaced is True
        assert 'EQ SP' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()

    def test_projected_composes_with_continuous_feature(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            continuous_feature=True, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.continuous_feature is True
        assert 'CF' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()

    def test_projected_composes_with_between(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between=True, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.between is True
        assert 'BETWEEN' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()

    def test_projected_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True,
            projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'PROJECTED' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'projected=True' in dimension_snippet(declared)

    def test_a_diametral_projected_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'PROJECTED' in declared.as_text()

    def test_a_radial_projected_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'PROJECTED' in declared.as_text()

    def test_an_angular_projected_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            projected=True)
        (declared,) = part.dimensions
        assert declared.projected is True
        assert declared.kind is DimensionKind.ANGULAR
        assert 'PROJECTED' in declared.as_text()

    def test_an_ordinate_projected_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not projected'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                projected=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size_or_angle(self):
        with pytest.raises(ValueError, match='not projected'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                projected=True,
            )
        with pytest.raises(ValueError, match='not projected'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                projected=True,
            )
        with pytest.raises(ValueError, match='not projected'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                projected=True,
            )
        with pytest.raises(ValueError, match='not projected'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                projected=True,
            )


class TestIndependency:
    """Y14.5 independency — part table, not the sheet."""

    def test_independency_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            independency=True)

        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.projected is False
        assert declared.free_state is False
        assert declared.envelope is False
        assert declared.all_over is False
        assert declared.all_around is False
        assert declared.between is False
        assert declared.continuous_feature is False
        assert declared.equally_spaced is False
        assert declared.typical is False
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert 'INDEPENDENCY' in declared.as_text()
        assert 'independency=True' in dimension_snippet(declared)

    def test_omitting_independency_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].independency is False
        assert ' INDEPENDENCY' not in part.dimensions[0].as_text()
        assert 'independency=' not in dimension_snippet(part.dimensions[0])

    def test_independency_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.plus_minus is not None
        assert 'INDEPENDENCY' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_independency_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'independency=True' in dimension_snippet(declared)

    def test_independency_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True,
            independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'independency=True' in dimension_snippet(declared)

    def test_independency_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()

    def test_independency_composes_with_envelope(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            envelope=True, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.envelope is True
        assert 'ENVELOPE' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()
        assert 'envelope=True' in dimension_snippet(declared)
        assert 'independency=True' in dimension_snippet(declared)

    def test_independency_composes_with_free_state(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            free_state=True, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.free_state is True
        assert 'FREE STATE' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()
        assert 'free_state=True' in dimension_snippet(declared)
        assert 'independency=True' in dimension_snippet(declared)

    def test_independency_composes_with_projected(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            projected=True, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.projected is True
        assert 'PROJECTED' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()
        assert 'projected=True' in dimension_snippet(declared)
        assert 'independency=True' in dimension_snippet(declared)

    def test_independency_composes_with_all_over(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_over=True, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.all_over is True
        assert 'ALL OVER' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()
        assert 'all_over=True' in dimension_snippet(declared)
        assert 'independency=True' in dimension_snippet(declared)

    def test_independency_composes_with_all_around(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_around=True, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.all_around is True
        assert 'ALL AROUND' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()

    def test_independency_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)
        assert 'independency=True' in dimension_snippet(declared)

    def test_independency_composes_with_equally_spaced(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            equally_spaced=True, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.equally_spaced is True
        assert 'EQ SP' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()

    def test_independency_composes_with_continuous_feature(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            continuous_feature=True, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.continuous_feature is True
        assert 'CF' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()

    def test_independency_composes_with_between(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between=True, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.between is True
        assert 'BETWEEN' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()

    def test_independency_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True,
            independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'INDEPENDENCY' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'independency=True' in dimension_snippet(declared)

    def test_a_diametral_independency_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'INDEPENDENCY' in declared.as_text()

    def test_a_radial_independency_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, independency=True)
        (declared,) = part.dimensions
        assert declared.independency is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'INDEPENDENCY' in declared.as_text()

    def test_an_angular_independency_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not independency'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ANGULAR, 90.0, to='Boss1.right',
                independency=True)

    def test_an_ordinate_independency_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not independency'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                independency=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_feature_of_size(self):
        with pytest.raises(ValueError, match='not independency'):
            DeclaredDimension(
                kind=DimensionKind.ANGULAR,
                face_ids=('Boss1.top', 'Boss1.right'),
                nominal=90.0,
                independency=True,
            )
        with pytest.raises(ValueError, match='not independency'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                independency=True,
            )
        with pytest.raises(ValueError, match='not independency'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                independency=True,
            )
        with pytest.raises(ValueError, match='not independency'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                independency=True,
            )
        with pytest.raises(ValueError, match='not independency'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                independency=True,
            )


class TestTangentPlane:
    """Y14.5 tangent plane — part table, not the sheet."""

    def test_tangent_plane_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            tangent_plane=True)

        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.independency is False
        assert declared.projected is False
        assert declared.free_state is False
        assert declared.envelope is False
        assert declared.all_over is False
        assert declared.all_around is False
        assert declared.between is False
        assert declared.continuous_feature is False
        assert declared.equally_spaced is False
        assert declared.typical is False
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'tangent_plane=True' in dimension_snippet(declared)

    def test_omitting_tangent_plane_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].tangent_plane is False
        assert ' TANGENT PLANE' not in part.dimensions[0].as_text()
        assert 'tangent_plane=' not in dimension_snippet(part.dimensions[0])

    def test_tangent_plane_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.plus_minus is not None
        assert 'TANGENT PLANE' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_tangent_plane_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'tangent_plane=True' in dimension_snippet(declared)

    def test_tangent_plane_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True,
            tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'tangent_plane=True' in dimension_snippet(declared)

    def test_tangent_plane_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()

    def test_tangent_plane_composes_with_envelope(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            envelope=True, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.envelope is True
        assert 'ENVELOPE' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'envelope=True' in dimension_snippet(declared)
        assert 'tangent_plane=True' in dimension_snippet(declared)

    def test_tangent_plane_composes_with_free_state(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            free_state=True, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.free_state is True
        assert 'FREE STATE' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'free_state=True' in dimension_snippet(declared)
        assert 'tangent_plane=True' in dimension_snippet(declared)

    def test_tangent_plane_composes_with_projected(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            projected=True, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.projected is True
        assert 'PROJECTED' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'projected=True' in dimension_snippet(declared)
        assert 'tangent_plane=True' in dimension_snippet(declared)

    def test_tangent_plane_composes_with_independency(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            independency=True, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.independency is True
        assert 'INDEPENDENCY' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'independency=True' in dimension_snippet(declared)
        assert 'tangent_plane=True' in dimension_snippet(declared)

    def test_tangent_plane_composes_with_all_over(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_over=True, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.all_over is True
        assert 'ALL OVER' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'all_over=True' in dimension_snippet(declared)
        assert 'tangent_plane=True' in dimension_snippet(declared)

    def test_tangent_plane_composes_with_all_around(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_around=True, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.all_around is True
        assert 'ALL AROUND' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()

    def test_tangent_plane_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)
        assert 'tangent_plane=True' in dimension_snippet(declared)

    def test_tangent_plane_composes_with_equally_spaced(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            equally_spaced=True, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.equally_spaced is True
        assert 'EQ SP' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()

    def test_tangent_plane_composes_with_continuous_feature(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            continuous_feature=True, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.continuous_feature is True
        assert 'CF' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()

    def test_tangent_plane_composes_with_between(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between=True, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.between is True
        assert 'BETWEEN' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()

    def test_tangent_plane_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True,
            tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'tangent_plane=True' in dimension_snippet(declared)

    def test_a_diametral_tangent_plane_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'TANGENT PLANE' in declared.as_text()

    def test_a_radial_tangent_plane_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'TANGENT PLANE' in declared.as_text()

    def test_an_angular_tangent_plane_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            tangent_plane=True)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.kind is DimensionKind.ANGULAR
        assert 'TANGENT PLANE' in declared.as_text()

    def test_an_ordinate_tangent_plane_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not tangent plane'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                tangent_plane=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size_or_angle(self):
        with pytest.raises(ValueError, match='not tangent plane'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                tangent_plane=True,
            )
        with pytest.raises(ValueError, match='not tangent plane'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                tangent_plane=True,
            )
        with pytest.raises(ValueError, match='not tangent plane'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                tangent_plane=True,
            )
        with pytest.raises(ValueError, match='not tangent plane'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                tangent_plane=True,
            )


class TestUnequallyDisposed:
    """Y14.5 unequally disposed — part table, not the sheet."""

    def test_unequally_disposed_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unequally_disposed=True)

        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.tangent_plane is False
        assert declared.independency is False
        assert declared.projected is False
        assert declared.free_state is False
        assert declared.envelope is False
        assert declared.all_over is False
        assert declared.all_around is False
        assert declared.between is False
        assert declared.continuous_feature is False
        assert declared.equally_spaced is False
        assert declared.typical is False
        assert declared.thru is False
        assert declared.chamfer is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'unequally_disposed=True' in dimension_snippet(declared)

    def test_omitting_unequally_disposed_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].unequally_disposed is False
        assert ' UNEQUALLY DISPOSED' not in part.dimensions[0].as_text()
        assert 'unequally_disposed=' not in dimension_snippet(
            part.dimensions[0])

    def test_unequally_disposed_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.plus_minus is not None
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_unequally_disposed_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'unequally_disposed=True' in dimension_snippet(declared)

    def test_unequally_disposed_composes_with_statistical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, statistical=True,
            unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.statistical is True
        assert 'ST' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'statistical=True' in dimension_snippet(declared)
        assert 'unequally_disposed=True' in dimension_snippet(declared)

    def test_unequally_disposed_composes_with_basic(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            basic=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.basic is True
        assert 'BASIC' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()

    def test_unequally_disposed_composes_with_envelope(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            envelope=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.envelope is True
        assert 'ENVELOPE' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'envelope=True' in dimension_snippet(declared)
        assert 'unequally_disposed=True' in dimension_snippet(declared)

    def test_unequally_disposed_composes_with_free_state(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            free_state=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.free_state is True
        assert 'FREE STATE' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'free_state=True' in dimension_snippet(declared)
        assert 'unequally_disposed=True' in dimension_snippet(declared)

    def test_unequally_disposed_composes_with_projected(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            projected=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.projected is True
        assert 'PROJECTED' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'projected=True' in dimension_snippet(declared)
        assert 'unequally_disposed=True' in dimension_snippet(declared)

    def test_unequally_disposed_composes_with_independency(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            independency=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.independency is True
        assert 'INDEPENDENCY' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'independency=True' in dimension_snippet(declared)
        assert 'unequally_disposed=True' in dimension_snippet(declared)

    def test_unequally_disposed_composes_with_tangent_plane(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            tangent_plane=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.tangent_plane is True
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'tangent_plane=True' in dimension_snippet(declared)
        assert 'unequally_disposed=True' in dimension_snippet(declared)

    def test_unequally_disposed_composes_with_all_over(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_over=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.all_over is True
        assert 'ALL OVER' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'all_over=True' in dimension_snippet(declared)
        assert 'unequally_disposed=True' in dimension_snippet(declared)

    def test_unequally_disposed_composes_with_all_around(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            all_around=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.all_around is True
        assert 'ALL AROUND' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()

    def test_unequally_disposed_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'typical=True' in dimension_snippet(declared)
        assert 'unequally_disposed=True' in dimension_snippet(declared)

    def test_unequally_disposed_composes_with_equally_spaced(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            equally_spaced=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.equally_spaced is True
        assert 'EQ SP' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()

    def test_unequally_disposed_composes_with_continuous_feature(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            continuous_feature=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.continuous_feature is True
        assert 'CF' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()

    def test_unequally_disposed_composes_with_between(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between=True, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.between is True
        assert 'BETWEEN' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()

    def test_unequally_disposed_composes_with_thru(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, thru=True,
            unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.thru is True
        assert 'THRU' in declared.as_text()
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'thru=True' in dimension_snippet(declared)
        assert 'unequally_disposed=True' in dimension_snippet(declared)

    def test_a_diametral_unequally_disposed_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'UNEQUALLY DISPOSED' in declared.as_text()

    def test_a_radial_unequally_disposed_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.kind is DimensionKind.RADIAL
        assert 'UNEQUALLY DISPOSED' in declared.as_text()

    def test_an_angular_unequally_disposed_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            unequally_disposed=True)
        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.kind is DimensionKind.ANGULAR
        assert 'UNEQUALLY DISPOSED' in declared.as_text()

    def test_an_ordinate_unequally_disposed_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not unequally disposed'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                unequally_disposed=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size_or_angle(self):
        with pytest.raises(ValueError, match='not unequally disposed'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                unequally_disposed=True,
            )
        with pytest.raises(ValueError, match='not unequally disposed'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                unequally_disposed=True,
            )
        with pytest.raises(ValueError, match='not unequally disposed'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                unequally_disposed=True,
            )
        with pytest.raises(ValueError, match='not unequally disposed'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                unequally_disposed=True,
            )


class TestUnequallyDisposedOffset:
    """Y14.5 amount after Ⓤ — the #1076 leftover. Not full D7."""

    def test_the_offset_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unequally_disposed=True,
            unequally_disposed_offset=0.1 * mm)

        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.unequally_disposed_offset == pytest.approx(0.1)
        assert 'UNEQUALLY DISPOSED 0.1' in declared.as_text()
        assert 'unequally_disposed=True' in dimension_snippet(declared)
        assert 'unequally_disposed_offset=0.1' in dimension_snippet(declared)

    def test_the_offset_without_the_flag_still_letters_u(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unequally_disposed_offset=0.1 * mm)

        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.unequally_disposed_offset == pytest.approx(0.1)

    def test_glyph_only_stays_without_an_offset(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unequally_disposed=True)

        (declared,) = part.dimensions
        assert declared.unequally_disposed is True
        assert declared.unequally_disposed_offset is None
        assert declared.as_text().endswith(
            'UNEQUALLY DISPOSED on Boss1.top–Boss1.bottom')
        assert 'unequally_disposed_offset=' not in dimension_snippet(
            declared)

    def test_zero_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unequally_disposed_offset=0.0)

        (declared,) = part.dimensions
        assert declared.unequally_disposed_offset == pytest.approx(0.0)
        assert 'UNEQUALLY DISPOSED 0' in declared.as_text()

    def test_a_negative_offset_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='magnitude'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                unequally_disposed_offset=-0.1 * mm)

    def test_a_bool_offset_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not a flag'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                unequally_disposed_offset=True)

    def test_the_offset_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unequally_disposed_offset=0.2 * mm)
        (declared,) = part.dimensions
        assert declared.plus_minus.plus == pytest.approx(0.1)
        assert declared.unequally_disposed_offset == pytest.approx(0.2)

    def test_the_offset_composes_with_tangent_plane(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            tangent_plane=True, unequally_disposed_offset=0.1 * mm)
        (declared,) = part.dimensions
        assert declared.tangent_plane is True
        assert declared.unequally_disposed is True
        assert declared.unequally_disposed_offset == pytest.approx(0.1)

    def test_an_ordinate_offset_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not unequally disposed'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                unequally_disposed_offset=0.1 * mm)

    def test_a_hand_built_record_refuses_offset_on_a_hole(self):
        with pytest.raises(ValueError, match='not unequally disposed'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                unequally_disposed_offset=0.1,
            )


class TestTranslation:
    """Y14.5 translation — part table, not the sheet."""

    def test_translation_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            translation=True)

        (declared,) = part.dimensions
        assert declared.translation is True
        assert declared.unequally_disposed is False
        assert declared.tangent_plane is False
        assert declared.independency is False
        assert declared.projected is False
        assert declared.free_state is False
        assert declared.envelope is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert 'TRANSLATION' in declared.as_text()
        assert 'translation=True' in dimension_snippet(declared)

    def test_omitting_translation_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].translation is False
        assert ' TRANSLATION' not in part.dimensions[0].as_text()
        assert 'translation=' not in dimension_snippet(part.dimensions[0])

    def test_translation_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, translation=True)
        (declared,) = part.dimensions
        assert declared.translation is True
        assert declared.plus_minus is not None
        assert 'TRANSLATION' in declared.as_text()
        assert '±0.100' in declared.as_text()

    def test_translation_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, translation=True)
        (declared,) = part.dimensions
        assert declared.translation is True
        assert declared.places == 4
        assert '4X' in declared.as_text()
        assert 'TRANSLATION' in declared.as_text()
        assert 'places=4' in dimension_snippet(declared)
        assert 'translation=True' in dimension_snippet(declared)

    def test_translation_composes_with_unequally_disposed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unequally_disposed=True, translation=True)
        (declared,) = part.dimensions
        assert declared.translation is True
        assert declared.unequally_disposed is True
        assert 'UNEQUALLY DISPOSED' in declared.as_text()
        assert 'TRANSLATION' in declared.as_text()
        assert 'unequally_disposed=True' in dimension_snippet(declared)
        assert 'translation=True' in dimension_snippet(declared)

    def test_translation_composes_with_the_offset_after_u(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unequally_disposed_offset=0.1 * mm, translation=True)
        (declared,) = part.dimensions
        assert declared.translation is True
        assert declared.unequally_disposed is True
        assert declared.unequally_disposed_offset == pytest.approx(0.1)
        assert 'UNEQUALLY DISPOSED 0.1' in declared.as_text()
        assert 'TRANSLATION' in declared.as_text()

    def test_translation_composes_with_tangent_plane(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            tangent_plane=True, translation=True)
        (declared,) = part.dimensions
        assert declared.translation is True
        assert declared.tangent_plane is True
        assert 'TANGENT PLANE' in declared.as_text()
        assert 'TRANSLATION' in declared.as_text()

    def test_translation_composes_with_envelope(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            envelope=True, translation=True)
        (declared,) = part.dimensions
        assert declared.translation is True
        assert declared.envelope is True
        assert 'ENVELOPE' in declared.as_text()
        assert 'TRANSLATION' in declared.as_text()

    def test_translation_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, translation=True)
        (declared,) = part.dimensions
        assert declared.translation is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'TRANSLATION' in declared.as_text()

    def test_a_diametral_translation_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, translation=True)
        (declared,) = part.dimensions
        assert declared.translation is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'TRANSLATION' in declared.as_text()

    def test_a_radial_translation_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.RADIAL, 4.5 * mm, translation=True)
        (declared,) = part.dimensions
        assert declared.translation is True
        assert declared.kind is DimensionKind.RADIAL

    def test_an_angular_translation_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            translation=True)
        (declared,) = part.dimensions
        assert declared.translation is True
        assert declared.kind is DimensionKind.ANGULAR

    def test_an_ordinate_translation_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not translation'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                translation=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size_or_angle(self):
        with pytest.raises(ValueError, match='not translation'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                translation=True,
            )
        with pytest.raises(ValueError, match='not translation'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                translation=True,
            )
        with pytest.raises(ValueError, match='not translation'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                translation=True,
            )
        with pytest.raises(ValueError, match='not translation'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                translation=True,
            )


class TestDerived:
    """Y14.5 derived feature — part table, not the sheet."""

    def test_derived_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            derived=True)

        (declared,) = part.dimensions
        assert declared.derived is True
        assert declared.translation is False
        assert declared.unequally_disposed is False
        assert declared.tangent_plane is False
        assert declared.independency is False
        assert declared.projected is False
        assert declared.free_state is False
        assert declared.envelope is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert 'DERIVED' in declared.as_text()
        assert 'derived=True' in dimension_snippet(declared)

    def test_omitting_derived_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].derived is False
        assert ' DERIVED' not in part.dimensions[0].as_text()
        assert 'derived=' not in dimension_snippet(part.dimensions[0])

    def test_derived_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, derived=True)
        (declared,) = part.dimensions
        assert declared.derived is True
        assert declared.plus_minus is not None
        assert 'DERIVED' in declared.as_text()

    def test_derived_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, derived=True)
        (declared,) = part.dimensions
        assert declared.derived is True
        assert declared.places == 4
        assert 'derived=True' in dimension_snippet(declared)

    def test_derived_composes_with_translation(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            translation=True, derived=True)
        (declared,) = part.dimensions
        assert declared.derived is True
        assert declared.translation is True
        assert 'TRANSLATION' in declared.as_text()
        assert 'DERIVED' in declared.as_text()

    def test_derived_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, derived=True)
        (declared,) = part.dimensions
        assert declared.derived is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'DERIVED' in declared.as_text()

    def test_a_diametral_derived_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, derived=True)
        (declared,) = part.dimensions
        assert declared.derived is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'DERIVED' in declared.as_text()

    def test_an_angular_derived_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            derived=True)
        (declared,) = part.dimensions
        assert declared.derived is True
        assert declared.kind is DimensionKind.ANGULAR

    def test_an_ordinate_derived_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not derived'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                derived=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size_or_angle(self):
        with pytest.raises(ValueError, match='not derived'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                derived=True,
            )
        with pytest.raises(ValueError, match='not derived'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                derived=True,
            )
        with pytest.raises(ValueError, match='not derived'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                derived=True,
            )
        with pytest.raises(ValueError, match='not derived'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                derived=True,
            )


class TestUnitBasis:
    """Y14.5 unit basis — part table, not the sheet."""

    def test_unit_basis_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unit_basis=True)

        (declared,) = part.dimensions
        assert declared.unit_basis is True
        assert declared.derived is False
        assert declared.translation is False
        assert declared.unequally_disposed is False
        assert declared.tangent_plane is False
        assert declared.independency is False
        assert declared.projected is False
        assert declared.free_state is False
        assert declared.envelope is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert 'UNIT BASIS' in declared.as_text()
        assert 'unit_basis=True' in dimension_snippet(declared)

    def test_omitting_unit_basis_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].unit_basis is False
        assert ' UNIT BASIS' not in part.dimensions[0].as_text()
        assert 'unit_basis=' not in dimension_snippet(part.dimensions[0])

    def test_unit_basis_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, unit_basis=True)
        (declared,) = part.dimensions
        assert declared.unit_basis is True
        assert declared.plus_minus is not None
        assert 'UNIT BASIS' in declared.as_text()

    def test_unit_basis_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, unit_basis=True)
        (declared,) = part.dimensions
        assert declared.unit_basis is True
        assert declared.places == 4
        assert 'unit_basis=True' in dimension_snippet(declared)

    def test_unit_basis_composes_with_derived(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            derived=True, unit_basis=True)
        (declared,) = part.dimensions
        assert declared.unit_basis is True
        assert declared.derived is True
        assert 'DERIVED' in declared.as_text()
        assert 'UNIT BASIS' in declared.as_text()

    def test_unit_basis_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, unit_basis=True)
        (declared,) = part.dimensions
        assert declared.unit_basis is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'UNIT BASIS' in declared.as_text()

    def test_a_diametral_unit_basis_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, unit_basis=True)
        (declared,) = part.dimensions
        assert declared.unit_basis is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'UNIT BASIS' in declared.as_text()

    def test_an_angular_unit_basis_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            unit_basis=True)
        (declared,) = part.dimensions
        assert declared.unit_basis is True
        assert declared.kind is DimensionKind.ANGULAR

    def test_an_ordinate_unit_basis_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not unit basis'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                unit_basis=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size_or_angle(self):
        with pytest.raises(ValueError, match='not unit basis'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                unit_basis=True,
            )
        with pytest.raises(ValueError, match='not unit basis'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                unit_basis=True,
            )
        with pytest.raises(ValueError, match='not unit basis'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                unit_basis=True,
            )
        with pytest.raises(ValueError, match='not unit basis'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                unit_basis=True,
            )


class TestAverage:
    """Y14.5 average — part table, not the sheet."""

    def test_average_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            average=True)

        (declared,) = part.dimensions
        assert declared.average is True
        assert declared.unit_basis is False
        assert declared.derived is False
        assert declared.translation is False
        assert declared.unequally_disposed is False
        assert declared.tangent_plane is False
        assert declared.independency is False
        assert declared.projected is False
        assert declared.free_state is False
        assert declared.envelope is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert 'AVERAGE' in declared.as_text()
        assert 'average=True' in dimension_snippet(declared)

    def test_omitting_average_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].average is False
        assert ' AVERAGE' not in part.dimensions[0].as_text()
        assert 'average=' not in dimension_snippet(part.dimensions[0])

    def test_average_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, average=True)
        (declared,) = part.dimensions
        assert declared.average is True
        assert declared.plus_minus is not None
        assert 'AVERAGE' in declared.as_text()

    def test_average_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, average=True)
        (declared,) = part.dimensions
        assert declared.average is True
        assert declared.places == 4
        assert 'average=True' in dimension_snippet(declared)

    def test_average_composes_with_unit_basis(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unit_basis=True, average=True)
        (declared,) = part.dimensions
        assert declared.average is True
        assert declared.unit_basis is True
        assert 'UNIT BASIS' in declared.as_text()
        assert 'AVERAGE' in declared.as_text()

    def test_average_composes_with_derived(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            derived=True, average=True)
        (declared,) = part.dimensions
        assert declared.average is True
        assert declared.derived is True
        assert 'DERIVED' in declared.as_text()
        assert 'AVERAGE' in declared.as_text()

    def test_average_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, average=True)
        (declared,) = part.dimensions
        assert declared.average is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert 'AVERAGE' in declared.as_text()

    def test_a_diametral_average_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, average=True)
        (declared,) = part.dimensions
        assert declared.average is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert 'AVERAGE' in declared.as_text()

    def test_an_angular_average_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            average=True)
        (declared,) = part.dimensions
        assert declared.average is True
        assert declared.kind is DimensionKind.ANGULAR

    def test_an_ordinate_average_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not average'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                average=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size_or_angle(self):
        with pytest.raises(ValueError, match='not average'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                average=True,
            )
        with pytest.raises(ValueError, match='not average'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                average=True,
            )
        with pytest.raises(ValueError, match='not average'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                average=True,
            )
        with pytest.raises(ValueError, match='not average'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                average=True,
            )


class TestMmc:
    """Y14.5 MMC — part table, not the sheet."""

    def test_mmc_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            mmc=True)

        (declared,) = part.dimensions
        assert declared.mmc is True
        assert declared.lmc is False
        assert declared.average is False
        assert declared.unit_basis is False
        assert declared.derived is False
        assert declared.translation is False
        assert declared.unequally_disposed is False
        assert declared.tangent_plane is False
        assert declared.independency is False
        assert declared.projected is False
        assert declared.free_state is False
        assert declared.envelope is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert ' MMC' in declared.as_text()
        assert 'mmc=True' in dimension_snippet(declared)

    def test_omitting_mmc_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].mmc is False
        assert part.dimensions[0].lmc is False
        assert ' MMC' not in part.dimensions[0].as_text()
        assert 'mmc=' not in dimension_snippet(part.dimensions[0])
        assert 'lmc=' not in dimension_snippet(part.dimensions[0])

    def test_mmc_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, mmc=True)
        (declared,) = part.dimensions
        assert declared.mmc is True
        assert declared.plus_minus is not None
        assert ' MMC' in declared.as_text()

    def test_mmc_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, mmc=True)
        (declared,) = part.dimensions
        assert declared.mmc is True
        assert declared.places == 4
        assert 'mmc=True' in dimension_snippet(declared)

    def test_mmc_composes_with_average(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            average=True, mmc=True)
        (declared,) = part.dimensions
        assert declared.mmc is True
        assert declared.average is True
        assert 'AVERAGE' in declared.as_text()
        assert ' MMC' in declared.as_text()

    def test_mmc_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, mmc=True)
        (declared,) = part.dimensions
        assert declared.mmc is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert ' MMC' in declared.as_text()

    def test_a_diametral_mmc_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, mmc=True)
        (declared,) = part.dimensions
        assert declared.mmc is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert ' MMC' in declared.as_text()

    def test_an_angular_mmc_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            mmc=True)
        (declared,) = part.dimensions
        assert declared.mmc is True
        assert declared.kind is DimensionKind.ANGULAR

    def test_an_ordinate_mmc_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not MMC'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                mmc=True)

    def test_mmc_and_lmc_are_refused_together(self):
        part = _plate()
        with pytest.raises(ValueError, match='MMC and LMC'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
                mmc=True, lmc=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size_or_angle(self):
        with pytest.raises(ValueError, match='not MMC'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                mmc=True,
            )
        with pytest.raises(ValueError, match='not MMC'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                mmc=True,
            )
        with pytest.raises(ValueError, match='not MMC'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                mmc=True,
            )
        with pytest.raises(ValueError, match='not MMC'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                mmc=True,
            )


class TestLmc:
    """Y14.5 LMC — part table, not the sheet."""

    def test_lmc_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            lmc=True)

        (declared,) = part.dimensions
        assert declared.lmc is True
        assert declared.mmc is False
        assert declared.average is False
        assert ' LMC' in declared.as_text()
        assert 'lmc=True' in dimension_snippet(declared)

    def test_an_ordinate_lmc_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not LMC'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                lmc=True)

    def test_lmc_composes_with_average(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            average=True, lmc=True)
        (declared,) = part.dimensions
        assert declared.lmc is True
        assert declared.average is True
        assert 'AVERAGE' in declared.as_text()
        assert ' LMC' in declared.as_text()


class TestDiametral:
    """Y14.5 diametral zone — part table, not the sheet."""

    def test_diametral_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            diametral=True)

        (declared,) = part.dimensions
        assert declared.diametral is True
        assert declared.mmc is False
        assert declared.lmc is False
        assert declared.average is False
        assert declared.unit_basis is False
        assert declared.derived is False
        assert declared.translation is False
        assert declared.unequally_disposed is False
        assert declared.tangent_plane is False
        assert declared.independency is False
        assert declared.projected is False
        assert declared.free_state is False
        assert declared.envelope is False
        assert declared.statistical is False
        assert declared.places is None
        assert declared.basic is False
        assert ' DIA' in declared.as_text()
        assert 'diametral=True' in dimension_snippet(declared)

    def test_omitting_diametral_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].diametral is False
        assert ' DIA' not in part.dimensions[0].as_text()
        assert 'diametral=' not in dimension_snippet(part.dimensions[0])

    def test_diametral_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, diametral=True)
        (declared,) = part.dimensions
        assert declared.diametral is True
        assert declared.plus_minus is not None
        assert ' DIA' in declared.as_text()

    def test_diametral_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, diametral=True)
        (declared,) = part.dimensions
        assert declared.diametral is True
        assert declared.places == 4
        assert 'diametral=True' in dimension_snippet(declared)

    def test_diametral_composes_with_mmc(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            mmc=True, diametral=True)
        (declared,) = part.dimensions
        assert declared.diametral is True
        assert declared.mmc is True
        assert ' MMC' in declared.as_text()
        assert ' DIA' in declared.as_text()

    def test_diametral_composes_with_typical(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            typical=True, diametral=True)
        (declared,) = part.dimensions
        assert declared.diametral is True
        assert declared.typical is True
        assert 'TYP' in declared.as_text()
        assert ' DIA' in declared.as_text()

    def test_a_diametral_kind_diametral_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, diametral=True)
        (declared,) = part.dimensions
        assert declared.diametral is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert ' DIA' in declared.as_text()

    def test_an_angular_diametral_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            diametral=True)
        (declared,) = part.dimensions
        assert declared.diametral is True
        assert declared.kind is DimensionKind.ANGULAR

    def test_an_ordinate_diametral_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not diametral'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                diametral=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size_or_angle(self):
        with pytest.raises(ValueError, match='not diametral'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                diametral=True,
            )
        with pytest.raises(ValueError, match='not diametral'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                diametral=True,
            )
        with pytest.raises(ValueError, match='not diametral'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                diametral=True,
            )
        with pytest.raises(ValueError, match='not diametral'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                diametral=True,
            )


class TestArrowsOutside:
    """Y14.5 §1.7.2 / §1.7.6 arrows-outside — part table, not the sheet."""

    def test_arrows_outside_is_on_the_declaration(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            arrows_outside=True)

        (declared,) = part.dimensions
        assert declared.arrows_outside is True
        assert declared.diametral is False
        assert declared.mmc is False
        assert declared.lmc is False
        assert declared.average is False
        assert declared.unit_basis is False
        assert declared.derived is False
        assert declared.basic is False
        assert ' ARROWS OUT' in declared.as_text()
        assert 'arrows_outside=True' in dimension_snippet(declared)

    def test_omitting_arrows_outside_leaves_false(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        assert part.dimensions[0].arrows_outside is False
        assert ' ARROWS OUT' not in part.dimensions[0].as_text()
        assert 'arrows_outside=' not in dimension_snippet(part.dimensions[0])

    def test_arrows_outside_composes_with_plus_minus(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, arrows_outside=True)
        (declared,) = part.dimensions
        assert declared.arrows_outside is True
        assert declared.plus_minus is not None
        assert ' ARROWS OUT' in declared.as_text()

    def test_arrows_outside_composes_with_places(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            places=4, arrows_outside=True)
        (declared,) = part.dimensions
        assert declared.arrows_outside is True
        assert declared.places == 4
        assert 'arrows_outside=True' in dimension_snippet(declared)

    def test_arrows_outside_composes_with_diametral(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            diametral=True, arrows_outside=True)
        (declared,) = part.dimensions
        assert declared.arrows_outside is True
        assert declared.diametral is True
        assert ' DIA' in declared.as_text()
        assert ' ARROWS OUT' in declared.as_text()

    def test_arrows_outside_composes_with_mmc(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            mmc=True, arrows_outside=True)
        (declared,) = part.dimensions
        assert declared.arrows_outside is True
        assert declared.mmc is True
        assert ' MMC' in declared.as_text()
        assert ' ARROWS OUT' in declared.as_text()

    def test_a_diametral_kind_arrows_outside_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, arrows_outside=True)
        (declared,) = part.dimensions
        assert declared.arrows_outside is True
        assert declared.kind is DimensionKind.DIAMETRAL
        assert ' ARROWS OUT' in declared.as_text()

    def test_an_angular_arrows_outside_is_allowed(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.ANGULAR, 90.0, to='Boss1.right',
            arrows_outside=True)
        (declared,) = part.dimensions
        assert declared.arrows_outside is True
        assert declared.kind is DimensionKind.ANGULAR

    def test_an_ordinate_arrows_outside_is_refused(self):
        part = _plate()
        with pytest.raises(ValueError, match='not arrows-outside'):
            part.named_face('Boss1.top').dimension(
                DimensionKind.ORDINATE, 5.0 * mm, to='Boss1.bottom',
                arrows_outside=True)

    def test_a_hand_built_record_refuses_a_kind_that_is_not_a_size_or_angle(self):
        with pytest.raises(ValueError, match='not arrows-outside'):
            DeclaredDimension(
                kind=DimensionKind.HOLE,
                face_ids=('Clearance.wall',),
                nominal=8.0,
                arrows_outside=True,
            )
        with pytest.raises(ValueError, match='not arrows-outside'):
            DeclaredDimension(
                kind=DimensionKind.ORIGIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                arrows_outside=True,
            )
        with pytest.raises(ValueError, match='not arrows-outside'):
            DeclaredDimension(
                kind=DimensionKind.BASELINE,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                arrows_outside=True,
            )
        with pytest.raises(ValueError, match='not arrows-outside'):
            DeclaredDimension(
                kind=DimensionKind.CHAIN,
                face_ids=('Boss1.top', 'Boss1.bottom'),
                nominal=8.0,
                arrows_outside=True,
            )
