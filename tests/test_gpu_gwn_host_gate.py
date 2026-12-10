"""
tests/test_gpu_gwn_host_gate.py
===============================
#598 drop-rescue on ``pvs_lod.host_gate``. Planner #4.

AABB-centre PVS is still the product path. Occupancy may un-skip
the incorrect-drop (hole cell unseen, wall on screen). A visible
AABB-centre still keeps — shipping keep-too-much is not rewritten.

Not DualBrep. Shipping small emit is unchanged. No STATUS / ROADMAP.
"""

from __future__ import annotations

import pytest

from kenforma.bvh import AABB, BVHBuilder, BVHGlslEmitter, set_child_order
from kenforma.gpu.lod_cut_texture import cut_skip_for_view
from kenforma.gpu.nurbs_gwn import (
    build_gwn_index,
    gwn_occupancy_for_nodes,
    gwn_occupied_cells,
    measure_host_gate_gwn,
    nurbs_annulus,
    nurbs_circle,
    union_aabb,
)
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    View,
    _origin_span,
    cell_of,
    host_gate,
    visible_cells,
)


def _annulus_nodes(r_in=2.0, r_out=3.0, z_half=0.5):
    curves = nurbs_annulus(r_in=r_in, r_out=r_out)
    scene = union_aabb([c.aabb() for c in curves])
    parts = [(0, AABB(
        min=[scene.lo[0], scene.lo[1], -z_half],
        max=[scene.hi[0], scene.hi[1], z_half],
    ))]
    return BVHBuilder().build(parts), build_gwn_index(curves), scene


def _wall_outward_camera():
    """Sit in the +X wall, look +X. Hole cell is behind the camera."""
    return View(cam_pos=(2.5, 0.0, 0.0), cam_target=(3.5, 0.0, 0.0),
                fov_deg=45.0, width=1854, height=1131)


def _two_instances_ring_and_behind():
    """Ring at the origin; a same-size box behind the camera on −X."""
    ring_nodes, index, scene = _annulus_nodes()
    r = 0.4
    parts = [
        (0, AABB(min=[scene.lo[0], scene.lo[1], -0.5],
                 max=[scene.hi[0], scene.hi[1], 0.5])),
        (1, AABB(min=[-2.4, -r, -r], max=[-1.6, r, r])),
    ]
    return BVHBuilder().build(parts), index


class TestDefaultGateIsAabbCentre:
    def test_no_occupancy_matches_the_centre_cell(self):
        nodes, _, _ = _annulus_nodes()
        view = _wall_outward_camera()
        aabb = host_gate(nodes, view, min_px=0.0)
        origin, span = _origin_span(nodes)
        for nd in nodes:
            if nd.part_idx == 0:
                centre = [(nd.bbox.min[a] + nd.bbox.max[a]) * 0.5
                          for a in range(3)]
                break
        ijk = cell_of(centre, origin, span, DEFAULT_GRID)
        vis = visible_cells(nodes, view)
        assert aabb.n_gwn == 0
        assert aabb.skipped[0] is (ijk not in vis)
        assert aabb.reasons[0] == 'pvs'
        # Occupancy that is only the unseen hole cell cannot rescue.
        same = host_gate(nodes, view, min_px=0.0, occupancy={0: [ijk]})
        assert same.skipped == aabb.skipped
        assert same.n_gwn == 0

    def test_empty_occupancy_falls_back_to_aabb(self):
        nodes, _, _ = _annulus_nodes()
        view = _wall_outward_camera()
        aabb = host_gate(nodes, view, min_px=0.0)
        empty = host_gate(nodes, view, min_px=0.0, occupancy={0: []})
        assert empty.skipped == aabb.skipped
        assert empty.n_gwn == 0


class TestGwnOccupancyKeepsTheWall:
    def test_aabb_drops_the_ring_gwn_keeps_it(self):
        """The #598 product case: hole cell unseen, wall on screen."""
        nodes, index, _ = _annulus_nodes()
        view = _wall_outward_camera()
        report = measure_host_gate_gwn(
            nodes, view, index, part_idx=0, min_px=0.0, samples=25)
        assert report.aabb_skipped is True
        assert report.aabb_reason == 'pvs'
        assert report.gwn_skipped is False
        assert report.wall_saved is True
        assert report.n_gwn == 1
        assert report.aabb_center_cell not in report.gwn_cells
        assert len(report.gwn_cells) >= 1

    def test_occupancy_cells_are_in_the_host_gate_grid(self):
        nodes, index, _ = _annulus_nodes()
        occ = gwn_occupancy_for_nodes({0: index}, nodes, grid=8, samples=25)
        origin, span = _origin_span(nodes)
        for nd in nodes:
            if nd.part_idx == 0:
                bb = nd.bbox
                break
        rebuilt = gwn_occupied_cells(
            index, origin, span, 8, samples=25,
            zs=(bb.min[2], 0.5 * (bb.min[2] + bb.max[2]), bb.max[2]))
        assert occ[0] == rebuilt
        for ijk in occ[0]:
            assert all(0 <= c < 8 for c in ijk)

    def test_a_filled_circle_still_occupies_the_centre_cell(self):
        curves = nurbs_circle(radius=1.0)
        scene = union_aabb([c.aabb() for c in curves])
        nodes = BVHBuilder().build([(0, AABB(
            min=[scene.lo[0], scene.lo[1], -0.5],
            max=[scene.hi[0], scene.hi[1], 0.5],
        ))])
        index = build_gwn_index(curves)
        occ = gwn_occupancy_for_nodes({0: index}, nodes, grid=8, samples=17)
        origin, span = _origin_span(nodes)
        for nd in nodes:
            if nd.part_idx == 0:
                centre = [(nd.bbox.min[a] + nd.bbox.max[a]) * 0.5
                          for a in range(3)]
                break
        assert cell_of(centre, origin, span, 8) in occ[0]


class TestKeepTooMuchStaysConservative:
    """Planner #4: a visible AABB-centre still keeps.

    Occupancy must not replace the centre test. Looking out from
    the hole, shipping keeps (camera cell = AABB centre). A map
    of only unseen cells would drop under a rewrite; the rescue
    must not.
    """

    def test_unseen_gwn_cells_do_not_override_a_visible_centre(self):
        nodes, _, _ = _annulus_nodes()
        view = View(cam_pos=(0.0, 0.0, 0.0), cam_target=(1.0, 0.0, 0.0),
                    fov_deg=45.0, width=1854, height=1131)
        aabb = host_gate(nodes, view, min_px=0.0)
        assert aabb.skipped[0] is False
        vis = visible_cells(nodes, view)
        behind = next((ijk for ijk in (
            (ix, iy, iz)
            for ix in range(DEFAULT_GRID)
            for iy in range(DEFAULT_GRID)
            for iz in range(DEFAULT_GRID)
        ) if ijk not in vis), None)
        assert behind is not None
        kept = host_gate(nodes, view, min_px=0.0, occupancy={0: [behind]})
        assert kept.skipped == aabb.skipped
        assert kept.skipped[0] is False
        assert kept.n_gwn == 0


class TestOccupancyIsPerInstance:
    def test_an_unlisted_instance_still_uses_aabb_centre(self):
        nodes, index = _two_instances_ring_and_behind()
        view = _wall_outward_camera()
        aabb = host_gate(nodes, view, min_px=0.0)
        gwn = host_gate(nodes, view, min_px=0.0,
                        occupancy=gwn_occupancy_for_nodes(
                            {0: index}, nodes, samples=25))
        # Ring is the drop case.
        assert aabb.skipped[0] is True
        assert gwn.skipped[0] is False
        # The −X box has no occupancy entry: same PVS decision as AABB.
        assert gwn.skipped[1] == aabb.skipped[1]
        assert gwn.n_gwn == 1


class TestCutSkipForwardsOccupancy:
    def test_the_lod_fill_keeps_the_wall(self):
        nodes, index, _ = _annulus_nodes()
        view = _wall_outward_camera()
        # Query far from the box so #509 does not un-skip the AABB drop.
        # The camera-stable mask is still the wall-outward view.
        p_far = (100.0, 100.0, 100.0)
        occ = gwn_occupancy_for_nodes({0: index}, nodes, samples=25)
        _cut, skip, gate = cut_skip_for_view(
            nodes, view, p=p_far, min_px=0.0, occupancy=occ)
        assert gate.n_gwn == 1
        assert gate.skipped[0] is False
        assert skip[0] is False
        _cut_a, skip_a, gate_a = cut_skip_for_view(
            nodes, view, p=p_far, min_px=0.0)
        assert gate_a.n_gwn == 0
        assert gate_a.skipped[0] is True
        assert skip_a[0] is True


class TestRefusedInputs:
    def test_a_zero_grid_is_refused_on_occupancy(self):
        nodes, index, _ = _annulus_nodes()
        with pytest.raises(ValueError, match='grid'):
            gwn_occupancy_for_nodes({0: index}, nodes, grid=0)

    def test_a_zero_sample_count_is_refused(self):
        nodes, index, _ = _annulus_nodes()
        origin, span = _origin_span(nodes)
        with pytest.raises(ValueError, match='samples'):
            gwn_occupied_cells(index, origin, span, 8, samples=0)


class TestShippingEmitIsUnchanged:
    def test_the_emitted_near_path_has_no_gwn(self):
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
        assert 'gwn' not in scene
        assert 'occupancy' not in scene
        assert 'nurbs' not in scene
        assert 'lod_cut' not in scene
        assert 'pvs' not in scene
        assert 'float _bd2 = dot(_q, _q);' in scene


class TestMeasuredNotes:
    """Numbers the PR body quotes. Clocks are this box, not the card."""

    def test_the_wall_camera_is_the_record(self):
        nodes, index, _ = _annulus_nodes()
        view = _wall_outward_camera()
        report = measure_host_gate_gwn(
            nodes, view, index, part_idx=0, min_px=0.0, samples=25)
        assert report.wall_saved is True
        assert report.aabb_skipped is True
        assert report.gwn_skipped is False
        assert report.n_gwn == 1
        print(
            '\nGWN host-gate occupancy (cloud CPU, annulus r_in=2 r_out=3)\n'
            f'  camera={view.cam_pos} → {view.cam_target}\n'
            f'  AABB-centre cell={report.aabb_center_cell}  '
            f'GWN cells={len(report.gwn_cells)}  '
            f'visible={report.n_visible_cells}\n'
            f'  AABB skipped={report.aabb_skipped} ({report.aabb_reason})  '
            f'GWN skipped={report.gwn_skipped} ({report.gwn_reason or "live"})\n'
            f'  wall_saved={report.wall_saved}  n_gwn={report.n_gwn}\n'
            f'  occupancy_ms={report.occupancy_ms:.3f}  '
            f'aabb_gate_ms={report.aabb_gate_ms:.3f}  '
            f'gwn_gate_ms={report.gwn_gate_ms:.3f}'
        )
