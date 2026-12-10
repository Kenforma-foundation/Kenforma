"""
tests/test_assembly_solve_backend.py
====================================
``Assembly.solve(backend=...)`` reaches ``solve_assembly``.

``solve_assembly`` grew a ``backend`` argument with the sparse mate solver
(``docs/phase-g1-sparse-mate-solver-design.md``), and that PR deliberately
touched one file under ``kenforma/gpu/`` — leaving ``Assembly.solve``, the
method every ``.kenforma`` file actually calls, with no way to reach it.
The passthrough is here; these tests are the passthrough's.

What is *not* here: whether the sparse backend computes the right thing.
``tests/test_gpu_sparse_mate_solver.py`` owns that, per mate kind and
against every shipped example assembly. Duplicating it would only mean two
places to update when the backend list moves. What is here is the wiring —
the argument arrives, the default is the one every existing caller gets,
and a bad name is refused by the one function that owns the list.

Every assembly is built with its own name: the solver's warm-start cache is
keyed on (name, instance names, mate kinds), so two assemblies sharing a
name share a starting point and a test can pass on a neighbour's cached
solution.

Run with:
    pytest tests/test_assembly_solve_backend.py -v
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly, MateType, PartInstance
from kenforma.assembly.solver import _BACKENDS
from kenforma.units import UnitSystem, meter


_UNITS = UnitSystem('inch', 'degree')


def _instance(name: str) -> PartInstance:
    """A bare PartInstance — mate residuals never touch the Part itself."""
    return PartInstance(name=name, source_path=Path(f'{name}.kenforma'),
                        part=None, units=_UNITS)


def _assembly(name: str) -> Assembly:
    """Two parts, one anchored, one to be pushed flush against it.

    Deliberately small and deliberately *not* already solved: the pose
    below is 3 mm out, so a backend that never runs is visible as a
    transform that did not move.
    """
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))

    asm.mate_fixed(a, name='anchor')
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.003, -0.002, 0.004]

    asm.mate_coincident(a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
                        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
                        name='flush')
    asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
    return asm


# ── The argument arrives ─────────────────────────────────────────────────────

class TestBackendReachesTheSolver:

    def test_the_default_is_the_dense_path(self):
        """What every existing caller already gets, unchanged."""
        result = _assembly('backend_default').solve()
        assert result.gradient_backend in ('jax', 'scipy')

    def test_naming_dense_explicitly_is_the_same(self):
        result = _assembly('backend_dense').solve(backend='dense')
        assert result.gradient_backend in ('jax', 'scipy')

    def test_sparse_reaches_the_sparse_backend(self):
        """``gradient_backend`` is how the result says which path ran, and
        it is set from the backend table rather than from the argument, so
        this fails if the passthrough drops the value on the floor."""
        result = _assembly('backend_sparse').solve(backend='sparse')
        assert result.gradient_backend == 'sparse-lm'

    def test_the_label_is_not_simply_the_argument_echoed(self):
        """'sparse' in, 'sparse-lm' out — the label comes from the solver's
        own table, so it cannot be produced by a passthrough that stops at
        Assembly.solve."""
        result = _assembly('backend_label').solve(backend='sparse')
        assert result.gradient_backend != 'sparse'
        assert result.gradient_backend == _BACKENDS['sparse']


# ── A bad name is still refused ──────────────────────────────────────────────

class TestUnknownBackend:
    """``solve_assembly`` owns the list of valid names, and the passthrough
    must not grow a second copy of it that can drift."""

    def test_an_unknown_name_raises(self):
        with pytest.raises(ValueError, match='Unknown assembly solver backend'):
            _assembly('backend_unknown').solve(backend='cuda-turbo')

    def test_the_message_lists_what_is_valid(self):
        with pytest.raises(ValueError) as excinfo:
            _assembly('backend_message').solve(backend='nope')
        message = str(excinfo.value)
        for name in _BACKENDS:
            assert name in message

    def test_none_is_not_quietly_treated_as_the_default(self):
        with pytest.raises(ValueError, match='Unknown assembly solver backend'):
            _assembly('backend_none').solve(backend=None)


# ── The backends agree, through this entry point ─────────────────────────────

class TestBothBackendsSolveTheSameModel:
    """Parity per mate kind belongs to tests/test_gpu_sparse_mate_solver.py.

    What this pins is narrower and is this method's own: an author who
    switches backend in a .kenforma file gets the same assembly, so the
    argument is a performance choice and not a semantic one.
    """

    def _solved(self, name: str, backend: str) -> np.ndarray:
        asm = _assembly(name)
        result = asm.solve(backend=backend)
        assert result.converged, (backend, result.summary())
        return asm.instances[1].transform.copy()

    def test_they_land_in_the_same_place(self):
        dense = self._solved('parity_dense', 'dense')
        sparse = self._solved('parity_sparse', 'sparse')
        np.testing.assert_allclose(dense, sparse, atol=1e-6)

    def test_and_it_is_not_the_pose_they_started_in(self):
        """Guards the way this test could pass while solving nothing."""
        start = _assembly('parity_start').instances[1].transform.copy()
        solved = self._solved('parity_moved', 'sparse')
        assert not np.allclose(start, solved, atol=1e-6)


# ── Nothing else about solve() moved ─────────────────────────────────────────

class TestTheOtherArgumentsStillWork:

    def test_tol_and_max_iter_still_pass_through(self):
        asm = _assembly('backend_tol')
        result = asm.solve(tol=1e-10, max_iter=3)
        assert result.n_iter <= 3

    def test_backend_is_keyword_reachable_after_verbose(self):
        """Positionally, backend sits after verbose. Pinned because moving
        it would silently change what a positional third argument means."""
        result = _assembly('backend_positional').solve(1e-8, 500, False,
                                                       'sparse')
        assert result.gradient_backend == 'sparse-lm'

    def test_an_assembly_with_no_mates_still_returns(self):
        asm = Assembly('backend_empty', _UNITS, base_path=Path('/tmp'))
        result = asm.solve(backend='sparse')
        assert result.n_constraints == 0

    def test_the_mate_type_import_is_the_one_the_solver_uses(self):
        """Sanity on the fixture: mate_fixed must register a FIXED mate, or
        the 'a' instance is free and every parity assertion above is
        comparing two under-constrained solves."""
        asm = _assembly('backend_fixed')
        assert [m.kind for m in asm.mates][0] is MateType.FIXED


# ── Distance mates go through it too ─────────────────────────────────────────

def test_a_distance_mate_solves_on_both_backends():
    """One non-coincident kind, so the passthrough is not only exercised on
    the residual that happens to be zero at the origin."""
    poses = {}
    for backend in ('dense', 'sparse'):
        asm = Assembly(f'gap_{backend}', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.extend((a, b))
        asm.mate_fixed(a, name='anchor')
        b.transform = np.eye(4)
        b.transform[:3, 3] = [0.020, 0.0, 0.0]
        asm.mate_distance(a.face('+X'), b.face('-X'),
                          distance=0.004 * meter, name='gap')
        result = asm.solve(backend=backend)
        assert result.converged, (backend, result.summary())
        poses[backend] = b.transform.copy()
    np.testing.assert_allclose(poses['dense'], poses['sparse'], atol=1e-6)


# ── And survives the runner's own re-solve ───────────────────────────────────

class TestTheRunnerHonoursTheFilesChoice:
    """The layer above the passthrough, which used to undo it.

    ``KenformaRunner`` solves every assembly after executing its file,
    because most assembly files declare mates and leave the solving to
    the runner. A file that solved *itself* got solved twice, the second
    time with the runner's own default — so ``backend='sparse'`` in a
    ``.kenforma`` file reached ``solve_assembly`` (the tests above) and
    was then thrown away by the next call (this one).

    Measured on ``examples/starfighter.kenforma`` — 13 instances, 28
    mates — the file's sparse solve takes about 9 ms and the dense
    re-solve that replaced it took about 11 seconds to arrive at the
    same poses.
    """

    SOURCE = '''# Classification: UNCONTROLLED
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, inch
units = UnitSystem('inch', 'degree')
assembly = Assembly(name={name!r}, units=units, base_path=__file__)
a = assembly.insert('backend_plate.kenforma', name='a')
b = assembly.insert('backend_plate.kenforma', name='b')
a.fixed()
b.translate(0.0 * inch, 0.0 * inch, 0.30 * inch)
assembly.mate_coincident(a.face('+Z'), b.face('-Z'), name='flush')
assembly.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
{solve}
'''

    PLATE = '''# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, inch
from kenforma.part import Part, Material
units = UnitSystem('inch', 'degree')
part = Part(name='backend_plate', units=units, material=Material.aluminum())
@part.sketch(part.XY_plane, name='sk')
def sk(s):
    s.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                (2 * inch, 2 * inch), (0 * inch, 2 * inch)], name='o')
    return s
part.extrude(sk, depth=0.25 * inch, name='Body')
'''

    def _run(self, tmp_path, name, solve_line):
        from kenforma.runner import KenformaRunner

        (tmp_path / 'backend_plate.kenforma').write_text(self.PLATE, encoding='utf-8')
        path = tmp_path / 'asm.kenforma'
        path.write_text(self.SOURCE.format(name=name, solve=solve_line), encoding='utf-8')
        result = KenformaRunner().run(str(path))
        assert result.errors == [], result.errors
        return result

    def test_a_file_that_asks_for_sparse_gets_sparse(self, tmp_path):
        result = self._run(tmp_path, 'runner_sparse',
                           "assembly.solve(backend='sparse')")
        assert result.assembly_solve_result.gradient_backend == 'sparse-lm'

    def test_a_file_that_asks_for_dense_gets_dense(self, tmp_path):
        result = self._run(tmp_path, 'runner_dense',
                           "assembly.solve(backend='dense')")
        assert result.assembly_solve_result.gradient_backend in ('jax', 'scipy')

    def test_a_file_that_asks_for_nothing_gets_the_default(self, tmp_path):
        """The behaviour every existing assembly example relies on, and
        the reason this is a preference and not an override: no file in
        ``examples/`` besides the starfighter solves itself."""
        result = self._run(tmp_path, 'runner_silent', '')
        assert result.assembly_solve_result.gradient_backend in ('jax', 'scipy')

    def test_the_preference_is_recorded_on_the_assembly(self, tmp_path):
        result = self._run(tmp_path, 'runner_recorded',
                           "assembly.solve(backend='sparse')")
        assert result.assembly._preferred_backend == 'sparse'

    def test_an_unsolved_assembly_records_none(self, tmp_path):
        result = self._run(tmp_path, 'runner_unrecorded', '')
        assert result.assembly._preferred_backend is None

    def test_the_runner_still_solves_mates_added_after_the_files_solve(
            self, tmp_path):
        """The guarantee that stops this being a regression: the runner
        keeps solving. A file that solves early and then declares more
        mates still gets a final solve — with its chosen backend."""
        source = (
            "assembly.solve(backend='sparse')\n"
            "b.translate(0.0 * inch, 0.0 * inch, 0.90 * inch)\n"
            "assembly.mate_distance(a.face('+Z'), b.face('-Z'),\n"
            "                       distance=0.0 * inch, name='late')\n"
        )
        result = self._run(tmp_path, 'runner_late_mate', source)
        solve = result.assembly_solve_result
        assert solve.converged, solve.message
        assert solve.gradient_backend == 'sparse-lm'
        assert max(abs(v) for v in solve.residuals.values()) < 1e-6
