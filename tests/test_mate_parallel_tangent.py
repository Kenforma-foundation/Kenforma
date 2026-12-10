"""
tests/test_mate_parallel_tangent.py
===================================
Two mate types the kernel had no expression for: **Parallel**
(plane–plane) and **Tangent** (plane–cylinder).

The UI seat's quick-mates popup could not offer either, because nothing
underneath could say what they mean. Requested by the lead, 2026-09-09.

Why neither is a spelling of something already here
---------------------------------------------------
`PARALLEL` constrains **orientation only** — two normals parallel, at
any separation. `COINCIDENT` is the other half of that pair: a signed
gap that says nothing about orientation. `ALIGNED` is the same idea on
*axes*, a different entity type. None of the three implies another, and
`test_parallel_leaves_the_separation_free` is the assertion that keeps
`PARALLEL` from quietly becoming `COINCIDENT` with the gap dropped.

`TANGENT` is **two conditions**, not one:

1. the axis lies parallel to the plane — otherwise an infinite cylinder
   crosses it and "tangent" has no meaning;
2. the axis stands `radius` off the plane, along the plane's **+normal**,
   so the cylinder rests on the face's front.

Reporting only the first would say `0.0` for a shaft parallel to a plate
and a metre above it. That is the mistake `CONCENTRIC` shipped with
until 2026-09-06 (parallelism reported, coaxiality forgotten), and this
file asserts both halves for exactly that reason.

The sign is `OFFSET`'s convention for b relative to a, kept deliberately
so a reader learns one rule rather than two.

Where a mate has to be spelled
------------------------------
Five places, and they must agree: the `MateType` enum, the reporting
`MateConstraint.residual`, the JAX residual, the numpy residual, and the
sparse backend. **The sparse one had no `else`** — an unknown kind fell
off the end of the chain and contributed no rows, so a mate would be in
the assembly, report a residual, and constrain nothing under
`backend='sparse'` while constraining properly under the default dense
one. Latent until these two became the first kinds the dense path knew
and that one did not. `PARALLEL` now shares the aligned residual
(cross product of face normals) so both backends drive it. `TANGENT`
now has its own two-row residual. The last class in this file pins
that HINGE, MIDPLANE, and TANGENT build, and that an unknown future
kind still raises.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.assembly import Assembly, AxisRef, FaceRef, MateType
from kenforma.assembly.solver import solve_assembly
from kenforma.units import UnitSystem, degree, mm

UNITS = UnitSystem(length=mm, angle=degree)
PLATE = 'examples/mount_plate.kenforma'

#: A pose that is neither aligned nor flat, so a solve has to do work.
TILTED = np.array([[1.0, 0.0, 0.0, 0.0],
                   [0.0, 0.8, -0.6, 0.0],
                   [0.0, 0.6, 0.8, 0.060],
                   [0.0, 0.0, 0.0, 1.0]])


def _rig():
    """One fixed plate and one free one, both the shipped `mount_plate`."""
    assembly = Assembly(name='rig', units=UNITS)
    base = assembly.insert(PLATE, name='base')
    free = assembly.insert(PLATE, name='free')
    assembly.mate_fixed(base)
    return assembly, base, free


# ── Parallel ─────────────────────────────────────────────────────────────────


class TestParallel:

    def test_it_is_its_own_mate_type(self):
        assert MateType.PARALLEL is not MateType.COINCIDENT
        assert MateType.PARALLEL is not MateType.ALIGNED

    def test_the_residual_is_zero_when_the_normals_are_parallel(self):
        assembly, base, free = _rig()
        mate = assembly.mate_parallel(base.face('+Z'), free.face('+Z'))
        assert mate.residual() == pytest.approx(0.0, abs=1e-12)

    def test_anti_parallel_counts_as_parallel(self):
        """Two plates facing each other are parallel in every sense a
        drawing means it, so `+Z` against `-Z` is satisfied."""
        assembly, base, free = _rig()
        mate = assembly.mate_parallel(base.face('+Z'), free.face('-Z'))
        assert mate.residual() == pytest.approx(0.0, abs=1e-12)

    def test_a_tilt_is_a_nonzero_residual(self):
        assembly, base, free = _rig()
        free.transform = TILTED.copy()
        mate = assembly.mate_parallel(base.face('+Z'), free.face('+Z'))
        assert mate.residual() == pytest.approx(0.6, abs=1e-9)

    def test_the_solver_flattens_it(self):
        assembly, base, free = _rig()
        free.transform = TILTED.copy()
        mate = assembly.mate_parallel(base.face('+Z'), free.face('+Z'))
        result = solve_assembly(assembly)
        assert result.converged
        assert mate.residual() == pytest.approx(0.0, abs=1e-7)
        cross = np.cross(base.face('+Z').normal_world,
                         free.face('+Z').normal_world)
        assert np.linalg.norm(cross) == pytest.approx(0.0, abs=1e-7)

    def test_parallel_leaves_the_separation_free(self):
        """**The property that makes it not `COINCIDENT`.**

        The free plate starts 60 mm up and tilted. Flattening it must not
        also pull it down: a parallel mate that closed the gap would be a
        coincident mate wearing another name, and the cover-over-housing
        case it exists for would stop working.
        """
        assembly, base, free = _rig()
        free.transform = TILTED.copy()
        assembly.mate_parallel(base.face('+Z'), free.face('+Z'))
        solve_assembly(assembly)
        assert free.transform[2, 3] == pytest.approx(0.060, abs=1e-6)


# ── Tangent ──────────────────────────────────────────────────────────────────


RADIUS_M = 0.008


class TestTangent:

    def _rig(self, tilt=True):
        assembly, plate, shaft = _rig()
        if tilt:
            shaft.transform = np.array([[1.0, 0.0, 0.0, 0.005],
                                        [0.0, 0.9, -0.436, 0.004],
                                        [0.0, 0.436, 0.9, 0.050],
                                        [0.0, 0.0, 0.0, 1.0]])
        mate = assembly.mate_tangent(plate.face('+Z'), shaft.axis('X'),
                                     8 * mm, name='rest')
        return assembly, plate, shaft, mate

    def test_it_is_its_own_mate_type(self):
        assert MateType.TANGENT not in (MateType.OFFSET, MateType.CONCENTRIC)

    def test_the_radius_is_stored_in_si(self):
        _a, _p, _s, mate = self._rig()
        assert mate.radius_si == pytest.approx(RADIUS_M)

    def test_a_zero_or_negative_radius_is_refused(self):
        """A zero radius is a line lying on the plane, which is a
        coincidence rather than a tangency, and a negative one is not a
        cylinder."""
        assembly, plate, shaft = _rig()
        for bad in (0 * mm, -3 * mm):
            with pytest.raises(ValueError, match='radius must be positive'):
                assembly.mate_tangent(plate.face('+Z'), shaft.axis('X'), bad)

    def test_the_solver_rests_the_shaft_on_the_face(self):
        assembly, plate, shaft, mate = self._rig()
        result = solve_assembly(assembly)
        assert result.converged
        assert mate.residual() == pytest.approx(0.0, abs=1e-7)

        normal = plate.face('+Z').normal_world
        direction = shaft.axis('X').direction_world
        offset = shaft.axis('X').point_world - plate.face('+Z').point_world
        assert float(np.dot(direction, normal)) == pytest.approx(0.0, abs=1e-7)
        assert float(np.dot(offset, normal)) == pytest.approx(RADIUS_M,
                                                              abs=1e-7)

    def test_the_cylinder_rests_on_the_faces_front(self):
        """The sign convention, asserted rather than assumed: the axis
        ends up ``+radius`` along the face's normal, not ``-radius``.
        This is `mate_distance`'s convention for b relative to a."""
        assembly, plate, shaft, _mate = self._rig()
        solve_assembly(assembly)
        offset = shaft.axis('X').point_world - plate.face('+Z').point_world
        assert float(np.dot(offset, plate.face('+Z').normal_world)) > 0

    def test_a_parallel_axis_at_the_wrong_height_is_not_satisfied(self):
        """**Both halves, and this is the one `CONCENTRIC` forgot.**

        A shaft perfectly parallel to the plate and a metre above it
        satisfies condition 1 and fails condition 2. Reporting only the
        first would call it done.
        """
        assembly, plate, shaft = _rig()
        shaft.transform = np.eye(4)
        shaft.transform[2, 3] = 1.0
        mate = assembly.mate_tangent(plate.face('+Z'), shaft.axis('X'),
                                     8 * mm)
        direction = shaft.axis('X').direction_world
        assert float(np.dot(direction,
                            plate.face('+Z').normal_world)) == \
            pytest.approx(0.0, abs=1e-12)
        assert mate.residual() > 0.9


# ── The five places have to agree ────────────────────────────────────────────


class TestTheResidualCountsMatchTheTable:
    """The module docstring of `solver.py` states a residual count per
    mate type, and the numpy path is what produces them. A count that
    drifts from the table is a table nobody can trust; a count that
    drifts *between backends* is worse, because the same assembly then
    solves differently depending on a flag.
    """

    def _residuals(self, build):
        from kenforma.assembly.solver import _compute_residuals

        assembly, base, free = _rig()
        build(assembly, base, free)
        mates = [m for m in assembly.mates if m.kind is not MateType.FIXED]
        return _compute_residuals(
            np.zeros(6), [], {i.name: i.transform for i in assembly.instances},
            mates)

    def test_parallel_contributes_three(self):
        assert len(self._residuals(
            lambda a, b, f: a.mate_parallel(b.face('+Z'), f.face('+Z')))) == 3

    def test_tangent_contributes_two(self):
        assert len(self._residuals(
            lambda a, b, f: a.mate_tangent(b.face('+Z'), f.axis('X'),
                                           8 * mm))) == 2

    @pytest.mark.parametrize('name,count', [('PARALLEL', 3), ('TANGENT', 2)])
    def test_the_table_says_so_too(self, name, count):
        """Prose and code, checked against each other."""
        from kenforma.assembly import solver

        line = next(ln for ln in (solver.__doc__ or '').splitlines()
                    if ln.startswith(name))
        assert f'→ {count}' in line, line


class TestTheJaxAndNumpyPathsAgree:
    """Two implementations of one definition, which is the shape this
    project keeps finding defects in.

    **The comparison needs JAX and skips without it. The names it uses do
    not, and that distinction is the point of the first test here.** The
    first draft of this class called `_build_residuals_jax` with four
    arguments; the function is `_build_jax_residual_fn` and takes three.
    Both were wrong, and nothing caught it, because the only environments
    that ran the body were the ones with JAX — so on every machine I had,
    the test skipped and reported success. A test that has only ever
    skipped is not a test. The signature check below runs everywhere.
    """

    def test_the_two_functions_exist_with_the_signatures_used(self):
        """No JAX required, deliberately. A rename or an arity change
        fails here on any machine rather than only where the comparison
        below can run."""
        import inspect

        from kenforma.assembly import solver

        for name, arity in (('_build_jax_residual_fn', 3),
                            ('_compute_residuals', 4)):
            fn = getattr(solver, name, None)
            assert fn is not None, f'{name} is gone or renamed'
            assert len(inspect.signature(fn).parameters) == arity, name

    @pytest.mark.parametrize('kind', ['parallel', 'tangent', 'perpendicular'])
    def test_the_two_residual_vectors_match(self, kind):
        pytest.importorskip('jax', reason='the JAX residual path')
        from kenforma.assembly.solver import (
            _build_jax_residual_fn, _compute_residuals,
        )

        assembly, base, free = _rig()
        free.transform = TILTED.copy()
        if kind == 'parallel':
            assembly.mate_parallel(base.face('+Z'), free.face('+Z'))
        elif kind == 'perpendicular':
            assembly.mate_perpendicular(base.face('+Z'), free.face('+Z'))
        else:
            assembly.mate_tangent(base.face('+Z'), free.axis('X'), 8 * mm)

        mates = [m for m in assembly.mates if m.kind is not MateType.FIXED]
        transforms = {i.name: i.transform for i in assembly.instances}
        x = np.zeros(6)

        dense = _compute_residuals(x, [], transforms, mates)
        jax_fn = _build_jax_residual_fn([], transforms, mates)
        assert np.allclose(np.asarray(jax_fn(x)), dense, atol=1e-12)


class TestTheSparseBackendRefusesRatherThanIgnoring:
    """A kind the sparse backend has no bucket for used to fall off the
    end of its `if`/`elif` chain and contribute **no rows** — so the
    mate was in the assembly, reported a residual, and constrained
    nothing, while the dense default constrained it properly. The solve
    converged; there was simply one fewer condition in it.

    Two backends disagreeing about what a mate means is the same failure
    as a name and a solid disagreeing about what exists. It now raises.
    """

    def test_it_says_which_kind_and_which_mate(self):
        pytest.importorskip('scipy.sparse', reason='the sparse backend')
        from types import SimpleNamespace

        from kenforma.gpu.sparse_mate_solver import SparseMateProblem

        assembly, base, free = _rig()
        mates = list(assembly.mates)
        mates.append(SimpleNamespace(
            kind=SimpleNamespace(name='FUTUREKIND'),
            entity_a=base.face('+Z'),
            entity_b=free.face('+Z'),
            name='future',
        ))
        with pytest.raises(NotImplementedError) as caught:
            SparseMateProblem([free], {i.name: i.transform
                                       for i in assembly.instances}, mates)
        message = str(caught.value)
        assert 'FUTUREKIND' in message
        assert 'future' in message
        assert "backend='dense'" in message

    def test_hinge_now_builds_on_the_sparse_backend(self):
        pytest.importorskip('scipy.sparse', reason='the sparse backend')
        from kenforma.gpu.sparse_mate_solver import SparseMateProblem

        assembly, base, free = _rig()
        assembly.mate_hinge(base.face('+Z'), free.face('-Z'), name='nest')
        problem = SparseMateProblem(
            [free], {i.name: i.transform for i in assembly.instances},
            list(assembly.mates))
        assert problem.n_residuals == 1

    def test_midplane_now_builds_on_the_sparse_backend(self):
        pytest.importorskip('scipy.sparse', reason='the sparse backend')
        from kenforma.gpu.sparse_mate_solver import SparseMateProblem

        assembly, base, free = _rig()
        assembly.mate_midplane(base.face('+Y'), free.face('+Y'),
                               name='center')
        problem = SparseMateProblem(
            [free], {i.name: i.transform for i in assembly.instances},
            list(assembly.mates))
        assert problem.n_residuals == 1

    def test_tangent_now_builds_on_the_sparse_backend(self):
        pytest.importorskip('scipy.sparse', reason='the sparse backend')
        from kenforma.gpu.sparse_mate_solver import SparseMateProblem

        assembly, base, free = _rig()
        assembly.mate_tangent(base.face('+Z'), free.axis('X'), 8 * mm,
                              name='rest')
        problem = SparseMateProblem(
            [free], {i.name: i.transform for i in assembly.instances},
            list(assembly.mates))
        assert problem.n_residuals == 2

    def test_parallel_now_builds_on_the_sparse_backend(self):
        """PARALLEL shares the aligned residual (cross of face
        normals). A raise here would be the old refusal, and a
        zero-row build would be the silent no-op that refusal exists
        to stop."""
        pytest.importorskip('scipy.sparse', reason='the sparse backend')
        from kenforma.gpu.sparse_mate_solver import SparseMateProblem

        assembly, base, free = _rig()
        assembly.mate_parallel(base.face('+Z'), free.face('+Z'),
                               name='flat')
        problem = SparseMateProblem(
            [free], {i.name: i.transform for i in assembly.instances},
            list(assembly.mates))
        assert problem.n_residuals == 3

    def test_perpendicular_now_builds_on_the_sparse_backend(self):
        """PERPENDICULAR shares the angle residual (signed
        ``dot(na, nb)``, target 0). One row, not a raise and not a
        silent skip."""
        pytest.importorskip('scipy.sparse', reason='the sparse backend')
        from kenforma.gpu.sparse_mate_solver import SparseMateProblem

        assembly, base, free = _rig()
        assembly.mate_perpendicular(base.face('+Z'), free.face('+Z'),
                                    name='right')
        problem = SparseMateProblem(
            [free], {i.name: i.transform for i in assembly.instances},
            list(assembly.mates))
        assert problem.n_residuals == 1

    def test_a_kind_it_does_know_still_builds(self):
        """Guards the guard: the refusal must be about the *unknown*
        kinds, not about every mate."""
        pytest.importorskip('scipy.sparse', reason='the sparse backend')
        from kenforma.gpu.sparse_mate_solver import SparseMateProblem

        assembly, base, free = _rig()
        assembly.mate_coincident(base.face('+Z'), free.face('-Z'))
        problem = SparseMateProblem(
            [free], {i.name: i.transform for i in assembly.instances},
            list(assembly.mates))
        assert problem.n_residuals == 4


# ── The reporting residual is a norm, like CONCENTRIC's ─────────────────────


def test_both_report_a_single_nonnegative_scalar():
    """`MateConstraint.residual` is what a caller prints. Two-condition
    mates combine as the norm of the vector the solver minimises, so a
    reported zero means both halves are zero."""
    assembly, base, free = _rig()
    free.transform = TILTED.copy()
    mates = [
        assembly.mate_parallel(base.face('+Z'), free.face('+Z')),
        assembly.mate_tangent(base.face('+Z'), free.axis('X'), 8 * mm),
    ]
    for mate in mates:
        value = mate.residual()
        assert isinstance(value, float)
        assert value >= 0.0
        assert not math.isnan(value)
