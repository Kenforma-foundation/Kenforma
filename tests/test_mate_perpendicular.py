"""
tests/test_mate_perpendicular.py
================================
Perpendicular-face mate after the parallel-face residual (#578).

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``MateConstraint.residual`` is a function would pass
for a residual that never sees a free pose, and the whole failure mode
being repaired is a mate that exists on paper and does not move the
assembly. Each test starts the free instance *off* perpendicular so a
no-op residual leaves it where it was.

The reporting residual is the absolute value of the face-normal dot:

    ``|dot(na, nb)|``

Zero when the normals are perpendicular. Parallel and anti-parallel
are both 1.0 — they refuse to look satisfied. The solver residual is
the signed ``dot`` (same zeros, no cusp at the root); it shares the
angle bucket at 90°. Separation is free; that is what makes this not
``mate_coincident``. ``mate_parallel`` / ``mate_angle`` /
``mate_tangent`` / ``mate_coincident`` / ``mate_distance`` /
``mate_aligned`` / ``mate_concentric`` / ``mate_fixed`` stay as they
were. Not a new solver. Not a JARVIS tool.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly, PartInstance, MateType
from kenforma.assembly.solver import solve_assembly
from kenforma.units import UnitSystem, degree, inch


UNITS = UnitSystem(length=inch, angle=degree)


def _instance(name: str) -> PartInstance:
    return PartInstance(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=None,
        units=UNITS,
    )


def _rig(name: str):
    """One fixed instance and one free one. Unique ``name`` so the
    warm-start cache cannot hand a later case its solution."""
    assembly = Assembly(name, UNITS, base_path=Path('/tmp'))
    fixed = _instance('fixed')
    free = _instance('free')
    assembly._instances.append(fixed)
    assembly._instances.append(free)
    assembly.mate_fixed(fixed)
    return assembly, fixed, free


def _unsigned_angle_deg(ua: np.ndarray, ub: np.ndarray) -> float:
    cos_a = float(np.clip(np.dot(ua, ub), -1.0, 1.0))
    return math.degrees(math.acos(cos_a))


@pytest.fixture(params=['dense', 'sparse'])
def backend(request):
    return request.param


# ── Residual: parallel / anti-parallel refuse-or-nonzero; 90° is zero ────────


class TestFaceNormalsPerpendicular:

    def test_it_is_its_own_mate_type(self):
        assembly, fixed, free = _rig('own_kind')
        mate = assembly.mate_perpendicular(
            fixed.face('+Z'), free.face('+X'), name='right',
        )
        assert mate.kind == MateType.PERPENDICULAR
        assert mate.kind is not MateType.ANGLE
        assert mate.kind is not MateType.PARALLEL

    def test_parallel_faces_are_a_nonzero_residual(self):
        """+Z against +Z is parallel. ``|dot|`` is 1.0, not zero.

        A no-op residual that reported 0.0 here would let a parallel
        pair look satisfied.
        """
        assembly, fixed, free = _rig('face_residual_0')
        mate = assembly.mate_perpendicular(
            fixed.face('+Z'), free.face('+Z'), name='right',
        )
        assert mate.kind == MateType.PERPENDICULAR
        assert mate.residual() == pytest.approx(1.0, abs=1e-12)

    def test_anti_parallel_faces_are_a_nonzero_residual(self):
        """+Z against −Z is anti-parallel. ``|dot|`` is still 1.0."""
        assembly, fixed, free = _rig('face_residual_180')
        mate = assembly.mate_perpendicular(
            fixed.face('+Z'), free.face('-Z'), name='right',
        )
        assert mate.residual() == pytest.approx(1.0, abs=1e-12)

    def test_true_ninety_is_zero(self):
        assembly, fixed, free = _rig('face_residual_90')
        free.rotate_x(90.0 * degree)
        mate = assembly.mate_perpendicular(
            fixed.face('+Z'), free.face('+Z'), name='right',
        )
        assert mate.residual() == pytest.approx(0.0, abs=1e-12)

    def test_a_tilt_is_the_abs_dot(self):
        """+Z against +Z at 45° is not 90°. Residual is |cos(45°)|."""
        assembly, fixed, free = _rig('face_residual_45')
        free.rotate_x(45.0 * degree)
        mate = assembly.mate_perpendicular(
            fixed.face('+Z'), free.face('+Z'), name='right',
        )
        assert mate.residual() == pytest.approx(math.cos(math.pi / 4), abs=1e-12)

    def test_the_solver_drives_a_45_degree_start_to_ninety(self, backend):
        """The common CAD case: two face normals made perpendicular.

        Free +Z starts at 45° about X. A no-op residual leaves it
        there; the solver has to rotate it to 90°. Parallel start is
        a pole (flat Jacobian); 45° is off it.
        """
        assembly, fixed, free = _rig(f'face_solve_90_{backend}')
        free.rotate_x(45.0 * degree)
        mate = assembly.mate_perpendicular(
            fixed.face('+Z'), free.face('+Z'), name='right',
        )
        start = _unsigned_angle_deg(
            fixed.face('+Z').normal_world, free.face('+Z').normal_world)
        assert start == pytest.approx(45.0, abs=1e-9)
        assert mate.residual() > 0.1

        result = solve_assembly(assembly, backend=backend)
        assert result.converged, result.message
        assert mate.residual() == pytest.approx(0.0, abs=1e-7)
        got = _unsigned_angle_deg(
            fixed.face('+Z').normal_world, free.face('+Z').normal_world)
        assert got == pytest.approx(90.0, abs=0.1)

    def test_true_ninety_stays_satisfied(self, backend):
        """Already at 90° — the solver must not walk it off."""
        assembly, fixed, free = _rig(f'face_stay_90_{backend}')
        free.rotate_x(90.0 * degree)
        mate = assembly.mate_perpendicular(
            fixed.face('+Z'), free.face('+Z'), name='right',
        )
        assert mate.residual() == pytest.approx(0.0, abs=1e-12)

        result = solve_assembly(assembly, backend=backend)
        assert result.converged, result.message
        assert mate.residual() == pytest.approx(0.0, abs=1e-7)
        got = _unsigned_angle_deg(
            fixed.face('+Z').normal_world, free.face('+Z').normal_world)
        assert got == pytest.approx(90.0, abs=0.1)


# ── Separation stays free ────────────────────────────────────────────────────


class TestSeparationIsFree:

    def test_squaring_does_not_close_the_gap(self, backend):
        """**The property that makes it not ``COINCIDENT``.**

        The free instance starts 2 in up and tilted. Driving it to
        90° must not also pull it down.
        """
        assembly, _fixed, free = _rig(f'separation_{backend}')
        free.rotate_x(45.0 * degree)
        free.translate(0.0 * inch, 0.0 * inch, 2.0 * inch)
        assembly.mate_perpendicular(assembly.instances[0].face('+Z'),
                                    free.face('+Z'), name='right')
        z_before = float(free.transform[2, 3])
        assert z_before == pytest.approx(2.0 * 0.0254, abs=1e-12)

        result = solve_assembly(assembly, backend=backend)
        assert result.converged, result.message
        assert free.transform[2, 3] == pytest.approx(z_before, abs=1e-6)


# ── Other kinds stay as they were ────────────────────────────────────────────


class TestOtherMatesUnchanged:

    def test_coincident_still_reports_the_signed_gap(self):
        assembly, fixed, free = _rig('coincident_untouched')
        free.translate(0.0 * inch, 0.0 * inch, 2.0 * inch)
        origin = np.zeros(3)
        mate = assembly.mate_coincident(
            fixed.face('+Z', point=origin),
            free.face('+Z', point=origin),
        )
        assert mate.residual() == pytest.approx(2.0 * 0.0254, abs=1e-12)

    def test_parallel_still_reports_the_cross_norm(self):
        """#578's residual: +Z against +Z at 45° is sin(45°)."""
        assembly, fixed, free = _rig('parallel_untouched')
        free.rotate_x(45.0 * degree)
        mate = assembly.mate_parallel(
            fixed.face('+Z'), free.face('+Z'), name='flat',
        )
        assert mate.kind == MateType.PARALLEL
        assert mate.residual() == pytest.approx(math.sin(math.pi / 4), abs=1e-12)

    def test_angle_still_reports_the_cos_form(self):
        """#547's residual: +Z against +Z at 45° targeting 90° is
        ``cos(45°)``, not an abs-dot."""
        assembly, fixed, free = _rig('angle_untouched')
        free.rotate_x(45.0 * degree)
        mate = assembly.mate_angle(
            fixed.face('+Z'), free.face('+Z'),
            angle=90.0 * degree, name='right',
        )
        assert mate.kind == MateType.ANGLE
        assert mate.residual() == pytest.approx(math.cos(math.pi / 4), abs=1e-12)
