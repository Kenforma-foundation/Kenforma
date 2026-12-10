"""
tests/test_b15_ops_occ.py
========================
B-rep for B15 body ops: volume conservation, handedness,
move/copy positions, BRepCheck, save/load, and derived updates.

Requires pythonocc-core.

Run with:
    pytest tests/test_b15_ops_occ.py -v
"""

from __future__ import annotations

import math
import pickle

import numpy as np
import pytest


pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for B15 B-rep')


from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.part import FeatureNode, Material, Part
from kenforma.part.multibody import (
    EMPTY_INTERSECT,
    ONLY_BODY,
    PLANE_MISSES,
    empty_intersect,
)
from kenforma.units import UnitSystem, degree, mm


_BOX_MM = 10.0
_BOX_MM3 = _BOX_MM ** 3


def _box(*, origin=(0.0, 0.0), size=_BOX_MM, depth=None, name='Pad'):
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )
    ox, oy = origin
    depth = size if depth is None else depth

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline([
            (ox * mm, oy * mm), ((ox + size) * mm, oy * mm),
            ((ox + size) * mm, (oy + size) * mm), (ox * mm, (oy + size) * mm),
        ])
        return sk

    part.extrude(outline, depth=depth * mm, name=name)
    return part


def _asymmetric():
    """10 × 6 × 4 mm box from the origin — not a cube, so mirror ≠ 180°."""
    part = Part(
        name='chiral',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 6 * mm), (0 * mm, 6 * mm),
        ])
        return sk

    part.extrude(outline, depth=4 * mm, name='Pad')
    return part


def _three_cubes(*, overlap=True):
    part = Part(
        name='triple',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    def _cube(ox, oy, name):
        @part.sketch(part.XY_plane, name=f'{name}_sk')
        def profile(sk):
            sk.polyline([
                (ox * mm, oy * mm), ((ox + 10) * mm, oy * mm),
                ((ox + 10) * mm, (oy + 10) * mm), (ox * mm, (oy + 10) * mm),
            ])
            return sk
        return part.extrude(profile, depth=10 * mm, name=name)

    if overlap:
        a = _cube(0.0, 0.0, 'A')
        b = _cube(5.0, 5.0, 'B')
        c = _cube(3.0, 3.0, 'C')
    else:
        a = _cube(0.0, 0.0, 'A')
        b = _cube(20.0, 0.0, 'B')
        c = _cube(40.0, 0.0, 'C')
    part.union(a, b, c, merge=False, name='Join')
    return part


def _two_cubes(*, overlap=False):
    part = Part(
        name='pair',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='a_sk')
    def a(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    left = part.extrude(a, depth=10 * mm, name='A')
    ox = 5.0 if overlap else 20.0

    @part.sketch(part.XY_plane, name='b_sk')
    def b(sk):
        sk.polyline([
            (ox * mm, 0 * mm), ((ox + 10) * mm, 0 * mm),
            ((ox + 10) * mm, 10 * mm), (ox * mm, 10 * mm),
        ])
        return sk

    right = part.extrude(b, depth=10 * mm, name='B')
    part.union(left, right, merge=False, name='Join')
    return part


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _centroid(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    p = props.CentreOfMass()
    return (p.X(), p.Y(), p.Z())


def _bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return (xmin, ymin, zmin, xmax, ymax, zmax)


def _is_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _evaluate(part):
    shape, _solids = FeatureEvaluator(part).evaluate()
    assert shape is not None
    return shape


def _inject(part, *, name, kind, params):
    return part._register_feature(FeatureNode(
        name=name, kind=kind, params=params))


class TestMoveBodyBuilds:

    def test_translate_moves_the_centroid(self):
        part = _box()
        before = _evaluate(part)
        c0 = _centroid(before)
        part.move_body('Pad', translate=(20 * mm, 0 * mm, 0 * mm), name='Shift')
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _volume(shape) == pytest.approx(_BOX_MM3, rel=1e-6)
        c1 = _centroid(shape)
        assert c1[0] == pytest.approx(c0[0] + 20.0, abs=1e-4)
        assert c1[1] == pytest.approx(c0[1], abs=1e-4)
        assert c1[2] == pytest.approx(c0[2], abs=1e-4)

    def test_copy_keeps_the_original_and_adds_volume(self):
        part = _box()
        c0 = _centroid(_evaluate(part))
        part.move_body(
            'Pad',
            translate=(20 * mm, 0 * mm, 0 * mm),
            copy=True,
            name='Copy',
        )
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _volume(shape) == pytest.approx(2.0 * _BOX_MM3, rel=1e-6)
        from kenforma.geometry.multibody import iter_solids
        solids = iter_solids(shape)
        assert len(solids) == 2
        centroids = sorted(_centroid(s)[0] for s in solids)
        assert centroids[0] == pytest.approx(c0[0], abs=1e-3)
        assert centroids[1] == pytest.approx(c0[0] + 20.0, abs=1e-3)

    def test_rotate_about_z_is_valid(self):
        part = _asymmetric()
        part.move_body(
            'Pad',
            rotate=(0 * degree, 0 * degree, 90 * degree),
            name='Turn',
        )
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _volume(shape) == pytest.approx(10.0 * 6.0 * 4.0, rel=1e-6)

    def test_two_angles_match_rx_ry_rz(self):
        """R = Rx·Ry·Rz, same as set_pose. Two non-zero angles."""
        from kenforma.assembly import _rot_x, _rot_y, _rot_z

        src = _asymmetric()
        before = _evaluate(src)
        c0 = np.array(_centroid(before))
        rx, ry, rz = math.pi / 2.0, math.pi / 4.0, 0.0
        rotation = _rot_x(rx) @ _rot_y(ry) @ _rot_z(rz)
        expected_c = rotation @ c0

        corners = np.array([
            [x, y, z]
            for x in (0.0, 10.0)
            for y in (0.0, 6.0)
            for z in (0.0, 4.0)
        ])
        spun = corners @ rotation.T
        expected_bbox = (
            spun.min(axis=0).tolist() + spun.max(axis=0).tolist()
        )

        part = _asymmetric()
        part.move_body(
            'Pad',
            rotate=(90 * degree, 45 * degree, 0 * degree),
            name='Turn',
        )
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _volume(shape) == pytest.approx(10.0 * 6.0 * 4.0, rel=1e-6)
        c1 = _centroid(shape)
        assert c1[0] == pytest.approx(expected_c[0], abs=1e-3)
        assert c1[1] == pytest.approx(expected_c[1], abs=1e-3)
        assert c1[2] == pytest.approx(expected_c[2], abs=1e-3)
        bbox = _bbox(shape)
        for got, want in zip(bbox, expected_bbox):
            assert got == pytest.approx(want, abs=1e-3)

    def test_three_angles_and_translation_match_rx_ry_rz(self):
        """KR-A S5. R = Rx·Ry·Rz, then T. All three angles plus a shift."""
        from kenforma.assembly import _rot_x, _rot_y, _rot_z

        src = _asymmetric()
        before = _evaluate(src)
        c0 = np.array(_centroid(before))
        rx, ry, rz = math.pi / 2.0, math.pi / 4.0, math.pi / 6.0
        shift_mm = np.array((15.0, 8.0, 4.0))
        rotation = _rot_x(rx) @ _rot_y(ry) @ _rot_z(rz)
        expected_c = rotation @ c0 + shift_mm

        corners = np.array([
            [x, y, z]
            for x in (0.0, 10.0)
            for y in (0.0, 6.0)
            for z in (0.0, 4.0)
        ])
        spun = corners @ rotation.T + shift_mm
        expected_bbox = (
            spun.min(axis=0).tolist() + spun.max(axis=0).tolist()
        )

        part = _asymmetric()
        part.move_body(
            'Pad',
            translate=(15 * mm, 8 * mm, 4 * mm),
            rotate=(90 * degree, 45 * degree, 30 * degree),
            name='Turn',
        )
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _volume(shape) == pytest.approx(10.0 * 6.0 * 4.0, rel=1e-6)
        c1 = _centroid(shape)
        assert c1[0] == pytest.approx(expected_c[0], abs=1e-3)
        assert c1[1] == pytest.approx(expected_c[1], abs=1e-3)
        assert c1[2] == pytest.approx(expected_c[2], abs=1e-3)
        bbox = _bbox(shape)
        for got, want in zip(bbox, expected_bbox):
            assert got == pytest.approx(want, abs=1e-3)

    def test_pickle_round_trip_still_builds(self):
        part = _box()
        part.move_body(
            'Pad',
            translate=(15 * mm, 0 * mm, 0 * mm),
            copy=True,
            name='Copy',
        )
        restored = pickle.loads(pickle.dumps(part))
        shape = _evaluate(restored)
        assert _is_valid(shape)
        assert _volume(shape) == pytest.approx(2.0 * _BOX_MM3, rel=1e-6)


class TestDeleteBodyBuilds:

    def test_deleting_a_copy_leaves_the_original(self):
        part = _box()
        part.move_body(
            'Pad',
            translate=(20 * mm, 0 * mm, 0 * mm),
            copy=True,
            name='Copy',
        )
        part.delete_body('Copy', name='Drop')
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _volume(shape) == pytest.approx(_BOX_MM3, rel=1e-6)
        c = _centroid(shape)
        assert c[0] == pytest.approx(5.0, abs=1e-3)

    def test_deleting_the_only_body_is_refused_at_evaluate(self):
        part = _box()
        _inject(part, name='Nope', kind='delete_body', params={'body': 'Pad'})
        with pytest.raises(FeatureBuildError) as exc:
            _evaluate(part)
        assert str(exc.value) == ONLY_BODY.format(body='Pad')


class TestSplitBuilds:

    def test_volumes_are_conserved(self):
        part = _box()
        before = _evaluate(part)
        v0 = _volume(before)
        part.split(
            part.offset_plane(part.YZ_plane, 5 * mm),
            name='Halves',
        )
        shape = _evaluate(part)
        assert _is_valid(shape)
        from kenforma.geometry.multibody import iter_solids
        solids = iter_solids(shape)
        assert len(solids) == 2
        v_sum = sum(_volume(s) for s in solids)
        assert v_sum == pytest.approx(v0, rel=1e-5)
        assert _volume(shape) == pytest.approx(v0, rel=1e-5)
        for solid in solids:
            assert _volume(solid) == pytest.approx(v0 / 2.0, rel=1e-4)
            assert _is_valid(solid)

    def test_split_keeps_every_other_body(self):
        """QA2 A1 / B2: three or more bodies, all returned, volume conserved."""
        part = _box()
        part.move_body(
            'Pad', translate=(20 * mm, 0 * mm, 0 * mm),
            copy=True, name='CopyA',
        )
        part.move_body(
            'Pad', translate=(40 * mm, 0 * mm, 0 * mm),
            copy=True, name='CopyB',
        )
        assert part.named_bodies() == ('Pad', 'CopyA', 'CopyB')
        v0 = _volume(_evaluate(part))
        part.split(
            part.offset_plane(part.YZ_plane, 5 * mm),
            body='Pad',
            names=('L', 'R'),
            name='Cut',
        )
        assert part.named_bodies() == ('L', 'R', 'CopyA', 'CopyB')
        shape = _evaluate(part)
        assert _is_valid(shape)
        from kenforma.geometry.multibody import iter_solids
        solids = iter_solids(shape)
        assert len(solids) == 4
        assert _volume(shape) == pytest.approx(v0, rel=1e-5)
        assert sum(_volume(s) for s in solids) == pytest.approx(v0, rel=1e-5)

    def test_a_plane_that_misses_is_refused(self):
        part = _box()
        part.split(
            part.offset_plane(part.YZ_plane, 100 * mm),
            name='Miss',
        )
        with pytest.raises(FeatureBuildError) as exc:
            _evaluate(part)
        assert str(exc.value) == PLANE_MISSES.format(
            name='Miss', body='Pad')

    def test_pickle_round_trip_still_builds(self):
        part = _box()
        part.split(
            part.offset_plane(part.YZ_plane, 5 * mm),
            names=('L', 'R'),
            name='Cut',
        )
        restored = pickle.loads(pickle.dumps(part))
        shape = _evaluate(restored)
        assert _is_valid(shape)
        assert _volume(shape) == pytest.approx(_BOX_MM3, rel=1e-5)


class TestIntersectBuilds:

    def test_keep_common_of_overlapping_cubes(self):
        part = _two_cubes(overlap=True)
        part.intersect('A', 'B', name='Keep')
        shape = _evaluate(part)
        assert _is_valid(shape)
        # 5 × 10 × 10 mm overlap.
        assert _volume(shape) == pytest.approx(500.0, abs=1e-2)

    def test_three_overlapping_bodies(self):
        part = _three_cubes(overlap=True)
        part.intersect('A', 'B', 'C', name='Keep')
        shape = _evaluate(part)
        assert _is_valid(shape)
        # Common of A[0,10]², B[5,15]², C[3,13]² × 10 mm is 5×5×10.
        assert _volume(shape) == pytest.approx(250.0, abs=1e-2)
        from kenforma.geometry.multibody import iter_solids
        assert len(iter_solids(shape)) == 1

    def test_disjoint_bodies_are_refused(self):
        part = _two_cubes(overlap=False)
        part.intersect('A', 'B', name='Nope')
        with pytest.raises(FeatureBuildError) as exc:
            _evaluate(part)
        assert str(exc.value) == empty_intersect('Nope', ['A', 'B'])
        assert EMPTY_INTERSECT


class TestDerivedBuilds:

    def test_mirror_volume_equal_and_handedness_flipped(self):
        src = _asymmetric()
        src_shape = _evaluate(src)
        v0 = _volume(src_shape)
        bbox0 = _bbox(src_shape)
        derived = Part.derived(src, mirror=src.YZ_plane, name='left')
        shape = _evaluate(derived)
        assert _is_valid(shape)
        assert _volume(shape) == pytest.approx(v0, rel=1e-6)
        bbox1 = _bbox(shape)
        # YZ mirror: x → −x; y and z stay. A 180° rotation about Y
        # would also flip z, so zmin staying put is the handedness check.
        assert bbox1[0] == pytest.approx(-bbox0[3], abs=1e-3)
        assert bbox1[3] == pytest.approx(-bbox0[0], abs=1e-3)
        assert bbox1[1] == pytest.approx(bbox0[1], abs=1e-3)
        assert bbox1[4] == pytest.approx(bbox0[4], abs=1e-3)
        assert bbox1[2] == pytest.approx(bbox0[2], abs=1e-3)
        assert bbox1[5] == pytest.approx(bbox0[5], abs=1e-3)
        c0 = _centroid(src_shape)
        c1 = _centroid(shape)
        assert c1[0] == pytest.approx(-c0[0], abs=1e-3)
        assert c1[1] == pytest.approx(c0[1], abs=1e-3)
        assert c1[2] == pytest.approx(c0[2], abs=1e-3)

    def test_offset_mirror_reflects_about_the_offset_plane(self):
        src = _asymmetric()
        src_shape = _evaluate(src)
        v0 = _volume(src_shape)
        c0 = _centroid(src_shape)
        offset_mm = 10.0
        derived = Part.derived(
            src,
            mirror=src.offset_plane(src.YZ_plane, offset_mm * mm),
            name='left',
        )
        shape = _evaluate(derived)
        assert _is_valid(shape)
        assert _volume(shape) == pytest.approx(v0, rel=1e-6)
        c1 = _centroid(shape)
        assert c1[0] == pytest.approx(2.0 * offset_mm - c0[0], abs=1e-3)
        assert c1[1] == pytest.approx(c0[1], abs=1e-3)
        assert c1[2] == pytest.approx(c0[2], abs=1e-3)

    def test_derived_updates_when_source_changes(self):
        src = _box()
        derived = Part.derived(src, mirror=src.YZ_plane, name='left')
        v1 = _volume(_evaluate(derived))
        assert v1 == pytest.approx(_BOX_MM3, rel=1e-6)

        @src.sketch(src.XY_plane, name='cut_sk')
        def cut(sk):
            sk.polyline([
                (2 * mm, 2 * mm), (8 * mm, 2 * mm),
                (8 * mm, 8 * mm), (2 * mm, 8 * mm),
            ])
            return sk

        src.cut_extrude(cut, depth=10 * mm, direction='+Z', name='Pocket')
        v_src = _volume(_evaluate(src))
        v2 = _volume(_evaluate(derived))
        assert v2 < v1 - 1.0
        assert v2 == pytest.approx(v_src, rel=1e-5)
        assert _is_valid(_evaluate(derived))

    def test_derived_hash_moves_when_source_changes(self):
        src = _box()
        derived = Part.derived(src, mirror=src.YZ_plane, name='left')
        h1 = derived.geometry_hash

        @src.sketch(src.XY_plane, name='cut_sk')
        def cut(sk):
            sk.polyline([
                (1 * mm, 1 * mm), (3 * mm, 1 * mm),
                (3 * mm, 3 * mm), (1 * mm, 3 * mm),
            ])
            return sk

        src.cut_extrude(cut, depth=4 * mm, direction='+Z', name='Pocket')
        h2 = derived.geometry_hash
        assert h1 != h2

    def test_pickle_round_trip_still_builds(self):
        src = _asymmetric()
        derived = Part.derived(src, mirror=src.YZ_plane, name='left')
        restored = pickle.loads(pickle.dumps(derived))
        shape = _evaluate(restored)
        assert _is_valid(shape)
        assert _volume(shape) == pytest.approx(10.0 * 6.0 * 4.0, rel=1e-6)
