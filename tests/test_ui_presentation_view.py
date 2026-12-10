"""
tests/test_ui_presentation_view.py
==================================
Qt-free projection of the first 3D presentation-viewer slice.

The overlay paints ``world_strokes`` / ``world_label`` through the
same ``_project`` the sketch overlay already uses. This file pins
two properties that do not need a display:

* a leader's endpoints land on different pixels
* millimetres converted to metres stay on-screen; mm-as-metres
  would throw the text tens of metres off the plate

What this file is not
---------------------
A widget paint test (display tier). Author-placed presentation.
Binary DWG / ODA. DualBrep. Full D7.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.dimension import DimensionKind
from kenforma.geometry.presentation_view import (
    ROLE_ARC,
    ROLE_BASIC_BOX,
    ROLE_ORIGIN,
    ROLE_LEADER_ELBOW,
    ROLE_LEADER_ELBOW_DOUBLE,
    ROLE_REFERENCE,
    ROLE_LIMIT,
    ROLE_NOT_TO_SCALE,
    ROLE_DATUM,
    ROLE_DATUM_TARGET,
    ROLE_EXTENSION,
    ROLE_FCF,
    ROLE_LEADER,
    ROLE_SPAN,
    callouts_from_part,
    is_basic,
    is_hole_callout,
    is_ordinate,
    is_baseline,
    is_chain,
    is_origin,
    is_reference,
    is_limit,
    is_not_to_scale,
    is_maximum,
    is_minimum,
    is_single_limit,
    is_repetitive,
    is_statistical,
    is_arc_length,
    is_spherical,
    is_controlled_radius,
    is_square,
    is_depth,
    is_counterbore,
    is_countersink,
    is_spotface,
    is_taper,
    is_slope,
    is_chamfer,
    is_thru,
    is_typical,
    is_equally_spaced,
    is_continuous_feature,
    continuous_feature_hexagon_from_callout,
    world_continuous_feature_hexagon,
    is_between,
    is_between_extremities,
    is_all_around,
    is_all_over,
    is_envelope,
    is_free_state,
    is_projected,
    is_independency,
    is_tangent_plane,
    is_unequally_disposed,
    is_translation,
    is_leader_elbow,
    is_leader_elbow_double,
    is_through_line_diameter,
    SPHERICAL_DIAMETER_PREFIX,
    CONTROLLED_RADIUS_PREFIX,
    SQUARE_PREFIX,
    DEPTH_PREFIX,
    COUNTERBORE_PREFIX,
    COUNTERSINK_PREFIX,
    SPOTFACE_PREFIX,
    TAPER_PREFIX,
    SLOPE_PREFIX,
    CHAMFER_NOTE,
    THRU_NOTE,
    TYPICAL_NOTE,
    EQUALLY_SPACED_NOTE,
    CONTINUOUS_FEATURE_NOTE,
    BETWEEN_NOTE,
    ALL_AROUND_NOTE,
    ALL_OVER_NOTE,
    ENVELOPE_NOTE,
    FREE_STATE_NOTE,
    PROJECTED_NOTE,
    INDEPENDENCY_NOTE,
    TANGENT_PLANE_NOTE,
    UNEQUALLY_DISPOSED_NOTE,
    TRANSLATION_NOTE,
    CIRCULAR_DIAMETER_PREFIX,
    world_arrows,
    world_basic_box,
    world_origin_circle,
    world_leader_elbow_circle,
    world_leader_elbow_double,
    world_reference_parens,
    world_limit_stack,
    world_not_to_scale_underline,
    world_statistical_hexagon,
    world_arc_length_mark,
    world_datum_box,
    world_datum_target,
    world_datums,
    is_datum_target,
    is_movable_datum_target,
    world_movable_datum_target,
    ROLE_MOVABLE_DATUM_TARGET,
    DATUM_TRIANGLE_SIDE_MM,
    world_extensions,
    world_fcf,
    is_composite,
    world_label,
    world_offset_span,
    world_strokes,
)
from kenforma.part import Material, Part
from kenforma.ui.sketch_overlay import _SKETCH_RGBA, _build_projection, _project
from kenforma.units import UnitSystem, degree, mm


class _Camera:
    def __init__(self, pos=(0.05, 0.08, 0.12), target=(0.02, 0.02, 0.002),
                 fov=45.0):
        self._pos = np.array(pos, dtype=np.float64)
        self.target = np.array(target, dtype=np.float64)
        self.fov = fov

    def position(self):
        return self._pos


def _plate_with_height() -> Part:
    part = Part(name='overlay_plate', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
    return part


def _plate_with_basic() -> Part:
    part = Part(name='overlay_basic', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom', basic=True)
    return part


def _plate_with_hole() -> Part:
    part = Part(name='overlay_hole', units=UnitSystem('mm', 'degree'),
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
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    part.named_face('Clearance.wall').dimension(
        DimensionKind.DIAMETRAL, 9.0 * mm)
    return part


def _plate_with_hole_stack() -> Part:
    part = Part(name='overlay_hole_stack', units=UnitSystem('mm', 'degree'),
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
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    part.named_face('Clearance.wall').dimension(
        DimensionKind.HOLE, 9.0 * mm)
    return part


def _plate_with_through_line() -> Part:
    part = Part(name='overlay_through_line', units=UnitSystem('mm', 'degree'),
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
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    part.named_face('Clearance.wall').dimension(
        DimensionKind.DIAMETER, 9.0 * mm)
    return part


def _plate_with_ordinate() -> Part:
    part = Part(name='overlay_ordinate', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.side_3').dimension(
        DimensionKind.ORDINATE, 40.0 * mm, to='Boss1.side_1')
    return part


def _plate_with_baseline() -> Part:
    part = Part(name='overlay_baseline', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.side_3').dimension(
        DimensionKind.BASELINE, 40.0 * mm, to='Boss1.side_1')
    return part


def _plate_with_chain() -> Part:
    part = Part(name='overlay_chain', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.side_3').dimension(
        DimensionKind.CHAIN, 40.0 * mm, to='Boss1.side_1')
    return part


def _plate_with_origin() -> Part:
    part = Part(name='overlay_origin', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.side_3').dimension(
        DimensionKind.ORIGIN, 40.0 * mm, to='Boss1.side_1')
    return part


def _plate_with_reference() -> Part:
    part = Part(name='overlay_ref', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        reference=True)
    return part


def _plate_with_limit() -> Part:
    part = Part(name='overlay_limit', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        plus_minus=0.1 * mm, limit=True)
    return part


def _plate_with_not_to_scale() -> Part:
    part = Part(name='overlay_nts', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        not_to_scale=True)
    return part


def _plate_with_maximum() -> Part:
    part = Part(name='overlay_max', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        maximum=True)
    return part


def _plate_with_minimum() -> Part:
    part = Part(name='overlay_min', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        minimum=True)
    return part


def _plate_with_corner() -> Part:
    part = Part(name='overlay_corner', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.side_0').dimension(
        DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3')
    return part


class TestThePaletteNamesTheViewer:
    def test_presentation_keys_are_plain_rgba(self):
        for key in ('presentation_leader', 'presentation_span',
                    'presentation_text', 'presentation_arrow'):
            value = _SKETCH_RGBA[key]
            assert isinstance(value, tuple)
            assert len(value) == 4


class TestAProjectedLeader:
    def test_endpoints_are_distinct_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_height())
        mvp = _build_projection(_Camera(), 800, 600)
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)

        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600

    def test_the_label_lands_near_the_leader_end(self):
        (callout,) = callouts_from_part(_plate_with_height())
        mvp = _build_projection(_Camera(), 800, 600)
        leader = world_strokes(callout)[0]
        value = next(
            s for s in world_strokes(callout)[1:] if s.role == 'leader')
        label = world_label(callout)
        attach = _project(np.array(leader.end), mvp, 800, 600)
        text = _project(np.array(label.point), mvp, 800, 600)
        value_end = _project(np.array(value.end), mvp, 800, 600)

        # Face-attach stays at the placement; letters ride the value leader.
        assert attach != text
        assert value_end is not None and text is not None
        assert abs(value_end[0] - text[0]) < 40
        assert abs(value_end[1] - text[1]) < 40
        assert 'LINEAR' in label.text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        """A forgotten /1000 puts the text ~10 m from a 40 mm plate."""
        (callout,) = callouts_from_part(_plate_with_height())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        # Treating mm as metres is either clipped or nowhere near the plate.
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


class TestAProjectedArrow:
    def test_the_three_vertices_are_distinct_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_height())
        mvp = _build_projection(_Camera(), 800, 600)
        leader = next(a for a in world_arrows(callout)
                      if a.role == ROLE_LEADER)
        pts = [
            _project(np.array(vertex), mvp, 800, 600)
            for vertex in leader.vertices()
        ]
        assert all(pt is not None for pt in pts)
        assert len({pt for pt in pts}) == 3
        for pt in pts:
            assert 0 <= pt[0] < 800 and 0 <= pt[1] < 600

    def test_the_tip_lands_on_the_leader_start(self):
        (callout,) = callouts_from_part(_plate_with_height())
        mvp = _build_projection(_Camera(), 800, 600)
        stroke = world_strokes(callout)[0]
        leader = next(a for a in world_arrows(callout)
                      if a.role == ROLE_LEADER)
        start = _project(np.array(stroke.start), mvp, 800, 600)
        tip = _project(np.array(leader.tip), mvp, 800, 600)
        assert start == tip


class TestTheToggleIsPersisted:
    def test_setup_writes_the_settings_key(self):
        """Lead laptop: setChecked(True) is a no-op when already on.

        Setup must persist ``presentationVisible`` itself so the
        wiring test does not read None.
        """
        source = (
            Path(__file__).resolve().parent.parent
            / 'kenforma' / 'ui' / 'mainwindow.py'
        ).read_text(encoding='utf-8')
        assert 'self._remember_presentation_visibility(bool(visible))' in source
        assert "setValue('presentationVisible'" in source


class TestTheOverlayPaintsArrows:
    def test_draw_presentation_fills_the_triangle(self):
        source = (
            Path(__file__).resolve().parent.parent
            / 'kenforma' / 'ui' / 'sketch_overlay.py'
        ).read_text(encoding='utf-8')
        assert 'world_arrows' in source
        assert 'presentation_arrow' in source
        assert 'drawPolygon' in source
        assert 'world_plus_minus' in source
        assert 'world_datums' in source
        assert 'world_datum_box' in source
        assert 'world_fcf' in source
        assert 'world_basic_box' in source
        assert 'world_origin_circle' in source
        assert 'world_leader_elbow_circle' in source
        assert 'world_leader_elbow_double' in source
        assert 'world_continuous_feature_hexagon' in source
        assert 'world_reference_parens' in source
        assert 'world_limit_stack' in source
        assert 'world_extensions' in source
        assert 'world_strokes' in source


class TestAProjectedDatum:
    def test_the_triangle_vertices_are_distinct_on_screen(self):
        part = _plate_with_height()
        part.named_face('Boss1.top').as_datum('A')
        datum = next(c for c in callouts_from_part(part) if c.kind == 'datum')
        mvp = _build_projection(_Camera(), 800, 600)
        (triangle,) = world_datums(datum)
        pts = [
            _project(np.array(vertex), mvp, 800, 600)
            for vertex in triangle.vertices()
        ]
        assert all(pt is not None for pt in pts)
        assert len({pt for pt in pts}) == 3
        for pt in pts:
            assert 0 <= pt[0] < 800 and 0 <= pt[1] < 600
        assert triangle.role == ROLE_DATUM

    def test_the_box_edges_stay_on_screen(self):
        part = _plate_with_height()
        part.named_face('Boss1.top').as_datum('A')
        datum = next(c for c in callouts_from_part(part) if c.kind == 'datum')
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_datum_box(datum)
        assert len(edges) == 4
        for stroke in edges:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert a != b
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600


class TestAProjectedFcf:
    def test_the_box_edges_stay_on_screen(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate_with_height()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        tolerance = next(
            c for c in callouts_from_part(part) if c.kind == 'tolerance')
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_fcf(tolerance)
        assert len(edges) == 5
        for stroke in edges:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert a != b
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert {s.role for s in edges} == {ROLE_FCF}

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_from_callout

        part = _plate_with_height()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        tolerance = next(
            c for c in callouts_from_part(part) if c.kind == 'tolerance')
        mvp = _build_projection(_Camera(), 800, 600)
        raw = fcf_from_callout(tolerance)[0]
        converted = world_fcf(tolerance)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedCompositeFcf:
    """Composite two-row FCF projects on-screen. Not full D7."""

    def _part(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = Part(name='overlay_composite',
                    units=UnitSystem('mm', 'degree'),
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
        part.named_face('Boss1.top').tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.5, diametral=True),
            datums=('A', 'B', 'C'),
            composite=ToleranceZone(0.1, diametral=True),
            composite_datums=('A',),
        )
        return part

    def test_the_two_row_box_stays_on_screen(self):
        from kenforma.drawing.annotation.gdt import FCF_ROW_HEIGHT_MM

        callout = next(
            c for c in callouts_from_part(self._part())
            if c.kind == 'tolerance')
        # Default _Camera was framed for the old classic frustum
        # (twice as wide as the shader). The two-row FCF then sat
        # on screen at y≈330; the shader-matched overlay puts the
        # same world box at y=659, off a 600 px frame (#3037).
        # Twice the eye distance restores the intended framing.
        mvp = _build_projection(
            _Camera(pos=(0.08, 0.14, 0.238)), 800, 600)
        edges = world_fcf(callout)
        assert is_composite(callout)
        assert callout.fcf.height == 2 * FCF_ROW_HEIGHT_MM
        assert len(edges) > 5
        pixels = []
        for stroke in edges:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600
            assert 0 <= b[0] < 800 and 0 <= b[1] < 600
            pixels.extend((a, b))
        assert len(set(pixels)) > 1
        assert {s.role for s in edges} == {ROLE_FCF}

    def test_a_single_frame_is_not_composite(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate_with_height()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        tolerance = next(
            c for c in callouts_from_part(part) if c.kind == 'tolerance')
        assert is_composite(tolerance) is False
        assert len(world_fcf(tolerance)) == 5


class TestAProjectedExtension:
    def test_the_pair_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_height())
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_extensions(callout)
        assert len(edges) == 2
        for stroke in edges:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert a != b
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600
            assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        assert {s.role for s in edges} == {ROLE_EXTENSION}

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            extensions_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_height())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = extensions_from_callout(callout)[0]
        converted = world_extensions(callout)[0]
        raw_pt = _project(np.array(raw.end), mvp, 800, 600)
        converted_pt = _project(np.array(converted.end), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedOffsetSpan:
    def test_the_drawn_span_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_height())
        mvp = _build_projection(_Camera(), 800, 600)
        (stroke,) = world_offset_span(callout)
        a = _project(np.array(stroke.start), mvp, 800, 600)
        b = _project(np.array(stroke.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        assert stroke.role == 'span'
        origin = _project(np.array(callout.as_metres().origin), mvp, 800, 600)
        assert a != origin

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import offset_span_mm

        (callout,) = callouts_from_part(_plate_with_height())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = offset_span_mm(callout)[0]
        converted = world_offset_span(callout)[0].start
        raw_pt = _project(np.array(raw), mvp, 800, 600)
        converted_pt = _project(np.array(converted), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedCircularLeader:
    """Rim-arrow circular form projects on-screen. Not full D7."""

    def test_the_leader_leaves_the_axis(self):
        (callout,) = callouts_from_part(_plate_with_hole())
        mvp = _build_projection(_Camera(), 800, 600)
        (leader,) = world_strokes(callout)
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        origin = _project(np.array(callout.as_metres().origin), mvp, 800, 600)

        assert a is not None and b is not None
        assert a != b
        assert a != origin
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        assert leader.role == ROLE_LEADER

    def test_the_tip_lands_on_the_rim(self):
        (callout,) = callouts_from_part(_plate_with_hole())
        mvp = _build_projection(_Camera(), 800, 600)
        stroke = world_strokes(callout)[0]
        arrow = next(a for a in world_arrows(callout)
                     if a.role == ROLE_LEADER)
        start = _project(np.array(stroke.start), mvp, 800, 600)
        tip = _project(np.array(arrow.tip), mvp, 800, 600)
        assert start == tip
        assert '⌀' in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_hole())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


class TestAProjectedAngularArc:
    """Two-plane angular arc projects on-screen. Not full D7."""

    def test_the_arc_chords_stay_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_corner())
        mvp = _build_projection(_Camera(), 800, 600)
        strokes = world_strokes(callout)
        assert strokes
        assert {s.role for s in strokes} == {ROLE_ARC}
        for stroke in strokes:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert a != b
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600
            assert 0 <= b[0] < 800 and 0 <= b[1] < 600

    def test_the_tips_land_on_the_arc_ends(self):
        (callout,) = callouts_from_part(_plate_with_corner())
        mvp = _build_projection(_Camera(), 800, 600)
        strokes = world_strokes(callout)
        arrows = [a for a in world_arrows(callout) if a.role == ROLE_ARC]
        assert len(arrows) == 2
        ends = {
            _project(np.array(strokes[0].start), mvp, 800, 600),
            _project(np.array(strokes[-1].end), mvp, 800, 600),
        }
        tips = {_project(np.array(a.tip), mvp, 800, 600) for a in arrows}
        assert None not in ends and None not in tips
        assert tips == ends
        assert '°' in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            angular_arc_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_corner())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = angular_arc_from_callout(callout)[0]
        converted = world_strokes(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedHoleCallout:
    """Rim-arrow hole-callout stack projects on-screen. Not full D7."""

    def test_the_leader_leaves_the_axis(self):
        (callout,) = callouts_from_part(_plate_with_hole_stack())
        mvp = _build_projection(_Camera(), 800, 600)
        (leader,) = world_strokes(callout)
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        origin = _project(np.array(callout.as_metres().origin), mvp, 800, 600)

        assert is_hole_callout(callout)
        assert a is not None and b is not None
        assert a != b
        assert a != origin
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        assert leader.role == ROLE_LEADER

    def test_the_tip_lands_on_the_rim_and_letters_the_stack(self):
        (callout,) = callouts_from_part(_plate_with_hole_stack())
        mvp = _build_projection(_Camera(), 800, 600)
        stroke = world_strokes(callout)[0]
        arrow = next(a for a in world_arrows(callout)
                     if a.role == ROLE_LEADER)
        start = _project(np.array(stroke.start), mvp, 800, 600)
        tip = _project(np.array(arrow.tip), mvp, 800, 600)
        assert start == tip
        assert 'THRU' in world_label(callout).text
        assert '⌀' in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_hole_stack())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


class TestAProjectedThroughLineDiameter:
    """Opposite-rim through-line projects on-screen. Not full D7."""

    def test_the_stubs_leave_the_axis(self):
        (callout,) = callouts_from_part(_plate_with_through_line())
        mvp = _build_projection(_Camera(), 800, 600)
        strokes = world_strokes(callout)
        origin = _project(np.array(callout.as_metres().origin), mvp, 800, 600)
        spans = [s for s in strokes if s.role == ROLE_SPAN]

        assert is_through_line_diameter(callout)
        assert spans
        for stroke in spans:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert a != b
            assert a != origin
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600
            assert 0 <= b[0] < 800 and 0 <= b[1] < 600

    def test_the_tips_land_on_the_rims_and_letter_diameter(self):
        from kenforma.geometry.presentation_view import through_line_ends_mm

        (callout,) = callouts_from_part(_plate_with_through_line())
        mvp = _build_projection(_Camera(), 800, 600)
        arrows = [a for a in world_arrows(callout) if a.role == ROLE_SPAN]
        ends = through_line_ends_mm(callout)
        assert len(arrows) == 2
        assert ends is not None
        tips = {_project(np.array(a.tip), mvp, 800, 600) for a in arrows}
        rims = {
            _project(np.array(tuple(c / 1000.0 for c in ends[0])), mvp, 800, 600),
            _project(np.array(tuple(c / 1000.0 for c in ends[1])), mvp, 800, 600),
        }
        assert None not in tips and None not in rims
        assert tips == rims
        assert '⌀' in world_label(callout).text
        assert 'THRU' not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import through_line_ends_mm

        (callout,) = callouts_from_part(_plate_with_through_line())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = through_line_ends_mm(callout)[0]
        converted = world_strokes(callout)[0]
        raw_pt = _project(np.array(raw), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedOrdinate:
    """Feature-leader ordinate projects on-screen. Not full D7."""

    def test_the_leader_leaves_the_origin(self):
        (callout,) = callouts_from_part(_plate_with_ordinate())
        mvp = _build_projection(_Camera(), 800, 600)
        (leader,) = world_strokes(callout)
        origin = _project(np.array(callout.as_metres().origin), mvp, 800, 600)
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)

        assert is_ordinate(callout)
        assert a is not None and b is not None
        assert a != b
        assert a != origin
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        assert leader.role == ROLE_LEADER
        assert world_arrows(callout) == ()

    def test_the_letters_are_the_absolute_value(self):
        (callout,) = callouts_from_part(_plate_with_ordinate())
        assert world_label(callout).text == '40.000'
        assert 'ORDINATE' not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import ordinate_ends_mm

        (callout,) = callouts_from_part(_plate_with_ordinate())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = ordinate_ends_mm(callout)[0]
        converted = world_strokes(callout)[0]
        raw_pt = _project(np.array(raw), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedBaseline:
    """Level-offset baseline stack projects on-screen. Not full D7."""

    def test_the_span_leaves_the_features(self):
        (callout,) = callouts_from_part(_plate_with_baseline())
        mvp = _build_projection(_Camera(), 800, 600)
        (span,) = world_strokes(callout)
        origin = _project(np.array(callout.as_metres().origin), mvp, 800, 600)
        feature = _project(
            np.array(callout.as_metres().point2), mvp, 800, 600)
        a = _project(np.array(span.start), mvp, 800, 600)
        b = _project(np.array(span.end), mvp, 800, 600)

        assert is_baseline(callout)
        assert is_ordinate(callout) is False
        assert a is not None and b is not None
        assert a != b
        assert a != origin
        assert b != feature
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        assert span.role == ROLE_SPAN
        arrows = world_arrows(callout)
        assert len(arrows) == 2
        assert {arrow.role for arrow in arrows} == {ROLE_SPAN}
        assert world_extensions(callout)

    def test_the_letters_are_the_absolute_value(self):
        (callout,) = callouts_from_part(_plate_with_baseline())
        assert world_label(callout).text == '40.000'
        assert 'BASELINE' not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import baseline_ends_mm

        (callout,) = callouts_from_part(_plate_with_baseline())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = baseline_ends_mm(callout)[0]
        converted = world_strokes(callout)[0]
        raw_pt = _project(np.array(raw), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedChain:
    """Shared-offset chain span projects on-screen. Not full D7."""

    def test_the_span_leaves_the_features(self):
        (callout,) = callouts_from_part(_plate_with_chain())
        mvp = _build_projection(_Camera(), 800, 600)
        (span,) = world_strokes(callout)
        origin = _project(np.array(callout.as_metres().origin), mvp, 800, 600)
        feature = _project(
            np.array(callout.as_metres().point2), mvp, 800, 600)
        a = _project(np.array(span.start), mvp, 800, 600)
        b = _project(np.array(span.end), mvp, 800, 600)

        assert is_chain(callout)
        assert is_baseline(callout) is False
        assert is_ordinate(callout) is False
        assert a is not None and b is not None
        assert a != b
        assert a != origin
        assert b != feature
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        assert span.role == ROLE_SPAN
        arrows = world_arrows(callout)
        assert len(arrows) == 2
        assert {arrow.role for arrow in arrows} == {ROLE_SPAN}
        assert world_extensions(callout)

    def test_the_letters_are_the_incremental_value(self):
        (callout,) = callouts_from_part(_plate_with_chain())
        assert world_label(callout).text == '40.000'
        assert 'CHAIN' not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import chain_ends_mm

        (callout,) = callouts_from_part(_plate_with_chain())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = chain_ends_mm(callout)[0]
        converted = world_strokes(callout)[0]
        raw_pt = _project(np.array(raw), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedBasic:
    """Theoretically exact box projects on-screen. Not full D7."""

    def test_the_box_edges_stay_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_basic())
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_basic_box(callout)
        assert is_basic(callout)
        assert is_chain(callout) is False
        assert len(edges) == 4
        for stroke in edges:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert a != b
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600
            assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        assert {s.role for s in edges} == {ROLE_BASIC_BOX}
        assert world_label(callout).text == '5.000'

    def test_a_plain_linear_has_no_box(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_basic(callout) is False
        assert world_basic_box(callout) == ()

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import basic_box_from_callout

        (callout,) = callouts_from_part(_plate_with_basic())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = basic_box_from_callout(callout)[0]
        converted = world_basic_box(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedOrigin:
    """Dimension-origin circle projects on-screen. Not full D7."""

    def test_the_circle_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_origin())
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_origin_circle(callout)
        assert is_origin(callout)
        assert is_chain(callout) is False
        assert is_basic(callout) is False
        assert len(edges) >= 3
        pixels = []
        for stroke in edges:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600
            assert 0 <= b[0] < 800 and 0 <= b[1] < 600
            pixels.extend((a, b))
        # A 3 mm circle at ARC_STEP_DEG can put a chord on one
        # pixel; the ring as a whole still has extent.
        assert len(set(pixels)) > 1
        assert {s.role for s in edges} == {ROLE_ORIGIN}
        assert world_label(callout).text == '40.000'
        arrows = world_arrows(callout)
        assert len(arrows) == 1
        assert arrows[0].role == ROLE_SPAN

    def test_a_plain_linear_has_no_origin_circle(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_origin(callout) is False
        assert world_origin_circle(callout) == ()

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            origin_circle_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_origin())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = origin_circle_from_callout(callout)[0]
        converted = world_origin_circle(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedReference:
    """Informational parentheses project on-screen. Not full D7."""

    def test_the_parens_stay_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_reference())
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_reference_parens(callout)
        assert is_reference(callout)
        assert is_basic(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert len(edges) >= 6
        pixels = []
        for stroke in edges:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600
            assert 0 <= b[0] < 800 and 0 <= b[1] < 600
            pixels.extend((a, b))
        assert len(set(pixels)) > 1
        assert {s.role for s in edges} == {ROLE_REFERENCE}
        assert world_label(callout).text == '(5.000)'

    def test_a_plain_linear_has_no_parens(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_reference(callout) is False
        assert world_reference_parens(callout) == ()

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            reference_parens_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_reference())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = reference_parens_from_callout(callout)[0]
        converted = world_reference_parens(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedLimit:
    """High-low limit divider projects on-screen. Not full D7."""

    def test_the_divider_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_limit())
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_limit_stack(callout)
        assert is_limit(callout)
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert len(edges) == 1
        a = _project(np.array(edges[0].start), mvp, 800, 600)
        b = _project(np.array(edges[0].end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        assert {s.role for s in edges} == {ROLE_LIMIT}
        assert world_label(callout).text == '5.100-4.900'

    def test_a_plain_linear_has_no_divider(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_limit(callout) is False
        assert world_limit_stack(callout) == ()

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            limit_stack_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_limit())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = limit_stack_from_callout(callout)[0]
        converted = world_limit_stack(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedNotToScale:
    """Not-to-scale underline projects on-screen. Not full D7."""

    def test_the_underline_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_not_to_scale())
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_not_to_scale_underline(callout)
        assert is_not_to_scale(callout)
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert len(edges) == 1
        a = _project(np.array(edges[0].start), mvp, 800, 600)
        b = _project(np.array(edges[0].end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        assert {s.role for s in edges} == {ROLE_NOT_TO_SCALE}
        assert world_label(callout).text == '5.000'

    def test_a_plain_linear_has_no_underline(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_not_to_scale(callout) is False
        assert world_not_to_scale_underline(callout) == ()

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            not_to_scale_underline_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_not_to_scale())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = not_to_scale_underline_from_callout(callout)[0]
        converted = world_not_to_scale_underline(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedSingleLimit:
    """MAX/MIN suffix letters project on-screen. Not full D7."""

    def test_the_maximum_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_maximum())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_maximum(callout)
        assert is_minimum(callout) is False
        assert is_single_limit(callout)
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert world_label(callout).text == '5.000 MAX'
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        edges = world_offset_span(callout)
        assert edges
        a = _project(np.array(edges[0].start), mvp, 800, 600)
        b = _project(np.array(edges[0].end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_the_minimum_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_minimum())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_minimum(callout)
        assert is_maximum(callout) is False
        assert is_single_limit(callout)
        assert world_label(callout).text == '5.000 MIN'
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_single_limit(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_single_limit(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert not world_label(callout).text.endswith(' MAX')
        assert not world_label(callout).text.endswith(' MIN')

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            offset_span_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_maximum())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = offset_span_from_callout(callout)[0]
        converted = world_offset_span(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


def _plate_with_places() -> Part:
    part = Part(name='overlay_nx', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        places=4)
    return part


class TestAProjectedRepetitive:
    """nX prefix letters project on-screen. Not full D7."""

    def test_the_places_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_places())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_repetitive(callout)
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert world_label(callout).text == '4X 5.000'
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        edges = world_offset_span(callout)
        assert edges
        a = _project(np.array(edges[0].start), mvp, 800, 600)
        b = _project(np.array(edges[0].end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_places(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_repetitive(callout) is False
        assert not world_label(callout).text.startswith('4X ')

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            offset_span_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_places())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = offset_span_from_callout(callout)[0]
        converted = world_offset_span(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


def _plate_with_statistical() -> Part:
    part = Part(name='overlay_st', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        plus_minus=0.1 * mm, statistical=True)
    return part


class TestAProjectedStatistical:
    """ST hexagon letters project on-screen. Not full D7."""

    def test_the_statistical_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_statistical())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_statistical(callout)
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert world_label(callout).text == '5.000 ±0.100 ST'
        assert world_statistical_hexagon(callout)
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        edges = world_offset_span(callout)
        assert edges
        a = _project(np.array(edges[0].start), mvp, 800, 600)
        b = _project(np.array(edges[0].end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600
        for stroke in world_statistical_hexagon(callout):
            ha = _project(np.array(stroke.start), mvp, 800, 600)
            hb = _project(np.array(stroke.end), mvp, 800, 600)
            assert ha is not None and hb is not None
            assert 0 <= ha[0] < 800 and 0 <= ha[1] < 600
            assert 0 <= hb[0] < 800 and 0 <= hb[1] < 600

    def test_a_plain_linear_has_no_statistical(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_statistical(callout) is False
        assert not world_label(callout).text.endswith(' ST')
        assert world_statistical_hexagon(callout) == ()

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            statistical_hexagon_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_statistical())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = statistical_hexagon_from_callout(callout)[0]
        converted = world_statistical_hexagon(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


def _plate_with_arc_length() -> Part:
    part = Part(name='overlay_arc', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        arc_length=True)
    return part


class TestAProjectedArcLength:
    """Arc-length mark letters project on-screen. Not full D7."""

    def test_the_arc_length_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_arc_length())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_arc_length(callout)
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert world_label(callout).text == '5.000'
        assert world_arc_length_mark(callout)
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        edges = world_offset_span(callout)
        assert edges
        a = _project(np.array(edges[0].start), mvp, 800, 600)
        b = _project(np.array(edges[0].end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600
        for stroke in world_arc_length_mark(callout):
            ha = _project(np.array(stroke.start), mvp, 800, 600)
            hb = _project(np.array(stroke.end), mvp, 800, 600)
            assert ha is not None and hb is not None
            assert 0 <= ha[0] < 800 and 0 <= ha[1] < 600
            assert 0 <= hb[0] < 800 and 0 <= hb[1] < 600

    def test_a_plain_linear_has_no_arc_length(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_arc_length(callout) is False
        assert world_arc_length_mark(callout) == ()

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            arc_length_mark_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_arc_length())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = arc_length_mark_from_callout(callout)[0]
        converted = world_arc_length_mark(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


def _plate_with_spherical() -> Part:
    part = Part(name='overlay_sph', units=UnitSystem('mm', 'degree'),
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
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    part.named_face('Clearance.wall').dimension(
        DimensionKind.DIAMETRAL, 9.0 * mm, spherical=True)
    return part


class TestAProjectedSpherical:
    """Spherical S⌀ prefix letters project on-screen. Not full D7."""

    def test_the_spherical_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_spherical())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_spherical(callout)
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'{SPHERICAL_DIAMETER_PREFIX}9.000'
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        (leader,) = world_strokes(callout)
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_diametral_has_no_spherical_prefix(self):
        (callout,) = callouts_from_part(_plate_with_hole())
        assert is_spherical(callout) is False
        assert world_label(callout).text == '⌀9.000'

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_spherical())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_controlled_radius() -> Part:
    part = Part(name='overlay_cr', units=UnitSystem('mm', 'degree'),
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
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    part.named_face('Clearance.wall').dimension(
        DimensionKind.RADIAL, 4.5 * mm, controlled_radius=True)
    return part


class TestAProjectedControlledRadius:
    """Controlled-radius CR prefix letters project on-screen. Not full D7."""

    def test_the_controlled_radius_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_controlled_radius())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_controlled_radius(callout)
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'{CONTROLLED_RADIUS_PREFIX}4.500'
        assert world_label(callout).text == 'CR4.500'
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        (leader,) = world_strokes(callout)
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_radial_has_no_controlled_radius_prefix(self):
        part = Part(name='overlay_plain_r', units=UnitSystem('mm', 'degree'),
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
        part.hole(
            plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
            center=(20.0 * mm, 20.0 * mm),
            kind='simple',
            size='M8',
            through=True,
            name='Clearance',
        )
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_controlled_radius(callout) is False
        assert world_label(callout).text == 'R4.500'

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_controlled_radius())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_square() -> Part:
    part = Part(name='overlay_square', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        square=True)
    return part


class TestAProjectedSquare:
    """Square-size □ prefix letters project on-screen. Not full D7."""

    def test_the_square_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_square())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_square(callout)
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'{SQUARE_PREFIX}5.000'
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_square_prefix(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_square(callout) is False
        assert SQUARE_PREFIX not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_square())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_depth() -> Part:
    part = Part(name='overlay_depth', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        depth=True)
    return part


class TestAProjectedDepth:
    """Depth / deep ↧ prefix letters project on-screen. Not full D7."""

    def test_the_depth_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_depth())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_depth(callout)
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'{DEPTH_PREFIX}5.000'
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_depth_prefix(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_depth(callout) is False
        assert DEPTH_PREFIX not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_depth())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_counterbore() -> Part:
    part = Part(name='overlay_cbore', units=UnitSystem('mm', 'degree'),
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
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    part.named_face('Clearance.wall').dimension(
        DimensionKind.DIAMETRAL, 14.0 * mm, counterbore=True)
    return part


class TestAProjectedCounterbore:
    """Counterbore ⌴ prefix letters project on-screen. Not full D7."""

    def test_the_counterbore_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_counterbore())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_counterbore(callout)
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == (
            f'{COUNTERBORE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        (leader,) = world_strokes(callout)
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_diametral_has_no_counterbore_prefix(self):
        (callout,) = callouts_from_part(_plate_with_hole())
        assert is_counterbore(callout) is False
        assert COUNTERBORE_PREFIX not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_counterbore())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_countersink() -> Part:
    part = Part(name='overlay_csink', units=UnitSystem('mm', 'degree'),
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
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    part.named_face('Clearance.wall').dimension(
        DimensionKind.DIAMETRAL, 16.0 * mm, countersink=True)
    return part


class TestAProjectedCountersink:
    """Countersink ⌵ prefix letters project on-screen. Not full D7."""

    def test_the_countersink_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_countersink())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_countersink(callout)
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == (
            f'{COUNTERSINK_PREFIX}{CIRCULAR_DIAMETER_PREFIX}16.000')
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        (leader,) = world_strokes(callout)
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_diametral_has_no_countersink_prefix(self):
        (callout,) = callouts_from_part(_plate_with_hole())
        assert is_countersink(callout) is False
        assert COUNTERSINK_PREFIX not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_countersink())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_spotface() -> Part:
    part = Part(name='overlay_spotface', units=UnitSystem('mm', 'degree'),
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
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    part.named_face('Clearance.wall').dimension(
        DimensionKind.DIAMETRAL, 14.0 * mm, spotface=True)
    return part


class TestAProjectedSpotface:
    """Spotface SF prefix letters project on-screen. Not full D7."""

    def test_the_spotface_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_spotface())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_spotface(callout)
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == (
            f'{SPOTFACE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        (leader,) = world_strokes(callout)
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_diametral_has_no_spotface_prefix(self):
        (callout,) = callouts_from_part(_plate_with_hole())
        assert is_spotface(callout) is False
        assert SPOTFACE_PREFIX not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_spotface())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_taper() -> Part:
    part = Part(name='overlay_taper', units=UnitSystem('mm', 'degree'),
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
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    part.named_face('Clearance.wall').dimension(
        DimensionKind.DIAMETRAL, 16.0 * mm, taper=True)
    return part


class TestAProjectedTaper:
    """Conical taper ⌲ prefix letters project on-screen. Not full D7."""

    def test_the_taper_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_taper())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_taper(callout)
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == (
            f'{TAPER_PREFIX}{CIRCULAR_DIAMETER_PREFIX}16.000')
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        (leader,) = world_strokes(callout)
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_diametral_has_no_taper_prefix(self):
        (callout,) = callouts_from_part(_plate_with_hole())
        assert is_taper(callout) is False
        assert TAPER_PREFIX not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_taper())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_slope() -> Part:
    part = Part(name='overlay_slope', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        slope=True)
    return part


class TestAProjectedSlope:
    """Slope ⌓ prefix letters project on-screen. Not full D7."""

    def test_the_slope_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_slope())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_slope(callout)
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'{SLOPE_PREFIX}5.000'
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_slope_prefix(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_slope(callout) is False
        assert SLOPE_PREFIX not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_slope())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_chamfer() -> Part:
    part = Part(name='overlay_chamfer', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
        chamfer=True)
    return part


class TestAProjectedChamfer:
    """Chamfer × 45° note letters project on-screen. Not full D7."""

    def test_the_chamfer_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_chamfer())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_chamfer(callout)
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'2.000{CHAMFER_NOTE}'
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_chamfer_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_chamfer(callout) is False
        assert CHAMFER_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_chamfer())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_thru() -> Part:
    part = Part(name='overlay_thru', units=UnitSystem('mm', 'degree'),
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
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    part.named_face('Clearance.wall').dimension(
        DimensionKind.DIAMETRAL, 8.0 * mm, thru=True)
    return part


class TestAProjectedThru:
    """Thru THRU note letters project on-screen. Not full D7."""

    def test_the_thru_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_thru())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_thru(callout)
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == (
            f'{CIRCULAR_DIAMETER_PREFIX}8.000{THRU_NOTE}')
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        (leader,) = world_strokes(callout)
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_diametral_has_no_thru_note(self):
        (callout,) = callouts_from_part(_plate_with_hole())
        assert is_thru(callout) is False
        assert THRU_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_thru())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_typical() -> Part:
    part = Part(name='overlay_typical', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        typical=True)
    return part


class TestAProjectedTypical:
    """Typical TYP note letters project on-screen. Not full D7."""

    def test_the_typical_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_typical())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_typical(callout)
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'5.000{TYPICAL_NOTE}'
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_typical_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_typical(callout) is False
        assert TYPICAL_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_typical())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_equally_spaced() -> Part:
    part = Part(name='overlay_eq_sp', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        equally_spaced=True)
    return part


class TestAProjectedEquallySpaced:
    """Equally-spaced EQ SP note letters project on-screen. Not full D7."""

    def test_the_equally_spaced_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_equally_spaced())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_equally_spaced(callout)
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'5.000{EQUALLY_SPACED_NOTE}'
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_equally_spaced_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_equally_spaced(callout) is False
        assert EQUALLY_SPACED_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_equally_spaced())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_continuous_feature() -> Part:
    part = Part(name='overlay_cf', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        continuous_feature=True)
    return part


class TestAProjectedContinuousFeature:
    """Continuous-feature CF hexagon letters project on-screen. Not full D7."""

    def test_the_continuous_feature_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_continuous_feature())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_continuous_feature(callout)
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'5.000{CONTINUOUS_FEATURE_NOTE}'
        hexagon = world_continuous_feature_hexagon(callout)
        assert hexagon
        assert len(hexagon) == 6
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600
        for stroke in hexagon:
            ha = _project(np.array(stroke.start), mvp, 800, 600)
            hb = _project(np.array(stroke.end), mvp, 800, 600)
            assert ha is not None and hb is not None
            assert 0 <= ha[0] < 800 and 0 <= ha[1] < 600
            assert 0 <= hb[0] < 800 and 0 <= hb[1] < 600

    def test_a_plain_linear_has_no_continuous_feature_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_continuous_feature(callout) is False
        assert CONTINUOUS_FEATURE_NOTE not in world_label(callout).text
        assert world_continuous_feature_hexagon(callout) == ()

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_continuous_feature())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50
        drawn = continuous_feature_hexagon_from_callout(callout)[0]
        world = world_continuous_feature_hexagon(callout)[0]
        raw_pt = _project(np.array(drawn.start), mvp, 800, 600)
        converted_pt = _project(np.array(world.start), mvp, 800, 600)
        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


def _plate_with_between() -> Part:
    part = Part(name='overlay_between', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        between=True)
    return part


class TestAProjectedBetween:
    """Between ↔ note letters project on-screen. Not full D7."""

    def test_the_between_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_between())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_between(callout)
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'5.000{BETWEEN_NOTE}'
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_between_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_between(callout) is False
        assert BETWEEN_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_between())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_between_extremities() -> Part:
    part = Part(name='overlay_between_ab', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        between=True, between_from='A', between_to='B')
    return part


class TestAProjectedBetweenExtremities:
    """Between ↔ A/B letters project on-screen. Not full D7."""

    def test_the_named_extremities_stay_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_between_extremities())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_between(callout)
        assert is_between_extremities(callout)
        assert world_label(callout).text == f'5.000{BETWEEN_NOTE} A/B'
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_bare_between_is_not_named_extremities_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_between())
        assert is_between(callout)
        assert is_between_extremities(callout) is False
        assert world_label(callout).text == f'5.000{BETWEEN_NOTE}'
        assert 'A/B' not in world_label(callout).text


def _plate_with_all_around() -> Part:
    part = Part(name='overlay_all_around', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        all_around=True)
    return part


class TestAProjectedAllAround:
    """All-around ↻ note letters project on-screen. Not full D7."""

    def test_the_all_around_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_all_around())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_all_around(callout)
        assert is_between(callout) is False
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'5.000{ALL_AROUND_NOTE}'
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_all_around_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_all_around(callout) is False
        assert ALL_AROUND_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_all_around())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_all_over() -> Part:
    part = Part(name='overlay_all_over', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        all_over=True)
    return part


class TestAProjectedAllOver:
    """All-over ◎ note letters project on-screen. Not full D7."""

    def test_the_all_over_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_all_over())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_all_over(callout)
        assert is_all_around(callout) is False
        assert is_between(callout) is False
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_through_line_diameter(callout) is False
        assert world_label(callout).text == f'5.000{ALL_OVER_NOTE}'
        assert world_arc_length_mark(callout) == ()
        assert world_statistical_hexagon(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert world_limit_stack(callout) == ()
        assert world_reference_parens(callout) == ()
        assert world_basic_box(callout) == ()
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_all_over_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_all_over(callout) is False
        assert ALL_OVER_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_all_over())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


class TestAProjectedLeaderElbow:
    """All-around leader-elbow circle projects on-screen. Not full D7."""

    def test_the_circle_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_all_around())
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_leader_elbow_circle(callout)
        assert is_all_around(callout)
        assert is_leader_elbow(callout)
        assert is_all_over(callout) is False
        assert len(edges) >= 3
        pixels = []
        for stroke in edges:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600
            assert 0 <= b[0] < 800 and 0 <= b[1] < 600
            pixels.extend((a, b))
        assert len(set(pixels)) > 1
        assert {s.role for s in edges} == {ROLE_LEADER_ELBOW}
        assert world_label(callout).text == f'5.000{ALL_AROUND_NOTE}'

    def test_a_plain_linear_has_no_elbow_circle(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_leader_elbow(callout) is False
        assert world_leader_elbow_circle(callout) == ()

    def test_an_all_over_without_all_around_has_no_elbow_circle(self):
        (callout,) = callouts_from_part(_plate_with_all_over())
        assert is_all_over(callout)
        assert is_leader_elbow(callout) is False
        assert world_leader_elbow_circle(callout) == ()

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            leader_elbow_circle_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_all_around())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = leader_elbow_circle_from_callout(callout)[0]
        converted = world_leader_elbow_circle(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


class TestAProjectedLeaderElbowDouble:
    """All-over leader-elbow double circle projects on-screen. Not full D7."""

    def test_the_double_circle_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_all_over())
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_leader_elbow_double(callout)
        assert is_all_over(callout)
        assert is_leader_elbow_double(callout)
        assert is_all_around(callout) is False
        assert is_leader_elbow(callout) is False
        assert len(edges) >= 6
        pixels = []
        for stroke in edges:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600
            assert 0 <= b[0] < 800 and 0 <= b[1] < 600
            pixels.extend((a, b))
        assert len(set(pixels)) > 1
        assert {s.role for s in edges} == {ROLE_LEADER_ELBOW_DOUBLE}
        assert world_label(callout).text == f'5.000{ALL_OVER_NOTE}'

    def test_a_plain_linear_has_no_double_circle(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_leader_elbow_double(callout) is False
        assert world_leader_elbow_double(callout) == ()

    def test_an_all_around_without_all_over_has_no_double_circle(self):
        (callout,) = callouts_from_part(_plate_with_all_around())
        assert is_all_around(callout)
        assert is_leader_elbow_double(callout) is False
        assert world_leader_elbow_double(callout) == ()

    def test_millimetres_as_metres_would_leave_the_frame(self):
        from kenforma.geometry.presentation_view import (
            leader_elbow_double_from_callout,
        )

        (callout,) = callouts_from_part(_plate_with_all_over())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = leader_elbow_double_from_callout(callout)[0]
        converted = world_leader_elbow_double(callout)[0]
        raw_pt = _project(np.array(raw.start), mvp, 800, 600)
        converted_pt = _project(np.array(converted.start), mvp, 800, 600)

        assert converted_pt is not None
        assert 0 <= converted_pt[0] < 800 and 0 <= converted_pt[1] < 600
        if raw_pt is not None:
            dx = abs(raw_pt[0] - converted_pt[0])
            dy = abs(raw_pt[1] - converted_pt[1])
            assert dx > 50 or dy > 50


def _plate_with_datum_target() -> Part:
    part = Part(name='overlay_datum_target', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').as_datum('A')
    part.named_face('Boss1.top').datum_target(1)
    return part


class TestAProjectedDatumTarget:
    """Datum-target divided circle projects on-screen. Not full D7."""

    def test_the_divided_circle_stays_on_screen(self):
        target = next(
            c for c in callouts_from_part(_plate_with_datum_target())
            if is_datum_target(c))
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_datum_target(target)
        assert is_datum_target(target)
        assert len(edges) >= 5
        pixels = []
        for stroke in edges:
            a = _project(np.array(stroke.start), mvp, 800, 600)
            b = _project(np.array(stroke.end), mvp, 800, 600)
            assert a is not None and b is not None
            assert 0 <= a[0] < 800 and 0 <= a[1] < 600
            assert 0 <= b[0] < 800 and 0 <= b[1] < 600
            pixels.extend((a, b))
        assert len(set(pixels)) > 1
        assert {s.role for s in edges} == {ROLE_DATUM_TARGET}
        assert world_label(target).text == 'A1'

    def test_a_plain_datum_has_no_divided_circle(self):
        part = Part(name='overlay_datum_only', units=UnitSystem('mm', 'degree'),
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
        part.named_face('Boss1.top').as_datum('A')
        (callout,) = callouts_from_part(part)
        assert is_datum_target(callout) is False
        assert world_datum_target(callout) == ()


def _plate_with_movable_datum_target() -> Part:
    part = Part(name='overlay_movable_datum_target',
                units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').as_datum('A')
    part.named_face('Boss1.top').datum_target(1, movable=True)
    return part


class TestAProjectedMovableDatumTarget:
    """Movable datum-target triangle projects on-screen. Not full D7."""

    def test_the_triangle_stays_on_screen(self):
        target = next(
            c for c in callouts_from_part(_plate_with_movable_datum_target())
            if is_datum_target(c))
        mvp = _build_projection(_Camera(), 800, 600)
        edges = world_datum_target(target)
        triangles = world_movable_datum_target(target)
        assert is_movable_datum_target(target)
        assert len(edges) >= 5
        assert len(triangles) == 1
        assert triangles[0].role == ROLE_MOVABLE_DATUM_TARGET
        pixels = []
        for vertex in triangles[0].vertices():
            pt = _project(np.array(vertex), mvp, 800, 600)
            assert pt is not None
            assert 0 <= pt[0] < 800 and 0 <= pt[1] < 600
            pixels.append(pt)
        assert len(set(pixels)) == 3
        side = math.dist(triangles[0].base_a, triangles[0].base_b)
        expected = DATUM_TRIANGLE_SIDE_MM / 1000.0
        assert abs(side - expected) < 1e-12
        assert world_label(target).text == 'A1'

    def test_a_fixed_target_has_no_movable_triangle(self):
        target = next(
            c for c in callouts_from_part(_plate_with_datum_target())
            if is_datum_target(c))
        assert is_movable_datum_target(target) is False
        assert world_movable_datum_target(target) == ()


def _plate_with_envelope() -> Part:
    part = Part(name='overlay_envelope', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        envelope=True)
    return part


class TestAProjectedEnvelope:
    """Envelope Ⓔ note letters project on-screen. Not full D7."""

    def test_the_envelope_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_envelope())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_envelope(callout)
        assert is_all_over(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert world_label(callout).text == f'5.000{ENVELOPE_NOTE}'
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_envelope_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_envelope(callout) is False
        assert ENVELOPE_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_envelope())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_free_state() -> Part:
    part = Part(name='overlay_free_state', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        free_state=True)
    return part


class TestAProjectedFreeState:
    """Free-state Ⓕ note letters project on-screen. Not full D7."""

    def test_the_free_state_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_free_state())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_free_state(callout)
        assert is_envelope(callout) is False
        assert is_all_over(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert world_label(callout).text == f'5.000{FREE_STATE_NOTE}'
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_free_state_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_free_state(callout) is False
        assert FREE_STATE_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_free_state())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_projected() -> Part:
    part = Part(name='overlay_projected', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        projected=True)
    return part


class TestAProjectedProjected:
    """Projected Ⓟ note letters project on-screen. Not full D7."""

    def test_the_projected_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_projected())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_projected(callout)
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert is_all_over(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert world_label(callout).text == f'5.000{PROJECTED_NOTE}'
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_projected_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_projected(callout) is False
        assert PROJECTED_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_projected())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_independency() -> Part:
    part = Part(name='overlay_independency', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        independency=True)
    return part


class TestAProjectedIndependency:
    """Independency Ⓘ note letters project on-screen. Not full D7."""

    def test_the_independency_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_independency())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_independency(callout)
        assert is_projected(callout) is False
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert is_all_over(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert world_label(callout).text == f'5.000{INDEPENDENCY_NOTE}'
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_independency_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_independency(callout) is False
        assert INDEPENDENCY_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_independency())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_tangent_plane() -> Part:
    part = Part(name='overlay_tangent_plane', units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        tangent_plane=True)
    return part


class TestAProjectedTangentPlane:
    """Tangent-plane Ⓣ note letters project on-screen. Not full D7."""

    def test_the_tangent_plane_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_tangent_plane())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_tangent_plane(callout)
        assert is_independency(callout) is False
        assert is_projected(callout) is False
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert is_all_over(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert world_label(callout).text == f'5.000{TANGENT_PLANE_NOTE}'
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_tangent_plane_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_tangent_plane(callout) is False
        assert TANGENT_PLANE_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_tangent_plane())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_unequally_disposed() -> Part:
    part = Part(name='overlay_unequally_disposed',
                units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        unequally_disposed=True)
    return part


class TestAProjectedUnequallyDisposed:
    """Unequally-disposed Ⓤ note letters project on-screen. Not full D7."""

    def test_the_unequally_disposed_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_unequally_disposed())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_unequally_disposed(callout)
        assert is_tangent_plane(callout) is False
        assert is_independency(callout) is False
        assert is_projected(callout) is False
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert is_all_over(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert world_label(callout).text == f'5.000{UNEQUALLY_DISPOSED_NOTE}'
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_unequally_disposed_note(self):
        (callout,) = callouts_from_part(_plate_with_height())
        assert is_unequally_disposed(callout) is False
        assert UNEQUALLY_DISPOSED_NOTE not in world_label(callout).text

    def test_millimetres_as_metres_would_leave_the_frame(self):
        (callout,) = callouts_from_part(_plate_with_unequally_disposed())
        mvp = _build_projection(_Camera(), 800, 600)
        raw = _project(np.array(callout.text_point), mvp, 800, 600)
        converted = _project(
            np.array(callout.as_metres().text_point), mvp, 800, 600)

        assert converted is not None
        assert 0 <= converted[0] < 800 and 0 <= converted[1] < 600
        if raw is not None:
            dx = abs(raw[0] - converted[0])
            dy = abs(raw[1] - converted[1])
            assert dx > 50 or dy > 50


def _plate_with_unequally_disposed_offset() -> Part:
    part = Part(name='overlay_unequally_disposed_offset',
                units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        unequally_disposed_offset=0.1 * mm)
    return part


class TestAProjectedUnequallyDisposedOffset:
    """Offset after Ⓤ letters on-screen. Not full D7."""

    def test_the_offset_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_unequally_disposed_offset())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_unequally_disposed(callout)
        assert callout.unequally_disposed_offset == pytest.approx(0.1)
        assert world_label(callout).text == (
            f'5.000{UNEQUALLY_DISPOSED_NOTE} 0.100')
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600


def _plate_with_translation() -> Part:
    part = Part(name='overlay_translation',
                units=UnitSystem('mm', 'degree'),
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
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        translation=True)
    return part


class TestAProjectedTranslation:
    """Translation ▶ letters on-screen. Not full D7."""

    def test_the_translation_label_stays_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_translation())
        mvp = _build_projection(_Camera(), 800, 600)
        assert is_translation(callout)
        assert is_unequally_disposed(callout) is False
        assert world_label(callout).text == f'5.000{TRANSLATION_NOTE}'
        leader = world_strokes(callout)[0]
        a = _project(np.array(leader.start), mvp, 800, 600)
        b = _project(np.array(leader.end), mvp, 800, 600)
        assert a is not None and b is not None
        assert a != b
        assert 0 <= a[0] < 800 and 0 <= a[1] < 600
        assert 0 <= b[0] < 800 and 0 <= b[1] < 600
        label_pt = _project(np.array(world_label(callout).point), mvp, 800, 600)
        assert label_pt is not None
        assert 0 <= label_pt[0] < 800 and 0 <= label_pt[1] < 600

    def test_a_plain_linear_has_no_translation_note(self):
        (callout,) = callouts_from_part(_plate_with_unequally_disposed())
        assert is_translation(callout) is False
        assert TRANSLATION_NOTE not in world_label(callout).text

    def test_metres_copy_keeps_translation_on_screen(self):
        (callout,) = callouts_from_part(_plate_with_translation())
        converted = callout.as_metres()
        assert is_translation(converted)
        assert converted.translation is True
        assert converted.value_text == f'5.000{TRANSLATION_NOTE}'


