"""A fillet on an edge no longer on the solid refuses, never crashes.

``Contour(edge)`` is 0 for an edge that no longer bounds the solid, and
``NbEdges(0)`` reads out of bounds (SIGSEGV). The plain-fillet
``tangent_chain`` read-backs and the two-radius tangent check go through
``fillet_contour_n_edges`` and refuse with a typed sentence instead.
Each case runs in its own interpreter so a crash shows as a failure,
not a dead test worker.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip('OCC.Core', reason='pythonocc-core required')
pytestmark = pytest.mark.occ

ROOT = Path(__file__).resolve().parents[1]
EDGE = 'Box.top.edge_0'
CONSUMED = (
    f"'F2': '{EDGE}' is not an edge on the solid now. "
    f"Fillet a different edge, or apply this fillet before any "
    f"other fillet or chamfer on the same edge."
)

_SCRIPT = r'''
import sys
sys.path.insert(0, {root!r})
from tests.test_fillet_two_radius_occ import _cube, _evaluate
from kenforma.export.step import FeatureBuildError
from kenforma.units import mm
E = {edge!r}
p = _cube()
{first}
{second}
try:
    _evaluate(p)
except FeatureBuildError as exc:
    print('REFUSE ' + str(exc))
else:
    print('BUILT')
'''

PLAIN = "p.fillet([E], radius=2 * mm, name='F1')"
TWO = "p.fillet([E], radius=(2 * mm, 4 * mm), name='F1')"
CASES = {
    'plain-then-chain-false': (
        PLAIN, "p.fillet([E], radius=2 * mm, name='F2', tangent_chain=False)"),
    'plain-then-chain-true': (
        PLAIN, "p.fillet([E], radius=2 * mm, name='F2', tangent_chain=True)"),
    'plain-then-two-radius': (
        PLAIN, "p.fillet([E], radius=(2 * mm, 4 * mm), name='F2')"),
    'two-radius-then-two-radius': (
        TWO, "p.fillet([E], radius=(2 * mm, 4 * mm), name='F2')"),
    'two-radius-then-chain-false': (
        TWO, "p.fillet([E], radius=2 * mm, name='F2', tangent_chain=False)"),
}


def _run(first: str, second: str) -> subprocess.CompletedProcess:
    code = _SCRIPT.format(root=str(ROOT), edge=EDGE, first=first,
                          second=second)
    return subprocess.run([sys.executable, '-c', code], cwd=ROOT,
                          capture_output=True, text=True, timeout=240)


@pytest.mark.parametrize('case', sorted(CASES))
def test_consumed_edge_refuses_without_crashing(case):
    first, second = CASES[case]
    proc = _run(first, second)
    assert proc.returncode == 0, (proc.returncode, proc.stderr[-800:])
    assert proc.stdout.strip().splitlines()[-1] == 'REFUSE ' + CONSUMED


def test_a_live_edge_still_builds_after_a_neighbouring_fillet():
    proc = _run(PLAIN, "p.fillet(['Box.top.edge_1'], radius=2 * mm, name='F2')")
    assert proc.returncode == 0, (proc.returncode, proc.stderr[-800:])
    assert proc.stdout.strip().splitlines()[-1] == 'BUILT'
