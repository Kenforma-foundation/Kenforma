"""Tests for multi-patch Gordon/Coons G2 NURBS surface networks."""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.features.nurbs_g2_patch_network import (
    PatchNetworkSpec,
    build_nurbs_g2_patch_network,
)


def test_g2_patch_network_continuity_and_determinism() -> None:
    spec = PatchNetworkSpec(
        n_patches_u=2,
        n_patches_v=2,
        total_width_mm=100.0,
        total_depth_mm=80.0,
        crown_height_mm=10.0,
        twist_mm=3.0,
        samples_per_patch=7,
    )
    r1 = build_nurbs_g2_patch_network(spec, build_occ=False)
    r2 = build_nurbs_g2_patch_network(spec, build_occ=False)
    assert r1.sha256 == r2.sha256
    assert r1.patch_count == 4
    assert r1.total_area_mm2 > 8000.0
    assert r1.max_g0_gap_mm < 1e-9
    assert r1.max_g1_angle_deg < 3.0
    assert r1.is_g2_compatible is True

    with pytest.raises(ValueError):
        PatchNetworkSpec(n_patches_u=0)
    with pytest.raises(ValueError):
        PatchNetworkSpec(samples_per_patch=2)


@pytest.mark.occ
def test_g2_patch_network_occ_sewn_shell_and_step(tmp_path: Path) -> None:
    spec = PatchNetworkSpec(n_patches_u=2, n_patches_v=2, samples_per_patch=6)
    step_out = tmp_path / "g2_network.step"
    res = build_nurbs_g2_patch_network(spec, build_occ=True, step_path=str(step_out))
    assert res.occ_shape is not None
    assert res.occ_valid is True
    assert res.step_exported is True
    assert step_out.exists() and step_out.stat().st_size > 500
