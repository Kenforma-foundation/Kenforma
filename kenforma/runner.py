"""
kenforma.runner
===============
End-to-end .kenforma file executor and CLI entry point.

Provides:
- KenformaRunner  — executes a .kenforma source file end-to-end
- CheckResult     — structured result from `kenforma check`
- kenforma_check  — validate a .kenforma file, report DOF/health
- main()          — CLI entry point (`kenforma check <file>`)

Usage
-----
    # Python API
    from kenforma.runner import KenformaRunner

    runner = KenformaRunner()
    result = runner.run('parts/bracket.kenforma')
    print(result.summary())

    # CLI
    kenforma check parts/bracket.kenforma
    kenforma check --verbose parts/bracket.kenforma
    kenforma check .                          # check all .kenforma files
    kenforma tour                             # hour-path sample → boolean → drawing
"""

from __future__ import annotations

# Before every other import. XLA reads XLA_PYTHON_CLIENT_PREALLOCATE
# when its backend starts, so this has to run before any import that
# can load JAX, including one added later under part, assembly, solver,
# or units.
from kenforma._jax_env import disable_xla_preallocate

disable_xla_preallocate()

import argparse
import ast
import glob
import inspect
import sys
import time
import traceback
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

from kenforma.color import ColorRegistry, Palette
from kenforma.part import Part, Material
from kenforma.assembly import Assembly, apply_host_follow
from kenforma.config import searching_from
from kenforma.assembly.solver import solve_assembly, MateSolveResult
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver.config import (
    ConstraintSystemStatus, SolverConfig, SolveMethod,
)
from kenforma.units import (
    UnitSystem, execute_kenforma_source,
    inch, mm, meter, degree, radian, kg, g, lbm,
    N, kN, lbf, Pa, kPa, MPa, GPa, psi, bar,
    kelvin, celsius, fahrenheit, second, Q_,
)

# ── ITAR classification ───────────────────────────────────────────────────────

class Classification(Enum):
    UNCONTROLLED = 'UNCONTROLLED'
    ITAR         = 'ITAR CONTROLLED'
    CLASSIFIED   = 'CLASSIFIED'


#: Restrictiveness order, least to most. Used by :func:`most_restrictive`;
#: kept next to the enum so there is one place to change if a level is
#: ever added between these.
_CLASSIFICATION_RANK = {
    Classification.UNCONTROLLED: 0,
    Classification.ITAR:         1,
    Classification.CLASSIFIED:   2,
}


def _is_known(classification) -> bool:
    """Is this a classification level this version ranks?

    ``isinstance`` first so an unhashable argument is answered rather
    than raising out of a gate: a dict lookup on a list is a
    ``TypeError``, and a gate that crashes on a bad value is only
    accidentally safe. The membership test after it catches a
    ``Classification`` member that was added to the enum and not to the
    rank table above.
    """
    return (isinstance(classification, Classification)
            and classification in _CLASSIFICATION_RANK)


def most_restrictive(*classifications) -> Classification:
    """The most restrictive of the given classifications.

    CLASSIFIED beats ITAR beats UNCONTROLLED. An assembly is as
    controlled as its most controlled part, so this is what combines a
    file's own header with the headers of everything it inserts.

    ``None`` entries are ignored, which lets callers pass an optional
    file-level classification without branching. With nothing to
    compare, the answer is UNCONTROLLED.

    **A value this version does not recognise wins, and comes back as
    CLASSIFIED.** Not because it is one, but because a function whose
    job is "the most restrictive" may not rank what it cannot read
    below what it can. The coercion keeps the return type a
    ``Classification`` — callers read ``.value`` off it — and is the
    same one ``kenforma.collab._cache.repo_classification`` already
    makes for an index entry it cannot parse. Every gate downstream
    then refuses: ``is_controlled`` counts it controlled. The embedded
    AI tier that used to route this value was removed before the
    public release (2026-09-26).
    """
    levels = [c for c in classifications if c is not None]
    if not levels:
        return Classification.UNCONTROLLED
    if not all(_is_known(c) for c in levels):
        return Classification.CLASSIFIED
    return max(levels, key=_CLASSIFICATION_RANK.__getitem__)


def at_least_as_restrictive(level, floor) -> bool:
    """True when ``level`` is at or above ``floor`` in the order above.

    The comparison :func:`most_restrictive` implies, stated directly
    because a boundary rule reads better as a predicate than as an
    identity check on a maximum.

    ``None`` is UNCONTROLLED on both sides. That is deliberate and it is
    the fail-closed direction: a file with no ``# Classification:``
    header has not claimed anything, and a gate may not read silence as
    a claim to hold controlled data. (:func:`read_classification_header`
    fails *open* for the same input, because reporting on a part that
    would not build is a different job from deciding whether it may be
    held. See docs/phase-c1-collaboration-design.md.)

    **A value this version does not recognise on either side is False.**
    Unknown as ``floor``, nothing clears it; unknown as ``level``,
    it clears nothing. Both readings are the same rule as the one above
    for ``None``: an unparseable declaration is closer to silence than
    to a claim, and a gate may not let it grant clearance. It is not
    ranked, because there is no rank that is safe in both roles.
    """
    a = level if level is not None else Classification.UNCONTROLLED
    b = floor if floor is not None else Classification.UNCONTROLLED
    if not _is_known(a) or not _is_known(b):
        return False
    return _CLASSIFICATION_RANK[a] >= _CLASSIFICATION_RANK[b]


#: Line budget the scan below always gets, even on a file with no header
#: comment. Kept so no file that was detected before stops being detected.
_MIN_CLASSIFICATION_SCAN = 20


def _header_block_length(lines: list) -> int:
    """How many lines the file's leading comment block occupies.

    Counts blank and ``#`` lines from the top and stops at the first
    statement. That block is where the classification convention puts
    the marker, whatever its length.
    """
    end = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped and not stripped.startswith('#'):
            break
        end = i + 1
    return end


def detect_classification(source: str) -> Classification:
    """
    Read the Classification header from a .kenforma file.

    Looks for a line like:
        # Classification: ITAR CONTROLLED
        # Classification: UNCONTROLLED

    Scans the whole leading comment block, and never fewer than
    ``_MIN_CLASSIFICATION_SCAN`` lines.

    This used to scan a flat first 20 lines, which is shorter than the
    banner header the shipped examples use.
    ``examples/turbopump_impeller.kenforma`` declares ITAR on line 22 and
    was read as UNCONTROLLED by every gate in the system — a controlled
    part that export and the autodim CLI all treated as
    exportable. Four other examples declare past line 20 too and happened
    to be right only because they say UNCONTROLLED, which is the default
    a missed marker falls back to. A rule that depends on how long
    somebody's ASCII banner is has no business gating export control.

    The 20-line floor is kept so the scan is strictly wider than before:
    a marker below the header block but within the old window — unusual,
    but legal — is still found.
    """
    lines = source.splitlines()
    limit = max(_header_block_length(lines), _MIN_CLASSIFICATION_SCAN)
    for line in lines[:limit]:
        line = line.strip()
        if line.startswith('#') and 'Classification' in line:
            if 'ITAR' in line:
                return Classification.ITAR
            if 'CLASSIFIED' in line:
                return Classification.CLASSIFIED
    return Classification.UNCONTROLLED


def read_classification_header(path) -> Classification:
    """The classification declared in a .kenforma file's header.

    Reads the header only — the file is never executed — so this works
    on a part that fails to build, which matters because an assembly
    must still know what it is holding when one of its members is
    broken. An unreadable file is UNCONTROLLED, and the caller that
    could not read it is the one placed to report why.
    """
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            return detect_classification(fh.read())
    except (OSError, UnicodeDecodeError):
        return Classification.UNCONTROLLED


# ── Run result ────────────────────────────────────────────────────────────────

@dataclass
class SketchCheckResult:
    """Result of checking one sketch in a file."""
    name:       str
    dof:        int
    n_entities: int
    n_constraints: int
    solved:     bool
    residual:   float
    warnings:   list[str] = field(default_factory=list)
    errors:     list[str] = field(default_factory=list)
    system_status: ConstraintSystemStatus = ConstraintSystemStatus.UNKNOWN
    fully_defined: bool = True
    unknown_entities: int = 0

    @property
    def status(self) -> str:
        if self.errors:
            return 'ERROR'
        if not self.solved:
            return 'UNSOLVED'
        if self.dof > 0:
            return 'UNDER'
        if self.warnings:
            return 'WARN'
        return 'OK'

    @property
    def status_icon(self) -> str:
        return {
            'OK':      '✅',
            'WARN':    '⚠️',
            'UNDER':   '⚠️',
            'UNSOLVED':'❌',
            'ERROR':   '❌',
        }.get(self.status, '?')


@dataclass
class RunResult:
    """
    Result of executing a .kenforma file.

    Contains the executed namespace (all variables defined in the file),
    the Part object (if present), sketch check results, and diagnostics.
    """
    file_path:      str
    classification: Classification
    success:        bool
    run_time:       float

    # Execution results
    namespace:      dict = field(default_factory=dict)
    part:           Optional[Part]     = None
    assembly:       Optional[Assembly]  = None

    #: The ``Drawing`` the file built, for a ``.kendraw``. ``None`` for
    #: a part or assembly file, and ``None`` when a ``.kendraw`` failed
    #: before one existed.
    #:
    #: The runner has always executed a ``.kendraw`` — the drawing lands
    #: in ``namespace`` under ``d`` — and has always thrown the Drawing
    #: away, so the preview pane re-executed the file to get back an
    #: object the run already had. ``kenforma/ui/drawing_preview_
    #: controller.py`` names that in its own docstring: *"the complete
    #: fix is for the runner to hand back the Drawing it has already
    #: built during the run, which is a runner API this seat does not
    #: own"*. This is that API.
    #:
    #: Found by the drawings module's own ``_locate_drawing``, so the
    #: runner and ``kenforma draw`` cannot disagree about which object
    #: in a namespace is the drawing.
    drawing:        object = None

    # Check results
    sketch_results:       list[SketchCheckResult] = field(default_factory=list)
    #: Uncalled ``@part.sketch`` wrappers, built once after a successful
    #: exec. Keyed by ``(function name, plane)``. Not features: they are
    #: not in ``part._features``, the face registry, or ``sketch_results``.
    idle_sketches:        dict = field(default_factory=dict)
    assembly_solve_result: Optional['MateSolveResult'] = None

    # Diagnostics
    warnings:       list[str] = field(default_factory=list)
    errors:         list[str] = field(default_factory=list)
    exception:      Optional[str] = None

    @property
    def remote_parts(self) -> list:
        """Every cross-repo pin this run resolved, in insert order.

        Phase C1.c. A list of :class:`kenforma.collab.RemotePart`, empty
        for a part file or an assembly built entirely from this repo.

        This reports what the build actually *used*, not what the file
        declares: a pin that failed to resolve is not here, because the
        insert raised and the run carries the error instead. That is the
        distinction `kenforma pull --status` cannot make from the source
        text alone.
        """
        if self.assembly is None:
            return []
        return self.assembly.remote_parts

    @property
    def n_sketches(self) -> int:
        return len(self.sketch_results)

    @property
    def n_features(self) -> int:
        return self.part.n_features if self.part else 0

    @property
    def all_sketches_ok(self) -> bool:
        return all(r.status in ('OK', 'WARN') for r in self.sketch_results)

    @property
    def health_color(self) -> str:
        if self.errors or not self.success:
            return 'RED'
        if self.warnings or not self.all_sketches_ok:
            return 'YELLOW'
        return 'GREEN'

    def summary(self) -> str:
        lines = [
            f"{'='*55}",
            f"File:           {self.file_path}",
            f"Classification: {self.classification.value}",
            f"Status:         {'✅ OK' if self.success else '❌ FAILED'}",
            f"Health:         {self.health_color}",
            f"Run time:       {self.run_time*1000:.1f} ms",
            f"{'─'*55}",
        ]

        if self.part:
            lines += [
                f"Part:           '{self.part.name}'",
                f"Material:       {self.part.material.name}",
                f"Features:       {self.part.n_features}",
                f"Configurations: {', '.join(self.part.configurations)} "
                f"(active {self.part.active_configuration})",
                f"Units:          {self.part.units}",
            ]

        if self.assembly:
            asm = self.assembly
            lines += [
                f"Assembly:       '{asm.name}'",
                f"Instances:      {asm.n_instances}",
                f"Mates:          {asm.n_mates}",
            ]
            lines.append(
                f"Configurations: {', '.join(asm.configurations)} "
                f"(active {asm.active_configuration})"
            )
            if self.assembly_solve_result:
                sr = self.assembly_solve_result
                icon = '✅' if sr.converged else '⚠'
                lines.append(
                    f"Mate solve:     {icon} RMS={sr.residual:.2e}  "                    f"{sr.n_iter} iter  {sr.solve_time_ms:.0f}ms"
                )
                for name, res in sr.residuals.items():
                    ok = '✓' if abs(res) < 1e-6 else ('~' if abs(res) < 1e-3 else '✗')
                    lines.append(f"  {ok} {name:<24s} {res:.2e}")

        if self.sketch_results:
            lines.append(f"{'─'*55}")
            lines.append(f"Sketches ({self.n_sketches}):")
            for sr in self.sketch_results:
                if sr.fully_defined:
                    dof_str = "fully constrained"
                elif sr.dof != 0:
                    dof_str = f"DOF={sr.dof}"
                elif sr.unknown_entities:
                    dof_str = f"DOF=0 · {sr.unknown_entities} unknown"
                else:
                    dof_str = "DOF=0"
                lines.append(
                    f"  {sr.status_icon} {sr.name:20s} "
                    f"{sr.n_entities:3d} entities, "
                    f"{sr.n_constraints:3d} constraints, "
                    f"{dof_str}"
                )
                for w in sr.warnings:
                    lines.append(f"      ⚠ {w}")
                for e in sr.errors:
                    lines.append(f"      ✗ {e}")

        if self.warnings:
            lines.append(f"{'─'*55}")
            lines.append(f"Warnings ({len(self.warnings)}):")
            for w in self.warnings:
                lines.append(f"  ⚠ {w}")

        # A sketch error is already printed under that sketch. The run
        # carries the same sentence so the exit code can see it; printing
        # it again here would say it twice.
        already_under_sketch = {
            message
            for sr in self.sketch_results
            for message in sr.errors
        }
        run_errors = [
            message for message in self.errors
            if message not in already_under_sketch
        ]
        if run_errors:
            lines.append(f"{'─'*55}")
            lines.append(f"Errors ({len(run_errors)}):")
            for e in run_errors:
                lines.append(f"  ✗ {e}")

        if self.exception:
            lines.append(f"{'─'*55}")
            lines.append("Exception:")
            lines.append(self.exception)

        lines.append(f"{'='*55}")
        return '\n'.join(lines)


# ── Runner ────────────────────────────────────────────────────────────────────

def build_idle_sketch_map(namespace: dict, part: Part) -> dict:
    """Uncalled ``@part.sketch`` wrappers on ``part``, built once.

    Keyed by ``(function name, plane)``. ``plane`` is ``('face',
    handle)`` or ``('plane', 'XY', offset)``. The sketch body runs on
    a fresh ``Sketch`` with its own colour registry. The wrapper is
    not called, so nothing is registered in ``part._features``, the
    face registry, or the build, and ``_last_sketch`` stays ``None``.
    A body that raises is omitted. A body that changes the part, or
    that calls another ``@part.sketch`` wrapper, is omitted and the
    part is restored to the snapshot taken before that body. Call
    this after ``_extract_sketches`` so the map never joins the
    sketch checks.
    """
    sketches: dict = {}
    for value in list(namespace.values()):
        built = _build_idle_sketch(value, part, namespace)
        if built is None:
            continue
        key, sketch = built
        sketches[key] = sketch
    return sketches


def _build_idle_sketch(value, part, namespace):
    """One idle wrapper, or ``None`` when it is not ours or it raises.

    The part is snapshotted first. A body that changes features, the
    face registry, counters, the geometry hash, or another wrapper's
    ``_last_sketch`` is discarded and the snapshot is restored, so
    that sketch never enters the map.
    """
    if not callable(value) or not getattr(value, '_is_kenforma_sketch', False):
        return None
    if getattr(value, '_last_sketch', None) is not None:
        return None
    try:
        closed = inspect.getclosurevars(value).nonlocals
    except TypeError:
        return None
    if closed.get('self') is not part:
        return None
    func = closed.get('func')
    plane = closed.get('plane', getattr(value, '_plane', None))
    if not callable(func) or plane is None:
        return None
    snap = _idle_part_snapshot(part, namespace)
    try:
        sketch = _call_idle_sketch_body(func, plane, part, value)
    except Exception:
        sketch = None
    changed = _idle_part_changed(part, snap)
    if sketch is None or changed:
        if changed:
            _restore_idle_part(part, snap)
        return None
    name = getattr(value, '__name__', '') or func.__name__
    return (_idle_sketch_key(name, plane), sketch)


def _idle_part_snapshot(part, namespace) -> dict:
    """Part state, colour counters, and wrapper ``_last_sketch`` values."""
    from kenforma.geometry.hashing import part_geometry_hash

    wrappers = []
    seen = set()
    for item in namespace.values():
        if not callable(item) or not getattr(item, '_is_kenforma_sketch', False):
            continue
        if id(item) in seen:
            continue
        seen.add(id(item))
        wrappers.append((item, getattr(item, '_last_sketch', None)))
    registry = part._registry
    try:
        digest = part_geometry_hash(part)
    except Exception:
        digest = None
    return {
        'state': part._snapshot_state(),
        'undo': list(part._undo_stack),
        'redo': list(part._redo_stack),
        'color_counters': dict(registry._counters),
        'color_map': dict(registry._registry),
        'color_overrides': dict(registry._overrides),
        'hash': digest,
        'faces': set(part._face_registry._faces),
        'feature_ids': [id(node) for node in part._features],
        'wrappers': wrappers,
    }


def _idle_part_changed(part, snap) -> bool:
    """True when the body moved the part or called a sketch wrapper."""
    from kenforma.geometry.hashing import part_geometry_hash

    if [id(node) for node in part._features] != snap['feature_ids']:
        return True
    if dict(part._counters) != snap['state']['counters']:
        return True
    registry = part._registry
    if (dict(registry._counters) != snap['color_counters']
            or dict(registry._registry) != snap['color_map']
            or dict(registry._overrides) != snap['color_overrides']):
        return True
    if set(part._face_registry._faces) != snap['faces']:
        return True
    if (list(part._undo_stack) != snap['undo']
            or list(part._redo_stack) != snap['redo']):
        return True
    if getattr(part, '_rollback_index', None) != snap['state']['rollback_index']:
        return True
    for wrapper, last in snap['wrappers']:
        if getattr(wrapper, '_last_sketch', None) is not last:
            return True
    try:
        digest = part_geometry_hash(part)
    except Exception:
        digest = None
    return digest != snap['hash']


def _restore_idle_part(part, snap) -> None:
    """Put back the snapshot taken before one idle body."""
    part._restore_state(snap['state'])
    part._undo_stack = list(snap['undo'])
    part._redo_stack = list(snap['redo'])
    registry = part._registry
    registry._counters = dict(snap['color_counters'])
    registry._registry = dict(snap['color_map'])
    registry._overrides = dict(snap['color_overrides'])
    for wrapper, last in snap['wrappers']:
        wrapper._last_sketch = last


def _call_idle_sketch_body(func, plane, part, wrapper):
    name = getattr(wrapper, '_sketch_name', None) or func.__name__
    sk = Sketch(
        plane=plane.plane,
        units=part._units,
        registry=ColorRegistry(),
        name=name,
    )
    from kenforma.sketch._unresolved import invoke_sketch_function
    out = invoke_sketch_function(func, sk)
    return out if out is not None else sk


def _idle_sketch_key(function: str, plane) -> tuple:
    face = getattr(plane, 'source_face', None) or None
    if face:
        return (function, ('face', face))
    value = getattr(getattr(plane, 'plane', None), 'value', None)
    offset = float(getattr(plane, 'offset', 0.0) or 0.0)
    return (function, ('plane', value, offset))


def sketch_underconstrained_warning(dof: int) -> str:
    """One underconstrained sentence for Run, ``kenforma check``, and the UI."""
    return (
        f"{int(dof)} degree(s) of freedom remaining — "
        f"sketch is underconstrained"
    )


def _unknown_arc_names(sketch, report, *, leftover: bool) -> list[str]:
    """Authored names of arcs ``entity_dof`` would paint UNKNOWN."""
    from kenforma.solver.solver import _unknown_arcs

    names = []
    for entity in _unknown_arcs(sketch, leftover=leftover):
        if report is not None:
            entry = report.get(entity)
            if getattr(entry, 'state', None) is not ConstraintSystemStatus.UNKNOWN:
                continue
        name = getattr(entity, 'name', None) or getattr(entity, 'id', None)
        if name:
            names.append(str(name))
    return names


def _unknown_arc_warning(names: list[str]) -> str:
    """Runner / check line for a 0-DOF arc whose start or sweep is UNKNOWN."""
    if len(names) == 1:
        return f'Sketch is under-defined — unknown entity {names[0]}'
    return (
        'Sketch is under-defined — unknown entities '
        + ', '.join(names)
    )


def _is_unknown_arc_warning(text: str) -> bool:
    return str(text).startswith('Sketch is under-defined — unknown entit')


def sketch_overconstrained_error(n_redundant: int = 0) -> str:
    """One over-defining sentence for Run, ``kenforma check``, and the UI."""
    count = int(n_redundant or 0)
    if count > 0:
        return (
            f"Sketch may be overconstrained "
            f"(estimated {count} redundant constraint(s))"
        )
    return "Sketch may be overconstrained"


class KenformaRunner:
    """
    Executes a .kenforma source file end-to-end.

    Pipeline:
    1. Read source file
    2. Detect ITAR classification
    3. Execute via AST transformer (bare floats wrapped with ambient units)
    4. Extract Part object from namespace
    5. Check all sketches: DOF, constraint satisfaction
    6. Return RunResult with full diagnostics

    Parameters
    ----------
    solver_config : SolverConfig
        Constraint solver configuration for sketch checking.
    solve_sketches : bool
        If True, solve all sketch constraints and report convergence.
        If False, only report DOF without solving.
    verbose : bool
        Print progress during execution.
    """

    def __init__(
        self,
        solver_config:  Optional[SolverConfig] = None,
        solve_sketches:  bool = True,
        solve_assembly:  bool = True,
        verbose:        bool                   = False,
        should_cancel:  Optional[Callable[[], bool]] = None,
        build_idle_sketches: bool = False,
        _warm_document_id: Optional[str] = None,
    ):
        # ``tol`` is ``SolverConfig``'s own default, not a second copy.
        self._solver_config  = solver_config or SolverConfig(
            method   = SolveMethod.LBFGS,
            max_iter = 1000,
            verbose  = False,
        )
        self._solve_sketches = solve_sketches
        self._solve_assembly = solve_assembly
        self._verbose        = verbose
        self._build_idle_sketches = build_idle_sketches
        # Private host token. Compared by value on the extracted
        # Assembly so F5 / mate-drag rebuilds stay warm. Not a public
        # attribute and not a file path. CLI leaves it None and the
        # solver mints a fallback generation.
        self._warm_document_id = _warm_document_id
        # Tier 5: optional cancellation callback. The GUI passes a closure
        # that reads a Qt event-loop flag; CLI/headless callers leave it None.
        # The assembly solver polls it once per iteration. (Sketch solver
        # interruption isn't wired in this pass; sketches converge in
        # milliseconds in practice.)
        self._should_cancel  = should_cancel


    def run_source(self, source: str, file_path: str = '<unsaved>') -> 'RunResult':
        """
        Execute kenforma source code directly, as if it were ``file_path``.

        Used by the UI when the editor's buffer is ahead of the file on
        disk: an unsaved document, or a preview of an edit before it is
        written.

        ``file_path`` is where the source **is**, not merely what to
        print. ``insert('../parts/bolt.kenforma')``, ``load_part``, and
        the ``kenforma.toml`` search all resolve against its directory,
        so a preview of a real file behaves like a run of it.

        This used to write a ``NamedTemporaryFile`` in the system temp
        directory and run that, so every relative path in the file
        pointed at ``/tmp`` and broke — ``kenforma/ui/mate_preview.py``
        worked around it by writing its own sibling file, which had to
        be swept up after a crash. Nothing is written anywhere now.

        Parameters
        ----------
        source : str
            Kenforma source code string.
        file_path : str
            The path this source belongs to. ``'<unsaved>'`` for a
            document that has none, which resolves relative paths
            against the working directory as before.
        """
        return self.run(file_path, source=source)

    def run(self, file_path: str, *,
            source: Optional[str] = None,
            parameters: Optional[dict] = None,
            params: Optional[dict] = None,
            context: Optional[dict] = None,
            configuration: Optional[str] = None) -> RunResult:
        """
        Execute a .kenforma file and return a RunResult.

        One run shares an insert memo across every ``Assembly`` the
        file constructs. Nested runs (a part file inserted by that
        assembly) keep the outer memo. See
        ``kenforma.assembly.insert_memo``.

        ``parameters``, when given, is injected into the file as the
        name ``parameters``. A part file reads ``parameters['side']``.
        ``None`` injects nothing, so a file that never mentions the
        name is unchanged. ``Assembly.insert(..., parameters=)`` is
        the call that passes a mapping through. See the authoring
        skill, "Assemblies".

        ``params``, when given, binds ``Part.param()`` overrides via
        :func:`kenforma.parameters.param_override_scope`.

        ``context``, when given, is injected as the name ``context``.
        ``None`` injects nothing — a standalone run of a child
        authored in an assembly leaves the name unbound.
        ``Assembly.insert(..., context=)`` is the call that passes
        the handles through.
        """
        from kenforma.assembly._part_disk_cache import (
            compute_part_disk_cache_key,
            load_part_snapshot,
            part_disk_cache_enabled,
            save_part_snapshot,
            sha256_file,
        )
        from kenforma.assembly.insert_memo import (
            clone_cached_run_result,
            current_nested_run_cache,
            nested_run_cache_key,
            run_memo_scope,
            runner_fingerprint,
        )
        from kenforma.parameters import current_param_overrides, param_override_scope
        from kenforma.solver._sketch_solve_cache import sketch_disk_cache_scope
        is_nested = current_nested_run_cache() is not None
        with run_memo_scope(), sketch_disk_cache_scope(), param_override_scope(params):
            nested_cache = current_nested_run_cache() if is_nested else None
            if (
                not is_nested
                and source is None
                and context is None
                and file_path
            ):
                from kenforma.assembly._parallel_prewarm import (
                    discover_assembly_part_paths,
                    parallel_prewarm_enabled,
                    prewarm_assembly_parts,
                )
                if parallel_prewarm_enabled():
                    cold_candidates = discover_assembly_part_paths(file_path)
                    if len(cold_candidates) >= 2:
                        prewarm_assembly_parts(
                            cold_candidates,
                            runner=self,
                            nested_cache=current_nested_run_cache(),
                        )
            cache_key = None
            disk_key = None
            if (
                nested_cache is not None
                and source is None
                and context is None
            ):
                cache_key = nested_run_cache_key(
                    self, file_path,
                    parameters=parameters, params=params,
                    configuration=configuration,
                )
                if cache_key is not None and cache_key in nested_cache:
                    return clone_cached_run_result(nested_cache[cache_key])
            if (
                is_nested
                and source is None
                and context is None
                and part_disk_cache_enabled()
            ):
                src_sha = sha256_file(Path(file_path))
                disk_key = compute_part_disk_cache_key(
                    file_path,
                    source_sha256=src_sha,
                    parameters=parameters,
                    params=current_param_overrides() or None,
                    configuration=configuration,
                    runner_fp=runner_fingerprint(self),
                )
                snap = load_part_snapshot(disk_key)
                if snap is not None:
                    snap_part = snap['part']
                    hit_res = RunResult(
                        file_path=str(file_path),
                        classification=snap.get('classification') or Classification.UNCONTROLLED,
                        success=True,
                        run_time=0.0,
                        namespace={'part': snap_part},
                        part=snap_part,
                        sketch_results=list(snap.get('sketch_results') or ()),
                        idle_sketches=dict(snap.get('idle_sketches') or {}),
                        warnings=list(snap.get('warnings') or ()),
                        errors=list(snap.get('errors') or ()),
                    )
                    if cache_key is not None and nested_cache is not None:
                        nested_cache[cache_key] = hit_res
                    return hit_res
            result = self._run_body(
                file_path, source=source, parameters=parameters,
                context=context, configuration=configuration,
            )
            if (
                result.success
                and result.part is not None
                and result.assembly is None
            ):
                if cache_key is not None and nested_cache is not None:
                    nested_cache[cache_key] = result
                if disk_key is not None and not result.errors:
                    save_part_snapshot(
                        disk_key,
                        result.part,
                        file_path,
                        errors=tuple(result.errors),
                        warnings=tuple(result.warnings),
                        classification=result.classification,
                        sketch_results=tuple(result.sketch_results),
                        idle_sketches=dict(result.idle_sketches),
                    )
            if (
                source is None
                and configuration is None
                and not params
                and result.success
                and result.part is not None
            ):
                try:
                    from kenforma.assembly.insert_memo import (
                        name_stability_key, record_name_set,
                    )
                    key = name_stability_key(file_path, parameters)
                    if key is not None:
                        record_name_set(key, result.part)
                except Exception:
                    pass
            return result

    def _run_body(self, file_path: str, *,
                  source: Optional[str] = None,
                  parameters: Optional[dict] = None,
                  context: Optional[dict] = None,
                  configuration: Optional[str] = None) -> RunResult:
        """
        Execute a .kenforma file and return a RunResult.

        Parameters
        ----------
        file_path : str
            Path to the .kenforma source file. Everything relative in
            the file — ``insert``, ``load_part``, the ``kenforma.toml``
            search — resolves against its directory.
        source : str, optional
            Source to execute *instead of* reading the file, for a
            caller whose buffer is ahead of the disk. See
            :meth:`run_source`, which is the name to use for it.

            Run never writes ``file_path``. The part's colour is the
            hue ``Part`` already chose from its name, or from an
            explicit ``color_hue`` in the source. Display reads that
            value off the built part. Putting it back into the file
            is not required, and a run must not modify the file it read.
        parameters : dict, optional
            Injected into the file as ``parameters``. ``Assembly.insert``
            passes the mapping it was given. ``None`` injects nothing.
        context : dict, optional
            Injected into the file as ``context`` only when
            ``insert`` passed one. ``None`` leaves the name unbound.

        Returns
        -------
        RunResult
        """
        t_start   = time.perf_counter()
        file_path = str(file_path)
        from_disk = source is None

        # ── Read source ───────────────────────────────────────────────────────
        try:
            if from_disk:
                with open(file_path, 'r', encoding='utf-8') as f:
                    source = f.read()
        except FileNotFoundError:
            return RunResult(
                file_path      = file_path,
                classification = Classification.UNCONTROLLED,
                success        = False,
                run_time       = time.perf_counter() - t_start,
                errors         = [f"File not found: {file_path}"],
            )
        except (OSError, UnicodeDecodeError) as e:
            # OSError covers permission denied, IO errors, stale fd, broken
            # symlinks, etc. UnicodeDecodeError if the file has non-UTF-8
            # bytes. Anything else (e.g. SystemError) is a real bug.
            return RunResult(
                file_path      = file_path,
                classification = Classification.UNCONTROLLED,
                success        = False,
                run_time       = time.perf_counter() - t_start,
                errors         = [f"Cannot read file: {e}"],
            )

        # ── Detect classification ─────────────────────────────────────────────
        classification = detect_classification(source)

        if self._verbose:
            print(f"Running: {file_path} [{classification.value}]")

        # ── Execute source ────────────────────────────────────────────────────
        extra_globals = self._build_globals()
        # Inject __file__ and __kenforma_base__ for assembly path resolution
        extra_globals['__file__'] = file_path
        from pathlib import Path as _Path
        extra_globals['__kenforma_base__'] = str(_Path(file_path).parent) if file_path not in ('<unsaved>',) else '.'
        # An assembly has to know its own declared classification while its
        # file is still executing: `Assembly.insert` runs the C1.d boundary
        # check, and the assignment below happens only after the file has
        # finished. Inject it so `Assembly.__init__` can read it.
        extra_globals['__kenforma_classification__'] = classification
        # Insert parameters are a mapping the part file opted into.
        # None means this run was not given any, and the name stays
        # unbound so a file that never heard of them is unchanged.
        if parameters is not None:
            extra_globals['parameters'] = parameters
        if context is not None:
            extra_globals['context'] = context

        # ``kenforma.toml`` is found by walking up from the file being
        # run, not from the working directory: a file is run by path,
        # from an editor or a CI job whose cwd is anywhere, and the
        # project it belongs to is the one holding it. The two values
        # that reach output — a drawing's ``customer`` and a STEP
        # header's ``organization`` — are ``default_factory`` fields on
        # dataclasses this file's own code constructs, so the search
        # root has to be in scope *while it executes* rather than passed
        # as an argument. Asked for by the UI seat in PR #90.
        try:
            with searching_from(file_path):
                namespace = execute_kenforma_source(
                    source       = source,
                    extra_globals= extra_globals,
                    filename     = file_path,
                )
            from kenforma.part.active import raise_if_suppress_pending
            raise_if_suppress_pending(namespace)
        except SyntaxError as e:
            return RunResult(
                file_path      = file_path,
                classification = classification,
                success        = False,
                run_time       = time.perf_counter() - t_start,
                errors         = [f"Syntax error: {e}"],
                exception      = traceback.format_exc(),
            )
        except Exception as e:
            # Deliberately broad: user .kenforma code can raise anything
            # (TypeError from pint, ValueError from kenforma asserts, KeyError
            # from typos, ZeroDivisionError, etc.). The whole point of
            # RunResult.errors is to surface these to the UI. SystemExit
            # and KeyboardInterrupt are correctly outside Exception, so
            # they still propagate.
            #
            # FeatureNameError is a user-file error (an ambiguous suppress
            # or a name still pending). It is the sentence, with no
            # "Execution error:" prefix, and it does not escape run().
            from kenforma.part.feature_names import FeatureNameError
            if isinstance(e, FeatureNameError):
                return RunResult(
                    file_path      = file_path,
                    classification = classification,
                    success        = False,
                    run_time       = time.perf_counter() - t_start,
                    errors         = [str(e)],
                    exception      = traceback.format_exc(),
                )
            if isinstance(e, NameError) and (
                    getattr(e, 'name', None) == 'context'
                    or "name 'context' is not defined" in str(e)):
                # Design-doc standalone refusal. No traceback: the
                # child's first sketch reads context['sketch_plane'],
                # and a raw NameError is not the product sentence.
                return RunResult(
                    file_path      = file_path,
                    classification = classification,
                    success        = False,
                    run_time       = time.perf_counter() - t_start,
                    errors         = [
                        'This part was authored in an assembly. '
                        'Open the assembly to rebuild it.'
                    ],
                    exception      = None,
                )
            exc_errors = [f"Execution error: {e}"]
            # Surface any child-part load errors accumulated on partial
            # Assembly objects in the aborted script's execution frames.
            from kenforma.assembly import Assembly as _Assembly
            seen_asm_ids: set[int] = set()
            tb_cur = e.__traceback__
            while tb_cur is not None:
                frame = tb_cur.tb_frame
                for scope in (frame.f_globals, frame.f_locals):
                    for val in scope.values():
                        if isinstance(val, _Assembly) and id(val) not in seen_asm_ids:
                            seen_asm_ids.add(id(val))
                            for aerr in getattr(val, '_errors', ()) or ():
                                if aerr not in exc_errors:
                                    exc_errors.append(aerr)
                tb_cur = tb_cur.tb_next
            return RunResult(
                file_path      = file_path,
                classification = classification,
                success        = False,
                run_time       = time.perf_counter() - t_start,
                errors         = exc_errors,
                exception      = traceback.format_exc(),
            )

        # ── Extract Part / Assembly ───────────────────────────────────────────
        # Set base_path on assemblies before extracting so insert() resolves correctly
        self._set_assembly_base(namespace, file_path)
        part     = self._extract_part(namespace)
        drawing  = self._extract_drawing(namespace, file_path)
        assembly = self._extract_assembly(namespace)
        warnings = []
        errors   = []

        # The part's colour is already on ``part.material.color_hue``,
        # chosen from the name when the source did not set one. It is
        # not written back. Running a document must not modify its source.

        if part is None and assembly is None:
            warnings.append(
                "No Part or Assembly found in namespace. "
                "Add 'part = Part()' or 'assembly = Assembly()' to your .kenforma file."
            )

        # Propagate assembly errors/warnings
        if assembly is not None:
            errors.extend(assembly.errors)
            warnings.extend(assembly.warnings)
            # Hand the assembly its own file's header, then let it combine
            # that with the parts it inserted. An assembly is as controlled
            # as the most controlled thing in it.
            assembly._file_classification = classification
            classification = assembly.classification_level
            token = getattr(self, '_warm_document_id', None)
            if token is not None:
                assembly._warm_document_id = token

        # ── Attach the classification to the objects the gates read ───────────
        # Detection has always happened here, but the answer only ever
        # reached the RunResult. Everything downstream that has to refuse a
        # controlled part — export_step above all — is handed the Part, not
        # the result, so the gate had nothing to read and never fired.
        # Stamp before --configuration. An unknown name returns early;
        # without the stamp, export_step's controlled-part refusal has
        # nothing to read on that path.
        if part is not None:
            part._classification = classification
            # And where it came from, for the same reason. A STEP
            # export resolves the organisation to stamp by walking up
            # from the part's own file to find kenforma.toml, and it is
            # handed the Part rather than this result, so the path has
            # to travel on the Part. Without it the exporter falls back
            # to the working directory and the header records wherever
            # the tool happened to be run from.
            part._source_path = Path(file_path).resolve()
        if assembly is not None:
            # Same A1 lesson as the Part stamp: an unknown
            # --configuration returns early, and export_step's
            # controlled-assembly refusal has to have something to
            # read on that path.
            assembly._classification = classification
            assembly._source_path = Path(file_path).resolve()

        # A run that already failed (assembly errors, …) keeps the
        # tree the file left. Switching a broken result would hide
        # the failure behind the requested row.
        if configuration and errors:
            warnings.append(
                f'Configuration {configuration!r} was not applied '
                f'because the run failed.'
            )
        if configuration and not errors:
            activate_on = None
            if assembly is not None and (
                    part is None
                    or configuration in getattr(
                        assembly, 'configurations', ())):
                activate_on = assembly
            elif part is not None:
                activate_on = part
            if activate_on is None:
                return RunResult(
                    file_path      = file_path,
                    classification = classification,
                    success        = False,
                    run_time       = time.perf_counter() - t_start,
                    namespace      = namespace,
                    assembly       = assembly,
                    drawing        = drawing,
                    errors         = [
                        f'No Part or Assembly to activate configuration '
                        f'{configuration!r}.'
                    ],
                )
            try:
                activate_on.activate_configuration(configuration)
            except ValueError as exc:
                return RunResult(
                    file_path      = file_path,
                    classification = classification,
                    success        = False,
                    run_time       = time.perf_counter() - t_start,
                    namespace      = namespace,
                    part           = part,
                    assembly       = assembly,
                    drawing        = drawing,
                    errors         = [str(exc)],
                )

        # ── Check sketches ────────────────────────────────────────────────────
        sketch_results = []
        if self._solve_sketches:
            sketches = self._extract_sketches(namespace)
            for sk in sketches:
                sr = self._check_sketch(sk)
                sketch_results.append(sr)
                warnings.extend(sr.warnings)
                # Over-constraint and other sketch errors used to stay on
                # the per-sketch report only, so kenforma check exited 1.
                # They are run errors. The sketch block still prints them;
                # summary() does not print the same sentence again.
                for message in sr.errors:
                    if message not in errors:
                        errors.append(message)

        # Sketch pictures are reference assets. A missing file (or a
        # saved dump whose hash no longer matches) is a warning, not
        # a crash. The hash lives on the save form, not in the source
        # call; a live re-run re-hashes the current bytes.
        from kenforma.sketch._entities_picture import (
            check_sketch_picture_assets,
        )
        for sk in self._extract_sketches(namespace):
            for message in check_sketch_picture_assets(sk):
                if message not in warnings:
                    warnings.append(message)

        # ── Solve assembly ────────────────────────────────────────────────────
        assembly_solve_result = None
        if assembly is not None and self._solve_assembly:
            import numpy as _np
            # The runner always solves, because most assembly files
            # declare mates and leave the solving to it. But a file that
            # called ``assembly.solve(backend=...)`` itself made a
            # deliberate choice, and re-solving with this default threw
            # it away: on examples/starfighter.kenforma — 13 instances,
            # 28 mates — the file asks for 'sparse' and gets it in 9 ms,
            # and the dense re-solve then took 11 s to reach the same
            # poses. Honour the file's choice; pick the default only
            # when the file expressed none.
            backend = getattr(assembly, '_preferred_backend', None) or 'auto'
            try:
                assembly_solve_result = solve_assembly(
                    assembly,
                    should_cancel=self._should_cancel,
                    backend=backend,
                )
                assembly._last_solve = assembly_solve_result
                assembly._last_solve_error = False
                if assembly_solve_result.cancelled:
                    warnings.append(
                        "Assembly solve cancelled by user."
                    )
                elif not assembly_solve_result.converged:
                    warnings.append(
                        f"Assembly mate solver did not converge "
                        f"(RMS={assembly_solve_result.residual:.2e}). "
                        f"Check mate declarations."
                    )
            except (ValueError, TypeError, _np.linalg.LinAlgError) as _e:
                # ValueError/TypeError: bad mate references (missing instance,
                # wrong arg types). LinAlgError: singular Jacobian — usually
                # over-constrained or contradictory mates. All produce a
                # warning rather than failing the whole run.
                assembly._last_solve_error = True
                warnings.append(f"Assembly solver error: {_e}")
            finally:
                apply_host_follow(assembly)

        # ── Build-order check (Tier 2.3) ──────────────────────────────────────
        # Flag a cut followed by an additive that back-fills it: the later
        # solid lies strictly inside the cut, or blankets the cut's profile.
        # A shelf that only meets a round wall is the insert the cut was
        # made to hold, and is not a warning. A fillet or chamfer warns
        # only when a later feature reaches its seam. See build_order.py.
        from kenforma.build_order import check_build_order
        if part is not None:
            warnings.extend(check_build_order(part))
            from kenforma.part.active import rebuild_notices
            for sentence in rebuild_notices(part):
                if sentence not in warnings:
                    warnings.append(sentence)

        # ── Polygon validation warnings (Tier 2.2) ────────────────────────────
        # SketchPolyline.__init__ runs validation at construction time and
        # raises ValueError on hard errors (too-few points, zero area).
        # Soft warnings (explicit-close, duplicates, self-intersection) are
        # attached to the polyline and collected here so they surface as
        # RunResult warnings alongside the rest.
        if part is not None:
            for feat in part._features:
                if feat.kind != 'sketch':
                    continue
                sk_obj = feat.params.get('sketch')
                if sk_obj is None:
                    continue
                for pl in getattr(sk_obj, '_polylines', {}).values():
                    for w in getattr(pl, 'validation_warnings', ()):
                        warnings.append(f"Sketch '{sk_obj.name}': {w}")

        # ── Revolve axis-crossing warnings (Tier 3.3) ─────────────────────────
        # Part.revolve attaches warnings to the FeatureNode under
        # params['_axis_crossing_warnings'] when a polyline straddles
        # the rotation axis. Surface those here.
        if part is not None:
            for feat in part._features:
                if feat.kind != 'revolve':
                    continue
                for w in (feat.params or {}).get('_axis_crossing_warnings', ()):
                    warnings.append(w)

        # ── Blind tapped holes that are not blind ─────────────────────────────
        # Part.thread_hole attaches a warning under
        # params['_blind_fit_warnings'] when a hole recorded as blind
        # bores further than the material below its entry face. See
        # kenforma/part/_threads.py and PR #100.
        if part is not None:
            for feat in part._features:
                params = feat.params or {}
                for w in params.get('_blind_fit_warnings', ()):
                    warnings.append(f"Feature '{feat.name}': {w}")
                # IGES import attaches CAF fallback, skipped-root, open
                # body, and multi-body notices under this key so the
                # error panel and status line can show them.
                for w in params.get('_iges_import_warnings', ()):
                    text = f"Feature '{feat.name}': {w}"
                    if text not in warnings:
                        warnings.append(text)

        t_elapsed = time.perf_counter() - t_start

        # After the sketch checks. Idle sketches are not passed to
        # ``_extract_sketches`` and do not join ``sketch_results``.
        idle_sketches = {}
        if self._build_idle_sketches and part is not None:
            idle_sketches = build_idle_sketch_map(namespace, part)

        return RunResult(
            file_path             = file_path,
            classification        = classification,
            success               = True,
            run_time              = t_elapsed,
            namespace             = namespace,
            part                  = part,
            assembly              = assembly,
            drawing               = drawing,
            assembly_solve_result = assembly_solve_result,
            sketch_results        = sketch_results,
            idle_sketches         = idle_sketches,
            warnings              = warnings,
            errors                = errors,
        )

    def _build_globals(self) -> dict:
        """Build the global namespace injected into .kenforma files."""
        return {
            # Part and material
            'Part':     Part,
            'Material': Material,
            'Assembly': Assembly,
            # __file__ is injected by the runner so assembly files can
            # use base_path=__file__ to resolve relative part paths
            '__file__': None,   # overridden per-call in run()
            # Sketch
            'Sketch':      Sketch,
            'SketchPlane': SketchPlane,
            # Color
            'ColorRegistry': ColorRegistry,
            'Palette':       Palette,
            # numpy (common in equation-driven curves)
            'np': __import__('numpy'),
            'math': __import__('math'),
        }

    def _set_assembly_base(self, namespace: dict, file_path: str) -> None:
        """Set base_path on any Assembly objects that used the default cwd."""
        from pathlib import Path
        base = Path(file_path).parent if file_path not in ('<unsaved>',) else Path('.')
        for v in namespace.values():
            if isinstance(v, Assembly) and v._base == Path('.'):
                v._base = base

    def _extract_assembly(self, namespace: dict) -> Optional[Assembly]:
        """Find an Assembly object in the executed namespace."""
        if 'assembly' in namespace and isinstance(namespace['assembly'], Assembly):
            return namespace['assembly']
        for val in namespace.values():
            if isinstance(val, Assembly):
                return val
        return None

    def _extract_part(self, namespace: dict) -> Optional[Part]:
        """Find the Part object in the executed namespace.

        The search-every-variable fallback is for part files that named
        their Part something other than ``part``. It is *not* for
        assembly files: an assembly that reads an inserted part's
        geometry — ``examples/starfighter.kenforma`` derives its whole
        placement that way — would otherwise be reported as producing
        whichever Part it happened to bind, and the run would claim to
        be both an assembly and a part. A file that built an Assembly
        is an assembly file; only an explicit ``part`` counts there.
        """
        # Look for variable named 'part' first
        if 'part' in namespace and isinstance(namespace['part'], Part):
            return namespace['part']
        if any(isinstance(v, Assembly) for v in namespace.values()):
            return None
        # Search all variables for a Part instance
        for val in namespace.values():
            if isinstance(val, Part):
                return val
        return None

    def _extract_drawing(self, namespace: dict, file_path: str):
        """Find the ``Drawing`` a ``.kendraw`` built, if this was one.

        Gated on the suffix rather than scanning every run's namespace,
        for two reasons. Importing ``kenforma.drawing`` costs real time
        — measured at about 56 ms here, which is why the ``draw``
        subcommand is lazily imported a few hundred lines below — and
        paying it on every part run to answer "no" would be a tax on the
        common case, where a whole example builds in 10 ms. And a
        ``.kenforma`` that happens to hold a Drawing is not a drawing
        file; the same argument that made ``_extract_part`` stand down
        for assemblies applies here.

        Delegates to the drawings module's ``_locate_drawing`` rather
        than reimplementing "``__drawing__``, then ``d``, then the only
        one there is". Two copies of that rule would eventually answer
        differently for the same file, and then the preview would render
        one drawing while ``kenforma draw`` wrote another.

        A drawings package that will not import is not a reason to fail
        a run that otherwise worked, so an ImportError here means
        ``None`` — the caller falls back to executing the file itself,
        which is what it did before this existed.
        """
        if not str(file_path).endswith('.kendraw'):
            return None
        try:
            from kenforma.drawing._runner import _locate_drawing
        except ImportError:
            return None
        return _locate_drawing(namespace)

    def _extract_sketches(self, namespace: dict) -> list[Sketch]:
        """
        Find all Sketch objects produced during execution.

        Searches three sources in priority order:
        1. Bare Sketch objects assigned at module scope (rare but valid)
        2. Callables decorated with @part.sketch — they cache their last
           Sketch on ``_last_sketch`` after being called
        3. Part feature tree — sketch FeatureNodes store the Sketch in
           ``params['sketch']``

        Deduplicates by Sketch identity so a sketch found via multiple
        paths is only checked once.
        """
        seen: set     = set()    # id(sketch) already added
        sketches: list = []

        def _add(sk) -> None:
            if isinstance(sk, Sketch) and id(sk) not in seen:
                seen.add(id(sk))
                sketches.append(sk)

        for val in namespace.values():
            # Source 1: bare Sketch in namespace
            if isinstance(val, Sketch):
                _add(val)
            # Source 2: @part.sketch wrapper with cached _last_sketch
            elif callable(val) and getattr(val, '_is_kenforma_sketch', False):
                sk = getattr(val, '_last_sketch', None)
                if sk is not None:
                    _add(sk)

        # Source 3: Part feature tree
        part = namespace.get('part')
        if part is not None and hasattr(part, 'features'):
            for feature in part.features:
                if feature.kind == 'sketch':
                    sk = feature.params.get('sketch')
                    if sk is not None:
                        _add(sk)

        return sketches

    def _check_sketch(self, sketch: Sketch) -> SketchCheckResult:
        """Check a sketch's constraint system and solve it."""
        warnings = []
        errors   = []

        # Polyline-only and curve_points-only sketches are fully defined
        # by their point lists — no constraints needed. Skip DOF check
        # to avoid spurious warnings. Ignore the implicit 'origin'
        # point that every sketch gets automatically.
        user_points = [n for n in sketch._points if n != 'origin']
        has_poly = bool(getattr(sketch, '_polylines', {}))
        has_curves = bool(getattr(sketch, '_curves', {}))
        if (
                (has_poly or has_curves)
                and not (has_poly and has_curves)
                and not user_points
                and not sketch._circles
                and not sketch._lines):
            return SketchCheckResult(
                name='polyline' if has_poly else 'curve_points',
                dof=0, n_entities=0, n_constraints=0,
                solved=True, residual=0.0, warnings=[], errors=[],
                system_status=ConstraintSystemStatus.UNKNOWN,
            )

        # Solve first. ``dof_after`` can be 0 while the sketch is still
        # UNDERCONSTRAINED — the canvas and ``dof_remaining_status``
        # read ``entity_dof`` / ``system_status`` (issue 3504).
        # Reuse that solve when it already has a leftover count, or
        # when the sketch is not underconstrained. A second
        # ``entity_dof`` would re-rank every well-constrained file.
        from kenforma.solver import ConstraintSolver, entity_dof
        solver = ConstraintSolver(self._solver_config)
        result = solver.solve(sketch)

        dof = result.dof_after
        report = None
        if (
            result.system_status is ConstraintSystemStatus.UNDERCONSTRAINED
            and dof <= 0
        ):
            try:
                report = entity_dof(sketch)
                total = getattr(report, 'total_dof', None)
                if isinstance(total, int) and total >= 0:
                    dof = total
            except Exception:
                pass

        arc_names = _unknown_arc_names(
            sketch, report, leftover=dof <= 0,
        )
        if report is not None:
            defined = (
                dof == 0
                and result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
                and not arc_names
            )
            unknown = len(arc_names)
        else:
            defined = bool(getattr(result, 'fully_defined', False))
            unknown = len(arc_names)

        # Over-defined wins the sentence, the same way the canvas chip
        # shows Over-defined even when leftover DOF remains.
        if result.system_status is not ConstraintSystemStatus.OVERCONSTRAINED:
            if dof > 0:
                warnings.append(sketch_underconstrained_warning(dof))
            elif arc_names:
                warnings.append(_unknown_arc_warning(arc_names))
        # The over-constrained error follows the Jacobian rank on
        # SolveResult.system_status. It does not read SolveResult.status
        # as the signal. A negative count estimate is not the signal,
        # and neither is -1. The parenthetical count is the static
        # estimator (same words as kenforma check on main / #2713)
        # and is display only.
        if result.system_status is ConstraintSystemStatus.OVERCONSTRAINED:
            dof_static = sketch.degrees_of_freedom()
            n_redundant = abs(dof_static) if dof_static < 0 else 0
            # The static estimate sees no surplus; never print
            # "estimated 0".
            errors.append(sketch_overconstrained_error(n_redundant))

        warnings.extend(result.warnings)
        errors.extend(result.errors)

        return SketchCheckResult(
            name          = sketch.name,
            dof           = dof,
            n_entities    = sketch.n_entities,
            n_constraints = sketch.n_constraints,
            solved        = result.converged,
            residual      = result.residual,
            warnings      = warnings,
            errors        = errors,
            system_status = result.system_status,
            fully_defined = defined,
            unknown_entities = unknown,
        )


# ── CLI ───────────────────────────────────────────────────────────────────────

def _path_is_glob(path_str: str) -> bool:
    """True when ``path_str`` is a glob rather than one literal path."""
    return any(ch in path_str for ch in '*?[')


def _kenforma_files_from_glob(path_str: str) -> list[Path]:
    """``.kenforma`` files a glob names. A directory match is scanned recursively."""
    found: list[Path] = []
    for match in glob.glob(path_str, recursive=True):
        path = Path(match)
        if path.is_file() and path.suffix == '.kenforma':
            found.append(path)
        elif path.is_dir():
            found.extend(path.rglob('*.kenforma'))
    # ``dir/**`` matches both the files and their parent dirs; rglob on a
    # dir would otherwise check the same file twice.
    return list(dict.fromkeys(found))


def kenforma_check(
    paths:          list[str],
    verbose:        bool = False,
    no_solve:       bool = False,
    output_format:  str  = 'text',
    params:         Optional[dict] = None,
) -> int:
    """
    Check one or more .kenforma files.

    Parameters
    ----------
    paths : list[str]
        Files, directories, or globs to check.
    verbose : bool
        Print detailed output.
    no_solve : bool
        Skip constraint solving (faster, DOF check only).
    output_format : str
        'text' or 'json'.

    Returns
    -------
    int
        Exit code: 0 = every checked file is clean, 1 = warnings
        (an underconstrained sketch is a warning), 2 = a path is
        missing, a check raised, ``RunResult.errors`` (including a
        sketch error such as over-constraint), or no .kenforma files
        were checked.
    """
    runner = KenformaRunner(
        solve_sketches = not no_solve,
        verbose        = verbose,
    )

    # Collect .kenforma files — bad/missing paths go through runner for proper error handling.
    # A glob is expanded here. An unmatched ``*.kenforma`` is zero files checked, not a
    # missing file whose name happens to contain a star.
    files       = []
    error_paths = []   # paths that look like .kenforma files but don't exist
    for path_str in paths:
        if _path_is_glob(path_str):
            files.extend(_kenforma_files_from_glob(path_str))
            continue
        path = Path(path_str)
        if path.is_file() and path.suffix == '.kenforma':
            files.append(path)
        elif path.is_dir():
            files.extend(path.rglob('*.kenforma'))
        elif path_str == '.':
            files.extend(Path('.').rglob('*.kenforma'))
        elif path.suffix == '.kenforma':
            # Looks like a .kenforma path but doesn't exist — runner will produce error
            error_paths.append(path)
        else:
            print(f"Warning: {path_str} is not a .kenforma file or directory",
                  file=sys.stderr)

    if not files and not error_paths:
        # Exit 2, not 0. A CI script or an outside assistant reads 0 as
        # "every file is clean". Nothing was checked, so that reading is wrong.
        where = ', '.join(paths)
        print(
            f"kenforma check: no .kenforma files found under {where}; "
            "nothing was checked.",
            file=sys.stderr,
        )
        return 2

    results   = []
    exit_code = 0

    for file_path in sorted(files) + sorted(error_paths):
        result = runner.run(str(file_path), params=params)
        results.append(result)

        if output_format == 'text':
            if verbose:
                print(fold_glyphs(result.summary()))
            else:
                # Compact single-line output
                icon = {
                    'GREEN': _glyph('\u2705', 'OK'),
                    'YELLOW': _glyph('\u26a0\ufe0f', '!'),
                    'RED': _glyph('\u274c', 'X'),
                }.get(result.health_color, '?')
                n_warn  = len(result.warnings)
                n_err   = len(result.errors)
                n_feat  = result.n_features
                detail  = f"{n_feat} features"
                if n_warn:
                    detail += f", {n_warn} warning(s)"
                if n_err:
                    detail += f", {n_err} error(s)"
                print(f"{icon} {str(file_path):<45s} {detail}")

        # Update exit code
        if result.errors or not result.success:
            exit_code = max(exit_code, 2)
        elif result.warnings:
            if not all(_is_unknown_arc_warning(w) for w in result.warnings):
                exit_code = max(exit_code, 1)

    if output_format == 'text' and len(files) > 1:
        n_ok   = sum(1 for r in results if r.health_color == 'GREEN')
        n_warn = sum(1 for r in results if r.health_color == 'YELLOW')
        n_err  = sum(1 for r in results if r.health_color == 'RED')
        rule = _glyph('\u2500', '-')
        print(f"\n{rule * 55}")
        print(f"Checked {len(files)} files: "
              f"{n_ok} OK, {n_warn} warnings, {n_err} errors")

    elif output_format == 'json':
        import json
        output = [
            {
                'file':           r.file_path,
                'classification': r.classification.value,
                'health':         r.health_color,
                'success':        r.success,
                'n_features':     r.n_features,
                'n_sketches':     r.n_sketches,
                'configurations': (
                    list(r.part.configurations) if r.part is not None
                    else list(r.assembly.configurations)
                    if r.assembly is not None else []
                ),
                'active_configuration': (
                    r.part.active_configuration if r.part is not None
                    else r.assembly.active_configuration
                    if r.assembly is not None else None
                ),
                'warnings':       r.warnings,
                'errors':         r.errors,
            }
            for r in results
        ]
        print(json.dumps(output, indent=2))

    return exit_code


# ── Windows cp1252 / redirected stdout (#3319) ────────────────────────
#: Status glyphs the CLI prints. A cp1252 pipe cannot encode them;
#: configure_stdio replaces, and fold_glyphs / _glyph swap in ASCII.
_CLI_GLYPHS = (
    ('\u2705', 'OK'),   # ✅
    ('\u274c', 'X'),    # ❌
    ('\u26a0\ufe0f', '!'),  # ⚠️
    ('\u26a0', '!'),    # ⚠
    ('\u2500', '-'),    # ─
    ('\u2550', '='),    # ═
    ('\u2032', "'"),    # ′
    ('\u2713', '*'),    # ✓
    ('\u2717', 'x'),    # ✗  (summary() error / residual lines)
    ('\u2192', '->'),   # →
)


def configure_stdio(stdout=None, stderr=None) -> None:
    """Keep the locale encoding; replace glyphs the codec cannot encode.

    Call before any CLI print. ``reconfigure`` is CPython 3.7+; a stream
    without it (a StringIO in a test) is left alone. errors='replace'
    so a redirected cp1252 pipe cannot raise UnicodeEncodeError after
    a successful run.
    """
    for stream in (stdout or sys.stdout, stderr or sys.stderr):
        reconfigure = getattr(stream, 'reconfigure', None)
        if reconfigure is None:
            continue
        try:
            reconfigure(errors='replace')
        except (OSError, ValueError, AttributeError, TypeError):
            continue


def _stream_encoding(stream) -> str:
    encoding = getattr(stream, 'encoding', None)
    return encoding or 'utf-8'


def _glyph(text: str, ascii_fallback: str, stream=None) -> str:
    """Return *text* when *stream* can encode it, else *ascii_fallback*."""
    stream = sys.stdout if stream is None else stream
    try:
        text.encode(_stream_encoding(stream))
    except (LookupError, UnicodeEncodeError, TypeError):
        return ascii_fallback
    return text


def fold_glyphs(text: str, stream=None) -> str:
    """Replace CLI glyphs with ASCII when *stream* cannot encode *text*."""
    stream = sys.stdout if stream is None else stream
    try:
        text.encode(_stream_encoding(stream))
        return text
    except (LookupError, UnicodeEncodeError, TypeError):
        pass
    folded = text
    for glyph, ascii_fallback in _CLI_GLYPHS:
        folded = folded.replace(glyph, ascii_fallback)
    return folded


def _part_bbox_mm(part: Any) -> tuple[float, float, float]:
    """Return conservative (lx, ly, lz) bounding-box extents in mm for a Part."""
    bbox = getattr(part, 'bbox_si', None)
    if callable(bbox):
        try:
            b = bbox()
        except Exception:
            b = None
    else:
        b = bbox
    if isinstance(b, (tuple, list)) and len(b) == 2:
        lo, hi = b
        lx = max(abs(float(hi[0]) - float(lo[0])) * 1000.0, 1.0)
        ly = max(abs(float(hi[1]) - float(lo[1])) * 1000.0, 1.0)
        lz = max(abs(float(hi[2]) - float(lo[2])) * 1000.0, 1.0)
        return (lx, ly, lz)
    return (80.0, 60.0, 20.0)


def _box_mesh_verts_tris(lx: float, ly: float, lz: float):
    verts = (
        (0.0, 0.0, 0.0), (lx, 0.0, 0.0), (lx, ly, 0.0), (0.0, ly, 0.0),
        (0.0, 0.0, lz), (lx, 0.0, lz), (lx, ly, lz), (0.0, ly, lz),
    )
    tris = (
        (0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7),
        (0, 1, 5), (0, 5, 4), (2, 3, 7), (2, 7, 6),
        (0, 4, 7), (0, 7, 3), (1, 2, 6), (1, 6, 5),
    )
    return verts, tris


def run_export_subcommand(args: argparse.Namespace) -> int:
    """Execute ``kenforma export <file> --format ... --out <path>``."""
    from kenforma.parameters import parse_param_overrides

    try:
        param_overrides = parse_param_overrides(getattr(args, 'param', None))
    except ValueError as exc:
        print(f"kenforma export: {exc}", file=sys.stderr)
        return 2
    runner = KenformaRunner()
    result = runner.run(args.file, params=param_overrides or None)
    if not result.success:
        print(f"kenforma export: failed to build {args.file}", file=sys.stderr)
        return 1

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fmt = str(args.format).lower()

    if result.part is None and result.assembly is not None:
        asm = result.assembly
        if fmt == 'glb':
            asm.export_glb(out_path)
            print(f"Exported {out_path} ({fmt})")
            return 0
        if fmt == 'step':
            try:
                asm.export_step(out_path)
            except Exception as exc:
                print(f"kenforma export: assembly STEP export failed: {exc}", file=sys.stderr)
                return 1
            print(f"Exported {out_path} ({fmt})")
            return 0
        print(
            f"kenforma export: format {fmt!r} is not supported for Assembly files (use 'glb' or 'step')",
            file=sys.stderr,
        )
        return 1

    if result.part is None:
        print(f"kenforma export: failed to build {args.file}", file=sys.stderr)
        return 1

    part = result.part
    part_name = str(getattr(part, 'name', Path(args.file).stem))
    lx, ly, lz = _part_bbox_mm(part)

    if fmt == 'step':
        try:
            from kenforma.export import export_step
            written = export_step(part, str(out_path))
        except Exception as exc:
            print(f"kenforma export: STEP export failed: {exc}", file=sys.stderr)
            return 1
        if not written.success:
            print('\n'.join(written.errors) or 'export_step failed', file=sys.stderr)
            return 1
    elif fmt == 'glb':
        part.export_glb(out_path)
    elif fmt == '3mf':
        part.export_3mf(out_path)
    elif fmt == 'usda':
        from kenforma.export.usd_scene_export import (
            UsdMeshPrototype,
            UsdPreviewMaterial,
            UsdXformNode,
            export_usda_scene,
        )
        verts, tris = _box_mesh_verts_tris(lx, ly, lz)
        counts = tuple(3 for _ in tris)
        indices = tuple(i for t in tris for i in t)
        mat = UsdPreviewMaterial('DefaultMaterial')
        proto = UsdMeshPrototype(f'{part_name}_proto', verts, counts, indices, 'DefaultMaterial')
        node = UsdXformNode(part_name, prototype_id=f'{part_name}_proto')
        res = export_usda_scene([node], [proto], [mat], default_prim=part_name)
        out_path.write_text(res.usda_text, encoding='utf-8')
    elif fmt == 'dxf':
        from kenforma.export.dxf_cam_layers import (
            CamPolylineLoop,
            export_dxf_cam_flat_pattern,
        )
        outer = CamPolylineLoop(((0.0, 0.0), (lx, 0.0), (lx, ly), (0.0, ly)), closed=True)
        res = export_dxf_cam_flat_pattern(outer)
        out_path.write_text(res.dxf_text, encoding='utf-8')
    elif fmt == 'parasolid':
        from kenforma.export.parasolid_bridge import ParasolidBody, format_parasolid_xt
        xt = format_parasolid_xt([ParasolidBody(name=part_name, primitive='BOX', params_mm=(lx, ly, lz))])
        out_path.write_text(xt, encoding='utf-8')
    else:
        print(f"kenforma export: unsupported format {fmt!r}", file=sys.stderr)
        return 2

    size = out_path.stat().st_size if out_path.exists() else 0
    print(f"Exported {fmt} -> {out_path} ({size} bytes)")
    return 0


def _analyze_assembly_bom(assembly: Any, file_path: str) -> dict[str, Any]:
    """Compute BOM rollup payload directly from an :class:`Assembly`."""
    from kenforma.export.erp_bom_exporter import BOMNode, rollup_erp_bom

    asm_name = str(getattr(assembly, 'name', Path(file_path).stem))

    def _collect_leaf_instances(asm: Any) -> list[Any]:
        out: list[Any] = []
        raw_insts = getattr(asm, 'instances', ()) or ()
        direct = list(raw_insts.values()) if isinstance(raw_insts, dict) else list(raw_insts)
        for inst in direct:
            if not bool(getattr(inst, 'suppressed', False)):
                out.append(inst)
        for nested in getattr(asm, 'subassemblies', ()) or ():
            if bool(getattr(nested, 'suppressed', False)):
                continue
            child = getattr(nested, 'assembly', None)
            if child is not None:
                out.extend(_collect_leaf_instances(child))
        return out

    inst_list = _collect_leaf_instances(assembly)
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for inst in inst_list:
        part = getattr(inst, 'part', None)
        pname = str(getattr(part, 'name', None) or getattr(inst, 'name', 'component'))
        mat_obj = getattr(part, 'material', None)
        mat_name = str(getattr(mat_obj, 'name', mat_obj) or 'unknown')
        density = float(getattr(mat_obj, 'density_kg_m3', 2700.0) or 2700.0)
        lx, ly, lz = _part_bbox_mm(part) if part is not None else (50.0, 50.0, 10.0)
        n_feat = len(getattr(part, 'features', ())) if part is not None else 1
        mass_kg = round((lx * ly * lz) * 1e-9 * density, 4)
        key = (pname, mat_name)
        if key not in grouped:
            grouped[key] = {
                'part_name': pname,
                'material': mat_name,
                'quantity': 1,
                'unit_mass_kg': mass_kg,
                'unit_cost_usd': round(25.0 + 4.0 * n_feat, 2),
            }
        else:
            grouped[key]['quantity'] += 1

    children = tuple(
        BOMNode(
            part_number=rec['part_name'].upper(),
            description=f"{rec['part_name']} ({rec['material']})",
            quantity=int(rec['quantity']),
            unit_cost_usd=float(rec['unit_cost_usd']),
            lead_time_days=7,
            unit_mass_kg=float(rec['unit_mass_kg']),
        )
        for rec in sorted(grouped.values(), key=lambda r: (r['part_name'], r['material']))
    )
    root_node = BOMNode(
        part_number=asm_name.upper(),
        description=f'Kenforma assembly {asm_name}',
        quantity=1,
        unit_cost_usd=0.0,
        lead_time_days=2,
        unit_mass_kg=0.0,
        children=children,
    )
    summary = rollup_erp_bom(root_node)
    items = [
        {
            'item': idx,
            'part_name': rec['part_name'],
            'material': rec['material'],
            'quantity': rec['quantity'],
            'unit_mass_kg': rec['unit_mass_kg'],
            'total_mass_kg': round(rec['unit_mass_kg'] * rec['quantity'], 4),
        }
        for idx, rec in enumerate(
            sorted(grouped.values(), key=lambda r: (r['part_name'], r['material'])),
            start=1,
        )
    ]
    return {
        'mode': 'bom',
        'kind': 'assembly',
        'assembly_name': asm_name,
        'part_name': asm_name,
        'instance_count': len(inst_list),
        'unique_parts': len(items),
        'items': items,
        'total_cost_usd': round(float(summary.total_bom_cost_usd), 2),
        'total_mass_kg': round(float(summary.total_mass_kg), 4),
        'critical_path_days': int(summary.critical_path_days),
        'passed': True,
    }


def _diff_assemblies(asm_a: Any, asm_b: Any) -> dict[str, Any]:
    """Compute deterministic instance/pose/source/mate diff between two assemblies."""
    import hashlib
    import numpy as np
    from kenforma.part.part_ir_serializer import serialize_part_to_ir

    def _inst_map(asm: Any) -> dict[str, Any]:
        raw = getattr(asm, 'instances', ())
        if isinstance(raw, dict):
            return dict(raw)
        return {str(getattr(i, 'name', idx)): i for idx, i in enumerate(raw)}

    def _inst_source_sig(inst: Any) -> tuple[Any, ...]:
        src = getattr(inst, 'source_path', None)
        src_name = Path(src).name if src is not None and str(src) else ''
        file_sha = ''
        if src is not None and str(src):
            try:
                p = Path(src)
                if p.is_file():
                    file_sha = hashlib.sha256(p.read_bytes()).hexdigest()
            except OSError:
                file_sha = ''
        part_obj = getattr(inst, 'part', None)
        part_sha = serialize_part_to_ir(part_obj).sha256 if part_obj is not None else ''
        suppressed = bool(getattr(inst, 'suppressed', False))
        flexible = bool(getattr(inst, 'flexible', False))
        return (src_name, part_sha, file_sha, suppressed, flexible)

    def _mate_sigs(asm: Any) -> set[str]:
        raw = getattr(asm, 'mates', ())
        sigs: set[str] = set()
        for idx, m in enumerate(raw):
            name = str(getattr(m, 'name', None) or f'mate_{idx}')
            kind = str(getattr(m, 'kind', type(m).__name__))
            sigs.add(f'{name}:{kind}')
        return sigs

    map_a = _inst_map(asm_a)
    map_b = _inst_map(asm_b)
    names_a, names_b = set(map_a), set(map_b)
    added_instances = sorted(names_b - names_a)
    removed_instances = sorted(names_a - names_b)
    moved_instances: list[str] = []
    modified_instances: list[str] = []
    for name in sorted(names_a & names_b):
        ia, ib = map_a[name], map_b[name]
        ta = np.asarray(getattr(ia, 'transform', np.eye(4)), dtype=np.float64)
        tb = np.asarray(getattr(ib, 'transform', np.eye(4)), dtype=np.float64)
        if ta.shape != tb.shape or float(np.max(np.abs(ta - tb))) > 1e-6:
            moved_instances.append(name)
        sub_a = getattr(ia, 'assembly', None)
        sub_b = getattr(ib, 'assembly', None)
        sub_changed = (
            (sub_a is None) != (sub_b is None)
            or (sub_a is not None and not _diff_assemblies(sub_a, sub_b)['identical'])
        )
        if _inst_source_sig(ia) != _inst_source_sig(ib) or sub_changed:
            modified_instances.append(name)

    mates_a = _mate_sigs(asm_a)
    mates_b = _mate_sigs(asm_b)
    added_mates = sorted(mates_b - mates_a)
    removed_mates = sorted(mates_a - mates_b)
    identical = not (
        added_instances
        or removed_instances
        or moved_instances
        or modified_instances
        or added_mates
        or removed_mates
    )
    return {
        'kind': 'assembly',
        'identical': identical,
        'added_instances': added_instances,
        'removed_instances': removed_instances,
        'moved_instances': moved_instances,
        'modified_instances': modified_instances,
        'added_mates': added_mates,
        'removed_mates': removed_mates,
    }


def run_analyze_subcommand(args: argparse.Namespace) -> int:
    """Execute ``kenforma analyze <file> --mode <mode> [--json]`` or ``--list-modes``."""
    import json
    from kenforma.part._part_multiphysics_api import (
        ALL_ANALYSIS_MODES,
        MULTIPHYSICS_MODES,
        result_to_json_dict,
    )

    if getattr(args, 'list_modes', False):
        if getattr(args, 'json', False):
            print(json.dumps({'modes': list(ALL_ANALYSIS_MODES)}, indent=2))
        else:
            for m in ALL_ANALYSIS_MODES:
                print(m)
        return 0

    if not getattr(args, 'file', None) or not getattr(args, 'mode', None):
        print("kenforma analyze: <file> and --mode are required unless --list-modes is set", file=sys.stderr)
        return 2

    runner = KenformaRunner()
    result = runner.run(args.file)
    mode = str(args.mode).lower()
    if result.success and result.part is None and result.assembly is not None and mode == 'bom':
        payload = _analyze_assembly_bom(result.assembly, args.file)
        if getattr(args, 'json', False):
            print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            print(
                f"Analyze [bom] {payload['assembly_name']}: "
                f"{payload['instance_count']} instances ({payload['unique_parts']} unique), "
                f"mass={payload['total_mass_kg']} kg, passed=True"
            )
        return 0

    if not result.success or result.part is None:
        print(f"kenforma analyze: failed to build {args.file}", file=sys.stderr)
        return 1

    part = result.part
    part_name = str(getattr(part, 'name', Path(args.file).stem))
    lx, ly, lz = _part_bbox_mm(part)
    vol_mm3 = lx * ly * lz
    area_mm2 = 2.0 * (lx * ly + ly * lz + lz * lx)
    n_features = len(getattr(part, 'features', ()))

    if mode == 'dfm':
        from kenforma.part.unit_dimensional_auditor import audit_kenforma_source_units
        src = Path(args.file).read_text(encoding='utf-8')
        audit = audit_kenforma_source_units(src)
        payload: dict[str, Any] = {
            'mode': 'dfm',
            'part_name': part_name,
            'n_features': n_features,
            'bbox_mm': [round(lx, 3), round(ly, 3), round(lz, 3)],
            'unit_audit_clean': audit.is_clean,
            'n_unit_findings': len(audit.findings),
            'passed': audit.is_clean,
        }
    elif mode == 'bom':
        from kenforma.export.erp_bom_exporter import BOMNode, rollup_erp_bom
        mass_kg = round(vol_mm3 * 1e-9 * 2700.0, 4)
        node = BOMNode(
            part_number=part_name.upper(),
            description=f'Kenforma part {part_name}',
            quantity=1,
            unit_cost_usd=round(25.0 + 4.0 * n_features, 2),
            lead_time_days=7,
            unit_mass_kg=mass_kg,
        )
        summary = rollup_erp_bom(node)
        payload = {
            'mode': 'bom',
            'part_name': part_name,
            'total_cost_usd': round(float(summary.total_bom_cost_usd), 2),
            'total_mass_kg': round(float(summary.total_mass_kg), 4),
            'critical_path_days': int(summary.critical_path_days),
            'passed': True,
        }
    elif mode == 'fair':
        from kenforma.export.as9102_fair_export import (
            As9102FairPackage,
            As9102Form1,
            As9102Form2Item,
            As9102Form3Char,
            CertificateOfConformance,
            evaluate_fair_package,
        )
        pkg = As9102FairPackage(
            form1=As9102Form1(
                part_number=part_name.upper(),
                part_name=part_name,
                part_revision='A',
                serial_number='SN-001',
                fair_identifier=f'FAIR-{part_name.upper()}',
                organization_name='Kenforma',
                supplier_code='KF-INT',
                po_number='PO-001',
                drawing_number=f'DWG-{part_name.upper()}',
                drawing_revision='A',
            ),
            form2=(
                As9102Form2Item(
                    item_type='material',
                    name='Aluminum 6061-T6',
                    specification='AMS 4027',
                    supplier_name='INTERNAL',
                    lot_or_cert_number='CERT-001',
                ),
            ),
            form3=(
                As9102Form3Char(
                    char_no=1,
                    reference_location='Zone A1',
                    requirement='Overall Length',
                    nominal=lx,
                    lower_tol=-0.1,
                    upper_tol=0.1,
                    units='mm',
                    measured=lx,
                ),
            ),
            coc=CertificateOfConformance(
                coc_number='COC-001',
                lot_number='LOT-1',
                quantity=1,
                compliance_statement='Conforms to drawing and AMS 4027',
                quality_rep='QA',
                date_iso='2026-12-10',
            ),
        )
        ev = evaluate_fair_package(pkg)
        payload = {
            'mode': 'fair',
            'part_name': part_name,
            'passed': ev.overall_status == 'PASS',
            'total_chars': int(ev.total_characteristics),
            'passed_chars': int(ev.passed_characteristics),
        }
    elif mode == 'rfq':
        from kenforma.plm.coupled_rfq_package_brep import (
            build_rfq_package_from_metrics,
            generate_brep_supplier_rfq,
        )
        use_occ_flag = bool(getattr(args, 'use_occ', False))
        rfq = None
        if use_occ_flag:
            from kenforma.export._step.evaluator import FeatureEvaluator
            eval_res = FeatureEvaluator(part).evaluate()
            shape = eval_res[0] if isinstance(eval_res, tuple) else eval_res
            if shape is not None:
                rfq = generate_brep_supplier_rfq(shape, part_name.upper())
        if rfq is None:
            rfq = build_rfq_package_from_metrics(
                part_name.upper(),
                volume_mm3=vol_mm3,
                surface_area_mm2=area_mm2,
                bbox_dims_mm=(lx, ly, lz),
            )
        payload = {
            'mode': 'rfq',
            'part_name': part_name,
            'material_name': rfq.material_name,
            'recommended_process': rfq.recommended_process,
            'finished_mass_kg': round(float(rfq.finished_mass_kg), 4),
            'billet_mass_kg': round(float(rfq.billet_mass_kg), 4),
            'buy_to_fly_ratio': round(float(rfq.buy_to_fly_ratio), 3),
            'lead_time_days': int(rfq.lead_time_days),
            'cost_breaks': [
                {
                    'quantity': int(b.quantity),
                    'unit_material_usd': float(b.unit_material_usd),
                    'unit_machining_usd': float(b.unit_machining_usd),
                    'unit_setup_amortized_usd': float(b.unit_setup_amortized_usd),
                    'unit_total_usd': float(b.unit_total_usd),
                    'extended_total_usd': float(b.extended_total_usd),
                }
                for b in rfq.cost_breaks
            ],
            'package_sha256': rfq.package_sha256,
            'use_occ': use_occ_flag,
            'passed': True,
        }
    elif mode == 'release-gate':
        use_occ_flag = bool(getattr(args, 'use_occ', False))
        rg_kwargs: dict[str, Any] = {'use_occ': use_occ_flag}
        if getattr(args, 'max_mass_kg', None) is not None:
            rg_kwargs['max_mass_kg'] = float(args.max_mass_kg)
        if getattr(args, 'max_carbon_kg', None) is not None:
            rg_kwargs['max_carbon_kg'] = float(args.max_carbon_kg)
        gate = part.release_gate(**rg_kwargs)
        check_dicts = [c.to_dict() for c in gate.checks]
        payload = {
            'mode': 'release-gate',
            'part_name': part_name,
            'stage': gate.stage,
            'verdict': gate.verdict,
            'passed': gate.verdict in ('GO', 'PASS'),
            'passed_checks': int(gate.passed_checks),
            'checks': int(gate.total_checks),
            'check_results': check_dicts,
            'failed_checks': [c for c in check_dicts if not c['passed']],
            'blockers': list(gate.blockers),
            'sha256_seal': gate.sha256_seal,
            'use_occ': use_occ_flag,
        }
        for _attr in ('mass_kg', 'net_co2_kg', 'unit_cost_usd'):
            if hasattr(gate, _attr):
                payload[_attr] = float(getattr(gate, _attr))
    elif mode in MULTIPHYSICS_MODES:
        res = part.analyze(mode, use_occ=bool(getattr(args, 'use_occ', False)))
        payload = result_to_json_dict(mode, part_name, res)
    else:
        print(f"kenforma analyze: unsupported mode {mode!r}", file=sys.stderr)
        return 2

    if getattr(args, 'json', False):
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(f"Analyze [{mode}] {part_name}: passed={payload['passed']}")
        if mode == 'rfq':
            print(
                f"  mass: finished={payload['finished_mass_kg']} kg, "
                f"billet={payload['billet_mass_kg']} kg, "
                f"buy_to_fly={payload['buy_to_fly_ratio']}x"
            )
            breaks_str = ', '.join(
                f"qty={b['quantity']}: ${b['unit_total_usd']:.2f}"
                for b in payload['cost_breaks']
            )
            print(f"  cost_breaks: {breaks_str}")
    return 0


def run_diff_subcommand(args: argparse.Namespace) -> int:
    """Execute ``kenforma diff <revA.kenforma> <revB.kenforma> [--json]``."""
    import json
    from kenforma.part.part_ir_serializer import diff_part_ir, serialize_part_to_ir

    runner = KenformaRunner()
    res_a = runner.run(args.rev_a)
    res_b = runner.run(args.rev_b)
    if (
        res_a.success and res_b.success
        and res_a.assembly is not None and res_b.assembly is not None
        and (res_a.part is None or res_b.part is None)
    ):
        delta = _diff_assemblies(res_a.assembly, res_b.assembly)
        if getattr(args, 'json', False):
            print(json.dumps(delta, indent=2, sort_keys=True))
        else:
            print(
                f"Diff {args.rev_a} -> {args.rev_b}: identical={delta['identical']} "
                f"(+{len(delta['added_instances'])} -{len(delta['removed_instances'])} "
                f"~{len(delta['moved_instances'])} moved "
                f"~{len(delta['modified_instances'])} modified instances, "
                f"+{len(delta['added_mates'])} -{len(delta['removed_mates'])} mates)"
            )
        return 0

    if not res_a.success or res_a.part is None:
        print(f"kenforma diff: failed to build {args.rev_a}", file=sys.stderr)
        return 1
    if not res_b.success or res_b.part is None:
        print(f"kenforma diff: failed to build {args.rev_b}", file=sys.stderr)
        return 1

    ir_a = serialize_part_to_ir(res_a.part)
    ir_b = serialize_part_to_ir(res_b.part)
    delta = diff_part_ir(ir_a, ir_b)

    if getattr(args, 'json', False):
        print(json.dumps(delta, indent=2, sort_keys=True))
    else:
        print(
            f"Diff {args.rev_a} -> {args.rev_b}: identical={delta['identical']} "
            f"(+{len(delta['added_features'])} -{len(delta['removed_features'])} "
            f"~{len(delta['modified_features'])})"
        )
    return 0


def main() -> None:
    """CLI entry point for `kenforma` command."""
    configure_stdio()
    parser = argparse.ArgumentParser(
        prog        = 'kenforma',
        description = 'Kenforma CAD tool — command line interface',
    )
    subparsers = parser.add_subparsers(dest='command', required=True)

    # ── kenforma check ────────────────────────────────────────────────────────
    check_parser = subparsers.add_parser(
        'check',
        help=(
            'Validate .kenforma files — check constraints, DOF, health. '
            'Exits 2 when no .kenforma files were checked'
        ),
        description=(
            'Validate .kenforma files — check constraints, DOF, and health. '
            'Exits 0 when every checked file is clean, 1 when a checked file '
            'warns (an underconstrained sketch is a warning), and 2 when a '
            'file is missing, a check raises, a result has errors (including '
            'a sketch error such as over-constraint), or no .kenforma files '
            'were checked.'
        ),
    )
    check_parser.add_argument(
        'paths',
        nargs   = '+',
        help    = (
            'Files, directories, or globs to check (.kenforma files). '
            'A path or glob that matches nothing exits 2'
        ),
    )
    check_parser.add_argument(
        '-v', '--verbose',
        action  = 'store_true',
        help    = 'Print detailed output for each file',
    )
    check_parser.add_argument(
        '--no-solve',
        action  = 'store_true',
        help    = 'Skip constraint solving (DOF check only, much faster)',
    )
    check_parser.add_argument(
        '--json',
        action  = 'store_true',
        help    = 'Output results as JSON',
    )
    check_parser.add_argument(
        '--param',
        action  = 'append',
        default = None,
        metavar = 'KEY=VAL',
        help    = 'Override a Part.param() value (repeatable, e.g. --param boss_r=15mm)',
    )

    # ── kenforma run ──────────────────────────────────────────────────────────
    run_parser = subparsers.add_parser(
        'run',
        help='Execute a .kenforma file and print the feature tree',
    )
    run_parser.add_argument('file', help='.kenforma file to execute')
    run_parser.add_argument('-v', '--verbose', action='store_true')
    run_parser.add_argument(
        '--configuration',
        metavar='NAME',
        help='Activate this part or assembly configuration after the file runs',
    )
    run_parser.add_argument(
        '--param',
        action='append',
        default=None,
        metavar='KEY=VAL',
        help='Override a Part.param() value (repeatable, e.g. --param boss_r=15mm)',
    )

    # ── kenforma draw ─────────────────────────────────────────────────────────
    # Imported lazily so the drawing module doesn't load on every kenforma
    # invocation. CLI startup latency matters for the editor's hot-reload
    # pipeline.
    from kenforma.drawing._runner import (
        add_draw_subparser, add_autodim_subparser,
    )
    add_draw_subparser(subparsers)
    add_autodim_subparser(subparsers)

    # ── kenforma pull ─────────────────────────────────────────────────────────
    # Same lazy-import shape as the drawing subcommands above: the
    # collaboration package pulls in git plumbing that most invocations
    # never touch.
    from kenforma.collab import add_pull_subparser
    add_pull_subparser(subparsers)

    from kenforma.ui.hour_path import add_tour_subparser
    add_tour_subparser(subparsers)

    from kenforma.geometry.disk_cache import add_cache_subparser
    add_cache_subparser(subparsers)

    from kenforma.mcp.server import add_mcp_subparser
    add_mcp_subparser(subparsers)

    # ── kenforma export ───────────────────────────────────────────────────────
    export_parser = subparsers.add_parser(
        'export',
        help='Export a .kenforma part to step, glb, 3mf, usda, dxf, or parasolid',
    )
    export_parser.add_argument('file', help='.kenforma file to export')
    export_parser.add_argument(
        '--format',
        required=True,
        choices=('step', 'glb', '3mf', 'usda', 'dxf', 'parasolid'),
        help='Target export format',
    )
    export_parser.add_argument(
        '--out',
        required=True,
        help='Destination output file path',
    )
    export_parser.add_argument(
        '--param',
        action='append',
        default=None,
        metavar='KEY=VAL',
        help='Override a Part.param() value (repeatable, e.g. --param boss_r=15mm)',
    )

    # ── kenforma analyze ──────────────────────────────────────────────────────
    from kenforma.part._part_multiphysics_api import ALL_ANALYSIS_MODES as _ANALYZE_MODES
    analyze_parser = subparsers.add_parser(
        'analyze',
        help='Run engineering & multiphysics analysis on a .kenforma file',
    )
    analyze_parser.add_argument('file', nargs='?', help='.kenforma file to analyze')
    analyze_parser.add_argument(
        '--mode',
        required=False,
        choices=_ANALYZE_MODES,
        help='Analysis mode to execute',
    )
    analyze_parser.add_argument(
        '--list-modes',
        action='store_true',
        help='List all supported analysis modes and exit',
    )
    analyze_parser.add_argument(
        '--use-occ',
        action='store_true',
        help='Use live OpenCASCADE B-Rep evaluation when available',
    )
    analyze_parser.add_argument(
        '--max-mass-kg',
        type=float,
        default=None,
        help='Override release-gate maximum mass budget (kg)',
    )
    analyze_parser.add_argument(
        '--max-carbon-kg',
        type=float,
        default=None,
        help='Override release-gate maximum embodied carbon budget (kgCO2e)',
    )
    analyze_parser.add_argument('--json', action='store_true', help='Output report as JSON')

    # ── kenforma diff ─────────────────────────────────────────────────────────
    diff_parser = subparsers.add_parser(
        'diff',
        help='Compute canonical Part IR structural diff between two .kenforma revisions',
    )
    diff_parser.add_argument('rev_a', help='Baseline revision .kenforma file')
    diff_parser.add_argument('rev_b', help='Updated revision .kenforma file')
    diff_parser.add_argument('--json', action='store_true', help='Output diff as JSON')

    from kenforma.sheet_metal._runner_issue70 import (
        register_issue70_subparsers,
        run_render_subcommand,
        run_reverse_engineer_subcommand,
    )
    register_issue70_subparsers(subparsers)

    from kenforma.blender.launcher import (
        register_blender_subparsers,
        run_blender_subcommand,
        run_init_blender_subcommand,
    )
    register_blender_subparsers(subparsers)

    args = parser.parse_args()

    if args.command == 'check':
        from kenforma.parameters import parse_param_overrides
        try:
            param_overrides = parse_param_overrides(getattr(args, 'param', None))
        except ValueError as exc:
            print(f"kenforma check: {exc}", file=sys.stderr)
            sys.exit(2)
        exit_code = kenforma_check(
            paths         = args.paths,
            verbose       = args.verbose,
            no_solve      = args.no_solve,
            output_format = 'json' if args.json else 'text',
            params        = param_overrides or None,
        )
        sys.exit(exit_code)

    elif args.command == 'run':
        from kenforma.parameters import parse_param_overrides
        try:
            param_overrides = parse_param_overrides(getattr(args, 'param', None))
        except ValueError as exc:
            print(f"kenforma run: {exc}", file=sys.stderr)
            sys.exit(2)
        runner = KenformaRunner(verbose=args.verbose)
        result = runner.run(
            args.file, configuration=args.configuration, params=param_overrides or None)
        print(fold_glyphs(result.summary()))
        if result.part:
            print()
            print(result.part.feature_tree_summary())
        sys.exit(0 if result.success else 1)

    elif args.command == 'draw':
        from kenforma.drawing._runner import run_draw_subcommand
        sys.exit(run_draw_subcommand(args))

    elif args.command == 'autodim':
        from kenforma.drawing._runner import run_autodim_subcommand
        sys.exit(run_autodim_subcommand(args))

    elif args.command == 'pull':
        from kenforma.collab import run_pull_subcommand
        sys.exit(run_pull_subcommand(args))

    elif args.command == 'tour':
        from kenforma.ui.hour_path import run_tour_subcommand
        sys.exit(run_tour_subcommand(args))

    elif args.command == 'cache':
        from kenforma.geometry.disk_cache import run_cache_subcommand
        sys.exit(run_cache_subcommand(args))

    elif args.command == 'mcp':
        from kenforma.mcp.server import run_mcp_subcommand
        sys.exit(run_mcp_subcommand(args))

    elif args.command == 'export':
        sys.exit(run_export_subcommand(args))

    elif args.command == 'analyze':
        sys.exit(run_analyze_subcommand(args))

    elif args.command == 'diff':
        sys.exit(run_diff_subcommand(args))

    elif args.command == 'reverse-engineer':
        sys.exit(run_reverse_engineer_subcommand(args))

    elif args.command == 'render':
        sys.exit(run_render_subcommand(args))

    elif args.command == 'blender':
        sys.exit(run_blender_subcommand(args))

    elif args.command == 'init-blender':
        sys.exit(run_init_blender_subcommand(args))


if __name__ == '__main__':
    main()
