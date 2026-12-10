"""
kenforma.assembly.clearances
============================
Pairs of placed instances that sit closer than a clearance floor.

``Assembly.clearances(min_clearance=10 * mm)`` lists every pair of
live instances whose minimum boundary distance is below the floor,
with the distance and one closest point pair. It reuses the clash
query's pieces: the same placed solids (``_PrecheckCache.world_solid``),
the same sweep-and-prune over instance boxes, here grown by the
floor, and the same ``BRepExtrema_DistShapeShape`` call
(``_boundary_extrema``). Only top-level instances
(``assembly.instances``) are considered; members of inserted
subassemblies are not walked. Each box-overlapping pair costs one
BRepExtrema query, counted on
:func:`kenforma.assembly.clash.last_clash_work` ``extrema``.

What counts
-----------
* A pair below the floor is reported, including distance 0.
  Volume interference sits at 0. Flush contact is listed; a
  measured sliver above 0 (below the clash contact band) is left
  as measured, not forced to 0. Use :meth:`Assembly.clashes` to
  tell interference from contact. A part buried in another part's
  material is listed at 0 even when BRepExtrema reports a shell
  gap (the same ``_shell_contained`` check
  :func:`kenforma.assembly.clash.find_clashes` uses). The listed
  point is the first TopExp vertex of the contained solid that
  classifies inside both (not ``OUT``, clash contact band),
  reported as both ``point_a`` and ``point_b``. Shell samples and
  each extrema ``PointOnShape`` are tried next. If none classify
  inside both, the inner solid's extrema ``PointOnShape`` is used
  twice: the side whose first vertex lies in the other, else
  ``PointOnShape1``.
* ``ignore_mated=True`` (default) skips pairs that share a live
  (unsuppressed) mate, including a pair that really overlaps. A
  flange bolted to its port is meant to touch; mated interference
  is reported only by :meth:`Assembly.clashes`.
* Suppressed instances and instances with no ``Part`` are skipped, as
  in :func:`kenforma.assembly.clash.find_clashes`.
* Only the first evaluated solid of a multi-body part is checked,
  the same as :func:`kenforma.assembly.clash.find_clashes`.

Honesty
-------
pythonocc-core is required past two instances; without it this
raises :class:`~kenforma.assembly.clash.ClashUnavailableError`. A pair
whose distance query has no solution raises
:class:`~kenforma.assembly.clash.NoBoundaryDistance` rather than
calling it clear.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Tuple

_Point = Tuple[float, float, float]

# A pair whose measured distance is within this of the floor is
# clear: OCC float error on an exact ``min_clearance`` must not
# list it. OCC Precision::Confusion is 1e-7 mm.
_FLOOR_TOL_MM = 1e-7


@dataclass(frozen=True)
class ClearanceViolation:
    """Two instances closer than the floor.

    ``a`` and ``b`` are instance names, sorted. ``distance_mm`` is the
    minimum boundary distance (0 for contact or interference);
    ``point_a`` / ``point_b`` are one closest pair in world mm on
    ``a`` and ``b``. A contained pair reports one point twice.
    ``min_clearance_mm`` is the floor asked for.
    """

    a: str
    b: str
    distance_mm: float
    point_a: _Point
    point_b: _Point
    min_clearance_mm: float

    @property
    def shortfall_mm(self) -> float:
        """How far below the floor the pair sits."""
        return self.min_clearance_mm - self.distance_mm


def _floor_mm(min_clearance) -> float:
    import pint

    if not isinstance(min_clearance, pint.Quantity):
        raise TypeError(
            'Assembly.clearances(min_clearance=...) requires a length '
            f'Quantity (e.g. 10 * mm), got {type(min_clearance).__name__}.'
        )
    from kenforma.units import mm
    try:
        value = float(min_clearance.to(mm).magnitude)
    except pint.DimensionalityError:
        raise TypeError(
            'Assembly.clearances(min_clearance=...) must be a length, '
            f'got {min_clearance.units}.'
        ) from None
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError(
            'Assembly.clearances(min_clearance=...) must be a positive '
            'finite length.'
        )
    return value


def _mated_pairs(assembly) -> set:
    """``frozenset({name_a, name_b})`` for every live two-instance mate."""
    pairs = set()
    for mate in assembly.mates:
        if bool(getattr(mate, 'suppressed', False)):
            continue
        names = set()
        for attr in ('entity_a', 'entity_b', 'entity_a2', 'entity_b2',
                     'entity_plane'):
            ref = getattr(mate, attr, None)
            inst = getattr(ref, 'instance', None)
            if inst is not None:
                names.add(inst.name)
        names = sorted(names)
        for i, first in enumerate(names):
            for second in names[i + 1:]:
                pairs.add(frozenset((first, second)))
    return pairs


def _grow(box, by: float):
    if box is None:
        return None
    return (box[0] - by, box[1] - by, box[2] - by,
            box[3] + by, box[4] + by, box[5] + by)


def _xyz(point) -> _Point:
    return (float(point.X()), float(point.Y()), float(point.Z()))


def _first_vertex_mm(solid) -> _Point | None:
    """First TopExp vertex of ``solid``, world mm, or ``None``."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    walk = TopExp_Explorer(solid, TopAbs_VERTEX)
    if not walk.More():
        return None
    pnt = BRep_Tool.Pnt(topods.Vertex(walk.Current()))
    return (float(pnt.X()), float(pnt.Y()), float(pnt.Z()))


def _contained_point_mm(solid_a, solid_b, cache, clash_mod, extrema) -> _Point:
    """A point inside both: first in-both TopExp vertex, else inner extrema.

    Candidates, in order: the first TopExp vertex of each solid, each
    sampled shell point, then each extrema ``PointOnShape``. The first
    that classifies inside both (not ``OUT``, clash contact band) is
    reported twice. If none classify inside both, the inner solid's
    extrema ``PointOnShape`` is used — the side whose first vertex
    lies in the other, else ``PointOnShape1``.
    """
    from OCC.Core.TopAbs import TopAbs_OUT

    def _in_other(point, other) -> bool:
        return clash_mod._classify_state(
            cache, other, point, clash_mod._DEGENERATE_MM,
        ) != TopAbs_OUT

    def _inside_both(point) -> bool:
        return _in_other(point, solid_a) and _in_other(point, solid_b)

    vertex_a = _first_vertex_mm(solid_a)
    vertex_b = _first_vertex_mm(solid_b)
    points_a = cache.shell_points(solid_a) or ()
    points_b = cache.shell_points(solid_b) or ()
    extrema_a = _xyz(extrema.PointOnShape1(1))
    extrema_b = _xyz(extrema.PointOnShape2(1))
    candidates = []
    if vertex_a is not None:
        candidates.append(vertex_a)
    if vertex_b is not None:
        candidates.append(vertex_b)
    candidates.extend(
        (float(p[0]), float(p[1]), float(p[2])) for p in points_a
    )
    candidates.extend(
        (float(p[0]), float(p[1]), float(p[2])) for p in points_b
    )
    candidates.append(extrema_a)
    candidates.append(extrema_b)
    for point in candidates:
        if _inside_both(point):
            return point
    if vertex_a is not None and _in_other(vertex_a, solid_b):
        return extrema_a
    if vertex_b is not None and _in_other(vertex_b, solid_a):
        return extrema_b
    return extrema_a


def find_clearances(assembly, *, min_clearance,
                    ignore_mated: bool = True) -> list[ClearanceViolation]:
    """Every live pair whose boundary distance is below ``min_clearance``.

    Sorted by ``(a, b)``. See the module docstring.
    """
    # ``kenforma.assembly.clash`` the attribute is the clash()
    # function; the module is the one in ``sys.modules``.
    import importlib
    _clash = importlib.import_module('kenforma.assembly.clash')

    floor = _floor_mm(min_clearance)
    instances = [
        inst for inst in assembly.instances
        if inst.part is not None
        and not bool(getattr(inst, 'suppressed', False))
    ]
    if len(instances) < 2:
        return []
    if not _clash._occ_available():
        raise _clash.ClashUnavailableError(
            'pythonocc-core is required for assembly clearances.\n'
            'Install with: conda install -c conda-forge pythonocc-core'
        )
    skip = _mated_pairs(assembly) if ignore_mated else set()
    local_solids: dict = {}
    cache = _clash._PrecheckCache()
    # Half the floor on each box: two boxes that miss after growing
    # are at least ``floor`` apart, so no pair below it is dropped.
    boxes = [
        _grow(cache.instance_aabb(inst, local_solids), floor / 2.0)
        for inst in instances
    ]
    found: list[ClearanceViolation] = []
    for i, j in _clash._sweep_and_prune_pairs(boxes):
        inst_a, inst_b = instances[i], instances[j]
        if frozenset((inst_a.name, inst_b.name)) in skip:
            continue
        solid_a = cache.world_solid(inst_a, local_solids)
        solid_b = cache.world_solid(inst_b, local_solids)
        if solid_a is None or solid_b is None:
            continue
        distance, extrema = _clash._boundary_extrema(solid_a, solid_b)
        distance = max(0.0, float(distance))
        contained = False
        if distance > _clash._DEGENERATE_MM:
            if _clash._shell_contained(
                    solid_a, solid_b, cache,
                    name_a=inst_a.name, name_b=inst_b.name):
                distance = 0.0
                contained = True
        if distance >= floor - _FLOOR_TOL_MM:
            continue
        if contained:
            pa = pb = _contained_point_mm(
                solid_a, solid_b, cache, _clash, extrema)
        else:
            pa = _xyz(extrema.PointOnShape1(1))
            pb = _xyz(extrema.PointOnShape2(1))
        if inst_b.name < inst_a.name:
            inst_a, inst_b, pa, pb = inst_b, inst_a, pb, pa
        found.append(ClearanceViolation(
            a=inst_a.name, b=inst_b.name, distance_mm=distance,
            point_a=pa, point_b=pb, min_clearance_mm=floor,
        ))
    found.sort(key=lambda v: (v.a, v.b))
    return found
