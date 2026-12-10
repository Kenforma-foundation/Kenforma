"""Modular OCC dress-up evaluators: fillet, variable fillet, chamfer, shell, draft & thicken."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence


@dataclass(frozen=True)
class DressupResult:
    """Result of an OCC dress-up operation with per-edge recovery telemetry."""

    op_kind: str
    shape: Any
    is_valid: bool
    volume_mm3: float
    applied_count: int
    skipped_count: int
    recovered: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "op_kind": self.op_kind,
            "is_valid": bool(self.is_valid),
            "volume_mm3": float(self.volume_mm3),
            "applied_count": int(self.applied_count),
            "skipped_count": int(self.skipped_count),
            "recovered": bool(self.recovered),
        }


def _collect_edges(shape: Any) -> list[Any]:
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    edges: list[Any] = []
    seen: set[int] = set()
    exp = TopExp_Explorer(shape, TopAbs_EDGE)
    while exp.More():
        e = topods.Edge(exp.Current())
        key = hash(e)
        if key not in seen:
            seen.add(key)
            edges.append(e)
        exp.Next()
    return edges


def _collect_faces(shape: Any) -> list[Any]:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    faces: list[Any] = []
    seen: set[int] = set()
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        f = topods.Face(exp.Current())
        key = hash(f)
        if key not in seen:
            seen.add(key)
            faces.append(f)
        exp.Next()
    return faces


def _volume_and_valid(shape: Any) -> tuple[float, bool]:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    return float(vp.Mass()), valid


def eval_fillet_edges(
    shape: Any,
    radius_mm: float,
    *,
    edge_indices: Sequence[int] | None = None,
    recover_per_edge: bool = True,
) -> DressupResult:
    """Apply constant-radius OCC fillet with optional per-edge recovery fallback."""
    if radius_mm <= 0.0:
        raise ValueError("radius_mm must be > 0")

    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet

    all_edges = _collect_edges(shape)
    idxs = list(range(len(all_edges))) if edge_indices is None else list(edge_indices)
    if not idxs:
        raise ValueError("No edges selected for fillet")

    # Attempt batch fillet first
    mk = BRepFilletAPI_MakeFillet(shape)
    for idx in idxs:
        mk.Add(float(radius_mm), all_edges[idx])
    try:
        mk.Build()
        if mk.IsDone():
            res_shape = mk.Shape()
            vol, valid = _volume_and_valid(res_shape)
            if valid:
                return DressupResult("fillet", res_shape, True, vol, len(idxs), 0, False)
    except Exception:
        if not recover_per_edge:
            raise

    if not recover_per_edge:
        raise RuntimeError("Batch fillet failed and recover_per_edge is False")

    # Per-edge recovery: apply edges sequentially, skipping any that fail
    cur = shape
    applied = 0
    skipped = 0
    for idx in idxs:
        cur_edges = _collect_edges(cur)
        if idx >= len(cur_edges):
            skipped += 1
            continue
        step = BRepFilletAPI_MakeFillet(cur)
        step.Add(float(radius_mm), cur_edges[idx])
        try:
            step.Build()
            if step.IsDone():
                cand = step.Shape()
                _, ok = _volume_and_valid(cand)
                if ok:
                    cur = cand
                    applied += 1
                    continue
        except Exception:
            pass
        skipped += 1

    vol, valid = _volume_and_valid(cur)
    return DressupResult("fillet", cur, valid, vol, applied, skipped, True)


def eval_variable_fillet_edge(
    shape: Any,
    edge_index: int,
    r_start_mm: float,
    r_end_mm: float,
) -> DressupResult:
    """Apply a linear 2-station variable-radius fillet to a single edge."""
    if r_start_mm <= 0.0 or r_end_mm <= 0.0:
        raise ValueError("r_start_mm and r_end_mm must be > 0")

    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet

    edges = _collect_edges(shape)
    if not (0 <= edge_index < len(edges)):
        raise IndexError(f"edge_index {edge_index} out of range (0..{len(edges) - 1})")
    mk = BRepFilletAPI_MakeFillet(shape)
    mk.Add(float(r_start_mm), float(r_end_mm), edges[edge_index])
    mk.Build()
    if not mk.IsDone():
        raise RuntimeError("Variable fillet failed to build")
    res_shape = mk.Shape()
    vol, valid = _volume_and_valid(res_shape)
    return DressupResult("variable_fillet", res_shape, valid, vol, 1, 0, False)


def eval_chamfer_edges(
    shape: Any,
    distance_mm: float,
    *,
    edge_indices: Sequence[int] | None = None,
    recover_per_edge: bool = True,
) -> DressupResult:
    """Apply symmetric OCC chamfer with optional per-edge recovery."""
    if distance_mm <= 0.0:
        raise ValueError("distance_mm must be > 0")

    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeChamfer

    all_edges = _collect_edges(shape)
    idxs = list(range(len(all_edges))) if edge_indices is None else list(edge_indices)
    if not idxs:
        raise ValueError("No edges selected for chamfer")

    mk = BRepFilletAPI_MakeChamfer(shape)
    for idx in idxs:
        mk.Add(float(distance_mm), all_edges[idx])
    try:
        mk.Build()
        if mk.IsDone():
            res_shape = mk.Shape()
            vol, valid = _volume_and_valid(res_shape)
            if valid:
                return DressupResult("chamfer", res_shape, True, vol, len(idxs), 0, False)
    except Exception:
        if not recover_per_edge:
            raise

    if not recover_per_edge:
        raise RuntimeError("Batch chamfer failed and recover_per_edge is False")

    cur = shape
    applied = 0
    skipped = 0
    for idx in idxs:
        cur_edges = _collect_edges(cur)
        if idx >= len(cur_edges):
            skipped += 1
            continue
        step = BRepFilletAPI_MakeChamfer(cur)
        step.Add(float(distance_mm), cur_edges[idx])
        try:
            step.Build()
            if step.IsDone():
                cand = step.Shape()
                _, ok = _volume_and_valid(cand)
                if ok:
                    cur = cand
                    applied += 1
                    continue
        except Exception:
            pass
        skipped += 1

    vol, valid = _volume_and_valid(cur)
    return DressupResult("chamfer", cur, valid, vol, applied, skipped, True)


def eval_shell_solid(
    shape: Any,
    wall_thickness_mm: float,
    removed_face_indices: Sequence[int],
) -> DressupResult:
    """Hollow a solid by removing specified faces and offsetting inward by wall_thickness_mm."""
    if wall_thickness_mm <= 0.0:
        raise ValueError("wall_thickness_mm must be > 0")
    if not removed_face_indices:
        raise ValueError("removed_face_indices must be non-empty")

    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakeThickSolid
    from OCC.Core.TopTools import TopTools_ListOfShape

    faces = _collect_faces(shape)
    to_remove = TopTools_ListOfShape()
    for idx in removed_face_indices:
        to_remove.Append(faces[idx])

    mk = BRepOffsetAPI_MakeThickSolid()
    mk.MakeThickSolidByJoin(shape, to_remove, -float(wall_thickness_mm), 1e-3)
    mk.Build()
    if not mk.IsDone():
        raise RuntimeError("Shell MakeThickSolidByJoin failed")
    res_shape = mk.Shape()
    vol, valid = _volume_and_valid(res_shape)
    return DressupResult("shell", res_shape, valid, vol, len(removed_face_indices), 0, False)


def eval_draft_faces(
    shape: Any,
    angle_deg: float,
    *,
    pull_dir: tuple[float, float, float] = (0.0, 0.0, 1.0),
    neutral_z_mm: float = 0.0,
    face_indices: Sequence[int] = (),
) -> DressupResult:
    """Apply a mold draft angle to selected faces relative to a horizontal neutral plane."""
    if not (0.0 < abs(angle_deg) < 45.0):
        raise ValueError("angle_deg magnitude must be in (0, 45)")
    if not face_indices:
        raise ValueError("face_indices must be non-empty")

    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    faces = _collect_faces(shape)
    d_vec = gp_Dir(float(pull_dir[0]), float(pull_dir[1]), float(pull_dir[2]))
    neutral_pln = gp_Pln(gp_Pnt(0.0, 0.0, float(neutral_z_mm)), d_vec)
    draft = BRepOffsetAPI_DraftAngle(shape)
    for idx in face_indices:
        draft.Add(faces[idx], d_vec, math.radians(angle_deg), neutral_pln)
    draft.Build()
    if not draft.IsDone():
        raise RuntimeError("BRepOffsetAPI_DraftAngle failed")
    res_shape = draft.Shape()
    vol, valid = _volume_and_valid(res_shape)
    return DressupResult("draft", res_shape, valid, vol, len(face_indices), 0, False)


def eval_thicken_face(face: Any, thickness_mm: float) -> DressupResult:
    """Thicken a planar face along +Z into a solid slab."""
    if thickness_mm <= 0.0:
        raise ValueError("thickness_mm must be > 0")

    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    solid = BRepPrimAPI_MakePrism(face, gp_Vec(0.0, 0.0, float(thickness_mm))).Shape()
    vol, valid = _volume_and_valid(solid)
    return DressupResult("thicken", solid, valid, vol, 1, 0, False)
