"""Tests for kenforma.sketch.tangent_chain_solver."""

from __future__ import annotations

import pytest

from kenforma.sketch.tangent_chain_solver import (
    solve_biarc_tangent_chain,
    solve_line_arc_line_fillet,
)


def test_line_arc_line_fillet_and_analytical_derivatives() -> None:
    res = solve_line_arc_line_fillet((0.0, 20.0), (0.0, 0.0), (20.0, 0.0), radius_mm=5.0)
    assert res.center_mm == pytest.approx((5.0, 5.0))
    assert res.tangent_start_mm == pytest.approx((0.0, 5.0))
    assert res.tangent_end_mm == pytest.approx((5.0, 0.0))
    assert res.sweep_angle_deg == pytest.approx(90.0)

    # Verify analytical derivative d_trim_dr against finite difference
    eps = 1e-4
    res_p = solve_line_arc_line_fillet((0.0, 20.0), (0.0, 0.0), (20.0, 0.0), radius_mm=5.0 + eps)
    fd_trim = (res_p.trim_dist_mm - res.trim_dist_mm) / eps
    assert res.d_trim_dr == pytest.approx(fd_trim, rel=1e-4)

    with pytest.raises(ValueError, match="Collinear"):
        solve_line_arc_line_fillet((0.0, 0.0), (10.0, 0.0), (20.0, 0.0), radius_mm=2.0)

    with pytest.raises(ValueError, match="exceeds"):
        solve_line_arc_line_fillet((0.0, 3.0), (0.0, 0.0), (3.0, 0.0), radius_mm=5.0)


def test_biarc_tangent_chain_smooth_and_degenerate_line() -> None:
    biarc = solve_biarc_tangent_chain((0.0, 0.0), (1.0, 0.0), (20.0, 10.0), (0.0, 1.0))
    assert biarc.is_degenerate_line is False
    assert biarc.arc1.start_mm == pytest.approx((0.0, 0.0))
    assert biarc.arc1.end_mm == pytest.approx(biarc.join_point_mm)
    assert biarc.arc2.start_mm == pytest.approx(biarc.join_point_mm)
    assert biarc.arc2.end_mm == pytest.approx((20.0, 10.0))
    assert biarc.total_length_mm > 22.36

    line_biarc = solve_biarc_tangent_chain((0.0, 0.0), (1.0, 0.0), (30.0, 0.0), (1.0, 0.0))
    assert line_biarc.is_degenerate_line is True
    assert line_biarc.total_length_mm == pytest.approx(30.0)
