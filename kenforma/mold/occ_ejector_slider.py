"""Injection-mold slider, angled lifter, and ejector-pin sizing + OCC B-Rep builder.

Pure-Python engineering sizing:
- Undercut slider stroke & horn-pin kinematics (cam force, lock-block heel load,
  wear-plate contact pressure).
- Angled lifter stroke, cantilever rod deflection, and bending stress.
- Ejector-pin thermal-shrinkage friction ejection force, Euler buckling safety
  factor, and symmetric layout coordinates.

OCC B-Rep builder (``build_mold_slider_assembly_occ``, lazy OCC imports only):
- Builds a ``BRepCheck_Analyzer``-valid compound containing the parametric slider
  block, tilted horn-pin cylinder, lock-wedge heel block, and ejector-pin array.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _length_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 10 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {mag!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0, got {mag}.')
    else:
        if mag <= 0.0:
            raise ValueError(f'{name} must be > 0, got {mag}.')
    return mag


def _pos_float(val: Any, name: str) -> float:
    fval = float(val)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return fval


@dataclass(frozen=True)
class SliderMechanismResult:
    """Kinematic and structural sizing of an injection-mold side-action slider."""

    undercut_depth_mm: float
    required_stroke_mm: float
    horn_pin_angle_deg: float
    mold_opening_travel_mm: float
    horn_pin_length_mm: float
    cavity_thrust_n: float
    lock_block_heel_load_n: float
    cam_opening_force_n: float
    wear_plate_contact_pressure_mpa: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'undercut_depth_mm': round(self.undercut_depth_mm, 4),
            'required_stroke_mm': round(self.required_stroke_mm, 4),
            'horn_pin_angle_deg': round(self.horn_pin_angle_deg, 4),
            'mold_opening_travel_mm': round(self.mold_opening_travel_mm, 4),
            'horn_pin_length_mm': round(self.horn_pin_length_mm, 4),
            'cavity_thrust_n': round(self.cavity_thrust_n, 4),
            'lock_block_heel_load_n': round(self.lock_block_heel_load_n, 4),
            'cam_opening_force_n': round(self.cam_opening_force_n, 4),
            'wear_plate_contact_pressure_mpa': round(self.wear_plate_contact_pressure_mpa, 4),
        }


@dataclass(frozen=True)
class LifterMechanismResult:
    """Kinematic and cantilever-deflection sizing of an internal angled lifter."""

    undercut_depth_mm: float
    required_lateral_stroke_mm: float
    lifter_angle_deg: float
    ejection_stroke_mm: float
    tip_deflection_mm: float
    max_bending_stress_mpa: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'undercut_depth_mm': round(self.undercut_depth_mm, 4),
            'required_lateral_stroke_mm': round(self.required_lateral_stroke_mm, 4),
            'lifter_angle_deg': round(self.lifter_angle_deg, 4),
            'ejection_stroke_mm': round(self.ejection_stroke_mm, 4),
            'tip_deflection_mm': round(self.tip_deflection_mm, 6),
            'max_bending_stress_mpa': round(self.max_bending_stress_mpa, 4),
        }


@dataclass(frozen=True)
class EjectorSystemResult:
    """Thermal-shrinkage ejection force, pin Euler buckling, and layout coordinates."""

    contact_pressure_mpa: float
    total_ejection_force_n: float
    n_pins: int
    load_per_pin_n: float
    pin_critical_buckling_n: float
    buckling_safety_factor: float
    passes_buckling: bool
    pin_coordinates_mm: tuple[tuple[float, float], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'contact_pressure_mpa': round(self.contact_pressure_mpa, 4),
            'total_ejection_force_n': round(self.total_ejection_force_n, 4),
            'n_pins': self.n_pins,
            'load_per_pin_n': round(self.load_per_pin_n, 4),
            'pin_critical_buckling_n': round(self.pin_critical_buckling_n, 4),
            'buckling_safety_factor': round(self.buckling_safety_factor, 4),
            'passes_buckling': self.passes_buckling,
            'pin_coordinates_mm': [[round(x, 4), round(y, 4)] for x, y in self.pin_coordinates_mm],
        }


@dataclass(frozen=True)
class OCCMoldSliderAssemblyResult:
    """OCC B-Rep compound of slider, horn-pin, lock wedge, and ejector-pin array."""

    compound: Any
    valid: bool
    part_count: int
    total_volume_mm3: float
    slider_result: SliderMechanismResult
    ejector_result: EjectorSystemResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'valid': self.valid,
            'part_count': self.part_count,
            'total_volume_mm3': round(self.total_volume_mm3, 4),
            'slider_result': self.slider_result.to_dict(),
            'ejector_result': self.ejector_result.to_dict(),
        }


def size_mold_slider(
    undercut_depth: Any,
    safety_margin: Any = 3.0 * mm,
    horn_pin_angle_deg: float = 18.0,
    cavity_pressure_mpa: float = 45.0,
    projected_slider_area_mm2: float = 1200.0,
    friction_coeff: float = 0.15,
    wear_plate_area_mm2: float = 1800.0,
    lock_wedge_angle_deg: float = 20.0,
) -> SliderMechanismResult:
    """Size an injection-mold side-action slider and angled horn-pin mechanism."""
    uc_mm = _length_mm(undercut_depth, 'undercut_depth')
    margin_mm = _length_mm(safety_margin, 'safety_margin', allow_zero=True)
    alpha_deg = _pos_float(horn_pin_angle_deg, 'horn_pin_angle_deg')
    if alpha_deg < 5.0 or alpha_deg > 25.0:
        raise ValueError(f'horn_pin_angle_deg must be in [5, 25] deg to avoid binding, got {alpha_deg}.')
    beta_deg = _pos_float(lock_wedge_angle_deg, 'lock_wedge_angle_deg')
    if beta_deg < 5.0 or beta_deg > 30.0:
        raise ValueError(f'lock_wedge_angle_deg must be in [5, 30] deg, got {beta_deg}.')
    p_cav = _pos_float(cavity_pressure_mpa, 'cavity_pressure_mpa')
    area_proj = _pos_float(projected_slider_area_mm2, 'projected_slider_area_mm2')
    mu = _pos_float(friction_coeff, 'friction_coeff')
    area_wear = _pos_float(wear_plate_area_mm2, 'wear_plate_area_mm2')

    alpha = math.radians(alpha_deg)
    beta = math.radians(beta_deg)
    denom = math.cos(alpha) - mu * math.sin(alpha)
    if denom <= 1e-6:
        raise ValueError('Horn-pin angle and friction coefficient cause self-locking.')

    stroke_mm = uc_mm + margin_mm
    opening_mm = stroke_mm / math.tan(alpha)
    horn_len_mm = (stroke_mm / math.sin(alpha)) + 15.0
    cavity_thrust_n = p_cav * area_proj
    heel_load_n = cavity_thrust_n / math.cos(beta)
    # Residual mold-opening sliding drag modeled as mu * 0.15 * cavity_thrust_n
    drag_n = mu * 0.15 * cavity_thrust_n
    cam_force_n = drag_n / denom
    wear_pressure_mpa = heel_load_n / area_wear

    return SliderMechanismResult(
        undercut_depth_mm=uc_mm,
        required_stroke_mm=stroke_mm,
        horn_pin_angle_deg=alpha_deg,
        mold_opening_travel_mm=opening_mm,
        horn_pin_length_mm=horn_len_mm,
        cavity_thrust_n=cavity_thrust_n,
        lock_block_heel_load_n=heel_load_n,
        cam_opening_force_n=cam_force_n,
        wear_plate_contact_pressure_mpa=wear_pressure_mpa,
    )


def size_angled_lifter(
    undercut_depth: Any,
    safety_margin: Any = 2.0 * mm,
    lifter_angle_deg: float = 12.0,
    rod_diameter: Any = 12.0 * mm,
    unsupported_length: Any = 120.0 * mm,
    lateral_load_n: float = 250.0,
    elastic_modulus_gpa: float = 207.0,
) -> LifterMechanismResult:
    """Size an internal angled lifter stroke and cantilever rod deflection."""
    uc_mm = _length_mm(undercut_depth, 'undercut_depth')
    margin_mm = _length_mm(safety_margin, 'safety_margin', allow_zero=True)
    theta_deg = _pos_float(lifter_angle_deg, 'lifter_angle_deg')
    if theta_deg < 3.0 or theta_deg > 20.0:
        raise ValueError(f'lifter_angle_deg must be in [3, 20] deg, got {theta_deg}.')
    d_mm = _length_mm(rod_diameter, 'rod_diameter')
    l_mm = _length_mm(unsupported_length, 'unsupported_length')
    load_n = _pos_float(lateral_load_n, 'lateral_load_n')
    e_mpa = _pos_float(elastic_modulus_gpa, 'elastic_modulus_gpa') * 1000.0

    stroke_mm = uc_mm + margin_mm
    eject_stroke_mm = stroke_mm / math.tan(math.radians(theta_deg))
    i_mm4 = math.pi * (d_mm ** 4) / 64.0
    tip_defl_mm = (load_n * (l_mm ** 3)) / (3.0 * e_mpa * i_mm4)
    max_stress_mpa = (load_n * l_mm * (0.5 * d_mm)) / i_mm4

    return LifterMechanismResult(
        undercut_depth_mm=uc_mm,
        required_lateral_stroke_mm=stroke_mm,
        lifter_angle_deg=theta_deg,
        ejection_stroke_mm=eject_stroke_mm,
        tip_deflection_mm=tip_defl_mm,
        max_bending_stress_mpa=max_stress_mpa,
    )


def _generate_pin_coordinates(n_pins: int, span_x_mm: float, span_y_mm: float) -> tuple[tuple[float, float], ...]:
    if n_pins == 1:
        return ((0.0, 0.0),)
    if n_pins == 2:
        return ((-0.5 * span_x_mm, 0.0), (0.5 * span_x_mm, 0.0))
    if n_pins == 4:
        hx, hy = 0.5 * span_x_mm, 0.5 * span_y_mm
        return ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))
    coords = []
    rx, ry = 0.5 * span_x_mm, 0.5 * span_y_mm
    for k in range(n_pins):
        ang = 2.0 * math.pi * k / n_pins
        coords.append((rx * math.cos(ang), ry * math.sin(ang)))
    return tuple(coords)


def size_ejector_pin_system(
    core_perimeter: Any,
    core_depth: Any,
    wall_thickness: Any,
    elastic_modulus_gpa: float = 2.4,
    poisson_ratio: float = 0.38,
    thermal_shrinkage: float = 0.006,
    friction_coeff: float = 0.25,
    pin_diameter: Any = 6.0 * mm,
    pin_length: Any = 150.0 * mm,
    n_pins: int = 4,
    pin_modulus_gpa: float = 207.0,
    plate_span_x: Any = 80.0 * mm,
    plate_span_y: Any = 60.0 * mm,
) -> EjectorSystemResult:
    """Size ejector pins via thermal-shrinkage friction and guided Euler buckling."""
    perim_mm = _length_mm(core_perimeter, 'core_perimeter')
    depth_mm = _length_mm(core_depth, 'core_depth')
    wall_mm = _length_mm(wall_thickness, 'wall_thickness')
    pin_d_mm = _length_mm(pin_diameter, 'pin_diameter')
    pin_l_mm = _length_mm(pin_length, 'pin_length')
    sx_mm = _length_mm(plate_span_x, 'plate_span_x')
    sy_mm = _length_mm(plate_span_y, 'plate_span_y')

    e_poly_mpa = _pos_float(elastic_modulus_gpa, 'elastic_modulus_gpa') * 1000.0
    nu = float(poisson_ratio)
    if not math.isfinite(nu) or nu <= 0.0 or nu >= 0.5:
        raise ValueError(f'poisson_ratio must be in (0, 0.5), got {poisson_ratio!r}.')
    shrink = _pos_float(thermal_shrinkage, 'thermal_shrinkage')
    mu = _pos_float(friction_coeff, 'friction_coeff')
    n = int(n_pins)
    if n < 1:
        raise ValueError(f'n_pins must be >= 1, got {n_pins!r}.')
    e_pin_mpa = _pos_float(pin_modulus_gpa, 'pin_modulus_gpa') * 1000.0

    r_eff_mm = perim_mm / (2.0 * math.pi)
    p_contact_mpa = (e_poly_mpa * shrink * wall_mm) / (r_eff_mm * (1.0 - nu))
    eject_force_n = mu * p_contact_mpa * perim_mm * depth_mm
    load_per_pin_n = eject_force_n / n

    i_pin_mm4 = math.pi * (pin_d_mm ** 4) / 64.0
    l_eff_mm = 0.7 * pin_l_mm
    p_cr_n = (math.pi ** 2) * e_pin_mpa * i_pin_mm4 / (l_eff_mm ** 2)
    sf = p_cr_n / load_per_pin_n
    coords = _generate_pin_coordinates(n, sx_mm, sy_mm)

    return EjectorSystemResult(
        contact_pressure_mpa=p_contact_mpa,
        total_ejection_force_n=eject_force_n,
        n_pins=n,
        load_per_pin_n=load_per_pin_n,
        pin_critical_buckling_n=p_cr_n,
        buckling_safety_factor=sf,
        passes_buckling=sf >= 2.0,
        pin_coordinates_mm=coords,
    )


def build_mold_slider_assembly_occ(
    undercut_depth: Any = 8.0 * mm,
    horn_pin_angle_deg: float = 18.0,
    horn_pin_diameter: Any = 12.0 * mm,
    slider_dims_mm: tuple[float, float, float] = (45.0, 50.0, 35.0),
    pin_diameter: Any = 6.0 * mm,
    pin_length: Any = 80.0 * mm,
    n_pins: int = 4,
    plate_span_x: Any = 70.0 * mm,
    plate_span_y: Any = 50.0 * mm,
) -> OCCMoldSliderAssemblyResult:
    """Build a valid OCC B-Rep compound of slider block, horn-pin, lock wedge, and ejector pins."""
    horn_d_mm = _length_mm(horn_pin_diameter, 'horn_pin_diameter')
    pin_d_mm = _length_mm(pin_diameter, 'pin_diameter')
    pin_l_mm = _length_mm(pin_length, 'pin_length')
    sw, sl, sh = (float(slider_dims_mm[0]), float(slider_dims_mm[1]), float(slider_dims_mm[2]))
    if sw <= 0.0 or sl <= 0.0 or sh <= 0.0:
        raise ValueError('slider_dims_mm must contain 3 positive numbers.')

    slider_res = size_mold_slider(undercut_depth=undercut_depth, horn_pin_angle_deg=horn_pin_angle_deg)
    ejector_res = size_ejector_pin_system(
        core_perimeter=180.0 * mm,
        core_depth=35.0 * mm,
        wall_thickness=2.5 * mm,
        pin_diameter=pin_diameter,
        pin_length=pin_length,
        n_pins=n_pins,
        plate_span_x=plate_span_x,
        plate_span_y=plate_span_y,
    )

    # Lazy OCC imports — never imported at module load time.
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeWedge
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)

    # 1. Slider block positioned on +X side of cavity
    slider_x0 = 40.0
    slider_box = BRepPrimAPI_MakeBox(
        gp_Pnt(slider_x0, -0.5 * sl, 0.0),
        gp_Pnt(slider_x0 + sw, 0.5 * sl, sh),
    ).Shape()
    builder.Add(compound, slider_box)

    # 2. Angled horn-pin cylinder tilted by horn_pin_angle_deg in XZ plane
    alpha = math.radians(slider_res.horn_pin_angle_deg)
    horn_ax2 = gp_Ax2(
        gp_Pnt(slider_x0 + 0.5 * sw, 0.0, sh + 5.0),
        gp_Dir(math.sin(alpha), 0.0, math.cos(alpha)),
    )
    horn_pin = BRepPrimAPI_MakeCylinder(horn_ax2, 0.5 * horn_d_mm, slider_res.horn_pin_length_mm).Shape()
    builder.Add(compound, horn_pin)

    # 3. Lock wedge heel block behind the slider (+X)
    wedge_ax2 = gp_Ax2(gp_Pnt(slider_x0 + sw + 2.0, -0.5 * sl, 0.0), gp_Dir(0.0, 0.0, 1.0))
    lock_wedge = BRepPrimAPI_MakeWedge(wedge_ax2, 22.0, sl, sh, 12.0).Shape()
    builder.Add(compound, lock_wedge)

    # 4. Ejector-pin array below the cavity (-Z -> 0)
    for px, py in ejector_res.pin_coordinates_mm:
        pin_ax2 = gp_Ax2(gp_Pnt(px, py, -pin_l_mm), gp_Dir(0.0, 0.0, 1.0))
        pin_solid = BRepPrimAPI_MakeCylinder(pin_ax2, 0.5 * pin_d_mm, pin_l_mm).Shape()
        builder.Add(compound, pin_solid)

    valid = bool(BRepCheck_Analyzer(compound).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(compound, props)
    total_vol = float(props.Mass())

    return OCCMoldSliderAssemblyResult(
        compound=compound,
        valid=valid,
        part_count=3 + ejector_res.n_pins,
        total_volume_mm3=total_vol,
        slider_result=slider_res,
        ejector_result=ejector_res,
    )
