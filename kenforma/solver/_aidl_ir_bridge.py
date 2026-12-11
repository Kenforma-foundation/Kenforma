"""Bridge wiring typed ``kenforma.solver.aidl_ir`` into ``kenforma.solver.aidl``.

Lowers live ``Sketch`` entities and constraints into canonical ``AidlGraph``
IR, normalizes & deduplicates symmetric constraints, computes SHA-256 content
digests, and supports lossless JSON round-trip serialization.
"""

from __future__ import annotations

from typing import Any

from kenforma.sketch import Sketch, SketchArc, SketchCircle, SketchLine, SketchPoint
from kenforma.solver.aidl_ir import (
    AidlConstraint,
    AidlEntity,
    AidlGraph,
    AidlParameter,
    NormalizedAidlResult,
    deserialize_aidl_json,
    normalize_aidl_graph,
    serialize_aidl_json,
)


def _qty_mm(val: Any) -> float:
    if hasattr(val, "to"):
        try:
            return float(val.to("mm").magnitude)
        except Exception:
            return float(val.magnitude)
    return float(val)


def _qty_scalar(val: Any) -> float | None:
    if val is None:
        return None
    if hasattr(val, "to"):
        try:
            return float(val.to("mm").magnitude)
        except Exception:
            try:
                return float(val.to("degree").magnitude)
            except Exception:
                return float(val.magnitude)
    if isinstance(val, (int, float)):
        return float(val)
    return None


def _entity_id_of(obj: Any, id_map: dict[int, str]) -> str | None:
    if obj is None:
        return None
    if id(obj) in id_map:
        return id_map[id(obj)]
    inner = getattr(obj, "entity", None)
    if inner is not None and id(inner) in id_map:
        return id_map[id(inner)]
    return None


def sketch_to_aidl_ir(
    sketch: Sketch,
    *,
    graph_id: str | None = None,
    parameters: tuple[AidlParameter, ...] = (),
) -> AidlGraph:
    """Lower a ``Sketch`` into a typed ``AidlGraph`` IR instance."""
    gid = graph_id or getattr(sketch, "name", None) or "sketch"
    id_map: dict[int, str] = {}
    entities: list[AidlEntity] = []

    # Assign deterministic IDs for all sketch entities (points first so refs resolve)
    pts = [e for e in sketch.entities if isinstance(e, SketchPoint)]
    others = [e for e in sketch.entities if not isinstance(e, SketchPoint)]

    for idx, pt in enumerate(pts):
        eid = getattr(pt, "name", None) or f"P{idx}"
        if eid in id_map.values():
            eid = f"{eid}_{idx}"
        id_map[id(pt)] = eid
        entities.append(
            AidlEntity(
                entity_id=eid,
                kind="point",
                coords=(_qty_mm(pt.x), _qty_mm(pt.y)),
                refs=(),
                construction=bool(getattr(pt, "construction", False)),
            )
        )

    for idx, ent in enumerate(others):
        is_c = bool(getattr(ent, "construction", False))
        if isinstance(ent, SketchLine):
            eid = getattr(ent, "name", None) or f"L{idx}"
            if eid in id_map.values():
                eid = f"{eid}_{idx}"
            id_map[id(ent)] = eid
            refs = tuple(
                r for r in (_entity_id_of(ent.start, id_map), _entity_id_of(ent.end, id_map))
                if r is not None
            )
            entities.append(AidlEntity(entity_id=eid, kind="line", coords=(), refs=refs, construction=is_c))
        elif isinstance(ent, SketchCircle):
            eid = getattr(ent, "name", None) or f"C{idx}"
            if eid in id_map.values():
                eid = f"{eid}_{idx}"
            id_map[id(ent)] = eid
            cid = _entity_id_of(ent.center, id_map)
            refs = (cid,) if cid is not None else ()
            entities.append(
                AidlEntity(
                    entity_id=eid,
                    kind="circle",
                    coords=(_qty_mm(ent.radius),),
                    refs=refs,
                    construction=is_c,
                )
            )
        elif isinstance(ent, SketchArc):
            eid = getattr(ent, "name", None) or f"A{idx}"
            if eid in id_map.values():
                eid = f"{eid}_{idx}"
            id_map[id(ent)] = eid
            refs = tuple(
                r for r in (
                    _entity_id_of(ent.center, id_map),
                    _entity_id_of(ent.start, id_map),
                    _entity_id_of(ent.end, id_map),
                )
                if r is not None
            )
            entities.append(
                AidlEntity(
                    entity_id=eid,
                    kind="arc",
                    coords=(_qty_mm(ent.radius),),
                    refs=refs,
                    construction=is_c,
                )
            )

    constraints: list[AidlConstraint] = []
    for c_idx, c in enumerate(sketch.constraints):
        kind = str(getattr(c, "kind", "unknown"))
        lhs_id = _entity_id_of(getattr(c, "lhs", None), id_map)
        rhs_obj = getattr(c, "rhs", None)
        rhs_id = _entity_id_of(rhs_obj, id_map)
        c_ents = tuple(e for e in (lhs_id, rhs_id) if e is not None)
        if not c_ents:
            continue
        val = _qty_scalar(getattr(c, "value", None))
        if val is None and rhs_id is None:
            val = _qty_scalar(rhs_obj)
        constraints.append(
            AidlConstraint(
                constraint_id=f"c_{c_idx}",
                kind=kind,
                entities=c_ents,
                target_value=val,
            )
        )

    return AidlGraph(
        graph_id=gid,
        parameters=tuple(parameters),
        entities=tuple(entities),
        constraints=tuple(constraints),
    )


def normalize_sketch_aidl_ir(
    sketch: Sketch,
    *,
    graph_id: str | None = None,
    parameters: tuple[AidlParameter, ...] = (),
) -> NormalizedAidlResult:
    """Lower a ``Sketch`` into canonicalized, deduplicated ``AidlGraph`` IR + SHA-256."""
    graph = sketch_to_aidl_ir(sketch, graph_id=graph_id, parameters=parameters)
    return normalize_aidl_graph(graph)


def sketch_to_aidl_json(
    sketch: Sketch,
    *,
    graph_id: str | None = None,
    parameters: tuple[AidlParameter, ...] = (),
) -> str:
    """Serialize a normalized ``Sketch`` AIDL IR graph to canonical JSON."""
    norm = normalize_sketch_aidl_ir(sketch, graph_id=graph_id, parameters=parameters)
    return serialize_aidl_json(norm.graph)


def aidl_ir_from_json(text: str) -> AidlGraph:
    """Deserialize canonical AIDL IR JSON back into a typed ``AidlGraph``."""
    return deserialize_aidl_json(text)
