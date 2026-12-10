"""
tests/test_mate_angle.py
=======================
Angle mate after midpoint/coincident residuals (#541) and parallel/perp
sketch residuals (#535).

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``MateConstraint.residual`` is a function would pass
for a residual that never sees a free pose, and the whole failure mode
being repaired is a mate that exists on paper and does not move the
assembly. Each test starts the free instance *off* the target angle so
a no-op residual leaves it where it was.

The residual is the cos-form the rest of the mate table uses:

    ``dot(dir_a, dir_b) − cos(angle)``

``dir`` is a face normal or an axis / edge direction (``AxisRef`` is
how an edge direction is spelled; aligned and concentric already take
that type). Same zero set as the unsigned angle between the two
directions, bounded derivative. ``mate_parallel`` / ``mate_tangent`` /
``mate_coincident`` / ``mate_distance`` / ``mate_aligned`` /
``mate_concentric`` / ``mate_fixed`` stay as they were.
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


# ── Face normals ─────────────────────────────────────────────────────────────


class TestFaceNormalsAtNinety:

    def test_a_tilt_is_a_nonzero_residual(self):
        """+Z against +Z at 45° is not 90°. Residual is cos(45°) − 0.

        A no-op residual reports 0.0 here and the solve test below
        would then pass without moving anything.
        """
        assembly, fixed, free = _rig('face_residual_45')
        free.rotate_x(45.0 * degree)
        mate = assembly.mate_angle(
            fixed.face('+Z'), free.face('+Z'),
            angle=90.0 * degree, name='right',
        )
        assert mate.kind == MateType.ANGLE
        assert mate.residual() == pytest.approx(math.cos(math.pi / 4), abs=1e-12)

    def test_the_residual_is_zero_when_the_normals_are_at_ninety(self):
        assembly, fixed, free = _rig('face_residual_90')
        free.rotate_x(90.0 * degree)
        mate = assembly.mate_angle(
            fixed.face('+Z'), free.face('+Z'),
            angle=90.0 * degree, name='right',
        )
        assert mate.residual() == pytest.approx(0.0, abs=1e-12)

    def test_the_solver_drives_a_45_degree_start_to_ninety(self, backend):
        """The common CAD case: two face normals at 90°.

        Free +Z starts at 45° about X. A no-op residual leaves it
        there; the solver has to rotate it to 90°.
        """
        assembly, fixed, free = _rig(f'face_solve_90_{backend}')
        free.rotate_x(45.0 * degree)
        mate = assembly.mate_angle(
            fixed.face('+Z'), free.face('+Z'),
            angle=90.0 * degree, name='right',
        )
        start = _unsigned_angle_deg(
            fixed.face('+Z').normal_world, free.face('+Z').normal_world)
        assert start == pytest.approx(45.0, abs=1e-9)
        assert abs(mate.residual()) > 0.1

        result = solve_assembly(assembly, backend=backend)
        assert result.converged, result.message
        assert mate.residual() == pytest.approx(0.0, abs=1e-7)
        got = _unsigned_angle_deg(
            fixed.face('+Z').normal_world, free.face('+Z').normal_world)
        assert got == pytest.approx(90.0, abs=0.1)


# ── Axis / edge directions ───────────────────────────────────────────────────


class TestAxisDirectionsAtNinety:

    def test_a_skew_is_a_nonzero_residual(self):
        """Two X axes at 30° are not 90°. Residual is cos(30°) − 0."""
        assembly, fixed, free = _rig('axis_residual_30')
        free.rotate_z(30.0 * degree)
        mate = assembly.mate_angle(
            fixed.axis('X'), free.axis('X'),
            angle=90.0 * degree, name='right',
        )
        assert mate.kind == MateType.ANGLE
        assert mate.residual() == pytest.approx(math.cos(math.pi / 6), abs=1e-12)

    def test_the_solver_drives_a_30_degree_start_to_ninety(self, backend):
        """The other common CAD case: two edge / axis directions at 90°.

        An edge direction is an ``AxisRef`` — the same entity
        ``mate_aligned`` already takes. Free X starts at 30° about Z
        so the start is off the pole. A no-op residual leaves it at
        30°.
        """
        assembly, fixed, free = _rig(f'axis_solve_90_{backend}')
        free.rotate_z(30.0 * degree)
        mate = assembly.mate_angle(
            fixed.axis('X'), free.axis('X'),
            angle=90.0 * degree, name='right',
        )
        start = _unsigned_angle_deg(
            fixed.axis('X').direction_world, free.axis('X').direction_world)
        assert start == pytest.approx(30.0, abs=1e-9)
        assert abs(mate.residual()) > 0.1

        result = solve_assembly(assembly, backend=backend)
        assert result.converged, result.message
        assert mate.residual() == pytest.approx(0.0, abs=1e-7)
        got = _unsigned_angle_deg(
            fixed.axis('X').direction_world, free.axis('X').direction_world)
        assert got == pytest.approx(90.0, abs=0.1)


# ── Mixed face + axis ────────────────────────────────────────────────────────


class TestFaceNormalAgainstAxis:

    def test_the_solver_puts_an_axis_in_the_face_plane(self, backend):
        """90° between a face normal and an axis is the axis in-plane.

        Free Z starts at 45° about X. A no-op leaves that tilt.
        """
        assembly, fixed, free = _rig(f'mixed_solve_90_{backend}')
        free.rotate_x(45.0 * degree)
        mate = assembly.mate_angle(
            fixed.face('+Z'), free.axis('Z'),
            angle=90.0 * degree, name='in_plane',
        )
        start = _unsigned_angle_deg(
            fixed.face('+Z').normal_world, free.axis('Z').direction_world)
        assert start == pytest.approx(45.0, abs=1e-9)

        result = solve_assembly(assembly, backend=backend)
        assert result.converged, result.message
        assert mate.residual() == pytest.approx(0.0, abs=1e-7)
        got = _unsigned_angle_deg(
            fixed.face('+Z').normal_world, free.axis('Z').direction_world)
        assert got == pytest.approx(90.0, abs=0.1)


# ── API gate ─────────────────────────────────────────────────────────────────


class TestMateAngleGate:

    def test_a_non_directed_entity_is_refused(self):
        assembly, fixed, _free = _rig('bad_entity')
        with pytest.raises(TypeError, match='FaceRef or AxisRef'):
            assembly.mate_angle(
                fixed, fixed.face('+Z'),
                angle=90.0 * degree, name='nope',
            )
        assert assembly.n_mates == 1
        assert assembly.mates[0].kind == MateType.FIXED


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
