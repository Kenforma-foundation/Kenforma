"""Tests for pierce, equal_curve_length, G2 curvature & G3 torsion continuity relations."""

from __future__ import annotations

import json

import numpy as np
import pytest

from kenforma.sketch.continuity_relations import (
    cubic_bezier_arc_length,
    equal_curve_length_residual_and_jacobian,
    g2_curvature_continuity_residual,
    g3_torsion_continuity_residual,
    pierce_residual_and_jacobian,
)


def test_pierce_and_equal_curve_length() -> None:
    curve_3d = ((10.0, 20.0, -5.0), (10.0, 20.0, 5.0))
    hit = pierce_residual_and_jacobian((10.0, 20.0), curve_3d)
    assert hit.satisfied is True
    assert hit.max_abs_residual == pytest.approx(0.0)

    miss = pierce_residual_and_jacobian((12.0, 20.0), curve_3d)
    assert miss.satisfied is False
    assert miss.residuals[0] == pytest.approx(2.0)

    c_a = np.array([[0.0, 0.0], [10.0, 0.0], [20.0, 0.0], [30.0, 0.0]])
    c_b = np.array([[0.0, 5.0], [0.0, 15.0], [0.0, 25.0], [0.0, 35.0]])
    assert cubic_bezier_arc_length(c_a) == pytest.approx(30.0, rel=1e-4)
    eq = equal_curve_length_residual_and_jacobian(c_a, c_b)
    assert eq.satisfied is True
    assert eq.jacobian_shape == (1, 16)
    assert '"satisfied": true' in json.dumps(eq.to_dict())


def test_g2_and_g3_subdivided_bezier_exact_continuity() -> None:
    # De Casteljau midpoint subdivision of a smooth 3D cubic Bezier guarantees exact C3 -> G3!
    p = np.array([[0.0, 0.0, 0.0], [10.0, 8.0, 3.0], [22.0, 12.0, 9.0], [35.0, 4.0, 16.0]])
    q0 = 0.5 * (p[0] + p[1])
    q1 = 0.5 * (p[1] + p[2])
    q2 = 0.5 * (p[2] + p[3])
    r0 = 0.5 * (q0 + q1)
    r1 = 0.5 * (q1 + q2)
    mid = 0.5 * (r0 + r1)
    left_3d = np.array([p[0], q0, r0, mid])
    right_3d = np.array([mid, r1, q2, p[3]])

    g2 = g2_curvature_continuity_residual(left_3d[:, :2], right_3d[:, :2])
    assert g2.satisfied is True
    assert g2.max_abs_residual < 1e-6

    g3 = g3_torsion_continuity_residual(left_3d, right_3d)
    assert g3.satisfied is True
    assert g3.max_abs_residual < 1e-5
    assert g3.jacobian_shape == (4, 24)

    # Perturbing right_3d breaks G3 continuity
    broken = right_3d.copy()
    broken[2, 2] += 4.0
    g3_bad = g3_torsion_continuity_residual(left_3d, broken)
    assert g3_bad.satisfied is False
