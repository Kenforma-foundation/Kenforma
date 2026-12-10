"""Line–arc tangent at a shared end: full rank, zero movement.

No Qt. ``_circle_line_tangent`` used ``dist² − R²`` for every
circle/arc–line pair. When an arc end is also a line end (a direct
``coincident``, the Tangent Arc tool's output), that residual peaks
at tangency, the Jacobian loses a rank and ``diagnose_sketch``
reports OVERCONSTRAINED, so the UI link check refused every later
snap link (a line drawn from the arc end lost its coincident and
horizontal). Rank rows (diagnosis, DOF, solve status) now use
``(C − P)·(B − A) / |B − A|`` at a shared end. Solve rows keep
``dist² − R²``, so every saved sketch solves to exactly the same
positions as before (Andrew 2026-11-28 13:43 CT: zero movement on
load), pinned against the old code path below. A zero-length line
at a shared end diagnoses OVER (as the zero-length-collinear
precedent).

=====  ==========================================  ==================
id     mutant                                      killed by (fails)
=====  ==========================================  ==================
K1     rank rows off (main 7f33e877)              17
K2     contact row in solve rows too (old r1283_)  6
K3     use the line's other end as P               1
K4     cross residual (sin) instead of dot (cos)   1
K5     solve status ranks the solve rows           1
K6     diagnose builder without rank_rows          4
K7     coincident-only (drop ``lp is arc_end``)    1
K8     arc start only (loop ``circle.start``)      1
=====  ==========================================  ==================
"""

from __future__ import annotations

import math

import pytest

from kenforma.solver import (
    ConstraintSolver, SolverConfig, diagnose_sketch, entity_dof,
)
from kenforma.solver.config import ConstraintSystemStatus
from kenforma.solver.constraints import ConstraintBuilder
from kenforma.units import execute_kenforma_source

HEAD = """\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    line = sk.line(A, B)
    sk.constrain(sk.coincident(A, sk.origin))
    sk.constrain(sk.horizontal(line))
    C = sk.point({cx} * mm, {cy} * mm, name='C')
    A1 = sk.arc(C, {r} * mm, -90.0 * degree, 112.61986494804043 * degree)
    sk.constrain(sk.coincident(A1.start, B), sk.tangent(line, A1))
"""
R0 = 10.833333333333334
TANGENT = HEAD.format(cx=20.0, cy=R0, r=R0)

LINE_FROM_END_H = (
    "    D = sk.point(45.0 * mm, 15.0 * mm, name='D')\n"
    "    line_2 = sk.line(A1.end, D)\n"
    "    sk.constrain(sk.horizontal(line_2))\n")
COINC_LINE_H = (
    "    D = sk.point(30.0 * mm, 15.0 * mm, name='D')\n"
    "    E = sk.point(45.0 * mm, 15.0 * mm, name='E')\n"
    "    line_2 = sk.line(D, E)\n"
    "    sk.constrain(sk.coincident(D, A1.end))\n"
    "    sk.constrain(sk.horizontal(line_2))\n")

REVERSED = """\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    A1 = sk.arc(O, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    sk.constrain(sk.fixed_point(O), sk.radius(A1) == 10.0 * mm)
    P = sk.point(0.5 * mm, 10.0 * mm, name='P')
    Q = sk.point(-20.0 * mm, 12.0 * mm, name='Q')
    L = sk.line(P, Q)
    sk.constrain(sk.coincident(P, A1.end), sk.tangent(L, A1))
"""

SLOT = """\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(30.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    sk.constrain(sk.fixed_point(A), sk.horizontal(L1))
    C = sk.point(31.0 * mm, 9.0 * mm, name='C')
    A1 = sk.arc(C, 9.5 * mm, -90.0 * degree, 180.0 * degree, name='A1')
    D = sk.point(1.0 * mm, 19.0 * mm, name='D')
    L2 = sk.line(A1.end, D)
    sk.constrain(sk.coincident(A1.start, B), sk.tangent(L1, A1),
                 sk.tangent(L2, A1))
"""


def _sketch(src):
    return execute_kenforma_source(src + "    return sk\n")['profile']()


def _solve(src):
    sk = _sketch(src)
    return ConstraintSolver(SolverConfig(verbose=False)).solve(sk)


def _old_residual(monkeypatch):
    monkeypatch.setattr(
        ConstraintBuilder, '_arc_line_shared_end',
        lambda self, circle, line: None)


@pytest.mark.parametrize('extra', ['', LINE_FROM_END_H, COINC_LINE_H],
                         ids=['tangent_arc', 'line_from_end_h',
                              'coincident_line_h'])
def test_tangent_arc_chain_is_not_overconstrained(extra):
    status = diagnose_sketch(_sketch(TANGENT + extra))
    assert status is not ConstraintSystemStatus.OVERCONSTRAINED


def test_old_residual_was_overconstrained(monkeypatch):
    _old_residual(monkeypatch)
    status = diagnose_sketch(_sketch(TANGENT))
    assert status is ConstraintSystemStatus.OVERCONSTRAINED


FIX_TANGENT = "    sk.constrain(sk.length(line) == 20.0 * mm, sk.radius(A1) == %r * mm)\n" % R0
FIX_SLOT = ("    sk.constrain(sk.length(L1) == 30.0 * mm, sk.radius(A1) == 9.5 * mm,"
            " sk.length(L2) == 30.0 * mm)\n")

# Saved sketches with an endpoint line–arc tangent (dimensioned and
# under-defined); each must load to exactly the old positions.
SAVED = {
    'tangent_arc': TANGENT,
    'line_from_end_h': TANGENT + LINE_FROM_END_H,
    'coincident_line_h': TANGENT + COINC_LINE_H,
    'tangent_dimensioned': TANGENT + FIX_TANGENT,
    'centre_off_dimensioned': HEAD.format(cx=21.5, cy=10.0, r=R0) + FIX_TANGENT,
    'centre_off_free': HEAD.format(cx=21.5, cy=10.0, r=R0),
    'line_start_on_arc_end': REVERSED,
    'slot_dimensioned': SLOT + FIX_SLOT,
    'slot_free': SLOT,
}


_CHILD = """
import json, sys
import kenforma.solver.constraints as K
if sys.argv[1] == 'old':
    K.ConstraintBuilder._arc_line_shared_end = lambda self, c, l: None
import tests.test_solver_tangent_shared_end as T
out = {}
for name in sorted(T.SAVED):
    r = T._solve(T.SAVED[name])
    out[name] = [r.converged, float(r.residual).hex(),
                 {k: [float(a).hex() for a in v]
                  for k, v in sorted(r.positions.items())}]
print(json.dumps(out))
"""


@pytest.fixture(scope='module')
def _fresh_solves():
    # Each side in its own interpreter with the same solve order, so
    # in-process solver history (scaling caches, BLAS paths) cannot
    # leak into the bit-identity comparison.
    import json
    import os
    import subprocess
    import sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ)
    env['PYTHONPATH'] = os.pathsep.join(
        [root] + [p for p in env.get('PYTHONPATH', '').split(os.pathsep) if p])
    got = {}
    for side in ('new', 'old'):
        run = subprocess.run([sys.executable, '-c', _CHILD, side], cwd=root,
                             env=env, capture_output=True, text=True,
                             check=True, timeout=600)
        got[side] = json.loads(run.stdout.strip().splitlines()[-1])
    return got


@pytest.mark.parametrize('name', sorted(SAVED))
def test_saved_sketch_loads_to_exactly_the_same_positions(name, _fresh_solves):
    new = _fresh_solves['new'][name]
    old = _fresh_solves['old'][name]
    assert new[0] and old[0]
    assert new[2] == old[2], name
    assert new[1] == old[1]


def test_solve_status_is_not_overconstrained():
    got = _solve(TANGENT + LINE_FROM_END_H)
    assert got.converged
    assert got.system_status is not ConstraintSystemStatus.OVERCONSTRAINED


def test_slot_dimensioned_is_well():
    src = SLOT + FIX_SLOT
    assert diagnose_sketch(_sketch(src)) is ConstraintSystemStatus.WELL_CONSTRAINED
    got = _solve(src)
    assert got.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert entity_dof(_sketch(src)).total_dof == 0


def test_shared_object_arc_end_is_well():
    src = """\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    A1 = sk.arc(O, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    D = sk.point(20.0 * mm, 10.0 * mm, name='D')
    L = sk.line(A1.end, D)
    sk.constrain(sk.fixed_point(O), sk.radius(A1) == 10.0 * mm,
                 sk.tangent(L, A1), sk.length(L) == 20.0 * mm)
"""
    assert diagnose_sketch(_sketch(src)) is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _solve(src).system_status is ConstraintSystemStatus.WELL_CONSTRAINED


def test_solve_rows_keep_the_distance_residual():
    from kenforma.solver.solver import ConstraintSolver as CS
    sk = _sketch(TANGENT)
    solver = CS(SolverConfig(verbose=False))
    reg = solver._build_variable_registry(sk)
    tangent = next(c for c in sk.constraints if c.kind == 'tangent')
    solve_row = ConstraintBuilder(reg, sk).build(tangent)
    rank_row = ConstraintBuilder(reg, sk, rank_rows=True).build(tangent)
    assert len(solve_row) == len(rank_row) == 1
    assert 'sqrt' not in str(solve_row[0])
    assert 'sqrt' in str(rank_row[0])
    # Same zero set: the drawn Tangent Arc is exactly tangent, so the
    # contact row is 0 there; nudge the centre and it is not.
    syms = reg.symbol_dict()
    at = {syms[v.name]: v.value for v in reg.all_vars}
    assert abs(float(rank_row[0].subs(at))) < 1e-12
    cx = next(v for v in reg.all_vars if v.name == 'C_x')
    at[syms['C_x']] = cx.value + 1e-3
    assert abs(float(rank_row[0].subs(at))) > 5e-4


def test_coordinate_touch_without_link_keeps_distance_residual():
    src = """\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    line = sk.line(A, B)
    C = sk.point(20.0 * mm, 10.0 * mm, name='C')
    A1 = sk.arc(C, 10.0 * mm, -90.0 * degree, 90.0 * degree, name='A1')
    sk.constrain(sk.tangent(line, A1))
"""
    sk = _sketch(src)
    builder = ConstraintBuilder.__new__(ConstraintBuilder)
    arc = next(iter(sk._arcs.values()))
    line = next(iter(sk._lines.values()))
    builder._sketch = sk
    builder._coinc_adj = {}
    builder._chain_fixed = object()
    assert ConstraintBuilder._arc_line_shared_end(builder, arc, line) is None


def test_snap_line_from_tangent_arc_end_keeps_its_links():
    """Repro: Tangent Arc, then a line snapped to the arc end.

    On main the link check calls the candidate OVERCONSTRAINED and the
    UI writes two fresh points with no coincident and no horizontal.
    """
    from kenforma.ui.sketch_constraint import overlay_entities
    from kenforma.ui.sketch_draw import SketchStroke
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_snap import (
        apply_snapped_stroke, check_snap_link, set_link_check,
        snap_target_at)

    source = TANGENT + "    return sk\n"
    plane = place_on_standard('xy')
    set_link_check(None)
    try:
        entities = overlay_entities(source, plane)
        target = snap_target_at((0.030, 0.015), entities, px_per_m=1000.0)
        assert target is not None and target.point_name == 'A1.end'
        stroke = SketchStroke('line', target.uv, (0.045, target.uv[1]))
        edit = apply_snapped_stroke(
            source, plane, stroke, target, None, link=True)
        assert 'sk.line(A1.end, ' in edit.text
        got = check_snap_link(edit.text, plane, budget_s=10.0)
        assert got.linked is True
        assert got.overdefined is False
    finally:
        set_link_check(None)
