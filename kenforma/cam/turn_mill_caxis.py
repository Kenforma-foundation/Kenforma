"""CAM v14: Turn-Mill Multi-Tasking (C-Axis Polar G12.1 & Cylindrical G07.1).

Pure Python + NumPy multi-tasking lathe/turn-mill CAM planner:
- Polar coordinate interpolation (G12.1 / G13.1) for milling regular polygons
  and parallel wrench flats on turned stock with exact X-C kinematics, peak
  C-axis angular rate, live-tool RPM/torque/power check & G-code emitter
- Cylindrical wrap interpolation (G07.1) mapping planar (Z, Y_unwrap) cam-slot
  and keyway toolpaths onto cylinder surface C = Y_unwrap / R with G-code
  emitter & cycle-time rollup

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import mm


def _length_mm(value: Any, name: str) -> float:
    """Validate a Pint length Quantity and return its magnitude in mm."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_mm) or val_mm <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val_mm}.')
    return val_mm


@dataclass(frozen=True)
class TurnMillMaterial:
    """Live-tooling milling parameters for turned bar stock."""

    name: str
    specific_cutting_force_mpa: float
    surface_speed_m_min: float
    chip_load_mm: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


TURNMILL_MATERIALS: dict[str, TurnMillMaterial] = {
    'al_6061_t6': TurnMillMaterial('Al 6061-T6', 750.0, 220.0, 0.060),
    'steel_1045': TurnMillMaterial('1045 Carbon Steel', 1900.0, 110.0, 0.045),
    'steel_4140': TurnMillMaterial('4140 Alloy Steel', 2200.0, 90.0, 0.040),
    'stainless_316': TurnMillMaterial('316 Stainless', 2450.0, 70.0, 0.035),
    'ti_6al_4v': TurnMillMaterial('Ti-6Al-4V', 2100.0, 45.0, 0.030),
    'brass_360': TurnMillMaterial('360 Brass', 700.0, 250.0, 0.070),
}


def _resolve_material(material: TurnMillMaterial | str) -> TurnMillMaterial:
    if isinstance(material, TurnMillMaterial):
        return material
    if isinstance(material, str):
        key = material.strip().lower()
        if key in TURNMILL_MATERIALS:
            return TURNMILL_MATERIALS[key]
        raise ValueError(
            f'Unknown material {material!r}. Available: {", ".join(sorted(TURNMILL_MATERIALS))}.'
        )
    raise TypeError(f'material must be TurnMillMaterial or str, got {type(material).__name__}.')


@dataclass(frozen=True)
class PolarPolygonSpec:
    """Turn-mill C-axis polar interpolation (G12.1) specification."""

    stock_diameter: Any
    across_flats: Any
    flat_length: Any
    cutter_diameter: Any
    n_sides: int = 6
    flutes: int = 4
    axial_passes: int = 1
    material: TurnMillMaterial | str = 'al_6061_t6'
    live_tool_max_rpm: float = 6000.0
    live_tool_max_power_kw: float = 3.7
    live_tool_max_torque_nm: float = 20.0
    max_c_axis_deg_s: float = 180.0


@dataclass(frozen=True)
class PolarPolygonResult:
    """G12.1/G13.1 polar interpolation kinematics, power & G-code plan."""

    material_name: str
    n_sides: int
    stock_diameter_mm: float
    across_flats_mm: float
    circumscribed_diameter_mm: float
    cutter_diameter_mm: float
    flat_length_mm: float
    radial_depth_max_mm: float
    cutter_path_inscribed_radius_mm: float
    live_tool_rpm: float
    feedrate_mm_min: float
    peak_c_axis_deg_s: float
    mrr_cm3_min: float
    cutting_power_kw: float
    cutting_torque_nm: float
    power_utilization_pct: float
    torque_utilization_pct: float
    is_within_live_tool_limits: bool
    physical_xc_waypoints: tuple[tuple[float, float], ...]
    estimated_cycle_time_s: float
    gcode_lines: tuple[str, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['physical_xc_waypoints'] = [list(pt) for pt in self.physical_xc_waypoints]
        data['gcode_lines'] = list(self.gcode_lines)
        data['warnings'] = list(self.warnings)
        return data


@dataclass(frozen=True)
class CylindricalWrapSpec:
    """Turn-mill C-axis cylindrical interpolation (G07.1) specification."""

    cylinder_diameter: Any
    cutter_diameter: Any
    slot_depth: Any
    planar_waypoints_mm: Sequence[tuple[float, float]]
    flutes: int = 3
    radial_passes: int = 1
    material: TurnMillMaterial | str = 'al_6061_t6'
    live_tool_max_rpm: float = 6000.0
    live_tool_max_power_kw: float = 3.7
    max_c_axis_deg_s: float = 180.0


@dataclass(frozen=True)
class CylindricalWrapResult:
    """G07.1 cylindrical wrap mapping, kinematics & G-code plan."""

    material_name: str
    cylinder_radius_mm: float
    slot_bottom_diameter_mm: float
    cutter_diameter_mm: float
    slot_depth_mm: float
    total_path_length_mm: float
    total_c_sweep_deg: float
    live_tool_rpm: float
    feedrate_mm_min: float
    peak_c_axis_deg_s: float
    cutting_power_kw: float
    is_within_limits: bool
    zc_waypoints: tuple[tuple[float, float], ...]
    estimated_cycle_time_s: float
    gcode_lines: tuple[str, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['zc_waypoints'] = [list(pt) for pt in self.zc_waypoints]
        data['gcode_lines'] = list(self.gcode_lines)
        data['warnings'] = list(self.warnings)
        return data


def plan_polar_polygon_milling(spec: PolarPolygonSpec) -> PolarPolygonResult:
    """Plan G12.1/G13.1 C-axis polar interpolation for polygon / wrench flats."""
    if not isinstance(spec, PolarPolygonSpec):
        raise TypeError(f'spec must be PolarPolygonSpec, got {type(spec).__name__}.')

    mat = _resolve_material(spec.material)
    d_stock = _length_mm(spec.stock_diameter, 'stock_diameter')
    w_af = _length_mm(spec.across_flats, 'across_flats')
    l_flat = _length_mm(spec.flat_length, 'flat_length')
    d_cut = _length_mm(spec.cutter_diameter, 'cutter_diameter')

    if not isinstance(spec.n_sides, int) or isinstance(spec.n_sides, bool) or spec.n_sides < 2:
        raise ValueError(f'n_sides must be an integer >= 2, got {spec.n_sides!r}.')
    if not isinstance(spec.flutes, int) or isinstance(spec.flutes, bool) or spec.flutes < 1:
        raise ValueError(f'flutes must be an integer >= 1, got {spec.flutes!r}.')
    if not isinstance(spec.axial_passes, int) or isinstance(spec.axial_passes, bool) or spec.axial_passes < 1:
        raise ValueError(f'axial_passes must be an integer >= 1, got {spec.axial_passes!r}.')
    if w_af >= d_stock:
        raise ValueError(
            f'across_flats ({w_af:.2f} mm) must be < stock_diameter ({d_stock:.2f} mm).'
        )

    max_rpm = float(spec.live_tool_max_rpm)
    max_kw = float(spec.live_tool_max_power_kw)
    max_nm = float(spec.live_tool_max_torque_nm)
    max_c_rate = float(spec.max_c_axis_deg_s)
    if not (max_rpm > 0.0 and max_kw > 0.0 and max_nm > 0.0 and max_c_rate > 0.0):
        raise ValueError('Machine limits (RPM, power, torque, C-axis rate) must be > 0.')

    r_stock = 0.5 * d_stock
    r_in = 0.5 * w_af
    ae_max = r_stock - r_in
    r_path = r_in + 0.5 * d_cut

    # Build virtual Cartesian polygon vertices (x_v, y_v) at cutter-center offset
    virt_pts: list[tuple[float, float]] = []
    if spec.n_sides == 2:
        d_circ = d_stock
        half_chord = math.sqrt(max(1e-6, r_stock ** 2 - r_in ** 2)) + 0.5 * d_cut
        virt_pts = [
            (r_path, -half_chord),
            (r_path, half_chord),
            (-r_path, half_chord),
            (-r_path, -half_chord),
        ]
    else:
        d_circ = w_af / math.cos(math.pi / float(spec.n_sides))
        r_vtx = r_path / math.cos(math.pi / float(spec.n_sides))
        angles = np.linspace(0.0, 2.0 * math.pi, spec.n_sides, endpoint=False) + (math.pi / float(spec.n_sides))
        for ang in angles:
            virt_pts.append((float(r_vtx * math.cos(ang)), float(r_vtx * math.sin(ang))))
        virt_pts.append(virt_pts[0])

    # Physical (X_diameter_mm, C_deg) coordinates along polygon vertices
    phys_xc = tuple(
        (2.0 * math.hypot(xv, yv), math.degrees(math.atan2(yv, xv)) % 360.0)
        for xv, yv in virt_pts
    )
    arr = np.asarray(virt_pts, dtype=float)
    perim_mm = float(np.sum(np.hypot(np.diff(arr[:, 0]), np.diff(arr[:, 1]))))

    ideal_rpm = (1000.0 * mat.surface_speed_m_min) / (math.pi * d_cut)
    rpm = min(max_rpm, ideal_rpm)
    feed_mm_min = rpm * spec.flutes * mat.chip_load_mm
    peak_c_deg_s = math.degrees((feed_mm_min / 60.0) / r_path)

    ap_mm = l_flat / float(spec.axial_passes)
    mrr_cm3_min = (ap_mm * ae_max * feed_mm_min) / 1000.0
    power_kw = (mrr_cm3_min * mat.specific_cutting_force_mpa) / 60000.0
    torque_nm = (9549.2966 * power_kw) / rpm
    p_util = (power_kw / max_kw) * 100.0
    t_util = (torque_nm / max_nm) * 100.0

    cycle_s = (perim_mm * spec.axial_passes / feed_mm_min) * 60.0 + 1.5 * spec.axial_passes

    gcode = [
        'G90 G21 G18',
        'M05 (STOP MAIN SPINDLE)',
        'M28 (ENGAGE C-AXIS)',
        'G00 C0.000',
        f'M13 S{rpm:.0f} (LIVE TOOL ON)',
        f'G00 X{d_stock + d_cut + 4.0:.3f} Z2.000',
        'G12.1 (POLAR INTERPOLATION ON)',
    ]
    for p_idx in range(1, spec.axial_passes + 1):
        z_cur = -(ap_mm * p_idx)
        gcode.append(f'G01 Z{z_cur:.3f} F{0.5 * feed_mm_min:.1f}')
        for xv, yv in virt_pts:
            gcode.append(f'G01 X{2.0 * xv:.3f} C{yv:.3f} F{feed_mm_min:.1f}')
    gcode.extend(['G13.1 (POLAR INTERPOLATION OFF)', 'G00 Z5.000', 'M15 (LIVE TOOL OFF)'])

    warnings: list[str] = []
    if spec.n_sides >= 3 and d_circ > d_stock + 1e-6:
        warnings.append(
            f'Polygon circumscribed diameter ({d_circ:.2f} mm) exceeds stock OD ({d_stock:.2f} mm); '
            f'truncated corners.'
        )
    if power_kw > max_kw:
        warnings.append(f'Cutting power ({power_kw:.2f} kW) exceeds live-tool limit ({max_kw:.2f} kW).')
    if torque_nm > max_nm:
        warnings.append(f'Cutting torque ({torque_nm:.2f} N*m) exceeds live-tool limit ({max_nm:.2f} N*m).')
    if peak_c_deg_s > max_c_rate:
        warnings.append(
            f'Peak C-axis rate ({peak_c_deg_s:.1f} deg/s) exceeds limit ({max_c_rate:.1f} deg/s); '
            f'controller will clamp feed.'
        )

    return PolarPolygonResult(
        material_name=mat.name,
        n_sides=spec.n_sides,
        stock_diameter_mm=d_stock,
        across_flats_mm=w_af,
        circumscribed_diameter_mm=d_circ,
        cutter_diameter_mm=d_cut,
        flat_length_mm=l_flat,
        radial_depth_max_mm=ae_max,
        cutter_path_inscribed_radius_mm=r_path,
        live_tool_rpm=rpm,
        feedrate_mm_min=feed_mm_min,
        peak_c_axis_deg_s=peak_c_deg_s,
        mrr_cm3_min=mrr_cm3_min,
        cutting_power_kw=power_kw,
        cutting_torque_nm=torque_nm,
        power_utilization_pct=p_util,
        torque_utilization_pct=t_util,
        is_within_live_tool_limits=(power_kw <= max_kw and torque_nm <= max_nm and peak_c_deg_s <= max_c_rate),
        physical_xc_waypoints=phys_xc,
        estimated_cycle_time_s=cycle_s,
        gcode_lines=tuple(gcode),
        warnings=tuple(warnings),
    )


def plan_cylindrical_wrap_milling(spec: CylindricalWrapSpec) -> CylindricalWrapResult:
    """Plan G07.1 C-axis cylindrical wrap interpolation for cam slots / keyways."""
    if not isinstance(spec, CylindricalWrapSpec):
        raise TypeError(f'spec must be CylindricalWrapSpec, got {type(spec).__name__}.')

    mat = _resolve_material(spec.material)
    d_cyl = _length_mm(spec.cylinder_diameter, 'cylinder_diameter')
    d_cut = _length_mm(spec.cutter_diameter, 'cutter_diameter')
    depth = _length_mm(spec.slot_depth, 'slot_depth')
    if len(spec.planar_waypoints_mm) < 2:
        raise ValueError('planar_waypoints_mm must contain at least 2 (Z_mm, Y_unwrap_mm) points.')
    if not isinstance(spec.flutes, int) or isinstance(spec.flutes, bool) or spec.flutes < 1:
        raise ValueError(f'flutes must be an integer >= 1, got {spec.flutes!r}.')
    if not isinstance(spec.radial_passes, int) or isinstance(spec.radial_passes, bool) or spec.radial_passes < 1:
        raise ValueError(f'radial_passes must be an integer >= 1, got {spec.radial_passes!r}.')

    r_cyl = 0.5 * d_cyl
    d_bot = d_cyl - 2.0 * depth
    if d_bot <= 0.0:
        raise ValueError(f'slot_depth ({depth:.2f} mm) reaches or exceeds cylinder radius ({r_cyl:.2f} mm).')

    pts = np.asarray(spec.planar_waypoints_mm, dtype=float)
    if pts.ndim != 2 or pts.shape[1] != 2 or not np.all(np.isfinite(pts)):
        raise ValueError('planar_waypoints_mm must be finite (Z_mm, Y_unwrap_mm) pairs.')

    dz = np.diff(pts[:, 0])
    dy = np.diff(pts[:, 1])
    seg_lens = np.hypot(dz, dy)
    total_len_mm = float(np.sum(seg_lens))

    c_deg_arr = np.degrees(pts[:, 1] / r_cyl)
    zc_waypoints = tuple((float(z), float(c)) for z, c in zip(pts[:, 0], c_deg_arr))
    total_c_sweep = float(np.sum(np.abs(np.diff(c_deg_arr))))

    ideal_rpm = (1000.0 * mat.surface_speed_m_min) / (math.pi * d_cut)
    rpm = min(float(spec.live_tool_max_rpm), ideal_rpm)
    feed_mm_min = rpm * spec.flutes * mat.chip_load_mm
    peak_c_deg_s = math.degrees((feed_mm_min / 60.0) / r_cyl)

    ap_pass = depth / float(spec.radial_passes)
    mrr_cm3_min = (ap_pass * d_cut * feed_mm_min) / 1000.0
    power_kw = (mrr_cm3_min * mat.specific_cutting_force_mpa) / 60000.0
    cycle_s = (total_len_mm * spec.radial_passes / feed_mm_min) * 60.0 + 1.2 * spec.radial_passes

    gcode = [
        'G90 G21 G19',
        'M28 (ENGAGE C-AXIS)',
        f'M13 S{rpm:.0f}',
        f'G00 X{d_cyl + 4.0:.3f} Z{zc_waypoints[0][0]:.3f} C{zc_waypoints[0][1]:.3f}',
        f'G07.1 C{r_cyl:.3f} (CYLINDRICAL INTERPOLATION ON)',
    ]
    for p_idx in range(1, spec.radial_passes + 1):
        x_dia = d_cyl - 2.0 * (ap_pass * p_idx)
        gcode.append(f'G01 X{x_dia:.3f} F{0.4 * feed_mm_min:.1f}')
        for z_mm, c_deg in zc_waypoints[1:]:
            gcode.append(f'G01 Z{z_mm:.3f} C{c_deg:.3f} F{feed_mm_min:.1f}')
    gcode.extend([f'G00 X{d_cyl + 4.0:.3f}', 'G07.1 C0 (CYLINDRICAL INTERPOLATION OFF)', 'M15'])

    warnings: list[str] = []
    if power_kw > spec.live_tool_max_power_kw:
        warnings.append(
            f'Slot power ({power_kw:.2f} kW) exceeds live-tool limit ({spec.live_tool_max_power_kw:.2f} kW).'
        )
    if peak_c_deg_s > spec.max_c_axis_deg_s:
        warnings.append(
            f'Peak C-axis rate ({peak_c_deg_s:.1f} deg/s) exceeds limit ({spec.max_c_axis_deg_s:.1f} deg/s).'
        )

    return CylindricalWrapResult(
        material_name=mat.name,
        cylinder_radius_mm=r_cyl,
        slot_bottom_diameter_mm=d_bot,
        cutter_diameter_mm=d_cut,
        slot_depth_mm=depth,
        total_path_length_mm=total_len_mm,
        total_c_sweep_deg=total_c_sweep,
        live_tool_rpm=rpm,
        feedrate_mm_min=feed_mm_min,
        peak_c_axis_deg_s=peak_c_deg_s,
        cutting_power_kw=power_kw,
        is_within_limits=(power_kw <= spec.live_tool_max_power_kw and peak_c_deg_s <= spec.max_c_axis_deg_s),
        zc_waypoints=zc_waypoints,
        estimated_cycle_time_s=cycle_s,
        gcode_lines=tuple(gcode),
        warnings=tuple(warnings),
    )
