"""Modular typed OCC kernel primitives (boolean, fillet, sweep, tessellation, volume).

Extracted low-level OpenCASCADE B-Rep kernel operations with typed results,
input validation, and lazy OCC imports so module import succeeds cleanly on
no-OCC environments. Designed to shrink ``kenforma/export/_step/evaluator.py``.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Tuple
import numpy as np


VALID_BOOLEAN_OPS = ("fuse", "cut", "common")


@dataclass(frozen=True)
class ShapeMetrics:
    volume_mm3: float
    surface_area_mm2: float
    com_mm: Tuple[float, float, float]
    bbox_min_mm: Tuple[float, float, float]
    bbox_max_mm: Tuple[float, float, float]
    is_valid: bool
    n_solids: int
    n_faces: int
    n_edges: int


@dataclass(frozen=True)
class BooleanOpResult:
    op: str
    shape: Any
    is_valid: bool
    volume_mm3: float
    fuzzy_tol_used: float


@dataclass(frozen=True)
class TessellationResult:
    vertices: np.ndarray  # (V, 3) float32
    indices: np.ndarray   # (T, 3) uint32
    n_faces_meshed: int
    linear_deflection: float
    angular_deflection: float


def has_occ() -> bool:
    try:
        import OCC.Core.TopoDS  # noqa: F401
        return True
    except Exception:
        return False


def _require_occ() -> None:
    if not has_occ():
        raise ImportError("pythonocc-core is required for OCC kernel_ops operations.")


def validate_boolean_op(op: str) -> str:
    op_low = op.strip().lower()
    if op_low not in VALID_BOOLEAN_OPS:
        raise ValueError(f"Unsupported boolean op {op!r}; expected one of {VALID_BOOLEAN_OPS}")
    return op_low


def occ_shape_metrics(shape: Any) -> ShapeMetrics:
    """Compute volume, surface area, CoM, bounding box, validity & topology counts."""
    _require_occ()
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    vol = float(vprops.Mass())
    com = vprops.CentreOfMass()

    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)
    area = float(sprops.Mass())

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    def _count(top_type: Any) -> int:
        exp = TopExp_Explorer(shape, top_type)
        cnt = 0
        while exp.More():
            cnt += 1
            exp.Next()
        return cnt

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    return ShapeMetrics(
        volume_mm3=vol,
        surface_area_mm2=area,
        com_mm=(float(com.X()), float(com.Y()), float(com.Z())),
        bbox_min_mm=(float(xmin), float(ymin), float(zmin)),
        bbox_max_mm=(float(xmax), float(ymax), float(zmax)),
        is_valid=valid,
        n_solids=_count(TopAbs_SOLID),
        n_faces=_count(TopAbs_FACE),
        n_edges=_count(TopAbs_EDGE),
    )


def occ_boolean_op(
    base: Any,
    tool: Any,
    op: str = "fuse",
    *,
    fuzzy_tol: float = 0.0,
) -> BooleanOpResult:
    """Run OCC boolean fuse/cut/common with optional fuzzy tolerance."""
    op_norm = validate_boolean_op(op)
    if fuzzy_tol < 0.0:
        raise ValueError("fuzzy_tol must be non-negative")
    _require_occ()
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse

    cls_map = {"fuse": BRepAlgoAPI_Fuse, "cut": BRepAlgoAPI_Cut, "common": BRepAlgoAPI_Common}
    algo = cls_map[op_norm]()
    algo.SetArguments(_shape_list(base))
    algo.SetTools(_shape_list(tool))
    if fuzzy_tol > 0.0:
        algo.SetFuzzyValue(float(fuzzy_tol))
    algo.Build()
    if not algo.IsDone():
        raise RuntimeError(f"OCC boolean {op_norm} failed")
    res_shape = algo.Shape()
    metrics = occ_shape_metrics(res_shape)
    return BooleanOpResult(op_norm, res_shape, metrics.is_valid, metrics.volume_mm3, float(fuzzy_tol))


def _shape_list(shape: Any) -> Any:
    from OCC.Core.TopTools import TopTools_ListOfShape

    lst = TopTools_ListOfShape()
    lst.Append(shape)
    return lst


def occ_fillet_all_edges(shape: Any, radius_mm: float) -> Any:
    """Apply uniform constant-radius fillet to all edges of an OCC solid."""
    if radius_mm <= 0.0:
        raise ValueError(f"radius_mm must be positive, got {radius_mm}")
    _require_occ()
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    mk = BRepFilletAPI_MakeFillet(shape)
    exp = TopExp_Explorer(shape, TopAbs_EDGE)
    added = 0
    while exp.More():
        mk.Add(float(radius_mm), topods.Edge(exp.Current()))
        added += 1
        exp.Next()
    if added == 0:
        raise ValueError("Shape has no edges to fillet")
    mk.Build()
    if not mk.IsDone():
        raise RuntimeError(f"OCC fillet (r={radius_mm} mm) failed")
    return mk.Shape()


def occ_pipe_sweep(profile_face_or_wire: Any, spine_wire: Any, *, make_solid: bool = True) -> Any:
    """Sweep a planar profile wire/face along an OCC spine wire."""
    _require_occ()
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell

    pipe = BRepOffsetAPI_MakePipeShell(spine_wire)
    pipe.SetMode(False)
    pipe.Add(profile_face_or_wire)
    pipe.Build()
    if not pipe.IsDone():
        raise RuntimeError("OCC pipe sweep failed")
    if make_solid:
        pipe.MakeSolid()
    return pipe.Shape()


def occ_tessellate_shape(
    shape: Any,
    *,
    linear_deflection: float = 0.2,
    angular_deflection: float = 0.5,
) -> TessellationResult:
    """Tessellate an OCC shape into flat float32 vertices and uint32 triangle indices."""
    if linear_deflection <= 0.0 or angular_deflection <= 0.0:
        raise ValueError("Deflection parameters must be positive")
    _require_occ()
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.TopoDS import topods

    BRepMesh_IncrementalMesh(shape, float(linear_deflection), False, float(angular_deflection), True)

    verts_chunks = []
    idx_chunks = []
    v_offset = 0
    faces_meshed = 0

    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation(face, loc)
        if tri is not None:
            trsf = loc.Transformation()
            n_nodes = tri.NbNodes()
            n_tris = tri.NbTriangles()
            f_verts = np.empty((n_nodes, 3), dtype=np.float32)
            for i in range(1, n_nodes + 1):
                p = tri.Node(i).Transformed(trsf)
                f_verts[i - 1, 0] = p.X()
                f_verts[i - 1, 1] = p.Y()
                f_verts[i - 1, 2] = p.Z()

            rev = face.Orientation() == TopAbs_REVERSED
            f_idx = np.empty((n_tris, 3), dtype=np.uint32)
            for t in range(1, n_tris + 1):
                a, b, c = tri.Triangle(t).Get()
                if rev:
                    f_idx[t - 1] = (v_offset + a - 1, v_offset + c - 1, v_offset + b - 1)
                else:
                    f_idx[t - 1] = (v_offset + a - 1, v_offset + b - 1, v_offset + c - 1)
            verts_chunks.append(f_verts)
            idx_chunks.append(f_idx)
            v_offset += n_nodes
            faces_meshed += 1
        exp.Next()

    if verts_chunks:
        verts = np.concatenate(verts_chunks, axis=0)
        indices = np.concatenate(idx_chunks, axis=0)
    else:
        verts = np.zeros((0, 3), dtype=np.float32)
        indices = np.zeros((0, 3), dtype=np.uint32)

    return TessellationResult(verts, indices, faces_meshed, float(linear_deflection), float(angular_deflection))
