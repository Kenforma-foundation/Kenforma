"""Two-Layer TNP drawing-edge/face projection binder with deterministic entity IDs."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from typing import Any, Sequence

from kenforma.geometry.tnp_unified_graph import UnifiedTNPGraph


@dataclass(frozen=True)
class ProjectedEntity2D:
    """Projected 2D drawing edge or silhouette bound to a 3D TNP face ID."""

    entity_id: str
    view_name: str
    source_3d_face_id: str
    kind: str  # "edge", "silhouette", "centerline"
    p0_mm: tuple[float, float]
    p1_mm: tuple[float, float]
    visible: bool = True

    @property
    def midpoint_mm(self) -> tuple[float, float]:
        return (0.5 * (self.p0_mm[0] + self.p1_mm[0]), 0.5 * (self.p0_mm[1] + self.p1_mm[1]))

    @property
    def length_mm(self) -> float:
        return math.hypot(self.p1_mm[0] - self.p0_mm[0], self.p1_mm[1] - self.p0_mm[1])

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "view_name": self.view_name,
            "source_3d_face_id": self.source_3d_face_id,
            "kind": self.kind,
            "p0_mm": [float(self.p0_mm[0]), float(self.p0_mm[1])],
            "p1_mm": [float(self.p1_mm[0]), float(self.p1_mm[1])],
            "visible": bool(self.visible),
        }


@dataclass(frozen=True)
class DimensionAnchorBinding:
    """Drawing dimension anchor bound to one or two 2D projected entities."""

    dim_id: str
    view_name: str
    entity_ids: tuple[str, ...]
    source_3d_face_ids: tuple[str, ...]
    nominal_mm: float
    status: str  # "BOUND", "REBOUND_HISTORY", "REBOUND_PROXIMITY", "DANGLING"

    def to_dict(self) -> dict[str, Any]:
        return {
            "dim_id": self.dim_id,
            "view_name": self.view_name,
            "entity_ids": list(self.entity_ids),
            "source_3d_face_ids": list(self.source_3d_face_ids),
            "nominal_mm": float(self.nominal_mm),
            "status": self.status,
        }


@dataclass(frozen=True)
class DrawingRebindReport:
    """Summary of rebinding drawing dimensions after a 3D parametric rebuild."""

    drawing_id: str
    total_dimensions: int
    bound_direct: int
    rebound_history: int
    rebound_proximity: int
    dangling: int
    bindings: tuple[DimensionAnchorBinding, ...]
    manifest_sha256: str

    @property
    def all_attached(self) -> bool:
        return self.dangling == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "drawing_id": self.drawing_id,
            "total_dimensions": int(self.total_dimensions),
            "bound_direct": int(self.bound_direct),
            "rebound_history": int(self.rebound_history),
            "rebound_proximity": int(self.rebound_proximity),
            "dangling": int(self.dangling),
            "all_attached": bool(self.all_attached),
            "manifest_sha256": self.manifest_sha256,
            "bindings": [b.to_dict() for b in self.bindings],
        }


def make_deterministic_entity_id(
    view_name: str,
    source_3d_face_id: str,
    kind: str,
    ordinal: int = 0,
) -> str:
    """Create a deterministic history-backed 2D projected entity identifier."""
    return f"{view_name}::{source_3d_face_id}::{kind}#{ordinal}"


def _edge_2d_distance(a: ProjectedEntity2D, b: ProjectedEntity2D) -> float:
    ma = a.midpoint_mm
    mb = b.midpoint_mm
    mid_dist = math.hypot(ma[0] - mb[0], ma[1] - mb[1])
    len_diff = abs(a.length_mm - b.length_mm)
    return mid_dist + 0.5 * len_diff


class TNPDrawingBinderV2:
    """Two-Layer TNP drawing projection binder surviving topological splits & rebuilds."""

    def __init__(self, drawing_id: str) -> None:
        self.drawing_id = drawing_id
        self._entities: dict[str, ProjectedEntity2D] = {}
        self._anchors: list[DimensionAnchorBinding] = []

    def register_projected_entities(self, entities: Sequence[ProjectedEntity2D]) -> None:
        for ent in entities:
            self._entities[ent.entity_id] = ent

    def bind_dimension(
        self,
        dim_id: str,
        view_name: str,
        entity_ids: Sequence[str],
        nominal_mm: float,
    ) -> DimensionAnchorBinding:
        if not entity_ids:
            raise ValueError("bind_dimension requires at least one entity_id")
        face_ids: list[str] = []
        for eid in entity_ids:
            if eid not in self._entities:
                raise KeyError(f"Unknown projected entity {eid!r}")
            face_ids.append(self._entities[eid].source_3d_face_id)
        binding = DimensionAnchorBinding(
            dim_id=dim_id,
            view_name=view_name,
            entity_ids=tuple(entity_ids),
            source_3d_face_ids=tuple(face_ids),
            nominal_mm=float(nominal_mm),
            status="BOUND",
        )
        self._anchors.append(binding)
        return binding

    def rebind_after_rebuild(
        self,
        tnp_graph: UnifiedTNPGraph,
        new_entities: Sequence[ProjectedEntity2D],
        *,
        max_proximity_mm: float = 15.0,
    ) -> DrawingRebindReport:
        """Rebind all drawing dimensions via Layer-1 TNP history -> Layer-2 2D proximity."""
        old_entities = dict(self._entities)
        new_by_id = {e.entity_id: e for e in new_entities}
        new_by_view_face: dict[tuple[str, str], list[ProjectedEntity2D]] = {}
        for e in new_entities:
            new_by_view_face.setdefault((e.view_name, e.source_3d_face_id), []).append(e)

        updated_bindings: list[DimensionAnchorBinding] = []
        direct = 0
        hist = 0
        prox = 0
        dangling = 0

        for anc in self._anchors:
            new_eids: list[str] = []
            new_fids: list[str] = []
            worst_status = "BOUND"

            for old_eid, old_fid in zip(anc.entity_ids, anc.source_3d_face_ids):
                # 1. Exact ID match
                if old_eid in new_by_id:
                    new_eids.append(old_eid)
                    new_fids.append(new_by_id[old_eid].source_3d_face_id)
                    continue

                # 2. Layer-1 TNP history descendant lookup
                desc_faces = tnp_graph.active_descendants(old_fid)
                matched_ent: ProjectedEntity2D | None = None
                for dfid in desc_faces:
                    cands = new_by_view_face.get((anc.view_name, dfid), ())
                    if cands:
                        old_ent = old_entities.get(old_eid)
                        if old_ent is not None:
                            matched_ent = min(cands, key=self._make_dist_key(old_ent))
                        else:
                            matched_ent = cands[0]
                        break

                if matched_ent is not None:
                    new_eids.append(matched_ent.entity_id)
                    new_fids.append(matched_ent.source_3d_face_id)
                    if worst_status == "BOUND":
                        worst_status = "REBOUND_HISTORY"
                    continue

                # 3. Layer-2 2D geometric proximity fallback in same view
                old_ent = old_entities.get(old_eid)
                view_cands = [e for e in new_entities if e.view_name == anc.view_name]
                if old_ent is not None and view_cands:
                    best = min(view_cands, key=self._make_dist_key(old_ent))
                    if _edge_2d_distance(old_ent, best) <= max_proximity_mm:
                        new_eids.append(best.entity_id)
                        new_fids.append(best.source_3d_face_id)
                        if worst_status in ("BOUND", "REBOUND_HISTORY"):
                            worst_status = "REBOUND_PROXIMITY"
                        continue

                worst_status = "DANGLING"

            if worst_status == "BOUND":
                direct += 1
            elif worst_status == "REBOUND_HISTORY":
                hist += 1
            elif worst_status == "REBOUND_PROXIMITY":
                prox += 1
            else:
                dangling += 1

            updated_bindings.append(
                DimensionAnchorBinding(
                    dim_id=anc.dim_id,
                    view_name=anc.view_name,
                    entity_ids=tuple(new_eids),
                    source_3d_face_ids=tuple(new_fids),
                    nominal_mm=anc.nominal_mm,
                    status=worst_status,
                )
            )

        self._entities = new_by_id
        self._anchors = updated_bindings
        payload = json.dumps([b.to_dict() for b in updated_bindings], sort_keys=True)
        sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return DrawingRebindReport(
            drawing_id=self.drawing_id,
            total_dimensions=len(updated_bindings),
            bound_direct=direct,
            rebound_history=hist,
            rebound_proximity=prox,
            dangling=dangling,
            bindings=tuple(updated_bindings),
            manifest_sha256=sha,
        )

    @staticmethod
    def _make_dist_key(ref: ProjectedEntity2D) -> Any:
        def _dist(cand: ProjectedEntity2D) -> tuple[float, str]:
            return (_edge_2d_distance(ref, cand), cand.entity_id)

        return _dist
