"""OCC Hydraulic Manifold Block with Intersecting Cross-Drilled Galleries.

Provides:
1. :func:`analyze_hydraulic_manifold` — pure-Python manifold engineering:
   gallery velocity, Reynolds number, Darcy-Weisbach pressure drop, exact 3D
   segment-to-segment inter-gallery wall-thickness breakout clearance, and
   Lamé thick-wall pressure rating.
2. :func:`build_hydraulic_manifold_occ` — lazy OpenCASCADE B-Rep builder
   cutting main and cross-drilled galleries out of a parametric manifold block
   with ``BRepCheck_Analyzer`` validation and exact net-volume measurement.

All ``OCC.Core`` imports are deferred inside :func:`_load_occ` so importing
this module pulls zero OCC, PyQt6, or OpenGL dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from types import SimpleNamespace
from typing import Any

from pint import Quantity

from kenforma.units import mm

__all__ = [
    'ManifoldBoreSpec',
    'ManifoldBlockSpec',
    'BoreHydraulicResult',
    'HydraulicManifoldAnalysisResult',
    'OCCHydraulicManifoldResult',
    'analyze_hydraulic_manifold',
    'build_hydraulic_manifold_occ',
]


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 12.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {out!r}.')
    return out


def _req_num(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return out


def _req_point3_mm(pt: Any, name: str) -> tuple[float, float, float]:
    if not isinstance(pt, (tuple, list)) or len(pt) != 3:
        raise ValueError(f'{name} must be a 3-tuple of coordinates in mm.')
    coords: list[float] = []
    for c in pt:
        if isinstance(c, Quantity):
            if not c.check('[length]'):
                raise TypeError(f'{name} Quantity element must have [length] dimensionality.')
            v = float(c.to('mm').magnitude)
        elif isinstance(c, bool) or not isinstance(c, (int, float)):
            raise TypeError(f'{name} coordinates must be float or length Quantity.')
        else:
            v = float(c)
        if not math.isfinite(v):
            raise ValueError(f'{name} coordinates must be finite.')
        coords.append(v)
    return (coords[0], coords[1], coords[2])


def _segment_distance_3d(
    p1: tuple[float, float, float],
    q1: tuple[float, float, float],
    p2: tuple[float, float, float],
    q2: tuple[float, float, float],
) -> float:
    """Exact minimum Euclidean distance between two 3D line segments [p1,q1] and [p2,q2]."""
    d1 = (q1[0] - p1[0], q1[1] - p1[1], q1[2] - p1[2])
    d2 = (q2[0] - p2[0], q2[1] - p2[1], q2[2] - p2[2])
    r = (p1[0] - p2[0], p1[1] - p2[1], p1[2] - p2[2])
    a = d1[0] * d1[0] + d1[1] * d1[1] + d1[2] * d1[2]
    e = d2[0] * d2[0] + d2[1] * d2[1] + d2[2] * d2[2]
    f = d2[0] * r[0] + d2[1] * r[1] + d2[2] * r[2]

    if a <= 1e-12 and e <= 1e-12:
        return math.sqrt(r[0] * r[0] + r[1] * r[1] + r[2] * r[2])
    if a <= 1e-12:
        s = 0.0
        t = min(1.0, max(0.0, f / e))
    else:
        c = d1[0] * r[0] + d1[1] * r[1] + d1[2] * r[2]
        if e <= 1e-12:
            t = 0.0
            s = min(1.0, max(0.0, -c / a))
        else:
            b = d1[0] * d2[0] + d1[1] * d2[1] + d1[2] * d2[2]
            denom = a * e - b * b
            s = min(1.0, max(0.0, (b * f - c * e) / denom)) if denom > 1e-12 else 0.0
            t = (b * s + f) / e
            if t < 0.0:
                t = 0.0
                s = min(1.0, max(0.0, -c / a))
            elif t > 1.0:
                t = 1.0
                s = min(1.0, max(0.0, (b - c) / a))

    dx = p1[0] + d1[0] * s - (p2[0] + d2[0] * t)
    dy = p1[1] + d1[1] * s - (p2[1] + d2[1] * t)
    dz = p1[2] + d1[2] * s - (p2[2] + d2[2] * t)
    return math.sqrt(dx * dx + dy * dy + dz * dz)


@dataclass(frozen=True)
class ManifoldBoreSpec:
    """One drilled hydraulic gallery or cross-drilled port inside the manifold block."""

    name: str
    start_mm: tuple[Any, Any, Any]
    end_mm: tuple[Any, Any, Any]
    diameter: Any
    gallery_group: str = 'P'

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('name must be a non-empty string.')
        if not isinstance(self.gallery_group, str) or not self.gallery_group.strip():
            raise ValueError('gallery_group must be a non-empty string.')
        _req_len_mm(self.diameter, 'diameter')
        p0 = _req_point3_mm(self.start_mm, 'start_mm')
        p1 = _req_point3_mm(self.end_mm, 'end_mm')
        length = math.dist(p0, p1)
        if length <= 1e-6:
            raise ValueError(f'Bore {self.name!r} must have strictly positive length.')

    @property
    def diameter_mm(self) -> float:
        return _req_len_mm(self.diameter, 'diameter')

    @property
    def start_xyz_mm(self) -> tuple[float, float, float]:
        return _req_point3_mm(self.start_mm, 'start_mm')

    @property
    def end_xyz_mm(self) -> tuple[float, float, float]:
        return _req_point3_mm(self.end_mm, 'end_mm')

    @property
    def length_mm(self) -> float:
        return math.dist(self.start_xyz_mm, self.end_xyz_mm)


@dataclass(frozen=True)
class ManifoldBlockSpec:
    """Parametric hydraulic manifold block with drilled galleries & fluid/material specs."""

    length_x: Any
    width_y: Any
    height_z: Any
    bores: tuple[ManifoldBoreSpec, ...]
    working_pressure_mpa: float = 21.0
    flow_rate_lpm: float = 40.0
    fluid_density_kg_m3: float = 870.0
    fluid_kinematic_visc_cst: float = 32.0
    material_yield_mpa: float = 275.0
    min_wall_allowance: Any = 3.0 * mm

    def __post_init__(self) -> None:
        _req_len_mm(self.length_x, 'length_x')
        _req_len_mm(self.width_y, 'width_y')
        _req_len_mm(self.height_z, 'height_z')
        if not self.bores or not all(isinstance(b, ManifoldBoreSpec) for b in self.bores):
            raise ValueError('bores must be a non-empty tuple of ManifoldBoreSpec.')
        _req_num(self.working_pressure_mpa, 'working_pressure_mpa')
        _req_num(self.flow_rate_lpm, 'flow_rate_lpm')
        _req_num(self.fluid_density_kg_m3, 'fluid_density_kg_m3')
        _req_num(self.fluid_kinematic_visc_cst, 'fluid_kinematic_visc_cst')
        _req_num(self.material_yield_mpa, 'material_yield_mpa')
        _req_len_mm(self.min_wall_allowance, 'min_wall_allowance')

    @property
    def dims_mm(self) -> tuple[float, float, float]:
        return (
            _req_len_mm(self.length_x, 'length_x'),
            _req_len_mm(self.width_y, 'width_y'),
            _req_len_mm(self.height_z, 'height_z'),
        )

    @property
    def min_wall_allowance_mm(self) -> float:
        return _req_len_mm(self.min_wall_allowance, 'min_wall_allowance')


@dataclass(frozen=True)
class BoreHydraulicResult:
    """Hydraulic velocity, Reynolds number, and Darcy-Weisbach drop for one bore."""

    name: str
    gallery_group: str
    diameter_mm: float
    length_mm: float
    velocity_m_s: float
    reynolds_number: float
    flow_regime: str
    darcy_friction_factor: float
    pressure_drop_kpa: float

    def to_dict(self) -> dict[str, Any]:
        return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in self.__dict__.items()}


@dataclass(frozen=True)
class HydraulicManifoldAnalysisResult:
    """Hydraulics, 3D inter-gallery breakout clearance, and Lamé pressure rating."""

    bore_results: tuple[BoreHydraulicResult, ...]
    total_pressure_drop_kpa: float
    max_velocity_m_s: float
    min_inter_gallery_wall_mm: float | None
    critical_bore_pair: tuple[str, str] | None
    breakout_risk: bool
    governing_wall_mm: float
    lame_hoop_stress_mpa: float
    lame_safety_factor: float
    max_allowable_pressure_mpa: float
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'bore_results': [b.to_dict() for b in self.bore_results],
            'total_pressure_drop_kpa': round(self.total_pressure_drop_kpa, 4),
            'max_velocity_m_s': round(self.max_velocity_m_s, 4),
            'min_inter_gallery_wall_mm': None if self.min_inter_gallery_wall_mm is None else round(self.min_inter_gallery_wall_mm, 4),
            'critical_bore_pair': list(self.critical_bore_pair) if self.critical_bore_pair else None,
            'breakout_risk': self.breakout_risk,
            'governing_wall_mm': round(self.governing_wall_mm, 4),
            'lame_hoop_stress_mpa': round(self.lame_hoop_stress_mpa, 4) if math.isfinite(self.lame_hoop_stress_mpa) else None,
            'lame_safety_factor': round(self.lame_safety_factor, 4),
            'max_allowable_pressure_mpa': round(self.max_allowable_pressure_mpa, 4),
            'passes_design': self.passes_design,
        }


def analyze_hydraulic_manifold(spec: ManifoldBlockSpec) -> HydraulicManifoldAnalysisResult:
    """Compute gallery hydraulics, 3D breakout wall clearance, and Lamé pressure rating."""
    if not isinstance(spec, ManifoldBlockSpec):
        raise TypeError(f'spec must be ManifoldBlockSpec, got {type(spec).__name__}.')

    q_m3_s = float(spec.flow_rate_lpm) / 60000.0
    rho = float(spec.fluid_density_kg_m3)
    nu = float(spec.fluid_kinematic_visc_cst) * 1e-6  # m^2/s

    bore_res: list[BoreHydraulicResult] = []
    for b in spec.bores:
        d_m = b.diameter_mm * 1e-3
        l_m = b.length_mm * 1e-3
        area = 0.25 * math.pi * d_m * d_m
        vel = q_m3_s / area
        re = (vel * d_m) / nu
        if re < 2300.0:
            regime = 'laminar'
            f_darcy = 64.0 / max(re, 1e-9)
        else:
            regime = 'turbulent'
            f_darcy = 0.3164 / (re ** 0.25)
        dp_kpa = (f_darcy * (l_m / d_m) * 0.5 * rho * vel * vel) / 1000.0
        bore_res.append(BoreHydraulicResult(
            b.name, b.gallery_group, b.diameter_mm, b.length_mm, vel, re, regime, f_darcy, dp_kpa
        ))

    # 3D segment-to-segment wall clearance between non-intersecting gallery groups
    min_wall: float | None = None
    crit_pair: tuple[str, str] | None = None
    bores = spec.bores
    for i in range(len(bores)):
        for j in range(i + 1, len(bores)):
            if bores[i].gallery_group == bores[j].gallery_group:
                continue
            dist = _segment_distance_3d(
                bores[i].start_xyz_mm, bores[i].end_xyz_mm,
                bores[j].start_xyz_mm, bores[j].end_xyz_mm,
            )
            wall = dist - 0.5 * (bores[i].diameter_mm + bores[j].diameter_mm)
            if min_wall is None or wall < min_wall:
                min_wall = wall
                crit_pair = (bores[i].name, bores[j].name)

    lx, ly, lz = spec.dims_mm
    max_r = max(0.5 * b.diameter_mm for b in bores)
    fallback_wall = max(0.0, 0.5 * min(lx, ly, lz) - max_r)
    gov_wall = fallback_wall if min_wall is None else min_wall
    breakout = bool(min_wall is not None and min_wall < spec.min_wall_allowance_mm)

    if gov_wall <= 0.0:
        hoop = math.inf
        lame_sf = 0.0
        max_p = 0.0
    else:
        r_o = max_r + gov_wall
        ratio = (r_o * r_o + max_r * max_r) / (r_o * r_o - max_r * max_r)
        hoop = float(spec.working_pressure_mpa) * ratio
        lame_sf = float(spec.material_yield_mpa) / hoop
        max_p = float(spec.material_yield_mpa) / ratio

    return HydraulicManifoldAnalysisResult(
        bore_results=tuple(bore_res),
        total_pressure_drop_kpa=sum(r.pressure_drop_kpa for r in bore_res),
        max_velocity_m_s=max(r.velocity_m_s for r in bore_res),
        min_inter_gallery_wall_mm=min_wall,
        critical_bore_pair=crit_pair,
        breakout_risk=breakout,
        governing_wall_mm=gov_wall,
        lame_hoop_stress_mpa=hoop,
        lame_safety_factor=lame_sf,
        max_allowable_pressure_mpa=max_p,
        passes_design=bool((not breakout) and lame_sf >= 1.5),
    )


def _load_occ() -> SimpleNamespace:
    """Lazily import OpenCASCADE symbols so module import has zero OCC footprint."""
    try:
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCC.Core.BRepBndLib import brepbndlib
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
        from OCC.Core.GProp import GProp_GProps
    except ImportError as exc:
        raise RuntimeError('pythonocc-core is required to build the hydraulic manifold B-Rep.') from exc
    return SimpleNamespace(
        Bnd_Box=Bnd_Box, BRepAlgoAPI_Cut=BRepAlgoAPI_Cut, brepbndlib=brepbndlib,
        BRepCheck_Analyzer=BRepCheck_Analyzer, brepgprop=brepgprop,
        BRepPrimAPI_MakeBox=BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder=BRepPrimAPI_MakeCylinder,
        gp_Ax2=gp_Ax2, gp_Dir=gp_Dir, gp_Pnt=gp_Pnt, GProp_GProps=GProp_GProps,
    )


@dataclass(frozen=True)
class OCCHydraulicManifoldResult:
    """Built OCC B-Rep hydraulic manifold solid with validity, volume, and analysis."""

    analysis: HydraulicManifoldAnalysisResult
    shape: Any
    is_valid: bool
    gross_volume_mm3: float
    net_volume_mm3: float
    removed_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            'analysis': self.analysis.to_dict(),
            'is_valid': self.is_valid,
            'gross_volume_mm3': round(self.gross_volume_mm3, 4),
            'net_volume_mm3': round(self.net_volume_mm3, 4),
            'removed_volume_mm3': round(self.removed_volume_mm3, 4),
            'bbox_mm': [round(v, 4) for v in self.bbox_mm],
        }


def build_hydraulic_manifold_occ(spec: ManifoldBlockSpec) -> OCCHydraulicManifoldResult:
    """Build a BRepCheck-valid OCC B-Rep manifold block with cross-drilled galleries."""
    analysis = analyze_hydraulic_manifold(spec)
    occ = _load_occ()
    lx, ly, lz = spec.dims_mm
    gross_vol = lx * ly * lz
    solid = occ.BRepPrimAPI_MakeBox(lx, ly, lz).Shape()

    for b in spec.bores:
        p0 = b.start_xyz_mm
        p1 = b.end_xyz_mm
        dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        length = math.sqrt(dx * dx + dy * dy + dz * dz)
        ax = occ.gp_Ax2(occ.gp_Pnt(p0[0], p0[1], p0[2]), occ.gp_Dir(dx / length, dy / length, dz / length))
        cyl = occ.BRepPrimAPI_MakeCylinder(ax, 0.5 * b.diameter_mm, length).Shape()
        cut = occ.BRepAlgoAPI_Cut(solid, cyl)
        cut.Build()
        if not cut.IsDone():
            raise RuntimeError(f'BRepAlgoAPI_Cut failed for manifold bore {b.name!r}.')
        solid = cut.Shape()

    is_valid = bool(occ.BRepCheck_Analyzer(solid).IsValid())
    props = occ.GProp_GProps()
    occ.brepgprop.VolumeProperties(solid, props)
    net_vol = float(props.Mass())
    box = occ.Bnd_Box()
    occ.brepbndlib.AddOptimal(solid, box, True, False)
    bbox = tuple(float(v) for v in box.Get())
    return OCCHydraulicManifoldResult(
        analysis=analysis, shape=solid, is_valid=is_valid,
        gross_volume_mm3=gross_vol, net_volume_mm3=net_vol,
        removed_volume_mm3=gross_vol - net_vol, bbox_mm=bbox,
    )
