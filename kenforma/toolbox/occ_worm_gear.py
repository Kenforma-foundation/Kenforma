"""OCC Worm Gear & Right-Angle Self-Locking Reducer Builder (AGMA 6034-B92).

Pure-Python AGMA worm-gear kinematics, lead-angle / self-locking analysis,
meshing efficiency, 3D right-angle tooth forces, wear load rating, and thermal
power dissipation, paired with a lazy OpenCASCADE B-Rep compound builder
(zero OCC, PyQt6, or OpenGL imports at module import time).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'WormGearBRepResult',
    'WormGearPairResult',
    'WormGearSpec',
    'analyze_worm_gear_pair',
    'build_worm_gear_pair_occ',
]


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 4.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val!r}.')
    return mag


def _req_float(val: Any, name: str, *, min_val: float | None = None, strict_min: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if min_val is not None:
        if strict_min and f <= min_val:
            raise ValueError(f'{name} must be > {min_val}, got {f}.')
        if not strict_min and f < min_val:
            raise ValueError(f'{name} must be >= {min_val}, got {f}.')
    return f


def _req_int(val: Any, name: str, *, min_val: int) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, np.integer)):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    iv = int(val)
    if iv < min_val:
        raise ValueError(f'{name} must be >= {min_val}, got {iv}.')
    return iv


def _agma_friction_coeff(sliding_velocity_m_s: float) -> float:
    """AGMA 6034-B92 friction coefficient for hardened steel worm on bronze gear."""
    v_fpm = max(sliding_velocity_m_s * 196.8503937, 0.01)
    if v_fpm <= 10.0:
        return float(0.124 * math.exp(-0.074 * (v_fpm ** 0.645)))
    return float(0.103 * math.exp(-0.110 * (v_fpm ** 0.450)) + 0.012)


def _agma_ratio_factor_cm(ratio: float) -> float:
    """AGMA 6034-B92 ratio correction factor C_m."""
    if ratio <= 20.0:
        r_eff = max(ratio, 3.0)
        disc = max(-r_eff * r_eff + 40.0 * r_eff - 76.0, 0.0)
        return float(max(0.0200 * math.sqrt(disc) + 0.46, 0.50))
    if ratio <= 76.0:
        disc = max(-ratio * ratio + 56.0 * ratio + 5145.0, 0.0)
        return float(0.0107 * math.sqrt(disc))
    return float(max(1.1483 - 0.00658 * ratio, 0.40))


def _agma_velocity_factor_cv(sliding_velocity_m_s: float) -> float:
    """AGMA 6034-B92 sliding-velocity factor C_v."""
    v_fpm = max(sliding_velocity_m_s * 196.8503937, 1.0)
    if v_fpm <= 700.0:
        return float(0.659 * math.exp(-0.0011 * v_fpm))
    if v_fpm <= 3000.0:
        return float(13.31 * (v_fpm ** -0.571))
    return float(65.52 * (v_fpm ** -0.774))


@dataclass(frozen=True)
class WormGearSpec:
    """Right-angle cylindrical worm and worm-wheel reducer specification."""

    axial_module: Any
    worm_starts: int
    gear_teeth: int
    worm_pitch_diameter: Any
    gear_face_width: Any
    normal_pressure_angle_deg: float = 20.0
    worm_rpm: float = 1500.0
    input_power_kw: float = 2.0
    friction_coeff: float | None = None
    worm_bore_diameter: Any = None
    gear_bore_diameter: Any = None
    housing_area_m2: float = 0.30
    ambient_temp_c: float = 25.0
    max_oil_temp_c: float = 95.0
    fan_cooled: bool = False
    material_factor_cs: float = 800.0


@dataclass(frozen=True)
class WormGearPairResult:
    """Pure-Python AGMA worm-gear sizing, efficiency, force, wear, and thermal result."""

    axial_module_mm: float
    normal_module_mm: float
    axial_pitch_mm: float
    lead_mm: float
    worm_starts: int
    gear_teeth: int
    velocity_ratio: float
    worm_pitch_diameter_mm: float
    worm_outer_diameter_mm: float
    worm_root_diameter_mm: float
    gear_pitch_diameter_mm: float
    gear_throat_diameter_mm: float
    gear_root_diameter_mm: float
    gear_face_width_mm: float
    center_distance_mm: float
    lead_angle_deg: float
    normal_pressure_angle_deg: float
    sliding_velocity_m_s: float
    friction_coeff: float
    meshing_efficiency: float
    self_locking_limit_deg: float
    is_self_locking: bool
    input_power_kw: float
    output_power_kw: float
    power_loss_kw: float
    input_torque_nm: float
    output_torque_nm: float
    output_rpm: float
    worm_tangential_force_n: float
    worm_radial_force_n: float
    worm_axial_force_n: float
    gear_tangential_force_n: float
    gear_radial_force_n: float
    gear_axial_force_n: float
    agma_wear_load_capacity_n: float
    wear_safety_factor: float
    thermal_capacity_kw: float
    estimated_oil_temp_c: float
    thermal_ok: bool
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class WormGearBRepResult:
    """Lazy OCC B-Rep build output for a right-angle worm & worm-wheel pair."""

    spec: WormGearSpec
    analysis: WormGearPairResult
    worm_shape: Any
    gear_shape: Any
    compound_shape: Any
    is_valid: bool
    worm_volume_mm3: float
    gear_volume_mm3: float
    total_volume_mm3: float
    center_distance_mm: float
    bbox_min_mm: tuple[float, float, float]
    bbox_max_mm: tuple[float, float, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            'is_valid': self.is_valid,
            'worm_volume_mm3': self.worm_volume_mm3,
            'gear_volume_mm3': self.gear_volume_mm3,
            'total_volume_mm3': self.total_volume_mm3,
            'center_distance_mm': self.center_distance_mm,
            'bbox_min_mm': list(self.bbox_min_mm),
            'bbox_max_mm': list(self.bbox_max_mm),
            'analysis': self.analysis.to_dict(),
        }


def analyze_worm_gear_pair(spec: WormGearSpec) -> WormGearPairResult:
    """Compute AGMA 6034-B92 worm-gear geometry, efficiency, self-locking, forces, wear & thermal."""
    m_x = _req_len_mm(spec.axial_module, 'axial_module')
    z_w = _req_int(spec.worm_starts, 'worm_starts', min_val=1)
    z_g = _req_int(spec.gear_teeth, 'gear_teeth', min_val=12)
    d_w = _req_len_mm(spec.worm_pitch_diameter, 'worm_pitch_diameter')
    f_g = _req_len_mm(spec.gear_face_width, 'gear_face_width')
    phi_n_deg = _req_float(spec.normal_pressure_angle_deg, 'normal_pressure_angle_deg', min_val=10.0)
    if phi_n_deg >= 35.0:
        raise ValueError(f'normal_pressure_angle_deg must be < 35.0 deg, got {phi_n_deg}.')
    n_w = _req_float(spec.worm_rpm, 'worm_rpm', min_val=0.0, strict_min=True)
    p_in_kw = _req_float(spec.input_power_kw, 'input_power_kw', min_val=0.0, strict_min=True)
    area_m2 = _req_float(spec.housing_area_m2, 'housing_area_m2', min_val=0.0, strict_min=True)
    t_amb = _req_float(spec.ambient_temp_c, 'ambient_temp_c')
    t_max = _req_float(spec.max_oil_temp_c, 'max_oil_temp_c', min_val=t_amb, strict_min=True)
    c_s = _req_float(spec.material_factor_cs, 'material_factor_cs', min_val=0.0, strict_min=True)

    p_x = math.pi * m_x
    lead = z_w * p_x
    d_g = z_g * m_x
    center_dist = 0.5 * (d_w + d_g)
    ratio = float(z_g) / float(z_w)

    lam = math.atan(lead / (math.pi * d_w))
    lam_deg = math.degrees(lam)
    phi_n = math.radians(phi_n_deg)
    m_n = m_x * math.cos(lam)

    addendum = 1.0 * m_x
    dedendum = 1.2 * m_x
    d_wo = d_w + 2.0 * addendum
    d_wr = d_w - 2.0 * dedendum
    if d_wr <= 0.0:
        raise ValueError(f'worm_pitch_diameter ({d_w:.2f} mm) too small for axial_module ({m_x:.2f} mm).')
    d_gt = d_g + 2.0 * addendum
    d_gr = d_g - 2.0 * dedendum

    v_w = math.pi * (d_w * 1e-3) * n_w / 60.0
    v_s = v_w / math.cos(lam)
    if spec.friction_coeff is not None:
        mu = _req_float(spec.friction_coeff, 'friction_coeff', min_val=0.0, strict_min=True)
    else:
        mu = _agma_friction_coeff(v_s)

    cos_phi = math.cos(phi_n)
    tan_lam = math.tan(lam)
    eta_num = cos_phi - mu * tan_lam
    eta_den = cos_phi + mu / tan_lam
    eta = max(0.0, min(1.0, eta_num / eta_den))

    # Static self-locking criterion: lead angle below friction angle in normal plane.
    self_lock_limit_deg = math.degrees(math.atan(mu / cos_phi))
    is_self_locking = bool(lam_deg < self_lock_limit_deg)

    omega_w = 2.0 * math.pi * n_w / 60.0
    t_in = (p_in_kw * 1000.0) / omega_w
    p_out_kw = p_in_kw * eta
    p_loss_kw = p_in_kw - p_out_kw
    n_g = n_w / ratio
    t_out = t_in * ratio * eta

    w_wt = 2.0 * t_in / (d_w * 1e-3)
    w_gt = 2.0 * t_out / (d_g * 1e-3)
    denom_r = cos_phi * math.cos(lam) - mu * math.sin(lam)
    w_r = abs(w_gt * math.sin(phi_n) / max(denom_r, 1e-6))

    # AGMA 6034-B92 wear load capacity.
    d_g_in = d_g / 25.4
    f_eff_in = min(f_g, 0.67 * d_w) / 25.4
    c_m = _agma_ratio_factor_cm(ratio)
    c_v = _agma_velocity_factor_cv(v_s)
    w_t_rated_n = (c_s * (d_g_in ** 0.8) * f_eff_in * c_m * c_v) * 4.448221615
    wear_sf = w_t_rated_n / max(w_gt, 1e-9)

    h_c = 32.0 if spec.fan_cooled else 18.0
    thermal_cap_kw = h_c * area_m2 * (t_max - t_amb) / 1000.0
    est_oil_c = t_amb + (p_loss_kw * 1000.0) / (h_c * area_m2)
    thermal_ok = bool(est_oil_c <= t_max)
    passes = bool(wear_sf >= 1.0 and thermal_ok)

    return WormGearPairResult(
        float(m_x), float(m_n), float(p_x), float(lead), z_w, z_g, float(ratio),
        float(d_w), float(d_wo), float(d_wr), float(d_g), float(d_gt), float(d_gr), float(f_g),
        float(center_dist), float(lam_deg), float(phi_n_deg), float(v_s), float(mu), float(eta),
        float(self_lock_limit_deg), is_self_locking, float(p_in_kw), float(p_out_kw), float(p_loss_kw),
        float(t_in), float(t_out), float(n_g), float(w_wt), float(w_r), float(w_gt),
        float(w_gt), float(w_r), float(w_wt), float(w_t_rated_n), float(wear_sf),
        float(thermal_cap_kw), float(est_oil_c), thermal_ok, passes,
    )


def _worm_profile_xz(res: WormGearPairResult, bore_r: float) -> list[tuple[float, float]]:
    """Return closed 2D (x, r) meridian polygon for the threaded cylindrical worm."""
    p_x = res.axial_pitch_mm
    r_o = 0.5 * res.worm_outer_diameter_mm
    r_r = 0.5 * res.worm_root_diameter_mm
    n_threads = max(4, int(math.ceil(res.gear_face_width_mm / p_x)) + 2)
    half_thread = 0.5 * n_threads * p_x
    journal = max(0.75 * p_x, 4.0)
    x_start = -(half_thread + journal)
    x_end = half_thread + journal

    pts: list[tuple[float, float]] = [
        (x_start, bore_r),
        (x_end, bore_r),
        (x_end, r_r),
        (half_thread, r_r),
    ]
    for i in range(n_threads - 1, -1, -1):
        x0 = -half_thread + i * p_x
        pts.extend([
            (x0 + 0.82 * p_x, r_r),
            (x0 + 0.66 * p_x, r_o),
            (x0 + 0.34 * p_x, r_o),
            (x0 + 0.18 * p_x, r_r),
        ])
    pts.extend([(-half_thread, r_r), (x_start, r_r)])
    return pts


def _gear_tooth_polygon_xy(res: WormGearPairResult) -> list[tuple[float, float]]:
    """Return closed 2D (x, y) gear-wheel tooth profile centered at (0, center_distance)."""
    cy = res.center_distance_mm
    z_g = res.gear_teeth
    r_o = 0.5 * res.gear_throat_diameter_mm
    r_r = 0.5 * res.gear_root_diameter_mm
    dtheta = 2.0 * math.pi / z_g
    pts: list[tuple[float, float]] = []
    for k in range(z_g):
        th0 = k * dtheta
        for frac, rad in ((0.0, r_r), (0.20, r_r), (0.34, r_o), (0.66, r_o), (0.80, r_r)):
            ang = th0 + frac * dtheta
            pts.append((rad * math.cos(ang), cy + rad * math.sin(ang)))
    return pts


def build_worm_gear_pair_occ(spec: WormGearSpec) -> WormGearBRepResult:
    """Build valid right-angle OCC B-Rep solids for worm (X-axis) & worm wheel (Z-axis at Y=C)."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Vec
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound

    res = analyze_worm_gear_pair(spec)
    worm_bore_d = _req_len_mm(spec.worm_bore_diameter, 'worm_bore_diameter') if spec.worm_bore_diameter is not None else 0.35 * res.worm_root_diameter_mm
    gear_bore_d = _req_len_mm(spec.gear_bore_diameter, 'gear_bore_diameter') if spec.gear_bore_diameter is not None else 0.25 * res.gear_root_diameter_mm
    if worm_bore_d >= 0.85 * res.worm_root_diameter_mm:
        raise ValueError('worm_bore_diameter must be < 85% of worm_root_diameter.')
    if gear_bore_d >= 0.85 * res.gear_root_diameter_mm:
        raise ValueError('gear_bore_diameter must be < 85% of gear_root_diameter.')

    # 1. Worm solid revolved around X-axis at (0, 0, 0).
    worm_poly = BRepBuilderAPI_MakePolygon()
    for x_val, r_val in _worm_profile_xz(res, 0.5 * worm_bore_d):
        worm_poly.Add(gp_Pnt(x_val, 0.0, r_val))
    worm_poly.Close()
    worm_face = BRepBuilderAPI_MakeFace(worm_poly.Wire(), True).Face()
    worm_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
    worm_shape = BRepPrimAPI_MakeRevol(worm_face, worm_axis, 2.0 * math.pi).Shape()

    # 2. Worm wheel extruded along Z-axis centered at (0, C, 0).
    z0 = -0.5 * res.gear_face_width_mm
    gear_poly = BRepBuilderAPI_MakePolygon()
    for x_val, y_val in _gear_tooth_polygon_xy(res):
        gear_poly.Add(gp_Pnt(x_val, y_val, z0))
    gear_poly.Close()
    face_builder = BRepBuilderAPI_MakeFace(gear_poly.Wire(), True)
    bore_ax = gp_Ax2(gp_Pnt(0.0, res.center_distance_mm, z0), gp_Dir(0.0, 0.0, -1.0))
    bore_edge = BRepBuilderAPI_MakeEdge(gp_Circ(bore_ax, 0.5 * gear_bore_d)).Edge()
    face_builder.Add(BRepBuilderAPI_MakeWire(bore_edge).Wire())
    gear_shape = BRepPrimAPI_MakePrism(face_builder.Face(), gp_Vec(0.0, 0.0, res.gear_face_width_mm)).Shape()

    # 3. Combine into a right-angle reducer compound.
    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    builder.Add(compound, worm_shape)
    builder.Add(compound, gear_shape)

    valid = bool(
        BRepCheck_Analyzer(worm_shape).IsValid()
        and BRepCheck_Analyzer(gear_shape).IsValid()
        and BRepCheck_Analyzer(compound).IsValid()
    )

    def _vol(shape: Any) -> float:
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return float(props.Mass())

    worm_vol = _vol(worm_shape)
    gear_vol = _vol(gear_shape)

    box = Bnd_Box()
    brepbndlib.AddOptimal(compound, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    return WormGearBRepResult(
        spec, res, worm_shape, gear_shape, compound, valid,
        worm_vol, gear_vol, worm_vol + gear_vol, res.center_distance_mm,
        (float(xmin), float(ymin), float(zmin)),
        (float(xmax), float(ymax), float(zmax)),
    )
