"""Topological & geometric B-Rep semantic diff between revisions with PMI impact analysis."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from kenforma.geometry.tnp_unified_graph import FaceGeomSignature, extract_occ_face_signature


@dataclass(frozen=True)
class FaceDiffEntry:
    """Single face diff classification between Rev A and Rev B."""

    face_id_a: str | None
    face_id_b: str | None
    status: str  # "UNCHANGED", "MODIFIED", "ADDED", "REMOVED"
    area_delta_mm2: float
    centroid_shift_mm: float
    pmi_impacted: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "face_id_a": self.face_id_a,
            "face_id_b": self.face_id_b,
            "status": self.status,
            "area_delta_mm2": float(self.area_delta_mm2),
            "centroid_shift_mm": float(self.centroid_shift_mm),
            "pmi_impacted": bool(self.pmi_impacted),
        }


@dataclass(frozen=True)
class BRepSemanticDiffResult:
    """Complete Rev A vs Rev B B-Rep topological, volumetric & PMI-impact diff report."""

    rev_a_faces: int
    rev_b_faces: int
    unchanged_count: int
    modified_count: int
    added_count: int
    removed_count: int
    volume_a_mm3: float
    volume_b_mm3: float
    delta_volume_mm3: float
    delta_volume_pct: float
    area_a_mm2: float
    area_b_mm2: float
    delta_area_mm2: float
    impacted_pmi_face_ids: tuple[str, ...]
    entries: tuple[FaceDiffEntry, ...]

    @property
    def is_geometrically_identical(self) -> bool:
        return self.modified_count == 0 and self.added_count == 0 and self.removed_count == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "rev_a_faces": int(self.rev_a_faces),
            "rev_b_faces": int(self.rev_b_faces),
            "unchanged_count": int(self.unchanged_count),
            "modified_count": int(self.modified_count),
            "added_count": int(self.added_count),
            "removed_count": int(self.removed_count),
            "volume_a_mm3": float(self.volume_a_mm3),
            "volume_b_mm3": float(self.volume_b_mm3),
            "delta_volume_mm3": float(self.delta_volume_mm3),
            "delta_volume_pct": float(self.delta_volume_pct),
            "area_a_mm2": float(self.area_a_mm2),
            "area_b_mm2": float(self.area_b_mm2),
            "delta_area_mm2": float(self.delta_area_mm2),
            "is_geometrically_identical": bool(self.is_geometrically_identical),
            "impacted_pmi_face_ids": list(self.impacted_pmi_face_ids),
            "entries": [e.to_dict() for e in self.entries],
        }


def _centroid_dist(a: FaceGeomSignature, b: FaceGeomSignature) -> float:
    dx = a.centroid_mm[0] - b.centroid_mm[0]
    dy = a.centroid_mm[1] - b.centroid_mm[1]
    dz = a.centroid_mm[2] - b.centroid_mm[2]
    return (dx * dx + dy * dy + dz * dz) ** 0.5


def diff_face_signature_sets(
    rev_a: Mapping[str, FaceGeomSignature],
    rev_b: Mapping[str, FaceGeomSignature],
    *,
    volume_a_mm3: float = 0.0,
    volume_b_mm3: float = 0.0,
    pmi_bound_face_ids: Sequence[str] = (),
    match_tol: float = 15.0,
    unchanged_area_tol_mm2: float = 1e-2,
    unchanged_shift_tol_mm: float = 1e-2,
) -> BRepSemanticDiffResult:
    """Compute deterministic face-level semantic diff and PMI impact between two signature maps."""
    pmi_set = set(pmi_bound_face_ids)
    unmatched_b = set(rev_b.keys())
    entries: list[FaceDiffEntry] = []
    impacted_pmi: list[str] = []

    unchanged = 0
    modified = 0
    removed = 0

    for fid_a in sorted(rev_a):
        sig_a = rev_a[fid_a]
        matched_b: str | None = None

        # Prefer exact ID match if compatible surface type; else greedy best signature match
        if fid_a in unmatched_b and rev_b[fid_a].surface_type == sig_a.surface_type:
            matched_b = fid_a
        else:
            best_id: str | None = None
            best_d = float("inf")
            for fid_b in sorted(unmatched_b):
                d = sig_a.similarity_distance(rev_b[fid_b])
                if d < best_d:
                    best_d = d
                    best_id = fid_b
            if best_id is not None and best_d <= match_tol:
                matched_b = best_id

        if matched_b is None:
            removed += 1
            hit_pmi = fid_a in pmi_set
            if hit_pmi:
                impacted_pmi.append(fid_a)
            entries.append(FaceDiffEntry(fid_a, None, "REMOVED", -sig_a.area_mm2, 0.0, hit_pmi))
            continue

        unmatched_b.remove(matched_b)
        sig_b = rev_b[matched_b]
        area_delta = sig_b.area_mm2 - sig_a.area_mm2
        shift = _centroid_dist(sig_a, sig_b)
        if abs(area_delta) <= unchanged_area_tol_mm2 and shift <= unchanged_shift_tol_mm:
            unchanged += 1
            entries.append(FaceDiffEntry(fid_a, matched_b, "UNCHANGED", area_delta, shift, False))
        else:
            modified += 1
            hit_pmi = fid_a in pmi_set
            if hit_pmi:
                impacted_pmi.append(fid_a)
            entries.append(FaceDiffEntry(fid_a, matched_b, "MODIFIED", area_delta, shift, hit_pmi))

    added = 0
    for fid_b in sorted(unmatched_b):
        added += 1
        entries.append(FaceDiffEntry(None, fid_b, "ADDED", rev_b[fid_b].area_mm2, 0.0, False))

    area_a = sum(s.area_mm2 for s in rev_a.values())
    area_b = sum(s.area_mm2 for s in rev_b.values())
    dv = volume_b_mm3 - volume_a_mm3
    dv_pct = (100.0 * dv / volume_a_mm3) if abs(volume_a_mm3) > 1e-9 else 0.0

    return BRepSemanticDiffResult(
        rev_a_faces=len(rev_a),
        rev_b_faces=len(rev_b),
        unchanged_count=unchanged,
        modified_count=modified,
        added_count=added,
        removed_count=removed,
        volume_a_mm3=float(volume_a_mm3),
        volume_b_mm3=float(volume_b_mm3),
        delta_volume_mm3=float(dv),
        delta_volume_pct=float(dv_pct),
        area_a_mm2=float(area_a),
        area_b_mm2=float(area_b),
        delta_area_mm2=float(area_b - area_a),
        impacted_pmi_face_ids=tuple(sorted(impacted_pmi)),
        entries=tuple(entries),
    )


def diff_occ_shapes(
    shape_a: Any,
    shape_b: Any,
    *,
    pmi_bound_face_ids: Sequence[str] = (),
) -> BRepSemanticDiffResult:
    """Extract live OCC face signatures & volumes for Rev A vs Rev B and compute semantic diff."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    def _extract_map(shape: Any, prefix: str) -> tuple[dict[str, FaceGeomSignature], float]:
        vp = GProp_GProps()
        brepgprop.VolumeProperties(shape, vp)
        vol = float(vp.Mass())
        sigs: list[FaceGeomSignature] = []
        exp = TopExp_Explorer(shape, TopAbs_FACE)
        while exp.More():
            sigs.append(extract_occ_face_signature(topods.Face(exp.Current())))
            exp.Next()
        sigs.sort(key=_sig_order_key)
        return ({f"{prefix}.F{i}": s for i, s in enumerate(sigs)}, vol)

    map_a, vol_a = _extract_map(shape_a, "RevA")
    map_b, vol_b = _extract_map(shape_b, "RevB")
    return diff_face_signature_sets(
        map_a,
        map_b,
        volume_a_mm3=vol_a,
        volume_b_mm3=vol_b,
        pmi_bound_face_ids=pmi_bound_face_ids,
    )


def _sig_order_key(sig: FaceGeomSignature) -> tuple[str, float, float, float, float]:
    return (
        sig.surface_type,
        round(sig.centroid_mm[2], 3),
        round(sig.centroid_mm[1], 3),
        round(sig.centroid_mm[0], 3),
        -round(sig.area_mm2, 3),
    )
