"""Routing v8: Industrial Piping Thermal Expansion Loops (U/L/Z) & ASME B31.3 Flexibility.

Pure Python + NumPy piping flexibility & thermal expansion analyzer:
- ASME B31.3 thermal growth dL = alpha * L * dT
- Allowable displacement stress range S_A = f * (1.25 * S_c + 0.25 * S_h)
  with cycle-life reduction factor f (ASME B31.3 Table 302.3.5)
- Elbow flexibility characteristic h, flexibility factor k, and Appendix D
  in-plane / out-of-plane stress intensification factors (SIF)
- Guided-cantilever minimum expansion leg length L_leg, expansion stress S_E,
  margin of safety, and anchor reaction force for L-bend, Z-bend, and U-loop

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

from kenforma.units import meter


def _length_m(value: Any, name: str) -> float:
    """Validate a Pint length Quantity and return its magnitude in meters."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_m = float(value.to(meter).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_m) or val_m <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 m, got {val_m}.')
    return val_m


@dataclass(frozen=True)
class B313PipeMaterial:
    """ASME B31.3 pipe material properties."""

    name: str
    youngs_modulus_gpa: float
    alpha_per_c: float
    s_cold_mpa: float
    s_hot_mpa: float

    def __post_init__(self) -> None:
        for fname in ('youngs_modulus_gpa', 'alpha_per_c', 's_cold_mpa', 's_hot_mpa'):
            v = getattr(self, fname)
            if not math.isfinite(v) or v <= 0.0:
                raise ValueError(f'{fname} must be finite and > 0.')

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


B313_PIPE_MATERIALS: dict[str, B313PipeMaterial] = {
    'a106_b': B313PipeMaterial('Carbon Steel A106 Gr.B', 203.4, 11.7e-6, 137.9, 137.9),
    'a312_316l': B313PipeMaterial('Stainless Steel 316L', 195.1, 16.0e-6, 115.1, 104.8),
    'a312_304': B313PipeMaterial('Stainless Steel 304', 195.1, 17.2e-6, 137.9, 115.1),
    'a335_p11': B313PipeMaterial('Chrome-Moly A335 P11', 205.0, 12.1e-6, 137.9, 128.0),
    'b241_6061_t6': B313PipeMaterial('Aluminum 6061-T6', 68.9, 23.6e-6, 96.5, 72.0),
    'b88_copper': B313PipeMaterial('Copper Type L', 117.2, 16.6e-6, 41.4, 34.5),
}


def _resolve_material(material: B313PipeMaterial | str) -> B313PipeMaterial:
    if isinstance(material, B313PipeMaterial):
        return material
    if isinstance(material, str):
        key = material.strip().lower()
        if key in B313_PIPE_MATERIALS:
            return B313_PIPE_MATERIALS[key]
        raise ValueError(
            f'Unknown material {material!r}. Available: {", ".join(sorted(B313_PIPE_MATERIALS))}.'
        )
    raise TypeError(f'material must be B313PipeMaterial or str, got {type(material).__name__}.')


@dataclass(frozen=True)
class PipeExpansionLoopSpec:
    """ASME B31.3 pipe thermal expansion loop specification (Pint lengths)."""

    run_length: Any
    outer_diameter: Any
    wall_thickness: Any
    install_temp_c: float = 20.0
    operating_temp_c: float = 180.0
    loop_type: str = 'U'
    leg_length: Any = None
    bend_radius_factor: float = 1.5
    thermal_cycles: int = 7000
    sustained_stress_mpa: float | None = None
    material: B313PipeMaterial | str = 'a106_b'


@dataclass(frozen=True)
class PipeExpansionLoopResult:
    """ASME B31.3 thermal expansion & guided-cantilever loop evaluation."""

    material_name: str
    loop_type: str
    run_length_m: float
    outer_diameter_mm: float
    wall_thickness_mm: float
    delta_t_c: float
    thermal_growth_mm: float
    cycle_reduction_factor_f: float
    allowable_stress_range_mpa: float
    elbow_characteristic_h: float
    elbow_flexibility_k: float
    elbow_sif_inplane: float
    elbow_sif_outplane: float
    min_required_leg_length_m: float
    actual_leg_length_m: float
    expansion_stress_mpa: float
    stress_ratio: float
    is_acceptable: bool
    anchor_reaction_force_n: float
    b313_screening_lhs: float
    b313_screening_passes: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


def _cycle_factor_f(thermal_cycles: int) -> float:
    """ASME B31.3 Eq. (1c) stress-range reduction factor f."""
    if not isinstance(thermal_cycles, int) or isinstance(thermal_cycles, bool) or thermal_cycles < 1:
        raise ValueError(f'thermal_cycles must be an int >= 1, got {thermal_cycles!r}.')
    if thermal_cycles <= 7000:
        return 1.0
    return float(max(0.15, min(1.0, 6.0 * (float(thermal_cycles) ** -0.2))))


def _loop_coefficients(loop_type: str) -> tuple[float, float, float]:
    """Return (stress_coeff, force_coeff, added_pipe_mult) for L, Z, or U loop.

    Guided-cantilever stress: S_E = sif * stress_coeff * E * D_o * dL / L_leg^2
    Anchor reaction force:    F   = force_coeff * E * I * dL / L_leg^3
    """
    key = loop_type.strip().upper()
    if key == 'L':
        return 1.5, 12.0, 1.0
    if key == 'Z':
        return 1.0, 8.0, 1.0
    if key == 'U':
        return 0.75, 6.0, 2.0
    raise ValueError(f"loop_type must be 'L', 'Z', or 'U', got {loop_type!r}.")


def analyze_pipe_expansion_loop(spec: PipeExpansionLoopSpec) -> PipeExpansionLoopResult:
    """Analyze thermal expansion stress, minimum leg length & anchor force per ASME B31.3."""
    if not isinstance(spec, PipeExpansionLoopSpec):
        raise TypeError(f'spec must be PipeExpansionLoopSpec, got {type(spec).__name__}.')

    mat = _resolve_material(spec.material)
    run_m = _length_m(spec.run_length, 'run_length')
    d_o_m = _length_m(spec.outer_diameter, 'outer_diameter')
    t_m = _length_m(spec.wall_thickness, 'wall_thickness')
    if 2.0 * t_m >= d_o_m:
        raise ValueError(
            f'wall_thickness ({t_m * 1000.0:.2f} mm) must be < half outer_diameter ({d_o_m * 500.0:.2f} mm).'
        )

    t_inst, t_op = float(spec.install_temp_c), float(spec.operating_temp_c)
    if not (math.isfinite(t_inst) and math.isfinite(t_op)):
        raise ValueError('install_temp_c and operating_temp_c must be finite.')
    dt_c = abs(t_op - t_inst)
    if dt_c <= 0.0:
        raise ValueError('operating_temp_c must differ from install_temp_c (non-zero delta_T).')

    brf = float(spec.bend_radius_factor)
    if not math.isfinite(brf) or brf < 1.0:
        raise ValueError(f'bend_radius_factor must be >= 1.0, got {brf}.')

    loop_key = spec.loop_type.strip().upper()
    c_stress, c_force, added_mult = _loop_coefficients(loop_key)
    f_cyc = _cycle_factor_f(spec.thermal_cycles)

    # ASME B31.3 Eq. (1a) / (1b) allowable displacement stress range S_A (MPa)
    s_a = f_cyc * (1.25 * mat.s_cold_mpa + 0.25 * mat.s_hot_mpa)
    if spec.sustained_stress_mpa is not None:
        s_l = float(spec.sustained_stress_mpa)
        if not math.isfinite(s_l) or s_l < 0.0:
            raise ValueError('sustained_stress_mpa must be finite and >= 0.')
        if s_l < mat.s_hot_mpa:
            s_a = f_cyc * (1.25 * (mat.s_cold_mpa + mat.s_hot_mpa) - s_l)

    # Thermal growth (m)
    dl_m = mat.alpha_per_c * run_m * dt_c

    # Pipe section properties
    d_i_m = d_o_m - 2.0 * t_m
    r2_m = 0.5 * (d_o_m - t_m)
    i_m4 = (math.pi / 64.0) * (d_o_m ** 4 - d_i_m ** 4)

    # ASME B31.3 Appendix D elbow flexibility & SIF
    r_bend_m = brf * d_o_m
    h_char = (t_m * r_bend_m) / (r2_m ** 2)
    k_flex = max(1.0, 1.65 / h_char)
    sif_in = max(1.0, 0.9 / (h_char ** (2.0 / 3.0)))
    sif_out = max(1.0, 0.75 / (h_char ** (2.0 / 3.0)))

    e_mpa = mat.youngs_modulus_gpa * 1000.0
    e_pa = mat.youngs_modulus_gpa * 1e9

    # Minimum required expansion leg length (m) so S_E <= S_A
    l_min_m = math.sqrt((sif_in * c_stress * e_mpa * d_o_m * dl_m) / s_a)
    l_actual_m = l_min_m if spec.leg_length is None else _length_m(spec.leg_length, 'leg_length')

    s_e_mpa = sif_in * c_stress * e_mpa * d_o_m * dl_m / (l_actual_m ** 2)
    stress_ratio = s_e_mpa / s_a
    f_anchor_n = c_force * e_pa * i_m4 * dl_m / (l_actual_m ** 3)

    # ASME B31.3 Clause 319.4.1(c) simplified flexibility screening: D_mm * y_mm / (L_tot - U)^2 <= 208.3
    d_mm = d_o_m * 1000.0
    dl_mm = dl_m * 1000.0
    l_total_m = run_m + added_mult * l_actual_m
    u_anchor_m = run_m if loop_key == 'U' else math.hypot(run_m, l_actual_m)
    denom = max(1e-6, (l_total_m - u_anchor_m) ** 2)
    screening_lhs = (d_mm * dl_mm) / denom
    screening_passes = screening_lhs <= 208.3

    warnings: list[str] = []
    if stress_ratio > 1.0:
        warnings.append(
            f'Expansion stress ({s_e_mpa:.1f} MPa) exceeds ASME B31.3 S_A ({s_a:.1f} MPa); '
            f'increase leg length to >= {l_min_m:.2f} m.'
        )
    if sif_in > 2.5:
        warnings.append(
            f'High elbow stress intensification factor (i_i={sif_in:.2f}); consider thicker wall or larger R/D.'
        )
    if not screening_passes:
        warnings.append(
            f'ASME B31.3 319.4.1(c) simplified screening ({screening_lhs:.1f} > 208.3); formal flexibility analysis advised.'
        )

    return PipeExpansionLoopResult(
        material_name=mat.name,
        loop_type=loop_key,
        run_length_m=run_m,
        outer_diameter_mm=d_mm,
        wall_thickness_mm=t_m * 1000.0,
        delta_t_c=dt_c,
        thermal_growth_mm=dl_mm,
        cycle_reduction_factor_f=f_cyc,
        allowable_stress_range_mpa=s_a,
        elbow_characteristic_h=h_char,
        elbow_flexibility_k=k_flex,
        elbow_sif_inplane=sif_in,
        elbow_sif_outplane=sif_out,
        min_required_leg_length_m=l_min_m,
        actual_leg_length_m=l_actual_m,
        expansion_stress_mpa=s_e_mpa,
        stress_ratio=stress_ratio,
        is_acceptable=stress_ratio <= 1.0,
        anchor_reaction_force_n=f_anchor_n,
        b313_screening_lhs=screening_lhs,
        b313_screening_passes=screening_passes,
        warnings=tuple(warnings),
    )


def compare_loop_configurations(
    run_length: Any,
    outer_diameter: Any,
    wall_thickness: Any,
    *,
    install_temp_c: float = 20.0,
    operating_temp_c: float = 180.0,
    leg_length: Any = None,
    material: B313PipeMaterial | str = 'a106_b',
) -> list[dict[str, Any]]:
    """Compare L-bend, Z-bend, and U-loop expansion stress and anchor force."""
    rows: list[dict[str, Any]] = []
    for lt in ('L', 'Z', 'U'):
        res = analyze_pipe_expansion_loop(
            PipeExpansionLoopSpec(
                run_length=run_length,
                outer_diameter=outer_diameter,
                wall_thickness=wall_thickness,
                install_temp_c=install_temp_c,
                operating_temp_c=operating_temp_c,
                loop_type=lt,
                leg_length=leg_length,
                material=material,
            )
        )
        rows.append(
            {
                'loop_type': lt,
                'min_required_leg_length_m': res.min_required_leg_length_m,
                'expansion_stress_mpa': res.expansion_stress_mpa,
                'anchor_reaction_force_n': res.anchor_reaction_force_n,
                'is_acceptable': res.is_acceptable,
            }
        )
    # Normalize anchor force relative to L-bend using NumPy
    forces = np.array([r['anchor_reaction_force_n'] for r in rows], dtype=float)
    rel = forces / forces[0]
    for row, ratio in zip(rows, rel):
        row['relative_anchor_force'] = float(ratio)
    return rows
