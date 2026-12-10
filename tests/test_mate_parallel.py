"""
tests/test_mate_parallel.py
==========================
Parallel-face mate after the angle-mate residual (#547).

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``MateConstraint.residual`` is a function would pass
for a residual that never sees a free pose, and the whole failure mode
being repaired is a mate that exists on paper and does not move the
assembly. Each test starts the free instance *off* parallel so a
no-op residual leaves it where it was.

The residual is the cross product of the two face normals:

    ``||na × nb||``

Zero when the normals are parallel *or* anti-parallel — the API's
definition (two plates facing each other are parallel). Separation is
free; that is what makes this not ``mate_coincident``. ``mate_angle``
/ ``mate_tangent`` / ``mate_coincident`` / ``mate_distance`` /
``mate_aligned`` / ``mate_concentric`` / ``mate_fixed`` stay as they
were. Not a new solver.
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


# ── Residual, off-parallel so a no-op fails ──────────────────────────────────


class TestFaceNormalsParallel:

    def test_a_tilt_is_a_nonzero_residual(self):
        """+Z against +Z at 45° is not parallel. Residual is sin(45°).

        A no-op residual reports 0.0 here and the solve test below
        would then pass without moving anything.
        """
        assembly, fixed, free = _rig('face_residual_45')
        free.rotate_x(45.0 * degree)
        mate = assembly.mate_parallel(
            fixed.face('+Z'), free.face('+Z'), name='flat',
        )
        assert mate.kind == MateType.PARALLEL
        assert mate.residual() == pytest.approx(math.sin(math.pi / 4), abs=1e-12)

    def test_the_residual_is_zero_when_the_normals_are_parallel(self):
        assembly, fixed, free = _rig('face_residual_0')
        mate = assembly.mate_parallel(
            fixed.face('+Z'), free.face('+Z'), name='flat',
        )
        assert mate.residual() == pytest.approx(0.0, abs=1e-12)

    def test_anti_parallel_counts_as_parallel(self):
        """Two plates facing each other are parallel in every sense
        the API means it, so ``+Z`` against ``-Z`` is satisfied."""
        assembly, fixed, free = _rig('face_residual_180')
        mate = assembly.mate_parallel(
            fixed.face('+Z'), free.face('-Z'), name='flat',
        )
        assert mate.residual() == pytest.approx(0.0, abs=1e-12)

    def test_the_solver_drives_a_45_degree_start_to_parallel(self, backend):
        """The common CAD case: two face normals made parallel.

        Free +Z starts at 45° about X. A no-op residual leaves it
        there; the solver has to rotate it to 0°.
        """
        assembly, fixed, free = _rig(f'face_solve_0_{backend}')
        free.rotate_x(45.0 * degree)
        mate = assembly.mate_parallel(
            fixed.face('+Z'), free.face('+Z'), name='flat',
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
        assert got == pytest.approx(0.0, abs=0.1)

    def test_the_solver_drives_a_tilted_anti_parallel_start_flat(self, backend):
        """``+Z`` against ``-Z``, started 30° off facing.

        A 150° rotation puts the free ``-Z`` 30° from the fixed
        ``+Z`` — closer to facing than to co-directed, so the solve
        lands anti-parallel. A 30° rotation is the other basin.
        """
        assembly, fixed, free = _rig(f'face_solve_180_{backend}')
        free.rotate_x(150.0 * degree)
        mate = assembly.mate_parallel(
            fixed.face('+Z'), free.face('-Z'), name='facing',
        )
        facing_start = _unsigned_angle_deg(
            fixed.face('+Z').normal_world, free.face('-Z').normal_world)
        assert facing_start == pytest.approx(30.0, abs=1e-9)
        assert mate.residual() > 0.1

        result = solve_assembly(assembly, backend=backend)
        assert result.converged, result.message
        assert mate.residual() == pytest.approx(0.0, abs=1e-7)
        facing = _unsigned_angle_deg(
            fixed.face('+Z').normal_world, free.face('-Z').normal_world)
        assert facing == pytest.approx(0.0, abs=0.1)


# ── Separation stays free ────────────────────────────────────────────────────


class TestSeparationIsFree:

    def test_flattening_does_not_close_the_gap(self, backend):
        """**The property that makes it not ``COINCIDENT``.**

        The free instance starts 2 in up and tilted. Flattening it
        must not also pull it down: a parallel mate that closed the
        gap would be a coincident mate wearing another name.
        """
        assembly, _fixed, free = _rig(f'separation_{backend}')
        # Rotate first, then lift, so the 2 in gap is along world +Z
        # rather than being spun with the tilt.
        free.rotate_x(45.0 * degree)
        free.translate(0.0 * inch, 0.0 * inch, 2.0 * inch)
        assembly.mate_parallel(assembly.instances[0].face('+Z'),
                               free.face('+Z'), name='flat')
        z_before = float(free.transform[2, 3])
        assert z_before == pytest.approx(2.0 * 0.0254, abs=1e-12)

        result = solve_assembly(assembly, backend=backend)
        assert result.converged, result.message
        assert free.transform[2, 3] == pytest.approx(z_before, abs=1e-6)


# ── Other kinds stay as they were ────────────────────────────────────────────


class TestOtherMatesUnchanged:

    def test_coincident_still_reports_the_signed_gap(self):
        """A 2 in lift along +Z is still a 2 in coincident residual.

        Explicit origin points: this is the residual formula, not the
        bounding-face default ``face('+Z')`` now carries.
        """
        assembly, fixed, free = _rig('coincident_untouched')
        free.translate(0.0 * inch, 0.0 * inch, 2.0 * inch)
        origin = np.zeros(3)
        mate = assembly.mate_coincident(
            fixed.face('+Z', point=origin),
            free.face('+Z', point=origin),
        )
        assert mate.residual() == pytest.approx(2.0 * 0.0254, abs=1e-12)

    def test_angle_still_reports_the_cos_form(self):
        """#547's residual: +Z against +Z at 45° targeting 90° is
        ``cos(45°)``, not a parallel-style cross-product norm."""
        assembly, fixed, free = _rig('angle_untouched')
        free.rotate_x(45.0 * degree)
        mate = assembly.mate_angle(
            fixed.face('+Z'), free.face('+Z'),
            angle=90.0 * degree, name='right',
        )
        assert mate.kind == MateType.ANGLE
        assert mate.residual() == pytest.approx(math.cos(math.pi / 4), abs=1e-12)
