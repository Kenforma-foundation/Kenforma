"""Tests for kenforma.assembly.kinematic_tolerance_chain."""

from __future__ import annotations

import math
import pytest

from kenforma.assembly.kinematic_tolerance_chain import (
    MateChainLink,
    SmallDisplacementTorsor,
    propagate_kinematic_tolerance_chain,
)


def test_lever_arm_angular_amplification_and_rss_envelope() -> None:
    # Base tilt of 0.1 deg at origin transported 100 mm along X amplifies Z error
    sdt_base = SmallDisplacementTorsor.from_degrees(w_mm=0.05, beta_deg=0.1)
    sdt_tip = SmallDisplacementTorsor(u_mm=0.02, v_mm=0.02, w_mm=0.02)
    links = [
        MateChainLink("BaseFlange", (0.0, 0.0, 0.0), sdt_base),
        MateChainLink("TipMount", (100.0, 0.0, 0.0), sdt_tip),
    ]
    res = propagate_kinematic_tolerance_chain(links, (100.0, 0.0, 0.0), max_allowed_mm=0.5)

    expected_lever_z = 100.0 * math.radians(0.1)  # ~0.17453 mm
    assert res.worst_case_xyz_mm[2] == pytest.approx(0.05 + expected_lever_z + 0.02, rel=1e-4)
    assert res.rss_magnitude_mm < res.worst_case_magnitude_mm
    assert res.within_spec is True
    assert sum(c.variance_share_pct for c in res.contributions) == pytest.approx(100.0, abs=0.05)
    assert res.contributions[0].variance_share_pct > res.contributions[1].variance_share_pct


def test_empty_chain_rejected() -> None:
    with pytest.raises(ValueError, match="at least one link"):
        propagate_kinematic_tolerance_chain([], (0.0, 0.0, 0.0))
