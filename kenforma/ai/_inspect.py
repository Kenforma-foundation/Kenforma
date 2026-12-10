"""
kenforma.ai._inspect
====================
The geometry-state snapshot a CAD tool loop feeds back to the planner.

A ``Part`` reports features, sketches, and ``Part.bbox_si``. An
``Assembly`` reports instances, component patterns, mates, and the
AABB of instance origins. Same ``GeometryState`` wire shape either way.

CAD-Assistant (arXiv:2412.13810) treats the environment's reply after
each action as the thing the planner corrects against — not a guess at
what the command *should* have done. This module is that reply, for
the Kenforma in-memory ``Part``.

What it is allowed to be
------------------------
A JSON-shaped summary of the feature tree and the approximate AABB
``Part.bbox_si`` already computes. No OpenCASCADE, no viewport, no
network. Volume is the AABB product and is labelled
``volume_kind: "aabb"`` so a later OCC solid-volume field is an
addition rather than a silent change of meaning.

See ``docs/jarvis-tool-loop-2026-09-13.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GeometryState:
    """One inspect snapshot of a ``Part`` or ``Assembly``.

    ``features`` / ``sketches`` and ``instances`` / ``patterns`` /
    ``mates`` are tuples of plain dicts so a ``tool_result`` can
    ``json.dumps`` the whole record without a provider type leaking
    into the conversation. A part leaves the assembly fields empty;
    an assembly leaves the feature fields empty.
    """

    n_features: int
    features: tuple
    bbox_min_si: tuple
    bbox_max_si: tuple
    aabb_volume_si: float
    sketches: tuple
    target_kind: str = 'part'
    n_instances: int = 0
    instances: tuple = ()
    n_patterns: int = 0
    patterns: tuple = ()
    n_mates: int = 0
    mates: tuple = ()

    def as_dict(self) -> dict:
        """Wire shape attached to every ``tool_result``."""
        return {
            'target_kind': self.target_kind,
            'n_features': self.n_features,
            'features': [dict(f) for f in self.features],
            'bbox_min_si': list(self.bbox_min_si),
            'bbox_max_si': list(self.bbox_max_si),
            'aabb_volume_si': self.aabb_volume_si,
            'volume_kind': 'aabb',
            'sketches': [dict(s) for s in self.sketches],
            'n_instances': self.n_instances,
            'instances': [dict(i) for i in self.instances],
            'n_patterns': self.n_patterns,
            'patterns': [dict(p) for p in self.patterns],
            'n_mates': self.n_mates,
            'mates': [dict(m) for m in self.mates],
        }


def _feature_row(node) -> dict:
    return {
        'name': node.name,
        'kind': node.kind,
        'suppressed': bool(getattr(node, 'suppressed', False)),
    }


def _entity_kind(entity) -> str:
    """Sketch entity class name without the ``Sketch`` prefix.

    ``SketchPoint`` → ``point``. Kept as a string so inspect does not
    import every entity class just to count them.
    """
    name = type(entity).__name__
    if name.startswith('Sketch'):
        name = name[len('Sketch'):]
    return name.lower() or 'entity'


def _sketch_row(node) -> dict:
    sketch = (node.params or {}).get('sketch')
    row: dict[str, Any] = {
        'name': node.name,
        'plane': (node.params or {}).get('plane'),
    }
    if sketch is None:
        row['n_entities'] = 0
        row['entities'] = []
        row['n_constraints'] = 0
        row['constraints'] = []
        return row
    entities = list(getattr(sketch, 'entities', ()))
    row['n_entities'] = len(entities)
    row['entities'] = [
        {'name': getattr(e, 'name', ''), 'kind': _entity_kind(e)}
        for e in entities
    ]
    constraints = list(getattr(sketch, 'constraints', ()))
    row['n_constraints'] = len(constraints)
    row['constraints'] = [_constraint_row(c) for c in constraints]
    return row


def _constraint_entity_name(entity) -> str:
    return str(getattr(entity, 'name', '') or '')


def _constraint_row(expr) -> dict:
    """JSON row for one ``ConstraintExpr``. Does not run the solver."""
    return {
        'kind': str(getattr(expr, 'kind', '') or ''),
        'entity_a': _constraint_entity_name(getattr(expr, 'lhs', None)),
        'entity_b': _constraint_entity_name(getattr(expr, 'rhs', None)),
    }


def _is_assembly(obj) -> bool:
    """An ``Assembly`` has instances and no feature tree."""
    return (
        hasattr(obj, 'instances')
        and hasattr(obj, 'pattern')
        and not hasattr(obj, 'features')
    )


def _instance_row(inst) -> dict:
    origin = inst.transform[:3, 3]
    return {
        'name': inst.name,
        'origin_si': [float(origin[0]), float(origin[1]), float(origin[2])],
    }


def _pattern_row(pattern) -> dict:
    return {
        'name': pattern.name,
        'kind': pattern.kind,
        'seed': pattern.seed.name,
        'count': pattern.count,
        'n_instances': len(pattern.instances),
    }


def _mate_entity_kind(entity) -> str:
    type_name = type(entity).__name__
    if type_name == 'FaceRef':
        return 'face'
    if type_name == 'AxisRef':
        return 'axis'
    return type_name.lower() or 'entity'


def _mate_row(mate) -> dict:
    """JSON row for one ``MateConstraint``. Residual is current pose."""
    kind = getattr(mate, 'kind', None)
    kind_name = str(getattr(kind, 'name', kind) or '').lower()
    entity_a = getattr(mate, 'entity_a', None)
    entity_b = getattr(mate, 'entity_b', None)
    inst_a = getattr(entity_a, 'instance', None)
    inst_b = getattr(entity_b, 'instance', None)
    return {
        'name': str(getattr(mate, 'name', '') or ''),
        'kind': kind_name,
        'instance_a': str(getattr(inst_a, 'name', '') or ''),
        'entity_a': str(getattr(entity_a, 'name', '') or ''),
        'entity_a_kind': _mate_entity_kind(entity_a),
        'instance_b': str(getattr(inst_b, 'name', '') or ''),
        'entity_b': str(getattr(entity_b, 'name', '') or ''),
        'entity_b_kind': _mate_entity_kind(entity_b),
        'distance_si': float(getattr(mate, 'offset_si', 0.0) or 0.0),
        'angle_rad': float(getattr(mate, 'angle_rad', 0.0) or 0.0),
        'radius_si': float(getattr(mate, 'radius_si', 0.0) or 0.0),
        'residual': float(mate.residual()),
    }


def _inspect_assembly(assembly) -> GeometryState:
    """Inspect an ``Assembly``: instances, component patterns, mates.

    AABB is the axis-aligned box of instance origins, not a solid
    volume. A 1-D pattern collapses two axes and reports volume 0 —
    inspect records placements, not a fake AABB of the seed parts.
    Mates are the declared constraints; inspect does not run the
    solver.
    """
    instances = tuple(_instance_row(i) for i in assembly.instances)
    patterns = tuple(
        _pattern_row(p)
        for p in getattr(assembly, '_patterns', {}).values()
    )
    mates = tuple(_mate_row(m) for m in assembly.mates)
    if not instances:
        lo = hi = (0.0, 0.0, 0.0)
        volume = 0.0
    else:
        origins = [row['origin_si'] for row in instances]
        lo = (
            min(o[0] for o in origins),
            min(o[1] for o in origins),
            min(o[2] for o in origins),
        )
        hi = (
            max(o[0] for o in origins),
            max(o[1] for o in origins),
            max(o[2] for o in origins),
        )
        dx = float(hi[0] - lo[0])
        dy = float(hi[1] - lo[1])
        dz = float(hi[2] - lo[2])
        volume = (
            dx * dy * dz if (dx > 0.0 and dy > 0.0 and dz > 0.0) else 0.0
        )
    return GeometryState(
        n_features=0,
        features=(),
        bbox_min_si=lo,
        bbox_max_si=hi,
        aabb_volume_si=volume,
        sketches=(),
        target_kind='assembly',
        n_instances=len(instances),
        instances=instances,
        n_patterns=len(patterns),
        patterns=patterns,
        n_mates=len(mates),
        mates=mates,
    )


def inspect_part(part) -> GeometryState:
    """The environment feedback *e_t* for ``part``.

    Empty parts (no solid-producing features) report a zero AABB and
    volume 0.0 — the same answer ``Part.bbox_si`` gives today. That is
    a real inspect result, not a missing one: a planner that just
    created a sketch and has not extruded yet *should* see volume 0.

    An ``Assembly`` is inspected the same way: instances, component
    patterns, and mates instead of features. ``Part.bbox_si`` does
    not expand mirrors; assembly AABB is instance origins only.
    """
    if _is_assembly(part):
        return _inspect_assembly(part)

    features = tuple(_feature_row(f) for f in part.features)
    sketches = tuple(
        _sketch_row(f) for f in part.features if f.kind == 'sketch'
    )
    lo, hi = part._unposed_bbox_si()
    dx = float(hi[0] - lo[0])
    dy = float(hi[1] - lo[1])
    dz = float(hi[2] - lo[2])
    # A collapsed axis (a sketch, a zero-depth mistake) must not
    # pretend there is volume. The product of the three extents is
    # the honest AABB; a later solid-volume tool will not reuse this
    # field.
    volume = dx * dy * dz if (dx > 0.0 and dy > 0.0 and dz > 0.0) else 0.0
    return GeometryState(
        n_features=len(features),
        features=features,
        bbox_min_si=(float(lo[0]), float(lo[1]), float(lo[2])),
        bbox_max_si=(float(hi[0]), float(hi[1]), float(hi[2])),
        aabb_volume_si=volume,
        sketches=sketches,
        target_kind='part',
    )
