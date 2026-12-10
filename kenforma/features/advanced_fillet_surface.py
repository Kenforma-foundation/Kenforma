"""Advanced Variable Setback Fillet, Offset-Face Chamfer, Surface Untrim & Developable Flatten.

Implements SolidWorks/NX advanced fillet & surface parity on OCC B-Rep:
  - Multi-station variable-radius fillet with vertex setback control
  - Asymmetric two-distance offset-face chamfer
  - Surface untrim (recovering natural UV domain from trimmed face)
  - Developable surface flattening (cylindrical / conical isometric 2D flat pattern)
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence


@dataclass(frozen=True)
class VariableFilletStation:
    """Normalized parameter u in [0, 1] and fillet radius (mm) along an edge."""

    u: float
    radius_mm: float

    def __post_init__(self) -> None:
        if not (0.0 <= self.u <= 1.0):
            raise ValueError('Station u must be in [0.0, 1.0].')
        if self.radius_mm <= 0.0:
            raise ValueError('Station radius_mm must be > 0.')


@dataclass(frozen=True)
class AdvancedFilletResult:
    """Result of variable setback fillet or offset-face chamfer."""

    kind: str
    shape: Any
    is_valid: bool
    volume_before_mm3: float
    volume_after_mm3: float
    surface_area_mm2: float
    stations_applied: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'kind': self.kind,
            'is_valid': self.is_valid,
            'volume_before_mm3': self.volume_before_mm3,
            'volume_after_mm3': self.volume_after_mm3,
            'surface_area_mm2': self.surface_area_mm2,
            'stations_applied': self.stations_applied,
        }


@dataclass(frozen=True)
class SurfaceUntrimResult:
    """Result of untrimming a trimmed OCC face back to its natural UV bounds."""

    shape: Any
    is_valid: bool
    trimmed_area_mm2: float
    untrimmed_area_mm2: float
    area_recovery_ratio: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'is_valid': self.is_valid,
            'trimmed_area_mm2': self.trimmed_area_mm2,
            'untrimmed_area_mm2': self.untrimmed_area_mm2,
            'area_recovery_ratio': self.area_recovery_ratio,
        }


@dataclass(frozen=True)
class DevelopableFlattenResult:
    """Isometric 2D flat-pattern projection of a developable surface."""

    surface_kind: str
    is_developable: bool
    surface_area_3d_mm2: float
    flat_area_2d_mm2: float
    area_error_pct: float
    flat_polygon_mm: tuple[tuple[float, float], ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['flat_polygon_mm'] = [list(pt) for pt in self.flat_polygon_mm]
        return data


def _measure_solid(shape: Any) -> tuple[bool, float, float]:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    return valid, float(vp.Mass()), float(sp.Mass())


def _measure_area(shape: Any) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    return float(sp.Mass())


def build_variable_setback_fillet(
    shape: Any,
    edge: Any,
    stations: Sequence[VariableFilletStation],
) -> AdvancedFilletResult:
    """Apply a multi-station variable-radius fillet along an OCC edge."""
    if len(stations) < 2:
        raise ValueError('Variable fillet requires at least 2 stations.')
    ordered = sorted(stations, key=_station_u)
    if ordered[0].u > 1e-6 or ordered[-1].u < 1.0 - 1e-6:
        raise ValueError('Stations must span u=0.0 to u=1.0.')

    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.gp import gp_Pnt2d
    from OCC.Core.TColgp import TColgp_Array1OfPnt2d

    _, vol_before, _ = _measure_solid(shape)
    mk = BRepFilletAPI_MakeFillet(shape)
    arr = TColgp_Array1OfPnt2d(1, len(ordered))
    for idx, st in enumerate(ordered, start=1):
        arr.SetValue(idx, gp_Pnt2d(st.u, st.radius_mm))
    mk.Add(arr, edge)
    mk.Build()
    if not mk.IsDone():
        raise RuntimeError('Variable fillet failed to build in OCC.')

    out = mk.Shape()
    valid, vol_after, area = _measure_solid(out)
    return AdvancedFilletResult(
        kind='variable_setback_fillet',
        shape=out,
        is_valid=valid,
        volume_before_mm3=vol_before,
        volume_after_mm3=vol_after,
        surface_area_mm2=area,
        stations_applied=len(ordered),
    )


def _station_u(st: VariableFilletStation) -> float:
    return st.u


def build_offset_face_chamfer(
    shape: Any,
    edge: Any,
    face: Any,
    dist1_mm: float,
    dist2_mm: float,
) -> AdvancedFilletResult:
    """Apply an asymmetric two-distance offset-face chamfer along an edge/face pair."""
    if dist1_mm <= 0.0 or dist2_mm <= 0.0:
        raise ValueError('Chamfer distances must be > 0.')

    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeChamfer

    _, vol_before, _ = _measure_solid(shape)
    mk = BRepFilletAPI_MakeChamfer(shape)
    mk.Add(dist1_mm, dist2_mm, edge, face)
    mk.Build()
    if not mk.IsDone():
        raise RuntimeError('Offset-face chamfer failed to build in OCC.')

    out = mk.Shape()
    valid, vol_after, area = _measure_solid(out)
    return AdvancedFilletResult(
        kind='offset_face_chamfer',
        shape=out,
        is_valid=valid,
        volume_before_mm3=vol_before,
        volume_after_mm3=vol_after,
        surface_area_mm2=area,
        stations_applied=2,
    )


def untrim_face(face: Any) -> SurfaceUntrimResult:
    """Untrim a trimmed OCC face back to its natural outer UV rectangular domain."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepTools import breptools

    trimmed_area = _measure_area(face)
    umin, umax, vmin, vmax = breptools.UVBounds(face)
    surf = BRep_Tool.Surface(face)
    untrimmed = BRepBuilderAPI_MakeFace(surf, umin, umax, vmin, vmax, 1e-6).Face()
    valid = bool(BRepCheck_Analyzer(untrimmed).IsValid())
    untrimmed_area = _measure_area(untrimmed)
    ratio = untrimmed_area / trimmed_area if trimmed_area > 0.0 else 0.0
    return SurfaceUntrimResult(
        shape=untrimmed,
        is_valid=valid,
        trimmed_area_mm2=trimmed_area,
        untrimmed_area_mm2=untrimmed_area,
        area_recovery_ratio=ratio,
    )


def _polygon_area_2d(pts: Sequence[tuple[float, float]]) -> float:
    n = len(pts)
    acc = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        acc += x0 * y1 - x1 * y0
    return 0.5 * abs(acc)


def flatten_developable_surface(
    face: Any,
    *,
    n_arc_segments: int = 36,
) -> DevelopableFlattenResult:
    """Isometrically flatten a developable (planar, cylindrical, or conical) OCC face."""
    if n_arc_segments < 4:
        raise ValueError('n_arc_segments must be >= 4.')

    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane

    area_3d = _measure_area(face)
    adaptor = BRepAdaptor_Surface(face)
    stype = adaptor.GetType()
    umin, umax, vmin, vmax = breptools.UVBounds(face)

    if stype == GeomAbs_Plane:
        du = abs(umax - umin)
        dv = abs(vmax - vmin)
        poly = ((0.0, 0.0), (du, 0.0), (du, dv), (0.0, dv))
        kind = 'plane'
    elif stype == GeomAbs_Cylinder:
        r = float(adaptor.Cylinder().Radius())
        arc_len = r * abs(umax - umin)
        height = abs(vmax - vmin)
        poly = ((0.0, 0.0), (arc_len, 0.0), (arc_len, height), (0.0, height))
        kind = 'cylinder'
    elif stype == GeomAbs_Cone:
        cone = adaptor.Cone()
        semi = abs(float(cone.SemiAngle()))
        r0 = float(cone.RefRadius())
        s0 = r0 / math.sin(semi) + vmin
        s1 = r0 / math.sin(semi) + vmax
        phi_span = abs(umax - umin) * math.sin(semi)
        outer_arc = [
            (s1 * math.cos(phi_span * i / n_arc_segments), s1 * math.sin(phi_span * i / n_arc_segments))
            for i in range(n_arc_segments + 1)
        ]
        inner_arc = [
            (s0 * math.cos(phi_span * i / n_arc_segments), s0 * math.sin(phi_span * i / n_arc_segments))
            for i in range(n_arc_segments, -1, -1)
        ]
        poly = tuple(outer_arc + inner_arc)
        kind = 'cone'
    else:
        return DevelopableFlattenResult(
            surface_kind='non_developable',
            is_developable=False,
            surface_area_3d_mm2=area_3d,
            flat_area_2d_mm2=0.0,
            area_error_pct=100.0,
            flat_polygon_mm=(),
        )

    area_2d = _polygon_area_2d(poly)
    err_pct = abs(area_2d - area_3d) / max(area_3d, 1e-12) * 100.0
    return DevelopableFlattenResult(
        surface_kind=kind,
        is_developable=True,
        surface_area_3d_mm2=area_3d,
        flat_area_2d_mm2=area_2d,
        area_error_pct=err_pct,
        flat_polygon_mm=poly,
    )


def export_advanced_fillet_step(result: AdvancedFilletResult, out_path: str | Path) -> Path:
    """Export filleted or chamfered OCC solid to STEP."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(result.shape, STEPControl_AsIs)
    status = writer.Write(str(path))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'STEP export failed with status {status}.')
    return path
