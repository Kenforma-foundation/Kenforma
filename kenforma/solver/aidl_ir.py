"""Typed AIDL Intermediate Representation, constraint-graph normalizer & serializer."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any

AIDL_IR_SCHEMA = "kenforma.aidl.ir.v1"

_VALID_ENTITY_KINDS = frozenset({"point", "line", "arc", "circle", "conic", "plane", "solid"})
_SYMMETRIC_BINARY_CONSTRAINTS = frozenset({
    "coincident",
    "parallel",
    "perpendicular",
    "equal",
    "tangent",
    "concentric",
    "collinear",
    "distance",
})


class AidlValidationError(ValueError):
    """Raised when an AIDL IR graph contains invalid or dangling references."""


@dataclass(frozen=True)
class AidlParameter:
    """Typed design parameter with optional domain bounds."""

    name: str
    value: float
    unit: str = "mm"
    min_value: float | None = None
    max_value: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value": float(self.value),
            "unit": self.unit,
            "min_value": None if self.min_value is None else float(self.min_value),
            "max_value": None if self.max_value is None else float(self.max_value),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AidlParameter:
        return cls(
            name=str(data["name"]),
            value=float(data["value"]),
            unit=str(data.get("unit", "mm")),
            min_value=None if data.get("min_value") is None else float(data["min_value"]),
            max_value=None if data.get("max_value") is None else float(data["max_value"]),
        )


@dataclass(frozen=True)
class AidlEntity:
    """Typed geometric entity node in AIDL IR."""

    entity_id: str
    kind: str
    coords: tuple[float, ...] = ()
    refs: tuple[str, ...] = ()
    construction: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "kind": self.kind,
            "coords": [float(v) for v in self.coords],
            "refs": list(self.refs),
            "construction": bool(self.construction),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AidlEntity:
        return cls(
            entity_id=str(data["entity_id"]),
            kind=str(data["kind"]),
            coords=tuple(float(v) for v in data.get("coords", ())),
            refs=tuple(str(r) for r in data.get("refs", ())),
            construction=bool(data.get("construction", False)),
        )


@dataclass(frozen=True)
class AidlConstraint:
    """Typed constraint hyper-edge in AIDL IR."""

    constraint_id: str
    kind: str
    entities: tuple[str, ...]
    target_param: str | None = None
    target_value: float | None = None
    weight: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "constraint_id": self.constraint_id,
            "kind": self.kind,
            "entities": list(self.entities),
            "target_param": self.target_param,
            "target_value": None if self.target_value is None else float(self.target_value),
            "weight": float(self.weight),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AidlConstraint:
        return cls(
            constraint_id=str(data["constraint_id"]),
            kind=str(data["kind"]),
            entities=tuple(str(e) for e in data.get("entities", ())),
            target_param=data.get("target_param"),
            target_value=None if data.get("target_value") is None else float(data["target_value"]),
            weight=float(data.get("weight", 1.0)),
        )


@dataclass(frozen=True)
class AidlGraph:
    """Complete typed AIDL IR graph."""

    graph_id: str
    parameters: tuple[AidlParameter, ...] = ()
    entities: tuple[AidlEntity, ...] = ()
    constraints: tuple[AidlConstraint, ...] = ()
    schema_version: str = AIDL_IR_SCHEMA
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "graph_id": self.graph_id,
            "parameters": [p.to_dict() for p in self.parameters],
            "entities": [e.to_dict() for e in self.entities],
            "constraints": [c.to_dict() for c in self.constraints],
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AidlGraph:
        return cls(
            graph_id=str(data["graph_id"]),
            parameters=tuple(AidlParameter.from_dict(p) for p in data.get("parameters", ())),
            entities=tuple(AidlEntity.from_dict(e) for e in data.get("entities", ())),
            constraints=tuple(AidlConstraint.from_dict(c) for c in data.get("constraints", ())),
            schema_version=str(data.get("schema_version", AIDL_IR_SCHEMA)),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True)
class NormalizedAidlResult:
    """Normalized AIDL IR graph with deduplication stats & canonical SHA-256 hash."""

    graph: AidlGraph
    duplicates_removed: int
    canonical_sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "graph_id": self.graph.graph_id,
            "n_parameters": len(self.graph.parameters),
            "n_entities": len(self.graph.entities),
            "n_constraints": len(self.graph.constraints),
            "duplicates_removed": int(self.duplicates_removed),
            "canonical_sha256": self.canonical_sha256,
        }


def _param_key(p: AidlParameter) -> str:
    return p.name


def _entity_key(e: AidlEntity) -> str:
    return e.entity_id


def _constraint_sort_key(c: AidlConstraint) -> tuple[str, tuple[str, ...], str, float]:
    return (
        c.kind,
        c.entities,
        "" if c.target_param is None else c.target_param,
        0.0 if c.target_value is None else c.target_value,
    )


def normalize_aidl_graph(graph: AidlGraph) -> NormalizedAidlResult:
    """Validate, canonicalize, deduplicate symmetric constraints & hash an AIDL graph."""
    param_names: set[str] = set()
    for p in graph.parameters:
        if p.name in param_names:
            raise AidlValidationError(f"Duplicate parameter {p.name!r}")
        if p.min_value is not None and p.value < p.min_value:
            raise AidlValidationError(f"Parameter {p.name!r} below min_value")
        if p.max_value is not None and p.value > p.max_value:
            raise AidlValidationError(f"Parameter {p.name!r} above max_value")
        param_names.add(p.name)

    entity_ids: set[str] = set()
    for e in graph.entities:
        if e.kind not in _VALID_ENTITY_KINDS:
            raise AidlValidationError(f"Unsupported entity kind {e.kind!r}")
        if e.entity_id in entity_ids:
            raise AidlValidationError(f"Duplicate entity_id {e.entity_id!r}")
        entity_ids.add(e.entity_id)

    for e in graph.entities:
        for ref in e.refs:
            if ref not in entity_ids:
                raise AidlValidationError(f"Entity {e.entity_id!r} references missing entity {ref!r}")

    deduped: list[AidlConstraint] = []
    seen_sigs: set[tuple[Any, ...]] = set()
    duplicates_removed = 0

    for c in graph.constraints:
        for eid in c.entities:
            if eid not in entity_ids:
                raise AidlValidationError(
                    f"Constraint {c.constraint_id!r} references missing entity {eid!r}"
                )
        if c.target_param is not None and c.target_param not in param_names:
            raise AidlValidationError(
                f"Constraint {c.constraint_id!r} references missing parameter {c.target_param!r}"
            )

        ents = (
            tuple(sorted(c.entities))
            if (c.kind in _SYMMETRIC_BINARY_CONSTRAINTS and len(c.entities) == 2)
            else c.entities
        )
        sig = (
            c.kind,
            ents,
            c.target_param,
            None if c.target_value is None else round(c.target_value, 9),
        )
        if sig in seen_sigs:
            duplicates_removed += 1
            continue
        seen_sigs.add(sig)
        deduped.append(
            AidlConstraint(
                constraint_id=c.constraint_id,
                kind=c.kind,
                entities=ents,
                target_param=c.target_param,
                target_value=c.target_value,
                weight=c.weight,
            )
        )

    deduped.sort(key=_constraint_sort_key)
    norm_graph = AidlGraph(
        graph_id=graph.graph_id,
        parameters=tuple(sorted(graph.parameters, key=_param_key)),
        entities=tuple(sorted(graph.entities, key=_entity_key)),
        constraints=tuple(deduped),
        schema_version=graph.schema_version,
        metadata=dict(graph.metadata),
    )
    canonical_json = serialize_aidl_json(norm_graph)
    sha = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
    return NormalizedAidlResult(
        graph=norm_graph,
        duplicates_removed=duplicates_removed,
        canonical_sha256=sha,
    )


def serialize_aidl_json(graph: AidlGraph) -> str:
    """Serialize an AidlGraph deterministically to canonical JSON."""
    return json.dumps(graph.to_dict(), sort_keys=True, separators=(",", ":"))


def deserialize_aidl_json(text: str) -> AidlGraph:
    """Deserialize canonical JSON back into a typed AidlGraph."""
    raw = json.loads(text)
    if raw.get("schema_version") != AIDL_IR_SCHEMA:
        raise AidlValidationError(f"Unsupported AIDL schema_version: {raw.get('schema_version')!r}")
    return AidlGraph.from_dict(raw)
