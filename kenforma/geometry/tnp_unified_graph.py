"""Unified Two-Layer TNP Graph: BRepTools_History lineage + geometric-signature fallback."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any


@dataclass(frozen=True)
class FaceGeomSignature:
    """Geometric fingerprint of a B-Rep face for Layer-2 signature recovery."""

    area_mm2: float
    centroid_mm: tuple[float, float, float]
    normal_dir: tuple[float, float, float]
    surface_type: str = "plane"

    def similarity_distance(self, other: FaceGeomSignature) -> float:
        """Lower is better; 0.0 indicates an exact geometric match."""
        type_pen = 0.0 if self.surface_type == other.surface_type else 1000.0
        dx = self.centroid_mm[0] - other.centroid_mm[0]
        dy = self.centroid_mm[1] - other.centroid_mm[1]
        dz = self.centroid_mm[2] - other.centroid_mm[2]
        cent_dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        area_scale = max(1.0, self.area_mm2, other.area_mm2)
        area_rel = abs(self.area_mm2 - other.area_mm2) / area_scale
        dot = max(
            -1.0,
            min(
                1.0,
                self.normal_dir[0] * other.normal_dir[0]
                + self.normal_dir[1] * other.normal_dir[1]
                + self.normal_dir[2] * other.normal_dir[2],
            ),
        )
        ang_pen = (1.0 - dot) * 25.0
        return type_pen + cent_dist + area_rel * 20.0 + ang_pen

    def to_dict(self) -> dict[str, Any]:
        return {
            "area_mm2": float(self.area_mm2),
            "centroid_mm": [float(v) for v in self.centroid_mm],
            "normal_dir": [float(v) for v in self.normal_dir],
            "surface_type": self.surface_type,
        }


@dataclass
class TNPNode:
    """Single topological face node in the unified TNP lineage graph."""

    stable_id: str
    feature_name: str
    local_tag: str
    status: str = "ACTIVE"  # ACTIVE, MODIFIED, SPLIT, REMOVED
    signature: FaceGeomSignature | None = None
    parents: list[str] = field(default_factory=list)
    children: list[str] = field(default_factory=list)
    drawing_refs: list[tuple[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "stable_id": self.stable_id,
            "feature_name": self.feature_name,
            "local_tag": self.local_tag,
            "status": self.status,
            "signature": None if self.signature is None else self.signature.to_dict(),
            "parents": list(self.parents),
            "children": list(self.children),
            "drawing_refs": [[d, a] for d, a in self.drawing_refs],
        }


@dataclass(frozen=True)
class DrawingBindingResolution:
    """Resolution of a drawing annotation's bound TNP face through split/modify lineage."""

    drawing_id: str
    annotation_id: str
    original_face_id: str
    active_face_ids: tuple[str, ...]
    resolution_layer: str  # "history_direct", "history_descendant", "signature_fallback", "orphaned"

    def to_dict(self) -> dict[str, Any]:
        return {
            "drawing_id": self.drawing_id,
            "annotation_id": self.annotation_id,
            "original_face_id": self.original_face_id,
            "active_face_ids": list(self.active_face_ids),
            "resolution_layer": self.resolution_layer,
        }


class UnifiedTNPGraph:
    """Two-layer TNP graph unifying BRepTools_History lineage and drawing face bindings."""

    def __init__(self) -> None:
        self._nodes: dict[str, TNPNode] = {}
        self._bindings: list[tuple[str, str, str]] = []  # (drawing_id, annotation_id, face_id)

    def register_face(
        self,
        feature_name: str,
        local_tag: str,
        *,
        signature: FaceGeomSignature | None = None,
        parents: list[str] | None = None,
    ) -> TNPNode:
        stable_id = f"{feature_name}.{local_tag}"
        node = TNPNode(
            stable_id=stable_id,
            feature_name=feature_name,
            local_tag=local_tag,
            status="ACTIVE",
            signature=signature,
            parents=list(parents or ()),
        )
        self._nodes[stable_id] = node
        for pid in node.parents:
            if pid in self._nodes and stable_id not in self._nodes[pid].children:
                self._nodes[pid].children.append(stable_id)
        return node

    def record_history_step(
        self,
        feature_name: str,
        *,
        modified_map: dict[str, list[tuple[str, FaceGeomSignature | None]]] | None = None,
        generated_list: list[tuple[str, FaceGeomSignature | None]] | None = None,
        deleted_ids: list[str] | None = None,
    ) -> list[str]:
        """Layer 1: record exact BRepTools_History modified, generated & deleted face transitions."""
        created: list[str] = []
        for parent_id, descendants in (modified_map or {}).items():
            parent = self._nodes.get(parent_id)
            if parent is not None:
                parent.status = "SPLIT" if len(descendants) > 1 else "MODIFIED"
            for local_tag, sig in descendants:
                child = self.register_face(feature_name, local_tag, signature=sig, parents=[parent_id])
                created.append(child.stable_id)

        for local_tag, sig in generated_list or ():
            node = self.register_face(feature_name, local_tag, signature=sig)
            created.append(node.stable_id)

        for dead_id in deleted_ids or ():
            if dead_id in self._nodes:
                self._nodes[dead_id].status = "REMOVED"
        return created

    def active_descendants(self, face_id: str) -> list[str]:
        """Follow Layer-1 lineage edges to find all currently ACTIVE descendants of face_id."""
        if face_id not in self._nodes:
            return []
        node = self._nodes[face_id]
        if node.status == "ACTIVE":
            return [face_id]
        found: list[str] = []
        stack = list(node.children)
        visited: set[str] = {face_id}
        while stack:
            cid = stack.pop(0)
            if cid in visited or cid not in self._nodes:
                continue
            visited.add(cid)
            cnode = self._nodes[cid]
            if cnode.status == "ACTIVE":
                found.append(cid)
            else:
                stack.extend(cnode.children)
        return found

    def match_by_signature(
        self,
        target_sig: FaceGeomSignature,
        *,
        max_distance: float = 25.0,
    ) -> str | None:
        """Layer 2: match a geometric signature against currently ACTIVE faces."""
        best_id: str | None = None
        best_dist = float("inf")
        for fid, node in sorted(self._nodes.items()):
            if node.status != "ACTIVE" or node.signature is None:
                continue
            dist = target_sig.similarity_distance(node.signature)
            if dist < best_dist:
                best_dist = dist
                best_id = fid
        if best_id is not None and best_dist <= max_distance:
            return best_id
        return None

    def bind_drawing_ref(self, face_id: str, drawing_id: str, annotation_id: str) -> None:
        """Bind a 2D drawing annotation to a stable 3D face ID."""
        if face_id not in self._nodes:
            raise KeyError(f"Unknown face_id {face_id!r}")
        self._nodes[face_id].drawing_refs.append((drawing_id, annotation_id))
        self._bindings.append((drawing_id, annotation_id, face_id))

    def resolve_drawing_bindings(self, drawing_id: str) -> list[DrawingBindingResolution]:
        """Resolve all drawing annotations for drawing_id via Layer-1 history -> Layer-2 signature."""
        out: list[DrawingBindingResolution] = []
        for did, aid, orig_id in self._bindings:
            if did != drawing_id:
                continue
            node = self._nodes.get(orig_id)
            if node is None:
                out.append(DrawingBindingResolution(did, aid, orig_id, (), "orphaned"))
                continue
            if node.status == "ACTIVE":
                out.append(DrawingBindingResolution(did, aid, orig_id, (orig_id,), "history_direct"))
                continue
            desc = self.active_descendants(orig_id)
            if desc:
                out.append(DrawingBindingResolution(did, aid, orig_id, tuple(desc), "history_descendant"))
                continue
            if node.signature is not None:
                matched = self.match_by_signature(node.signature)
                if matched is not None:
                    out.append(
                        DrawingBindingResolution(did, aid, orig_id, (matched,), "signature_fallback")
                    )
                    continue
            out.append(DrawingBindingResolution(did, aid, orig_id, (), "orphaned"))
        return out

    def active_face_ids(self) -> list[str]:
        return sorted(fid for fid, n in self._nodes.items() if n.status == "ACTIVE")

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_nodes": len(self._nodes),
            "active_count": len(self.active_face_ids()),
            "nodes": {k: self._nodes[k].to_dict() for k in sorted(self._nodes)},
        }


def extract_occ_face_signature(face: Any) -> FaceGeomSignature:
    """Extract a FaceGeomSignature directly from an OCC TopoDS_Face (lazy OCC import)."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import (
        GeomAbs_Cone,
        GeomAbs_Cylinder,
        GeomAbs_Plane,
        GeomAbs_Sphere,
        GeomAbs_Torus,
    )
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    area = float(props.Mass())
    cog = props.CentreOfMass()

    adapt = BRepAdaptor_Surface(face, True)
    stype = adapt.GetType()
    if stype == GeomAbs_Plane:
        sname = "plane"
        d = adapt.Plane().Axis().Direction()
        normal = (float(d.X()), float(d.Y()), float(d.Z()))
    elif stype == GeomAbs_Cylinder:
        sname = "cylinder"
        d = adapt.Cylinder().Axis().Direction()
        normal = (float(d.X()), float(d.Y()), float(d.Z()))
    elif stype == GeomAbs_Cone:
        sname = "cone"
        normal = (0.0, 0.0, 1.0)
    elif stype == GeomAbs_Sphere:
        sname = "sphere"
        normal = (0.0, 0.0, 1.0)
    elif stype == GeomAbs_Torus:
        sname = "torus"
        normal = (0.0, 0.0, 1.0)
    else:
        sname = "bspline"
        normal = (0.0, 0.0, 1.0)

    return FaceGeomSignature(
        area_mm2=area,
        centroid_mm=(float(cog.X()), float(cog.Y()), float(cog.Z())),
        normal_dir=normal,
        surface_type=sname,
    )
