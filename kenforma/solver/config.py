"""
kenforma.solver.config
======================
Solver configuration, status enums, and result dataclass.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.sketch._base import ConstraintOrigin


class SolveMethod(Enum):
    """Available solver backends."""
    PCG    = 'pcg'     # Preconditioned Conjugate Gradient (default)
    LBFGS  = 'lbfgs'  # L-BFGS-B (scipy, good for bounded problems)
    NEWTON = 'newton'  # Newton-CG (fast near solution)
    AUTO   = 'auto'    # Choose based on problem size and structure


class SolveStatus(Enum):
    CONVERGED        = 'converged'
    MAX_ITER         = 'max_iterations_reached'
    UNDERCONSTRAINED = 'underconstrained'
    OVERCONSTRAINED  = 'overconstrained'
    SINGULAR         = 'singular_system'
    TRIVIAL          = 'trivial'  # no constraints to solve


class ConstraintSystemStatus(Enum):
    """Under/overconstrained diagnosis for a sketch.

    Jacobian rank of the residual graph (n_free vs rank, n_residuals
    vs rank). Overlay chrome reads this same enum — do not rename
    the members. ``UNKNOWN`` is the honest answer when rank cannot
    be formed (negative counts, or the caller skipped diagnosis).

    ``entity_dof(sketch)`` delegates to the public entry point
    ``kenforma.solver.entity_dof``. That re-solves; it does not
    depend on whether a prior ``solve`` ran. Free DOF is the rank
    of the nullspace basis restricted to the entity's parameter
    columns, and the state is this enum (under / well / over).
    The sketch-wide status returned by ``diagnose_sketch`` is
    unchanged.

    Singular authored geometry: ``diagnose_sketch`` expands a
    vanished PSD Hessian and treats an indefinite Hessian as one
    row. ``entity_dof`` may re-rank after a converging nudge.
    ``solve`` is unregularised. Rank can differ across those three
    paths. An arc is not reported fully defined while its start
    angle and sweep are unmodelled.
    """
    UNKNOWN          = 'unknown'
    WELL_CONSTRAINED = 'well_constrained'
    UNDERCONSTRAINED = 'underconstrained'
    OVERCONSTRAINED  = 'overconstrained'

    @staticmethod
    def entity_dof(sketch, *, should_stop=None) -> 'EntityDofReport':
        """Per-entity free DOF for ``sketch``.

        The public entry point is ``kenforma.solver.entity_dof``.
        This method delegates to it. Keys are ``SketchEntity.id``.
        ``total_dof`` is the Jacobian nullity the global status is
        diagnosed from (``n_free − rank``). Does not write
        ``sketch._system_status``. ``should_stop`` is the same clock
        the public function honours.
        """
        from kenforma.solver.solver import entity_dof as _entity_dof
        return _entity_dof(sketch, should_stop=should_stop)


@dataclass(frozen=True)
class EntityDofFinding:
    """One dependent constraint: conflicting or redundant.

    ``code`` is ``conflicting`` or ``redundant``. ``label`` is built
    from kind, entity names, and the value when two findings would
    otherwise share a label. ``origin`` is the constraint's source
    origin, or None when that source was not recorded. A finding
    carries no entity ids; item 7 identifies the constraint by that
    origin. ``provisional`` is true when the diagnosis fell back to
    the drawn positions because the numeric solve did not converge.
    """
    code:         str
    label:        str
    origin:       'ConstraintOrigin | None' = None
    provisional:  bool = False


@dataclass(frozen=True)
class EntityDof:
    """Free DOF of one sketch entity and its under / well / over state.

    ``state`` reuses :class:`ConstraintSystemStatus`:
    ``UNDERCONSTRAINED`` (free DOF left), ``WELL_CONSTRAINED``
    (none left), ``OVERCONSTRAINED`` (a redundant or conflicting
    constraint touches this entity). Both codes paint
    ``OVERCONSTRAINED``. The split is ``EntityDofReport.findings``,
    not this state.
    ``UNKNOWN`` is an entity type with no solver columns (a curve,
    a polyline), or an arc whose modelled columns are fixed while
    :func:`_angles_unmodelled` still withholds WELL (A3). Every
    ``UNKNOWN`` entity has ``dof`` 0, including when the Jacobian
    could not be ranked. ``dof`` stays the projected nullity even
    when the state is over — a duplicate horizontal still leaves
    the line's other motions free. On an arc, ``dof`` counts the
    centre, start and end (radius is derived).
    """
    dof:   int
    state: ConstraintSystemStatus


@dataclass(frozen=True)
class EntityDofReport:
    """Per-entity DOF plus the sketch-wide nullity.

    ``by_id`` is keyed by ``SketchEntity.id``. Lookup also accepts
    the entity itself (``report[line]`` reads ``line.id``).
    ``total_dof`` is ``n_free − rank`` of the same Jacobian
    ``diagnose_sketch`` uses, so a well-constrained sketch reports
    0 and an under-constrained sketch reports a positive count.
    Over-constrained sketches keep that nullity (red entities can
    still have motions left). ``status`` is the global diagnosis.
    When the Jacobian cannot be ranked, ``total_dof`` is ``-1`` and
    every entity is ``UNKNOWN`` with ``dof`` 0.
    ``findings`` lists dependent constraints in registration order,
    one per constraint. ``code`` is ``conflicting`` or ``redundant``.
    Findings carry no entity ids. The origin digest is not a hash
    input. There is no count-matching field.
    ``provisional`` is true when every finding was taken at the
    drawn positions because the solve did not converge. It matches
    each finding's flag.
    ``complete`` is false when ``should_stop`` cut the walk short.
    ``constraints_processed`` is how many constraints that walk
    finished. A stopped report does not raise to the caller.
    ``fully_defined`` is the additive fully-defined read: nullity 0,
    global status well-constrained, and every ``by_id`` entity well
    (no ``UNKNOWN``, including an ``_angles_unmodelled`` arc, and
    nothing over-defined). It does not change ``total_dof``.
    """
    by_id:                  Mapping[str, EntityDof]
    total_dof:              int
    status:                 ConstraintSystemStatus
    findings:               tuple['EntityDofFinding', ...] = ()
    provisional:            bool = False
    complete:               bool = True
    constraints_processed:  int = 0
    fully_defined:          bool = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, 'by_id', MappingProxyType(dict(self.by_id)))
        object.__setattr__(self, 'findings', tuple(self.findings))
        object.__setattr__(self, 'fully_defined', _report_is_fully_defined(self))

    def _key(self, key) -> str:
        if isinstance(key, str):
            return key
        entity_id = getattr(key, 'id', None)
        if isinstance(entity_id, str):
            return entity_id
        raise KeyError(key)

    def __getitem__(self, key) -> EntityDof:
        return self.by_id[self._key(key)]

    def __iter__(self):
        return iter(self.by_id)

    def __len__(self) -> int:
        return len(self.by_id)

    def __contains__(self, key) -> bool:
        try:
            return self._key(key) in self.by_id
        except KeyError:
            return False

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default


def _report_is_fully_defined(report: 'EntityDofReport') -> bool:
    """True only when the sketch is well, 0 DOF, and no UNKNOWN."""
    if report.total_dof != 0:
        return False
    if report.status is not ConstraintSystemStatus.WELL_CONSTRAINED:
        return False
    for entry in report.by_id.values():
        if entry.state is not ConstraintSystemStatus.WELL_CONSTRAINED:
            return False
    return True


@dataclass
class SolverConfig:
    """
    Configuration for the constraint solver.

    Parameters
    ----------
    method : SolveMethod
        Solving algorithm.
    tol : float
        Absolute cap on the max metre-scaled residual row
        (|r| / L^{k-1}; default 1e-6 m). L is the characteristic
        length of the entities in that row, not the whole sketch.
        A row also fails when |r| / L^k ≥ 1e-3. ``SolveResult.residual``
        is still the unscaled RMS in SI units.
    max_iter : int
        Maximum iterations.
    verbose : bool
        Print convergence history.
    regularization : float
        Tikhonov regularization weight — prevents degenerate solutions
        when constraints are nearly redundant.
    sympy_simplify : bool
        Run Sympy simplification pass before numerics. Slower setup,
        potentially faster solve for large systems.
    hierarchical : bool
        Use the AIDL / SolveSpace-style hierarchical loop
        (Jones et al., arXiv:2502.09819) in front of the existing
        residual + numeric path. Default on — the loop is the
        solver; the variational polish is the same Newton/L-BFGS
        pass as before. Set False to skip grouping and layers.
    """
    method:         SolveMethod = SolveMethod.PCG
    tol:            float       = 1e-6
    max_iter:       int         = 500
    verbose:        bool        = False
    regularization: float       = 1e-10
    sympy_simplify:    bool        = True
    hierarchical:      bool        = True
    analytic_clusters: bool | None = None


@dataclass
class SolveResult:
    """
    Result of a constraint solve operation.

    Attributes
    ----------
    status : SolveStatus
        Outcome of the solve.
    converged : bool
        True if constraints were satisfied within tolerance.
    residual : float
        Final RMS constraint violation (SI units).
    iterations : int
        Number of solver iterations.
    solve_time : float
        Wall time in seconds.
    dof_before : int
        Degrees of freedom before solving.
    dof_after : int
        Remaining DOF after symbolic reduction.
    n_constraints : int
        Number of constraints in the system.
    n_reduced : int
        Number of constraints eliminated symbolically.
    positions : dict[str, tuple[float, float]]
        Solved (x, y) positions in SI for each named point.
    translations : dict[str, tuple[float, float, float]]
        Solved instance translations in SI for Assembly consume.
        Empty on the Solid sketch path.
    convergence_history : list[float]
        Residual at each iteration.
    warnings : list[str]
        Non-fatal issues detected during solve.
    errors : list[str]
        Fatal issues that prevented solving.
    hierarchical : bool
        True when the AIDL-style hierarchical loop ran.
    n_groups : int
        Connected components of the constraint-variable graph
        (SolveSpace groups). Zero when the loop did not run.
    layers_solved : tuple[str, ...]
        Constraint kinds visited, post-order (local first).
    deepening_stage : str
        Deepest iterative-deepening stage that succeeded
        (``local``, ``translate``, ``geometric``, or ``flat``).
    system_status : ConstraintSystemStatus
        Jacobian-rank under/overconstrained diagnosis. Overlay
        chrome consumes this enum.
    jacobian_rank : int
        SVD rank of the residual Jacobian. ``-1`` when not computed.
    fully_defined : bool
        Additive fully-defined read. True only when ``dof_after``
        is 0, ``system_status`` is well-constrained, and no entity
        would be painted ``UNKNOWN`` (including an
        ``_angles_unmodelled`` arc with a free start or sweep).
        Does not change ``dof_after``. Default False so an
        unmodelled or unpopulated result cannot read True.
    """
    status:              SolveStatus
    converged:           bool
    residual:            float
    iterations:          int
    solve_time:          float
    dof_before:          int
    dof_after:           int
    n_constraints:       int
    n_reduced:           int
    positions:           dict[str, tuple[float, float]] = field(default_factory=dict)
    translations:        dict[str, tuple[float, float, float]] = field(
        default_factory=dict)
    convergence_history: list[float]                   = field(default_factory=list)
    warnings:            list[str]                     = field(default_factory=list)
    errors:              list[str]                     = field(default_factory=list)
    warm_start:          bool                          = False
    hierarchical:        bool                          = False
    n_groups:            int                           = 0
    layers_solved:       tuple                         = ()
    deepening_stage:     str                           = ''
    system_status:       ConstraintSystemStatus        = ConstraintSystemStatus.UNKNOWN
    jacobian_rank:       int                           = -1
    fully_defined:       bool                          = False

    @property
    def success(self) -> bool:
        return self.converged

    def summary(self) -> str:
        lines = [
            f"Solve Result: {self.status.value}",
            f"  Converged:    {self.converged}",
            f"  Residual:     {self.residual:.3e} m (SI)",
            f"  Iterations:   {self.iterations}",
            f"  Solve time:   {self.solve_time*1000:.1f} ms",
            f"  DOF before:   {self.dof_before}",
            f"  DOF after:    {self.dof_after}",
            f"  Constraints:  {self.n_constraints} "
            f"({self.n_reduced} eliminated symbolically)",
        ]
        if self.warnings:
            lines.append(f"  Warnings:     {len(self.warnings)}")
            for w in self.warnings:
                lines.append(f"    ⚠ {w}")
        if self.errors:
            lines.append(f"  Errors:       {len(self.errors)}")
            for e in self.errors:
                lines.append(f"    ✗ {e}")
        if self.positions:
            lines.append("  Solved positions (SI):")
            for name, (x, y) in self.positions.items():
                lines.append(f"    {name}: ({x:.6g}, {y:.6g}) m")
        if self.translations:
            lines.append("  Solved translations (SI):")
            for name, (x, y, z) in self.translations.items():
                lines.append(f"    {name}: ({x:.6g}, {y:.6g}, {z:.6g}) m")
        return '\n'.join(lines)


def unknown_arc_entities(sketch, *, leftover_zero: bool):
    """Arcs the 2D fully-defined read paints UNKNOWN.

    Shared by the 2D and 3D solvers. A free start or sweep stays
    unknown even when leftover DOF is 0. Does not rewrite status.
    """
    from kenforma.solver.solver import _unknown_arcs
    return _unknown_arcs(sketch, leftover=leftover_zero)


def apply_fully_defined(result: 'SolveResult', sketch) -> 'SolveResult':
    """Fully-defined read for 2D and 3D. Does not rewrite status fields.

    True only when leftover DOF is 0, ``system_status`` is
    well-constrained, and no arc has a free start or sweep.
    """
    leftover_zero = result.dof_after == 0
    unknown = unknown_arc_entities(sketch, leftover_zero=leftover_zero)
    result._unknown_entities = len(unknown)
    result._has_unknown_entities = bool(unknown)
    result.fully_defined = (
        leftover_zero
        and result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
        and not result._has_unknown_entities
    )
    return result
