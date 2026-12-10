"""Open-shell gap bridging, naked-edge sewing, normal unification & solid closure.

Pure-Python manifold edge-incidence diagnostics and gap-bridge pairing run
without OpenCASCADE. Live OCC face sewing, normal unification, and closed-solid
verification lazy-import ``pythonocc-core`` only when operating on OCC shapes.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

Vec3 = tuple[float, float, float]


def _qpt(pt: Vec3, tol: float) -> tuple[int, int, int]:
    inv = 1.0 / max(tol, 1e-9)
    return (int(round(pt[0] * inv)), int(round(pt[1] * inv)), int(round(pt[2] * inv)))


def _dist3d(a: Vec3, b: Vec3) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


@dataclass(frozen=True)
class FaceLoop3D:
    """Closed 3D boundary loop of one shell face for pure-Python topology audit."""

    face_id: str
    vertices_mm: tuple[Vec3, ...]


@dataclass(frozen=True)
class ShellWatertightReport:
    """Pure-Python manifold & gap-bridge audit of a face collection."""

    n_faces: int
    n_manifold_edges: int
    n_naked_edges: int
    n_non_manifold_edges: int
    n_bridgeable_gap_pairs: int
    is_watertight: bool


@dataclass(frozen=True)
class WatertightStitchResult:
    """Outcome of OCC face sewing, normal unification, and solid closure."""

    success: bool
    is_valid_brep: bool
    is_closed_solid: bool
    n_input_faces: int
    n_free_edges: int
    n_multiple_edges: int
    volume_mm3: float
    shape: Any = None
    warnings: tuple[str, ...] = ()


def analyze_shell_watertightness(
    faces: Sequence[FaceLoop3D],
    *,
    vertex_tol_mm: float = 1e-3,
    bridge_tol_mm: float = 0.25,
) -> ShellWatertightReport:
    """Audit edge incidence (manifold vs. naked vs. non-manifold) & bridgeable gaps."""
    edge_counts: dict[tuple[tuple[int, int, int], tuple[int, int, int]], int] = {}
    edge_midpoints: dict[tuple[tuple[int, int, int], tuple[int, int, int]], Vec3] = {}

    for face in faces:
        verts = face.vertices_mm
        n = len(verts)
        for i in range(n):
            a = verts[i]
            b = verts[(i + 1) % n]
            qa = _qpt(a, vertex_tol_mm)
            qb = _qpt(b, vertex_tol_mm)
            if qa == qb:
                continue
            key = (qa, qb) if qa < qb else (qb, qa)
            edge_counts[key] = edge_counts.get(key, 0) + 1
            edge_midpoints.setdefault(
                key, (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]), 0.5 * (a[2] + b[2]))
            )

    n_manifold = sum(1 for c in edge_counts.values() if c == 2)
    naked_keys = [k for k, c in edge_counts.items() if c == 1]
    n_non_manifold = sum(1 for c in edge_counts.values() if c > 2)

    # Count distinct naked-edge pairs whose midpoints are within bridge_tol_mm
    used: set[int] = set()
    bridge_pairs = 0
    for i in range(len(naked_keys)):
        if i in used:
            continue
        mi = edge_midpoints[naked_keys[i]]
        for j in range(i + 1, len(naked_keys)):
            if j in used:
                continue
            mj = edge_midpoints[naked_keys[j]]
            if _dist3d(mi, mj) <= bridge_tol_mm:
                used.add(i)
                used.add(j)
                bridge_pairs += 1
                break

    is_wt = len(faces) > 0 and len(naked_keys) == 0 and n_non_manifold == 0
    return ShellWatertightReport(
        n_faces=len(faces),
        n_manifold_edges=n_manifold,
        n_naked_edges=len(naked_keys),
        n_non_manifold_edges=n_non_manifold,
        n_bridgeable_gap_pairs=bridge_pairs,
        is_watertight=is_wt,
    )


def stitch_occ_faces_to_solid(
    shapes: Sequence[Any],
    *,
    sew_tol_mm: float = 1e-2,
    max_tol_mm: float = 0.25,
    unify_normals: bool = True,
) -> WatertightStitchResult:
    """Sew open OCC faces/shells into a closed, outward-oriented, valid solid."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepLib import breplib
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeFix import ShapeFix_Shape
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer, topexp
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape
    from OCC.Core.TopoDS import topods

    if not shapes:
        raise ValueError("shapes must not be empty")

    n_input_faces = 0
    sewer = BRepBuilderAPI_Sewing(float(sew_tol_mm))
    sewer.SetMaxTolerance(float(max_tol_mm))
    for s in shapes:
        fmap = TopTools_IndexedMapOfShape()
        topexp.MapShapes(s, TopAbs_FACE, fmap)
        n_input_faces += int(fmap.Extent())
        sewer.Add(s)

    sewer.Perform()
    sewed = sewer.SewedShape()
    n_free = int(sewer.NbFreeEdges())
    n_mult = int(sewer.NbMultipleEdges())

    fixer = ShapeFix_Shape(sewed)
    fixer.SetPrecision(float(sew_tol_mm))
    fixer.SetMaxTolerance(float(max_tol_mm))
    fixer.Perform()
    healed = fixer.Shape()

    warnings: list[str] = []
    final_shape = healed
    is_closed_solid = False

    if n_free == 0:
        exp = TopExp_Explorer(healed, TopAbs_SHELL)
        if exp.More():
            maker = BRepBuilderAPI_MakeSolid()
            while exp.More():
                maker.Add(topods.Shell(exp.Current()))
                exp.Next()
            maker.Build()
            if maker.IsDone():
                solid = maker.Solid()
                if unify_normals:
                    breplib.OrientClosedSolid(solid)
                final_shape = solid
                is_closed_solid = True
            else:
                warnings.append("MakeSolid did not finish; returning sewed shell.")
    else:
        warnings.append(f"Shell remains open with {n_free} naked edges.")

    valid = bool(BRepCheck_Analyzer(final_shape).IsValid())
    vol_mm3 = 0.0
    if is_closed_solid:
        props = GProp_GProps()
        brepgprop.VolumeProperties(final_shape, props)
        vol_mm3 = abs(float(props.Mass()))

    return WatertightStitchResult(
        success=valid and is_closed_solid,
        is_valid_brep=valid,
        is_closed_solid=is_closed_solid,
        n_input_faces=n_input_faces,
        n_free_edges=n_free,
        n_multiple_edges=n_mult,
        volume_mm3=vol_mm3,
        shape=final_shape,
        warnings=tuple(warnings),
    )


__all__ = [
    "FaceLoop3D",
    "ShellWatertightReport",
    "Vec3",
    "WatertightStitchResult",
    "analyze_shell_watertightness",
    "stitch_occ_faces_to_solid",
]
