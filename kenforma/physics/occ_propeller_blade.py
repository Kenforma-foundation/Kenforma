"""OCC Wind-Turbine / Propeller Blade Multi-Station Twisted Loft Builder & BEM Solver.

Pure-Python Blade Element Momentum (BEM) strip solver (zero OCC/PyQt6/OpenGL at import):
- Multi-station radial chord & twist distribution with Prandtl tip-loss correction.
- Iterative axial/tangential induction, local lift/drag, total thrust T, torque Q,
  shaft power P, advance ratio J, C_T, C_P, propulsive efficiency eta, tip-speed
  Mach number, and single-blade centrifugal root pull.

Lazy OCC B-Rep builder (`build_propeller_blade_occ`):
- Multi-station twisted, tapered NACA 4-digit airfoil solid loft via
  `BRepOffsetAPI_ThruSections(True, True)` validated with `BRepCheck_Analyzer`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
from typing import Any

import numpy as np
from pint import Quantity

from kenforma.physics.occ_airfoil_wing import (
    airfoil_unit_area,
    generate_naca4_coordinates,
    parse_naca4_code,
)
from kenforma.units import mm


def _length_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f"{name} must be a Pint length Quantity, got {type(val).__name__}")
    try:
        out = float(val.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f"{name} must have length dimensionality: {exc}") from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f"{name} must be finite and > 0 mm, got {out!r}")
    return out


def _positive(val: float, name: str) -> float:
    out = float(val)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f"{name} must be finite and > 0, got {val!r}")
    return out


def _non_negative(val: float, name: str) -> float:
    out = float(val)
    if not math.isfinite(out) or out < 0.0:
        raise ValueError(f"{name} must be finite and >= 0, got {val!r}")
    return out


@dataclass(frozen=True)
class PropellerBladeSpec:
    """Parametric specification for a propeller or wind-turbine rotor blade."""

    hub_radius: Quantity = 40.0 * mm
    tip_radius: Quantity = 250.0 * mm
    root_chord: Quantity = 42.0 * mm
    tip_chord: Quantity = 20.0 * mm
    root_pitch_deg: float = 34.0
    tip_pitch_deg: float = 14.0
    num_blades: int = 3
    naca_code: str = "4412"
    rpm: float = 4200.0
    freestream_velocity_m_s: float = 18.0
    air_density_kg_m3: float = 1.225
    speed_of_sound_m_s: float = 340.29
    blade_density_kg_m3: float = 1550.0
    cd0: float = 0.014
    n_stations: int = 12


@dataclass(frozen=True)
class BladeStationResult:
    """Aerodynamic strip quantities at a single radial station."""

    radius_mm: float
    chord_mm: float
    pitch_deg: float
    inflow_angle_deg: float
    alpha_deg: float
    cl: float
    cd: float
    dt_dr_n_per_m: float
    dq_dr_nm_per_m: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PropellerBEMResult:
    """Integrated BEM aerodynamic & structural summary for the rotor."""

    naca_code: str
    num_blades: int
    hub_radius_mm: float
    tip_radius_mm: float
    diameter_mm: float
    rpm: float
    freestream_velocity_m_s: float
    advance_ratio_j: float
    thrust_n: float
    torque_nm: float
    shaft_power_w: float
    ct: float
    cp: float
    propulsive_efficiency: float
    tip_speed_m_s: float
    tip_mach: float
    centrifugal_root_force_n: float
    blade_volume_est_mm3: float
    stations: tuple[BladeStationResult, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["stations"] = [s.to_dict() for s in self.stations]
        return data


def _validate_spec(spec: PropellerBladeSpec) -> dict[str, float]:
    r_hub = _length_mm(spec.hub_radius, "hub_radius")
    r_tip = _length_mm(spec.tip_radius, "tip_radius")
    c_root = _length_mm(spec.root_chord, "root_chord")
    c_tip = _length_mm(spec.tip_chord, "tip_chord")
    if r_tip <= r_hub:
        raise ValueError(f"tip_radius ({r_tip} mm) must exceed hub_radius ({r_hub} mm)")
    if isinstance(spec.num_blades, bool) or not isinstance(spec.num_blades, int) or spec.num_blades < 1:
        raise ValueError(f"num_blades must be an int >= 1, got {spec.num_blades!r}")
    if isinstance(spec.n_stations, bool) or not isinstance(spec.n_stations, int) or spec.n_stations < 3:
        raise ValueError(f"n_stations must be an int >= 3, got {spec.n_stations!r}")
    rpm = _positive(spec.rpm, "rpm")
    v_inf = _non_negative(spec.freestream_velocity_m_s, "freestream_velocity_m_s")
    rho = _positive(spec.air_density_kg_m3, "air_density_kg_m3")
    a_snd = _positive(spec.speed_of_sound_m_s, "speed_of_sound_m_s")
    rho_blade = _positive(spec.blade_density_kg_m3, "blade_density_kg_m3")
    cd0 = _positive(spec.cd0, "cd0")
    parse_naca4_code(spec.naca_code)
    return {
        "r_hub_mm": r_hub,
        "r_tip_mm": r_tip,
        "c_root_mm": c_root,
        "c_tip_mm": c_tip,
        "rpm": rpm,
        "v_inf": v_inf,
        "rho": rho,
        "a_snd": a_snd,
        "rho_blade": rho_blade,
        "cd0": cd0,
    }


def _station_chord_pitch(
    r_mm: float,
    r_hub_mm: float,
    r_tip_mm: float,
    c_root_mm: float,
    c_tip_mm: float,
    root_pitch_deg: float,
    tip_pitch_deg: float,
) -> tuple[float, float]:
    frac = (r_mm - r_hub_mm) / (r_tip_mm - r_hub_mm)
    chord_mm = c_root_mm + frac * (c_tip_mm - c_root_mm)
    pitch_deg = root_pitch_deg + frac * (tip_pitch_deg - root_pitch_deg)
    return chord_mm, pitch_deg


def analyze_propeller_bem(spec: PropellerBladeSpec) -> PropellerBEMResult:
    """Run Blade Element Momentum (BEM) strip analysis on the rotor blade."""
    d = _validate_spec(spec)
    r_hub_m = d["r_hub_mm"] * 1e-3
    r_tip_m = d["r_tip_mm"] * 1e-3
    omega = d["rpm"] * 2.0 * math.pi / 60.0
    n_rps = d["rpm"] / 60.0
    diam_m = 2.0 * r_tip_m
    v_inf = d["v_inf"]
    rho = d["rho"]
    b_cnt = spec.num_blades

    camber, _pos, _thick = parse_naca4_code(spec.naca_code)
    alpha_l0_rad = -2.0 * camber
    unit_area = airfoil_unit_area(generate_naca4_coordinates(spec.naca_code, n_points_per_surface=24))

    edges = np.linspace(r_hub_m, r_tip_m, spec.n_stations + 1, dtype=np.float64)
    mids = 0.5 * (edges[:-1] + edges[1:])
    dr = edges[1:] - edges[:-1]

    stations: list[BladeStationResult] = []
    thrust_total = 0.0
    torque_total = 0.0
    centrifugal_n = 0.0
    blade_vol_m3 = 0.0

    for idx, r_m in enumerate(mids):
        r_mm = float(r_m * 1e3)
        chord_mm, pitch_deg = _station_chord_pitch(
            r_mm, d["r_hub_mm"], d["r_tip_mm"], d["c_root_mm"], d["c_tip_mm"],
            spec.root_pitch_deg, spec.tip_pitch_deg,
        )
        c_m = chord_mm * 1e-3
        theta_rad = math.radians(pitch_deg)
        solidity = (b_cnt * c_m) / (2.0 * math.pi * r_m)

        # Iterative BEM axial & angular induction
        v_a_eff = max(v_inf, 0.05 * omega * r_tip_m)
        a_ind = 0.05
        ap_ind = 0.01
        phi = math.atan2(v_a_eff, omega * r_m)
        cl = 0.0
        cd = d["cd0"]

        for _ in range(25):
            v_ax = v_inf * (1.0 + a_ind) if v_inf > 0.0 else v_a_eff * (1.0 + a_ind)
            v_tan = max(omega * r_m * (1.0 - ap_ind), 1e-6)
            phi = math.atan2(v_ax, v_tan)
            alpha = theta_rad - phi
            cl = max(-1.3, min(1.45, 2.0 * math.pi * (alpha - alpha_l0_rad)))
            cd = d["cd0"] + 0.015 * (cl * cl)

            sin_p = max(math.sin(phi), 1e-4)
            cos_p = max(math.cos(phi), 1e-4)
            f_tip = 0.5 * b_cnt * (r_tip_m - r_m) / (r_m * sin_p)
            prandtl = (2.0 / math.pi) * math.acos(min(1.0, math.exp(-min(f_tip, 30.0))))
            prandtl = max(prandtl, 0.05)

            cn = cl * cos_p - cd * sin_p
            ct_loc = cl * sin_p + cd * cos_p
            k_ax = (solidity * cn) / (4.0 * prandtl * sin_p * sin_p)
            k_ang = (solidity * ct_loc) / (4.0 * prandtl * sin_p * cos_p)

            a_new = max(-0.25, min(0.6, k_ax / max(1.0 - k_ax, 0.25)))
            ap_new = max(-0.2, min(0.4, k_ang / max(1.0 + k_ang, 0.25)))
            if abs(a_new - a_ind) < 1e-5 and abs(ap_new - ap_ind) < 1e-5:
                a_ind, ap_ind = a_new, ap_new
                break
            a_ind = 0.5 * a_ind + 0.5 * a_new
            ap_ind = 0.5 * ap_ind + 0.5 * ap_new

        v_ax = v_inf * (1.0 + a_ind) if v_inf > 0.0 else v_a_eff * (1.0 + a_ind)
        v_tan = max(omega * r_m * (1.0 - ap_ind), 1e-6)
        w_sq = v_ax * v_ax + v_tan * v_tan
        q_dyn = 0.5 * rho * w_sq
        dt_dr = q_dyn * c_m * (cl * math.cos(phi) - cd * math.sin(phi))
        dq_dr = q_dyn * c_m * r_m * (cl * math.sin(phi) + cd * math.cos(phi))

        dr_i = float(dr[idx])
        thrust_total += b_cnt * dt_dr * dr_i
        torque_total += b_cnt * dq_dr * dr_i

        sec_area_m2 = unit_area * (c_m * c_m)
        blade_vol_m3 += sec_area_m2 * dr_i
        centrifugal_n += d["rho_blade"] * sec_area_m2 * dr_i * (omega * omega) * float(r_m)

        stations.append(
            BladeStationResult(
                radius_mm=r_mm,
                chord_mm=chord_mm,
                pitch_deg=pitch_deg,
                inflow_angle_deg=math.degrees(phi),
                alpha_deg=pitch_deg - math.degrees(phi),
                cl=cl,
                cd=cd,
                dt_dr_n_per_m=dt_dr,
                dq_dr_nm_per_m=dq_dr,
            )
        )

    shaft_power_w = torque_total * omega
    advance_j = v_inf / (n_rps * diam_m)
    ct = thrust_total / (rho * (n_rps ** 2) * (diam_m ** 4))
    cp = shaft_power_w / (rho * (n_rps ** 3) * (diam_m ** 5))
    eta = (thrust_total * v_inf) / shaft_power_w if (v_inf > 0.0 and shaft_power_w > 0.0) else 0.0
    tip_speed = math.hypot(omega * r_tip_m, v_inf)
    tip_mach = tip_speed / d["a_snd"]

    return PropellerBEMResult(
        naca_code=spec.naca_code,
        num_blades=b_cnt,
        hub_radius_mm=d["r_hub_mm"],
        tip_radius_mm=d["r_tip_mm"],
        diameter_mm=2.0 * d["r_tip_mm"],
        rpm=d["rpm"],
        freestream_velocity_m_s=v_inf,
        advance_ratio_j=advance_j,
        thrust_n=thrust_total,
        torque_nm=torque_total,
        shaft_power_w=shaft_power_w,
        ct=ct,
        cp=cp,
        propulsive_efficiency=eta,
        tip_speed_m_s=tip_speed,
        tip_mach=tip_mach,
        centrifugal_root_force_n=centrifugal_n,
        blade_volume_est_mm3=blade_vol_m3 * 1e9,
        stations=tuple(stations),
    )


@dataclass(frozen=True)
class OCCPropellerBladeResult:
    """Result of lazy OCC B-Rep twisted propeller blade loft."""

    shape: Any
    valid: bool
    n_loft_stations: int
    solid_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    bem_result: PropellerBEMResult
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "n_loft_stations": self.n_loft_stations,
            "solid_volume_mm3": self.solid_volume_mm3,
            "bbox_mm": list(self.bbox_mm),
            "step_path": self.step_path,
            "bem_result": self.bem_result.to_dict(),
        }


def build_propeller_blade_occ(
    spec: PropellerBladeSpec,
    *,
    n_loft_stations: int = 6,
    n_points_per_surface: int = 20,
    step_out: str | Path | None = None,
) -> OCCPropellerBladeResult:
    """Build a multi-station twisted NACA airfoil solid blade via OCC ThruSections."""
    if isinstance(n_loft_stations, bool) or not isinstance(n_loft_stations, int) or n_loft_stations < 2:
        raise ValueError(f"n_loft_stations must be an int >= 2, got {n_loft_stations!r}")
    bem = analyze_propeller_bem(spec)
    d = _validate_spec(spec)
    coords = generate_naca4_coordinates(spec.naca_code, n_points_per_surface=n_points_per_surface, closed_te=True)

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    loft = BRepOffsetAPI_ThruSections(True, True)
    radii = np.linspace(d["r_hub_mm"], d["r_tip_mm"], n_loft_stations, dtype=np.float64)
    for r_val in radii:
        r_mm = float(r_val)
        chord_mm, pitch_deg = _station_chord_pitch(
            r_mm, d["r_hub_mm"], d["r_tip_mm"], d["c_root_mm"], d["c_tip_mm"],
            spec.root_pitch_deg, spec.tip_pitch_deg,
        )
        ang = math.radians(pitch_deg)
        cos_a, sin_a = math.cos(ang), math.sin(ang)
        poly = BRepBuilderAPI_MakePolygon()
        for xu, yu in coords[:-1]:
            xc = (xu - 0.25) * chord_mm
            yc = yu * chord_mm
            xr = xc * cos_a - yc * sin_a
            yr = xc * sin_a + yc * cos_a
            poly.Add(gp_Pnt(xr, yr, r_mm))
        poly.Close()
        loft.AddWire(poly.Wire())

    loft.Build()
    if not loft.IsDone():
        raise RuntimeError("BRepOffsetAPI_ThruSections failed to build propeller blade solid")
    shape = loft.Shape()
    valid = bool(BRepCheck_Analyzer(shape).IsValid())

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol_mm3 = float(props.Mass())

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    bbox = tuple(float(v) for v in box.Get())

    written_step: str | None = None
    if step_out is not None:
        out_path = Path(step_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        writer = STEPControl_Writer()
        writer.Transfer(shape, STEPControl_AsIs)
        status = writer.Write(str(out_path))
        if status != IFSelect_RetDone:
            raise RuntimeError(f"STEP export failed with status {status}")
        written_step = str(out_path)

    return OCCPropellerBladeResult(
        shape=shape,
        valid=valid,
        n_loft_stations=n_loft_stations,
        solid_volume_mm3=vol_mm3,
        bbox_mm=bbox,
        bem_result=bem,
        step_path=written_step,
    )
