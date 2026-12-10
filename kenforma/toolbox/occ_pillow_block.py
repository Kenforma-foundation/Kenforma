"""Bearing housing & pillow-block engineering sizing and OCC B-Rep assembly builder.

Pure-Python sizing:
- Bearing OD / housing bore fit clearance/interference check.
- Radial + axial load transfer to baseplate mounting bolts (tension & prying).
- Housing wall hoop + curved-ring bending stress & yield safety factor.
- Convective thermal dissipation of bearing friction power loss.

OCC B-Rep builder (``build_pillow_block_occ``, lazy OCC imports only):
- Builds a single ``BRepCheck_Analyzer``-valid solid pillow block: base flange
  with mounting bolt holes, arched pedestal housing, and precision through-bore.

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
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 52 * mm), got {type(val).__name__}.')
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


def _pos_float(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if fval < 0.0:
            raise ValueError(f'{name} must be >= 0, got {val!r}.')
    else:
        if fval <= 0.0:
            raise ValueError(f'{name} must be > 0, got {val!r}.')
    return fval


@dataclass(frozen=True)
class PillowBlockResult:
    """Structural, fit, bolt-prying, and thermal sizing of a pillow-block bearing housing."""

    fit_class: str
    min_clearance_um: float
    max_clearance_um: float
    wall_thickness_mm: float
    housing_peak_stress_mpa: float
    housing_safety_factor: float
    bolt_load_with_prying_n: float
    bolt_stress_mpa: float
    bolt_safety_factor: float
    friction_power_w: float
    steady_housing_temp_c: float
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'fit_class': self.fit_class,
            'min_clearance_um': round(self.min_clearance_um, 4),
            'max_clearance_um': round(self.max_clearance_um, 4),
            'wall_thickness_mm': round(self.wall_thickness_mm, 4),
            'housing_peak_stress_mpa': round(self.housing_peak_stress_mpa, 4),
            'housing_safety_factor': round(self.housing_safety_factor, 4),
            'bolt_load_with_prying_n': round(self.bolt_load_with_prying_n, 4),
            'bolt_stress_mpa': round(self.bolt_stress_mpa, 4),
            'bolt_safety_factor': round(self.bolt_safety_factor, 4),
            'friction_power_w': round(self.friction_power_w, 4),
            'steady_housing_temp_c': round(self.steady_housing_temp_c, 4),
            'passes_design': self.passes_design,
        }


@dataclass(frozen=True)
class OCCPillowBlockResult:
    """OCC B-Rep pillow-block solid coupled with engineering sizing."""

    shape: Any
    valid: bool
    solid_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    sizing_result: PillowBlockResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'valid': self.valid,
            'solid_volume_mm3': round(self.solid_volume_mm3, 4),
            'bbox_mm': [round(v, 4) for v in self.bbox_mm],
            'sizing_result': self.sizing_result.to_dict(),
        }


def size_pillow_block(
    bearing_od: Any,
    bearing_width: Any,
    shaft_height: Any,
    radial_load_n: float,
    axial_load_n: float = 0.0,
    shaft_rpm: float = 1500.0,
    housing_outer_radius: Any = None,
    base_length: Any = 150.0 * mm,
    base_width: Any = 45.0 * mm,
    base_thickness: Any = 16.0 * mm,
    bolt_spacing: Any = 115.0 * mm,
    bolt_diameter: Any = 12.0 * mm,
    housing_fit_tol_um: tuple[float, float] = (0.0, 30.0),
    bearing_od_tol_um: tuple[float, float] = (-12.0, 0.0),
    bearing_friction_coeff: float = 0.002,
    housing_yield_mpa: float = 250.0,
    bolt_proof_mpa: float = 600.0,
    h_conv_w_m2k: float = 18.0,
    ambient_temp_c: float = 25.0,
) -> PillowBlockResult:
    """Size a pillow-block bearing housing for fit, bolt prying, wall stress, and thermal rise."""
    od_mm = _length_mm(bearing_od, 'bearing_od')
    bw_mm = _length_mm(bearing_width, 'bearing_width')
    sh_mm = _length_mm(shaft_height, 'shaft_height')
    bl_mm = _length_mm(base_length, 'base_length')
    bwid_mm = _length_mm(base_width, 'base_width')
    bthk_mm = _length_mm(base_thickness, 'base_thickness')
    bsp_mm = _length_mm(bolt_spacing, 'bolt_spacing')
    bdia_mm = _length_mm(bolt_diameter, 'bolt_diameter')

    r_out_mm = (0.5 * od_mm + 14.0) if housing_outer_radius is None else _length_mm(housing_outer_radius, 'housing_outer_radius')
    wall_mm = r_out_mm - 0.5 * od_mm
    if wall_mm <= 0.0:
        raise ValueError(f'housing_outer_radius ({r_out_mm} mm) must exceed bearing_od / 2 ({0.5 * od_mm} mm).')
    if sh_mm <= bthk_mm + 0.5 * od_mm:
        raise ValueError('shaft_height must clear base_thickness + bearing_od / 2.')
    if bsp_mm >= bl_mm - bdia_mm:
        raise ValueError('bolt_spacing must fit inside base_length with edge margin.')

    f_rad = _pos_float(radial_load_n, 'radial_load_n')
    f_ax = _pos_float(axial_load_n, 'axial_load_n', allow_zero=True)
    rpm = _pos_float(shaft_rpm, 'shaft_rpm', allow_zero=True)
    mu_b = _pos_float(bearing_friction_coeff, 'bearing_friction_coeff')
    sy_h = _pos_float(housing_yield_mpa, 'housing_yield_mpa')
    sp_b = _pos_float(bolt_proof_mpa, 'bolt_proof_mpa')
    h_conv = _pos_float(h_conv_w_m2k, 'h_conv_w_m2k')

    # 1. Housing bore / bearing OD fit check
    h_lo, h_hi = float(housing_fit_tol_um[0]), float(housing_fit_tol_um[1])
    b_lo, b_hi = float(bearing_od_tol_um[0]), float(bearing_od_tol_um[1])
    if h_hi < h_lo or b_hi < b_lo:
        raise ValueError('Tolerance tuples must be ordered (min_um, max_um).')
    min_clr_um = h_lo - b_hi
    max_clr_um = h_hi - b_lo
    if min_clr_um >= 0.0:
        fit_class = 'clearance'
    elif max_clr_um <= 0.0:
        fit_class = 'interference'
    else:
        fit_class = 'transition'

    # 2. Mounting bolt load transfer + flange prying amplification
    f_bolt_direct = (0.5 * f_rad) + (f_ax * sh_mm / bsp_mm)
    prying_factor = 1.15 if bthk_mm < 1.5 * bdia_mm else 1.05
    f_bolt_prying = prying_factor * f_bolt_direct
    a_tensile_mm2 = 0.25 * math.pi * ((0.85 * bdia_mm) ** 2)
    bolt_stress = f_bolt_prying / a_tensile_mm2
    bolt_sf = sp_b / bolt_stress

    # 3. Housing ring hoop + curved-beam bending stress
    r_mean_mm = 0.5 * od_mm + 0.5 * wall_mm
    sigma_hoop = f_rad / (2.0 * wall_mm * bw_mm)
    z_sec_mm3 = bw_mm * (wall_mm ** 2) / 6.0
    sigma_bend = (0.318 * f_rad * r_mean_mm) / z_sec_mm3
    peak_stress = sigma_hoop + sigma_bend
    housing_sf = sy_h / peak_stress

    # 4. Convective thermal dissipation of bearing friction losses
    omega = 2.0 * math.pi * rpm / 60.0
    r_pitch_m = 0.35 * od_mm * 1e-3
    q_fric_w = mu_b * (f_rad + 0.5 * f_ax) * r_pitch_m * omega
    a_conv_mm2 = (bl_mm * bwid_mm) + 2.0 * (bl_mm + bwid_mm) * bthk_mm + (math.pi * r_out_mm * bw_mm) + 2.0 * (r_out_mm * sh_mm)
    temp_rise_c = q_fric_w / (h_conv * a_conv_mm2 * 1e-6)
    steady_temp_c = float(ambient_temp_c) + temp_rise_c

    passes = (housing_sf >= 2.0) and (bolt_sf >= 2.0) and (steady_temp_c <= 85.0)
    return PillowBlockResult(
        fit_class=fit_class,
        min_clearance_um=min_clr_um,
        max_clearance_um=max_clr_um,
        wall_thickness_mm=wall_mm,
        housing_peak_stress_mpa=peak_stress,
        housing_safety_factor=housing_sf,
        bolt_load_with_prying_n=f_bolt_prying,
        bolt_stress_mpa=bolt_stress,
        bolt_safety_factor=bolt_sf,
        friction_power_w=q_fric_w,
        steady_housing_temp_c=steady_temp_c,
        passes_design=passes,
    )


def build_pillow_block_occ(
    bearing_od: Any = 52.0 * mm,
    bearing_width: Any = 22.0 * mm,
    shaft_height: Any = 50.0 * mm,
    radial_load_n: float = 4000.0,
    axial_load_n: float = 500.0,
    shaft_rpm: float = 1500.0,
    housing_outer_radius: Any = None,
    base_length: Any = 150.0 * mm,
    base_width: Any = 42.0 * mm,
    base_thickness: Any = 16.0 * mm,
    bolt_spacing: Any = 115.0 * mm,
    bolt_diameter: Any = 12.0 * mm,
) -> OCCPillowBlockResult:
    """Build a valid OCC B-Rep pillow-block bearing housing solid and size it."""
    sizing = size_pillow_block(
        bearing_od=bearing_od,
        bearing_width=bearing_width,
        shaft_height=shaft_height,
        radial_load_n=radial_load_n,
        axial_load_n=axial_load_n,
        shaft_rpm=shaft_rpm,
        housing_outer_radius=housing_outer_radius,
        base_length=base_length,
        base_width=base_width,
        base_thickness=base_thickness,
        bolt_spacing=bolt_spacing,
        bolt_diameter=bolt_diameter,
    )
    od_mm = _length_mm(bearing_od, 'bearing_od')
    bw_mm = _length_mm(bearing_width, 'bearing_width')
    sh_mm = _length_mm(shaft_height, 'shaft_height')
    bl_mm = _length_mm(base_length, 'base_length')
    bwid_mm = _length_mm(base_width, 'base_width')
    bthk_mm = _length_mm(base_thickness, 'base_thickness')
    bsp_mm = _length_mm(bolt_spacing, 'bolt_spacing')
    bdia_mm = _length_mm(bolt_diameter, 'bolt_diameter')
    r_out_mm = 0.5 * od_mm + sizing.wall_thickness_mm
    housing_w = max(bw_mm, min(bwid_mm, bw_mm + 6.0))
    if bsp_mm - bdia_mm <= 2.0 * r_out_mm + 2.0:
        raise ValueError('bolt_spacing must clear the housing outer pedestal width.')

    # Lazy OCC imports — never imported at module load time.
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    # 1. Base mounting flange
    base = BRepPrimAPI_MakeBox(
        gp_Pnt(-0.5 * bl_mm, -0.5 * bwid_mm, 0.0),
        gp_Pnt(0.5 * bl_mm, 0.5 * bwid_mm, bthk_mm),
    ).Shape()

    # 2. Pedestal + cylindrical arch housing
    pedestal = BRepPrimAPI_MakeBox(
        gp_Pnt(-r_out_mm, -0.5 * housing_w, bthk_mm),
        gp_Pnt(r_out_mm, 0.5 * housing_w, sh_mm),
    ).Shape()
    arch_ax2 = gp_Ax2(gp_Pnt(0.0, -0.5 * housing_w, sh_mm), gp_Dir(0.0, 1.0, 0.0))
    arch = BRepPrimAPI_MakeCylinder(arch_ax2, r_out_mm, housing_w).Shape()

    body = BRepAlgoAPI_Fuse(base, pedestal).Shape()
    body = BRepAlgoAPI_Fuse(body, arch).Shape()

    # 3. Precision bearing bore through-cut
    bore_ax2 = gp_Ax2(gp_Pnt(0.0, -0.5 * housing_w - 2.0, sh_mm), gp_Dir(0.0, 1.0, 0.0))
    bore_cutter = BRepPrimAPI_MakeCylinder(bore_ax2, 0.5 * od_mm, housing_w + 4.0).Shape()
    body = BRepAlgoAPI_Cut(body, bore_cutter).Shape()

    # 4. Two baseplate mounting bolt clearance holes
    hole_r = 0.5 * bdia_mm + 0.5
    for sx in (-0.5 * bsp_mm, 0.5 * bsp_mm):
        h_ax2 = gp_Ax2(gp_Pnt(sx, 0.0, -2.0), gp_Dir(0.0, 0.0, 1.0))
        h_cyl = BRepPrimAPI_MakeCylinder(h_ax2, hole_r, bthk_mm + 4.0).Shape()
        body = BRepAlgoAPI_Cut(body, h_cyl).Shape()

    valid = bool(BRepCheck_Analyzer(body).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(body, props)
    vol = float(props.Mass())

    box = Bnd_Box()
    brepbndlib.Add(body, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    return OCCPillowBlockResult(
        shape=body,
        valid=valid,
        solid_volume_mm3=vol,
        bbox_mm=(float(xmin), float(ymin), float(zmin), float(xmax), float(ymax), float(zmax)),
        sizing_result=sizing,
    )
