"""Tests for Wave B PR B2/3: lazy sympy import on kenforma.part and kenforma.runner."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_probe(code: str) -> str:
    proc = subprocess.run(
        [sys.executable, '-c', code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f'Probe failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}'
    return proc.stdout.strip()


def test_import_kenforma_part_does_not_load_sympy() -> None:
    out = _run_probe(
        "import sys, kenforma.part\n"
        "assert 'sympy' not in sys.modules, 'sympy was eagerly imported by kenforma.part'\n"
        "print('PART_NO_SYMPY_OK')\n"
    )
    assert out == 'PART_NO_SYMPY_OK'


def test_import_kenforma_runner_does_not_load_sympy() -> None:
    out = _run_probe(
        "import sys, kenforma.runner\n"
        "assert 'sympy' not in sys.modules, 'sympy was eagerly imported by kenforma.runner'\n"
        "print('RUNNER_NO_SYMPY_OK')\n"
    )
    assert out == 'RUNNER_NO_SYMPY_OK'


def test_solver_package_lazy_loads_sympy_and_solves_constrained_sketch() -> None:
    out = _run_probe(
        "import sys, kenforma.solver as ks\n"
        "assert ks.SolverConfig().tol > 0\n"
        "assert 'sympy' not in sys.modules, 'sympy was eagerly imported by kenforma.solver config'\n"
        "from kenforma.sketch import Sketch, SketchPlane\n"
        "from kenforma.units import UnitSystem, mm\n"
        "sk = Sketch(plane=SketchPlane.XY, units=UnitSystem('mm', 'degree'))\n"
        "a = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
        "b = sk.point(12.0 * mm, 3.0 * mm, name='B')\n"
        "line = sk.line(a, b)\n"
        "sk.constrain(sk.fixed_point(a), sk.horizontal(line), sk.length(line) == 25.0 * mm)\n"
        "res = ks.ConstraintSolver().solve(sk)\n"
        "assert res.converged, res.summary()\n"
        "assert 'sympy' in sys.modules\n"
        "bx, by = res.positions['B']\n"
        "assert abs(bx - 0.025) < 1e-6 and abs(by) < 1e-6\n"
        "print('SOLVE_OK')\n"
    )
    assert out == 'SOLVE_OK'


def test_solver_all_lazy_exports_resolve_cleanly() -> None:
    import kenforma.solver as ks

    for name in ks.__all__:
        assert getattr(ks, name) is not None
    with pytest.raises(AttributeError):
        _ = ks.nonexistent_solver_symbol_xyz
