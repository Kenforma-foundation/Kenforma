"""Automated STEP/IGES import healing pipeline: ShapeFix, sewing & semantic face naming."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class StepHealConfig:
    """Configuration for automated STEP/IGES import healing and semantic face naming."""

    tolerance_mm: float = 1e-3
    max_tolerance_mm: float = 0.05
    sewing_tolerance_mm: float = 1e-2
    unify_same_domain: bool = False
    auto_name_faces: bool = True

    def validate(self) -> None:
        if self.tolerance_mm <= 0.0 or self.max_tolerance_mm < self.tolerance_mm:
            raise ValueError("Invalid tolerance_mm / max_tolerance_mm")
        if self.sewing_tolerance_mm <= 0.0:
            raise ValueError("sewing_tolerance_mm must be > 0")


@dataclass(frozen=True)
class SemanticFaceLabel:
    """Deterministic semantic face label assigned to a healed imported B-Rep face."""

    face_index: int
    semantic_name: str
    surface_type: str
    area_mm2: float
    centroid_mm: tuple[float, float, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            "face_index": int(self.face_index),
            "semantic_name": self.semantic_name,
            "surface_type": self.surface_type,
            "area_mm2": float(self.area_mm2),
            "centroid_mm": [float(v) for v in self.centroid_mm],
        }


@dataclass(frozen=True)
class StepHealResult:
    """Result of healing an imported STEP/IGES shape with semantic face map."""

    shape: Any
    source_format: str
    valid_before: bool
    valid_after: bool
    n_solids: int
    n_faces_before: int
    n_faces_after: int
    volume_mm3: float
    semantic_faces: tuple[SemanticFaceLabel, ...]
    actions_taken: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_format": self.source_format,
            "valid_before": bool(self.valid_before),
            "valid_after": bool(self.valid_after),
            "n_solids": int(self.n_solids),
            "n_faces_before": int(self.n_faces_before),
            "n_faces_after": int(self.n_faces_after),
            "volume_mm3": float(self.volume_mm3),
            "semantic_face_count": len(self.semantic_faces),
            "semantic_faces": [f.to_dict() for f in self.semantic_faces],
            "actions_taken": list(self.actions_taken),
        }


def _count_subshapes(shape: Any, shape_type: Any) -> int:
    from OCC.Core.TopExp import TopExp_Explorer

    count = 0
    exp = TopExp_Explorer(shape, shape_type)
    while exp.More():
        count += 1
        exp.Next()
    return count


def _label_faces_semantically(shape: Any, prefix: str = "Imported") -> tuple[SemanticFaceLabel, ...]:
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
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    raw: list[tuple[str, float, tuple[float, float, float]]] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        area = float(props.Mass())
        cog = props.CentreOfMass()
        stype = BRepAdaptor_Surface(face, True).GetType()
        if stype == GeomAbs_Plane:
            sname = "plane"
        elif stype == GeomAbs_Cylinder:
            sname = "cyl"
        elif stype == GeomAbs_Cone:
            sname = "cone"
        elif stype == GeomAbs_Sphere:
            sname = "sphere"
        elif stype == GeomAbs_Torus:
            sname = "torus"
        else:
            sname = "freeform"
        raw.append((sname, area, (float(cog.X()), float(cog.Y()), float(cog.Z()))))
        exp.Next()

    # Sort deterministically by (surface_type, centroid, -area)
    raw.sort(key=_face_sort_key)
    type_counters: dict[str, int] = {}
    labels: list[SemanticFaceLabel] = []
    for idx, (sname, area, cog) in enumerate(raw):
        c = type_counters.get(sname, 0)
        type_counters[sname] = c + 1
        labels.append(
            SemanticFaceLabel(
                face_index=idx,
                semantic_name=f"{prefix}.{sname}_{c}",
                surface_type=sname,
                area_mm2=area,
                centroid_mm=cog,
            )
        )
    return tuple(labels)


def _face_sort_key(item: tuple[str, float, tuple[float, float, float]]) -> tuple[str, float, float, float, float]:
    sname, area, (cx, cy, cz) = item
    return (sname, round(cz, 3), round(cy, 3), round(cx, 3), -round(area, 3))


def heal_imported_shape(
    shape: Any,
    *,
    config: StepHealConfig | None = None,
    source_format: str = "STEP",
    face_prefix: str = "Imported",
) -> StepHealResult:
    """Run ShapeFix_Shape, sewing, optional UnifySameDomain & semantic face naming."""
    cfg = config or StepHealConfig()
    cfg.validate()

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Sewing
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeFix import ShapeFix_Shape
    from OCC.Core.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SOLID

    valid_before = bool(BRepCheck_Analyzer(shape).IsValid())
    n_faces_before = _count_subshapes(shape, TopAbs_FACE)
    actions: list[str] = []

    # 1. ShapeFix_Shape
    fixer = ShapeFix_Shape(shape)
    fixer.SetPrecision(cfg.tolerance_mm)
    fixer.SetMaxTolerance(cfg.max_tolerance_mm)
    fixer.Perform()
    cur = fixer.Shape()
    actions.append("ShapeFix_Shape")

    # 2. If no solid yet (e.g. loose faces), attempt sewing
    n_solids = _count_subshapes(cur, TopAbs_SOLID)
    if n_solids == 0:
        sewer = BRepBuilderAPI_Sewing(cfg.sewing_tolerance_mm)
        sewer.Add(cur)
        sewer.Perform()
        cur = sewer.SewedShape()
        actions.append("BRepBuilderAPI_Sewing")
        n_solids = _count_subshapes(cur, TopAbs_SOLID)

    # 3. Optional UnifySameDomain
    if cfg.unify_same_domain:
        unifier = ShapeUpgrade_UnifySameDomain(cur, True, True, False)
        unifier.Build()
        cur = unifier.Shape()
        actions.append("ShapeUpgrade_UnifySameDomain")

    valid_after = bool(BRepCheck_Analyzer(cur).IsValid())
    n_faces_after = _count_subshapes(cur, TopAbs_FACE)
    n_solids = _count_subshapes(cur, TopAbs_SOLID)

    vp = GProp_GProps()
    brepgprop.VolumeProperties(cur, vp)
    vol_mm3 = float(vp.Mass())

    sem_faces = _label_faces_semantically(cur, prefix=face_prefix) if cfg.auto_name_faces else ()
    if cfg.auto_name_faces:
        actions.append("SemanticFaceNaming")

    return StepHealResult(
        shape=cur,
        source_format=source_format,
        valid_before=valid_before,
        valid_after=valid_after,
        n_solids=n_solids,
        n_faces_before=n_faces_before,
        n_faces_after=n_faces_after,
        volume_mm3=vol_mm3,
        semantic_faces=sem_faces,
        actions_taken=tuple(actions),
    )


def import_and_heal_step(
    step_path: str | Path,
    *,
    config: StepHealConfig | None = None,
    face_prefix: str = "Imported",
) -> StepHealResult:
    """Read a STEP file via OCC STEPControl_Reader and run the full healing pipeline."""
    path = Path(step_path)
    if not path.exists():
        raise FileNotFoundError(f"STEP file not found: {path}")

    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_Reader

    reader = STEPControl_Reader()
    status = reader.ReadFile(str(path))
    if status != IFSelect_RetDone:
        raise RuntimeError(f"Failed to read STEP file {path} (status={status})")
    reader.TransferRoots()
    shape = reader.OneShape()
    return heal_imported_shape(shape, config=config, source_format="STEP", face_prefix=face_prefix)
