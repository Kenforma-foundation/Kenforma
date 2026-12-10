"""
tests/test_gpu_pvs_lod.py
=========================
Host PVS + screen-size gate in front of the #509 UltraMesh cut.

A far tiny instance is skipped. A near large instance keeps the same
leaf set as the #509 desired cut. The gate is off in every shipping
emit. ``DEFAULT_COH_BUDGET`` is not retuned. STATUS item 33 is not
this file.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.bvh import (
    AABB,
    BVHBuilder,
    BVHGlslEmitter,
    TraverseProfile,
    scene_distance,
    set_child_order,
    subtree_culled,
)
from kenforma.gpu.coherence_lod import (
    DEFAULT_COH_BUDGET,
    desired_selection,
    leaf_is_near,
)
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    GateReport,
    View,
    apply_gate_to_cut,
    gated_cut_and_dead,
    gated_desired_selection,
    host_gate,
    pin_near_instances,
    projected_aabb_px,
    projected_aabb_px_batch,
    view_from_tlas,
)
from kenforma.gpu.tlas_walk import TlasWalkIndex


def _sphere_leaf(spheres):
    def leaf_sdf(idx, p):
        c, r = spheres[idx]
        return math.dist(c, p) - r
    return leaf_sdf


def _two_instances():
    """Large sphere at the origin; a millimetre-scale one far +X."""
    spheres = {
        0: ([0.0, 0.0, 0.0], 1.0),
        1: ([80.0, 0.0, 0.0], 0.001),
    }
    parts = []
    for i, (c, r) in spheres.items():
        parts.append((i, AABB(min=[c[j] - r for j in range(3)],
                              max=[c[j] + r for j in range(3)])))
    return BVHBuilder().build(parts), _sphere_leaf(spheres), spheres


def _front_camera():
    """Looks -Z at the origin. The large sphere fills the view; the
    tiny +X instance is off-axis and under the pixel gate."""
    return View(cam_pos=(0.0, 0.0, 6.0), cam_target=(0.0, 0.0, 0.0),
                fov_deg=45.0, width=1854, height=1131)


class TestTheBudgetIsUntouched:
    def test_the_509_constant_is_still_the_scale_walk(self):
        assert DEFAULT_COH_BUDGET == 19

    def test_the_pixel_floor_is_the_r1_impostor_side(self):
        assert DEFAULT_MIN_PX == 4.0

    def test_the_grid_is_coarse(self):
        assert DEFAULT_GRID == 8
        assert DEFAULT_GRID ** 3 == 512


class TestProjectedAabb:
    def test_a_closer_box_is_larger(self):
        cam_near = (0.0, 0.0, 2.0)
        cam_far = (0.0, 0.0, 8.0)
        tgt = (0.0, 0.0, 0.0)
        lo, hi = (-0.2, -0.2, -0.2), (0.2, 0.2, 0.2)
        a = projected_aabb_px(lo, hi, cam_near, tgt, 45.0, 1854, 1131)
        b = projected_aabb_px(lo, hi, cam_far, tgt, 45.0, 1854, 1131)
        assert a > b

    def test_a_box_around_the_camera_is_infinite(self):
        assert projected_aabb_px(
            (-5, -5, -5), (5, 5, 5), (0, 0, 0), (0, 0, -1),
            45.0, 1854, 1131) == float('inf')

    def test_the_batch_matches_the_scalar(self):
        view = View((0.0, 0.0, 6.0), (0.0, 0.0, 0.0), 45.0, 1854, 1131)
        boxes = [
            ((-0.2, -0.2, -0.2), (0.2, 0.2, 0.2)),
            ((80.0, -0.001, -0.001), (80.002, 0.001, 0.001)),
            ((-5, -5, -5), (5, 5, 5)),
        ]
        mins = [b[0] for b in boxes]
        maxs = [b[1] for b in boxes]
        batched = projected_aabb_px_batch(mins, maxs, view)
        for i, (lo, hi) in enumerate(boxes):
            scalar = projected_aabb_px(
                lo, hi, view.cam_pos, view.cam_target,
                view.fov_deg, view.width, view.height)
            if math.isinf(scalar):
                assert math.isinf(float(batched[i]))
            else:
                assert float(batched[i]) == pytest.approx(scalar, rel=1e-9)


class TestFarTinyIsSkipped:
    def test_the_tiny_instance_is_gated(self):
        nodes, _, _ = _two_instances()
        report = host_gate(nodes, _front_camera())
        assert isinstance(report, GateReport)
        assert report.n_instances == 2
        assert report.skipped[1] is True
        assert report.skipped[0] is False
        assert report.n_skipped == 1

    def test_the_walk_does_not_eval_the_tiny_leaf(self):
        nodes, leaf_sdf, _ = _two_instances()
        # Far miss: shipping would still walk the tiny leaf as a box.
        # The gate must refuse to push it.
        p = [200.0, 200.0, 200.0]
        report = host_gate(nodes, _front_camera())
        skip = pin_near_instances(nodes, report.skipped, p)
        ship = TraverseProfile()
        gated = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=ship)
        scene_distance(nodes, leaf_sdf, p, near_first=True,
                       profile=gated, skipped=skip)
        assert 1 not in gated.leaf_ids
        assert gated.gate_skips >= 1
        assert ship.gate_skips == 0


class TestNearLargeMatchesThe509Cut:
    def test_the_near_leaf_set_is_unchanged(self):
        """The done-when. Query sits on the large sphere. #509 and
        the gated walk must call ``leaf_sdf`` on the same ids."""
        nodes, leaf_sdf, _ = _two_instances()
        p = [0.0, 0.0, 0.0]
        assert any(nd.part_idx == 0 and leaf_is_near(nd, p) for nd in nodes)
        ship_cut = desired_selection(nodes, p)
        ship = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True,
                       profile=ship, lod_cut=ship_cut)
        report = host_gate(nodes, _front_camera())
        skip = pin_near_instances(nodes, report.skipped, p)
        cut = apply_gate_to_cut(nodes, ship_cut, skip)
        got = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True,
                       profile=got, lod_cut=cut, skipped=skip)
        assert set(ship.leaf_ids) == set(got.leaf_ids)
        assert ship.leaf_ids
        assert 0 in ship.leaf_ids
        assert 1 not in ship.leaf_ids

    def test_the_pin_unskips_a_near_leaf(self):
        nodes, _, _ = _two_instances()
        p = [0.0, 0.0, 0.0]
        forced = pin_near_instances(nodes, [True, True], p)
        for nd in nodes:
            if nd.part_idx >= 0 and leaf_is_near(nd, p):
                assert forced[nd.part_idx] is False

    def test_the_packed_index_matches_the_scalar_pin(self):
        nodes, _, _ = _two_instances()
        p = [0.0, 0.0, 0.0]
        index = TlasWalkIndex.from_nodes(nodes)
        skipped = [True, True]
        assert pin_near_instances(nodes, skipped, p) == pin_near_instances(
            nodes, skipped, p, index=index)
        report = host_gate(nodes, _front_camera())
        assert gated_desired_selection(
            nodes, p, report.skipped) == gated_desired_selection(
            nodes, p, report.skipped, index=index)
        cut, skip, dead = gated_cut_and_dead(
            nodes, p, report.skipped, index=index)
        assert list(cut) == gated_desired_selection(nodes, p, report.skipped)
        assert list(np.asarray(skip)) == pin_near_instances(
            nodes, report.skipped, p)
        assert list(dead) == subtree_culled(nodes, skip)


class TestPvsCellFromTheCamera:
    def test_a_cell_behind_the_camera_is_free(self):
        """Same-size pair: one in front, one behind. Only PVS fires."""
        r = 0.4
        spheres = {
            0: ([2.0, 0.0, 0.0], r),
            1: ([-2.0, 0.0, 0.0], r),
        }
        parts = []
        for i, (c, rad) in spheres.items():
            parts.append((i, AABB(min=[c[j] - rad for j in range(3)],
                                  max=[c[j] + rad for j in range(3)])))
        nodes = BVHBuilder().build(parts)
        view = View(cam_pos=(0.0, 0.0, 0.0), cam_target=(1.0, 0.0, 0.0),
                    fov_deg=45.0, width=1854, height=1131)
        report = host_gate(nodes, view, min_px=0.0)
        assert report.skipped[1] is True
        assert report.skipped[0] is False
        assert report.n_pvs == 1
        assert report.n_px == 0

    def test_view_from_tlas_sits_in_the_root_cell(self):
        nodes, _, _ = _two_instances()
        view = view_from_tlas(nodes)
        mid = tuple((nodes[0].bbox.min[i] + nodes[0].bbox.max[i]) * 0.5
                    for i in range(3))
        assert view.cam_pos == mid
        assert view.cam_target[0] > view.cam_pos[0]


class TestScreenSizeGate:
    def test_a_visible_tiny_box_is_skipped_on_pixels(self):
        """One cell so PVS keeps everything; only the px floor fires."""
        spheres = {
            0: ([1.5, 0.0, 0.0], 0.8),
            # Far enough that the 5 mm BVH pad still projects under
            # DEFAULT_MIN_PX. A millimetre box at 1.6 m is ~23 px.
            1: ([12.0, 0.0, 0.0], 0.0005),
        }
        parts = []
        for i, (c, r) in spheres.items():
            parts.append((i, AABB(min=[c[j] - r for j in range(3)],
                                  max=[c[j] + r for j in range(3)])))
        nodes = BVHBuilder().build(parts)
        view = View(cam_pos=(0.0, 0.0, 0.0), cam_target=(1.0, 0.0, 0.0),
                    fov_deg=45.0, width=1854, height=1131)
        report = host_gate(nodes, view, min_px=DEFAULT_MIN_PX, grid=1)
        assert report.skipped[1] is True
        assert report.reasons[1] == 'px'
        assert report.skipped[0] is False


class TestRefusedInputs:
    def test_a_negative_floor_is_refused(self):
        nodes, _, _ = _two_instances()
        with pytest.raises(ValueError, match='min_px'):
            host_gate(nodes, _front_camera(), min_px=-1.0)

    def test_a_zero_grid_is_refused(self):
        nodes, _, _ = _two_instances()
        with pytest.raises(ValueError, match='grid'):
            host_gate(nodes, _front_camera(), grid=0)

    def test_a_wrong_cut_length_is_named(self):
        nodes, _, _ = _two_instances()
        with pytest.raises(ValueError, match='lod_cut'):
            apply_gate_to_cut(nodes, [True], [False, False])


class TestShippingEmitIsUnchanged:
    """Off in the shader. A skip texture is a later slice."""

    def test_the_emitted_near_path_has_no_gate_test(self):
        parts = [(i, AABB(min=[i * 0.2, 0, 0],
                          max=[i * 0.2 + 0.1, 0.1, 0.1]))
                 for i in range(8)]
        previous = set_child_order('near')
        try:
            _, scene = BVHGlslEmitter(
                BVHBuilder().build(parts),
                ['return 1.0;'] * 8).emit()
        finally:
            set_child_order(previous)
        assert 'lod_cut' not in scene
        assert 'pvs' not in scene
        assert 'screen_lod' not in scene
        assert 'min_px' not in scene
        assert 'gate_skip' not in scene
        assert '_pvsCell' not in scene
        assert 'coherence' not in scene
        assert 'float _bd2 = dot(_q, _q);' in scene
        assert '_bvh_leaf_or_box(_cpi,' in scene
