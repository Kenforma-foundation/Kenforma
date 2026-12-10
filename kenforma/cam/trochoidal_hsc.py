"""CAM v10: High-Speed Trochoidal / Adaptive Clearing & Radial Chip-Thinning Optimizer.

Pure Python (zero OCC, PyQt6, or OpenGL imports at module load time) providing:
- :class:`WorkpieceCutSpec` & :data:`HSC_WORKPIECE_PRESETS`
- :class:`ChipThinningResult` & :func:`optimize_radial_chip_thinning`:
  radial engagement angle ``theta_e = acos(1 - 2 * a_e / D)``, exact radial
  chip-thinning factor ``D / (2 * sqrt(a_e * (D - a_e)))``, adjusted feedrate,
  MRR, specific cutting energy spindle power, and cantilevered end-mill
  deflection check.
- :class:`TrochoidalLoop`, :class:`TrochoidalSlotResult`, &
  :func:`generate_trochoidal_slot_toolpath`:
  constant-engagement trochoidal slot-milling path generator with lifted
  return links and ISO ``G01``/``G02``/``G03`` G-code emitter.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

from kenforma.units import mm


@dataclass(frozen=True)
class WorkpieceCutSpec:
    """Specific cutting energy and reference HSC cutting parameters."""

    name: str
    specific_cutting_energy_mpa: float  # kc [N/mm^2]
    ref_surface_speed_m_min: float
    ref_chipload_mm: float


HSC_WORKPIECE_PRESETS: dict[str, WorkpieceCutSpec] = {
    'aluminum_6061': WorkpieceCutSpec(
        name='aluminum_6061',
        specific_cutting_energy_mpa=750.0,
        ref_surface_speed_m_min=350.0,
        ref_chipload_mm=0.060,
    ),
    'steel_4140': WorkpieceCutSpec(
        name='steel_4140',
        specific_cutting_energy_mpa=2200.0,
        ref_surface_speed_m_min=160.0,
        ref_chipload_mm=0.040,
    ),
    'stainless_316l': WorkpieceCutSpec(
        name='stainless_316l',
        specific_cutting_energy_mpa=2400.0,
        ref_surface_speed_m_min=110.0,
        ref_chipload_mm=0.035,
    ),
    'ti6al4v': WorkpieceCutSpec(
        name='ti6al4v',
        specific_cutting_energy_mpa=1850.0,
        ref_surface_speed_m_min=70.0,
        ref_chipload_mm=0.030,
    ),
}


def _require_length_mm(value: Any, name: str) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{name} must be a Pint length Quantity (e.g. 10.0 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must have length dimensionality, got {value!r}.') from exc
    if not math.isfinite(val_mm) or val_mm <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val_mm!r} mm.')
    return val_mm


def _require_positive_float(value: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f'{name} must be a number, got {type(value).__name__}.')
    val = float(value)
    if not math.isfinite(val):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if val < 0.0:
            raise ValueError(f'{name} must be >= 0, got {val!r}.')
    elif val <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val!r}.')
    return val


@dataclass(frozen=True)
class ChipThinningResult:
    """Radial chip-thinning optimized feed, MRR, power, and deflection audit."""

    material: str
    tool_diameter_mm: float
    radial_doc_mm: float
    axial_doc_mm: float
    tool_stickout_mm: float
    flutes: int
    engagement_angle_deg: float
    chip_thinning_factor: float
    spindle_rpm: float
    nominal_chipload_mm: float
    adjusted_chipload_mm: float
    nominal_feed_mm_min: float
    adjusted_feed_mm_min: float
    mrr_cm3_min: float
    cutting_force_n: float
    spindle_power_kw: float
    tool_deflection_mm: float
    deflection_ok: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out['warnings'] = list(self.warnings)
        return out


def optimize_radial_chip_thinning(
    tool_diameter: Any,
    radial_doc: Any,
    axial_doc: Any,
    tool_stickout: Any,
    flutes: int,
    *,
    nominal_chipload_mm: float | None = None,
    surface_speed_m_min: float | None = None,
    material: str | WorkpieceCutSpec = 'steel_4140',
    tool_e_gpa: float = 600.0,
    spindle_efficiency: float = 0.85,
    max_deflection_mm: float = 0.025,
) -> ChipThinningResult:
    """Compute radial chip-thinning adjusted feedrate, MRR, power, and deflection."""
    d_mm = _require_length_mm(tool_diameter, 'tool_diameter')
    ae_mm = _require_length_mm(radial_doc, 'radial_doc')
    ap_mm = _require_length_mm(axial_doc, 'axial_doc')
    l_mm = _require_length_mm(tool_stickout, 'tool_stickout')
    if isinstance(flutes, bool) or not isinstance(flutes, int) or flutes < 1:
        raise ValueError(f'flutes must be an integer >= 1, got {flutes!r}.')
    if ae_mm > d_mm:
        raise ValueError(f'radial_doc ({ae_mm} mm) cannot exceed tool_diameter ({d_mm} mm).')

    if isinstance(material, WorkpieceCutSpec):
        mat = material
    else:
        key = str(material).strip().lower()
        if key not in HSC_WORKPIECE_PRESETS:
            known = ', '.join(sorted(HSC_WORKPIECE_PRESETS))
            raise ValueError(f'Unknown HSC material {material!r}. Known: {known}.')
        mat = HSC_WORKPIECE_PRESETS[key]

    fz_nom = (
        mat.ref_chipload_mm
        if nominal_chipload_mm is None
        else _require_positive_float(nominal_chipload_mm, 'nominal_chipload_mm')
    )
    vc = (
        mat.ref_surface_speed_m_min
        if surface_speed_m_min is None
        else _require_positive_float(surface_speed_m_min, 'surface_speed_m_min')
    )
    e_mpa = _require_positive_float(tool_e_gpa, 'tool_e_gpa') * 1000.0
    eta = _require_positive_float(spindle_efficiency, 'spindle_efficiency')
    if eta > 1.0:
        raise ValueError(f'spindle_efficiency must be in (0, 1], got {eta}.')
    max_defl = _require_positive_float(max_deflection_mm, 'max_deflection_mm')

    cos_arg = max(-1.0, min(1.0, 1.0 - (2.0 * ae_mm) / d_mm))
    theta_e_rad = math.acos(cos_arg)
    theta_e_deg = math.degrees(theta_e_rad)

    if ae_mm < 0.5 * d_mm:
        rctf = d_mm / (2.0 * math.sqrt(ae_mm * (d_mm - ae_mm)))
    else:
        rctf = 1.0

    rpm = (1000.0 * vc) / (math.pi * d_mm)
    fz_adj = fz_nom * rctf
    f_nom = rpm * flutes * fz_nom
    f_adj = rpm * flutes * fz_adj

    # MRR [cm^3/min] = ae * ap * F_adj / 1000
    mrr = (ae_mm * ap_mm * f_adj) / 1000.0
    # Spindle power [kW] = MRR [cm^3/min] * kc [N/mm^2] / (60000 * eta)
    power_kw = (mrr * mat.specific_cutting_energy_mpa) / (60_000.0 * eta)
    # Tangential cutting force at tool periphery: F_t = P_cut [W] / (Vc [m/s])
    p_cut_w = power_kw * eta * 1000.0
    vc_m_s = vc / 60.0
    f_tangential_n = p_cut_w / vc_m_s

    # Cantilever end-mill deflection: delta = F * L^3 / (3 * E * I), core d = 0.8 * D
    d_core = 0.8 * d_mm
    i_mm4 = (math.pi * (d_core ** 4)) / 64.0
    defl_mm = (f_tangential_n * (l_mm ** 3)) / (3.0 * e_mpa * i_mm4)
    defl_ok = defl_mm <= max_defl

    warnings_list: list[str] = []
    if not defl_ok:
        warnings_list.append(
            f'End-mill deflection {defl_mm:.4f} mm exceeds limit {max_defl:.4f} mm: '
            'shorten stickout, reduce axial DOC, or increase tool diameter.'
        )

    return ChipThinningResult(
        material=mat.name,
        tool_diameter_mm=d_mm,
        radial_doc_mm=ae_mm,
        axial_doc_mm=ap_mm,
        tool_stickout_mm=l_mm,
        flutes=flutes,
        engagement_angle_deg=theta_e_deg,
        chip_thinning_factor=rctf,
        spindle_rpm=rpm,
        nominal_chipload_mm=fz_nom,
        adjusted_chipload_mm=fz_adj,
        nominal_feed_mm_min=f_nom,
        adjusted_feed_mm_min=f_adj,
        mrr_cm3_min=mrr,
        cutting_force_n=f_tangential_n,
        spindle_power_kw=power_kw,
        tool_deflection_mm=defl_mm,
        deflection_ok=defl_ok,
        warnings=tuple(warnings_list),
    )


@dataclass(frozen=True)
class TrochoidalLoop:
    """One constant-engagement trochoidal clearing pass along a slot."""

    z_mm: float
    center_x_mm: float
    radius_mm: float


@dataclass(frozen=True)
class TrochoidalSlotResult:
    """Trochoidal slot clearing toolpath summary and ISO G-code."""

    slot_length_mm: float
    slot_width_mm: float
    slot_depth_mm: float
    tool_diameter_mm: float
    trochoid_radius_mm: float
    stepover_mm: float
    n_z_levels: int
    n_loops_per_level: int
    total_loops: int
    cutting_length_mm: float
    estimated_cycle_time_sec: float
    climb: bool
    loops: tuple[TrochoidalLoop, ...]
    gcode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'slot_length_mm': self.slot_length_mm,
            'slot_width_mm': self.slot_width_mm,
            'slot_depth_mm': self.slot_depth_mm,
            'tool_diameter_mm': self.tool_diameter_mm,
            'trochoid_radius_mm': self.trochoid_radius_mm,
            'stepover_mm': self.stepover_mm,
            'n_z_levels': self.n_z_levels,
            'n_loops_per_level': self.n_loops_per_level,
            'total_loops': self.total_loops,
            'cutting_length_mm': self.cutting_length_mm,
            'estimated_cycle_time_sec': self.estimated_cycle_time_sec,
            'climb': self.climb,
            'gcode': self.gcode,
        }


def generate_trochoidal_slot_toolpath(
    slot_length: Any,
    slot_width: Any,
    slot_depth: Any,
    tool_diameter: Any,
    stepover: Any,
    axial_doc: Any,
    *,
    feed_mm_min: float = 1800.0,
    spindle_rpm: float = 12000.0,
    climb: bool = True,
    link_lift_mm: float = 0.5,
    safe_z_mm: float = 10.0,
) -> TrochoidalSlotResult:
    """Generate a constant-engagement trochoidal slot-milling path & ISO G-code."""
    l_slot = _require_length_mm(slot_length, 'slot_length')
    w_slot = _require_length_mm(slot_width, 'slot_width')
    d_slot = _require_length_mm(slot_depth, 'slot_depth')
    d_tool = _require_length_mm(tool_diameter, 'tool_diameter')
    w_step = _require_length_mm(stepover, 'stepover')
    ap = _require_length_mm(axial_doc, 'axial_doc')
    feed = _require_positive_float(feed_mm_min, 'feed_mm_min')
    rpm = _require_positive_float(spindle_rpm, 'spindle_rpm')
    lift = _require_positive_float(link_lift_mm, 'link_lift_mm', allow_zero=True)
    safe_z = _require_positive_float(safe_z_mm, 'safe_z_mm')

    if w_slot <= d_tool:
        raise ValueError(
            f'slot_width ({w_slot:.3f} mm) must exceed tool_diameter ({d_tool:.3f} mm) '
            'for trochoidal milling.'
        )
    if l_slot < w_slot:
        raise ValueError(
            f'slot_length ({l_slot:.3f} mm) must be >= slot_width ({w_slot:.3f} mm).'
        )

    r_troch = 0.5 * (w_slot - d_tool)
    x_start = 0.5 * w_slot
    x_end = l_slot - 0.5 * w_slot
    span_x = max(0.0, x_end - x_start)
    n_steps = max(1, int(math.ceil(span_x / w_step))) if span_x > 1e-9 else 0
    x_centers = [x_start + (span_x * i / n_steps) for i in range(n_steps + 1)] if n_steps > 0 else [x_start]

    n_z = max(1, int(math.ceil(d_slot / ap)))
    z_levels = [-d_slot * (k / n_z) for k in range(1, n_z + 1)]

    arc_cmd = 'G03' if climb else 'G02'
    y_entry = -r_troch if climb else r_troch
    y_exit = r_troch if climb else -r_troch
    j_offset = -y_entry  # Center at Y=0 relative to arc start (X=cx, Y=y_entry)

    lines = [
        '%',
        'O5201 (HSC TROCHOIDAL SLOT CLEARING)',
        'G90 G21 G17 G40 G49 G80',
        f'S{int(round(rpm))} M03',
        f'G00 Z{safe_z:.3f}',
    ]

    loops: list[TrochoidalLoop] = []
    cut_len_mm = 0.0
    link_len_mm = 0.0
    semi_arc = math.pi * r_troch

    for z_val in z_levels:
        lines.append(f'(Z-LEVEL {z_val:.3f} MM)')
        for cx in x_centers:
            loops.append(TrochoidalLoop(z_mm=z_val, center_x_mm=cx, radius_mm=r_troch))
            lines.append(f'G00 X{cx:.4f} Y{y_entry:.4f}')
            lines.append(f'G01 Z{z_val:.4f} F{feed * 0.4:.1f}')
            lines.append(
                f'{arc_cmd} X{cx:.4f} Y{y_exit:.4f} I0.0000 J{j_offset:.4f} F{feed:.1f}'
            )
            lines.append(f'G01 Z{z_val + lift:.4f} F{feed * 2.0:.1f}')
            cut_len_mm += semi_arc
            link_len_mm += 2.0 * r_troch + 2.0 * lift

    lines.extend([
        f'G00 Z{safe_z:.3f}',
        'M05',
        'M30',
        '%',
    ])

    cycle_sec = (cut_len_mm / (feed / 60.0)) + (link_len_mm / ((feed * 2.0) / 60.0))

    return TrochoidalSlotResult(
        slot_length_mm=l_slot,
        slot_width_mm=w_slot,
        slot_depth_mm=d_slot,
        tool_diameter_mm=d_tool,
        trochoid_radius_mm=r_troch,
        stepover_mm=w_step,
        n_z_levels=n_z,
        n_loops_per_level=len(x_centers),
        total_loops=len(loops),
        cutting_length_mm=cut_len_mm,
        estimated_cycle_time_sec=cycle_sec,
        climb=climb,
        loops=tuple(loops),
        gcode='\n'.join(lines) + '\n',
    )
