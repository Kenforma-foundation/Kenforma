"""CAM v12: Helical Thread Milling (Single-Point / Multi-Form) & Rigid Tapping (G84).

Pure Python + NumPy CNC threading planner:
- Internal/external helical interpolation (G02/G03 with Z-pitch advance)
- Climb vs conventional cutter-path diameter & adjusted centerline feedrate
- Equal chip-area multi-pass radial depth schedule for 60-deg V-threads
- ISO G84/G74 rigid tapping sync feed, tap-drill diameter, cutting torque,
  and tap-core breakage torque safety factor

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

from kenforma.units import mm

_ISO_H_INT = 0.541266
_ISO_H_EXT = 0.613435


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
class ThreadWorkpieceMaterial:
    """Machining parameters for thread milling and rigid tapping."""

    name: str
    specific_cutting_force_mpa: float
    mill_sfm_m_min: float
    tap_sfm_m_min: float
    chip_load_mm: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


THREAD_MATERIALS: dict[str, ThreadWorkpieceMaterial] = {
    'al_6061_t6': ThreadWorkpieceMaterial('Al 6061-T6', 750.0, 180.0, 25.0, 0.050),
    'steel_1018': ThreadWorkpieceMaterial('1018 Mild Steel', 1800.0, 90.0, 12.0, 0.040),
    'steel_4140': ThreadWorkpieceMaterial('4140 Alloy Steel', 2200.0, 75.0, 9.0, 0.035),
    'stainless_316': ThreadWorkpieceMaterial('316 Stainless', 2450.0, 55.0, 6.0, 0.030),
    'ti_6al_4v': ThreadWorkpieceMaterial('Ti-6Al-4V', 2100.0, 40.0, 4.0, 0.025),
    'brass_360': ThreadWorkpieceMaterial('360 Free-Machining Brass', 700.0, 200.0, 30.0, 0.060),
}


def _resolve_material(material: ThreadWorkpieceMaterial | str) -> ThreadWorkpieceMaterial:
    if isinstance(material, ThreadWorkpieceMaterial):
        return material
    if isinstance(material, str):
        key = material.strip().lower()
        if key in THREAD_MATERIALS:
            return THREAD_MATERIALS[key]
        raise ValueError(
            f'Unknown material {material!r}. Available: {", ".join(sorted(THREAD_MATERIALS))}.'
        )
    raise TypeError(f'material must be ThreadWorkpieceMaterial or str, got {type(material).__name__}.')


@dataclass(frozen=True)
class ThreadMillSpec:
    """Parameters for helical thread milling (Pint length Quantities)."""

    major_diameter: Any
    pitch: Any
    thread_depth: Any
    cutter_diameter: Any
    flutes: int = 3
    thread_type: str = 'internal'
    hand: str = 'right'
    cut_direction: str = 'climb'
    cutter_style: str = 'single_point'
    radial_passes: int = 2
    material: ThreadWorkpieceMaterial | str = 'al_6061_t6'
    surface_speed_m_min: float | None = None
    chip_load_mm: float | None = None


@dataclass(frozen=True)
class ThreadMillPass:
    """One radial pass in a multi-pass helical thread-milling schedule."""

    pass_index: int
    radial_depth_mm: float
    cumulative_depth_mm: float
    effective_thread_diameter_mm: float
    cutter_path_diameter_mm: float
    centerline_feed_mm_min: float


@dataclass(frozen=True)
class ThreadMillResult:
    """Complete helical thread milling plan and G-code summary."""

    material_name: str
    thread_type: str
    hand: str
    cut_direction: str
    cutter_style: str
    gcode_arc: str
    z_direction: str
    major_diameter_mm: float
    minor_diameter_mm: float
    pitch_mm: float
    thread_depth_mm: float
    cutter_diameter_mm: float
    radial_thread_height_mm: float
    spindle_rpm: float
    peripheral_feed_mm_min: float
    final_path_diameter_mm: float
    final_centerline_feed_mm_min: float
    helical_turns_per_pass: float
    estimated_cycle_time_s: float
    passes: tuple[ThreadMillPass, ...]
    gcode_lines: tuple[str, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['passes'] = [asdict(p) for p in self.passes]
        data['gcode_lines'] = list(self.gcode_lines)
        data['warnings'] = list(self.warnings)
        return data


@dataclass(frozen=True)
class RigidTapSpec:
    """Parameters for ISO G84/G74 rigid tapping (Pint length Quantities)."""

    nominal_diameter: Any
    pitch: Any
    thread_depth: Any
    tap_drill_diameter: Any = None
    engagement_percent: float = 75.0
    tap_type: str = 'cutting'
    hand: str = 'right'
    blind_hole: bool = True
    material: ThreadWorkpieceMaterial | str = 'al_6061_t6'
    surface_speed_m_min: float | None = None
    tap_ultimate_shear_mpa: float = 1150.0
    retract_plane: Any = 5.0 * mm


@dataclass(frozen=True)
class RigidTapResult:
    """Complete ISO G84/G74 rigid-tapping plan and tap-breakage check."""

    material_name: str
    tap_type: str
    hand: str
    gcode_cycle: str
    nominal_diameter_mm: float
    pitch_mm: float
    thread_depth_mm: float
    tap_drill_diameter_mm: float
    engagement_percent: float
    spindle_rpm: float
    sync_feed_mm_min: float
    cutting_torque_nm: float
    tap_breakage_torque_nm: float
    torque_safety_factor: float
    is_safe: bool
    estimated_cycle_time_s: float
    gcode_lines: tuple[str, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['gcode_lines'] = list(self.gcode_lines)
        data['warnings'] = list(self.warnings)
        return data


def _helical_arc_and_z_dir(thread_type: str, hand: str, cut_direction: str) -> tuple[str, str]:
    """Determine G02/G03 and bottom_up/top_down for climb or conventional cut."""
    if thread_type == 'internal':
        gcode = 'G03' if cut_direction == 'climb' else 'G02'
    else:
        gcode = 'G02' if cut_direction == 'climb' else 'G03'
    z_up = (gcode == 'G03') if hand == 'right' else (gcode != 'G03')
    return gcode, ('bottom_up' if z_up else 'top_down')


def plan_thread_milling(spec: ThreadMillSpec) -> ThreadMillResult:
    """Plan a single-point or multi-form helical thread milling operation."""
    if not isinstance(spec, ThreadMillSpec):
        raise TypeError(f'spec must be ThreadMillSpec, got {type(spec).__name__}.')

    mat = _resolve_material(spec.material)
    d_maj = _length_mm(spec.major_diameter, 'major_diameter')
    pitch = _length_mm(spec.pitch, 'pitch')
    depth = _length_mm(spec.thread_depth, 'thread_depth')
    d_cut = _length_mm(spec.cutter_diameter, 'cutter_diameter')

    t_type, hand = spec.thread_type.strip().lower(), spec.hand.strip().lower()
    cut_dir, style = spec.cut_direction.strip().lower(), spec.cutter_style.strip().lower()
    if t_type not in ('internal', 'external'):
        raise ValueError(f"thread_type must be 'internal' or 'external', got {spec.thread_type!r}.")
    if hand not in ('right', 'left'):
        raise ValueError(f"hand must be 'right' or 'left', got {spec.hand!r}.")
    if cut_dir not in ('climb', 'conventional'):
        raise ValueError(f"cut_direction must be 'climb' or 'conventional', got {spec.cut_direction!r}.")
    if style not in ('single_point', 'multi_form'):
        raise ValueError(f"cutter_style must be 'single_point' or 'multi_form', got {spec.cutter_style!r}.")
    if not isinstance(spec.flutes, int) or isinstance(spec.flutes, bool) or spec.flutes < 1:
        raise ValueError(f'flutes must be an integer >= 1, got {spec.flutes!r}.')
    if not isinstance(spec.radial_passes, int) or isinstance(spec.radial_passes, bool) or spec.radial_passes < 1:
        raise ValueError(f'radial_passes must be an integer >= 1, got {spec.radial_passes!r}.')

    h_rad = (_ISO_H_INT if t_type == 'internal' else _ISO_H_EXT) * pitch
    d_min = d_maj - 2.0 * h_rad
    if d_min <= 0.0:
        raise ValueError(f'Pitch ({pitch:.3f} mm) is too large for major_diameter ({d_maj:.3f} mm).')
    if t_type == 'internal' and d_cut >= d_min:
        raise ValueError(
            f'cutter_diameter ({d_cut:.3f} mm) must be < minor_diameter ({d_min:.3f} mm).'
        )

    vc = mat.mill_sfm_m_min if spec.surface_speed_m_min is None else float(spec.surface_speed_m_min)
    fz = mat.chip_load_mm if spec.chip_load_mm is None else float(spec.chip_load_mm)
    if not math.isfinite(vc) or vc <= 0.0 or not math.isfinite(fz) or fz <= 0.0:
        raise ValueError('surface_speed_m_min and chip_load_mm must be finite and > 0.')

    rpm = (1000.0 * vc) / (math.pi * d_cut)
    f_edge = rpm * spec.flutes * fz
    gcode_arc, z_dir = _helical_arc_and_z_dir(t_type, hand, cut_dir)

    n_pass = spec.radial_passes
    cum_fracs = np.sqrt(np.arange(1, n_pass + 1, dtype=float) / float(n_pass))
    prev_cum = 0.0
    passes: list[ThreadMillPass] = []
    for idx, frac in enumerate(cum_fracs, start=1):
        cum_h = float(frac) * h_rad
        step_h = cum_h - prev_cum
        prev_cum = cum_h
        if t_type == 'internal':
            eff_d = d_min + 2.0 * cum_h
            path_d = eff_d - d_cut
            f_center = f_edge * (eff_d - d_cut) / eff_d
        else:
            eff_d = d_maj - 2.0 * cum_h
            path_d = eff_d + d_cut
            f_center = f_edge * (eff_d + d_cut) / eff_d
        passes.append(
            ThreadMillPass(idx, step_h, cum_h, eff_d, path_d, f_center)
        )

    final_pass = passes[-1]
    turns = (math.ceil(depth / pitch) + 0.5) if style == 'single_point' else 1.25
    total_time_s = sum(
        (turns * math.hypot(math.pi * p.cutter_path_diameter_mm, pitch) / p.centerline_feed_mm_min) * 60.0
        for p in passes
    )

    z_start = -depth if z_dir == 'bottom_up' else 0.0
    z_step = pitch if z_dir == 'bottom_up' else -pitch
    gcode_lines = [
        'G90 G21 G17',
        f'M03 S{rpm:.0f}',
        f'G00 X0.000 Y0.000 Z{max(2.0, pitch):.3f}',
        f'G00 Z{z_start:.3f}',
    ]
    for p in passes:
        rp = 0.5 * p.cutter_path_diameter_mm
        z_end = z_start + z_step * turns
        gcode_lines.append(
            f'{gcode_arc} X{rp:.3f} Y0.000 Z{z_end:.3f} I{-rp:.3f} J0.000 '
            f'F{p.centerline_feed_mm_min:.1f} (PASS {p.pass_index}/{n_pass})'
        )
    gcode_lines.append(f'G00 X0.000 Y0.000 Z{max(5.0, 0.5 * final_pass.cutter_path_diameter_mm):.3f}')

    warnings: list[str] = []
    if t_type == 'internal' and d_cut > 0.78 * d_min:
        warnings.append(
            f'Cutter diameter ({d_cut:.2f} mm) > 78% of minor diameter ({d_min:.2f} mm); tight chip room.'
        )
    if depth / d_cut > 3.5:
        warnings.append(f'High overhang L/D={depth / d_cut:.2f} (> 3.5); add radial passes.')

    return ThreadMillResult(
        material_name=mat.name,
        thread_type=t_type,
        hand=hand,
        cut_direction=cut_dir,
        cutter_style=style,
        gcode_arc=gcode_arc,
        z_direction=z_dir,
        major_diameter_mm=d_maj,
        minor_diameter_mm=d_min,
        pitch_mm=pitch,
        thread_depth_mm=depth,
        cutter_diameter_mm=d_cut,
        radial_thread_height_mm=h_rad,
        spindle_rpm=rpm,
        peripheral_feed_mm_min=f_edge,
        final_path_diameter_mm=final_pass.cutter_path_diameter_mm,
        final_centerline_feed_mm_min=final_pass.centerline_feed_mm_min,
        helical_turns_per_pass=turns,
        estimated_cycle_time_s=total_time_s,
        passes=tuple(passes),
        gcode_lines=tuple(gcode_lines),
        warnings=tuple(warnings),
    )


def plan_rigid_tapping(spec: RigidTapSpec) -> RigidTapResult:
    """Plan an ISO G84/G74 rigid-tapping cycle with breakage-torque safety check."""
    if not isinstance(spec, RigidTapSpec):
        raise TypeError(f'spec must be RigidTapSpec, got {type(spec).__name__}.')

    mat = _resolve_material(spec.material)
    d_nom = _length_mm(spec.nominal_diameter, 'nominal_diameter')
    pitch = _length_mm(spec.pitch, 'pitch')
    depth = _length_mm(spec.thread_depth, 'thread_depth')
    retract_mm = _length_mm(spec.retract_plane, 'retract_plane')

    tap_type, hand = spec.tap_type.strip().lower(), spec.hand.strip().lower()
    if tap_type not in ('cutting', 'forming'):
        raise ValueError(f"tap_type must be 'cutting' or 'forming', got {spec.tap_type!r}.")
    if hand not in ('right', 'left'):
        raise ValueError(f"hand must be 'right' or 'left', got {spec.hand!r}.")

    eng_pct, tau_u = float(spec.engagement_percent), float(spec.tap_ultimate_shear_mpa)
    if not math.isfinite(eng_pct) or not (50.0 <= eng_pct <= 95.0):
        raise ValueError(f'engagement_percent must be in [50, 95], got {eng_pct}.')
    if not math.isfinite(tau_u) or tau_u <= 0.0:
        raise ValueError(f'tap_ultimate_shear_mpa must be > 0, got {tau_u}.')

    factor = 1.082532 if tap_type == 'cutting' else 0.50
    if spec.tap_drill_diameter is None:
        d_drill = d_nom - factor * pitch * (eng_pct / 100.0)
    else:
        d_drill = _length_mm(spec.tap_drill_diameter, 'tap_drill_diameter')
        if d_drill >= d_nom:
            raise ValueError(f'tap_drill_diameter ({d_drill:.3f} mm) must be < nominal ({d_nom:.3f} mm).')
        eng_pct = min(100.0, max(0.0, ((d_nom - d_drill) / (factor * pitch)) * 100.0))
    if d_drill <= 0.0:
        raise ValueError('Computed tap_drill_diameter is non-positive; check pitch and diameter.')

    vc = mat.tap_sfm_m_min if spec.surface_speed_m_min is None else float(spec.surface_speed_m_min)
    if not math.isfinite(vc) or vc <= 0.0:
        raise ValueError(f'surface_speed_m_min must be > 0, got {vc}.')

    rpm = (1000.0 * vc) / (math.pi * d_nom)
    sync_feed = rpm * pitch

    type_mult = 1.0 if tap_type == 'cutting' else 1.35
    blind_mult = 1.15 if spec.blind_hole else 1.0
    eng_mult = (max(eng_pct, 50.0) / 75.0) ** 1.3
    t_cut_nm = mat.specific_cutting_force_mpa * (pitch ** 2 / 8.0) * d_nom * eng_mult * type_mult * blind_mult * 1e-3

    d_core = (0.56 if tap_type == 'cutting' else 0.72) * d_nom
    t_break_nm = (math.pi / 16.0) * (d_core ** 3) * tau_u * 1e-3
    sf_torque = t_break_nm / t_cut_nm

    cycle_code = 'G84' if hand == 'right' else 'G74'
    cycle_time_s = (2.0 * (depth + retract_mm) / sync_feed) * 60.0 + 0.4
    gcode_lines = (
        'G90 G21 G17',
        f'M29 S{rpm:.0f}',
        f'G98 {cycle_code} X0.000 Y0.000 Z-{depth:.3f} R{retract_mm:.3f} F{sync_feed:.2f}',
        'G80',
    )

    warnings: list[str] = []
    if sf_torque < 1.5:
        warnings.append(
            f'Low tap torque safety factor ({sf_torque:.2f} < 1.5); reduce engagement or thread-mill.'
        )
    if eng_pct > 80.0:
        warnings.append(f'High thread engagement ({eng_pct:.1f}% > 80%); torque rises sharply.')
    if depth / d_nom > 2.5 and spec.blind_hole:
        warnings.append(f'Deep blind tapped hole (L/D={depth / d_nom:.2f} > 2.5); use spiral-flute tap.')

    return RigidTapResult(
        material_name=mat.name,
        tap_type=tap_type,
        hand=hand,
        gcode_cycle=cycle_code,
        nominal_diameter_mm=d_nom,
        pitch_mm=pitch,
        thread_depth_mm=depth,
        tap_drill_diameter_mm=d_drill,
        engagement_percent=eng_pct,
        spindle_rpm=rpm,
        sync_feed_mm_min=sync_feed,
        cutting_torque_nm=t_cut_nm,
        tap_breakage_torque_nm=t_break_nm,
        torque_safety_factor=sf_torque,
        is_safe=sf_torque >= 1.5,
        estimated_cycle_time_s=cycle_time_s,
        gcode_lines=gcode_lines,
        warnings=tuple(warnings),
    )
