"""
Identical-geometry and work-count pins for distinct-file part build.

#3252 chunk 3 / #2906 item 3. The 10k distinct open spends most of
its part-build seconds on the first insert of each file (sketch
solve + a second ``independent_copy``). The hierarchical loop now
skips numeric subset solves when the authored residuals are exactly
zero (a proven no-op of the loop on main), and
``ConstraintSolver.solve`` does not re-rank inside that loop. Each
memoised insert is still an ``independent_copy`` so B-rep sharing
and edge endpoints stay identical to main.

Wall-clock is not an assertion. These pins fail on revert of those
work cuts, and they fail if the built plates move.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import gen_scale_assembly as gen  # noqa: E402

from kenforma.part import Part
from kenforma.runner import KenformaRunner
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSolver
from kenforma.solver import SolverConfig
from kenforma.solver.hierarchical import (
    ConstraintItem,
    HierarchicalLoop,
    _seed_residual_rms,
    last_hierarchical_work,
    reset_hierarchical_work,
)
from kenforma.solver.variables import VariableRegistry
from kenforma.units import UnitSystem, mm


#: Distinct N=40, seed 0. Recorded on main 31ec600f. Four part files,
#: ten inserts each. The hashes are the feature-tree digest
#: (``part.geometry_hash``), not an OCC B-rep topology hash.
N_DISTINCT = 40
SEED = 0
EXPECTED_HASHES = {
    0: 'sha256:4e6eb7a7129964064c2138249aadac37e6c8a40355d2fa39901073664d440d40',
    1: 'sha256:fe7b56e904b2ad3f191cd62380d27118b9cf32fd0b735a57ad6d5567e8126783',
    2: 'sha256:94a4d7a716f055474b05b3ac274bae8fad704fb5596a825fc8f751f087c81fc6',
    3: 'sha256:07b76aa7a0f998110cc0aea5af8dbf8fef2e882c996f673fa9ef51afb7c26cf8',
}
EXPECTED_FACES = (
    'Boss.bottom', 'Boss.side_0', 'Boss.side_1',
    'Boss.side_2', 'Boss.side_3', 'Boss.top',
)


def _open_distinct(tmp_path, n=N_DISTINCT):
    manifest = gen.generate(
        'distinct', n, tmp_path, seed=SEED, mates_per_instance=2,
    )
    result = KenformaRunner(solve_assembly=False).run(
        manifest['forms']['explicit']['path'],
    )
    assert result.success, result.errors
    assert result.assembly is not None
    return result.assembly


def _bbox_volume(part):
    lo, hi = part.bbox_si()
    return lo, hi, (hi[0] - lo[0]) * (hi[1] - lo[1]) * (hi[2] - lo[2])


def test_distinct_plates_keep_volume_bbox_faces_and_feature_tree_hash(tmp_path):
    """Correctness pin: built plates match the generator's dimensions.

    Recorded hashes are the feature-tree digest from main before the
    part-build cuts, not an OCC B-rep topology hash. Volume and bbox
    are the AABB of the extruded rectangle (SI metres). Face count
    is the six named extrude faces.
    """
    assembly = _open_distinct(tmp_path)
    n_parts = gen.n_distinct_parts(N_DISTINCT)
    assert n_parts == 4
    assert assembly.n_instances == N_DISTINCT
    hashes = []
    for inst in assembly.instances:
        index = int(inst.source_path.stem[1:])
        width_mm, depth_mm, thick_mm = gen.plate_dims_mm(index, SEED)
        lo, hi, volume = _bbox_volume(inst.part)
        assert lo == pytest.approx((0.0, 0.0, 0.0), abs=1e-12)
        assert hi == pytest.approx(
            (width_mm / 1000.0, depth_mm / 1000.0, thick_mm / 1000.0),
            abs=1e-12,
        )
        assert volume == pytest.approx(
            (width_mm * depth_mm * thick_mm) * 1e-9, abs=1e-18,
        )
        faces = tuple(face.identifier for face in inst.part.named_faces())
        assert faces == EXPECTED_FACES
        assert inst.part.geometry_hash == EXPECTED_HASHES[index]
        hashes.append(inst.part.geometry_hash)
    assert len(set(hashes)) == n_parts


def test_already_satisfied_distinct_open_does_no_hierarchical_subset(
        tmp_path, monkeypatch):
    """Work-count pin. Fails if the hierarchical early-out is reverted.

    Scale plates author the solved rectangle (seed RMS is exactly
    0). After the cut, ``solve_residual_subset`` is not entered for
    those files, and
    ``ranked_aliased_status`` runs once per distinct sketch (the
    polish-point rank), not twice. Copies stay at one prototype
    plus one returned Part per file, plus one per memo hit.
    """
    monkeypatch.setenv('KENFORMA_DISABLE_SKETCH_CACHE', '1')
    reset_hierarchical_work()
    copies = {'n': 0}
    original = Part.independent_copy

    def counted(self):
        copies['n'] += 1
        return original(self)

    monkeypatch.setattr(Part, 'independent_copy', counted)
    assembly = _open_distinct(tmp_path)
    n_parts = gen.n_distinct_parts(N_DISTINCT)
    work = last_hierarchical_work()
    assert assembly.n_instances == N_DISTINCT
    assert work['subset_solves'] == 0
    assert work['rank_calls'] == n_parts
    assert copies['n'] <= N_DISTINCT + n_parts


def test_an_unsatisfied_sketch_still_runs_the_hierarchical_subset():
    """The early-out must not skip a sketch that still has to move."""
    sk = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
    )
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(4.0 * mm, 2.0 * mm, name='B')
    sk.constrain(sk.fixed_point(a), sk.coincident(a, b))
    reset_hierarchical_work()
    result = ConstraintSolver().solve(sk)
    assert result.converged, result.summary()
    bx, by = result.positions['B']
    assert bx == pytest.approx(0.0, abs=1e-6)
    assert by == pytest.approx(0.0, abs=1e-6)
    assert last_hierarchical_work()['subset_solves'] > 0


class _LengthExpr:
    kind = 'length'


def test_many_trivial_residuals_do_not_hide_one_violated():
    """KR-A S1: trivials must not dilute RMS under config.tol.

    Eighty exact-zero rows plus one 5e-6 residual would skip the
    hierarchical loop if zeros counted in the denominator
    (5e-6/sqrt(81) < 1e-6). They are omitted, so the violated row
    keeps the RMS at 5e-6 and ``solve_residual_subset`` still runs.
    """
    import sympy as sp

    residuals = [sp.Integer(0)] * 80 + [sp.Float(5e-6)]
    items = [ConstraintItem(_LengthExpr(), residuals)]
    var_reg = VariableRegistry()
    rms = _seed_residual_rms(items, var_reg)
    assert rms == pytest.approx(5e-6)
    assert rms >= 1e-6
    reset_hierarchical_work()
    HierarchicalLoop(SolverConfig(tol=1e-6)).run(
        items, var_reg, diagnose=False,
    )
    assert last_hierarchical_work()['subset_solves'] > 0


def test_a_sub_tolerance_residual_still_runs_the_hierarchical_subset():
    """A residual under tol is not a no-op. The loop must still run.

    ``1e-9 < 1e-6`` used to skip. Main's loop can still nudge that
    row, so seed RMS must be exactly 0 before we skip.
    """
    import sympy as sp

    items = [ConstraintItem(_LengthExpr(), [sp.Float(1e-9)])]
    var_reg = VariableRegistry()
    rms = _seed_residual_rms(items, var_reg)
    assert rms == pytest.approx(1e-9)
    assert rms < 1e-6
    reset_hierarchical_work()
    HierarchicalLoop(SolverConfig(tol=1e-6)).run(
        items, var_reg, diagnose=False,
    )
    assert last_hierarchical_work()['subset_solves'] > 0


def _shipped_solve_positions(*, force_loop: bool):
    """Solved point positions for every top-level shipped example."""
    import os
    import kenforma.solver.hierarchical as hierarchical
    from kenforma.solver.solver import ConstraintSolver as Solver

    recorded: list = []
    out: dict[str, tuple] = {}
    orig_solve = Solver.solve
    orig_rms = hierarchical._seed_residual_rms
    prev_disk = os.environ.get('KENFORMA_DISABLE_PART_DISK_CACHE')
    prev_prewarm = os.environ.get('KENFORMA_PARALLEL_PREWARM')
    os.environ['KENFORMA_DISABLE_PART_DISK_CACHE'] = '1'
    os.environ['KENFORMA_PARALLEL_PREWARM'] = '0'

    def solve(self, sketch):
        result = orig_solve(self, sketch)
        recorded.append(tuple(sorted(
            (name, float(xy[0]), float(xy[1]))
            for name, xy in result.positions.items()
        )))
        return result

    Solver.solve = solve
    if force_loop:
        hierarchical._seed_residual_rms = lambda *a, **k: float('inf')
    try:
        root = Path(__file__).resolve().parents[1] / 'examples'
        for path in sorted(root.glob('*.kenforma')):
            recorded.clear()
            KenformaRunner(solve_assembly=False).run(str(path))
            out[path.name] = tuple(recorded)
    finally:
        Solver.solve = orig_solve
        hierarchical._seed_residual_rms = orig_rms
        if prev_disk is None:
            os.environ.pop('KENFORMA_DISABLE_PART_DISK_CACHE', None)
        else:
            os.environ['KENFORMA_DISABLE_PART_DISK_CACHE'] = prev_disk
        if prev_prewarm is None:
            os.environ.pop('KENFORMA_PARALLEL_PREWARM', None)
        else:
            os.environ['KENFORMA_PARALLEL_PREWARM'] = prev_prewarm
    return out


def test_shipped_examples_keep_bit_identical_coords_with_or_without_skip():
    """Round 2: the skip is a no-op on solved coordinates.

    Every shipped example is solved with the skip and with the
    hierarchical loop forced on. Positions must match with ``==``.
    """
    skipped = _shipped_solve_positions(force_loop=False)
    forced = _shipped_solve_positions(force_loop=True)
    assert skipped
    assert skipped == forced
