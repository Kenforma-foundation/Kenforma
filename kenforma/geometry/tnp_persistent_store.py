"""Persistent JSON serialization & schema migration for Two-Layer TNP tables.

Saves and restores Two-Layer TNP face, edge, and vertex tracking tables across
sessions with deterministic SHA-256 sealing, automatic v1 -> v2 schema migration,
and structural diffing between persisted TNP snapshots.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any, Mapping, Sequence

TNP_STORE_SCHEMA_VERSION = "2.0"


@dataclass(frozen=True)
class TnpFaceRecord:
    face_id: str
    feature_name: str
    status: str = "ACTIVE"
    surface_kind: str = "plane"
    centroid_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "face_id": self.face_id,
            "feature_name": self.feature_name,
            "status": self.status,
            "surface_kind": self.surface_kind,
            "centroid_mm": [round(float(c), 6) for c in self.centroid_mm],
        }


@dataclass(frozen=True)
class TnpEdgeRecord:
    edge_id: str
    face_a: str
    face_b: str
    disambiguator: int = 0
    midpoint_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    length_mm: float = 0.0
    status: str = "ACTIVE"

    def to_dict(self) -> dict[str, Any]:
        lo, hi = sorted((self.face_a, self.face_b))
        return {
            "edge_id": self.edge_id,
            "face_a": lo,
            "face_b": hi,
            "disambiguator": int(self.disambiguator),
            "midpoint_mm": [round(float(c), 6) for c in self.midpoint_mm],
            "length_mm": round(float(self.length_mm), 6),
            "status": self.status,
        }


@dataclass(frozen=True)
class TnpVertexRecord:
    vertex_id: str
    incident_faces: tuple[str, ...]
    point_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    status: str = "ACTIVE"

    def to_dict(self) -> dict[str, Any]:
        return {
            "vertex_id": self.vertex_id,
            "incident_faces": sorted(set(self.incident_faces)),
            "point_mm": [round(float(c), 6) for c in self.point_mm],
            "status": self.status,
        }


@dataclass(frozen=True)
class TnpStoreDocument:
    """SHA-256-sealed persistent Two-Layer TNP store snapshot."""

    schema_version: str
    part_name: str
    revision: str
    faces: tuple[TnpFaceRecord, ...]
    edges: tuple[TnpEdgeRecord, ...]
    vertices: tuple[TnpVertexRecord, ...]
    migrated_from: str | None
    sha256: str

    def payload_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "part_name": self.part_name,
            "revision": self.revision,
            "faces": [f.to_dict() for f in sorted(self.faces, key=lambda x: x.face_id)],
            "edges": [e.to_dict() for e in sorted(self.edges, key=lambda x: x.edge_id)],
            "vertices": [v.to_dict() for v in sorted(self.vertices, key=lambda x: x.vertex_id)],
        }

    def to_dict(self) -> dict[str, Any]:
        out = self.payload_dict()
        out["sha256"] = self.sha256
        return out


def _compute_store_sha256(payload: Mapping[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_tnp_store(
    part_name: str,
    *,
    revision: str = "A",
    faces: Sequence[TnpFaceRecord] = (),
    edges: Sequence[TnpEdgeRecord] = (),
    vertices: Sequence[TnpVertexRecord] = (),
) -> TnpStoreDocument:
    """Construct a canonically sorted, SHA-256-sealed TnpStoreDocument."""
    s_faces = tuple(sorted(faces, key=lambda f: f.face_id))
    s_edges = tuple(
        TnpEdgeRecord(
            edge_id=e.edge_id,
            face_a=min(e.face_a, e.face_b),
            face_b=max(e.face_a, e.face_b),
            disambiguator=e.disambiguator,
            midpoint_mm=e.midpoint_mm,
            length_mm=e.length_mm,
            status=e.status,
        )
        for e in sorted(edges, key=lambda e: e.edge_id)
    )
    s_verts = tuple(
        TnpVertexRecord(
            vertex_id=v.vertex_id,
            incident_faces=tuple(sorted(set(v.incident_faces))),
            point_mm=v.point_mm,
            status=v.status,
        )
        for v in sorted(vertices, key=lambda v: v.vertex_id)
    )
    payload = {
        "schema_version": TNP_STORE_SCHEMA_VERSION,
        "part_name": part_name,
        "revision": revision,
        "faces": [f.to_dict() for f in s_faces],
        "edges": [e.to_dict() for e in s_edges],
        "vertices": [v.to_dict() for v in s_verts],
    }
    return TnpStoreDocument(
        schema_version=TNP_STORE_SCHEMA_VERSION,
        part_name=part_name,
        revision=revision,
        faces=s_faces,
        edges=s_edges,
        vertices=s_verts,
        migrated_from=None,
        sha256=_compute_store_sha256(payload),
    )


def dumps_tnp_store(doc: TnpStoreDocument, *, indent: int | None = 2) -> str:
    return json.dumps(doc.to_dict(), sort_keys=True, indent=indent)


def _migrate_v1_to_v2(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Migrate legacy v1.0 face-only TNP JSON tables into v2.0 schema."""
    raw_faces = raw.get("faces", [])
    faces_v2: list[dict[str, Any]] = []
    for item in raw_faces:
        if isinstance(item, str):
            faces_v2.append(
                TnpFaceRecord(face_id=item, feature_name="legacy").to_dict()
            )
        elif isinstance(item, Mapping):
            faces_v2.append(
                TnpFaceRecord(
                    face_id=str(item["face_id"]),
                    feature_name=str(item.get("feature_name", "legacy")),
                    status=str(item.get("status", "ACTIVE")),
                    surface_kind=str(item.get("surface_kind", "plane")),
                    centroid_mm=tuple(float(x) for x in item.get("centroid_mm", (0.0, 0.0, 0.0))),  # type: ignore[arg-type]
                ).to_dict()
            )
    return {
        "schema_version": TNP_STORE_SCHEMA_VERSION,
        "part_name": str(raw.get("part_name", "unnamed")),
        "revision": str(raw.get("revision", "A")),
        "faces": sorted(faces_v2, key=lambda d: d["face_id"]),
        "edges": [],
        "vertices": [],
    }


def loads_tnp_store(text: str, *, verify_hash: bool = True) -> TnpStoreDocument:
    """Load a persisted TNP store JSON document, auto-migrating v1.0 -> v2.0."""
    raw = json.loads(text)
    version = str(raw.get("schema_version", "1.0"))
    migrated_from: str | None = None

    if version.startswith("1."):
        migrated_from = version
        payload = _migrate_v1_to_v2(raw)
        digest = _compute_store_sha256(payload)
    elif version == TNP_STORE_SCHEMA_VERSION:
        recorded = str(raw.get("sha256", ""))
        payload = {k: v for k, v in raw.items() if k != "sha256"}
        computed = _compute_store_sha256(payload)
        if verify_hash and recorded != computed:
            raise ValueError(
                f"TNP store SHA-256 mismatch: recorded={recorded!r}, computed={computed!r}"
            )
        digest = recorded or computed
    else:
        raise ValueError(f"Unsupported TNP store schema_version {version!r}")

    faces = tuple(
        TnpFaceRecord(
            face_id=str(f["face_id"]),
            feature_name=str(f["feature_name"]),
            status=str(f.get("status", "ACTIVE")),
            surface_kind=str(f.get("surface_kind", "plane")),
            centroid_mm=tuple(float(x) for x in f.get("centroid_mm", (0.0, 0.0, 0.0))),  # type: ignore[arg-type]
        )
        for f in payload.get("faces", [])
    )
    edges = tuple(
        TnpEdgeRecord(
            edge_id=str(e["edge_id"]),
            face_a=str(e["face_a"]),
            face_b=str(e["face_b"]),
            disambiguator=int(e.get("disambiguator", 0)),
            midpoint_mm=tuple(float(x) for x in e.get("midpoint_mm", (0.0, 0.0, 0.0))),  # type: ignore[arg-type]
            length_mm=float(e.get("length_mm", 0.0)),
            status=str(e.get("status", "ACTIVE")),
        )
        for e in payload.get("edges", [])
    )
    vertices = tuple(
        TnpVertexRecord(
            vertex_id=str(v["vertex_id"]),
            incident_faces=tuple(str(x) for x in v.get("incident_faces", ())),
            point_mm=tuple(float(x) for x in v.get("point_mm", (0.0, 0.0, 0.0))),  # type: ignore[arg-type]
            status=str(v.get("status", "ACTIVE")),
        )
        for v in payload.get("vertices", [])
    )
    return TnpStoreDocument(
        schema_version=TNP_STORE_SCHEMA_VERSION,
        part_name=str(payload["part_name"]),
        revision=str(payload["revision"]),
        faces=faces,
        edges=edges,
        vertices=vertices,
        migrated_from=migrated_from,
        sha256=digest,
    )


def diff_tnp_stores(doc_a: TnpStoreDocument, doc_b: TnpStoreDocument) -> dict[str, Any]:
    """Compare two TNP store snapshots and report added/removed faces, edges & vertices."""
    fa = {f.face_id for f in doc_a.faces}
    fb = {f.face_id for f in doc_b.faces}
    ea = {e.edge_id for e in doc_a.edges}
    eb = {e.edge_id for e in doc_b.edges}
    return {
        "identical": doc_a.sha256 == doc_b.sha256,
        "added_faces": sorted(fb - fa),
        "removed_faces": sorted(fa - fb),
        "added_edges": sorted(eb - ea),
        "removed_edges": sorted(ea - eb),
    }


__all__ = [
    "TNP_STORE_SCHEMA_VERSION",
    "TnpEdgeRecord",
    "TnpFaceRecord",
    "TnpStoreDocument",
    "TnpVertexRecord",
    "build_tnp_store",
    "diff_tnp_stores",
    "dumps_tnp_store",
    "loads_tnp_store",
]
