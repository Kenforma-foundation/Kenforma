"""Detects & heals micro-edges, needle/sliver faces & near-tangent seams in OCC.

Pure-Python anomaly classification runs without OpenCASCADE. Live OCC auditing
and ``ShapeFix_Wireframe`` / ``ShapeFix_Shape`` cleaning lazy-import
``pythonocc-core`` only when operating on ``TopoDS_Shape`` solids.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence


@dataclass(frozen=True)
class EdgeMetricSample:
    edge_index: int
    length_mm: float


@dataclass(frozen=True)
class FaceMetricSample:
    face_index: int
    area_mm2: float
    perimeter_mm: float

    @property
    def aspect_ratio(self) -> float:
        """Isoperimetric slenderness ratio P^2 / (16 * A) (>= 1 for a square)."""
        if self.area_mm2 <= 1e-12:
            return float("inf")
        return (self.perimeter_mm * self.perimeter_mm) / (16.0 * self.area_mm2)


@dataclass(frozen=True)
class SliverAuditReport:
    """Pure-Python diagnostic report of micro-edges and sliver faces."""

    n_edges: int
    n_faces: int
    micro_edge_indices: tuple[int, ...]
    sliver_face_indices: tuple[int, ...]
    is_clean: bool


@dataclass(frozen=True)
class OccSliverCleanResult:
    """Result of auditing and cleaning an OCC solid while checking volume preservation."""

    before_audit: SliverAuditReport
    after_audit: SliverAuditReport
    is_valid_brep: bool
    volume_before_mm3: float
    volume_after_mm3: float
    volume_delta_pct: float
    volume_preserved: bool
    shape: Any


def detect_sliver_anomalies(
    faces: Sequence[FaceMetricSample],
    edges: Sequence[EdgeMetricSample],
    *,
    min_edge_mm: float = 0.05,
    min_face_area_mm2: float = 0.05,
    max_aspect_ratio: float = 25.0,
) -> SliverAuditReport:
    """Flag micro-edges and high-aspect-ratio or near-zero-area sliver faces."""
    micro_edges = tuple(
        sorted(e.edge_index for e in edges if e.length_mm < min_edge_mm)
    )
    sliver_faces = tuple(
        sorted(
            f.face_index
            for f in faces
            if f.area_mm2 < min_face_area_mm2 or f.aspect_ratio > max_aspect_ratio
        )
    )
    return SliverAuditReport(
        n_edges=len(edges),
        n_faces=len(faces),
        micro_edge_indices=micro_edges,
        sliver_face_indices=sliver_faces,
        is_clean=(len(micro_edges) == 0 and len(sliver_faces) == 0),
    )


def _audit_occ_shape(
    shape: Any,
    *,
    min_edge_mm: float,
    min_face_area_mm2: float,
    max_aspect_ratio: float,
) -> SliverAuditReport:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape
    from OCC.Core.TopoDS import topods

    emap = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, TopAbs_EDGE, emap)
    edge_samples: list[EdgeMetricSample] = []
    for i in range(1, emap.Extent() + 1):
        edge = topods.Edge(emap.FindKey(i))
        if BRep_Tool.Degenerated(edge):
            continue
        ep = GProp_GProps()
        brepgprop.LinearProperties(edge, ep)
        edge_samples.append(EdgeMetricSample(i, abs(float(ep.Mass()))))

    fmap = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, TopAbs_FACE, fmap)
    face_samples: list[FaceMetricSample] = []
    for i in range(1, fmap.Extent() + 1):
        face = topods.Face(fmap.FindKey(i))
        fp = GProp_GProps()
        brepgprop.SurfaceProperties(face, fp)
        area = abs(float(fp.Mass()))

        sub_e = TopTools_IndexedMapOfShape()
        topexp.MapShapes(face, TopAbs_EDGE, sub_e)
        perim = 0.0
        for j in range(1, sub_e.Extent() + 1):
            se = topods.Edge(sub_e.FindKey(j))
            if BRep_Tool.Degenerated(se):
                continue
            sp = GProp_GProps()
            brepgprop.LinearProperties(se, sp)
            perim += abs(float(sp.Mass()))
        face_samples.append(FaceMetricSample(i, area, perim))

    return detect_sliver_anomalies(
        face_samples,
        edge_samples,
        min_edge_mm=min_edge_mm,
        min_face_area_mm2=min_face_area_mm2,
        max_aspect_ratio=max_aspect_ratio,
    )


def audit_and_clean_occ_slivers(
    shape: Any,
    *,
    min_edge_mm: float = 0.05,
    min_face_area_mm2: float = 0.05,
    max_aspect_ratio: float = 25.0,
    max_tol_mm: float = 0.1,
    volume_tol_pct: float = 0.5,
) -> OccSliverCleanResult:
    """Detect and heal micro-edges/sliver faces on an OCC solid while checking volume."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeFix import ShapeFix_Shape, ShapeFix_Wireframe

    vp0 = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp0)
    vol0 = abs(float(vp0.Mass()))

    before = _audit_occ_shape(
        shape,
        min_edge_mm=min_edge_mm,
        min_face_area_mm2=min_face_area_mm2,
        max_aspect_ratio=max_aspect_ratio,
    )

    # Apply wireframe small-edge collapse + general ShapeFix healing
    wf = ShapeFix_Wireframe(shape)
    wf.SetPrecision(float(min_edge_mm))
    wf.SetMaxTolerance(float(max_tol_mm))
    wf.FixSmallEdges()
    wf.FixWireGaps()
    fixed_wf = wf.Shape()

    sf = ShapeFix_Shape(fixed_wf)
    sf.SetPrecision(float(min_edge_mm))
    sf.SetMaxTolerance(float(max_tol_mm))
    sf.Perform()
    cleaned = sf.Shape()

    after = _audit_occ_shape(
        cleaned,
        min_edge_mm=min_edge_mm,
        min_face_area_mm2=min_face_area_mm2,
        max_aspect_ratio=max_aspect_ratio,
    )
    vp1 = GProp_GProps()
    brepgprop.VolumeProperties(cleaned, vp1)
    vol1 = abs(float(vp1.Mass()))
    delta_pct = (
        100.0 * abs(vol1 - vol0) / max(vol0, 1e-12)
        if math.isfinite(vol0) and vol0 > 0.0
        else 0.0
    )
    valid = bool(BRepCheck_Analyzer(cleaned).IsValid())
    return OccSliverCleanResult(
        before_audit=before,
        after_audit=after,
        is_valid_brep=valid,
        volume_before_mm3=vol0,
        volume_after_mm3=vol1,
        volume_delta_pct=round(delta_pct, 6),
        volume_preserved=(delta_pct <= volume_tol_pct),
        shape=cleaned,
    )


__all__ = [
    "EdgeMetricSample",
    "FaceMetricSample",
    "OccSliverCleanResult",
    "SliverAuditReport",
    "audit_and_clean_occ_slivers",
    "detect_sliver_anomalies",
]
