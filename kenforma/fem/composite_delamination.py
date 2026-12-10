"""Composite Free-Edge Delamination, B-K Mixed-Mode Fracture & CAI Engine.

Pure-Python + NumPy composite fracture & damage-tolerance engine covering:
- Laminate resin/fiber presets (``im7_8552_epoxy``, ``t800_3900_toughened``,
  ``as4_peek_thermoplastic``, ``e_glass_epoxy``).
- Free-edge interlaminar shear (``tau_xz``) & peel (``sigma_zz``) onset index.
- Benzeggagh-Kenane (B-K) mixed-mode fracture toughness ``G_c`` & delamination
  growth margin ``G_T / G_c``.
- Compression After Impact (CAI) knockdown vs impact energy (J/mm) &
  Hart-Smith bearing-bypass interaction envelope.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


@dataclass(frozen=True)
class CompositeFracturePreset:
    """Composite interlaminar fracture toughness & CAI damage-tolerance preset."""

    name: str
    g_ic_j_m2: float
    g_iic_j_m2: float
    bk_eta: float
    ilss_mpa: float
    peel_strength_mpa: float
    undamaged_comp_mpa: float
    cai_floor_fraction: float
    cai_decay_mm_per_j: float
    bearing_strength_mpa: float
    bypass_tensile_mpa: float


COMPOSITE_FRACTURE_PRESETS: dict[str, CompositeFracturePreset] = {
    'im7_8552_epoxy': CompositeFracturePreset('im7_8552_epoxy', 240.0, 790.0, 1.45, 92.0, 62.0, 680.0, 0.36, 0.14, 720.0, 580.0),
    't800_3900_toughened': CompositeFracturePreset('t800_3900_toughened', 520.0, 1450.0, 1.60, 105.0, 74.0, 710.0, 0.48, 0.10, 760.0, 620.0),
    'as4_peek_thermoplastic': CompositeFracturePreset('as4_peek_thermoplastic', 1100.0, 2100.0, 2.00, 110.0, 82.0, 640.0, 0.56, 0.08, 700.0, 560.0),
    'e_glass_epoxy': CompositeFracturePreset('e_glass_epoxy', 190.0, 650.0, 1.35, 65.0, 48.0, 420.0, 0.42, 0.12, 480.0, 390.0),
}


def get_composite_fracture_preset(name: str) -> CompositeFracturePreset:
    if name not in COMPOSITE_FRACTURE_PRESETS:
        raise KeyError(f'Unknown composite {name!r}; expected one of {sorted(COMPOSITE_FRACTURE_PRESETS)}.')
    return COMPOSITE_FRACTURE_PRESETS[name]


@dataclass(frozen=True)
class CompositeDelamSpec:
    """Composite free-edge delamination, B-K fracture, CAI & bearing-bypass spec."""

    material: str
    laminate_thickness_mm: float
    applied_g_i_j_m2: float
    applied_g_ii_j_m2: float
    free_edge_shear_mpa: float = 35.0
    free_edge_peel_mpa: float = 20.0
    impact_energy_j: float = 25.0
    applied_comp_stress_mpa: float = 260.0
    bearing_stress_mpa: float = 240.0
    bypass_stress_mpa: float = 150.0


@dataclass(frozen=True)
class CompositeDelamResult:
    """B-K mixed-mode fracture, free-edge onset, CAI & bearing-bypass summary."""

    material_name: str
    mode_mixity_ratio: float
    applied_g_total_j_m2: float
    bk_critical_gc_j_m2: float
    delam_growth_sf: float
    free_edge_ye_index: float
    free_edge_ok: bool
    normalized_impact_j_per_mm: float
    cai_knockdown_factor: float
    cai_allowable_mpa: float
    cai_margin_sf: float
    bearing_bypass_index: float
    bearing_bypass_ok: bool
    passes_damage_tolerance: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'material_name': self.material_name,
            'mode_mixity_ratio': round(self.mode_mixity_ratio, 4),
            'applied_g_total_j_m2': round(self.applied_g_total_j_m2, 2),
            'bk_critical_gc_j_m2': round(self.bk_critical_gc_j_m2, 2),
            'delam_growth_sf': round(self.delam_growth_sf, 3),
            'free_edge_ye_index': round(self.free_edge_ye_index, 4),
            'free_edge_ok': self.free_edge_ok,
            'normalized_impact_j_per_mm': round(self.normalized_impact_j_per_mm, 3),
            'cai_knockdown_factor': round(self.cai_knockdown_factor, 4),
            'cai_allowable_mpa': round(self.cai_allowable_mpa, 2),
            'cai_margin_sf': round(self.cai_margin_sf, 3),
            'bearing_bypass_index': round(self.bearing_bypass_index, 4),
            'bearing_bypass_ok': self.bearing_bypass_ok,
            'passes_damage_tolerance': self.passes_damage_tolerance,
            'warnings': list(self.warnings),
        }


def benzeggagh_kenane_gc(g_ic: float, g_iic: float, eta: float, mode_mixity: float) -> float:
    """Compute B-K mixed-mode critical fracture toughness G_c (J/m^2)."""
    b = float(mode_mixity)
    if not (0.0 <= b <= 1.0):
        raise ValueError(f'mode_mixity must be in [0, 1], got {b}.')
    return g_ic + (g_iic - g_ic) * (b ** eta)


def analyze_composite_delamination(spec: CompositeDelamSpec) -> CompositeDelamResult:
    """Evaluate B-K delamination growth, Ye free-edge onset, CAI & bearing-bypass."""
    mat = get_composite_fracture_preset(spec.material)
    t_mm = _pos(spec.laminate_thickness_mm, 'laminate_thickness_mm')
    g_i = _pos(spec.applied_g_i_j_m2, 'applied_g_i_j_m2', allow_zero=True)
    g_ii = _pos(spec.applied_g_ii_j_m2, 'applied_g_ii_j_m2', allow_zero=True)
    g_tot = g_i + g_ii
    if g_tot <= 0.0:
        raise ValueError('At least one of applied_g_i_j_m2 or applied_g_ii_j_m2 must be > 0.')
    tau_fe = _pos(spec.free_edge_shear_mpa, 'free_edge_shear_mpa', allow_zero=True)
    sig_fe = float(spec.free_edge_peel_mpa)
    e_imp = _pos(spec.impact_energy_j, 'impact_energy_j', allow_zero=True)
    sig_c = _pos(spec.applied_comp_stress_mpa, 'applied_comp_stress_mpa')
    sig_brg = _pos(spec.bearing_stress_mpa, 'bearing_stress_mpa', allow_zero=True)
    sig_byp = _pos(spec.bypass_stress_mpa, 'bypass_stress_mpa', allow_zero=True)

    mixity = g_ii / g_tot
    gc = benzeggagh_kenane_gc(mat.g_ic_j_m2, mat.g_iic_j_m2, mat.bk_eta, mixity)
    delam_sf = gc / g_tot

    # Quadratic Ye free-edge delamination initiation index (compressive peel suppressed)
    peel_term = max(sig_fe, 0.0) / mat.peel_strength_mpa
    ye_idx = (peel_term ** 2) + ((tau_fe / mat.ilss_mpa) ** 2)
    fe_ok = ye_idx < 1.0

    # Exponential CAI knockdown vs normalized impact energy E_imp / t (J/mm)
    norm_imp = e_imp / t_mm
    cai_kd = mat.cai_floor_fraction + (1.0 - mat.cai_floor_fraction) * math.exp(-mat.cai_decay_mm_per_j * norm_imp)
    cai_allow = mat.undamaged_comp_mpa * cai_kd
    cai_sf = cai_allow / sig_c

    # Hart-Smith linear bearing-bypass interaction
    bb_idx = max(sig_brg / mat.bearing_strength_mpa, sig_byp / mat.bypass_tensile_mpa + 0.35 * (sig_brg / mat.bearing_strength_mpa))
    bb_ok = bb_idx <= 1.0

    warnings: list[str] = []
    if delam_sf < 1.0:
        warnings.append(f'B-K delamination growth predicted (G_T={g_tot:.1f} > G_c={gc:.1f} J/m^2).')
    if not fe_ok:
        warnings.append(f'Free-edge Ye delamination index ({ye_idx:.2f}) >= 1.0.')
    if cai_sf < 1.0:
        warnings.append(f'CAI compression stress ({sig_c:.1f} MPa) exceeds allowable ({cai_allow:.1f} MPa).')
    if not bb_ok:
        warnings.append(f'Bearing-bypass interaction ({bb_idx:.2f}) > 1.0.')

    return CompositeDelamResult(
        material_name=mat.name, mode_mixity_ratio=mixity, applied_g_total_j_m2=g_tot,
        bk_critical_gc_j_m2=gc, delam_growth_sf=delam_sf, free_edge_ye_index=ye_idx,
        free_edge_ok=fe_ok, normalized_impact_j_per_mm=norm_imp, cai_knockdown_factor=cai_kd,
        cai_allowable_mpa=cai_allow, cai_margin_sf=cai_sf, bearing_bypass_index=bb_idx,
        bearing_bypass_ok=bb_ok, passes_damage_tolerance=(delam_sf >= 1.0 and fe_ok and cai_sf >= 1.0 and bb_ok),
        warnings=tuple(warnings),
    )


__all__ = [
    'COMPOSITE_FRACTURE_PRESETS', 'CompositeDelamResult', 'CompositeDelamSpec',
    'CompositeFracturePreset', 'analyze_composite_delamination',
    'benzeggagh_kenane_gc', 'get_composite_fracture_preset',
]
