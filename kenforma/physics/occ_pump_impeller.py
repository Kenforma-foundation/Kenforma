"""OCC Radial-Flow Centrifugal Pump Impeller & Shroud Builder.

Pure-Python turbomachinery sizing (Euler head, Wiesner/Stodola slip factor,
inlet/outlet velocity triangles, specific speed, hydraulic efficiency, shaft
power, and Thoma/NPSHr cavitation margin) paired with a lazy OpenCASCADE B-Rep
impeller + shroud + swept-vane compound builder (zero OCC, PyQt6, or OpenGL
imports at module import time).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'PumpImpellerBRepResult',
    'PumpImpellerResult',
    'PumpImpellerSpec',
    'analyze_pump_impeller',
    'build_pump_impeller_occ',
]

_G = 9.80665


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 200.0 * mm), got {type(val).__name__}.')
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


@dataclass(frozen=True)
class PumpImpellerSpec:
    """Radial-flow centrifugal pump impeller specification (strict Pint lengths)."""

    inlet_diameter: Any
    outlet_diameter: Any
    inlet_blade_width: Any
    outlet_blade_width: Any
    hub_diameter: Any
    bore_diameter: Any
    shroud_thickness: Any = None
    blade_thickness: Any = None
    num_blades: int = 7
    outlet_blade_angle_deg: float = 25.0
    rpm: float = 2900.0
    flow_rate_m3_h: float = 60.0
    fluid_density_kg_m3: float = 998.0
    npsha_m: float = 6.0


@dataclass(frozen=True)
class PumpImpellerResult:
    """Pure-Python turbomachinery velocity-triangle, head, power & NPSH result."""

    inlet_diameter_mm: float
    outlet_diameter_mm: float
    inlet_blade_width_mm: float
    outlet_blade_width_mm: float
    hub_diameter_mm: float
    bore_diameter_mm: float
    shroud_thickness_mm: float
    blade_thickness_mm: float
    num_blades: int
    rpm: float
    flow_rate_m3_h: float
    u1_tip_speed_m_s: float
    u2_tip_speed_m_s: float
    cm1_meridional_m_s: float
    cm2_meridional_m_s: float
    inlet_blade_angle_beta1_deg: float
    outlet_blade_angle_beta2_deg: float
    slip_factor_wiesner: float
    slip_factor_stodola: float
    cu2_actual_m_s: float
    euler_head_ideal_m: float
    euler_head_slip_m: float
    hydraulic_efficiency: float
    overall_efficiency: float
    actual_head_m: float
    specific_speed_nq: float
    hydraulic_power_kw: float
    shaft_power_kw: float
    thoma_sigma: float
    npshr_m: float
    npsha_m: float
    npsh_margin_m: float
    cavitation_ok: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PumpImpellerBRepResult:
    """Lazy OCC B-Rep build output for a centrifugal pump impeller compound."""

    spec: PumpImpellerSpec
    analysis: PumpImpellerResult
    shroud_hub_shape: Any
    blade_shapes: tuple[Any, ...]
    compound_shape: Any
    is_valid: bool
    shroud_hub_volume_mm3: float
    blades_volume_mm3: float
    total_volume_mm3: float
    bbox_min_mm: tuple[float, float, float]
    bbox_max_mm: tuple[float, float, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            'is_valid': self.is_valid,
            'num_blades': len(self.blade_shapes),
            'shroud_hub_volume_mm3': self.shroud_hub_volume_mm3,
            'blades_volume_mm3': self.blades_volume_mm3,
            'total_volume_mm3': self.total_volume_mm3,
            'bbox_min_mm': list(self.bbox_min_mm),
            'bbox_max_mm': list(self.bbox_max_mm),
            'analysis': self.analysis.to_dict(),
        }


def analyze_pump_impeller(spec: PumpImpellerSpec) -> PumpImpellerResult:
    """Compute centrifugal pump impeller velocity triangles, Euler head, slip & NPSHr."""
    d1_mm = _req_len_mm(spec.inlet_diameter, 'inlet_diameter')
    d2_mm = _req_len_mm(spec.outlet_diameter, 'outlet_diameter')
    b1_mm = _req_len_mm(spec.inlet_blade_width, 'inlet_blade_width')
    b2_mm = _req_len_mm(spec.outlet_blade_width, 'outlet_blade_width')
    d_hub = _req_len_mm(spec.hub_diameter, 'hub_diameter')
    d_bore = _req_len_mm(spec.bore_diameter, 'bore_diameter')
    t_shroud = _req_len_mm(spec.shroud_thickness, 'shroud_thickness') if spec.shroud_thickness is not None else max(3.0, 0.025 * d2_mm)
    t_blade = _req_len_mm(spec.blade_thickness, 'blade_thickness') if spec.blade_thickness is not None else max(2.0, 0.018 * d2_mm)

    if d2_mm <= d1_mm:
        raise ValueError(f'outlet_diameter ({d2_mm} mm) must be > inlet_diameter ({d1_mm} mm).')
    if d_hub >= d1_mm:
        raise ValueError(f'hub_diameter ({d_hub} mm) must be < inlet_diameter ({d1_mm} mm).')
    if d_bore >= d_hub:
        raise ValueError(f'bore_diameter ({d_bore} mm) must be < hub_diameter ({d_hub} mm).')

    z_blades = _req_int(spec.num_blades, 'num_blades', min_val=3)
    beta2_deg = _req_float(spec.outlet_blade_angle_deg, 'outlet_blade_angle_deg', min_val=10.0)
    if beta2_deg >= 75.0:
        raise ValueError(f'outlet_blade_angle_deg must be < 75.0 deg, got {beta2_deg}.')
    rpm = _req_float(spec.rpm, 'rpm', min_val=0.0, strict_min=True)
    q_m3_h = _req_float(spec.flow_rate_m3_h, 'flow_rate_m3_h', min_val=0.0, strict_min=True)
    rho = _req_float(spec.fluid_density_kg_m3, 'fluid_density_kg_m3', min_val=0.0, strict_min=True)
    npsha = _req_float(spec.npsha_m, 'npsha_m', min_val=0.0)

    q_m3_s = q_m3_h / 3600.0
    omega = 2.0 * math.pi * rpm / 60.0
    d1_m, d2_m = d1_mm * 1e-3, d2_mm * 1e-3
    b1_m, b2_m = b1_mm * 1e-3, b2_mm * 1e-3

    u1 = omega * 0.5 * d1_m
    u2 = omega * 0.5 * d2_m
    cm1 = q_m3_s / (math.pi * d1_m * b1_m)
    cm2 = q_m3_s / (math.pi * d2_m * b2_m)
    beta1_deg = math.degrees(math.atan2(cm1, u1))

    beta2_rad = math.radians(beta2_deg)
    sin_b2 = math.sin(beta2_rad)
    cot_b2 = 1.0 / math.tan(beta2_rad)

    sigma_wiesner = max(0.50, min(0.98, 1.0 - math.sqrt(sin_b2) / (z_blades ** 0.70)))
    sigma_stodola = max(0.40, min(0.98, 1.0 - (math.pi * sin_b2) / z_blades))

    cu2_inf = max(0.0, u2 - cm2 * cot_b2)
    cu2_act = max(0.0, sigma_wiesner * u2 - cm2 * cot_b2)
    h_euler_inf = (u2 * cu2_inf) / _G
    h_euler_slip = (u2 * cu2_act) / _G

    # Gulich empirical hydraulic efficiency correlation vs volumetric flow.
    eta_h = max(0.65, min(0.92, 1.0 - 0.055 * (q_m3_s ** -0.25)))
    eta_total = eta_h * 0.94
    h_actual = eta_h * h_euler_slip
    if h_actual <= 0.0:
        raise ValueError('Pump geometry produces non-positive head at the given flow rate and RPM.')

    n_q = rpm * math.sqrt(q_m3_s) / (h_actual ** 0.75)
    p_hyd_kw = (rho * _G * q_m3_s * h_actual) / 1000.0
    p_shaft_kw = p_hyd_kw / eta_total

    # Stepanoff/Gulich Thoma cavitation coefficient & NPSHr.
    thoma_sigma = 0.0011 * (n_q ** (4.0 / 3.0))
    npshr = max(0.5, thoma_sigma * h_actual)
    npsh_margin = npsha - npshr
    cav_ok = bool(npsha >= 1.15 * npshr)

    return PumpImpellerResult(
        d1_mm, d2_mm, b1_mm, b2_mm, d_hub, d_bore, t_shroud, t_blade,
        z_blades, float(rpm), float(q_m3_h), float(u1), float(u2), float(cm1), float(cm2),
        float(beta1_deg), float(beta2_deg), float(sigma_wiesner), float(sigma_stodola),
        float(cu2_act), float(h_euler_inf), float(h_euler_slip), float(eta_h), float(eta_total),
        float(h_actual), float(n_q), float(p_hyd_kw), float(p_shaft_kw),
        float(thoma_sigma), float(npshr), float(npsha), float(npsh_margin), cav_ok,
    )


def _swept_vane_polygon_xy(
    r_start: float,
    r_end: float,
    theta0: float,
    wrap_rad: float,
    t_blade: float,
    n_pts: int = 12,
) -> list[tuple[float, float]]:
    """Return closed 2D (x, y) polygon for one backward-curved impeller vane."""
    half_t = 0.5 * t_blade
    radii = np.linspace(r_start, r_end, n_pts)
    thetas = theta0 - wrap_rad * ((radii - r_start) / max(r_end - r_start, 1e-6)) ** 1.15
    cx = radii * np.cos(thetas)
    cy = radii * np.sin(thetas)

    dx = np.gradient(cx)
    dy = np.gradient(cy)
    norm = np.hypot(dx, dy)
    nx = -dy / np.maximum(norm, 1e-9)
    ny = dx / np.maximum(norm, 1e-9)

    upper = [(float(cx[i] + half_t * nx[i]), float(cy[i] + half_t * ny[i])) for i in range(n_pts)]
    lower = [(float(cx[i] - half_t * nx[i]), float(cy[i] - half_t * ny[i])) for i in range(n_pts - 1, -1, -1)]
    return upper + lower


def build_pump_impeller_occ(spec: PumpImpellerSpec) -> PumpImpellerBRepResult:
    """Build valid OCC B-Rep compound of back shroud + bored hub + N swept vanes."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Vec
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound

    res = analyze_pump_impeller(spec)
    r_bore = 0.5 * res.bore_diameter_mm
    r_hub = 0.5 * res.hub_diameter_mm
    r1 = 0.5 * res.inlet_diameter_mm
    r2 = 0.5 * res.outlet_diameter_mm
    t_sh = res.shroud_thickness_mm
    h_hub = t_sh + res.inlet_blade_width_mm

    # 1. Revolved back shroud + central bored hub around Z-axis.
    meridian = [
        (r_bore, 0.0), (r2, 0.0), (r2, t_sh),
        (r_hub, t_sh), (r_hub, h_hub), (r_bore, h_hub),
    ]
    shroud_poly = BRepBuilderAPI_MakePolygon()
    for r_val, z_val in meridian:
        shroud_poly.Add(gp_Pnt(r_val, 0.0, z_val))
    shroud_poly.Close()
    shroud_face = BRepBuilderAPI_MakeFace(shroud_poly.Wire(), True).Face()
    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    shroud_hub_shape = BRepPrimAPI_MakeRevol(shroud_face, z_axis, 2.0 * math.pi).Shape()

    # 2. N extruded backward-curved vanes sitting on the back shroud at z = t_shroud.
    r_start = max(r_hub + 2.0, r1)
    r_end = r2 - 0.5 * res.blade_thickness_mm
    wrap_rad = math.radians(min(40.0, 90.0 - res.outlet_blade_angle_beta2_deg) * 0.65)
    vane_vec = gp_Vec(0.0, 0.0, res.outlet_blade_width_mm)

    blade_shapes: list[Any] = []
    for k in range(res.num_blades):
        theta0 = (2.0 * math.pi * k) / res.num_blades
        poly = BRepBuilderAPI_MakePolygon()
        for xv, yv in _swept_vane_polygon_xy(r_start, r_end, theta0, wrap_rad, res.blade_thickness_mm):
            poly.Add(gp_Pnt(xv, yv, t_sh))
        poly.Close()
        vface = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
        blade_shapes.append(BRepPrimAPI_MakePrism(vface, vane_vec).Shape())

    # 3. Combine shroud+hub and vanes into a single compound.
    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    builder.Add(compound, shroud_hub_shape)
    for bshape in blade_shapes:
        builder.Add(compound, bshape)

    valid = bool(
        BRepCheck_Analyzer(shroud_hub_shape).IsValid()
        and all(BRepCheck_Analyzer(bs).IsValid() for bs in blade_shapes)
        and BRepCheck_Analyzer(compound).IsValid()
    )

    def _vol(shape: Any) -> float:
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return float(props.Mass())

    shroud_vol = _vol(shroud_hub_shape)
    blades_vol = sum(_vol(bs) for bs in blade_shapes)

    box = Bnd_Box()
    brepbndlib.AddOptimal(compound, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    return PumpImpellerBRepResult(
        spec, res, shroud_hub_shape, tuple(blade_shapes), compound, valid,
        shroud_vol, blades_vol, shroud_vol + blades_vol,
        (float(xmin), float(ymin), float(zmin)),
        (float(xmax), float(ymax), float(zmax)),
    )
