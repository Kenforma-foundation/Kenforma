"""
kenforma.solver.hierarchical
============================
AIDL-style hierarchical solve loop behind Kenforma sketch residuals.

Jones et al., *A Solver-Aided Hierarchical Language for LLM-Driven
CAD Design* (arXiv:2502.09819 / CGF 2025), Appendix B: solve a
structure tree post-order, then iteratively deepen — first child
translations, then all child parameters — using an iterated Newton
solver based on SolveSpace (Westhues 2022).

Kenforma sketches are flat at solve time. Structure-tree DSL emit
lives in ``kenforma.solver.aidl`` — this file does not emit.
This module synthesises the same loop from the existing residual
graph:

1. **Groups** — connected components of the constraint-variable
   graph, the SolveSpace grouping.
2. **Layers** — constraint kinds ordered local-first (coincident
   before parallel before equal/distance), the post-order walk.
3. **Iterative deepening** — if a later layer fails with earlier
   variables frozen, unfreeze point translations, then every
   remaining parameter, re-adding earlier residuals as AIDL does
   when a parent constraint has to move a child.

Residuals still come from ``ConstraintBuilder``. This file does
not invent new constraint equations and does not emit AIDL.
"""

from __future__ import annotations

import logging
import math
import threading
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Iterable, Optional, Sequence

import numpy as np
import sympy as sp

from kenforma.solver.config import ConstraintSystemStatus, SolverConfig
from kenforma.solver.constraints import (
    _COLLINEAR_EPS2,
    constraint_line_pair_ids,
)
from kenforma.solver.pcg import PCGSolver
from kenforma.solver.reduction import SympyReducer
from kenforma.solver.scaling import symbolic_meets_tol
from kenforma.solver.variational import VariationalSystem

if TYPE_CHECKING:
    from kenforma.sketch import ConstraintExpr
    from kenforma.solver.variables import VariableRegistry


# Local first, metric last — AIDL post-order on a flat sketch.
# coincident / fixed_point are the "children"; equal / distance
# are the "parent" constraints that may need deepening.
_LAYER: dict[str, int] = {
    'fixed_point':   0,
    'coincident':    0,
    'pierce':        0,
    'merge':         0,
    'horizontal':    1,
    'vertical':      1,
    'midpoint':      1,
    'concentric':    1,
    'parallel':      2,
    'collinear':     2,
    'perpendicular': 2,
    'angle':         2,
    'start_angle':   2,
    'sweep_angle':   2,
    'equal':         3,
    'equal_curve_length': 3,
    'distance':      3,
    'length':        3,
    'path_length':   3,
    'arc_length':    3,
    'length_ratio':  3,
    'length_difference': 3,
    'radius':        3,
    'arc_equal_radius': 3,
    'arc_end_angle': 2,
    'symmetric':     4,
    'horizontally_symmetric': 4,
    'vertically_symmetric': 4,
    'tangent':       4,
    'curvature':     4,
    'on_curve':      4,
    'on_parabola':   4,
    'above':         4,
    'left_of':       4,
    'taller':        4,
    'inside':        4,
    'centered':      4,
}

_LAYER_NAME = {
    0: 'coincident',
    1: 'linear',
    2: 'orientation',
    3: 'metric',
    4: 'rest',
}

DEEPENING_STAGES = ('local', 'translate', 'geometric')

#: Deterministic hierarchical work for one process. Test-only
#: counters: module-global and unlocked. Tests reset this around an
#: N-distinct-file assembly open. ``subset_solves`` is the numeric
#: ``solve_residual_subset`` count; ``rank_calls`` is
#: :func:`ranked_aliased_status`. Neither is a wall-clock.
_WORK: dict[str, int] = {
    'subset_solves': 0,
    'rank_calls': 0,
}


def last_hierarchical_work() -> dict[str, int]:
    """A copy of the hierarchical work counters since the last reset."""
    return dict(_WORK)


def reset_hierarchical_work() -> None:
    """Zero the hierarchical work counters. Tests call this first."""
    _WORK['subset_solves'] = 0
    _WORK['rank_calls'] = 0


def layer_of(kind: str) -> int:
    """Post-order layer for a constraint kind. Unknown kinds are last."""
    return _LAYER.get(kind, 4)


def layer_name(kind: str) -> str:
    return _LAYER_NAME[layer_of(kind)]


def is_translation_var(name: str) -> bool:
    """Point coordinates — AIDL's 'translation frame' on a flat sketch."""
    return name.endswith('_x') or name.endswith('_y')


class DiagnosisStopped(Exception):
    """The Jacobian build stopped between rows or between phases.

    ``rows_finished`` is how many rows were compiled before the clock
    returned true. The check runs before the next row starts, so a row
    that has started is finished. A started SVD is not this path.
    """

    def __init__(
        self,
        rows_finished: int,
        *,
        findings=(),
        constraints_processed: int | None = None,
    ):
        self.rows_finished = int(rows_finished)
        self.findings = tuple(findings)
        if constraints_processed is None:
            self.constraints_processed = self.rows_finished
            unit = 'row'
            count = self.rows_finished
        else:
            self.constraints_processed = int(constraints_processed)
            unit = 'constraint'
            count = self.constraints_processed
        super().__init__(
            f'Jacobian build stopped after {count} {unit}(s)'
        )


# ``threadpoolctl`` changes the process-wide BLAS pool, and entering
# that change from two threads at once is not safe. The lock makes the
# set/restore pair safe to call from a worker thread. The cap is still
# process-wide while the factorisation runs; that is acceptable because
# the section is only the SVD or QR, the lambdify loop does not take
# it, and ``solve`` does not take it. The lock restores the previous
# limit before another diagnosis proceeds.
_BLAS_LOCK = threading.RLock()


_THREADPOOLCTL_MISSING_LOGGED = False


def _threadpool_limits():
    """``threadpoolctl.threadpool_limits``, or None when it is not installed.

    The import is local so importing the solver does not import
    ``threadpoolctl``, and a test that patches the attribute on the
    module sees its patch. setup.py and the occ-gate 8.0.1 lock list
    ``threadpoolctl``; an env built without it (a bare conda env, a
    PYTHONPATH run) must still diagnose, so a missing module is not an
    error. It is logged once at debug level.
    """
    global _THREADPOOLCTL_MISSING_LOGGED
    try:
        from threadpoolctl import threadpool_limits
    except ImportError:
        if not _THREADPOOLCTL_MISSING_LOGGED:
            _THREADPOOLCTL_MISSING_LOGGED = True
            logging.getLogger('kenforma.solver').debug(
                'threadpoolctl is not installed; DOF factorisation runs '
                'with the default BLAS thread count'
            )
        return None
    return threadpool_limits


@contextmanager
def _single_thread_blas():
    """Pin BLAS to one thread around one factorisation.

    Without ``threadpoolctl`` this is a no-op: the SVD or QR runs with
    the default BLAS thread count and gives the same result, only the
    timing differs. Nested entries share the lock.
    """
    with _BLAS_LOCK:
        limits = _threadpool_limits()
        with limits(limits=1) if limits is not None else nullcontext():
            yield


# Same numpy modules the variational lambdify uses, so ``Abs`` and
# ``sqrt`` in inequality hinges evaluate instead of falling through.
_NP_MODULES = [
    'numpy',
    {'sqrt': np.sqrt, 'Abs': np.abs, 'tan': np.tan, 'cos': np.cos, 'sin': np.sin},
]


def _as_float(value) -> float:
    """One Jacobian or residual entry. Non-finite or non-numeric → 0."""
    try:
        array = np.asarray(value)
        if array.shape != ():
            if array.size == 0:
                return 0.0
            array = np.reshape(array, -1)[0]
        number = float(array)
    except (TypeError, ValueError):
        return 0.0
    if not np.isfinite(number):
        return 0.0
    return number


def _fast_subs(expr, values: dict):
    """Substitute ``values`` via ``free_symbols``-filtered ``xreplace``.

    Avoids SymPy's O(|values| * |expr|) full-dict ``.subs()`` walk and
    ``is_same`` canonicalization when ``values`` holds every variable in a
    sketch while ``expr`` references only a handful of symbols.
    """
    if not values or not hasattr(expr, 'free_symbols'):
        return expr
    free = expr.free_symbols
    if not free:
        return expr
    if len(free) < len(values):
        sub = {s: values[s] for s in free if s in values}
    else:
        sub = {s: values[s] for s in values if s in free}
    if not sub:
        return expr
    if hasattr(expr, 'xreplace'):
        return expr.xreplace(sub)
    return expr.subs(sub)


def _sympy_jacobian_row(
    expr,
    free,
    values: dict,
) -> tuple[np.ndarray, float, bool]:
    """One row the way ``solve`` on main ranks it.

    A cell that cannot be evaluated is 0. A value that cannot be
    evaluated leaves the third flag false: the row stays active,
    which is what main's ``residual_is_inactive`` does on
    ``TypeError`` or ``ValueError``.
    """
    row = np.zeros(len(free), dtype=float)
    value_ok = True
    try:
        numeric = _fast_subs(expr, values)
        value = float(numeric)
        if not np.isfinite(value):
            value = 0.0
    except (TypeError, ValueError):
        value = 0.0
        value_ok = False
    for column, var in enumerate(free):
        try:
            deriv = sp.diff(expr, var.sym)
            row[column] = _eval_float(_fast_subs(deriv, values))
        except (TypeError, ValueError, ZeroDivisionError):
            row[column] = 0.0
    return row, value, value_ok


def _compiled_row_finite(raw) -> bool:
    """True when every compiled entry is a finite float."""
    items = raw if isinstance(raw, tuple) else (raw,)
    for item in items:
        try:
            array = np.asarray(item)
            if array.shape != ():
                if array.size == 0:
                    return False
                array = np.reshape(array, -1)[0]
            number = float(array)
        except (TypeError, ValueError):
            return False
        if not np.isfinite(number):
            return False
    return True


def _evaluate_jacobian_rows(
    residuals:     Sequence,
    var_reg:       'VariableRegistry',
    substitutions: Optional[dict] = None,
    *,
    should_stop:   Optional[Callable[[], bool]] = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per-row Jacobian, residual values, and an evaluated mask.

    Each row is differentiated over that row's own symbols and compiled
    with ``lambdify``, one function per row. There is no cache keyed by
    constraint kind, and this loop does not pin BLAS. A row whose
    compile or value is non-finite falls back to the sympy cell
    evaluation ``solve`` on main uses, and a value that still cannot
    be evaluated stays active (the mask entry is false). Treating that
    row as an inactive zero is what made ``solve`` disagree with main.

    ``should_stop`` is checked after setup and before every row after
    the first. A true result raises :class:`DiagnosisStopped` and does
    not start that row. :func:`kenforma.solver.entity_dof` catches that
    and returns a partial report; it does not raise to the caller.
    """
    free = list(var_reg.free_vars)
    rows = list(residuals)
    jacobian = np.zeros((len(rows), len(free)), dtype=float)
    row_values = np.zeros(len(rows), dtype=float)
    evaluated = np.ones(len(rows), dtype=bool)
    if not rows:
        return jacobian, row_values, evaluated

    fixed_subs = dict(var_reg.substitution_dict())
    if substitutions:
        fixed_subs.update(substitutions)
    values = var_reg.full_substitution_dict()
    if not free:
        # A violated constant is still a row. Dropping it because the
        # Jacobian has no columns would hide an over-constrained system.
        if should_stop is not None and should_stop():
            raise DiagnosisStopped(0)
        for i, residual in enumerate(rows):
            if i > 0 and should_stop is not None and should_stop():
                raise DiagnosisStopped(i)
            expr = _fast_subs(residual, fixed_subs)
            _row, value, value_ok = _sympy_jacobian_row(expr, free, values)
            row_values[i] = value
            evaluated[i] = value_ok
        return jacobian, row_values, evaluated

    # Between the setup phase and the first row.
    if should_stop is not None and should_stop():
        raise DiagnosisStopped(0)
    for i, residual in enumerate(rows):
        if i > 0 and should_stop is not None and should_stop():
            raise DiagnosisStopped(i)
        expr = _fast_subs(residual, fixed_subs)
        if residual_is_trivial(expr):
            continue
        closed = _collinear_closed_form_row(expr, free, values)
        if closed is not None:
            jacobian[i], row_values[i], evaluated[i] = closed
            continue
        symbols = getattr(expr, 'free_symbols', None) or set()
        relevant = [
            (column, var) for column, var in enumerate(free)
            if var.sym in symbols
        ]
        if not relevant:
            _row, value, value_ok = _sympy_jacobian_row(expr, free, values)
            row_values[i] = value
            evaluated[i] = value_ok
            continue
        syms = [var.sym for _column, var in relevant]
        grads = [sp.diff(expr, sym) for sym in syms]
        compiled_ok = False
        try:
            compiled = sp.lambdify(syms, (expr, *grads), modules=_NP_MODULES)
            with np.errstate(divide='ignore', invalid='ignore'):
                raw = compiled(*(var.value for _column, var in relevant))
            compiled_ok = _compiled_row_finite(raw)
        except (TypeError, ValueError, ZeroDivisionError, NameError,
                SyntaxError, FloatingPointError):
            compiled_ok = False
        if not compiled_ok:
            fallback, value, value_ok = _sympy_jacobian_row(expr, free, values)
            jacobian[i] = fallback
            row_values[i] = value
            evaluated[i] = value_ok
            continue
        if not isinstance(raw, tuple):
            raw = (raw,)
        row_values[i] = _as_float(raw[0])
        for slot, (column, _var) in enumerate(relevant):
            if slot + 1 < len(raw):
                jacobian[i, column] = _as_float(raw[slot + 1])
    return jacobian, row_values, evaluated


def constraint_jacobian(
    residuals:     Sequence,
    var_reg:       'VariableRegistry',
    substitutions: Optional[dict] = None,
    *,
    should_stop:   Optional[Callable[[], bool]] = None,
) -> np.ndarray:
    """Numeric Jacobian of ``residuals`` vs currently free variables.

    Rows are residuals, columns are ``var_reg.free_vars`` in registry
    order. Fixed symbols are substituted first. Empty systems are a
    zero-size matrix (0×n or m×0), not ``None``. Each row is compiled
    on its own symbols. ``should_stop`` is checked between rows and
    between the setup phase and the first row.
    """
    jacobian, _values, _evaluated = _evaluate_jacobian_rows(
        residuals, var_reg, substitutions, should_stop=should_stop,
    )
    return jacobian


def _jacobian_rank_of(
    jacobian: np.ndarray,
    tol:      Optional[float] = None,
) -> int:
    """SVD rank. Empty → 0. Non-finite → ``-1``."""
    if jacobian.size == 0:
        return 0
    if not np.isfinite(jacobian).all():
        return -1
    if tol is None:
        return int(np.linalg.matrix_rank(jacobian))
    return int(np.linalg.matrix_rank(jacobian, tol=tol))


def _uses_collinear_eps2(expr) -> bool:
    if not hasattr(expr, 'atoms'):
        return False
    for atom in expr.atoms(sp.Number):
        try:
            if float(atom) == _COLLINEAR_EPS2:
                return True
        except (TypeError, ValueError, OverflowError):
            continue
    return False


def _subs_float(expr, values) -> float:
    """Evaluate a closed-form cell. Non-numeric → 0."""
    try:
        numeric = _fast_subs(expr, values)
        return _as_float(numeric)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def _collinear_closed_form_row(expr, free, values):
    """Closed-form J for option-A collinear rows. Residual values unchanged.

    Direction: ``∇atan2(y, x) = (x ∇y − y ∇x) / (x² + y²)`` with
    polynomial ``∇cross`` and ``∇dot``. Distance: quotient rule on
    ``cross(dA, C−A) / sqrt(|dA|² + ε²)``. Not finite difference.
    """
    if not hasattr(expr, 'func'):
        return None
    if expr.func is sp.atan2:
        return _atan2_closed_form_row(expr, free, values)
    if _uses_collinear_eps2(expr):
        return _online_closed_form_row(expr, free, values)
    return None


def _atan2_closed_form_row(expr, free, values):
    y, x = expr.args
    y_val = _subs_float(y, values)
    x_val = _subs_float(x, values)
    denom = x_val * x_val + y_val * y_val
    value = math.atan2(y_val, x_val)
    row = np.zeros(len(free), dtype=float)
    present = expr.free_symbols if hasattr(expr, 'free_symbols') else set()
    for column, var in enumerate(free):
        if var.sym not in present:
            continue
        dy = _subs_float(sp.diff(y, var.sym), values)
        dx = _subs_float(sp.diff(x, var.sym), values)
        if denom == 0.0:
            row[column] = 0.0
        else:
            row[column] = (x_val * dy - y_val * dx) / denom
    return row, value, True


def _online_closed_form_row(expr, free, values):
    half = sp.Rational(1, 2)
    n_a = None
    for atom in sp.preorder_traversal(expr):
        if getattr(atom, 'func', None) is not sp.Pow:
            continue
        if atom.exp in (half, -half):
            n_a = sp.sqrt(atom.base)
            break
    if n_a is None:
        return None
    num = sp.together(expr * n_a)
    n_a_val = _subs_float(n_a, values)
    num_val = _subs_float(num, values)
    value = 0.0 if n_a_val == 0.0 else num_val / n_a_val
    row = np.zeros(len(free), dtype=float)
    present = expr.free_symbols if hasattr(expr, 'free_symbols') else set()
    n_a_sq = n_a_val * n_a_val
    for column, var in enumerate(free):
        if var.sym not in present:
            continue
        dnum = _subs_float(sp.diff(num, var.sym), values)
        dna = _subs_float(sp.diff(n_a, var.sym), values)
        if n_a_sq == 0.0:
            row[column] = 0.0
        else:
            row[column] = (dnum * n_a_val - num_val * dna) / n_a_sq
    return row, value, True


# Authored-position regularisation (#2530, Lead 2 round 1).
# ``diagnose`` / ``diagnose_sketch`` expand a vanished PSD
# squared-form equality to its Hessian factors and treat an
# indefinite Hessian as one row. They do not perturb. ``entity_dof``
# may re-rank an OVER reading at a nudged point only when the
# authored Jacobian is singular (a kept vanished-gradient row,
# or rank-deficient in both directions) *and* a re-solve from
# that seed converges; otherwise it keeps the unperturbed
# Hessian reading. A non-singular OVER (0.1 mm-off rectangle
# plus an extra length) never takes the nudge, so findings
# match main at the diagnosis point. ``solve`` ranks the
# unregularised authored / solved point. Rank can therefore
# differ across ``solve``, ``diagnose``, and ``entity_dof``
# (parity follow-up).
# Near a root, a 1 nm offset can leave the Hessian branch (gradient
# survives the rank cut) and read one extra DOF; exact snaps are
# the covered case.
_SQUARED_FORM_PERTURB_REL = 1e-6
# Polish needs a seed that leaves the vanished-gradient well.
# 1 % of the box (10 µm on the 1 mm floor) is enough for Newton
# to see 2Δ on a squared-form row.
_SQUARED_FORM_POLISH_REL = 1e-2
_SQUARED_FORM_PERTURB_FLOOR_M = 1e-3
_SQUARED_FORM_HESSIAN_TOL = 1e-9
# Relative residual cut, times span². Scale-aware so a 1 µm sketch
# is not judged by an absolute 1e-8 m².
_SQUARED_FORM_AT_ROOT = 1e-8


def _residual_is_inequality_hinge(residual) -> bool:
    """True when ``residual`` is a ``max(0, ·)`` hinge (``Abs``)."""
    atoms = getattr(residual, 'atoms', None)
    if atoms is None:
        return False
    try:
        return bool(atoms(sp.Abs))
    except (TypeError, ValueError):
        return False


def _hessian_factor_rows(residual, var_reg) -> np.ndarray:
    """Rows of ∇²r when ∇r vanished.

    A semidefinite Hessian expands to its independent factor rows
    (``(Δx)² + (Δy)²`` at ``Δ = 0`` is the two linear factors of
    coincident). An indefinite Hessian (``|d1|² − |d2|²``, or
    ``(Δ)² − t²`` with free ``t``) is one row — the dominant
    eigenvector — so the equality is not over-counted. A
    numerically zero Hessian is empty.
    """
    free = list(var_reg.free_vars)
    n = len(free)
    if n == 0 or residual is None:
        return np.zeros((0, n))
    values = var_reg.full_substitution_dict()
    symbols = getattr(residual, 'free_symbols', None) or set()
    hess = np.zeros((n, n), dtype=float)
    try:
        for i, vi in enumerate(free):
            if vi.sym not in symbols:
                continue
            first = sp.diff(residual, vi.sym)
            for j, vj in enumerate(free):
                if j < i:
                    continue
                hij = _eval_float(_fast_subs(sp.diff(first, vj.sym), values))
                hess[i, j] = hess[j, i] = hij
    except (TypeError, ValueError, ZeroDivisionError):
        return np.zeros((0, n))
    if not np.isfinite(hess).all():
        return np.zeros((0, n))
    if not np.any(np.abs(hess) > _SQUARED_FORM_HESSIAN_TOL):
        return np.zeros((0, n))
    try:
        evals, evecs = np.linalg.eigh(hess)
    except np.linalg.LinAlgError:
        return np.zeros((0, n))
    if evals.size == 0 or not np.isfinite(evals).all():
        return np.zeros((0, n))
    peak = float(np.max(np.abs(evals)))
    cut = _SQUARED_FORM_HESSIAN_TOL * max(peak, 1.0)
    keep = np.abs(evals) > cut
    nonzero = evals[keep]
    if nonzero.size == 0:
        return np.zeros((0, n))
    if not (np.all(nonzero > 0.0) or np.all(nonzero < 0.0)):
        index = int(np.argmax(np.abs(evals)))
        return np.array(evecs[:, index].T.reshape(1, -1), dtype=float, copy=True)
    return np.array(evecs[:, keep].T, dtype=float, copy=True)


def _as_row_vector(row, n_free: int) -> np.ndarray:
    """Length-``n_free`` float row. Empty input is zeros."""
    if row is None or not getattr(row, 'size', 0):
        return np.zeros(n_free, dtype=float)
    flat = np.asarray(row, dtype=float).reshape(-1)
    if flat.size >= n_free:
        return flat[:n_free].copy()
    out = np.zeros(n_free, dtype=float)
    out[:flat.size] = flat
    return out


def _sketch_span_m(var_reg) -> float:
    """Coordinate span of free values, floored at 1 mm of collapsed box."""
    values = [float(var.value) for var in var_reg.free_vars]
    if not values:
        return _SQUARED_FORM_PERTURB_FLOOR_M
    span = max(max(abs(v) for v in values), max(values) - min(values), 0.0)
    return max(span, _SQUARED_FORM_PERTURB_FLOOR_M)


def _root_cut(var_reg) -> float:
    """|r| at-root cut, ``1e-8`` of the sketch-box area."""
    span = _sketch_span_m(var_reg)
    return _SQUARED_FORM_AT_ROOT * max(span * span, 1e-24)


def _dependent_rows_unsatisfied(jacobian, values, cut: float) -> bool:
    """True when a left-nullspace row is itself above ``cut``.

    A satisfied redundancy (H+H+parallel; H+V+perpendicular) keeps
    OVER even when some other dimension is still open. The flat
    3-4-5 has unsatisfied lengths in that space, so it can re-rank.
    """
    factor = _factor_jacobian(np.asarray(jacobian, dtype=float))
    if factor.rank < 0:
        return False
    residual = np.asarray(values, dtype=float).reshape(-1)
    for index in _redundant_row_indices(factor.left_nullspace):
        if index < residual.size and abs(float(residual[index])) > cut:
            return True
    return False


def _collect_regularized_rows(
    pairs,
    var_reg,
    jacobian: np.ndarray,
    row_values: np.ndarray,
    evaluated: np.ndarray,
    *,
    regularize: bool,
    root_cut: float,
):
    """Active rows, values, and the vanished-gradient singular flag.

    Inequality hinges that vanish stay dropped. A vanished PSD
    squared-form equality at a root expands to its Hessian factors.
    An indefinite Hessian is one row. A vanished gradient whose |r|
    is still above ``root_cut`` is kept as that one row, not expanded
    as coincident, and flagged so ``entity_dof`` may nudge. A
    vanished gradient with |r| > 1e-12 is not inactive
    (``_numeric_row_inactive``) and stays an ordinary row.
    """
    n_free = len(var_reg.free_vars)
    active = []
    rows = []
    values = []
    needs_perturb = False
    for index, item in enumerate(pairs):
        expr = item[0]
        residual = item[1]
        row_index = item[2] if len(item) > 2 else 0
        if residual_is_trivial(residual):
            continue
        if index < len(evaluated) and not bool(evaluated[index]):
            active.append((expr, residual, row_index))
            rows.append(_as_row_vector(
                jacobian[index] if jacobian.shape[0] else None, n_free,
            ))
            values.append(float(row_values[index]) if row_values.size else 0.0)
            continue
        row = jacobian[index] if jacobian.shape[0] else jacobian
        value = float(row_values[index]) if row_values.size else 0.0
        if not _numeric_row_inactive(value, row):
            active.append((expr, residual, row_index))
            rows.append(_as_row_vector(row, n_free))
            values.append(value)
            continue
        if _residual_is_inequality_hinge(residual):
            continue
        if not regularize:
            continue
        if abs(value) <= root_cut:
            extra = _hessian_factor_rows(residual, var_reg)
            if extra.size:
                for extra_row in extra:
                    active.append((expr, residual, row_index))
                    rows.append(_as_row_vector(extra_row, n_free))
                    values.append(0.0)
                continue
        needs_perturb = True
        active.append((expr, residual, row_index))
        rows.append(_as_row_vector(row, n_free))
        values.append(value)
    if rows:
        jac = np.vstack(rows)
    else:
        jac = np.zeros((0, n_free), dtype=float)
    return active, jac, np.asarray(values, dtype=float), needs_perturb


def _perturb_free_vars(var_reg, rel: Optional[float] = None) -> list[float]:
    """Nudge free values by a fixed-norm step scaled to the sketch box.

    The direction has distinct components so coincident points split.
    The Euclidean step is ``rel`` of the coordinate span, floored
    at 1 mm of span so a collapsed sketch still leaves the origin.
    Rank sampling uses ``1e-6``; polish uses ``1e-2`` so a squared-
    form row has a usable gradient.
    """
    free = list(var_reg.free_vars)
    saved = [float(var.value) for var in free]
    if not saved:
        return saved
    if rel is None:
        rel = _SQUARED_FORM_PERTURB_REL
    step = float(rel) * _sketch_span_m(var_reg)
    raw = np.array([1.0 + 0.37 * index for index in range(len(saved))], dtype=float)
    norm = float(np.linalg.norm(raw))
    if norm == 0.0:
        return saved
    direction = raw / norm
    for var, prior, component in zip(free, saved, direction):
        var.value = prior + step * float(component)
    return saved


def _restore_free_vars(var_reg, saved) -> None:
    for var, value in zip(var_reg.free_vars, saved):
        var.value = value


def _snapshot_var_state(var_reg) -> list[tuple[str, float, bool]]:
    return [(var.name, float(var.value), bool(var.fixed)) for var in var_reg.all_vars]


def _restore_var_state(var_reg, snapshot) -> None:
    by_name = {name: (value, fixed) for name, value, fixed in snapshot}
    for var in var_reg.all_vars:
        item = by_name.get(var.name)
        if item is None:
            continue
        var.value, var.fixed = item


def _try_converge_from_current(residuals, var_reg) -> bool:
    """Variational polish from the current seed. True if metre+relative meet ``tol``.

    Mutates ``var_reg`` (values and reducer pins). The caller snapshots.
    A conflicting system that reduces away every residual, or a polish
    that stays above ``tol``, is False — the flat least-squares point
    of an impossible triangle must not be read as WELL. Inner accept
    is RMS first; the L^k gate runs only when RMS already looks solved.
    """
    if not residuals:
        return True
    config = SolverConfig()
    try:
        reduction = SympyReducer(config).reduce(list(residuals), var_reg)
        pin_eliminated_variables(var_reg, reduction.substitutions)
        if not reduction.residuals:
            return not bool(reduction.is_overconstrained)
        system = VariationalSystem(
            residuals=reduction.residuals,
            var_reg=var_reg,
            substitutions=reduction.substitutions,
            config=config,
        )
        x0 = var_reg.initial_values()
        if len(x0) == 0:
            return symbolic_meets_tol(residuals, var_reg, config.tol)
        x_sol, _history, _n_iter = PCGSolver(system, config).solve(x0)
        var_reg.update_from_vector(x_sol)
        apply_substitutions(var_reg, reduction.substitutions)
        # Inner accept: RMS first. The L^k gate is only needed
        # when unscaled RMS already looks solved (#3311).
        if float(system.rms_residual(x_sol)) >= config.tol:
            return False
        return symbolic_meets_tol(residuals, var_reg, config.tol)
    except (TypeError, ValueError, np.linalg.LinAlgError, ZeroDivisionError):
        return False


def _regularized_diagnosis_jacobian(
    labeled,
    var_reg,
    *,
    should_stop=None,
    regularize: bool = False,
    perturb: bool = False,
):
    """Jacobian used by ``diagnose`` / ``entity_dof``.

    ``regularize`` expands vanished PSD squared-form equalities to
    Hessian factors and keeps an indefinite Hessian as one row.
    ``perturb`` (``entity_dof`` only) re-ranks an OVER reading at a
    nudged point when the authored Jacobian is singular *and* a
    re-solve from that seed converges; otherwise the unperturbed
    Hessian reading is kept. Singular means a kept vanished-
    gradient row, or ``rank < n_free`` and ``rank < n_rows``
    (structurally singular). A non-singular OVER never nudges.
    ``diagnose`` leaves ``perturb`` false. ``solve`` leaves both
    false.

    Returns ``(active_triples, jacobian, row_values)`` where each
    triple is ``(expr, residual, build_row_index)``.
    """
    pairs = [
        (item[0], item[1], item[2] if len(item) > 2 else 0)
        for item in labeled
    ]
    residuals = [residual for _expr, residual, _index in pairs]
    from kenforma.solver._analytic_numpy_jacobian import try_evaluate_labeled_jacobian
    if should_stop is not None and should_stop():
        raise DiagnosisStopped(0)
    analytic_res = try_evaluate_labeled_jacobian(pairs, var_reg)
    if analytic_res is not None:
        jacobian, row_values, evaluated = analytic_res
    else:
        jacobian, row_values, evaluated = _evaluate_jacobian_rows(
            residuals, var_reg, should_stop=should_stop,
        )
    root_cut = _root_cut(var_reg)
    active, jac, values, needs_perturb = _collect_regularized_rows(
        pairs, var_reg, jacobian, row_values, evaluated,
        regularize=regularize, root_cut=root_cut,
    )
    two = [(expr, residual) for expr, residual, _index in active]
    jac = alias_parallel_collinear_direction_jacobian(two, jac)
    if not perturb:
        return active, jac, values
    n_free = len(var_reg.free_vars)
    rank = _jacobian_rank_of(jac)
    status = diagnose_constraint_status(n_free, jac.shape[0], rank=rank)
    # Nudge only on singular authored geometry. A vanished-gradient
    # row (3 mm coincident start) or a rank-deficient-both-ways
    # Jacobian (flat 3-4-5, zero-length line) may re-rank. A
    # regular OVER (0.1 mm-off rectangle + extra length) matches
    # main and never polishes. 3-4-10 is singular but the polish
    # does not converge, so OVER is kept.
    singular = needs_perturb or (
        rank >= 0 and rank < n_free and rank < jac.shape[0]
    )
    if (
        not singular
        or status is not ConstraintSystemStatus.OVERCONSTRAINED
    ):
        return active, jac, values
    prior = _snapshot_var_state(var_reg)
    try:
        _perturb_free_vars(var_reg, rel=_SQUARED_FORM_POLISH_REL)
        if not _try_converge_from_current(residuals, var_reg):
            return active, jac, values
        polished = {var.name: float(var.value) for var in var_reg.all_vars}
        _restore_var_state(var_reg, prior)
        for var in var_reg.all_vars:
            if var.name in polished:
                var.value = polished[var.name]
        analytic_res2 = try_evaluate_labeled_jacobian(pairs, var_reg)
        if analytic_res2 is not None:
            jacobian2, row_values2, evaluated2 = analytic_res2
        else:
            jacobian2, row_values2, evaluated2 = _evaluate_jacobian_rows(
                residuals, var_reg, should_stop=should_stop,
            )
        active2, jac2, values2, _needs = _collect_regularized_rows(
            pairs, var_reg, jacobian2, row_values2, evaluated2,
            regularize=regularize, root_cut=_root_cut(var_reg),
        )
        two2 = [(expr, residual) for expr, residual, _index in active2]
        jac2 = alias_parallel_collinear_direction_jacobian(two2, jac2)
        return active2, jac2, values2
    finally:
        _restore_var_state(var_reg, prior)


def alias_parallel_collinear_direction_jacobian(labeled, jacobian) -> np.ndarray:
    """Make parallel and collinear direction rows share one Jacobian.

    #2825's redundancy rule: ``parallel(L1, L2)`` + ``collinear(L1, L2)``
    is one direction constraint written twice. Residual values stay
    option A; only the diagnosis Jacobian of the ``atan2`` row is
    replaced by the parallel row on the same pair.
    """
    if jacobian.size == 0 or not labeled:
        return jacobian
    jacobian = np.array(jacobian, dtype=float, copy=True)
    parallel_row: dict = {}
    collinear_dir_rows: dict = {}
    for index, item in enumerate(labeled):
        expr = item[0]
        residual = item[1]
        pair = constraint_line_pair_ids(expr)
        if pair is None:
            continue
        kind = getattr(expr, 'kind', None)
        if kind == 'parallel':
            parallel_row[pair] = index
        elif (
            kind == 'collinear'
            and hasattr(residual, 'has')
            and residual.has(sp.atan2)
        ):
            collinear_dir_rows.setdefault(pair, []).append(index)
    for pair, col_rows in collinear_dir_rows.items():
        src = parallel_row.get(pair)
        if src is None:
            continue
        for dest in col_rows:
            jacobian[dest] = jacobian[src]
    return jacobian


def ranked_aliased_status(
    labeled,
    var_reg,
    originally_fixed=None,
    *,
    regularize: bool = False,
    perturb: bool = False,
):
    """Status and rank with the S1 alias applied.

    ``solve`` and ``HierarchicalLoop.run`` leave ``regularize`` and
    ``perturb`` false so overlay ``system_status`` is the unregularised
    rank. ``diagnose`` passes ``regularize=True`` (Hessian only).
    ``entity_dof`` passes both true. Rank can differ across those
    three paths.
    """
    _WORK['rank_calls'] += 1
    snapshot = None
    if originally_fixed is not None:
        snapshot = _snapshot_fixed(var_reg)
        for var in var_reg.all_vars:
            var.fixed = var.name in originally_fixed
    active, jacobian, _values = _regularized_diagnosis_jacobian(
        labeled, var_reg, regularize=regularize, perturb=perturb,
    )
    active_pairs = [(expr, residual) for expr, residual, _index in active]
    n_free = len(var_reg.free_vars)
    rank = _jacobian_rank_of(jacobian)
    status = diagnose_constraint_status(n_free, jacobian.shape[0], rank=rank)
    if snapshot is not None:
        _restore_fixed(var_reg, snapshot)
    return status, rank, jacobian, active_pairs


def jacobian_rank(
    residuals:     Sequence,
    var_reg:       'VariableRegistry',
    substitutions: Optional[dict] = None,
    tol:           Optional[float] = None,
) -> int:
    """SVD rank of :func:`constraint_jacobian`. Non-finite → ``-1``."""
    jacobian = constraint_jacobian(residuals, var_reg, substitutions)
    return _jacobian_rank_of(jacobian, tol)


# ``N`` and the left nullspace are orthonormal, so a component that is
# only roundoff sits near 1e-16. An absolute cut (not a tolerance
# rescaled to the projected block, which can be tiny) keeps that from
# counting as a free direction.
_NULLSPACE_ABSOLUTE_TOL = 1e-9


@dataclass(frozen=True)
class _JacobianFactor:
    """One SVD of a residual Jacobian.

    ``rank`` uses the same relative cut as :func:`numpy.linalg.matrix_rank`,
    so the nullity matches :func:`diagnose_residuals`. ``nullspace`` is
    ``N`` (``n×(n−rank)``), an orthonormal basis of the right kernel.
    ``left_nullspace`` is ``U[:, rank:]`` (``m×(m−rank)``). Its column
    count is the redundancy count ``m − rank``. A ``full_matrices``
    SVD makes that width true whenever the rank was computed; the
    check lives in the unit tests, not in a production ``assert``.
    """
    rank:            int
    nullspace:       np.ndarray
    left_nullspace:  np.ndarray

    @property
    def redundancy_count(self) -> int:
        return int(self.left_nullspace.shape[1]) if self.rank >= 0 else -1


def _factor_jacobian(jacobian: np.ndarray) -> _JacobianFactor:
    """Rank, right nullspace, and left nullspace from a single SVD.

    Non-finite entries yield ``rank == -1`` and empty bases. A Jacobian
    with no rows is a full right nullspace (every direction is free)
    and a zero-width left nullspace. A Jacobian with no columns has
    redundancy ``m``: every row is dependent.
    """
    m, n = jacobian.shape
    empty_n = np.zeros((n, 0))
    empty_m = np.zeros((m, 0))
    if jacobian.size and not np.isfinite(jacobian).all():
        return _JacobianFactor(-1, empty_n, empty_m)
    if m == 0:
        basis = np.eye(n) if n else np.zeros((0, 0))
        return _JacobianFactor(0, basis, empty_m)
    if n == 0:
        return _JacobianFactor(0, np.zeros((0, 0)), np.eye(m))

    with _single_thread_blas():
        u, singular, vt = np.linalg.svd(jacobian, full_matrices=True)
    if singular.size == 0 or not np.isfinite(singular).all() or singular.max() == 0.0:
        rank = 0
    else:
        # Same threshold as ``np.linalg.matrix_rank`` with no ``tol``.
        relative = float(singular.max() * max(m, n) * np.finfo(float).eps)
        rank = int(np.sum(singular > relative))
    nullspace = np.array(vt[rank:].T, dtype=float, copy=True)
    left = np.array(u[:, rank:], dtype=float, copy=True)
    return _JacobianFactor(rank, nullspace, left)


def _projected_nullspace_rank(
    basis:   np.ndarray,
    columns: Sequence[int],
    tol:     float = _NULLSPACE_ABSOLUTE_TOL,
) -> int:
    """Rank of orthonormal ``basis`` restricted to ``columns``.

    ``basis`` is ``n×k`` (columns are a nullspace basis). The entity's
    free DOF is the rank of the rows that belong to its parameters.
    ``tol`` is absolute: ``N`` is orthonormal, so rescaling the cut to
    the projected block would promote roundoff into a false UNDER.
    """
    if basis.ndim != 2 or basis.shape[1] == 0 or not columns:
        return 0
    index = np.asarray(list(columns), dtype=int)
    if index.size == 0:
        return 0
    sub = basis[index, :]
    if sub.size == 0:
        return 0
    return int(np.linalg.matrix_rank(sub, tol=tol))


def _redundant_row_indices(
    left_nullspace: np.ndarray,
    tol:            float = _NULLSPACE_ABSOLUTE_TOL,
) -> list[int]:
    """Rows whose left-nullspace weight exceeds ``tol``.

    Weight is the Euclidean norm of that row of ``U[:, rank:]``. Every
    constraint that participates in a dependency is flagged, so the set
    does not depend on constraint order. A zero-width left nullspace
    (nothing redundant) flags nobody.
    """
    if left_nullspace.ndim != 2 or left_nullspace.shape[1] == 0:
        return []
    weights = np.linalg.norm(left_nullspace, axis=1)
    return [int(i) for i, weight in enumerate(weights) if weight > tol]


def _scaled_inconsistency(
    jacobian: np.ndarray,
    residual: np.ndarray,
    scales:   np.ndarray,
) -> float:
    """‖Ũ₀ᵀ (D r)‖ for one SVD of the scaled Jacobian ``D·J``.

    An empty left nullspace (the rows are independent) is 0. This is
    the conflicting-versus-redundant cut. It is not the 1e-9 dependence
    weight and not τ.
    """
    scale = np.asarray(scales, dtype=float).reshape(-1)
    scaled = np.asarray(jacobian, dtype=float) * scale[:, None]
    scaled_residual = np.asarray(residual, dtype=float).reshape(-1) * scale
    factor = _factor_jacobian(scaled)
    if factor.rank < 0:
        return float('inf')
    left = factor.left_nullspace
    if left.ndim != 2 or left.shape[1] == 0:
        return 0.0
    return float(np.linalg.norm(left.T @ scaled_residual))


def diagnose_residuals(
    residuals:         Sequence,
    var_reg:           'VariableRegistry',
    originally_fixed:  Optional[set[str]] = None,
) -> tuple[ConstraintSystemStatus, int]:
    """Rank-diagnose ``residuals`` against currently (or originally) free vars.

    Pins taken during reduction are a solve tactic. Pass the names that
    were fixed before the loop so leftover DOF is not "how many symbols
    the reducer eliminated."
    """
    snapshot = None
    if originally_fixed is not None:
        snapshot = _snapshot_fixed(var_reg)
        for var in var_reg.all_vars:
            var.fixed = var.name in originally_fixed
    n_free = len(var_reg.free_vars)
    rows = list(residuals)
    jacobian, row_values, evaluated = _evaluate_jacobian_rows(rows, var_reg)
    keep = []
    for index, residual in enumerate(rows):
        if residual_is_trivial(residual):
            continue
        # A row that did not evaluate stays active. Dropping it is
        # what moved ``solve`` off main.
        if not bool(evaluated[index]):
            keep.append(index)
            continue
        if _numeric_row_inactive(float(row_values[index]), jacobian[index]):
            continue
        keep.append(index)
    if keep:
        active = jacobian[np.asarray(keep, dtype=int)]
    else:
        active = np.zeros((0, n_free), dtype=float)
    rank = _jacobian_rank_of(active)
    status = diagnose_constraint_status(n_free, len(keep), rank=rank)
    if snapshot is not None:
        _restore_fixed(var_reg, snapshot)
    return status, rank


def diagnose_constraint_status(
    n_free:      int,
    n_residuals: int,
    rank:        Optional[int] = None,
) -> ConstraintSystemStatus:
    """Under / over / well from Jacobian rank.

    ``rank < n_residuals`` is overconstrained (redundant or
    conflicting rows). ``rank < n_free`` is leftover DOF. A
    rank-deficient square system is both — structurally singular.
    Overlay chrome already ranks over above under, so that
    degenerate case is ``OVERCONSTRAINED``.

    Without ``rank`` the #634 count stub remains so callers that
    only have the two integers still compile. Negative counts or
    ``rank < 0`` are ``UNKNOWN``.
    """
    if n_free < 0 or n_residuals < 0:
        return ConstraintSystemStatus.UNKNOWN
    if rank is None:
        if n_residuals > n_free:
            return ConstraintSystemStatus.OVERCONSTRAINED
        if n_residuals < n_free:
            return ConstraintSystemStatus.UNDERCONSTRAINED
        return ConstraintSystemStatus.WELL_CONSTRAINED
    if rank < 0:
        return ConstraintSystemStatus.UNKNOWN
    if rank < n_residuals:
        return ConstraintSystemStatus.OVERCONSTRAINED
    if rank < n_free:
        return ConstraintSystemStatus.UNDERCONSTRAINED
    return ConstraintSystemStatus.WELL_CONSTRAINED


def _eval_float(expr) -> float:
    """Numeric entry for one Jacobian cell. Non-finite → 0."""
    if hasattr(expr, 'is_number') and not expr.is_number:
        return 0.0
    value = float(expr)
    if not np.isfinite(value):
        return 0.0
    return value


def residual_is_trivial(expr: sp.Expr) -> bool:
    return bool(
        hasattr(expr, 'is_number') and expr.is_number and abs(float(expr)) < 1e-15
    )


def _numeric_row_inactive(value: float, row: np.ndarray) -> bool:
    """True when the compiled value and its row both vanish.

    Same cut ``residual_is_inactive`` used: a residual above ``1e-12``
    is active, and a smaller one is inactive only when the row is.
    """
    if abs(value) > 1e-12:
        return False
    if row.size == 0:
        return True
    return bool(np.allclose(row, 0.0, atol=1e-12))


def residual_is_inactive(expr, var_reg: 'VariableRegistry') -> bool:
    """True when value and Jacobian row vanish at the current point.

    An already-satisfied inequality hinge is inactive: it must not
    count as a residual row for rank diagnosis (that would flip a
    sketch that only has ``sk.above`` to OVERCONSTRAINED). Equality
    residuals that happen to be met still have a non-zero row.

    The value and the row come from one compiled gradient. This does
    not build a second Jacobian row.
    """
    if residual_is_trivial(expr):
        return True
    jacobian, row_values, evaluated = _evaluate_jacobian_rows([expr], var_reg)
    if evaluated.size and not bool(evaluated[0]):
        return False
    value = float(row_values[0]) if row_values.size else 0.0
    row = jacobian[0] if jacobian.shape[0] else jacobian
    return _numeric_row_inactive(value, row)


def apply_substitutions(var_reg: 'VariableRegistry', substitutions: dict) -> None:
    """Resolve substitution chains onto the registry (same as the flat solver)."""
    for _ in range(10):
        changed      = False
        current_vals = {v.sym: v.value for v in var_reg.all_vars}

        for sym, val in sorted(substitutions.items(), key=lambda kv: str(kv[0])):
            var = var_reg.get(str(sym))
            if var is None:
                continue
            try:
                resolved = _fast_subs(val, current_vals)
                new_val  = float(resolved)
                if abs(new_val - var.value) > 1e-15:
                    var.value = new_val
                    changed   = True
            except (TypeError, ValueError):
                pass

        if not changed:
            break


def pin_eliminated_variables(
    var_reg:       'VariableRegistry',
    substitutions: dict,
) -> None:
    """Fix variables the reducer resolved to a number."""
    apply_substitutions(var_reg, substitutions)
    current = {v.sym: v.value for v in var_reg.all_vars}
    for sym, val in sorted(substitutions.items(), key=lambda kv: str(kv[0])):
        var = var_reg.get(str(sym))
        if var is None:
            continue
        try:
            resolved = _fast_subs(val, current)
            float(resolved)
        except (TypeError, ValueError):
            continue
        var.fixed = True


@dataclass
class ConstraintItem:
    """One sketch constraint plus the residuals ``ConstraintBuilder`` already made."""
    expr:      'ConstraintExpr'
    residuals: list

    @property
    def kind(self) -> str:
        return self.expr.kind

    def symbol_names(self) -> frozenset[str]:
        names: set[str] = set()
        for residual in self.residuals:
            if hasattr(residual, 'free_symbols'):
                names.update(str(s) for s in residual.free_symbols)
        return frozenset(names)


@dataclass
class SubsetResult:
    rms:                 float
    iterations:          int
    n_reduced:           int
    substitutions:       dict
    is_overconstrained:  bool
    is_underconstrained: bool
    remaining_dof:       int
    warnings:            list[str] = field(default_factory=list)
    converged:           bool      = True


@dataclass
class HierarchicalReport:
    """Outcome of :meth:`HierarchicalLoop.run`.

    When ``diagnose=False`` (the ``ConstraintSolver.solve`` path,
    which re-ranks at the polished point), ``system_status`` is
    ``UNKNOWN`` and ``jacobian_rank`` is −1. Direct callers keep
    the default ``diagnose=True`` and get a real rank.
    """
    n_groups:         int
    layers_solved:    tuple[str, ...]
    deepening_stage:  str
    group_stages:     tuple[str, ...]
    substitutions:    dict
    n_reduced:        int
    remaining_dof:    int
    n_free:           int
    n_residuals:      int
    system_status:    ConstraintSystemStatus
    jacobian_rank:    int       = -1
    warnings:         list[str] = field(default_factory=list)
    iterations:       int       = 0


def partition_components(
    items: Sequence[ConstraintItem],
) -> list[list[ConstraintItem]]:
    """SolveSpace groups: constraints that share a free symbol stay together."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        # Lexicographic parent is defensive only: component
        # membership does not depend on union order, and groups
        # come out in first-item ``order``, so the parent identity
        # never leaves this function (#3253 / KR-A N1).
        if rb < ra:
            ra, rb = rb, ra
        parent[rb] = ra

    for i, item in enumerate(items):
        node = f'#c{i}'
        find(node)
        # Sorted walk keeps the internal parent identity stable
        # under frozenset iteration. It does not change membership
        # or group order (#3253 / KR-A N1).
        for name in sorted(item.symbol_names()):
            union(node, name)

    groups: dict[str, list[ConstraintItem]] = {}
    order: list[str] = []
    for i, item in enumerate(items):
        key = find(f'#c{i}')
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(item)
    return [groups[k] for k in order]


def _flatten(items: Iterable[ConstraintItem]) -> list:
    out = []
    for item in items:
        out.extend(item.residuals)
    return out


def _seed_residual_rms(
    items: Sequence[ConstraintItem],
    var_reg: 'VariableRegistry',
) -> float:
    """RMS of the authored residuals at the current registry values.

    Used to skip the hierarchical numeric loop when the sketch is
    already at the root (the scale-ladder plates author the solved
    rectangle). Numerically-zero rows after full substitution are
    omitted from the population so they cannot dilute a still-open
    row. A residual that cannot be evaluated as a finite float
    returns ``inf`` so the caller takes the full path.
    """
    residuals = _flatten(items)
    if not residuals:
        return 0.0
    from kenforma.solver._analytic_numpy_jacobian import try_build_analytic_system
    analytic = try_build_analytic_system(items, var_reg)
    if analytic is not None and analytic.n_rows == len(residuals):
        return analytic.seed_rms()
    values = var_reg.full_substitution_dict()
    acc = 0.0
    n = 0
    for residual in residuals:
        expr = _fast_subs(residual, values)
        if residual_is_trivial(expr):
            # Numerically-zero after full substitution. Dropped
            # before the RMS population so they do not dilute a
            # still-open row.
            continue
        try:
            if hasattr(expr, 'evalf'):
                expr = expr.evalf()
            value = float(expr)
        except (TypeError, ValueError):
            return math.inf
        if not math.isfinite(value):
            return math.inf
        acc += value * value
        n += 1
    if n == 0:
        return 0.0
    return math.sqrt(acc / n)


def _hierarchical_loop_is_noop(
    items: Sequence[ConstraintItem],
    var_reg: 'VariableRegistry',
) -> bool:
    """True when ``solve_residual_subset`` would write no values.

    Seed RMS is exactly 0: every remaining residual evaluates to 0.
    The numeric loop then drops those rows and returns without
    mutating the registry. A residual merely under ``config.tol``
    is not a no-op — the loop on main can still nudge coordinates.
    """
    return _seed_residual_rms(items, var_reg) == 0.0


def _snapshot_fixed(var_reg: 'VariableRegistry') -> dict[str, bool]:
    return {v.name: v.fixed for v in var_reg.all_vars}


def _restore_fixed(var_reg: 'VariableRegistry', snapshot: dict[str, bool]) -> None:
    for var in var_reg.all_vars:
        if var.name in snapshot:
            var.fixed = snapshot[var.name]


def _unpin_for_stage(
    var_reg:           'VariableRegistry',
    stage:             str,
    originally_fixed:  set[str],
) -> None:
    """AIDL Appendix B deepening: translations first, then every parameter."""
    if stage == 'local':
        return
    for var in var_reg.all_vars:
        if var.name in originally_fixed:
            continue
        if stage == 'translate' and is_translation_var(var.name):
            var.fixed = False
        elif stage == 'geometric':
            var.fixed = False


def solve_residual_subset(
    residuals: list,
    var_reg:   'VariableRegistry',
    config:    SolverConfig,
) -> SubsetResult:
    """Reduce + numeric-solve one residual subset. Mutates ``var_reg``."""
    _WORK['subset_solves'] += 1
    fixed_subs = var_reg.substitution_dict()
    residuals  = [_fast_subs(r, fixed_subs) for r in residuals]
    residuals  = [r for r in residuals if not residual_is_trivial(r)]

    if not residuals:
        n_free = len(var_reg.free_vars)
        return SubsetResult(
            rms=0.0, iterations=0, n_reduced=0, substitutions={},
            is_overconstrained=False, is_underconstrained=n_free > 0,
            remaining_dof=n_free, converged=True,
        )

    reducer   = SympyReducer(config)
    reduction = reducer.reduce(residuals, var_reg)
    pin_eliminated_variables(var_reg, reduction.substitutions)

    if not reduction.residuals:
        return SubsetResult(
            rms=0.0, iterations=0, n_reduced=reduction.n_eliminated,
            substitutions=reduction.substitutions,
            is_overconstrained=reduction.is_overconstrained,
            is_underconstrained=reduction.is_underconstrained,
            remaining_dof=reduction.remaining_dof,
            warnings=list(reduction.warnings),
            converged=True,
        )

    system = VariationalSystem(
        residuals     = reduction.residuals,
        var_reg       = var_reg,
        substitutions = reduction.substitutions,
        config        = config,
    )
    x0 = var_reg.initial_values()
    if len(x0) == 0:
        rms = system.rms_residual(x0)
        return SubsetResult(
            rms=rms, iterations=0, n_reduced=reduction.n_eliminated,
            substitutions=reduction.substitutions,
            is_overconstrained=reduction.is_overconstrained,
            is_underconstrained=reduction.is_underconstrained,
            remaining_dof=reduction.remaining_dof,
            warnings=list(reduction.warnings),
            converged=symbolic_meets_tol(residuals, var_reg, config.tol),
        )

    x_sol, _history, n_iter = PCGSolver(system, config).solve(x0)
    var_reg.update_from_vector(x_sol)
    apply_substitutions(var_reg, reduction.substitutions)
    rms = system.rms_residual(x_sol)
    return SubsetResult(
        rms=rms, iterations=n_iter, n_reduced=reduction.n_eliminated,
        substitutions=reduction.substitutions,
        is_overconstrained=reduction.is_overconstrained,
        is_underconstrained=reduction.is_underconstrained,
        remaining_dof=reduction.remaining_dof,
        warnings=list(reduction.warnings),
        converged=symbolic_meets_tol(residuals, var_reg, config.tol),
    )


class HierarchicalLoop:
    """Post-order layered solve with SolveSpace groups and AIDL deepening."""

    def __init__(self, config: SolverConfig):
        self._config = config

    def run(
        self,
        items:   Sequence[ConstraintItem],
        var_reg: 'VariableRegistry',
        *,
        diagnose: bool = True,
    ) -> HierarchicalReport:
        """Solve connected components, then optionally rank the Jacobian.

        When the authored residuals are exactly zero the numeric
        loop is a no-op and is skipped. ``ConstraintSolver.solve``
        passes ``diagnose=False`` because it always re-ranks at the
        polished point. A direct caller that reads
        ``HierarchicalReport.system_status`` keeps the default.
        """
        if not items:
            n_free = len(var_reg.free_vars)
            return HierarchicalReport(
                n_groups=0, layers_solved=(), deepening_stage='',
                group_stages=(), substitutions={}, n_reduced=0,
                remaining_dof=n_free, n_free=n_free, n_residuals=0,
                system_status=diagnose_constraint_status(n_free, 0, rank=0),
                jacobian_rank=0,
            )

        groups = partition_components(items)
        originally_fixed = {v.name for v in var_reg.all_vars if v.fixed}
        substitutions: dict = {}
        warnings: list[str] = []
        layers_solved: list[str] = []
        group_stages: list[str] = []
        n_reduced = 0
        iterations = 0
        remaining_dof = len(var_reg.free_vars)
        already_met = _hierarchical_loop_is_noop(items, var_reg)

        if already_met:
            for group in groups:
                group_stages.append('local')
                for item in group:
                    if item.kind not in layers_solved:
                        layers_solved.append(item.kind)
            remaining_dof = len(var_reg.free_vars)
        else:
            for group in groups:
                stage, report = self._solve_component(
                    group, var_reg, originally_fixed,
                )
                group_stages.append(stage)
                substitutions.update(report['substitutions'])
                warnings.extend(report['warnings'])
                for kind in report['kinds']:
                    if kind not in layers_solved:
                        layers_solved.append(kind)
                n_reduced += report['n_reduced']
                iterations += report['iterations']
                remaining_dof = report['remaining_dof']

        residuals   = _flatten(items)
        n_residuals = len(residuals)
        deepest     = group_stages[-1] if group_stages else ''
        # A mixed-group sketch reports the deepest stage any group needed.
        for name in ('flat', 'geometric', 'translate', 'local'):
            if name in group_stages:
                deepest = name
                break

        n_free = sum(
            1 for v in var_reg.all_vars if v.name not in originally_fixed
        )
        if diagnose:
            labeled = [
                (item.expr, residual)
                for item in items
                for residual in item.residuals
            ]
            status, rank, _, _ = ranked_aliased_status(
                labeled, var_reg, originally_fixed=originally_fixed,
            )
        else:
            status = ConstraintSystemStatus.UNKNOWN
            rank = -1

        return HierarchicalReport(
            n_groups=len(groups),
            layers_solved=tuple(layers_solved),
            deepening_stage=deepest,
            group_stages=tuple(group_stages),
            substitutions=substitutions,
            n_reduced=n_reduced,
            remaining_dof=remaining_dof,
            n_free=n_free,
            n_residuals=n_residuals,
            system_status=status,
            jacobian_rank=rank,
            warnings=warnings,
            iterations=iterations,
        )

    def _solve_component(
        self,
        items:             Sequence[ConstraintItem],
        var_reg:           'VariableRegistry',
        originally_fixed:  set[str],
    ) -> tuple[str, dict]:
        by_layer: dict[int, list[ConstraintItem]] = {}
        for item in items:
            by_layer.setdefault(layer_of(item.kind), []).append(item)
        layers = sorted(by_layer)
        kinds  = [item.kind for item in items]

        for stage in DEEPENING_STAGES:
            pin_snapshot = _snapshot_fixed(var_reg)
            substitutions: dict = {}
            warnings: list[str] = []
            n_reduced = 0
            iterations = 0
            remaining_dof = len(var_reg.free_vars)
            ok = True
            accumulated: list[ConstraintItem] = []

            for layer in layers:
                layer_items = by_layer[layer]
                accumulated.extend(layer_items)
                _unpin_for_stage(var_reg, stage, originally_fixed)
                if stage == 'local':
                    residuals = _flatten(layer_items)
                else:
                    residuals = _flatten(accumulated)
                if substitutions:
                    residuals = [_fast_subs(r, substitutions) for r in residuals]
                subset = solve_residual_subset(residuals, var_reg, self._config)
                substitutions.update(subset.substitutions)
                warnings.extend(subset.warnings)
                n_reduced += subset.n_reduced
                iterations += subset.iterations
                remaining_dof = subset.remaining_dof
                if not subset.converged:
                    ok = False
                    break

            if ok:
                return stage, {
                    'substitutions': substitutions,
                    'warnings': warnings,
                    'kinds': kinds,
                    'n_reduced': n_reduced,
                    'iterations': iterations,
                    'remaining_dof': remaining_dof,
                }
            _restore_fixed(var_reg, pin_snapshot)

        subset = solve_residual_subset(_flatten(items), var_reg, self._config)
        return 'flat', {
            'substitutions': subset.substitutions,
            'warnings': subset.warnings,
            'kinds': kinds,
            'n_reduced': subset.n_reduced,
            'iterations': subset.iterations,
            'remaining_dof': subset.remaining_dof,
        }
