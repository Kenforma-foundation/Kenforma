"""IGES trimmed-surface stitching, tolerance healing, solidification & semantic naming.

Pure-Python IGES ASCII section inspection and semantic face naming run without
OpenCASCADE. Live OCC IGES export/import/sewing/ShapeFix/solidification helpers
lazy-import ``pythonocc-core`` only when executed on real ``TopoDS_Shape`` / ``.igs`` files.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

Point3D = tuple[float, float, float]


@dataclass(frozen=True)
class IgesHealOptions:
    """Parameters controlling IGES sewing, tolerance healing, and solidification."""

    sew_tol_mm: float = 1e-2
    max_tol_mm: float = 1e-1
    solidify: bool = True
    semantic_prefix: str = "Imported"


@dataclass(frozen=True)
class IgesEntitySummary:
    """Lightweight pure-Python summary of IGES ASCII file sections & entities."""

    start_lines: int
    global_lines: int
    directory_entries: int
    parameter_lines: int
    trimmed_surface_count: int  # IGES type 144
    bspline_surface_count: int  # IGES type 128
    curve_entity_count: int  # IGES types 100, 110, 126


@dataclass(frozen=True)
class IgesHealResult:
    """Outcome of importing, stitching, healing, and naming an IGES file."""

    success: bool
    is_valid_brep: bool
    is_solid: bool
    n_faces_raw: int
    n_faces_healed: int
    n_free_edges: int
    volume_mm3: float
    semantic_face_names: dict[int, str]
    shape: Any = None
    warnings: tuple[str, ...] = ()


def inspect_iges_text(text: str) -> IgesEntitySummary:
    """Parse IGES 80-column section markers (S/G/D/P/T) and key entity types."""
    start_lines = 0
    global_lines = 0
    dir_lines = 0
    param_lines = 0
    trimmed_144 = 0
    bspline_128 = 0
    curves = 0

    for line in text.splitlines():
        if len(line) < 73:
            continue
        sec = line[72]
        if sec == "S":
            start_lines += 1
        elif sec == "G":
            global_lines += 1
        elif sec == "D":
            dir_lines += 1
            # Directory entries are 2 lines per entity; count on odd line (1, 3, 5...)
            if dir_lines % 2 == 1:
                etype = line[0:8].strip()
                if etype == "144":
                    trimmed_144 += 1
                elif etype == "128":
                    bspline_128 += 1
                elif etype in ("100", "110", "126"):
                    curves += 1
        elif sec == "P":
            param_lines += 1

    return IgesEntitySummary(
        start_lines=start_lines,
        global_lines=global_lines,
        directory_entries=dir_lines // 2,
        parameter_lines=param_lines,
        trimmed_surface_count=trimmed_144,
        bspline_surface_count=bspline_128,
        curve_entity_count=curves,
    )


def classify_semantic_face_name(
    prefix: str,
    surface_kind: str,
    normal: Point3D | None,
    index: int,
    *,
    used_names: set[str] | None = None,
) -> str:
    """Assign a deterministic semantic name to an imported B-Rep face."""
    base = f"{prefix}.face_{index}"
    if surface_kind == "plane" and normal is not None:
        nx, ny, nz = normal
        if nz > 0.95:
            base = f"{prefix}.top"
        elif nz < -0.95:
            base = f"{prefix}.bottom"
        elif nx > 0.95:
            base = f"{prefix}.right"
        elif nx < -0.95:
            base = f"{prefix}.left"
        elif ny > 0.95:
            base = f"{prefix}.back"
        elif ny < -0.95:
            base = f"{prefix}.front"
        else:
            base = f"{prefix}.planar_{index}"
    elif surface_kind == "cylinder":
        base = f"{prefix}.cyl_{index}"
    elif surface_kind == "cone":
        base = f"{prefix}.cone_{index}"
    elif surface_kind == "sphere":
        base = f"{prefix}.sphere_{index}"
    elif surface_kind == "bspline":
        base = f"{prefix}.freeform_{index}"

    if used_names is not None:
        candidate = base
        suffix = 1
        while candidate in used_names:
            candidate = f"{base}_{suffix}"
            suffix += 1
        used_names.add(candidate)
        return candidate
    return base


def write_occ_shape_to_iges(shape: Any, out_path: str | Path) -> Path:
    """Write a live OCC TopoDS_Shape to an IGES file for round-trip exchange."""
    from OCC.Core.IGESControl import IGESControl_Controller, IGESControl_Writer

    IGESControl_Controller.Init()
    writer = IGESControl_Writer("MM", 0)
    writer.AddShape(shape)
    writer.ComputeModel()
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not writer.Write(str(path)):
        raise RuntimeError(f"IGESControl_Writer failed for {path}")
    return path


def _count_subshapes(shape: Any, shape_type: Any) -> int:
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    smap = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, shape_type, smap)
    return int(smap.Extent())


def _build_semantic_face_map(shape: Any, prefix: str) -> dict[int, str]:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import (
        GeomAbs_BSplineSurface,
        GeomAbs_Cone,
        GeomAbs_Cylinder,
        GeomAbs_Plane,
        GeomAbs_Sphere,
    )
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape
    from OCC.Core.TopoDS import topods

    face_map = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, TopAbs_FACE, face_map)
    used: set[str] = set()
    names: dict[int, str] = {}

    for i in range(1, face_map.Extent() + 1):
        face = topods.Face(face_map.FindKey(i))
        surf = BRepAdaptor_Surface(face, True)
        stype = surf.GetType()
        normal: Point3D | None = None
        if stype == GeomAbs_Plane:
            kind = "plane"
            d = surf.Plane().Axis().Direction()
            sign = -1.0 if face.Orientation() == TopAbs_REVERSED else 1.0
            normal = (sign * float(d.X()), sign * float(d.Y()), sign * float(d.Z()))
        elif stype == GeomAbs_Cylinder:
            kind = "cylinder"
        elif stype == GeomAbs_Cone:
            kind = "cone"
        elif stype == GeomAbs_Sphere:
            kind = "sphere"
        elif stype == GeomAbs_BSplineSurface:
            kind = "bspline"
        else:
            kind = "other"

        names[i] = classify_semantic_face_name(
            prefix, kind, normal, i, used_names=used
        )
    return names


def import_and_heal_iges(
    iges_path: str | Path,
    options: IgesHealOptions | None = None,
) -> IgesHealResult:
    """Import an IGES file, stitch trimmed surfaces, heal tolerances & solidify."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.IGESControl import IGESControl_Reader
    from OCC.Core.ShapeFix import ShapeFix_Shape
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    opts = options or IgesHealOptions()
    path = Path(iges_path)
    if not path.is_file():
        raise FileNotFoundError(f"IGES file not found: {path}")

    reader = IGESControl_Reader()
    status = reader.ReadFile(str(path))
    if status != IFSelect_RetDone:
        return IgesHealResult(
            success=False,
            is_valid_brep=False,
            is_solid=False,
            n_faces_raw=0,
            n_faces_healed=0,
            n_free_edges=0,
            volume_mm3=0.0,
            semantic_face_names={},
            warnings=(f"IGESControl_Reader returned status {status}",),
        )

    reader.TransferRoots()
    raw_shape = reader.OneShape()
    n_faces_raw = _count_subshapes(raw_shape, TopAbs_FACE)

    # 1. Stitch trimmed surfaces into closed shells
    sewer = BRepBuilderAPI_Sewing(opts.sew_tol_mm)
    sewer.SetMaxTolerance(opts.max_tol_mm)
    sewer.Add(raw_shape)
    sewer.Perform()
    sewed = sewer.SewedShape()
    n_free_edges = int(sewer.NbFreeEdges())

    # 2. Heal tolerances & orientations via ShapeFix_Shape
    fixer = ShapeFix_Shape(sewed)
    fixer.SetPrecision(opts.sew_tol_mm)
    fixer.SetMaxTolerance(opts.max_tol_mm)
    fixer.Perform()
    healed = fixer.Shape()

    # 3. Solidify closed shells when requested
    warnings: list[str] = []
    final_shape = healed
    is_solid = _count_subshapes(healed, TopAbs_SOLID) > 0
    if opts.solidify and not is_solid:
        exp = TopExp_Explorer(healed, TopAbs_SHELL)
        if exp.More():
            solid_maker = BRepBuilderAPI_MakeSolid()
            while exp.More():
                solid_maker.Add(topods.Shell(exp.Current()))
                exp.Next()
            solid_maker.Build()
            if solid_maker.IsDone():
                cand = solid_maker.Solid()
                solid_fix = ShapeFix_Shape(cand)
                solid_fix.Perform()
                final_shape = solid_fix.Shape()
                is_solid = True
            else:
                warnings.append("Shell could not be solidified; keeping sewed shell.")

    n_faces_healed = _count_subshapes(final_shape, TopAbs_FACE)
    is_valid = bool(BRepCheck_Analyzer(final_shape).IsValid())
    vol_mm3 = 0.0
    if is_solid:
        props = GProp_GProps()
        brepgprop.VolumeProperties(final_shape, props)
        vol_mm3 = abs(float(props.Mass()))

    face_names = _build_semantic_face_map(final_shape, opts.semantic_prefix)
    return IgesHealResult(
        success=n_faces_healed > 0,
        is_valid_brep=is_valid,
        is_solid=is_solid,
        n_faces_raw=n_faces_raw,
        n_faces_healed=n_faces_healed,
        n_free_edges=n_free_edges,
        volume_mm3=vol_mm3,
        semantic_face_names=face_names,
        shape=final_shape,
        warnings=tuple(warnings),
    )


__all__ = [
    "IgesEntitySummary",
    "IgesHealOptions",
    "IgesHealResult",
    "classify_semantic_face_name",
    "import_and_heal_iges",
    "inspect_iges_text",
    "write_occ_shape_to_iges",
]
