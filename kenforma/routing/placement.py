"""Component placement for pipe routing (pipe-routing M3, stage 2).

:func:`place_components` moves the movable components of a
:class:`~kenforma.routing.pid.RoutingGraph` so the weighted pipe
length between their ports is short, while every movable box (grown by
its ``margin``) stays inside the envelope, clear of the other
components and clear of the keep-out boxes. Rigid lines count their
Manhattan (L1) length, hoses their straight (L2) length, each times the
line's ``dp_weight``.

The solver is ``scipy.optimize.differential_evolution`` over
``(x, y, z, yaw)`` per movable component, with yaw taken in 90 degree
steps, followed by a Powell polish of the positions. The run is
deterministic for a given ``seed``. Overlaps are a penalty, not a hard
constraint, so the result says whether it is clear: ``success`` is True
only when no reported overlap or envelope excess is left.

All lengths are millimetres. Plain numpy and scipy; no OCC.
"""

from __future__ import annotations

import inspect
import math
from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np

from kenforma.pid.errors import PidError
from kenforma.routing.pid import RoutingGraph, _yaw, rotate_z

# Boxes are grown by this much inside the objective, so the tiny
# residual the quadratic penalty leaves never shows up as an overlap of
# the true boxes.
_SKIN_MM = 0.01
_REPORT_TOL_MM = 1e-9


@dataclass(frozen=True)
class Box:
    """Axis-aligned world box ``lo``..``hi`` in mm."""

    lo: tuple[float, float, float]
    hi: tuple[float, float, float]

    def __post_init__(self):
        lo = tuple(float(v) for v in self.lo)
        hi = tuple(float(v) for v in self.hi)
        if len(lo) != 3 or len(hi) != 3:
            raise PidError('A box needs lo and hi as (x, y, z) in mm.')
        if not all(a < b for a, b in zip(lo, hi)):
            raise PidError('A box needs lo < hi in X, Y and Z.')
        object.__setattr__(self, 'lo', lo)
        object.__setattr__(self, 'hi', hi)


@dataclass(frozen=True)
class PlacementResult:
    """Where :func:`place_components` put each movable component."""

    poses: dict            # {id: (x, y, z, yaw_deg)} for movable components
    transforms: dict       # {id: 4x4 nested list, mm} for every component
    wirelength: float      # weighted L1/L2 port-to-port length, mm
    objective: float       # wirelength plus the overlap penalty
    overlaps: tuple        # ((a, b, depth_mm), ...); b may be 'keep_out[i]'
    outside: tuple         # ((id, excess_mm), ...) beyond the envelope
    success: bool
    graph: RoutingGraph    # the input graph with the poses applied


def pose_transform(position, yaw_deg) -> list[list[float]]:
    """4x4 world transform (mm) for a position and a 90-degree yaw about +Z."""
    yaw_deg = _yaw(yaw_deg, 'pose_transform')
    c0 = rotate_z((1.0, 0.0, 0.0), yaw_deg)
    c1 = rotate_z((0.0, 1.0, 0.0), yaw_deg)
    x, y, z = (float(v) for v in position)
    return [
        [c0[0], c1[0], 0.0, x],
        [c0[1], c1[1], 0.0, y],
        [0.0, 0.0, 1.0, z],
        [0.0, 0.0, 0.0, 1.0],
    ]


def weighted_wirelength(graph: RoutingGraph) -> float:
    """Sum of ``dp_weight`` x port-to-port length at the graph's poses."""
    total = 0.0
    for line in graph.lines:
        a, _ = graph.port_world(*line.src)
        b, _ = graph.port_world(*line.dst)
        d = [p - q for p, q in zip(a, b)]
        if line.routing_class == 'hose':
            length = math.sqrt(sum(v * v for v in d))
        else:
            length = sum(abs(v) for v in d)
        total += line.dp_weight * length
    return total


def _box_of(center, half, grow=0.0):
    lo = tuple(c - h - grow for c, h in zip(center, half))
    hi = tuple(c + h + grow for c, h in zip(center, half))
    return lo, hi


def _depth(a, b) -> float:
    """Penetration depth of two (lo, hi) boxes; 0 when they do not overlap."""
    ext = [min(a[1][i], b[1][i]) - max(a[0][i], b[0][i]) for i in range(3)]
    if min(ext) <= 0.0:
        return 0.0
    return min(ext)


def _excess(box, env: Box) -> float:
    return sum(max(0.0, env.lo[i] - box[0][i]) + max(0.0, box[1][i] - env.hi[i])
               for i in range(3))


def _boxes(graph: RoutingGraph, grow: float):
    return {cid: _box_of(c.position, c.half_extents(), grow)
            for cid, c in graph.components.items()}


def _violations(graph: RoutingGraph, envelope: Box, keep_out: Sequence[Box], grow: float):
    boxes = _boxes(graph, grow)
    movable = [c.id for c in graph.movable()]
    others = sorted(graph.components)
    overlaps = []
    for i, a in enumerate(movable):
        for b in others:
            if b == a or (b in movable and movable.index(b) < i):
                continue
            d = _depth(boxes[a], boxes[b])
            if d > _REPORT_TOL_MM:
                overlaps.append((a, b, d))
        for k, ko in enumerate(keep_out):
            d = _depth(boxes[a], (ko.lo, ko.hi))
            if d > _REPORT_TOL_MM:
                overlaps.append((a, f'keep_out[{k}]', d))
    inner = Box(tuple(v + grow for v in envelope.lo), tuple(v - grow for v in envelope.hi))
    outside = []
    for a in movable:
        e = _excess(boxes[a], inner)
        if e > _REPORT_TOL_MM:
            outside.append((a, e))
    return overlaps, outside


def place_components(graph: RoutingGraph, envelope: Box, *,
                     keep_out: Iterable[Box] = (), seed: int = 0,
                     maxiter: int = 200, popsize: int = 15) -> PlacementResult:
    """Place the movable components; see the module docstring.

    ``envelope`` bounds every movable box (margin included). ``keep_out``
    boxes must stay empty. Fixed components keep their pose.
    """
    from scipy.optimize import differential_evolution, minimize

    if not isinstance(envelope, Box):
        raise PidError('envelope must be a kenforma.routing.placement.Box.')
    keep_out = tuple(keep_out)
    if not all(isinstance(k, Box) for k in keep_out):
        raise PidError('keep_out must hold kenforma.routing.placement.Box items.')
    movable = [c.id for c in graph.movable()]
    weight = sum(line.dp_weight for line in graph.lines)
    penalty = 1.0e4 * (1.0 + weight)

    def pose_map(v):
        out = {}
        for i, cid in enumerate(movable):
            x, y, z, q = v[4 * i:4 * i + 4]
            out[cid] = (float(x), float(y), float(z), int(round(q)) % 4 * 90)
        return out

    def cost(v):
        placed = graph.with_poses(pose_map(v))
        overlaps, outside = _violations(placed, envelope, keep_out, _SKIN_MM)
        pen = sum(d * d for _, _, d in overlaps) + sum(e * e for _, e in outside)
        return weighted_wirelength(placed) + penalty * pen

    if movable:
        bounds = []
        for _ in movable:
            bounds += [(envelope.lo[0], envelope.hi[0]), (envelope.lo[1], envelope.hi[1]),
                       (envelope.lo[2], envelope.hi[2]), (0, 3)]
        integrality = [False, False, False, True] * len(movable)
        kwargs = dict(maxiter=maxiter, popsize=popsize, polish=False, tol=1e-8,
                      init='latinhypercube', integrality=integrality, updating='immediate')
        params = inspect.signature(differential_evolution).parameters
        if 'rng' in params:
            kwargs['rng'] = np.random.default_rng(seed)
        else:  # pragma: no cover - scipy < 1.15
            kwargs['seed'] = seed
        best = np.asarray(differential_evolution(cost, bounds, **kwargs).x, dtype=float)
        yaws = best[3::4].round()
        cont = np.delete(best, np.arange(3, best.size, 4))

        def cost_xyz(c):
            v = np.insert(c, np.arange(3, c.size + 1, 3), yaws)
            return cost(v)

        cbounds = [b for i, b in enumerate(bounds) if i % 4 != 3]
        for _ in range(2):
            res = minimize(cost_xyz, cont, method='Powell', bounds=cbounds,
                           options={'xtol': 1e-6, 'ftol': 1e-12, 'maxfev': 20000})
            if res.fun <= cost_xyz(cont):
                cont = np.asarray(res.x, dtype=float)
        final = np.insert(cont, np.arange(3, cont.size + 1, 3), yaws)
        poses = pose_map(final)
    else:
        poses = {}
    placed = graph.with_poses(poses)
    overlaps, outside = _violations(placed, envelope, keep_out, 0.0)
    wl = weighted_wirelength(placed)
    pen = sum(d * d for _, _, d in overlaps) + sum(e * e for _, e in outside)
    transforms = {cid: pose_transform(c.position, c.yaw_deg)
                  for cid, c in sorted(placed.components.items())}
    return PlacementResult(
        poses=poses, transforms=transforms, wirelength=wl,
        objective=wl + penalty * pen, overlaps=tuple(overlaps),
        outside=tuple(outside), success=not overlaps and not outside,
        graph=placed,
    )
