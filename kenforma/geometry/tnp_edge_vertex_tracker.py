"""Two-Layer TNP edge and vertex tracker via faceA∩faceB + BRepTools_History.

Layer 1 tracks topological edges by their adjacent semantic face pair
(``faceA ∩ faceB``) and vertices by their incident face set, propagating face
splits, renames, and deletions through ``HistoryDelta`` records extracted from
OpenCASCADE ``BRepTools_History`` / ``BRepBuilderAPI_MakeShape``.
Layer 2 falls back to geometric proximity (midpoint + edge length or vertex
position) when an adjacency key is broken by aggressive dress-up features.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

Point3D = tuple[float, float, float]


def _dist3d(a: Point3D, b: Point3D) -> float:
    return math.sqrt(
        (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2
    )


@dataclass(frozen=True)
class EdgeAdjacencyKey:
    """Canonical semantic edge identity from its two adjacent faces."""

    face_a: str
    face_b: str
    disambiguator: int = 0

    def canonical_str(self) -> str:
        lo, hi = sorted((self.face_a, self.face_b))
        return f"edge:{lo}|{hi}#{self.disambiguator}"


@dataclass(frozen=True)
class VertexAdjacencyKey:
    """Canonical semantic vertex identity from its incident faces."""

    faces: tuple[str, ...]
    disambiguator: int = 0

    def canonical_str(self) -> str:
        ordered = "|".join(sorted(set(self.faces)))
        return f"vtx:{ordered}#{self.disambiguator}"


@dataclass(frozen=True)
class TrackedEdge:
    """Topological edge with semantic adjacency key and geometric signature."""

    edge_id: str
    key: EdgeAdjacencyKey
    midpoint_mm: Point3D
    length_mm: float
    status: str = "ACTIVE"


@dataclass(frozen=True)
class TrackedVertex:
    """Topological vertex with incident-face key and 3D position."""

    vertex_id: str
    key: VertexAdjacencyKey
    point_mm: Point3D
    status: str = "ACTIVE"


@dataclass(frozen=True)
class HistoryDelta:
    """Face-level lineage delta produced by a single B-Rep feature operation."""

    feature_name: str
    modified_faces: dict[str, tuple[str, ...]] = field(default_factory=dict)
    generated_faces: dict[str, tuple[str, ...]] = field(default_factory=dict)
    deleted_faces: tuple[str, ...] = ()


@dataclass(frozen=True)
class EntityResolution:
    """Outcome of resolving a tracked edge or vertex against a new B-Rep snapshot."""

    source_id: str
    matched_ids: tuple[str, ...]
    tier: str  # "HISTORY_KEY" | "GEOMETRIC_FALLBACK" | "UNRESOLVED"
    confidence: float


class TnpEdgeVertexTracker:
    """Two-Layer TNP tracker preserving edge/vertex references across rebuilds."""

    def __init__(self) -> None:
        self._edges: dict[str, TrackedEdge] = {}
        self._vertices: dict[str, TrackedVertex] = {}
        self._face_lineage: dict[str, tuple[str, ...]] = {}
        self._deleted_faces: set[str] = set()
        self._history_log: list[HistoryDelta] = []

    def register_edges(self, edges: Sequence[TrackedEdge]) -> None:
        for edge in edges:
            self._edges[edge.edge_id] = edge
            self._face_lineage.setdefault(edge.key.face_a, (edge.key.face_a,))
            self._face_lineage.setdefault(edge.key.face_b, (edge.key.face_b,))

    def register_vertices(self, vertices: Sequence[TrackedVertex]) -> None:
        for vtx in vertices:
            self._vertices[vtx.vertex_id] = vtx
            for f in vtx.key.faces:
                self._face_lineage.setdefault(f, (f,))

    def apply_history_delta(self, delta: HistoryDelta) -> None:
        """Propagate face modifications/deletions into the tracker's face lineage."""
        self._history_log.append(delta)
        deleted_now = set(delta.deleted_faces)
        self._deleted_faces.update(deleted_now)

        updated: dict[str, tuple[str, ...]] = {}
        for orig_face, current_faces in self._face_lineage.items():
            next_faces: list[str] = []
            for cf in current_faces:
                if cf in deleted_now:
                    continue
                if cf in delta.modified_faces:
                    for repl in delta.modified_faces[cf]:
                        if repl not in next_faces:
                            next_faces.append(repl)
                else:
                    if cf not in next_faces:
                        next_faces.append(cf)
            updated[orig_face] = tuple(next_faces)

        for src, repls in delta.modified_faces.items():
            updated.setdefault(src, tuple(repls))
        for src, gens in delta.generated_faces.items():
            for g in gens:
                updated.setdefault(g, (g,))
        self._face_lineage = updated

    def _current_face_candidates(self, face_name: str) -> tuple[str, ...]:
        if face_name in self._face_lineage:
            return self._face_lineage[face_name]
        return () if face_name in self._deleted_faces else (face_name,)

    def resolve_edge(
        self,
        edge_id: str,
        candidates: Sequence[TrackedEdge],
        *,
        pos_tol_mm: float = 2.0,
        len_tol_ratio: float = 0.25,
    ) -> EntityResolution:
        """Resolve a previously registered edge against new candidate edges."""
        if edge_id not in self._edges:
            raise KeyError(f"Edge {edge_id!r} is not registered")
        src = self._edges[edge_id]

        # Layer 1: Propagated faceA ∩ faceB adjacency key match
        faces_a = self._current_face_candidates(src.key.face_a)
        faces_b = self._current_face_candidates(src.key.face_b)
        expected_keys: set[str] = set()
        for fa in faces_a:
            for fb in faces_b:
                if fa != fb:
                    expected_keys.add(
                        EdgeAdjacencyKey(fa, fb, src.key.disambiguator).canonical_str()
                    )

        key_matches = tuple(
            c.edge_id
            for c in candidates
            if c.key.canonical_str() in expected_keys
        )
        if key_matches:
            return EntityResolution(
                source_id=edge_id,
                matched_ids=key_matches,
                tier="HISTORY_KEY",
                confidence=1.0 if len(key_matches) == 1 else 0.9,
            )

        # Layer 2: Geometric proximity fallback (midpoint + length similarity)
        best_id: str | None = None
        best_dist = float("inf")
        for c in candidates:
            dist = _dist3d(src.midpoint_mm, c.midpoint_mm)
            len_ref = max(src.length_mm, 1e-6)
            len_err = abs(c.length_mm - src.length_mm) / len_ref
            if dist <= pos_tol_mm and len_err <= len_tol_ratio and dist < best_dist:
                best_dist = dist
                best_id = c.edge_id

        if best_id is not None:
            conf = max(0.5, 0.85 * (1.0 - best_dist / max(pos_tol_mm, 1e-6)))
            return EntityResolution(
                source_id=edge_id,
                matched_ids=(best_id,),
                tier="GEOMETRIC_FALLBACK",
                confidence=round(conf, 4),
            )

        return EntityResolution(
            source_id=edge_id,
            matched_ids=(),
            tier="UNRESOLVED",
            confidence=0.0,
        )

    def resolve_vertex(
        self,
        vertex_id: str,
        candidates: Sequence[TrackedVertex],
        *,
        pos_tol_mm: float = 2.0,
    ) -> EntityResolution:
        """Resolve a previously registered vertex against new candidate vertices."""
        if vertex_id not in self._vertices:
            raise KeyError(f"Vertex {vertex_id!r} is not registered")
        src = self._vertices[vertex_id]

        # Layer 1: Incident face-set overlap via propagated lineage
        propagated_sets = [
            set(self._current_face_candidates(f)) for f in src.key.faces
        ]
        if all(propagated_sets):
            key_matches: list[str] = []
            for c in candidates:
                c_faces = set(c.key.faces)
                if all(bool(ps & c_faces) for ps in propagated_sets):
                    key_matches.append(c.vertex_id)
            if key_matches:
                return EntityResolution(
                    source_id=vertex_id,
                    matched_ids=tuple(key_matches),
                    tier="HISTORY_KEY",
                    confidence=1.0 if len(key_matches) == 1 else 0.9,
                )

        # Layer 2: Geometric proximity fallback
        best_id: str | None = None
        best_dist = float("inf")
        for c in candidates:
            dist = _dist3d(src.point_mm, c.point_mm)
            if dist <= pos_tol_mm and dist < best_dist:
                best_dist = dist
                best_id = c.vertex_id

        if best_id is not None:
            conf = max(0.5, 0.85 * (1.0 - best_dist / max(pos_tol_mm, 1e-6)))
            return EntityResolution(
                source_id=vertex_id,
                matched_ids=(best_id,),
                tier="GEOMETRIC_FALLBACK",
                confidence=round(conf, 4),
            )

        return EntityResolution(
            source_id=vertex_id,
            matched_ids=(),
            tier="UNRESOLVED",
            confidence=0.0,
        )


def extract_occ_edge_vertex_snapshot(
    shape: Any,
    face_names: Mapping[int, str] | None = None,
) -> tuple[tuple[TrackedEdge, ...], tuple[TrackedVertex, ...]]:
    """Extract TrackedEdge and TrackedVertex snapshots from a live OCC shape."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import (
        TopTools_IndexedDataMapOfShapeListOfShape,
        TopTools_IndexedMapOfShape,
        TopTools_ListIteratorOfListOfShape,
    )
    from OCC.Core.TopoDS import topods

    face_map = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, TopAbs_FACE, face_map)
    idx_to_name: dict[int, str] = {}
    for i in range(1, face_map.Extent() + 1):
        idx_to_name[i] = (
            face_names[i] if (face_names and i in face_names) else f"Face_{i}"
        )

    edge_to_faces = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(shape, TopAbs_EDGE, TopAbs_FACE, edge_to_faces)

    edges_out: list[TrackedEdge] = []
    pair_counts: dict[tuple[str, str], int] = {}
    for ei in range(1, edge_to_faces.Extent() + 1):
        edge_shape = topods.Edge(edge_to_faces.FindKey(ei))
        if BRep_Tool.Degenerated(edge_shape):
            continue
        ancestors = edge_to_faces.FindFromIndex(ei)
        adj_names: list[str] = []
        it = TopTools_ListIteratorOfListOfShape(ancestors)
        while it.More():
            f_idx = face_map.FindIndex(it.Value())
            if f_idx > 0:
                name = idx_to_name[f_idx]
                if name not in adj_names:
                    adj_names.append(name)
            it.Next()
        if len(adj_names) < 2:
            adj_names = (adj_names + ["FREE_BOUNDARY", "FREE_BOUNDARY"])[:2]
        fa, fb = sorted(adj_names[:2])
        disambig = pair_counts.get((fa, fb), 0)
        pair_counts[(fa, fb)] = disambig + 1

        props = GProp_GProps()
        brepgprop.LinearProperties(edge_shape, props)
        cm = props.CentreOfMass()
        edges_out.append(
            TrackedEdge(
                edge_id=f"E{ei}",
                key=EdgeAdjacencyKey(fa, fb, disambig),
                midpoint_mm=(float(cm.X()), float(cm.Y()), float(cm.Z())),
                length_mm=float(props.Mass()),
            )
        )

    vtx_to_faces = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(shape, TopAbs_VERTEX, TopAbs_FACE, vtx_to_faces)
    verts_out: list[TrackedVertex] = []
    vtx_counts: dict[tuple[str, ...], int] = {}
    for vi in range(1, vtx_to_faces.Extent() + 1):
        vtx_shape = topods.Vertex(vtx_to_faces.FindKey(vi))
        ancestors = vtx_to_faces.FindFromIndex(vi)
        inc_names: list[str] = []
        it = TopTools_ListIteratorOfListOfShape(ancestors)
        while it.More():
            f_idx = face_map.FindIndex(it.Value())
            if f_idx > 0:
                name = idx_to_name[f_idx]
                if name not in inc_names:
                    inc_names.append(name)
            it.Next()
        ordered = tuple(sorted(inc_names))
        disambig = vtx_counts.get(ordered, 0)
        vtx_counts[ordered] = disambig + 1
        pnt = BRep_Tool.Pnt(vtx_shape)
        verts_out.append(
            TrackedVertex(
                vertex_id=f"V{vi}",
                key=VertexAdjacencyKey(ordered, disambig),
                point_mm=(float(pnt.X()), float(pnt.Y()), float(pnt.Z())),
            )
        )

    return tuple(edges_out), tuple(verts_out)


__all__ = [
    "EdgeAdjacencyKey",
    "EntityResolution",
    "HistoryDelta",
    "TnpEdgeVertexTracker",
    "TrackedEdge",
    "TrackedVertex",
    "VertexAdjacencyKey",
    "extract_occ_edge_vertex_snapshot",
]
