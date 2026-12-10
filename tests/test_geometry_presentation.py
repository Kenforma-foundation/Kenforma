"""
tests/test_geometry_presentation.py
===================================
First presentation-PMI slice — annotation plane + text point.

Semantic PMI already lives on the part. This file pins the
*placement* derived from ``named_face_frame``: millimetres, not
metres (the CAF writer unit), and a plane that sits on the face
rather than a made-up origin.

What this file is not
---------------------
A STEP writer (``test_step_presentation_pmi``). Filled arrows
live in ``test_geometry_presentation_view``. Binary DWG / ODA.
DualBrep / CADFS.

Pure Python: ``named_face_frame`` is a feature-tree prediction.
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.dimension import DimensionKind
from kenforma.geometry.presentation import (
    TEXT_OFFSET_MM,
    PresentAt,
    PresentAtError,
    PresentationPlacement,
    apply_present_at,
    in_plane_x,
    placement_for_dimension,
    placement_for_faces,
    placement_for_frame,
    placement_for_datum,
    placement_for_tolerance,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _plate(name='pres_plate') -> Part:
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


def _plate_with_hole() -> Part:
    part = _plate('pres_hole')
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    return part


class TestTheOffsetIsANamedConstant:
    def test_ten_millimetres(self):
        assert TEXT_OFFSET_MM == 10.0


class TestInPlaneX:
    def test_a_plus_z_face_puts_text_along_plus_y(self):
        assert in_plane_x((0.0, 0.0, 1.0)) == pytest.approx((0.0, 1.0, 0.0))

    def test_it_is_a_unit_and_perpendicular(self):
        normal = (0.0, 0.0, 1.0)
        x_dir = in_plane_x(normal)
        assert math.hypot(*x_dir) == pytest.approx(1.0)
        assert sum(a * b for a, b in zip(normal, x_dir)) == pytest.approx(0.0)

    def test_zero_is_none(self):
        assert in_plane_x((0.0, 0.0, 0.0)) is None


class TestAPlanarHeight:
    def test_origin_is_the_top_face_in_millimetres(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        placement = placement_for_dimension(part, part.dimensions[0])

        assert placement is not None
        assert placement.origin[2] == pytest.approx(5.0)
        assert placement.origin[2] > 0.1, 'looks like metres'
        assert placement.normal == pytest.approx((0.0, 0.0, 1.0))

    def test_point2_is_the_bottom_face(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        placement = placement_for_dimension(part, part.dimensions[0])

        assert placement.point2[2] == pytest.approx(0.0)
        assert placement.direction == pytest.approx((0.0, 0.0, -1.0))

    def test_text_sits_the_named_offset_in_the_plane(self):
        part = _plate()
        placement = placement_for_faces(part, ('Boss1.top',))
        x_dir = in_plane_x(placement.normal)
        expected = (
            placement.origin[0] + TEXT_OFFSET_MM * x_dir[0],
            placement.origin[1] + TEXT_OFFSET_MM * x_dir[1],
            placement.origin[2] + TEXT_OFFSET_MM * x_dir[2],
        )
        assert placement.text_point == pytest.approx(expected)
        # On the plate top that is +Y, so y = origin_y + 10.
        assert placement.text_point[1] == pytest.approx(
            placement.origin[1] + TEXT_OFFSET_MM)
        assert placement.text_point[2] == pytest.approx(placement.origin[2])


class TestAToleranceUsesTheSamePlane:
    def test_flatness_on_the_top_is_the_top_plane(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        placement = placement_for_tolerance(part, part.tolerances[0])
        height = placement_for_faces(part, ('Boss1.top',))

        assert placement == height
        assert placement.origin[2] == pytest.approx(5.0)


class TestADatumUsesTheSamePlane:
    def test_datum_a_on_the_top_is_the_top_plane(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        placement = placement_for_datum(part, part.datums['A'])
        height = placement_for_faces(part, ('Boss1.top',))

        assert placement == height
        assert placement.origin[2] == pytest.approx(5.0)


class TestACylinder:
    def test_text_sits_outside_the_radius(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        placement = placement_for_dimension(part, part.dimensions[0])

        assert placement is not None
        radial = math.dist(placement.origin, placement.text_point)
        assert radial == pytest.approx(4.5 + TEXT_OFFSET_MM)
        # Metres would put the text ~0.0145 from the axis.
        assert radial > 1.0, 'looks like metres'
        assert math.hypot(*placement.normal) == pytest.approx(1.0)


class TestRefusals:
    def test_unknown_face_is_none_not_an_invented_plane(self):
        assert placement_for_faces(_plate(), ('NoSuch.face',)) is None

    def test_empty_face_ids_are_none(self):
        assert placement_for_faces(_plate(), ()) is None

    def test_a_zero_normal_is_refused(self):
        with pytest.raises(ValueError, match='zero vector'):
            PresentationPlacement(
                origin=(0.0, 0.0, 0.0),
                normal=(0.0, 0.0, 0.0),
                text_point=(10.0, 0.0, 0.0),
            )

    def test_placement_for_frame_skips_an_unknown_kind(self):
        from kenforma.geometry.face_frame import FaceFrame
        frame = FaceFrame(kind='cone', point=(0.0, 0.0, 0.0))
        assert placement_for_frame(frame) is None


class TestAuthorPresentAt:
    """First author-placed presentation slice. Not full D7."""

    def test_text_point_wins_over_the_derived_offset(self):
        part = _plate()
        face = part.named_face('Boss1.top')
        face.dimension(DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        returned = face.present_at((35.0, 10.0, 15.0))

        assert returned is face
        derived = placement_for_faces(part, ('Boss1.top', 'Boss1.bottom'))
        placement = placement_for_dimension(part, part.dimensions[0])

        assert placement.origin == pytest.approx(derived.origin)
        assert placement.normal == pytest.approx(derived.normal)
        assert placement.point2 == pytest.approx(derived.point2)
        assert placement.text_point == pytest.approx((35.0, 10.0, 15.0))
        assert placement.text_point[1] != pytest.approx(
            derived.origin[1] + TEXT_OFFSET_MM)

    def test_quantities_convert_to_millimetres(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom'
        ).present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))

        placement = placement_for_dimension(part, part.dimensions[0])
        assert placement.text_point == pytest.approx((35.0, 10.0, 15.0))
        assert placement.origin[2] == pytest.approx(5.0)

    def test_a_tolerance_keeps_its_own_text(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05)
        ).present_at((8.0, 12.0, 5.0))

        dim = placement_for_dimension(part, part.dimensions[0])
        tol = placement_for_tolerance(part, part.tolerances[0])
        assert dim.text_point[1] == pytest.approx(
            dim.origin[1] + TEXT_OFFSET_MM)
        assert tol.text_point == pytest.approx((8.0, 12.0, 5.0))

    def test_a_full_author_plane_stands_without_a_prediction(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        # Replace the record's faces with an unpredictable name so
        # the derived plane is None; the author plane still writes.
        from dataclasses import replace
        ghost = replace(
            part.dimensions[0],
            face_ids=('NoSuch.face',),
            present_at=PresentAt(
                text_point=(1.0, 2.0, 3.0),
                origin=(0.0, 0.0, 5.0),
                normal=(0.0, 0.0, 1.0),
            ),
        )
        part._dimensions[0] = ghost

        placement = placement_for_dimension(part, ghost)
        assert placement is not None
        assert placement.origin == pytest.approx((0.0, 0.0, 5.0))
        assert placement.text_point == pytest.approx((1.0, 2.0, 3.0))

    def test_a_second_call_replaces_the_first(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom'
        ).present_at((1.0, 2.0, 3.0)).present_at((4.0, 5.0, 6.0))

        placement = placement_for_dimension(part, part.dimensions[0])
        assert placement.text_point == pytest.approx((4.0, 5.0, 6.0))
        assert len(part.dimensions) == 1

    def test_empty_face_is_refused(self):
        part = _plate()
        with pytest.raises(PresentAtError, match='declare a dimension'):
            part.named_face('Boss1.top').present_at((1.0, 2.0, 3.0))

    def test_ambiguous_face_is_refused_without_a_recent_declare(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        part._last_pmi = None
        with pytest.raises(PresentAtError, match='more than one'):
            part.named_face('Boss1.top').present_at((1.0, 2.0, 3.0))

    def test_a_zero_author_normal_is_refused(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        with pytest.raises(ValueError, match='zero vector'):
            part.named_face('Boss1.top').present_at(
                (1.0, 2.0, 3.0), normal=(0.0, 0.0, 0.0))

    def test_apply_present_at_is_a_no_op_without_an_author(self):
        derived = PresentationPlacement(
            origin=(0.0, 0.0, 5.0),
            normal=(0.0, 0.0, 1.0),
            text_point=(0.0, 10.0, 5.0),
        )
        assert apply_present_at(derived, None) is derived
        assert apply_present_at(None, None) is None

    def test_the_snippet_names_the_author_text(self):
        from kenforma.geometry.dimension import dimension_snippet

        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom'
        ).present_at((35.0, 10.0, 15.0))
        snippet = dimension_snippet(part.dimensions[0])
        assert '.present_at((35.0, 10.0, 15.0))' in snippet
        assert 'DimensionKind.LINEAR' in snippet
