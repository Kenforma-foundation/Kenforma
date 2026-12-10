"""Tests for Catmull-Clark SubD refinement and OCC NURBS conversion."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.features.subd_to_nurbs import (
    SubDMesh,
    catmull_clark_step,
    evaluate_limit_normals,
    evaluate_limit_points,
    make_box_subd,
    make_quad_grid_subd,
    refine_subd,
    subd_to_nurbs,
)


def test_box_catmull_clark_quad_count_and_symmetry() -> None:
    box = make_box_subd(20.0, 20.0, 20.0)
    assert len(box.faces) == 6
    lvl1 = catmull_clark_step(box)
    assert len(lvl1.faces) == 24
    assert all(len(f) == 4 for f in lvl1.faces)
    # All vertices should contract inward symmetrically toward a sphere
    radii = [math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) for v in lvl1.vertices]
    assert max(radii) < math.sqrt(3.0) * 10.0
    assert min(radii) > 5.0


def test_semi_sharp_crease_preserves_edge_sharpness() -> None:
    smooth_box = make_box_subd(20.0, 20.0, 20.0)
    creased_box = make_box_subd(
        20.0,
        20.0,
        20.0,
        creased_edges=[(4, 5), (5, 6), (6, 7), (7, 4)],
        crease_sharpness=3.0,
    )
    r_smooth = refine_subd(smooth_box, levels=2)
    r_creased = refine_subd(creased_box, levels=2)
    # Top z-extent of creased box stays closer to +10.0 than smooth box
    max_z_smooth = max(v[2] for v in r_smooth.vertices)
    max_z_creased = max(v[2] for v in r_creased.vertices)
    assert max_z_creased > max_z_smooth + 1.0
    assert len(r_creased.creases) > 0


def test_limit_points_and_normals_on_quad_grid() -> None:
    def dome_z(x: float, y: float) -> float:
        return 4.0 * math.exp(-(x * x + y * y) / 200.0)

    grid = make_quad_grid_subd(nx=3, ny=3, sx=30.0, sy=30.0, z_fn=dome_z)
    refined = refine_subd(grid, levels=1)
    lpts = evaluate_limit_points(refined)
    lnorms = evaluate_limit_normals(refined)
    assert len(lpts) == len(refined.vertices)
    assert len(lnorms) == len(refined.vertices)
    # Unit normals pointing generally +Z on the dome
    for n in lnorms:
        norm = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
        assert abs(norm - 1.0) < 1e-6
        assert n[2] > 0.5


def test_subd_to_nurbs_deterministic_digest() -> None:
    box = make_box_subd(16.0, 12.0, 10.0)
    r1 = subd_to_nurbs(box, levels=2, build_occ=False)
    r2 = subd_to_nurbs(box, levels=2, build_occ=False)
    assert r1.sha256 == r2.sha256
    assert r1.quad_count == 6 * 16
    assert r1.occ_patch_count == 0
    assert not r1.step_exported


def test_subd_validation_errors() -> None:
    with pytest.raises(ValueError):
        SubDMesh(vertices=(), faces=((0, 1, 2),))
    with pytest.raises(ValueError):
        make_box_subd(-1.0, 10.0, 10.0)
    with pytest.raises(ValueError):
        refine_subd(make_box_subd(), levels=7)


@pytest.mark.occ
def test_subd_to_occ_nurbs_and_step_export(tmp_path: Path) -> None:
    grid = make_quad_grid_subd(nx=2, ny=2, sx=20.0, sy=20.0)
    step_file = tmp_path / "subd_nurbs.step"
    res = subd_to_nurbs(grid, levels=1, build_occ=True, step_path=str(step_file))
    assert res.occ_shape is not None
    assert res.occ_patch_count == 16
    assert res.occ_valid is True
    assert res.step_exported is True
    assert step_file.exists() and step_file.stat().st_size > 500
