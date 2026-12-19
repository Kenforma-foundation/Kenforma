"""Regression test: orbit/zoom on small assemblies must never emit internal BVH box impostors."""

from __future__ import annotations

import types

import pytest

from kenforma.bvh import AABB, BVHBuilder, TraverseProfile, scene_distance, set_lod_cut
from kenforma.gpu.coherence_lod import desired_selection
from kenforma.gpu.lod_cut_texture import unpack_lod_cut
from kenforma.gpu.orbit_select import (
    HostFillCache,
    cut_has_internal_impostor,
    cut_is_root_impostor,
    cut_skip_for_orbit,
    display_cut_for_orbit,
)
from kenforma.gpu.pvs_lod import View
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import KenformaGLViewport


@pytest.fixture
def restore_lod():
    prev = set_lod_cut(False)
    yield
    set_lod_cut(prev)


def _turbopump_20_part_nodes():
    """20-part turbopump-scale assembly (shaft + impellers + volutes + flanges + bolts)."""
    parts = [
        # Main shaft along X
        (0, AABB(min=[-0.22, -0.025, -0.025], max=[0.22, 0.025, 0.025])),
        # Pump volute (-X side) & turbine volute (+X side)
        (1, AABB(min=[-0.20, -0.11, -0.11], max=[-0.08, 0.11, 0.11])),
        (2, AABB(min=[0.08, -0.10, -0.10], max=[0.20, 0.10, 0.10])),
        # Centre bearing housing
        (3, AABB(min=[-0.07, -0.06, -0.06], max=[0.07, 0.06, 0.06])),
    ]
    idx = 4
    # 8 flange bolts on pump side (-X) and 8 on turbine side (+X)
    for x0 in (-0.14, 0.14):
        for k in range(8):
            import math
            ang = k * (2.0 * math.pi / 8.0)
            cy = 0.095 * math.cos(ang)
            cz = 0.095 * math.sin(ang)
            parts.append((
                idx,
                AABB(min=[x0 - 0.015, cy - 0.012, cz - 0.012],
                     max=[x0 + 0.015, cy + 0.012, cz + 0.012]),
            ))
            idx += 1
    return BVHBuilder().build(parts)


def _view_from_cam(cam: OrbitCamera, width: int = 1280, height: int = 720) -> View:
    pos = tuple(float(c) for c in cam.position())
    tgt = tuple(float(c) for c in cam.target)
    return View(pos, tgt, float(cam.fov), width, height)


def _leaf_sdf(nodes):
    leaves = {nd.part_idx: nd for nd in nodes if nd.part_idx >= 0}
    return lambda idx, p: leaves[idx].bbox.distance_to(p)


def test_turbopump_zoom_in_never_emits_internal_bvh_box_impostors() -> None:
    """Repro: zooming in on a 20-part turbopump splits desired_cut into 2+ internal nodes.

    ``cut_skip_for_orbit`` and ``display_cut_for_orbit`` must expand all internal-node
    impostors to leaves so the assembly never turns into 2 giant overlapping boxes.
    """
    nodes = _turbopump_20_part_nodes()
    bb = nodes[0].bbox
    cam = OrbitCamera()
    cam.fit(bb.min, bb.max, margin=2.2, min_distance=0.05)

    # Confirm the bug precondition: at some zoom-in factor, raw #509 desired_selection
    # selects 2+ internal BVH nodes (where cut_is_root_impostor alone was False!).
    saw_multi_internal = False
    cache = HostFillCache()
    for scale in (1.0, 0.75, 0.55, 0.40, 0.30, 0.22):
        cam.fit(bb.min, bb.max, margin=2.2 * scale, min_distance=0.05)
        cam.orbit(15.0, 6.0)
        view = _view_from_cam(cam)
        raw = desired_selection(nodes, view.cam_pos)
        internal_selected = [i for i, on in enumerate(raw) if on and nodes[i].part_idx < 0]
        if len(internal_selected) >= 2:
            saw_multi_internal = True
            assert not cut_is_root_impostor(nodes, raw)
            assert cut_has_internal_impostor(nodes, raw)

        # display_cut_for_orbit and cut_skip_for_orbit must NEVER keep any internal node
        fixed = display_cut_for_orbit(nodes, raw)
        assert fixed is not None
        assert all(nodes[i].part_idx >= 0 for i, on in enumerate(fixed) if on)

        cut, skip, _report = cut_skip_for_orbit(nodes, view, cache=cache)
        assert cut is not None
        assert all(nodes[i].part_idx >= 0 for i, on in enumerate(cut) if on)
        packed_cut, _packed_skip = unpack_lod_cut(cache.rows, len(nodes))
        assert packed_cut.count(True) == 0

        prof = TraverseProfile()
        scene_distance(
            nodes, _leaf_sdf(nodes), list(view.cam_pos),
            near_first=True, profile=prof, lod_cut=cut, skipped=skip,
        )
        assert prof.lod_stops == 0
        assert prof.visits > 2

    assert saw_multi_internal, 'Expected zoom sweep to hit multi-internal-node desired_cut'


def test_viewport_lod_cut_pack_during_zoom_has_zero_internal_impostors(restore_lod) -> None:
    """KenformaGLViewport._lod_cut_pack uploads zero internal-node cut marks across zoom steps."""
    nodes = _turbopump_20_part_nodes()
    bb = nodes[0].bbox
    cam = OrbitCamera()
    set_lod_cut(True)

    stub = types.SimpleNamespace(
        _bvh_nodes_pending=nodes,
        _camera=cam,
        framebuffer_size=lambda: (1280, 720),
    )
    for scale in (1.0, 0.55, 0.35):
        cam.fit(bb.min, bb.max, margin=2.2 * scale, min_distance=0.05)
        cam.orbit(12.0, -5.0)
        packed = KenformaGLViewport._lod_cut_pack(stub)
        assert packed is not None
        rows, cut, _skip, _stamp = packed
        assert all(nodes[i].part_idx >= 0 for i, on in enumerate(cut) if on)
        decoded_cut, _dead = unpack_lod_cut(rows, len(nodes))
        assert decoded_cut.count(True) == 0
