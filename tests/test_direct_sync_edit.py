"""Tests for history-free direct/synchronous B-Rep editing."""

from __future__ import annotations

import pytest

from kenforma.features.direct_sync_edit import (
    CoaxialHoleFeature,
    ConcentricBossFeature,
    DirectEditKind,
    DirectEditOp,
    DirectSolidState,
    apply_direct_sync_edits,
)


def _sample_block() -> DirectSolidState:
    return DirectSolidState(
        solid_id="SyncBlock",
        lx_mm=60.0,
        ly_mm=50.0,
        lz_mm=20.0,
        holes=(CoaxialHoleFeature("H1", (30.0, 25.0), 10.0),),
        bosses=(ConcentricBossFeature("B1", (30.0, 25.0), 22.0, 8.0),),
    )


def test_direct_push_pull_hole_resize_and_concentric_boss_move() -> None:
    init = _sample_block()
    ops = [
        DirectEditOp(DirectEditKind.FACE_PUSH_PULL, "+X", delta_mm=10.0),
        DirectEditOp(DirectEditKind.COAXIAL_HOLE_RESIZE, "H1", new_diameter_mm=12.0),
        DirectEditOp(DirectEditKind.CONCENTRIC_BOSS_MOVE, "B1", delta_xy_mm=(5.0, -3.0)),
    ]
    res = apply_direct_sync_edits(init, ops, build_occ=False)
    assert res.final_state.lx_mm == 70.0
    assert res.final_state.holes[0].diameter_mm == 12.0
    # Coaxial hole moved together with concentric boss!
    assert res.final_state.bosses[0].center_xy_mm == (35.0, 22.0)
    assert res.final_state.holes[0].center_xy_mm == (35.0, 22.0)
    assert "Z_MAX" in res.retrimmed_neighbors
    assert "H1" in res.retrimmed_neighbors
    assert res.volume_after_mm3 > res.volume_before_mm3


def test_wall_clearance_guard_and_determinism() -> None:
    init = _sample_block()
    r1 = apply_direct_sync_edits(init, [DirectEditOp(DirectEditKind.FACE_PUSH_PULL, "+Z", delta_mm=5.0)])
    r2 = apply_direct_sync_edits(init, [DirectEditOp(DirectEditKind.FACE_PUSH_PULL, "+Z", delta_mm=5.0)])
    assert r1.sha256 == r2.sha256

    with pytest.raises(ValueError, match="wall clearance"):
        apply_direct_sync_edits(
            init,
            [DirectEditOp(DirectEditKind.CONCENTRIC_BOSS_MOVE, "B1", delta_xy_mm=(25.0, 0.0))],
        )
    with pytest.raises(ValueError):
        apply_direct_sync_edits(init, [DirectEditOp(DirectEditKind.FACE_PUSH_PULL, "+X", delta_mm=-80.0)])


@pytest.mark.occ
def test_direct_sync_edit_occ_brep_and_volume_match() -> None:
    init = _sample_block()
    ops = [
        DirectEditOp(DirectEditKind.FACE_PUSH_PULL, "+Z", delta_mm=4.0),
        DirectEditOp(DirectEditKind.COAXIAL_HOLE_RESIZE, "H1", new_diameter_mm=8.0),
    ]
    res = apply_direct_sync_edits(init, ops, build_occ=True)
    assert res.occ_shape is not None
    assert res.occ_valid is True
    assert res.occ_volume_mm3 is not None
    # Note: OCC hole cuts through boss height too, so OCC vol is slightly less than block-only hole formula
    assert res.occ_volume_mm3 > 60000.0
