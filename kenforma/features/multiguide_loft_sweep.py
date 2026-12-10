"""Multi-Guide Loft & Twisted Sweep with Thin-Wall Shelling (OCC B-Rep Parity).

Supports:
  - 2+ guide-curve lofting across multi-station cross-sections
  - Sweeps with linear or sinusoidal twist laws along a 3D spine
  - Deterministic thin-wall hollow shelling (inner offset loft subtraction)
  - OCC ``BRepCheck_Analyzer`` validation & STEP AP214/AP242 export
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

VALID_TWIST_LAWS = ('linear', 'sinusoidal', 'cubic_ease')


@dataclass(frozen=True)
class GuideCurvePoint:
    """Point along a 3D guide curve controlling loft/sweep section envelope."""

    u: float
    x_mm: float
    y_mm: float
    z_mm: float


@dataclass(frozen=True)
class MultiGuideLoftSpec:
    """Specification for a 2+ guide-curve loft with optional twist & thin wall."""

    guide_curves: tuple[tuple[GuideCurvePoint, ...], ...]
    n_stations: int = 12
    twist_deg: float = 0.0
    twist_law: str = 'linear'
    wall_thickness_mm: float = 0.0
    ruled: bool = False

    def __post_init__(self) -> None:
        if len(self.guide_curves) < 2:
            raise ValueError('MultiGuideLoftSpec requires at least 2 guide curves.')
        if any(len(g) < 2 for g in self.guide_curves):
            raise ValueError('Each guide curve must have at least 2 control points.')
        if self.n_stations < 3:
            raise ValueError('n_stations must be >= 3.')
        if self.twist_law not in VALID_TWIST_LAWS:
            raise ValueError(f'twist_law must be one of {VALID_TWIST_LAWS}, got {self.twist_law!r}.')
        if self.wall_thickness_mm < 0.0:
            raise ValueError('wall_thickness_mm must be >= 0.')


@dataclass(frozen=True)
class TwistedSweepSpec:
    """Specification for a twisted multi-guide duct/blade sweep."""

    length_mm: float = 80.0
    start_rx_mm: float = 16.0
    start_ry_mm: float = 10.0
    end_rx_mm: float = 10.0
    end_ry_mm: float = 7.0
    mid_bulge_factor: float = 1.15
    spine_bend_x_mm: float = 12.0
    total_twist_deg: float = 45.0
    twist_law: str = 'linear'
    n_stations: int = 14
    wall_thickness_mm: float = 0.0

    def __post_init__(self) -> None:
        if self.length_mm <= 0.0:
            raise ValueError('length_mm must be > 0.')
        if min(self.start_rx_mm, self.start_ry_mm, self.end_rx_mm, self.end_ry_mm) <= 0.0:
            raise ValueError('Section radii must be > 0.')
        if self.twist_law not in VALID_TWIST_LAWS:
            raise ValueError(f'twist_law must be one of {VALID_TWIST_LAWS}, got {self.twist_law!r}.')
        if self.n_stations < 3:
            raise ValueError('n_stations must be >= 3.')
        if self.wall_thickness_mm < 0.0:
            raise ValueError('wall_thickness_mm must be >= 0.')


@dataclass(frozen=True)
class MultiGuideBuildResult:
    """OCC B-Rep build result for multi-guide loft or twisted sweep."""

    kind: str
    shape: Any
    is_valid: bool
    is_thin_walled: bool
    n_stations: int
    n_guides: int
    total_twist_deg: float
    volume_mm3: float
    surface_area_mm2: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'kind': self.kind,
            'is_valid': self.is_valid,
            'is_thin_walled': self.is_thin_walled,
            'n_stations': self.n_stations,
            'n_guides': self.n_guides,
            'total_twist_deg': self.total_twist_deg,
            'volume_mm3': self.volume_mm3,
            'surface_area_mm2': self.surface_area_mm2,
        }


def evaluate_twist_deg(u: float, total_twist_deg: float, law: str) -> float:
    """Evaluate section twist angle (degrees) at normalized station u in [0, 1]."""
    if law not in VALID_TWIST_LAWS:
        raise ValueError(f'Unknown twist law {law!r}.')
    if law == 'linear':
        return total_twist_deg * u
    if law == 'sinusoidal':
        return total_twist_deg * 0.5 * (1.0 - math.cos(math.pi * u))
    return total_twist_deg * (3.0 * u * u - 2.0 * u * u * u)


def _interp_guide(curve: Sequence[GuideCurvePoint], u: float) -> tuple[float, float, float]:
    if u <= curve[0].u:
        return curve[0].x_mm, curve[0].y_mm, curve[0].z_mm
    if u >= curve[-1].u:
        return curve[-1].x_mm, curve[-1].y_mm, curve[-1].z_mm
    for idx in range(len(curve) - 1):
        p0, p1 = curve[idx], curve[idx + 1]
        if p0.u <= u <= p1.u:
            span = max(p1.u - p0.u, 1e-12)
            t = (u - p0.u) / span
            return (
                p0.x_mm + t * (p1.x_mm - p0.x_mm),
                p0.y_mm + t * (p1.y_mm - p0.y_mm),
                p0.z_mm + t * (p1.z_mm - p0.z_mm),
            )
    return curve[-1].x_mm, curve[-1].y_mm, curve[-1].z_mm


def _make_ellipse_wire(cx: float, cy: float, cz: float, rx: float, ry: float, twist_deg: float) -> Any:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Elips, gp_Pnt

    theta = math.radians(twist_deg)
    major = max(rx, ry)
    minor = min(rx, ry)
    if rx >= ry:
        x_dir = gp_Dir(math.cos(theta), math.sin(theta), 0.0)
    else:
        x_dir = gp_Dir(-math.sin(theta), math.cos(theta), 0.0)
    ax2 = gp_Ax2(gp_Pnt(cx, cy, cz), gp_Dir(0.0, 0.0, 1.0), x_dir)
    elips = gp_Elips(ax2, major, minor)
    edge = BRepBuilderAPI_MakeEdge(elips).Edge()
    return BRepBuilderAPI_MakeWire(edge).Wire()


def _loft_wires(wires: Sequence[Any], ruled: bool = False) -> Any:
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

    loft = BRepOffsetAPI_ThruSections(True, ruled, 1e-5)
    for w in wires:
        loft.AddWire(w)
    loft.CheckCompatibility(True)
    loft.Build()
    if not loft.IsDone():
        raise RuntimeError('BRepOffsetAPI_ThruSections failed to build loft solid.')
    return loft.Shape()


def _measure_valid(shape: Any) -> tuple[bool, float, float]:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    return valid, float(vp.Mass()), float(sp.Mass())


def build_multiguide_loft(spec: MultiGuideLoftSpec) -> MultiGuideBuildResult:
    """Build a solid (or thin-walled hollow solid) guided by 2+ 3D guide curves."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut

    outer_wires: list[Any] = []
    inner_wires: list[Any] = []
    t_wall = spec.wall_thickness_mm

    for i in range(spec.n_stations):
        u = i / (spec.n_stations - 1)
        pts = [_interp_guide(g, u) for g in spec.guide_curves]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        zs = [p[2] for p in pts]
        cx = 0.5 * (min(xs) + max(xs))
        cy = 0.5 * (min(ys) + max(ys))
        cz = sum(zs) / len(zs)
        rx = max(0.5 * (max(xs) - min(xs)), 1.0)
        ry = max(0.5 * (max(ys) - min(ys)), 0.7 * rx)
        tw = evaluate_twist_deg(u, spec.twist_deg, spec.twist_law)
        outer_wires.append(_make_ellipse_wire(cx, cy, cz, rx, ry, tw))
        if t_wall > 0.0:
            irx = rx - t_wall
            iry = ry - t_wall
            if irx <= 0.5 or iry <= 0.5:
                raise ValueError('wall_thickness_mm is too thick for the guide-curve section.')
            z_inner = cz - (1.0 if i == 0 else (-1.0 if i == spec.n_stations - 1 else 0.0))
            inner_wires.append(_make_ellipse_wire(cx, cy, z_inner, irx, iry, tw))

    shape = _loft_wires(outer_wires, ruled=spec.ruled)
    if t_wall > 0.0:
        inner_solid = _loft_wires(inner_wires, ruled=spec.ruled)
        cut = BRepAlgoAPI_Cut(shape, inner_solid)
        cut.Build()
        if not cut.IsDone():
            raise RuntimeError('Thin-wall inner loft subtraction failed.')
        shape = cut.Shape()

    valid, vol, area = _measure_valid(shape)
    return MultiGuideBuildResult(
        kind='multiguide_loft',
        shape=shape,
        is_valid=valid,
        is_thin_walled=t_wall > 0.0,
        n_stations=spec.n_stations,
        n_guides=len(spec.guide_curves),
        total_twist_deg=spec.twist_deg,
        volume_mm3=vol,
        surface_area_mm2=area,
    )


def build_twisted_guide_sweep(spec: TwistedSweepSpec) -> MultiGuideBuildResult:
    """Build a twisted sweep along a curved 3D spine with optional thin-wall shelling."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut

    outer_wires: list[Any] = []
    inner_wires: list[Any] = []
    t_wall = spec.wall_thickness_mm

    for i in range(spec.n_stations):
        u = i / (spec.n_stations - 1)
        bulge = 1.0 + (spec.mid_bulge_factor - 1.0) * math.sin(math.pi * u)
        rx = (spec.start_rx_mm + u * (spec.end_rx_mm - spec.start_rx_mm)) * bulge
        ry = (spec.start_ry_mm + u * (spec.end_ry_mm - spec.start_ry_mm)) * bulge
        cx = spec.spine_bend_x_mm * math.sin(math.pi * u)
        cz = u * spec.length_mm
        tw = evaluate_twist_deg(u, spec.total_twist_deg, spec.twist_law)
        outer_wires.append(_make_ellipse_wire(cx, 0.0, cz, rx, ry, tw))
        if t_wall > 0.0:
            if rx - t_wall <= 0.5 or ry - t_wall <= 0.5:
                raise ValueError('wall_thickness_mm exceeds twisted sweep section radius.')
            z_in = cz - (1.0 if i == 0 else (-1.0 if i == spec.n_stations - 1 else 0.0))
            inner_wires.append(_make_ellipse_wire(cx, 0.0, z_in, rx - t_wall, ry - t_wall, tw))

    shape = _loft_wires(outer_wires, ruled=False)
    if t_wall > 0.0:
        inner_solid = _loft_wires(inner_wires, ruled=False)
        cut = BRepAlgoAPI_Cut(shape, inner_solid)
        cut.Build()
        if not cut.IsDone():
            raise RuntimeError('Thin-wall twisted sweep subtraction failed.')
        shape = cut.Shape()

    valid, vol, area = _measure_valid(shape)
    return MultiGuideBuildResult(
        kind='twisted_guide_sweep',
        shape=shape,
        is_valid=valid,
        is_thin_walled=t_wall > 0.0,
        n_stations=spec.n_stations,
        n_guides=2,
        total_twist_deg=spec.total_twist_deg,
        volume_mm3=vol,
        surface_area_mm2=area,
    )


def export_multiguide_step(result: MultiGuideBuildResult, out_path: str | Path) -> Path:
    """Export multi-guide loft or twisted sweep solid to STEP."""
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
