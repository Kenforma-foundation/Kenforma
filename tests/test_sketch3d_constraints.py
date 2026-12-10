"""Tests for Sprint 15 Option B Track 1: Variational 3D Sketch Constraint Solver.

Covers:
- 3D piping-centerline / space-frame convergence (fixed, along_x/y/z, distance_3d)
- ``on_plane`` + ``perpendicular_3d`` + ``parallel_3d`` + ``equal_length_3d``
- ``coincident_3d`` convergence
- Jacobian-rank DOF, underconstrained, fully_constrained, and overconstrained detection
- Strict Pint ``TypeError`` refusals
- Fresh-subprocess zero-OCC import probe.
"""

from __future__ import annotations

import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch3d import (
    Sketch3DConstraintSolver,
    Sketch3DLine,
    Sketch3DPoint,
)
from kenforma.units import UnitSystem, mm


def _pt(x_mm: float, y_mm: float, z_mm: float, name: str) -> Sketch3DPoint:
    return Sketch3DPoint(
        (x_mm * mm, y_mm * mm, z_mm * mm),
        name=name,
        registry=ColorRegistry(),
        units=UnitSystem('mm', 'degree'),
    )


def _line(a: Sketch3DPoint, b: Sketch3DPoint, name: str) -> Sketch3DLine:
    return Sketch3DLine(a, b, name=name, registry=ColorRegistry(), units=UnitSystem('mm', 'degree'))


class TestSketch3DConstraintSolver:
    """Variational 3D Levenberg-Marquardt solver tests."""

    def test_3d_piping_centerline_converges_fully_constrained(self):
        # 3-leg orthogonal 3D pipe route: P0=(0,0,0) -> +X (50 mm) -> +Y (30 mm) -> +Z (40 mm)
        p0 = _pt(0, 0, 0, 'P0')
        p1 = _pt(42, 3, -2, 'P1')
        p2 = _pt(48, 25, 4, 'P2')
        p3 = _pt(55, 33, 31, 'P3')

        l1 = _line(p0, p1, 'L1')
        l2 = _line(p1, p2, 'L2')
        l3 = _line(p2, p3, 'L3')

        solver = Sketch3DConstraintSolver()
        solver.fixed_3d(p0)
        solver.along_x(l1)
        solver.distance_3d(l1, 50.0 * mm)
        solver.along_y(l2)
        solver.distance_3d(l2, 30.0 * mm)
        solver.along_z(l3)
        solver.distance_3d(l3, 40.0 * mm)

        res = solver.solve()
        assert res.converged is True
        assert res.status == 'fully_constrained'
        assert res.dof == 0
        assert res.redundant_equations == 0
        assert res.max_residual < 1e-9

        assert np.allclose(p1.xyz, [0.050, 0.0, 0.0], atol=1e-7)
        assert np.allclose(p2.xyz, [0.050, 0.030, 0.0], atol=1e-7)
        assert np.allclose(p3.xyz, [0.050, 0.030, 0.040], atol=1e-7)

    def test_on_plane_perpendicular_parallel_and_equal_length(self):
        # Build a 3D frame on plane z = 10 mm with L1 along X (20 mm),
        # L2 perpendicular to L1 & equal length (20 mm) on z = 10 mm,
        # and L3 parallel to L1 starting at P2 with equal length (20 mm).
        p0 = _pt(0, 0, 10, 'P0')
        p1 = _pt(18, 2, 12, 'P1')
        p2 = _pt(22, 17, 7, 'P2')
        p3 = _pt(3, 21, 13, 'P3')

        l1 = _line(p0, p1, 'L1')
        l2 = _line(p1, p2, 'L2')
        l3 = _line(p2, p3, 'L3')

        solver = Sketch3DConstraintSolver()
        solver.fixed_3d(p0)
        solver.along_x(l1)
        solver.distance_3d(l1, 20.0 * mm)
        solver.on_plane(p2, (0 * mm, 0 * mm, 10 * mm), (0.0, 0.0, 1.0))
        solver.perpendicular_3d(l1, l2)
        solver.equal_length_3d(l1, l2)
        solver.parallel_3d(l1, l3)
        solver.equal_length_3d(l1, l3)

        res = solver.solve()
        assert res.converged is True
        assert res.status == 'fully_constrained'
        assert res.dof == 0
        assert math.isclose(p2.z, 0.010, abs_tol=1e-7)
        assert math.isclose(l1.length_si, 0.020, abs_tol=1e-7)
        assert math.isclose(l2.length_si, 0.020, abs_tol=1e-7)
        assert math.isclose(l3.length_si, 0.020, abs_tol=1e-7)
        v1 = np.array(l1.direction_si())
        v2 = np.array(l2.direction_si())
        v3 = np.array(l3.direction_si())
        assert abs(np.dot(v1, v2)) < 1e-8
        assert np.linalg.norm(np.cross(v1, v3)) < 1e-8

    def test_coincident_underconstrained_and_overconstrained_status(self):
        # 1. Underconstrained: P0 fixed, P1 only has distance 10 mm -> 2 DOF left
        p0 = _pt(0, 0, 0, 'P0')
        p1 = _pt(8, 2, 1, 'P1')
        s_under = Sketch3DConstraintSolver()
        s_under.fixed_3d(p0)
        s_under.distance_3d(p0, p1, 10.0 * mm)
        r_under = s_under.solve()
        assert r_under.converged is True
        assert r_under.status == 'underconstrained'
        assert r_under.dof == 2

        # 2. Coincident 3D joins two points cleanly
        q0 = _pt(5, 6, 7, 'Q0')
        q1 = _pt(1, 2, 3, 'Q1')
        s_coinc = Sketch3DConstraintSolver()
        s_coinc.fixed_3d(q0)
        s_coinc.coincident_3d(q0, q1)
        r_coinc = s_coinc.solve()
        assert r_coinc.converged is True
        assert r_coinc.status == 'fully_constrained'
        assert np.allclose(q1.xyz, q0.xyz, atol=1e-9)

        # 3. Overconstrained: conflicting distances (10 mm vs 25 mm)
        c0 = _pt(0, 0, 0, 'C0')
        c1 = _pt(10, 0, 0, 'C1')
        s_over = Sketch3DConstraintSolver()
        s_over.fixed_3d(c0)
        s_over.distance_3d(c0, c1, 10.0 * mm)
        s_over.distance_3d(c0, c1, 25.0 * mm)
        r_over = s_over.solve()
        assert r_over.status == 'overconstrained'
        assert r_over.redundant_equations >= 1 or not r_over.converged

    def test_pint_and_validation_refusals(self):
        p0 = _pt(0, 0, 0, 'P0')
        p1 = _pt(10, 0, 0, 'P1')
        solver = Sketch3DConstraintSolver()

        with pytest.raises(TypeError):
            solver.distance_3d(p0, p1, 10.0)
        with pytest.raises(ValueError):
            solver.distance_3d(p0, p1, -5.0 * mm)
        with pytest.raises(TypeError):
            solver.fixed_3d(p0, (1.0, 2.0, 3.0))
        with pytest.raises(TypeError):
            solver.on_plane(p0, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        with pytest.raises(ValueError):
            solver.on_plane(p0, (0 * mm, 0 * mm, 0 * mm), (0.0, 0.0, 0.0))


def test_fresh_subprocess_zero_occ_import_probe():
    code = (
        'import sys\n'
        'from kenforma.sketch3d import Sketch3DConstraint, Sketch3DConstraintSolver, Sketch3DSolveResult\n'
        'occ_loaded = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.")]\n'
        'assert not occ_loaded, f"Unexpected OCC imports: {occ_loaded}"\n'
        'print("ZERO_OCC_OK")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert 'ZERO_OCC_OK' in proc.stdout
