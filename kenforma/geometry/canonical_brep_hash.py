"""Permutation-invariant canonical B-Rep fingerprint robust to exploration order.

Computes a deterministic SHA-256 fingerprint over quantized, lexicographically
sorted face and edge geometric invariants (surface/curve type, area/length,
centroid/midpoint, canonicalized normal/axis, and topological counts) so any
permutation of OCC face/edge iteration order produces the exact same hash.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any, Sequence

Vec3 = tuple[float, float, float]


def _qfloat(val: float, quant: float) -> int:
    return int(round(float(val) / max(quant, 1e-12)))


def _qvec(v: Vec3, quant: float) -> tuple[int, int, int]:
    return (_qfloat(v[0], quant), _qfloat(v[1], quant), _qfloat(v[2], quant))


@dataclass(frozen=True)
class FaceInvariant:
    """Order-independent geometric descriptor of one B-Rep face."""

    surface_kind: str
    area_mm2: float
    centroid_mm: Vec3
    normal_or_axis: Vec3
    n_edges: int

    def canonical_tuple(self, quant_mm: float = 1e-3) -> tuple[Any, ...]:
        return (
            self.surface_kind,
            _qfloat(self.area_mm2, quant_mm * quant_mm),
            _qvec(self.centroid_mm, quant_mm),
            _qvec(self.normal_or_axis, 1e-3),
            int(self.n_edges),
        )


@dataclass(frozen=True)
class EdgeInvariant:
    """Order-independent geometric descriptor of one B-Rep edge."""

    curve_kind: str
    length_mm: float
    midpoint_mm: Vec3

    def canonical_tuple(self, quant_mm: float = 1e-3) -> tuple[Any, ...]:
        return (
            self.curve_kind,
            _qfloat(self.length_mm, quant_mm),
            _qvec(self.midpoint_mm, quant_mm),
        )


@dataclass(frozen=True)
class CanonicalBRepFingerprint:
    """Permutation-invariant canonical B-Rep hash & summary counts."""

    n_faces: int
    n_edges: int
    n_vertices: int
    volume_mm3: float
    surface_area_mm2: float
    face_bag_sha256: str
    edge_bag_sha256: str
    canonical_sha256: str


def _sha256_json(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_canonical_brep_fingerprint(
    faces: Sequence[FaceInvariant],
    edges: Sequence[EdgeInvariant],
    *,
    n_vertices: int,
    volume_mm3: float,
    surface_area_mm2: float,
    quant_mm: float = 1e-3,
) -> CanonicalBRepFingerprint:
    """Hash sorted multisets of face/edge invariants into a permutation-invariant SHA-256."""
    sorted_faces = sorted(f.canonical_tuple(quant_mm) for f in faces)
    sorted_edges = sorted(e.canonical_tuple(quant_mm) for e in edges)

    face_hash = _sha256_json(sorted_faces)
    edge_hash = _sha256_json(sorted_edges)
    root_payload = {
        "schema": "kenforma.canonical_brep_hash.v2",
        "quant_mm": quant_mm,
        "n_faces": len(sorted_faces),
        "n_edges": len(sorted_edges),
        "n_vertices": int(n_vertices),
        "volume_q": _qfloat(volume_mm3, quant_mm ** 3 if quant_mm >= 1e-2 else 1e-3),
        "area_q": _qfloat(surface_area_mm2, quant_mm * quant_mm),
        "face_bag_sha256": face_hash,
        "edge_bag_sha256": edge_hash,
    }
    return CanonicalBRepFingerprint(
        n_faces=len(sorted_faces),
        n_edges=len(sorted_edges),
        n_vertices=int(n_vertices),
        volume_mm3=round(float(volume_mm3), 6),
        surface_area_mm2=round(float(surface_area_mm2), 6),
        face_bag_sha256=face_hash,
        edge_bag_sha256=edge_hash,
        canonical_sha256=_sha256_json(root_payload),
    )


def compute_occ_canonical_brep_hash(
    shape: Any,
    *,
    quant_mm: float = 1e-3,
) -> CanonicalBRepFingerprint:
    """Extract permutation-invariant canonical B-Rep fingerprint from a live OCC shape."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.GeomAbs import (
        GeomAbs_BSplineCurve,
        GeomAbs_BSplineSurface,
        GeomAbs_Circle,
        GeomAbs_Cone,
        GeomAbs_Cylinder,
        GeomAbs_Ellipse,
        GeomAbs_Line,
        GeomAbs_Plane,
        GeomAbs_Sphere,
        GeomAbs_Torus,
    )
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_VERTEX
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape
    from OCC.Core.TopoDS import topods

    vol_props = GProp_GProps()
    brepgprop.VolumeProperties(shape, vol_props)
    vol_mm3 = abs(float(vol_props.Mass()))

    area_props = GProp_GProps()
    brepgprop.SurfaceProperties(shape, area_props)
    total_area_mm2 = abs(float(area_props.Mass()))

    fmap = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, TopAbs_FACE, fmap)
    face_invs: list[FaceInvariant] = []
    for i in range(1, fmap.Extent() + 1):
        face = topods.Face(fmap.FindKey(i))
        fp = GProp_GProps()
        brepgprop.SurfaceProperties(face, fp)
        cm = fp.CentreOfMass()
        surf = BRepAdaptor_Surface(face, True)
        st = surf.GetType()
        axis: Vec3 = (0.0, 0.0, 0.0)
        if st == GeomAbs_Plane:
            kind = "plane"
            d = surf.Plane().Axis().Direction()
            sign = -1.0 if face.Orientation() == TopAbs_REVERSED else 1.0
            axis = (sign * float(d.X()), sign * float(d.Y()), sign * float(d.Z()))
        elif st == GeomAbs_Cylinder:
            kind = "cylinder"
            d = surf.Cylinder().Axis().Direction()
            axis = (abs(float(d.X())), abs(float(d.Y())), abs(float(d.Z())))
        elif st == GeomAbs_Cone:
            kind = "cone"
        elif st == GeomAbs_Sphere:
            kind = "sphere"
        elif st == GeomAbs_Torus:
            kind = "torus"
        elif st == GeomAbs_BSplineSurface:
            kind = "bspline"
        else:
            kind = "other"

        sub_edges = TopTools_IndexedMapOfShape()
        topexp.MapShapes(face, TopAbs_EDGE, sub_edges)
        face_invs.append(
            FaceInvariant(
                surface_kind=kind,
                area_mm2=abs(float(fp.Mass())),
                centroid_mm=(float(cm.X()), float(cm.Y()), float(cm.Z())),
                normal_or_axis=axis,
                n_edges=int(sub_edges.Extent()),
            )
        )

    emap = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, TopAbs_EDGE, emap)
    edge_invs: list[EdgeInvariant] = []
    for i in range(1, emap.Extent() + 1):
        edge = topods.Edge(emap.FindKey(i))
        if BRep_Tool.Degenerated(edge):
            continue
        ep = GProp_GProps()
        brepgprop.LinearProperties(edge, ep)
        cm = ep.CentreOfMass()
        curve = BRepAdaptor_Curve(edge)
        ct = curve.GetType()
        if ct == GeomAbs_Line:
            ckind = "line"
        elif ct == GeomAbs_Circle:
            ckind = "circle"
        elif ct == GeomAbs_Ellipse:
            ckind = "ellipse"
        elif ct == GeomAbs_BSplineCurve:
            ckind = "bspline"
        else:
            ckind = "other"
        edge_invs.append(
            EdgeInvariant(
                curve_kind=ckind,
                length_mm=abs(float(ep.Mass())),
                midpoint_mm=(float(cm.X()), float(cm.Y()), float(cm.Z())),
            )
        )

    vmap = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, TopAbs_VERTEX, vmap)
    return compute_canonical_brep_fingerprint(
        face_invs,
        edge_invs,
        n_vertices=int(vmap.Extent()),
        volume_mm3=vol_mm3,
        surface_area_mm2=total_area_mm2,
        quant_mm=quant_mm,
    )


__all__ = [
    "CanonicalBRepFingerprint",
    "EdgeInvariant",
    "FaceInvariant",
    "Vec3",
    "compute_canonical_brep_fingerprint",
    "compute_occ_canonical_brep_hash",
]
