"""Sheet-Metal v8: Multi-Stage Deep-Draw Redraw Schedule, Blank-Holder & Ironing.

Pure Python + NumPy deep-drawing process planner:
- Constant-surface-area cylindrical cup blank diameter conservation
- Automatic 1st-draw + N-redraw stage schedule honoring material LDR limits
- Siebel drawing force (flange drawing, blank-holder friction, die-radius
  friction & bending-unbending), blank-holder wrinkling force, and
  punch-bottom tearing safety factor
- Optional wall-ironing force & single-pass thinning-limit audit

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

from kenforma.units import mm


def _length_mm(value: Any, name: str, *, allow_zero: bool = False) -> float:
    """Validate a Pint length Quantity and return its magnitude in mm."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_mm):
        raise ValueError(f'{name} must be finite, got {val_mm}.')
    if allow_zero:
        if val_mm < 0.0:
            raise ValueError(f'{name} must be >= 0 mm, got {val_mm:.4f} mm.')
    elif val_mm <= 0.0:
        raise ValueError(f'{name} must be > 0 mm, got {val_mm:.4f} mm.')
    return val_mm


@dataclass(frozen=True)
class DeepDrawMaterial:
    """Deep-drawing sheet material allowables and LDR limits."""

    name: str
    uts_mpa: float
    yield_strength_mpa: float
    ldr_first: float
    ldr_redraw: float
    blank_holder_pressure_mpa: float
    friction_mu: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


DEEP_DRAW_MATERIALS: dict[str, DeepDrawMaterial] = {
    'dqsk_steel': DeepDrawMaterial('DQSK Mild Steel', 310.0, 180.0, 2.10, 1.30, 2.5, 0.08),
    'ss_304_ddq': DeepDrawMaterial('304 Stainless DDQ', 580.0, 215.0, 2.00, 1.25, 4.0, 0.10),
    'al_1100_o': DeepDrawMaterial('Al 1100-O', 90.0, 35.0, 2.05, 1.32, 1.2, 0.08),
    'al_3003_o': DeepDrawMaterial('Al 3003-O', 110.0, 42.0, 2.00, 1.30, 1.4, 0.08),
    'al_5052_o': DeepDrawMaterial('Al 5052-O', 195.0, 90.0, 1.90, 1.24, 1.8, 0.09),
    'brass_c260': DeepDrawMaterial('C260 Cartridge Brass', 330.0, 110.0, 2.15, 1.35, 2.2, 0.07),
}


def _resolve_material(material: DeepDrawMaterial | str) -> DeepDrawMaterial:
    if isinstance(material, DeepDrawMaterial):
        return material
    if isinstance(material, str):
        key = material.strip().lower()
        if key in DEEP_DRAW_MATERIALS:
            return DEEP_DRAW_MATERIALS[key]
        raise ValueError(
            f'Unknown material {material!r}. Available: {", ".join(sorted(DEEP_DRAW_MATERIALS))}.'
        )
    raise TypeError(f'material must be DeepDrawMaterial or str, got {type(material).__name__}.')


@dataclass(frozen=True)
class DeepDrawSpec:
    """Cylindrical cup deep-draw & optional wall-ironing specification."""

    cup_diameter: Any
    cup_height: Any
    blank_thickness: Any
    bottom_corner_radius: Any = 3.0 * mm
    trim_allowance: Any = 2.0 * mm
    flange_diameter: Any = None
    target_wall_thickness: Any = None
    ironing_die_half_angle_deg: float = 10.0
    material: DeepDrawMaterial | str = 'dqsk_steel'
    ldr_margin: float = 0.95


@dataclass(frozen=True)
class DrawStageResult:
    """Geometry and Siebel force audit for one deep-draw / redraw stage."""

    stage_index: int
    stage_kind: str
    inlet_diameter_mm: float
    outlet_diameter_mm: float
    stage_draw_ratio: float
    cup_height_mm: float
    die_radius_mm: float
    blank_holder_force_kn: float
    siebel_draw_force_kn: float
    total_press_force_kn: float
    wall_tearing_limit_kn: float
    tearing_safety_factor: float
    is_safe: bool


@dataclass(frozen=True)
class IroningResult:
    """Optional post-draw cylindrical wall-ironing force & safety check."""

    inlet_wall_mm: float
    outlet_wall_mm: float
    wall_reduction_pct: float
    ironing_force_kn: float
    wall_tearing_limit_kn: float
    tearing_safety_factor: float
    is_feasible: bool


@dataclass(frozen=True)
class DeepDrawScheduleResult:
    """Complete multi-stage deep-draw schedule, tonnage & optional ironing."""

    material_name: str
    blank_diameter_mm: float
    blank_thickness_mm: float
    final_cup_diameter_mm: float
    final_cup_height_mm: float
    total_draw_ratio: float
    num_stages: int
    stages: tuple[DrawStageResult, ...]
    peak_press_tonnage_tonnes: float
    min_tearing_safety_factor: float
    ironing: IroningResult | None
    is_feasible: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['stages'] = [asdict(s) for s in self.stages]
        if self.ironing is not None:
            data['ironing'] = asdict(self.ironing)
        data['warnings'] = list(self.warnings)
        return data


def plan_multistage_deep_draw(spec: DeepDrawSpec) -> DeepDrawScheduleResult:
    """Compute blank diameter, multi-stage redraw schedule, Siebel forces & ironing."""
    if not isinstance(spec, DeepDrawSpec):
        raise TypeError(f'spec must be DeepDrawSpec, got {type(spec).__name__}.')

    mat = _resolve_material(spec.material)
    d_f = _length_mm(spec.cup_diameter, 'cup_diameter')
    h_f = _length_mm(spec.cup_height, 'cup_height')
    t_0 = _length_mm(spec.blank_thickness, 'blank_thickness')
    r_b = _length_mm(spec.bottom_corner_radius, 'bottom_corner_radius', allow_zero=True)
    trim = _length_mm(spec.trim_allowance, 'trim_allowance', allow_zero=True)

    if r_b >= 0.5 * d_f:
        raise ValueError(f'bottom_corner_radius ({r_b:.2f} mm) must be < half cup_diameter ({0.5 * d_f:.2f} mm).')

    d_flange = None
    if spec.flange_diameter is not None:
        d_flange = _length_mm(spec.flange_diameter, 'flange_diameter')
        if d_flange <= d_f:
            raise ValueError(f'flange_diameter ({d_flange:.2f} mm) must exceed cup_diameter ({d_f:.2f} mm).')

    margin = float(spec.ldr_margin)
    if not math.isfinite(margin) or not (0.5 <= margin <= 1.0):
        raise ValueError(f'ldr_margin must be in [0.5, 1.0], got {margin}.')

    # Blank diameter by constant surface area (Schuler / Lange)
    h_eff = h_f + trim
    area_term = (d_f ** 2) + 4.0 * d_f * h_eff - 1.72 * r_b * d_f - 0.56 * (r_b ** 2)
    if d_flange is not None:
        area_term += (d_flange ** 2) - (d_f ** 2)
    d_blank = math.sqrt(max(d_f ** 2, area_term))
    beta_total = d_blank / d_f

    max_b1 = max(1.15, mat.ldr_first * margin)
    max_br = max(1.08, mat.ldr_redraw * margin)

    # Determine number of redraw stages & geometric diameter progression
    if beta_total <= max_b1:
        diameters = [d_blank, d_f]
    else:
        n_redraw = max(1, int(math.ceil(math.log(beta_total / max_b1) / math.log(max_br))))
        # Spread total ratio smoothly with stage 1 at <= max_b1 and equal redraws
        b1 = min(max_b1, beta_total / (max_br ** (n_redraw - 1)) if n_redraw > 1 else max_b1)
        b1 = min(max_b1, max(1.2, b1))
        br = (beta_total / b1) ** (1.0 / float(n_redraw))
        ratios = np.array([b1] + [br] * n_redraw, dtype=float)
        diameters = [d_blank]
        cur_d = d_blank
        for r in ratios:
            cur_d = cur_d / float(r)
            diameters.append(cur_d)
        diameters[-1] = d_f

    k_fm_base = 0.5 * (mat.yield_strength_mpa + mat.uts_mpa)
    mu = mat.friction_mu
    stages: list[DrawStageResult] = []
    warnings: list[str] = []

    for idx in range(len(diameters) - 1):
        d_in, d_out = diameters[idx], diameters[idx + 1]
        beta_k = d_in / d_out
        kind = 'first_draw' if idx == 0 else f'redraw_{idx}'
        r_die = max(4.0 * t_0, 0.08 * (d_in - d_out))
        h_k = max(0.0, (d_blank ** 2 - d_out ** 2) / (4.0 * d_out))

        # Blank-holder area & force (N)
        if idx == 0:
            a_bh_mm2 = max(0.0, 0.25 * math.pi * (d_in ** 2 - (d_out + 2.0 * r_die) ** 2))
            f_bh_n = mat.blank_holder_pressure_mpa * a_bh_mm2
        else:
            # Redraw sleeve holds annular ring between d_in and d_out
            a_bh_mm2 = max(0.0, 0.25 * math.pi * (d_in ** 2 - d_out ** 2))
            f_bh_n = 0.6 * mat.blank_holder_pressure_mpa * a_bh_mm2

        # Mild work hardening per redraw (capped at UTS)
        k_fm = min(mat.uts_mpa, k_fm_base * (1.0 + 0.06 * idx))
        fric_term = (2.0 * mu * f_bh_n) / (math.pi * d_in * t_0 * k_fm) if d_in > 0.0 else 0.0
        bend_term = t_0 / (2.0 * r_die)
        # Siebel drawing force (N = MPa * mm^2)
        f_draw_n = (
            math.pi
            * d_out
            * t_0
            * k_fm
            * (math.exp(mu * math.pi * 0.5) * (math.log(beta_k) + fric_term) + bend_term)
        )
        f_tear_n = math.pi * d_out * t_0 * mat.uts_mpa
        sf_tear = f_tear_n / f_draw_n if f_draw_n > 0.0 else float('inf')

        stages.append(
            DrawStageResult(
                stage_index=idx + 1,
                stage_kind=kind,
                inlet_diameter_mm=d_in,
                outlet_diameter_mm=d_out,
                stage_draw_ratio=beta_k,
                cup_height_mm=h_k,
                die_radius_mm=r_die,
                blank_holder_force_kn=f_bh_n / 1000.0,
                siebel_draw_force_kn=f_draw_n / 1000.0,
                total_press_force_kn=(f_draw_n + f_bh_n) / 1000.0,
                wall_tearing_limit_kn=f_tear_n / 1000.0,
                tearing_safety_factor=sf_tear,
                is_safe=sf_tear >= 1.15,
            )
        )
        if sf_tear < 1.15:
            warnings.append(
                f'Stage {idx + 1} ({kind}) low punch-bottom tearing SF={sf_tear:.2f} (< 1.15); '
                f'reduce draw ratio or add intermediate anneal.'
            )

    if len(stages) >= 3:
        warnings.append(
            f'{len(stages)} draw stages required (beta_total={beta_total:.2f}); '
            f'consider inter-stage annealing to restore ductility.'
        )

    ironing_res: IroningResult | None = None
    if spec.target_wall_thickness is not None:
        t_final = _length_mm(spec.target_wall_thickness, 'target_wall_thickness')
        if t_final >= t_0:
            raise ValueError(
                f'target_wall_thickness ({t_final:.3f} mm) must be < blank_thickness ({t_0:.3f} mm) for ironing.'
            )
        alpha_deg = float(spec.ironing_die_half_angle_deg)
        if not math.isfinite(alpha_deg) or not (2.0 <= alpha_deg <= 30.0):
            raise ValueError('ironing_die_half_angle_deg must be in [2, 30] deg.')
        red_pct = ((t_0 - t_final) / t_0) * 100.0
        k_iron = min(mat.uts_mpa, 0.85 * mat.uts_mpa)
        f_iron_n = (
            math.pi
            * d_f
            * t_final
            * k_iron
            * math.log(t_0 / t_final)
            * (1.0 + mu / math.tan(math.radians(alpha_deg)))
        )
        f_tear_iron_n = math.pi * d_f * t_final * mat.uts_mpa
        sf_iron = f_tear_iron_n / f_iron_n
        iron_ok = (red_pct <= 40.0) and (sf_iron >= 1.15)
        ironing_res = IroningResult(
            inlet_wall_mm=t_0,
            outlet_wall_mm=t_final,
            wall_reduction_pct=red_pct,
            ironing_force_kn=f_iron_n / 1000.0,
            wall_tearing_limit_kn=f_tear_iron_n / 1000.0,
            tearing_safety_factor=sf_iron,
            is_feasible=iron_ok,
        )
        if red_pct > 40.0:
            warnings.append(
                f'Single-pass ironing reduction ({red_pct:.1f}% > 40%) exceeds limit; split into 2 ironing rings.'
            )
        if sf_iron < 1.15:
            warnings.append(f'Wall-ironing tearing SF={sf_iron:.2f} (< 1.15); reduce thinning per ring.')

    peak_kn = max(s.total_press_force_kn for s in stages)
    if ironing_res is not None:
        peak_kn = max(peak_kn, ironing_res.ironing_force_kn)
    min_sf = min(s.tearing_safety_factor for s in stages)
    if ironing_res is not None:
        min_sf = min(min_sf, ironing_res.tearing_safety_factor)
    feasible = all(s.is_safe for s in stages) and (ironing_res is None or ironing_res.is_feasible)

    return DeepDrawScheduleResult(
        material_name=mat.name,
        blank_diameter_mm=d_blank,
        blank_thickness_mm=t_0,
        final_cup_diameter_mm=d_f,
        final_cup_height_mm=h_f,
        total_draw_ratio=beta_total,
        num_stages=len(stages),
        stages=tuple(stages),
        peak_press_tonnage_tonnes=peak_kn / 9.80665,
        min_tearing_safety_factor=min_sf,
        ironing=ironing_res,
        is_feasible=feasible,
        warnings=tuple(warnings),
    )
