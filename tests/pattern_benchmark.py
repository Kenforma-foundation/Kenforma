"""Circular-pattern boolean benchmark (pattern plan PR1).

Times four strategies that assemble the same wheel: a revolved hub,
N lofted blades, and N through-hub holes. ``tests/test_pattern_sector_fuse_occ.py``
from #3393 is not on main; this file rebuilds that hub/blade (the turbine-proxy
sections ``_revolve_hub_and_blade`` used) and adds a patterned hole ring, which
is the 6+6 case the 2026-10-11 plan named.

Strategies
----------
(a) ``pairwise`` — product path: ``FeatureEvaluator._fuse_many`` (pairwise
    ``_fuse_parallel``) of all N blades, then one ``_cut`` per hole.
(b) ``multitool`` — one ``BRepAlgoAPI_Fuse`` with all N blade tools, then
    one ``BRepAlgoAPI_Cut`` with all N hole tools.
(c) ``multitool_parallel_obb`` — (b) with ``SetRunParallel`` and ``SetUseOBB``.
(d) ``cellsbuilder`` — one ``BOPAlgo_CellsBuilder`` pass for
    (hub ∪ blades) − holes.

Each timed trial gets a fresh ``BRepBuilderAPI_Copy`` of hub, blades and
holes so pairwise ``_fuse_many`` / ``_cut`` cannot raise tolerances on
shapes the next strategy still holds. One untimed warm-up of every
strategy runs first. The strategy order rotates across repeats so
pairwise does not always absorb the first-call heap. Reported time is
the median of the timed repeats.

``run_count`` compares every strategy to pairwise on face count, solid
count, ``BRepCheck`` validity and ``|Δvol| ≤ 1e-6 · vol``. ``main``
prints ``MISMATCH`` and exits 1 when any check fails.

Measure under OCC 8.0.1.2 (``ci/occ-gate/occ-8.0.1.2.lock``)::

    python tests/pattern_benchmark.py
    python tests/pattern_benchmark.py --counts 6 24 48 --repeats 3
    python tests/pattern_benchmark.py --edit-last
    python tests/pattern_benchmark.py --edit-last --no-checkpoints
    python tests/pattern_benchmark.py --edit-last --compare-tree /path/to/main

No product code is imported for the multi-tool or CellsBuilder paths;
those call OCC directly. Pairwise is the current evaluator.
"""

from __future__ import annotations

import argparse
import math
import os
import platform
import socket
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm
from tests.bladerow_benchmark import (
    AXIAL_CHORD_MM,
    DISK_Z0_MM,
    DISK_Z1_MM,
    R_HUB_MM,
    TURBINE_ANGLE_STATIONS,
    _closed_rect,
    _feature,
    _index_sketches,
    _polyline,
    airfoil_points,
    solid_report,
    turbine_section_radii,
    turbine_tc,
)

OCC_LOCK = Path('ci/occ-gate/occ-8.0.1.2.lock')
DEFAULT_COUNTS = (6, 24, 48)
DEFAULT_REPEATS = 3
HOLE_RING_R_MM = 16.0
HOLE_RADIUS_MM = 1.0
HOLE_DEPTH_MM = 12.0
PAIRWISE = 'pairwise'
MULTITOOL = 'multitool'
MULTITOOL_PARALLEL_OBB = 'multitool_parallel_obb'
CELLSBUILDER = 'cellsbuilder'
STRATEGIES = (PAIRWISE, MULTITOOL, MULTITOOL_PARALLEL_OBB, CELLSBUILDER)
VOLUME_REL_TOL = 1e-6
# Product path: ``_fuse_many`` → ``_fuse_parallel`` → ``_native_boolean``
# with ``parallel=True`` (``SetRunParallel`` on that one-tool Fuse).
# Sequential ``_cut`` leaves ``parallel=False``.
PAIRWISE_FUSE_RUN_PARALLEL = True
PAIRWISE_CUT_RUN_PARALLEL = False


@dataclass(frozen=True)
class WheelInputs:
    """Hub plus N blade solids and N hole solids, ready to boolean."""

    count: int
    hub: object
    blades: tuple
    holes: tuple
    evaluator: object


@dataclass
class Trial:
    time_s: float
    volume_mm3: float
    n_faces: int
    n_solids: int
    valid: bool
    error: str = ''


@dataclass
class StrategyResult:
    count: int
    strategy: str
    median_s: float
    trials_s: tuple[float, ...]
    volume_mm3: float
    volume_delta_mm3: float
    n_faces: int
    n_solids: int
    valid: bool
    error: str = ''
    trials: list[Trial] = field(default_factory=list)


@dataclass(frozen=True)
class HostInfo:
    occ_version: str
    cpu_count: int | None
    hostname: str
    machine: str


def _part(name):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.steel(),
    )


def six_plus_six_wheel_part(*, count=6, holes=True):
    """Hub + N lofted blades + N holes. #3393's 6+6 wheel, with holes.

    #3393's ``six_plus_six_wheel_part`` fused six airfoil blades and six
    mid-pitch splitters. The approved plan times blades plus holes, so
    the second ring is a cut pattern. Hub and blade match
    ``_revolve_hub_and_blade`` on that PR (turbine-proxy sections).
    """
    part = _part(f'wheel_{count}_{count}')

    @part.sketch(part.XZ_plane, name='hub_sk')
    def hub_sk(sk):
        return _closed_rect(
            sk, 0.0, DISK_Z0_MM, R_HUB_MM, DISK_Z1_MM, 'hub')

    part.revolve(hub_sk, name='Hub')
    sketches = []
    for index, radius in enumerate(turbine_section_radii()):
        plane = part.offset_plane(
            part.YZ_plane, offset=radius * mm, name=f'b_st{index}')
        pts = airfoil_points(
            radius, TURBINE_ANGLE_STATIONS, turbine_tc(radius),
            AXIAL_CHORD_MM)

        def _draw(sk, pts=pts):
            return _polyline(sk, pts, 'section')

        sketches.append(part.sketch(plane, name=f'blade_s{index}')(_draw))
    blade = part.loft(*sketches, name='Blade')
    part.pattern_circular(blade, axis=part.axis.Z, count=count, name='Blades')
    if not holes:
        return part

    @part.sketch(part.XY_plane, name='hole_sk')
    def hole_sk(sk):
        centre = sk.point(HOLE_RING_R_MM * mm, 0.0 * mm)
        sk.circle(centre, radius=HOLE_RADIUS_MM * mm, name='hole')
        sk.constrain(sk.fixed_point(centre))
        return sk

    hole = part.cut_extrude(
        hole_sk, depth=HOLE_DEPTH_MM * mm, direction='+Z',
        symmetric=True, name='Hole')
    part.pattern_circular(hole, axis=part.axis.Z, count=count, name='Holes')
    return part


def wheel_seed_part():
    """Hub revolve, blade loft, and hole extrude — no patterns.

    The hole is an additive extrude so ``_extrude`` returns the cut tool
    rather than a subtracted solid.
    """
    part = _part('wheel_seeds')

    @part.sketch(part.XZ_plane, name='hub_sk')
    def hub_sk(sk):
        return _closed_rect(
            sk, 0.0, DISK_Z0_MM, R_HUB_MM, DISK_Z1_MM, 'hub')

    part.revolve(hub_sk, name='Hub')
    sketches = []
    for index, radius in enumerate(turbine_section_radii()):
        plane = part.offset_plane(
            part.YZ_plane, offset=radius * mm, name=f'b_st{index}')
        pts = airfoil_points(
            radius, TURBINE_ANGLE_STATIONS, turbine_tc(radius),
            AXIAL_CHORD_MM)

        def _draw(sk, pts=pts):
            return _polyline(sk, pts, 'section')

        sketches.append(part.sketch(plane, name=f'blade_s{index}')(_draw))
    part.loft(*sketches, name='Blade')

    @part.sketch(part.XY_plane, name='hole_sk')
    def hole_sk(sk):
        centre = sk.point(HOLE_RING_R_MM * mm, 0.0 * mm)
        sk.circle(centre, radius=HOLE_RADIUS_MM * mm, name='hole')
        sk.constrain(sk.fixed_point(centre))
        return sk

    part.extrude(
        hole_sk, depth=HOLE_DEPTH_MM * mm, direction='+Z',
        symmetric=True, name='Hole')
    return part


def _circular_placements(count):
    """Identity plus ``count-1`` rotations about +Z, matching the product."""
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    out = [gp_Trsf()]
    if count <= 1:
        return out
    step = 2.0 * math.pi / count
    for index in range(1, count):
        trsf = gp_Trsf()
        trsf.SetRotation(axis, step * index)
        out.append(trsf)
    return out


def build_wheel_inputs(count):
    """Build hub, N blade copies, and N hole copies. Not timed."""
    from kenforma.export.step import FeatureEvaluator

    if count < 1:
        raise ValueError(f'count must be >= 1, got {count}')
    part = wheel_seed_part()
    evaluator = FeatureEvaluator(part, posed=False)
    _index_sketches(evaluator, part)
    hub = evaluator._revolve(
        _feature(part, 'Hub'), _feature(part, 'Hub').params)
    blade = evaluator._loft(
        _feature(part, 'Blade'), _feature(part, 'Blade').params)
    hole = evaluator._extrude(
        _feature(part, 'Hole'), _feature(part, 'Hole').params)
    blades = []
    holes = []
    for trsf in _circular_placements(count):
        blades.append(evaluator._apply_transform(blade, trsf, copy=True))
        holes.append(evaluator._apply_transform(hole, trsf, copy=True))
    return WheelInputs(
        count=count,
        hub=hub,
        blades=tuple(blades),
        holes=tuple(holes),
        evaluator=evaluator,
    )


def copy_shape(shape):
    """Deep B-rep copy. ``copyGeom=True``, no triangulation."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy

    return BRepBuilderAPI_Copy(shape, True, False).Shape()


def copy_wheel_inputs(inputs: WheelInputs) -> WheelInputs:
    """Fresh TShapes for one strategy trial. Evaluator is method-only."""
    return WheelInputs(
        count=inputs.count,
        hub=copy_shape(inputs.hub),
        blades=tuple(copy_shape(blade) for blade in inputs.blades),
        holes=tuple(copy_shape(hole) for hole in inputs.holes),
        evaluator=inputs.evaluator,
    )


def _require_done(op, label):
    if hasattr(op, 'HasErrors') and op.HasErrors():
        raise RuntimeError(f'{label} reported errors')
    if not op.IsDone():
        raise RuntimeError(f'{label} failed')
    return op.Shape()


def _list_of_shapes(shapes):
    from OCC.Core.TopTools import TopTools_ListOfShape

    out = TopTools_ListOfShape()
    for shape in shapes:
        out.Append(shape)
    return out


def _multi_boolean(operation, argument, tools, *, parallel, obb):
    """One ``SetArguments`` / ``SetTools`` / ``Build``."""
    op = operation()
    op.SetArguments(_list_of_shapes((argument,)))
    op.SetTools(_list_of_shapes(tools))
    setter = getattr(op, 'SetNonDestructive', None)
    if callable(setter):
        setter(True)
    if hasattr(op, 'SetRunParallel'):
        op.SetRunParallel(bool(parallel))
    if hasattr(op, 'SetUseOBB'):
        op.SetUseOBB(bool(obb))
    op.Build()
    return _require_done(
        op, f'{operation.__name__} parallel={parallel} obb={obb}')


def strategy_pairwise(inputs: WheelInputs):
    """Current product path: pairwise ``_fuse_many``, then one ``_cut`` each."""
    ev = inputs.evaluator
    result = ev._fuse_many(inputs.hub, list(inputs.blades))
    for hole in inputs.holes:
        result = ev._cut(result, hole)
    return result


def strategy_multitool(inputs: WheelInputs, *, parallel=False, obb=False):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse

    fused = _multi_boolean(
        BRepAlgoAPI_Fuse, inputs.hub, inputs.blades,
        parallel=parallel, obb=obb)
    return _multi_boolean(
        BRepAlgoAPI_Cut, fused, inputs.holes,
        parallel=parallel, obb=obb)


def strategy_multitool_parallel_obb(inputs: WheelInputs):
    return strategy_multitool(inputs, parallel=True, obb=True)


def strategy_cellsbuilder(inputs: WheelInputs):
    """(hub ∪ blades) − holes in one ``BOPAlgo_CellsBuilder`` pass."""
    from OCC.Core.BOPAlgo import BOPAlgo_CellsBuilder

    builder = BOPAlgo_CellsBuilder()
    arguments = [inputs.hub, *inputs.blades, *inputs.holes]
    builder.SetArguments(_list_of_shapes(arguments))
    setter = getattr(builder, 'SetNonDestructive', None)
    if callable(setter):
        setter(True)
    builder.Perform()
    if hasattr(builder, 'HasErrors') and builder.HasErrors():
        raise RuntimeError('BOPAlgo_CellsBuilder reported errors')

    # Material 1 on every keep cell: default material 0 leaves
    # RemoveInternalBoundaries as a no-op (N+1 solids). The same
    # positive material merges (hub ∪ blades) after the holes are
    # avoided.
    avoid = _list_of_shapes(inputs.holes)
    for keep in (inputs.hub, *inputs.blades):
        builder.AddToResult(_list_of_shapes((keep,)), avoid, 1, False)
    if hasattr(builder, 'RemoveInternalBoundaries'):
        builder.RemoveInternalBoundaries()
    shape = builder.Shape()
    if shape is None or (hasattr(shape, 'IsNull') and shape.IsNull()):
        raise RuntimeError('BOPAlgo_CellsBuilder produced an empty shape')
    return shape


STRATEGY_FNS: dict[str, Callable[[WheelInputs], object]] = {
    PAIRWISE: strategy_pairwise,
    MULTITOOL: strategy_multitool,
    MULTITOOL_PARALLEL_OBB: strategy_multitool_parallel_obb,
    CELLSBUILDER: strategy_cellsbuilder,
}


def brepcheck_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    return bool(BRepCheck_Analyzer(shape).IsValid())


def measure_shape(shape) -> tuple[float, int, int, bool]:
    volume, n_faces, n_solids = solid_report(shape)
    return volume, n_faces, n_solids, brepcheck_valid(shape)


def run_strategy_once(name: str, inputs: WheelInputs) -> Trial:
    started = time.perf_counter()
    try:
        shape = STRATEGY_FNS[name](inputs)
        elapsed = time.perf_counter() - started
        volume, n_faces, n_solids, valid = measure_shape(shape)
        return Trial(
            time_s=elapsed, volume_mm3=volume, n_faces=n_faces,
            n_solids=n_solids, valid=valid)
    except Exception as exc:
        elapsed = time.perf_counter() - started
        return Trial(
            time_s=elapsed, volume_mm3=float('nan'), n_faces=0,
            n_solids=0, valid=False, error=f'{type(exc).__name__}: {exc}')


def _result_from_trials(count: int, name: str, trials: list[Trial]) -> StrategyResult:
    times = tuple(trial.time_s for trial in trials)
    median_s = statistics.median(times)
    chosen = min(trials, key=lambda trial: abs(trial.time_s - median_s))
    return StrategyResult(
        count=count,
        strategy=name,
        median_s=median_s,
        trials_s=times,
        volume_mm3=chosen.volume_mm3,
        volume_delta_mm3=0.0,
        n_faces=chosen.n_faces,
        n_solids=chosen.n_solids,
        valid=chosen.valid,
        error=chosen.error,
        trials=trials,
    )


def _rotated_order(repeat: int) -> tuple[str, ...]:
    shift = repeat % len(STRATEGIES)
    return STRATEGIES[shift:] + STRATEGIES[:shift]


def run_count(count: int, *, repeats: int, warmup: bool = True) -> list[StrategyResult]:
    """Time every strategy, then compare faces / solids / valid / Δvol.

    Each invocation (warm-up or timed) receives a deep copy of the
    seeds. Warm-up is untimed. Repeat *r* runs strategies in order
    ``STRATEGIES[r:] + STRATEGIES[:r]``.
    """
    if repeats < 1:
        raise ValueError(f'repeats must be >= 1, got {repeats}')
    inputs = build_wheel_inputs(count)
    if warmup:
        for name in STRATEGIES:
            run_strategy_once(name, copy_wheel_inputs(inputs))
    by_name = {name: [] for name in STRATEGIES}
    for repeat in range(repeats):
        for name in _rotated_order(repeat):
            by_name[name].append(
                run_strategy_once(name, copy_wheel_inputs(inputs)))
    rows = [
        _result_from_trials(inputs.count, name, by_name[name])
        for name in STRATEGIES
    ]
    pairwise = next(row for row in rows if row.strategy == PAIRWISE)
    for row in rows:
        if row.error or pairwise.error:
            row.volume_delta_mm3 = float('nan')
        else:
            row.volume_delta_mm3 = row.volume_mm3 - pairwise.volume_mm3
    return rows


def equality_mismatches(rows: list[StrategyResult]) -> list[str]:
    """Faces, solids, BRepCheck and ``|Δvol| ≤ 1e-6 · vol`` vs pairwise."""
    by_count: dict[int, list[StrategyResult]] = {}
    for row in rows:
        by_count.setdefault(row.count, []).append(row)
    messages = []
    for count, group in by_count.items():
        pairwise = next(row for row in group if row.strategy == PAIRWISE)
        if pairwise.error:
            messages.append(f'MISMATCH N={count} `{PAIRWISE}`: {pairwise.error}')
        for row in group:
            if row.strategy == PAIRWISE:
                continue
            prefix = f'MISMATCH N={count} `{row.strategy}`'
            if row.error or pairwise.error:
                messages.append(f'{prefix}: {row.error or pairwise.error}')
                continue
            if row.n_faces != pairwise.n_faces:
                messages.append(
                    f'{prefix}: faces {row.n_faces} != pairwise {pairwise.n_faces}')
            if row.n_solids != pairwise.n_solids:
                messages.append(
                    f'{prefix}: solids {row.n_solids} != pairwise {pairwise.n_solids}')
            if row.valid != pairwise.valid:
                messages.append(
                    f'{prefix}: BRepCheck {row.valid} != pairwise {pairwise.valid}')
            limit = VOLUME_REL_TOL * abs(pairwise.volume_mm3)
            if abs(row.volume_delta_mm3) > limit:
                messages.append(
                    f'{prefix}: |Δvol|={abs(row.volume_delta_mm3):.6e} '
                    f'> {VOLUME_REL_TOL:g}·vol={limit:.6e}')
    return messages


def run_benchmark(
    counts=DEFAULT_COUNTS,
    *,
    repeats=DEFAULT_REPEATS,
    warmup: bool = True,
) -> list[StrategyResult]:
    rows = []
    for count in counts:
        rows.extend(run_count(int(count), repeats=int(repeats), warmup=warmup))
    return rows


def occ_version() -> str:
    import OCC

    return str(OCC.VERSION)


def host_info() -> HostInfo:
    try:
        version = occ_version()
    except Exception:
        version = 'unavailable'
    return HostInfo(
        occ_version=version,
        cpu_count=os.cpu_count(),
        hostname=socket.gethostname(),
        machine=platform.machine(),
    )


def pairwise_parallel_note() -> str:
    fuse = 'on' if PAIRWISE_FUSE_RUN_PARALLEL else 'off'
    cut = 'on' if PAIRWISE_CUT_RUN_PARALLEL else 'off'
    return (
        f'pairwise RunParallel: Fuse {fuse} (each `_fuse_parallel`), '
        f'Cut {cut} (each `_cut`). Speedup vs pairwise is on top of '
        'already-threaded one-tool fuses, not vs a serial fold.'
    )


def format_markdown(
    rows: list[StrategyResult],
    *,
    repeats: int = DEFAULT_REPEATS,
    version: str | None = None,
    host: HostInfo | None = None,
) -> str:
    info = host or host_info()
    if version is None:
        version = info.occ_version
    cpus = 'unknown' if info.cpu_count is None else str(info.cpu_count)
    lines = [
        '# Circular-pattern boolean benchmark',
        '',
        f'OCC.VERSION: {version}',
        f'cpu_count: {cpus}',
        f'Machine: {info.hostname} ({info.machine})',
        f'Lock: `{OCC_LOCK.as_posix()}`',
        f'Repeats: {repeats} (median), plus one untimed warm-up; '
        'strategy order rotates across repeats.',
        pairwise_parallel_note(),
        'BRepCheck column: "valid" means `BRepCheck_Analyzer.IsValid()` '
        'only. It does not detect self-intersection (#3337).',
        'Fixture: revolved turbine-proxy hub + N lofted blades + N holes '
        f'(ring r={HOLE_RING_R_MM:g} mm, hole r={HOLE_RADIUS_MM:g} mm, '
        'symmetric through the disk). '
        '`tests/test_pattern_sector_fuse_occ.py` is not on main; hub/blade '
        'match #3393 `_revolve_hub_and_blade`.',
        'Timed region: boolean strategy only. Seed revolve/loft/extrude, '
        '`copy=True` placements and per-trial `BRepBuilderAPI_Copy` are '
        'outside the clock.',
        '',
        '| N | Strategy | Time (s) | Trials (s) | Volume (mm³) | '
        'Δ vol vs pairwise (mm³) | Faces | Solids | BRepCheck |',
        '|---|----------|----------|------------|--------------|'
        '-------------------------|-------|--------|-----------|',
    ]
    for row in rows:
        if row.error:
            valid = f'error: {row.error}'
            volume = '—'
            delta = '—'
            faces = '—'
            solids = '—'
        else:
            valid = 'valid' if row.valid else 'invalid'
            volume = f'{row.volume_mm3:.6f}'
            delta = f'{row.volume_delta_mm3:+.6f}'
            faces = str(row.n_faces)
            solids = str(row.n_solids)
        trials = ' / '.join(f'{t:.4f}' for t in row.trials_s)
        lines.append(
            f'| {row.count} | `{row.strategy}` | {row.median_s:.4f} | '
            f'{trials} | {volume} | {delta} | {faces} | {solids} | {valid} |'
        )
    return '\n'.join(lines) + '\n'


DEFAULT_EDIT_LAST = (
    Path('examples/micro_turbojet/micro_turbojet_compressor.kenforma'),
    Path('examples/filleted_block.kenforma'),
    Path('examples/open_box.kenforma'),
)
_SI_KEYS = ('radius_si', 'depth_si', 'distance_si')
_NON_SOLID_KINDS = frozenset({
    'sketch', 'plane', 'datum', 'datum_plane', 'axis', 'point',
    'helix', 'polyline_path', 'wrapped_section',
    'derived_sketch',
})


@dataclass
class EditLastResult:
    path: str
    feature: str
    kind: str
    key: str
    checkpoints: bool
    median_s: float
    trials_s: tuple[float, ...]
    volume_mm3: float
    n_faces: int
    geometry_hash: str
    resume_through: int | None
    error: str = ''


def last_nudgeable_feature(part):
    """Last solid feature with an SI dimension the harness can edit."""
    for feature in reversed(list(getattr(part, '_features', ()) or ())):
        if getattr(feature, 'kind', '') in _NON_SOLID_KINDS:
            continue
        params = getattr(feature, 'params', None) or {}
        if any(params.get(key) for key in _SI_KEYS):
            return feature
    return None


def nudge_feature(node, factor: float = 1.05):
    """Multiply the first SI dimension on ``node``. Returns ``(key, value)``."""
    params = node.params
    for key in _SI_KEYS:
        value = params.get(key)
        if value:
            params[key] = float(value) * factor
            return key, params[key]
    raise ValueError(
        f'no SI dimension on {getattr(node, "name", "?")} '
        f'({getattr(node, "kind", "?")})',
    )


def _load_part(path: Path):
    from kenforma.runner import KenformaRunner

    result = KenformaRunner(solve_sketches=False).run(str(path))
    if not result.success or result.part is None:
        raise RuntimeError(f'{path} did not build')
    return result.part


def run_edit_last_once(path: Path, *, checkpoints: bool) -> EditLastResult:
    """Populate the cache, edit the last feature, time the rebuild.

    Each call uses a fresh cache directory so a whole-part hit from
    the other column cannot skip prefix stores.
    """
    import tempfile

    from kenforma.export.step import FeatureEvaluator
    from kenforma.geometry.disk_cache import (
        CACHE_DIR_ENV,
        CHECKPOINTS_ENV,
        last_checkpoint_resume,
        reset_stats,
    )
    from kenforma.geometry.hashing import part_geometry_hash

    previous = os.environ.get(CHECKPOINTS_ENV)
    previous_dir = os.environ.get(CACHE_DIR_ENV)
    tmp = tempfile.TemporaryDirectory(prefix='kenforma-edit-last-')
    try:
        os.environ[CHECKPOINTS_ENV] = '1' if checkpoints else '0'
        os.environ[CACHE_DIR_ENV] = tmp.name
        reset_stats()
        part = _load_part(path)
        FeatureEvaluator(part).evaluate()
        node = last_nudgeable_feature(part)
        if node is None:
            raise RuntimeError(f'{path}: no nudgeable solid feature')
        key, _value = nudge_feature(node)
        reset_stats()
        started = time.perf_counter()
        _compound, shapes = FeatureEvaluator(part).evaluate()
        elapsed = time.perf_counter() - started
        volume, n_faces, _n_solids, _valid = measure_shape(shapes[0])
        return EditLastResult(
            path=path.as_posix(),
            feature=str(node.name),
            kind=str(node.kind),
            key=key,
            checkpoints=checkpoints,
            median_s=elapsed,
            trials_s=(elapsed,),
            volume_mm3=volume,
            n_faces=n_faces,
            geometry_hash=part_geometry_hash(part),
            resume_through=last_checkpoint_resume(),
        )
    except Exception as exc:
        return EditLastResult(
            path=path.as_posix(),
            feature='',
            kind='',
            key='',
            checkpoints=checkpoints,
            median_s=float('nan'),
            trials_s=(),
            volume_mm3=float('nan'),
            n_faces=0,
            geometry_hash='',
            resume_through=None,
            error=f'{type(exc).__name__}: {exc}',
        )
    finally:
        if previous is None:
            os.environ.pop(CHECKPOINTS_ENV, None)
        else:
            os.environ[CHECKPOINTS_ENV] = previous
        if previous_dir is None:
            os.environ.pop(CACHE_DIR_ENV, None)
        else:
            os.environ[CACHE_DIR_ENV] = previous_dir
        tmp.cleanup()


def run_edit_last_benchmark(
    paths=DEFAULT_EDIT_LAST,
    *,
    repeats: int = DEFAULT_REPEATS,
) -> list[EditLastResult]:
    """Median edit-the-last-feature time, checkpoints on and off.

    Off is the whole-part cache only (main before this PR). On is
    head. Both run on this process, same host, same OCC.
    """
    rows = []
    for path in paths:
        path = Path(path)
        for checkpoints in (False, True):
            trials = [
                run_edit_last_once(path, checkpoints=checkpoints)
                for _ in range(repeats)
            ]
            failed = next((trial for trial in trials if trial.error), None)
            if failed is not None:
                rows.append(failed)
                continue
            times = tuple(trial.median_s for trial in trials)
            median_s = statistics.median(times)
            chosen = min(trials, key=lambda trial: abs(trial.median_s - median_s))
            rows.append(EditLastResult(
                path=chosen.path,
                feature=chosen.feature,
                kind=chosen.kind,
                key=chosen.key,
                checkpoints=checkpoints,
                median_s=median_s,
                trials_s=times,
                volume_mm3=chosen.volume_mm3,
                n_faces=chosen.n_faces,
                geometry_hash=chosen.geometry_hash,
                resume_through=chosen.resume_through,
            ))
    return rows


def format_edit_last_markdown(
    rows: list[EditLastResult],
    *,
    repeats: int = DEFAULT_REPEATS,
    host: HostInfo | None = None,
) -> str:
    info = host or host_info()
    cpus = 'unknown' if info.cpu_count is None else str(info.cpu_count)
    lines = [
        '# Edit-the-last-feature rebuild',
        '',
        f'OCC.VERSION: {info.occ_version}',
        f'cpu_count: {cpus}',
        f'Machine: {info.hostname} ({info.machine})',
        f'Lock: `{OCC_LOCK.as_posix()}`',
        f'Repeats: {repeats} (median). Timed region is '
        '`FeatureEvaluator.evaluate` after the last solid feature\'s SI '
        'dimension is multiplied by 1.05. The first evaluate (cache '
        'populate) is outside the clock.',
        '``checkpoints=off`` is the whole-part disk cache only (main). '
        '``checkpoints=on`` is per-feature prefixes (head). Same host, '
        'same process, same OCC.',
        '',
        '| Example | Feature | Checkpoints | Time (s) | Trials (s) | '
        'Volume (mm³) | Faces | Resume | Geometry hash |',
        '|---|---|---|---|---|---|---|---|---|',
    ]
    for row in rows:
        if row.error:
            lines.append(
                f'| `{row.path}` | — | '
                f'{"on" if row.checkpoints else "off"} | — | — | — | — | — | '
                f'error: {row.error} |',
            )
            continue
        trials = ' / '.join(f'{t:.4f}' for t in row.trials_s)
        resume = '—' if row.resume_through is None else str(row.resume_through)
        lines.append(
            f'| `{row.path}` | `{row.feature}` ({row.kind} {row.key}) | '
            f'{"on" if row.checkpoints else "off"} | {row.median_s:.4f} | '
            f'{trials} | {row.volume_mm3:.6f} | {row.n_faces} | {resume} | '
            f'`{row.geometry_hash}` |',
        )
    return '\n'.join(lines) + '\n'


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description='Time circular-pattern boolean strategies on the 6+6 wheel.')
    parser.add_argument(
        '--counts', type=int, nargs='+', default=list(DEFAULT_COUNTS),
        help='Pattern counts (default: 6 24 48).')
    parser.add_argument(
        '--repeats', type=int, default=DEFAULT_REPEATS,
        help='Trials per strategy; reported time is the median (default: 3).')
    parser.add_argument(
        '--edit-last', nargs='*', metavar='PART',
        help='Time edit-the-last-feature rebuild (default: turbojet '
             'compressor, filleted_block, open_box).')
    parser.add_argument(
        '--no-checkpoints', action='store_true',
        help='With --edit-last, measure only the whole-part cache (main).')
    parser.add_argument(
        '--compare-tree', metavar='DIR',
        help='Also time DIR (a kenforma checkout, typically main) with '
             'checkpoints off via tests/edit_last_main.py.')
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = _parse_args(argv)
    try:
        info = host_info()
    except Exception as exc:
        print(f'pythonocc-core is required: {exc}', file=sys.stderr)
        return 2
    print(f'OCC.VERSION={info.occ_version}', file=sys.stderr)
    print(f'cpu_count={info.cpu_count} machine={info.hostname} ({info.machine})',
          file=sys.stderr)
    if args.edit_last is not None:
        paths = [Path(item) for item in args.edit_last] or list(DEFAULT_EDIT_LAST)
        rows = run_edit_last_benchmark(paths, repeats=args.repeats)
        if args.no_checkpoints:
            rows = [row for row in rows if not row.checkpoints]
        sys.stdout.write(format_edit_last_markdown(
            rows, repeats=args.repeats, host=info))
        if args.compare_tree:
            import subprocess
            script = REPO_ROOT / 'tests' / 'edit_last_main.py'
            compare = subprocess.run(
                [sys.executable, str(script), args.compare_tree,
                 *[str(path) for path in paths]],
                check=False,
            )
            if compare.returncode != 0:
                return compare.returncode
        if any(row.error for row in rows):
            return 1
        return 0
    print(pairwise_parallel_note(), file=sys.stderr)
    rows = run_benchmark(args.counts, repeats=args.repeats)
    sys.stdout.write(format_markdown(
        rows, repeats=args.repeats, host=info))
    mismatches = equality_mismatches(rows)
    if mismatches:
        for line in mismatches:
            print(line, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
