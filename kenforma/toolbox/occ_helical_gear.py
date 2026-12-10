"""Parametric OpenCASCADE B-Rep Helical Involute Gear & Parallel-Shaft Mesh Builder.

Provides Pint-validated helical gear geometry, parallel-shaft mesh force &
AGMA/Hertz stress analysis, and ``BRepCheck_Analyzer``-validated OCC B-Rep
solid generation via twisted ``BRepOffsetAPI_ThruSections`` lofting.

All ``OCC.Core`` imports are deferred inside :func:`_load_occ` so importing
this module pulls zero OCC, PyQt6, or OpenGL dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from types import SimpleNamespace
from typing import Any

from pint import Quantity

from kenforma.toolbox.mechanical import design_spur_gear_pair
from kenforma.units import mm

__all__ = [
    'HelicalGearSpec', 'HelicalMeshAnalysisResult', 'HelicalGearBRepResult', 'HelicalMeshBRepResult',
    'analyze_helical_gear_mesh', 'build_helical_gear_solid', 'build_helical_gear_pair_mesh',
]

VALID_HANDS = ('right', 'left')


def _require_len_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    mm_val = float(val.to('mm').magnitude)
    if not math.isfinite(mm_val) or mm_val <= 0.0:
        raise ValueError(f'{name} must be finite and strictly positive, got {mm_val!r}.')
    return mm_val


def _require_int(val: Any, name: str, minimum: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


def _require_number(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    return out


@dataclass(frozen=True)
class HelicalGearSpec:
    """Validated parametric specification for an involute helical gear."""

    normal_module: Any
    z_teeth: int
    face_width: Any
    helix_angle_deg: float = 20.0
    pressure_angle_deg: float = 20.0
    hand: str = 'right'
    bore_diameter: Any = None

    def __post_init__(self) -> None:
        m_n = _require_len_mm(self.normal_module, 'normal_module')
        _require_len_mm(self.face_width, 'face_width')
        z = _require_int(self.z_teeth, 'z_teeth', 6)
        beta = _require_number(self.helix_angle_deg, 'helix_angle_deg')
        alpha_n = _require_number(self.pressure_angle_deg, 'pressure_angle_deg')
        if not (0.0 <= beta < 60.0):
            raise ValueError(f'helix_angle_deg must be in [0.0, 60.0), got {beta}.')
        if not (10.0 <= alpha_n <= 35.0):
            raise ValueError(f'pressure_angle_deg must be in [10.0, 35.0], got {alpha_n}.')
        if self.hand not in VALID_HANDS:
            raise ValueError(f"hand must be one of {VALID_HANDS}, got {self.hand!r}.")
        d_f = (m_n / math.cos(math.radians(beta))) * z - 2.5 * m_n
        if d_f <= 0.0:
            raise ValueError(f'Root diameter must be > 0, got {d_f:.3f} mm.')
        if self.bore_diameter is not None:
            d_bore = _require_len_mm(self.bore_diameter, 'bore_diameter')
            if d_bore >= d_f:
                raise ValueError(f'bore_diameter ({d_bore:.3f} mm) must be < root diameter ({d_f:.3f} mm).')

    @property
    def normal_module_mm(self) -> float:
        return _require_len_mm(self.normal_module, 'normal_module')
    @property
    def face_width_mm(self) -> float:
        return _require_len_mm(self.face_width, 'face_width')
    @property
    def bore_diameter_mm(self) -> float | None:
        return None if self.bore_diameter is None else _require_len_mm(self.bore_diameter, 'bore_diameter')
    @property
    def transverse_module_mm(self) -> float:
        return self.normal_module_mm / math.cos(math.radians(self.helix_angle_deg))
    @property
    def transverse_pressure_angle_deg(self) -> float:
        return math.degrees(
            math.atan(math.tan(math.radians(self.pressure_angle_deg)) / math.cos(math.radians(self.helix_angle_deg)))
        )
    @property
    def pitch_diameter_mm(self) -> float:
        return self.transverse_module_mm * self.z_teeth
    @property
    def outer_diameter_mm(self) -> float:
        return self.pitch_diameter_mm + 2.0 * self.normal_module_mm
    @property
    def root_diameter_mm(self) -> float:
        return self.pitch_diameter_mm - 2.5 * self.normal_module_mm
    @property
    def base_diameter_mm(self) -> float:
        return self.pitch_diameter_mm * math.cos(math.radians(self.transverse_pressure_angle_deg))
    @property
    def helical_lead_mm(self) -> float:
        if self.helix_angle_deg == 0.0:
            return math.inf
        return (math.pi * self.pitch_diameter_mm) / math.tan(math.radians(self.helix_angle_deg))
    @property
    def total_twist_rad(self) -> float:
        if self.helix_angle_deg == 0.0:
            return 0.0
        sign = 1.0 if self.hand == 'right' else -1.0
        return sign * (2.0 * math.pi * self.face_width_mm / self.helical_lead_mm)
    @property
    def total_twist_deg(self) -> float:
        return math.degrees(self.total_twist_rad)
    @property
    def overlap_ratio(self) -> float:
        return (self.face_width_mm * math.sin(math.radians(self.helix_angle_deg))) / (math.pi * self.normal_module_mm)

    def to_dict(self) -> dict[str, Any]:
        lead = self.helical_lead_mm
        bore = self.bore_diameter_mm
        return {
            'normal_module_mm': round(self.normal_module_mm, 6), 'transverse_module_mm': round(self.transverse_module_mm, 6),
            'z_teeth': self.z_teeth, 'face_width_mm': round(self.face_width_mm, 6),
            'helix_angle_deg': round(float(self.helix_angle_deg), 6),
            'pressure_angle_deg': round(float(self.pressure_angle_deg), 6),
            'transverse_pressure_angle_deg': round(self.transverse_pressure_angle_deg, 6),
            'hand': self.hand, 'bore_diameter_mm': None if bore is None else round(bore, 6),
            'pitch_diameter_mm': round(self.pitch_diameter_mm, 6), 'outer_diameter_mm': round(self.outer_diameter_mm, 6),
            'root_diameter_mm': round(self.root_diameter_mm, 6), 'base_diameter_mm': round(self.base_diameter_mm, 6),
            'helical_lead_mm': None if math.isinf(lead) else round(lead, 6),
            'total_twist_deg': round(self.total_twist_deg, 6), 'overlap_ratio': round(self.overlap_ratio, 6),
        }


@dataclass(frozen=True)
class HelicalMeshAnalysisResult:
    """Kinematic, load, contact-ratio, and AGMA/Hertz analysis for a helical mesh."""

    normal_module_mm: float
    transverse_module_mm: float
    helix_angle_deg: float
    pressure_angle_deg: float
    transverse_pressure_angle_deg: float
    pinion_z: int
    gear_z: int
    pinion_hand: str
    gear_hand: str
    effective_face_width_mm: float
    center_distance_mm: float
    gear_ratio: float
    input_torque_nm: float
    tangential_force_n: float
    radial_force_n: float
    axial_thrust_force_n: float
    transverse_contact_ratio: float
    overlap_ratio: float
    total_contact_ratio: float
    lewis_bending_stress_mpa: float
    hertz_contact_stress_mpa: float

    def to_dict(self) -> dict[str, Any]:
        return {
            k: (round(v, 6) if isinstance(v, float) else v)
            for k, v in self.__dict__.items()
        }


def analyze_helical_gear_mesh(
    pinion: HelicalGearSpec,
    gear: HelicalGearSpec,
    input_torque_nm: float,
    *,
    elastic_modulus_gpa: float = 207.0,
    poisson_ratio: float = 0.3,
) -> HelicalMeshAnalysisResult:
    """Validate and analyze an external parallel-shaft helical gear pair."""
    if not isinstance(pinion, HelicalGearSpec) or not isinstance(gear, HelicalGearSpec):
        raise TypeError('pinion and gear must be HelicalGearSpec instances.')
    torque = _require_number(input_torque_nm, 'input_torque_nm')
    if torque <= 0.0:
        raise ValueError(f'input_torque_nm must be strictly positive, got {torque}.')
    if abs(pinion.normal_module_mm - gear.normal_module_mm) > 1e-9:
        raise ValueError(f'Normal modules must match: {pinion.normal_module_mm} vs {gear.normal_module_mm} mm.')
    if abs(pinion.pressure_angle_deg - gear.pressure_angle_deg) > 1e-9:
        raise ValueError(f'Pressure angles must match: {pinion.pressure_angle_deg} vs {gear.pressure_angle_deg} deg.')
    if abs(pinion.helix_angle_deg - gear.helix_angle_deg) > 1e-9:
        raise ValueError(f'Helix angles must match: {pinion.helix_angle_deg} vs {gear.helix_angle_deg} deg.')
    if pinion.helix_angle_deg > 0.0 and pinion.hand == gear.hand:
        raise ValueError(f'Parallel-shaft external helical gears must have opposite hands, got both {pinion.hand!r}.')

    eff_b_mm = min(pinion.face_width_mm, gear.face_width_mm)
    pair = design_spur_gear_pair(
        pinion.normal_module, pinion.z_teeth, gear.z_teeth, eff_b_mm * mm, torque,
        pressure_angle_deg=pinion.pressure_angle_deg, helix_angle_deg=pinion.helix_angle_deg,
        elastic_modulus_gpa=elastic_modulus_gpa, poisson_ratio=poisson_ratio,
    )
    beta_rad = math.radians(pinion.helix_angle_deg)
    alpha_t_rad = math.radians(pinion.transverse_pressure_angle_deg)
    f_t = pair.tangential_load_n
    overlap = (eff_b_mm * math.sin(beta_rad)) / (math.pi * pinion.normal_module_mm)
    return HelicalMeshAnalysisResult(
        normal_module_mm=pinion.normal_module_mm, transverse_module_mm=pinion.transverse_module_mm,
        helix_angle_deg=float(pinion.helix_angle_deg), pressure_angle_deg=float(pinion.pressure_angle_deg),
        transverse_pressure_angle_deg=pinion.transverse_pressure_angle_deg,
        pinion_z=pinion.z_teeth, gear_z=gear.z_teeth, pinion_hand=pinion.hand, gear_hand=gear.hand,
        effective_face_width_mm=eff_b_mm, center_distance_mm=pair.center_distance_mm,
        gear_ratio=pair.gear_ratio, input_torque_nm=torque,
        tangential_force_n=f_t, radial_force_n=f_t * math.tan(alpha_t_rad),
        axial_thrust_force_n=f_t * math.tan(beta_rad),
        transverse_contact_ratio=pair.transverse_contact_ratio, overlap_ratio=overlap,
        total_contact_ratio=pair.transverse_contact_ratio + overlap,
        lewis_bending_stress_mpa=pair.lewis_bending_stress_mpa,
        hertz_contact_stress_mpa=pair.hertz_contact_stress_mpa,
    )


def _load_occ() -> SimpleNamespace:
    """Lazily import OpenCASCADE symbols so module import has zero OCC footprint."""
    try:
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCC.Core.BRepBndLib import brepbndlib
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_Transform
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
        from OCC.Core.GProp import GProp_GProps
    except ImportError as exc:
        raise RuntimeError('pythonocc-core is required to build helical gear OCC B-Rep solids.') from exc
    return SimpleNamespace(
        Bnd_Box=Bnd_Box, BRepAlgoAPI_Cut=BRepAlgoAPI_Cut, brepbndlib=brepbndlib,
        BRepBuilderAPI_MakePolygon=BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_Transform=BRepBuilderAPI_Transform, BRepCheck_Analyzer=BRepCheck_Analyzer,
        brepgprop=brepgprop, BRepOffsetAPI_ThruSections=BRepOffsetAPI_ThruSections,
        BRepPrimAPI_MakeCylinder=BRepPrimAPI_MakeCylinder, gp_Ax1=gp_Ax1, gp_Ax2=gp_Ax2,
        gp_Dir=gp_Dir, gp_Pnt=gp_Pnt, gp_Trsf=gp_Trsf, gp_Vec=gp_Vec, GProp_GProps=GProp_GProps,
    )


def _transverse_involute_xy(spec: HelicalGearSpec, flank_samples: int = 4) -> list[tuple[float, float]]:
    """Generate a strictly CCW, non-self-intersecting 2D transverse involute polygon."""
    alpha_t = math.radians(spec.transverse_pressure_angle_deg)
    r_a = 0.5 * spec.outer_diameter_mm
    r_f = 0.5 * spec.root_diameter_mm
    r_b = 0.5 * spec.base_diameter_mm
    pitch_ang = (2.0 * math.pi) / spec.z_teeth
    half_b = (math.pi / (2.0 * spec.z_teeth)) + (math.tan(alpha_t) - alpha_t)
    r_start = max(r_f, r_b)
    radii = [r_start + (r_a - r_start) * (i / float(flank_samples - 1)) for i in range(flank_samples)]

    def _inv_at(r: float) -> float:
        if r <= r_b:
            return 0.0
        phi = math.acos(min(1.0, r_b / r))
        return math.tan(phi) - phi

    half_root = min(0.44 * pitch_ang, half_b + 0.03 * pitch_ang)
    pts: list[tuple[float, float]] = []
    for k in range(spec.z_teeth):
        tc = k * pitch_ang
        pts.append((r_f * math.cos(tc - half_root), r_f * math.sin(tc - half_root)))
        for r in radii:
            ang = tc - half_b + _inv_at(r)
            pts.append((r * math.cos(ang), r * math.sin(ang)))
        for r in reversed(radii):
            ang = tc + half_b - _inv_at(r)
            pts.append((r * math.cos(ang), r * math.sin(ang)))
        pts.append((r_f * math.cos(tc + half_root), r_f * math.sin(tc + half_root)))
    return pts


def _polygon_area_mm2(pts: list[tuple[float, float]]) -> float:
    n = len(pts)
    return 0.5 * abs(sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)))


def _measure_solid(occ: SimpleNamespace, shape: Any) -> tuple[bool, float, tuple[float, ...]]:
    is_valid = bool(occ.BRepCheck_Analyzer(shape).IsValid())
    props = occ.GProp_GProps()
    occ.brepgprop.VolumeProperties(shape, props)
    box = occ.Bnd_Box()
    occ.brepbndlib.AddOptimal(shape, box, True, False)
    return is_valid, float(props.Mass()), tuple(float(v) for v in box.Get())


@dataclass(frozen=True)
class HelicalGearBRepResult:
    """Built OCC B-Rep helical gear solid with validity, volume, and bounds."""

    spec: HelicalGearSpec
    shape: Any
    is_valid: bool
    volume_mm3: float
    analytical_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    twist_sections: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'spec': self.spec.to_dict(), 'is_valid': self.is_valid,
            'volume_mm3': round(self.volume_mm3, 4),
            'analytical_volume_mm3': round(self.analytical_volume_mm3, 4),
            'bbox_mm': [round(v, 4) for v in self.bbox_mm], 'twist_sections': self.twist_sections,
        }


def build_helical_gear_solid(spec: HelicalGearSpec, *, twist_sections: int = 5) -> HelicalGearBRepResult:
    """Build a BRepCheck-valid OCC B-Rep helical gear solid via twisted loft."""
    if not isinstance(spec, HelicalGearSpec):
        raise TypeError(f'spec must be a HelicalGearSpec, got {type(spec).__name__}.')
    n_sec = _require_int(twist_sections, 'twist_sections', 2)
    occ = _load_occ()

    base_pts = _transverse_involute_xy(spec)
    cross_area = _polygon_area_mm2(base_pts)
    if spec.bore_diameter_mm is not None:
        cross_area -= math.pi * (0.5 * spec.bore_diameter_mm) ** 2
    analytical_vol = cross_area * spec.face_width_mm

    loft = occ.BRepOffsetAPI_ThruSections(True, True)
    for i in range(n_sec):
        frac = i / float(n_sec - 1)
        z = spec.face_width_mm * frac
        theta = spec.total_twist_rad * frac
        c_th, s_th = math.cos(theta), math.sin(theta)
        poly = occ.BRepBuilderAPI_MakePolygon()
        for x, y in base_pts:
            poly.Add(occ.gp_Pnt(x * c_th - y * s_th, x * s_th + y * c_th, z))
        poly.Close()
        loft.AddWire(poly.Wire())
    loft.Build()
    if not loft.IsDone():
        raise RuntimeError('BRepOffsetAPI_ThruSections failed to build helical gear solid.')
    solid = loft.Shape()

    if spec.bore_diameter_mm is not None:
        ax = occ.gp_Ax2(occ.gp_Pnt(0.0, 0.0, -1.0), occ.gp_Dir(0.0, 0.0, 1.0))
        bore_cyl = occ.BRepPrimAPI_MakeCylinder(ax, 0.5 * spec.bore_diameter_mm, spec.face_width_mm + 2.0).Shape()
        cut = occ.BRepAlgoAPI_Cut(solid, bore_cyl)
        cut.Build()
        if not cut.IsDone():
            raise RuntimeError('BRepAlgoAPI_Cut failed while cutting helical gear bore.')
        solid = cut.Shape()

    is_valid, volume_mm3, bbox = _measure_solid(occ, solid)
    return HelicalGearBRepResult(spec, solid, is_valid, volume_mm3, analytical_vol, bbox, n_sec)


@dataclass(frozen=True)
class HelicalMeshBRepResult:
    """Mated parallel-shaft helical pinion + gear OCC B-Rep pair and analysis."""

    analysis: HelicalMeshAnalysisResult
    pinion: HelicalGearBRepResult
    gear: HelicalGearBRepResult
    center_distance_mm: float
    both_valid: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'analysis': self.analysis.to_dict(), 'pinion': self.pinion.to_dict(),
            'gear': self.gear.to_dict(), 'center_distance_mm': round(self.center_distance_mm, 6),
            'both_valid': self.both_valid,
        }


def build_helical_gear_pair_mesh(
    pinion: HelicalGearSpec, gear: HelicalGearSpec, input_torque_nm: float, *,
    twist_sections: int = 5, elastic_modulus_gpa: float = 207.0, poisson_ratio: float = 0.3,
) -> HelicalMeshBRepResult:
    """Build and validate a mated parallel-shaft helical pinion & gear B-Rep pair."""
    analysis = analyze_helical_gear_mesh(
        pinion, gear, input_torque_nm,
        elastic_modulus_gpa=elastic_modulus_gpa, poisson_ratio=poisson_ratio,
    )
    occ = _load_occ()
    pinion_res = build_helical_gear_solid(pinion, twist_sections=twist_sections)
    raw_gear = build_helical_gear_solid(gear, twist_sections=twist_sections)

    rot = occ.gp_Trsf()
    rot.SetRotation(occ.gp_Ax1(occ.gp_Pnt(0.0, 0.0, 0.0), occ.gp_Dir(0.0, 0.0, 1.0)), math.pi / float(gear.z_teeth))
    trans = occ.gp_Trsf()
    trans.SetTranslation(occ.gp_Vec(analysis.center_distance_mm, 0.0, 0.0))
    trans.Multiply(rot)
    placed_gear = occ.BRepBuilderAPI_Transform(raw_gear.shape, trans, True).Shape()

    g_valid, g_vol, g_bbox = _measure_solid(occ, placed_gear)
    gear_res = HelicalGearBRepResult(
        gear, placed_gear, g_valid, g_vol, raw_gear.analytical_volume_mm3, g_bbox, raw_gear.twist_sections
    )
    return HelicalMeshBRepResult(
        analysis, pinion_res, gear_res, analysis.center_distance_mm, bool(pinion_res.is_valid and gear_res.is_valid)
    )
