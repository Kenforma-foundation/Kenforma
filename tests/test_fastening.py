"""
tests/test_fastening.py
=======================
Part.snap_hook / lip_groove register features, refuse bad inputs
without changing state (including auto-names, the name map, the
geometry hash, counters and the feature list), and survive pickle
/ .kenforma load. B-rep volume is ``tests/test_fastening_occ.py``.
"""

from __future__ import annotations

import json
import pickle
import textwrap

import pytest

from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.part import Material, Part, _PUBLIC_PART_METHODS, dump_min_reader
from kenforma.part._fastening import (
    DEFAULT_LEAD_RAD,
    HOOK_TALLER_THAN_BODY,
    LIP_GROOVE_BAD_LEAD,
    LIP_GROOVE_BODIES_APART,
    LIP_GROOVE_EDGE_CONTACT,
    LIP_GROOVE_GROOVE_OUTSIDE,
    LIP_GROOVE_NEEDS_BODIES,
    LIP_GROOVE_NEEDS_GAP,
    LIP_GROOVE_NOT_PLANAR,
    LIP_GROOVE_NOT_SHARED,
    LIP_GROOVE_SAME_BODY,
    LIP_GROOVE_SELF_INTERSECTS,
    LIP_GROOVE_WRONG_FACE,
    NEGATIVE_GAP,
    NONPOSITIVE_SIZE,
    OCC_REQUIRED,
    SNAP_HOOK_NEEDS_AT,
    SNAP_HOOK_NEEDS_FRAME,
    SNAP_HOOK_NOT_PLANAR,
    SNAP_HOOK_OFF_FACE,
    polygon_overlap_area,
)
from kenforma.part.feature_names import FeatureNameError, next_auto_name
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


def _box(*, extra=None):
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    if extra is not None:
        extra(part)
    return part


def _two_bodies(*, lid_offset_mm=10.0):
    """Boss 20×20×10 and Lid of the same size. Default: they touch."""
    part = _box()

    @part.sketch(
        part.offset_plane(part.XY_plane, lid_offset_mm * mm), name='lid')
    def lid(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(lid, depth=10 * mm, name='Lid')
    return part


def _three_bodies():
    part = _two_bodies()

    @part.sketch(part.XY_plane, name='far')
    def far(sk):
        sk.polyline([
            (100 * mm, 0 * mm), (110 * mm, 0 * mm),
            (110 * mm, 10 * mm), (100 * mm, 10 * mm),
        ])
        return sk

    part.extrude(far, depth=5 * mm, name='Far')
    return part


def _wide_lid_bodies():
    """Boss 20×20×10; Lid 24×24×10 from (−2, −2) so a gap>0 groove fits."""
    part = _box()

    @part.sketch(part.offset_plane(part.XY_plane, 10 * mm), name='lid')
    def lid(sk):
        sk.polyline([
            (-2 * mm, -2 * mm), (22 * mm, -2 * mm),
            (22 * mm, 22 * mm), (-2 * mm, 22 * mm),
        ])
        return sk

    part.extrude(lid, depth=10 * mm, name='Lid')
    return part


def _adjacent_third():
    """Third body sharing Boss's x=20 wall — not the distant Far block."""
    part = _two_bodies()

    @part.sketch(part.XY_plane, name='near')
    def near(sk):
        sk.polyline([
            (20 * mm, 0 * mm), (30 * mm, 0 * mm),
            (30 * mm, 10 * mm), (20 * mm, 10 * mm),
        ])
        return sk

    part.extrude(near, depth=5 * mm, name='Near')
    return part


def _edge_contact_bodies():
    """Lid meets Boss.top only along x=20 — overlap area is zero."""
    part = _box()

    @part.sketch(part.offset_plane(part.XY_plane, 10 * mm), name='lid')
    def lid(sk):
        sk.polyline([
            (20 * mm, 0 * mm), (40 * mm, 0 * mm),
            (40 * mm, 20 * mm), (20 * mm, 20 * mm),
        ])
        return sk

    part.extrude(lid, depth=10 * mm, name='Lid')
    return part


def _corner_contact_bodies():
    """Lid meets Boss.top only at (20, 20, 10)."""
    part = _box()

    @part.sketch(part.offset_plane(part.XY_plane, 10 * mm), name='lid')
    def lid(sk):
        sk.polyline([
            (20 * mm, 20 * mm), (40 * mm, 20 * mm),
            (40 * mm, 40 * mm), (20 * mm, 40 * mm),
        ])
        return sk

    part.extrude(lid, depth=10 * mm, name='Lid')
    return part


def _l_bodies():
    """Matching L-shaped Boss and Lid that share a concave face."""
    part = Part(
        name='ell',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )
    ell = [
        (0 * mm, 0 * mm), (20 * mm, 0 * mm), (20 * mm, 8 * mm),
        (8 * mm, 8 * mm), (8 * mm, 20 * mm), (0 * mm, 20 * mm),
    ]

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline(ell)
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')

    @part.sketch(part.offset_plane(part.XY_plane, 10 * mm), name='lid')
    def lid(sk):
        sk.polyline(ell)
        return sk

    part.extrude(lid, depth=10 * mm, name='Lid')
    return part


def _tilted_pad():
    """Extrude on a plane through three points; sketch +X is world +X."""
    part = Part(
        name='wedge',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )
    plane = part.plane_through_points(
        (0 * mm, 0 * mm, 0 * mm),
        (40 * mm, 0 * mm, 0 * mm),
        (0 * mm, 40 * mm, 20 * mm),
        name='Tilt',
    )

    @part.sketch(plane, name='tilted')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (40 * mm, 0 * mm),
            (40 * mm, 40 * mm), (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(outline, depth=8 * mm, name='Wedge')
    return part


def _snapshot(part):
    """Bodies, name map, hash, counters, feature list — the refusal picture."""
    part._ensure_face_registry()
    return {
        'n_features': part.n_features,
        'names': [node.name for node in part.features],
        'kinds': [node.kind for node in part.features],
        'counters': dict(part._counters),
        'index': tuple(sorted(part._feature_index)),
        'hash': part.geometry_hash,
        'faces': tuple(sorted(f.identifier for f in part.named_faces())),
        'next_snap': next_auto_name(part, 'SnapHook'),
        'next_lip': next_auto_name(part, 'LipGroove'),
    }


class TestTheUnbuiltKindsLeaveFasteningOut:

    def test_snap_hook_and_lip_groove_are_not_unbuilt(self):
        assert 'snap_hook' not in UNBUILT_FEATURE_KINDS
        assert 'lip_groove' not in UNBUILT_FEATURE_KINDS

    def test_they_are_public_part_methods(self):
        assert {'snap_hook', 'lip_groove'} <= _PUBLIC_PART_METHODS

    def test_the_evaluator_handles_them_before_the_stub_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry import fastening
        from kenforma.geometry.format_spec import (
            SHIPPED_FEATURE_KINDS,
            step_export_source,
        )
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('snap_hook').occ_eval == 'kenforma.geometry.fastening:build_snap_hook'
        assert get_feature('lip_groove').occ_eval == 'kenforma.geometry.fastening:build_lip_groove'
        assert hasattr(fastening, 'build_snap_hook')
        assert hasattr(fastening, 'build_lip_groove')
        assert {'snap_hook', 'lip_groove'} <= SHIPPED_FEATURE_KINDS


class TestPartSnapHook:

    def test_it_registers_the_feature(self):
        part = _box()
        node = part.snap_hook(
            'Boss.top', (10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
            name='Hook',
        )
        assert node.kind == 'snap_hook'
        assert node.params['faces'] == ['Boss.top']
        assert node.params['at_si'] == pytest.approx([0.010, 0.010])
        assert node.params['width_si'] == pytest.approx(0.004)
        assert node.params['height_si'] == pytest.approx(0.008)
        assert node.params['depth_si'] == pytest.approx(0.002)
        assert node.params['lip_si'] == pytest.approx(0.0015)
        assert node.params['hook_height_si'] == pytest.approx(0.0015)
        assert part.get_feature('Hook') is node

    def test_at_uses_the_sketch_origin_not_the_centroid(self):
        part = _box()
        node = part.snap_hook(
            'Boss.top', (10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
            name='Hook',
        )
        # Sketch (10, 10) on XY, top at z=10 mm → world (10, 10, 10) mm.
        # The predicted-face centroid + plane_basis mapped this to (20, 0, 10).
        assert node.params['at_origin_si'] == pytest.approx([0.0, 0.0, 0.010])
        assert node.params['at_u_si'] == pytest.approx([1.0, 0.0, 0.0])
        assert node.params['at_v_si'] == pytest.approx([0.0, 1.0, 0.0])
        assert node.params['at_world_si'] == pytest.approx(
            [0.010, 0.010, 0.010])

    def test_auto_name_is_snaphook1(self):
        part = _box()
        node = part.snap_hook(
            'Boss.top', (10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
        )
        assert node.name == 'SnapHook1'

    def test_a_world_point_at_is_stored(self):
        part = _box()
        node = part.snap_hook(
            'Boss.top', (10 * mm, 10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
            name='Hook',
        )
        assert node.params['at_si'] == pytest.approx([0.010, 0.010, 0.010])
        assert node.params['at_world_si'] == pytest.approx(
            [0.010, 0.010, 0.010])


class TestPartLipGroove:

    def test_it_registers_the_feature(self):
        part = _two_bodies()
        node = part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree,
            name='Seal',
        )
        assert node.kind == 'lip_groove'
        assert node.params['body_a'] == 'Boss'
        assert node.params['body_b'] == 'Lid'
        assert node.params['faces'] == ['Boss.top']
        assert node.params['width_si'] == pytest.approx(0.004)
        assert node.params['height_si'] == pytest.approx(0.002)
        assert node.params['gap_si'] == pytest.approx(0.0)
        assert node.params['lead_rad'] == pytest.approx(0.0)
        assert len(node.params['loop_mm']) == 4
        assert part.get_feature('Seal') is node

    def test_auto_name_is_lipgroove1(self):
        part = _two_bodies()
        node = part.lip_groove(
            part.get_feature('Boss'), part.get_feature('Lid'),
            'Boss.top', width=4 * mm, height=2 * mm,
            gap=0 * mm, lead=0 * degree,
        )
        assert node.name == 'LipGroove1'
        assert node.params['gap_si'] == pytest.approx(0.0)

    def test_a_third_body_does_not_change_the_tree_kind(self):
        part = _three_bodies()
        node = part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        assert node.kind == 'lip_groove'
        assert part.get_feature('Far') is not None
        assert [n.name for n in part.features][-1] == 'Seal'

    def test_default_lead_is_five_degrees_and_shared_faces_overlap(self):
        part = _two_bodies()
        node = part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            name='Seal',
        )
        assert node.params['lead_rad'] == pytest.approx(DEFAULT_LEAD_RAD)
        a2 = [(p[0], p[1]) for p in node.params['loop_mm']]
        b2 = [(p[0], p[1]) for p in node.params['b_loop_mm']]
        assert polygon_overlap_area(a2, b2) > 1.0

    def test_gap_on_a_wider_lid_stays_inside_b(self):
        part = _wide_lid_bodies()
        node = part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0.2 * mm,
            lead=0 * degree, name='Seal',
        )
        assert node.params['gap_si'] == pytest.approx(0.0002)

    def test_an_adjacent_third_body_is_still_in_the_tree(self):
        part = _adjacent_third()
        node = part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        assert part.get_feature('Near') is not None
        assert node.params['body_a'] == 'Boss'
        assert node.params['body_b'] == 'Lid'

    def test_a_hook_before_lip_groove_stays_on_the_tree(self):
        part = _two_bodies()
        hook = part.snap_hook(
            'Lid.top', (10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
            name='Hook',
        )
        seal = part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        assert part.get_feature('Hook') is hook
        assert part.get_feature('Seal') is seal
        assert [n.name for n in part.features if n.kind in (
            'snap_hook', 'lip_groove')] == ['Hook', 'Seal']


class TestRefusalLeavesStateUnchanged:
    """A refused call must not register a feature or spend an auto-name."""

    def test_snap_hook_nonpositive_width(self):
        part = _box()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.snap_hook(
                'Boss.top', (10 * mm, 10 * mm),
                width=0 * mm, height=8 * mm,
                depth=2 * mm, lip=1.5 * mm,
            )
        assert str(exc.value) == NONPOSITIVE_SIZE.format(
            op='snap_hook', arg='width')
        assert _snapshot(part) == before

    def test_snap_hook_hook_taller_than_body(self):
        part = _box()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.snap_hook(
                'Boss.top', (10 * mm, 10 * mm),
                width=4 * mm, height=8 * mm,
                depth=2 * mm, lip=1.5 * mm,
                hook_height=8 * mm,
            )
        assert str(exc.value) == HOOK_TALLER_THAN_BODY
        assert _snapshot(part) == before

    def test_snap_hook_bare_float_is_refused(self):
        part = _box()
        before = _snapshot(part)
        with pytest.raises(TypeError, match='Quantity'):
            part.snap_hook(
                'Boss.top', (10 * mm, 10 * mm),
                width=4.0, height=8 * mm,
                depth=2 * mm, lip=1.5 * mm,
            )
        assert _snapshot(part) == before

    def test_snap_hook_missing_at_is_refused(self):
        part = _box()
        before = _snapshot(part)
        with pytest.raises(TypeError) as exc:
            part.snap_hook(
                'Boss.top', None,
                width=4 * mm, height=8 * mm,
                depth=2 * mm, lip=1.5 * mm,
            )
        assert str(exc.value) == SNAP_HOOK_NEEDS_AT
        assert _snapshot(part) == before

    def test_snap_hook_unknown_face(self):
        part = _box()
        before = _snapshot(part)
        with pytest.raises(KeyError):
            part.snap_hook(
                'NoSuch.top', (10 * mm, 10 * mm),
                width=4 * mm, height=8 * mm,
                depth=2 * mm, lip=1.5 * mm,
            )
        assert _snapshot(part) == before

    def test_snap_hook_off_face_is_refused(self):
        part = _box()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.snap_hook(
                'Boss.top', (30 * mm, 30 * mm),
                width=4 * mm, height=8 * mm,
                depth=2 * mm, lip=1.5 * mm,
            )
        assert str(exc.value) == SNAP_HOOK_OFF_FACE.format(face='Boss.top')
        assert _snapshot(part) == before

    def test_snap_hook_footprint_past_the_edge_is_refused(self):
        part = _box()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.snap_hook(
                'Boss.top', (19 * mm, 10 * mm),
                width=4 * mm, height=8 * mm,
                depth=2 * mm, lip=1.5 * mm,
            )
        assert str(exc.value) == SNAP_HOOK_OFF_FACE.format(face='Boss.top')
        assert _snapshot(part) == before

    def test_snap_hook_frameless_face_is_refused(self, monkeypatch):
        part = _box()
        before = _snapshot(part)

        def no_frame(*_args, **_kwargs):
            return None

        monkeypatch.setattr(
            'kenforma.geometry.face_frame.named_face_frame', no_frame)
        with pytest.raises(ValueError) as exc:
            part.snap_hook(
                'Boss.top', (10 * mm, 10 * mm),
                width=4 * mm, height=8 * mm,
                depth=2 * mm, lip=1.5 * mm,
            )
        assert str(exc.value) == SNAP_HOOK_NEEDS_FRAME.format(face='Boss.top')
        assert _snapshot(part) == before

    def test_snap_hook_non_planar_face(self):
        part = Part(
            name='ring',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XZ_plane, name='profile')
        def profile(sk):
            sk.polyline([
                (4 * mm, 0 * mm), (6 * mm, 0 * mm),
                (6 * mm, 8 * mm), (4 * mm, 8 * mm),
            ])
            return sk

        part.revolve(profile, angle=360 * degree, name='Tube')
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.snap_hook(
                'Tube.lateral', (0 * mm, 0 * mm),
                width=4 * mm, height=8 * mm,
                depth=2 * mm, lip=1.5 * mm,
                name='Nope',
            )
        assert str(exc.value) == SNAP_HOOK_NOT_PLANAR.format(
            name='Nope', face='Tube.lateral')
        assert _snapshot(part) == before

    def test_lip_groove_same_body(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Boss', 'Boss', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=0 * mm,
            )
        assert str(exc.value) == LIP_GROOVE_SAME_BODY.format(body='Boss')
        assert _snapshot(part) == before

    def test_lip_groove_unknown_body(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(FeatureNameError, match='NoSuch'):
            part.lip_groove(
                'NoSuch', 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=0 * mm,
            )
        assert _snapshot(part) == before

    def test_lip_groove_missing_body(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(TypeError) as exc:
            part.lip_groove(
                None, 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=0 * mm,
            )
        assert str(exc.value) == LIP_GROOVE_NEEDS_BODIES
        assert _snapshot(part) == before

    def test_lip_groove_missing_gap_is_refused(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(TypeError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm,
            )
        assert str(exc.value) == LIP_GROOVE_NEEDS_GAP
        assert _snapshot(part) == before

    def test_lip_groove_bare_gap_is_refused(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(TypeError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=0.0,
            )
        assert str(exc.value) == LIP_GROOVE_NEEDS_GAP
        assert _snapshot(part) == before

    def test_lip_groove_negative_gap(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=-0.1 * mm,
            )
        assert str(exc.value) == NEGATIVE_GAP
        assert _snapshot(part) == before

    def test_lip_groove_bodies_that_do_not_touch(self):
        part = _two_bodies(lid_offset_mm=12.0)
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=0.2 * mm,
            )
        assert str(exc.value) == LIP_GROOVE_BODIES_APART.format(
            a='Boss', b='Lid')
        assert _snapshot(part) == before

    def test_lip_groove_wrong_face(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Lid.top',
                width=4 * mm, height=2 * mm, gap=0.2 * mm,
            )
        assert str(exc.value) == LIP_GROOVE_WRONG_FACE.format(
            face='Lid.top', body='Boss')
        assert _snapshot(part) == before

    def test_lip_groove_unshared_face(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Boss.bottom',
                width=4 * mm, height=2 * mm, gap=0.2 * mm,
            )
        assert str(exc.value) == LIP_GROOVE_NOT_SHARED.format(
            face='Boss.bottom', a='Boss', b='Lid')
        assert _snapshot(part) == before

    def test_lip_groove_non_planar_face(self):
        part = Part(
            name='ring',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XZ_plane, name='profile')
        def profile(sk):
            sk.polyline([
                (4 * mm, 0 * mm), (6 * mm, 0 * mm),
                (6 * mm, 8 * mm), (4 * mm, 8 * mm),
            ])
            return sk

        part.revolve(profile, angle=360 * degree, name='Tube')

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (10 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 10 * mm), (10 * mm, 10 * mm),
            ])
            return sk

        part.extrude(pad, depth=4 * mm, name='Pad')
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Tube', 'Pad', 'Tube.lateral',
                width=2 * mm, height=1 * mm, gap=0 * mm, name='Nope',
            )
        assert str(exc.value) == LIP_GROOVE_NOT_PLANAR.format(
            name='Nope', face='Tube.lateral')
        assert _snapshot(part) == before

    def test_lip_groove_edge_only_contact_is_refused(self):
        part = _edge_contact_bodies()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=0 * mm,
            )
        assert str(exc.value) == LIP_GROOVE_EDGE_CONTACT.format(
            face='Boss.top', other='Lid.bottom')
        assert _snapshot(part) == before

    def test_lip_groove_corner_only_contact_is_refused(self):
        part = _corner_contact_bodies()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=0 * mm,
            )
        assert str(exc.value) == LIP_GROOVE_EDGE_CONTACT.format(
            face='Boss.top', other='Lid.bottom')
        assert _snapshot(part) == before

    def test_lip_groove_groove_outside_b_is_refused(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=0.2 * mm,
            )
        assert str(exc.value) == LIP_GROOVE_GROOVE_OUTSIDE.format(body='Lid')
        assert _snapshot(part) == before

    def test_lip_groove_self_intersecting_width_is_refused(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Boss.top',
                width=12 * mm, height=2 * mm, gap=0 * mm,
                lead=0 * degree,
            )
        assert str(exc.value) == LIP_GROOVE_SELF_INTERSECTS
        assert _snapshot(part) == before

    def test_lip_groove_self_intersecting_lead_is_refused(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=0 * mm,
                lead=80 * degree,
            )
        assert str(exc.value) == LIP_GROOVE_SELF_INTERSECTS
        assert _snapshot(part) == before

    def test_lip_groove_negative_lead_is_refused(self):
        part = _two_bodies()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.lip_groove(
                'Boss', 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=0 * mm,
                lead=-5 * degree,
            )
        assert str(exc.value) == LIP_GROOVE_BAD_LEAD
        assert _snapshot(part) == before

    def test_snap_hook_side_face_is_refused(self):
        part = _box()
        before = _snapshot(part)
        with pytest.raises(ValueError) as exc:
            part.snap_hook(
                'Boss.side_0', (10 * mm, 5 * mm),
                width=4 * mm, height=8 * mm,
                depth=2 * mm, lip=1.5 * mm,
            )
        assert str(exc.value) == SNAP_HOOK_NEEDS_FRAME.format(
            face='Boss.side_0')
        assert _snapshot(part) == before


class TestTiltedSketchPinsOrientation:

    def test_at_u_follows_the_tilted_sketch_x(self):
        part = _tilted_pad()
        node = part.snap_hook(
            'Wedge.top', (10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
            name='Hook',
        )
        assert node.params['at_u_si'] == pytest.approx((1.0, 0.0, 0.0))
        assert node.params['at_v_si'][0] == pytest.approx(0.0, abs=1e-9)
        assert node.params['at_v_si'][1] > 0.0
        assert node.params['at_v_si'][2] > 0.0


class TestNonConvexOverlap:

    def test_identical_l_faces_overlap_by_the_l_area(self):
        ell = [(0.0, 0.0), (20.0, 0.0), (20.0, 8.0),
               (8.0, 8.0), (8.0, 20.0), (0.0, 20.0)]
        assert polygon_overlap_area(ell, ell) == pytest.approx(256.0)

    def test_l_shaped_shared_face_registers(self):
        part = _l_bodies()
        node = part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=2 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        assert node.kind == 'lip_groove'
        a2 = [(p[0], p[1]) for p in node.params['loop_mm']]
        b2 = [(p[0], p[1]) for p in node.params['b_loop_mm']]
        assert polygon_overlap_area(a2, b2) > 200.0


class TestDumpMinReader:

    def test_to_dict_json_dump_writes_min_reader_and_params(self):
        part = _two_bodies()
        part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        dumped = json.loads(json.dumps(part.to_dict()))
        assert dumped['min_reader'] == 2
        seal = next(row for row in dumped['features'] if row['name'] == 'Seal')
        assert seal['kind'] == 'lip_groove'
        assert seal['params']['body_a'] == 'Boss'
        assert seal['params']['body_b'] == 'Lid'
        assert '0.0' in seal['params']['gap_si']

    def test_fastening_writes_min_reader_2(self):
        part = _box()
        part.snap_hook(
            'Boss.top', (10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
            name='Hook',
        )
        dumped = part.to_dict()
        assert dump_min_reader(part) == 2
        assert dumped['min_reader'] == 2

        seal = _two_bodies()
        seal.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        assert dump_min_reader(seal) == 2
        assert seal.to_dict()['min_reader'] == 2

    def test_plain_part_omits_min_reader(self):
        part = _box()
        dumped = part.to_dict()
        assert dump_min_reader(part) is None
        assert 'min_reader' not in dumped

    def test_datums_without_fastening_write_min_reader_1(self):
        part = _box()
        part.reference_axis(
            points=((0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)),
            name='A',
        )
        dumped = part.to_dict()
        assert dump_min_reader(part) == 1
        assert dumped['min_reader'] == 1


class TestUndoAndRoundTrip:

    def test_undo_removes_the_features(self):
        hook_part = _box()
        hook_part.snap_hook(
            'Boss.top', (10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
            name='Hook',
        )
        assert hook_part.get_feature('Hook') is not None
        assert hook_part.undo()
        assert hook_part.get_feature('Hook') is None

        seal_part = _two_bodies()
        seal_part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        assert seal_part.get_feature('Seal') is not None
        assert seal_part.undo()
        assert seal_part.get_feature('Seal') is None

    def test_pickle_round_trip_keeps_params(self):
        part = _box()
        part.snap_hook(
            'Boss.top', (10 * mm, 10 * mm),
            width=4 * mm, height=8 * mm,
            depth=2 * mm, lip=1.5 * mm,
            hook_height=1.2 * mm,
            name='Hook',
        )
        restored = pickle.loads(pickle.dumps(part))
        hook = restored.get_feature('Hook')
        assert hook.kind == 'snap_hook'
        assert hook.params['faces'] == ['Boss.top']
        assert hook.params['width_si'] == pytest.approx(0.004)
        assert hook.params['hook_height_si'] == pytest.approx(0.0012)
        assert hook.params['at_world_si'] == pytest.approx(
            [0.010, 0.010, 0.010])

        seal_part = _two_bodies()
        seal_part.lip_groove(
            'Boss', 'Lid', 'Boss.top',
            width=4 * mm, height=2 * mm, gap=0 * mm,
            lead=0 * degree, name='Seal',
        )
        restored_seal = pickle.loads(pickle.dumps(seal_part))
        seal = restored_seal.get_feature('Seal')
        assert seal.kind == 'lip_groove'
        assert seal.params['body_a'] == 'Boss'
        assert seal.params['body_b'] == 'Lid'
        assert seal.params['gap_si'] == pytest.approx(0.0)

    def test_format_save_load_round_trip(self):
        source = textwrap.dedent('''\
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, degree, mm

            part = Part(
                name='block',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(),
            )

            @part.sketch(part.XY_plane)
            def pad_profile(sk):
                sk.polyline(
                    [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 20 * mm), (0 * mm, 20 * mm)],
                    name='outline',
                )
                return sk

            part.extrude(pad_profile, depth=10 * mm, name='Boss')

            @part.sketch(part.offset_plane(part.XY_plane, 10 * mm))
            def lid_profile(sk):
                sk.polyline(
                    [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 20 * mm), (0 * mm, 20 * mm)],
                    name='lid',
                )
                return sk

            part.extrude(lid_profile, depth=10 * mm, name='Lid')
            part.snap_hook(
                'Lid.top', (10 * mm, 10 * mm),
                width=4 * mm, height=8 * mm,
                depth=2 * mm, lip=1.5 * mm,
                name='Hook',
            )
            part.lip_groove(
                'Boss', 'Lid', 'Boss.top',
                width=4 * mm, height=2 * mm, gap=0 * mm,
                lead=0 * degree,
                name='Seal',
            )
        ''')
        loaded = execute_kenforma_source(source)['part']
        hook = loaded.get_feature('Hook')
        assert hook.kind == 'snap_hook'
        assert hook.params['faces'] == ['Lid.top']
        assert hook.params['height_si'] == pytest.approx(0.008)
        assert hook.params['at_world_si'] == pytest.approx(
            [0.010, 0.010, 0.020])
        seal = loaded.get_feature('Seal')
        assert seal.kind == 'lip_groove'
        assert seal.params['body_a'] == 'Boss'
        assert seal.params['body_b'] == 'Lid'
        assert seal.params['gap_si'] == pytest.approx(0.0)


class TestPinnedRefusalSentences:

    def test_occ_required_names_the_op(self):
        assert OCC_REQUIRED.format(op='snap_hook') == (
            'pythonocc-core is required for Part.snap_hook.')
        assert OCC_REQUIRED.format(op='lip_groove') == (
            'pythonocc-core is required for Part.lip_groove.')

    def test_require_occ_raises_the_sentence(self, monkeypatch):
        from kenforma.export.step import FeatureBuildError
        from kenforma.geometry import fastening

        def boom():
            raise ImportError('blocked')

        monkeypatch.setattr(fastening, '_import_occ', boom)
        with pytest.raises(FeatureBuildError) as exc:
            fastening.require_occ('snap_hook')
        assert str(exc.value) == OCC_REQUIRED.format(op='snap_hook')
