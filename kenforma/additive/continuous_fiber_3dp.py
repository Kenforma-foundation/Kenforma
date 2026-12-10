"""Continuous-Fiber (CFRP/Kevlar/Fiberglass) 3DP Anisotropic Layup Engine.

Pure-Python + NumPy additive manufacturing engine covering:
- Continuous fiber/matrix presets (``carbon_onyx``, ``kevlar_onyx``,
  ``fiberglass_nylon``, ``hsht_fiberglass``).
- Halpin-Tsai & Voigt rule-of-mixtures lamina micromechanics (``E_1``, ``E_2``,
  ``G_12``, ``nu_12``, ``nu_21``, ``sigma_1u``, composite density).
- Classical Laminate Theory (CLT) through-thickness A/D stiffness integration
  for ``concentric`` ring vs ``isotropic`` infill layups (axial & flexural).
- Minimum fiber turn-radius feasibility check and mass/filament cost rollup.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

VALID_FILL_PATTERNS = ('isotropic', 'concentric')


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


def _pos_int(val: Any, name: str, *, minimum: int = 0) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an int, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


@dataclass(frozen=True)
class ContinuousFiberMaterial:
    """Continuous reinforcement fiber + thermoplastic matrix material spec."""

    name: str
    fiber_modulus_gpa: float
    matrix_modulus_gpa: float
    fiber_poisson: float
    matrix_poisson: float
    fiber_density_g_cm3: float
    matrix_density_g_cm3: float
    fiber_uts_mpa: float
    matrix_uts_mpa: float
    min_turn_radius_mm: float
    fiber_bead_width_mm: float
    layer_height_mm: float
    fiber_cost_usd_per_cm3: float
    matrix_cost_usd_per_cm3: float
    default_fiber_vf: float = 0.35


CONTINUOUS_FIBER_PRESETS: dict[str, ContinuousFiberMaterial] = {
    'carbon_onyx': ContinuousFiberMaterial(
        name='carbon_onyx', fiber_modulus_gpa=230.0, matrix_modulus_gpa=2.4,
        fiber_poisson=0.20, matrix_poisson=0.35, fiber_density_g_cm3=1.78,
        matrix_density_g_cm3=1.20, fiber_uts_mpa=2800.0, matrix_uts_mpa=40.0,
        min_turn_radius_mm=4.5, fiber_bead_width_mm=0.90, layer_height_mm=0.125,
        fiber_cost_usd_per_cm3=2.80, matrix_cost_usd_per_cm3=0.24, default_fiber_vf=0.35,
    ),
    'kevlar_onyx': ContinuousFiberMaterial(
        name='kevlar_onyx', fiber_modulus_gpa=112.0, matrix_modulus_gpa=2.4,
        fiber_poisson=0.36, matrix_poisson=0.35, fiber_density_g_cm3=1.44,
        matrix_density_g_cm3=1.20, fiber_uts_mpa=2900.0, matrix_uts_mpa=40.0,
        min_turn_radius_mm=3.5, fiber_bead_width_mm=0.90, layer_height_mm=0.100,
        fiber_cost_usd_per_cm3=1.90, matrix_cost_usd_per_cm3=0.24, default_fiber_vf=0.35,
    ),
    'fiberglass_nylon': ContinuousFiberMaterial(
        name='fiberglass_nylon', fiber_modulus_gpa=72.0, matrix_modulus_gpa=1.7,
        fiber_poisson=0.22, matrix_poisson=0.39, fiber_density_g_cm3=2.55,
        matrix_density_g_cm3=1.14, fiber_uts_mpa=2000.0, matrix_uts_mpa=36.0,
        min_turn_radius_mm=3.0, fiber_bead_width_mm=0.90, layer_height_mm=0.100,
        fiber_cost_usd_per_cm3=1.10, matrix_cost_usd_per_cm3=0.18, default_fiber_vf=0.35,
    ),
    'hsht_fiberglass': ContinuousFiberMaterial(
        name='hsht_fiberglass', fiber_modulus_gpa=86.0, matrix_modulus_gpa=2.4,
        fiber_poisson=0.22, matrix_poisson=0.35, fiber_density_g_cm3=2.48,
        matrix_density_g_cm3=1.20, fiber_uts_mpa=2400.0, matrix_uts_mpa=40.0,
        min_turn_radius_mm=3.2, fiber_bead_width_mm=0.90, layer_height_mm=0.125,
        fiber_cost_usd_per_cm3=1.65, matrix_cost_usd_per_cm3=0.24, default_fiber_vf=0.35,
    ),
}


def get_continuous_fiber_preset(name: str) -> ContinuousFiberMaterial:
    """Return a named continuous-fiber 3DP material preset."""
    if name not in CONTINUOUS_FIBER_PRESETS:
        raise KeyError(f'Unknown preset {name!r}; expected one of {sorted(CONTINUOUS_FIBER_PRESETS)}.')
    return CONTINUOUS_FIBER_PRESETS[name]


@dataclass(frozen=True)
class PlyMicromechanicsResult:
    """Halpin-Tsai / rule-of-mixtures orthotropic lamina properties."""

    material_name: str
    fiber_volume_fraction: float
    e1_gpa: float
    e2_gpa: float
    g12_gpa: float
    nu12: float
    nu21: float
    sigma_1u_mpa: float
    density_g_cm3: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'material_name': self.material_name, 'fiber_volume_fraction': round(self.fiber_volume_fraction, 4),
            'e1_gpa': round(self.e1_gpa, 4), 'e2_gpa': round(self.e2_gpa, 4),
            'g12_gpa': round(self.g12_gpa, 4), 'nu12': round(self.nu12, 4),
            'nu21': round(self.nu21, 5), 'sigma_1u_mpa': round(self.sigma_1u_mpa, 2),
            'density_g_cm3': round(self.density_g_cm3, 4),
        }


@dataclass(frozen=True)
class ContinuousFiberLayupSpec:
    """Continuous-fiber 3DP sandwich layup & geometry specification."""

    material: ContinuousFiberMaterial
    part_length_mm: float
    part_width_mm: float
    fill_pattern: str = 'isotropic'
    floor_layers: int = 4
    roof_layers: int = 4
    lower_fiber_layers: int = 4
    upper_fiber_layers: int = 4
    core_matrix_layers: int = 16
    core_infill_fraction: float = 0.37
    concentric_rings: int = 3
    fiber_angles_deg: tuple[float, ...] = (0.0, 45.0, 90.0, -45.0)
    fiber_volume_fraction: float | None = None
    min_feature_radius_mm: float = 6.0


@dataclass(frozen=True)
class ContinuousFiberLayupResult:
    """Anisotropic stiffness, turn-radius feasibility & mass/cost rollup."""

    material_name: str
    fill_pattern: str
    total_layers: int
    total_fiber_layers: int
    total_thickness_mm: float
    effective_fiber_coverage: float
    ply: PlyMicromechanicsResult
    ex_axial_gpa: float
    ey_axial_gpa: float
    ex_flexural_gpa: float
    ey_flexural_gpa: float
    gxy_inplane_gpa: float
    flexural_rigidity_d11_n_mm: float
    turn_radius_feasible: bool
    turn_radius_margin_mm: float
    feasibility_warnings: tuple[str, ...]
    fiber_volume_cm3: float
    matrix_volume_cm3: float
    fiber_length_m: float
    total_mass_g: float
    fiber_mass_fraction: float
    fiber_cost_usd: float
    matrix_cost_usd: float
    total_cost_usd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'material_name': self.material_name, 'fill_pattern': self.fill_pattern,
            'total_layers': self.total_layers, 'total_fiber_layers': self.total_fiber_layers,
            'total_thickness_mm': round(self.total_thickness_mm, 3),
            'effective_fiber_coverage': round(self.effective_fiber_coverage, 4),
            'ply': self.ply.to_dict(),
            'ex_axial_gpa': round(self.ex_axial_gpa, 4), 'ey_axial_gpa': round(self.ey_axial_gpa, 4),
            'ex_flexural_gpa': round(self.ex_flexural_gpa, 4), 'ey_flexural_gpa': round(self.ey_flexural_gpa, 4),
            'gxy_inplane_gpa': round(self.gxy_inplane_gpa, 4),
            'flexural_rigidity_d11_n_mm': round(self.flexural_rigidity_d11_n_mm, 2),
            'turn_radius_feasible': self.turn_radius_feasible,
            'turn_radius_margin_mm': round(self.turn_radius_margin_mm, 3),
            'feasibility_warnings': list(self.feasibility_warnings),
            'fiber_volume_cm3': round(self.fiber_volume_cm3, 4),
            'matrix_volume_cm3': round(self.matrix_volume_cm3, 4),
            'fiber_length_m': round(self.fiber_length_m, 3),
            'total_mass_g': round(self.total_mass_g, 3),
            'fiber_mass_fraction': round(self.fiber_mass_fraction, 4),
            'fiber_cost_usd': round(self.fiber_cost_usd, 3),
            'matrix_cost_usd': round(self.matrix_cost_usd, 3),
            'total_cost_usd': round(self.total_cost_usd, 3),
        }


def compute_ply_micromechanics(
    material: ContinuousFiberMaterial,
    *,
    fiber_volume_fraction: float | None = None,
    xi_e: float = 2.0,
    xi_g: float = 1.0,
) -> PlyMicromechanicsResult:
    """Compute Halpin-Tsai / rule-of-mixtures orthotropic lamina properties."""
    vf = material.default_fiber_vf if fiber_volume_fraction is None else float(fiber_volume_fraction)
    if not math.isfinite(vf) or not (0.0 < vf < 0.85):
        raise ValueError(f'fiber_volume_fraction must be in (0, 0.85), got {vf!r}.')
    _pos(xi_e, 'xi_e')
    _pos(xi_g, 'xi_g')

    ef, em = _pos(material.fiber_modulus_gpa, 'fiber_modulus_gpa'), _pos(material.matrix_modulus_gpa, 'matrix_modulus_gpa')
    nuf, num = _pos(material.fiber_poisson, 'fiber_poisson'), _pos(material.matrix_poisson, 'matrix_poisson')
    gf, gm = ef / (2.0 * (1.0 + nuf)), em / (2.0 * (1.0 + num))

    e1 = vf * ef + (1.0 - vf) * em
    nu12 = vf * nuf + (1.0 - vf) * num
    eta_e = (ef / em - 1.0) / (ef / em + xi_e)
    e2 = em * (1.0 + xi_e * eta_e * vf) / (1.0 - eta_e * vf)
    eta_g = (gf / gm - 1.0) / (gf / gm + xi_g)
    g12 = gm * (1.0 + xi_g * eta_g * vf) / (1.0 - eta_g * vf)
    nu21 = nu12 * (e2 / e1)
    sigma_1u = vf * material.fiber_uts_mpa + (1.0 - vf) * material.matrix_uts_mpa * (em / ef)
    rho = vf * material.fiber_density_g_cm3 + (1.0 - vf) * material.matrix_density_g_cm3

    return PlyMicromechanicsResult(
        material_name=material.name, fiber_volume_fraction=vf,
        e1_gpa=e1, e2_gpa=e2, g12_gpa=g12, nu12=nu12, nu21=nu21,
        sigma_1u_mpa=sigma_1u, density_g_cm3=rho,
    )


def _isotropic_q(e_gpa: float, nu: float) -> np.ndarray:
    c = e_gpa / (1.0 - nu ** 2)
    g = e_gpa / (2.0 * (1.0 + nu))
    return np.array([[c, nu * c, 0.0], [nu * c, c, 0.0], [0.0, 0.0, g]], dtype=float)


def _transformed_q(ply: PlyMicromechanicsResult, angle_deg: float) -> np.ndarray:
    denom = 1.0 - ply.nu12 * ply.nu21
    q11, q22 = ply.e1_gpa / denom, ply.e2_gpa / denom
    q12, q66 = ply.nu12 * ply.e2_gpa / denom, ply.g12_gpa
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    c2, s2, c4, s4 = c * c, s * s, c ** 4, s ** 4
    qbar11 = q11 * c4 + 2.0 * (q12 + 2.0 * q66) * s2 * c2 + q22 * s4
    qbar22 = q11 * s4 + 2.0 * (q12 + 2.0 * q66) * s2 * c2 + q22 * c4
    qbar12 = (q11 + q22 - 4.0 * q66) * s2 * c2 + q12 * (s4 + c4)
    qbar66 = (q11 + q22 - 2.0 * q12 - 2.0 * q66) * s2 * c2 + q66 * (s4 + c4)
    qbar16 = (q11 - q12 - 2.0 * q66) * s * (c ** 3) + (q12 - q22 + 2.0 * q66) * (s ** 3) * c
    qbar26 = (q11 - q12 - 2.0 * q66) * (s ** 3) * c + (q12 - q22 + 2.0 * q66) * s * (c ** 3)
    return np.array([[qbar11, qbar12, qbar16], [qbar12, qbar22, qbar26], [qbar16, qbar26, qbar66]], dtype=float)


def analyze_continuous_fiber_layup(spec: ContinuousFiberLayupSpec) -> ContinuousFiberLayupResult:
    """Run CLT anisotropic stiffness, turn-radius feasibility & mass/cost rollup."""
    mat = spec.material
    if spec.fill_pattern not in VALID_FILL_PATTERNS:
        raise ValueError(f'fill_pattern must be one of {VALID_FILL_PATTERNS}, got {spec.fill_pattern!r}.')
    length_mm = _pos(spec.part_length_mm, 'part_length_mm')
    width_mm = _pos(spec.part_width_mm, 'part_width_mm')
    n_floor = _pos_int(spec.floor_layers, 'floor_layers', minimum=0)
    n_roof = _pos_int(spec.roof_layers, 'roof_layers', minimum=0)
    n_low_f = _pos_int(spec.lower_fiber_layers, 'lower_fiber_layers', minimum=0)
    n_up_f = _pos_int(spec.upper_fiber_layers, 'upper_fiber_layers', minimum=0)
    n_core = _pos_int(spec.core_matrix_layers, 'core_matrix_layers', minimum=0)
    infill = _pos(spec.core_infill_fraction, 'core_infill_fraction')
    if infill > 1.0:
        raise ValueError(f'core_infill_fraction must be in (0, 1], got {infill}.')
    rings = _pos_int(spec.concentric_rings, 'concentric_rings', minimum=1)
    min_rad = _pos(spec.min_feature_radius_mm, 'min_feature_radius_mm')

    total_layers = n_floor + n_low_f + n_core + n_up_f + n_roof
    total_fiber_layers = n_low_f + n_up_f
    if total_layers <= 0:
        raise ValueError('Total layer count must be > 0.')
    if not spec.fiber_angles_deg:
        raise ValueError('fiber_angles_deg must be non-empty.')

    ply = compute_ply_micromechanics(mat, fiber_volume_fraction=spec.fiber_volume_fraction)
    q_solid_mat = _isotropic_q(mat.matrix_modulus_gpa, mat.matrix_poisson)
    # Gibson-Ashby linear-cellular core stiffness approximation
    q_core_mat = _isotropic_q(mat.matrix_modulus_gpa * (infill ** 1.5), mat.matrix_poisson)

    if spec.fill_pattern == 'concentric':
        coverage = min(1.0, (2.0 * rings * mat.fiber_bead_width_mm) / width_mm)
    else:
        coverage = 0.85  # isotropic fiber infill leaves outer matrix wall shells

    layer_q: list[np.ndarray] = []
    for _ in range(n_floor):
        layer_q.append(q_solid_mat)
    for idx in range(n_low_f):
        ang = 0.0 if spec.fill_pattern == 'concentric' else spec.fiber_angles_deg[idx % len(spec.fiber_angles_deg)]
        layer_q.append(coverage * _transformed_q(ply, ang) + (1.0 - coverage) * q_solid_mat)
    for _ in range(n_core):
        layer_q.append(q_core_mat)
    for idx in range(n_up_f):
        ang = 0.0 if spec.fill_pattern == 'concentric' else spec.fiber_angles_deg[idx % len(spec.fiber_angles_deg)]
        layer_q.append(coverage * _transformed_q(ply, ang) + (1.0 - coverage) * q_solid_mat)
    for _ in range(n_roof):
        layer_q.append(q_solid_mat)

    h_layer = mat.layer_height_mm
    h_total = total_layers * h_layer
    z_bot = -0.5 * h_total
    a_mat = np.zeros((3, 3), dtype=float)
    d_mat = np.zeros((3, 3), dtype=float)
    for k, q_k in enumerate(layer_q):
        z0 = z_bot + k * h_layer
        z1 = z0 + h_layer
        a_mat += q_k * (z1 - z0)
        d_mat += q_k * ((z1 ** 3) - (z0 ** 3)) / 3.0

    ex_ax = float((a_mat[0, 0] - (a_mat[0, 1] ** 2) / a_mat[1, 1]) / h_total)
    ey_ax = float((a_mat[1, 1] - (a_mat[0, 1] ** 2) / a_mat[0, 0]) / h_total)
    gxy = float(a_mat[2, 2] / h_total)
    ex_fl = float(12.0 * (d_mat[0, 0] - (d_mat[0, 1] ** 2) / d_mat[1, 1]) / (h_total ** 3))
    ey_fl = float(12.0 * (d_mat[1, 1] - (d_mat[0, 1] ** 2) / d_mat[0, 0]) / (h_total ** 3))
    d11_n_mm = float(d_mat[0, 0] * 1e3)  # GPa * mm^3 == kN*mm -> *1e3 = N*mm

    # Turn-radius feasibility
    warnings: list[str] = []
    margin = min_rad - mat.min_turn_radius_mm
    if margin < 0.0:
        warnings.append(f'min_feature_radius ({min_rad:.2f} mm) < min_turn_radius ({mat.min_turn_radius_mm:.2f} mm)')
    if width_mm < 2.0 * mat.min_turn_radius_mm:
        warnings.append(f'part_width ({width_mm:.2f} mm) < 2 * min_turn_radius ({2.0 * mat.min_turn_radius_mm:.2f} mm)')
    if spec.fill_pattern == 'concentric' and (rings * mat.fiber_bead_width_mm > 0.5 * width_mm):
        warnings.append('concentric rings exceed half part width; inner rings will be clipped')
    feasible = len(warnings) == 0

    # Mass & filament cost rollup
    area_mm2 = length_mm * width_mm
    layer_vol_cm3 = (area_mm2 * h_layer) * 1e-3
    fiber_lay_vol_cm3 = total_fiber_layers * layer_vol_cm3 * coverage
    fiber_vol_cm3 = fiber_lay_vol_cm3 * ply.fiber_volume_fraction
    matrix_in_fiber_cm3 = fiber_lay_vol_cm3 * (1.0 - ply.fiber_volume_fraction) + total_fiber_layers * layer_vol_cm3 * (1.0 - coverage)
    matrix_vol_cm3 = (n_floor + n_roof) * layer_vol_cm3 + n_core * layer_vol_cm3 * infill + matrix_in_fiber_cm3

    fiber_mass_g = fiber_vol_cm3 * mat.fiber_density_g_cm3
    matrix_mass_g = matrix_vol_cm3 * mat.matrix_density_g_cm3
    total_mass_g = fiber_mass_g + matrix_mass_g
    bead_area_mm2 = mat.fiber_bead_width_mm * h_layer
    fiber_length_m = (fiber_lay_vol_cm3 * 1e3) / (bead_area_mm2 * 1e3)
    fiber_cost = fiber_lay_vol_cm3 * mat.fiber_cost_usd_per_cm3
    matrix_cost = matrix_vol_cm3 * mat.matrix_cost_usd_per_cm3

    return ContinuousFiberLayupResult(
        material_name=mat.name, fill_pattern=spec.fill_pattern,
        total_layers=total_layers, total_fiber_layers=total_fiber_layers,
        total_thickness_mm=h_total, effective_fiber_coverage=coverage, ply=ply,
        ex_axial_gpa=ex_ax, ey_axial_gpa=ey_ax, ex_flexural_gpa=ex_fl, ey_flexural_gpa=ey_fl,
        gxy_inplane_gpa=gxy, flexural_rigidity_d11_n_mm=d11_n_mm,
        turn_radius_feasible=feasible, turn_radius_margin_mm=margin,
        feasibility_warnings=tuple(warnings),
        fiber_volume_cm3=fiber_vol_cm3, matrix_volume_cm3=matrix_vol_cm3,
        fiber_length_m=fiber_length_m, total_mass_g=total_mass_g,
        fiber_mass_fraction=fiber_mass_g / total_mass_g,
        fiber_cost_usd=fiber_cost, matrix_cost_usd=matrix_cost, total_cost_usd=fiber_cost + matrix_cost,
    )


__all__ = [
    'CONTINUOUS_FIBER_PRESETS', 'ContinuousFiberLayupResult', 'ContinuousFiberLayupSpec',
    'ContinuousFiberMaterial', 'PlyMicromechanicsResult', 'VALID_FILL_PATTERNS',
    'analyze_continuous_fiber_layup', 'compute_ply_micromechanics', 'get_continuous_fiber_preset',
]
