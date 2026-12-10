"""Live OCC B-Rep Fatigue Life Engine (Fillet K_t, Goodman/Soderberg, Basquin S-N & Miner Damage).

Extracts live concave fillet radius & section depth directly from an OCC
``TopoDS_Shape`` (computing Neuber notch sensitivity ``q`` and fatigue stress
concentration ``K_f = 1 + q * (K_t - 1)``), then evaluates:
  - Modified Marin endurance limit ``S_e`` (surface, size & reliability factors)
  - Modified Goodman & Soderberg infinite-life safety factors
  - Basquin S-N finite-life cycle count ``N_f``
  - Palmgren-Miner cumulative damage ``D = sum(n_i / N_i)`` across multi-block duty spectra
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Sequence

from kenforma.fem.coupled_structural_brep import (
    compute_fillet_kt,
    extract_structural_section_from_brep,
)


@dataclass(frozen=True)
class FatigueMaterial:
    """High-cycle fatigue S-N material parameters."""

    name: str
    uts_mpa: float
    yield_mpa: float
    endurance_ratio: float
    neuber_sqrt_a_mm05: float
    basquin_slope_b: float


FATIGUE_MATERIALS: dict[str, FatigueMaterial] = {
    'steel_4140': FatigueMaterial('steel_4140', 1020.0, 655.0, 0.50, 0.14, -0.085),
    'aluminum_7075': FatigueMaterial('aluminum_7075', 572.0, 503.0, 0.28, 0.35, -0.105),
    'titanium_ti64': FatigueMaterial('titanium_ti64', 950.0, 880.0, 0.45, 0.22, -0.090),
}


@dataclass(frozen=True)
class StressSpectrumBlock:
    """Single cyclic loading block in a Palmgren-Miner duty spectrum."""

    block_id: str
    nominal_alt_mpa: float
    nominal_mean_mpa: float
    applied_cycles: float

    def __post_init__(self) -> None:
        if self.nominal_alt_mpa < 0.0 or self.applied_cycles < 0.0:
            raise ValueError('nominal_alt_mpa and applied_cycles must be >= 0.')


@dataclass(frozen=True)
class FatigueSpec:
    """Fatigue analysis configuration & Marin modifying factors."""

    material: str = 'steel_4140'
    surface_factor_ka: float = 0.85
    reliability_factor_ke: float = 0.897
    target_min_goodman_sf: float = 1.5
    max_miner_damage: float = 0.80

    def __post_init__(self) -> None:
        if self.material not in FATIGUE_MATERIALS:
            raise KeyError(f'Unknown material {self.material!r}; expected {sorted(FATIGUE_MATERIALS)}.')
        if not (0.1 <= self.surface_factor_ka <= 1.0) or not (0.5 <= self.reliability_factor_ke <= 1.0):
            raise ValueError('Marin factors must be in valid range.')


@dataclass(frozen=True)
class CoupledFatigueResult:
    """Notch fatigue K_f, Goodman/Soderberg SF, Basquin life & Miner damage report."""

    material: str
    min_fillet_radius_mm: float | None
    kt_geometric: float
    notch_sensitivity_q: float
    kf_fatigue: float
    endurance_limit_se_mpa: float
    peak_alt_stress_mpa: float
    peak_mean_stress_mpa: float
    goodman_sf: float
    soderberg_sf: float
    estimated_life_cycles: float
    miner_damage_sum: float
    passes_fatigue_gate: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_neuber_kf(kt: float, fillet_radius_mm: float | None, sqrt_a_mm05: float) -> tuple[float, float]:
    """Compute Neuber notch sensitivity q and fatigue concentration factor K_f."""
    if fillet_radius_mm is None or fillet_radius_mm <= 0.0 or kt <= 1.0:
        return 0.0, 1.0
    q = 1.0 / (1.0 + sqrt_a_mm05 / math.sqrt(fillet_radius_mm))
    kf = 1.0 + q * (kt - 1.0)
    return round(q, 4), round(kf, 4)


def solve_coupled_fatigue(
    spectrum: Sequence[StressSpectrumBlock],
    *,
    fillet_radius_mm: float | None = 2.0,
    section_height_mm: float = 20.0,
    spec: FatigueSpec | None = None,
) -> CoupledFatigueResult:
    """Solve Goodman/Soderberg SFs, Basquin S-N life & Miner cumulative damage."""
    if not spectrum:
        raise ValueError('spectrum must contain at least one StressSpectrumBlock.')
    cfg = spec or FatigueSpec()
    mat = FATIGUE_MATERIALS[cfg.material]

    kt = compute_fillet_kt(fillet_radius_mm, section_height_mm)
    q, kf = compute_neuber_kf(kt, fillet_radius_mm, mat.neuber_sqrt_a_mm05)

    # Marin size factor k_b from section height
    kb = min(max((max(section_height_mm, 8.0) / 7.62) ** -0.107, 0.65), 1.0)
    se_prime = mat.endurance_ratio * mat.uts_mpa
    se = se_prime * cfg.surface_factor_ka * kb * cfg.reliability_factor_ke

    # Basquin S-N curve anchored at 10^3 cycles (0.9 * UTS) and 10^6 cycles (S_e)
    s_1e3 = 0.9 * mat.uts_mpa
    b_slope = math.log10(max(se, 1.0) / max(s_1e3, 1.0)) / 3.0
    a_coeff = s_1e3 / (1000.0 ** b_slope)

    worst_goodman = 999.0
    worst_soderberg = 999.0
    peak_sa = 0.0
    peak_sm = 0.0
    miner_d = 0.0
    min_life = 1e9

    for blk in spectrum:
        sa = kf * blk.nominal_alt_mpa
        sm = kf * max(blk.nominal_mean_mpa, 0.0)
        peak_sa = max(peak_sa, sa)
        peak_sm = max(peak_sm, sm)

        g_inv = sa / max(se, 1e-6) + sm / mat.uts_mpa
        s_inv = sa / max(se, 1e-6) + sm / mat.yield_mpa
        g_sf = 1.0 / g_inv if g_inv > 1e-9 else 999.0
        s_sf = 1.0 / s_inv if s_inv > 1e-9 else 999.0
        worst_goodman = min(worst_goodman, g_sf)
        worst_soderberg = min(worst_soderberg, s_sf)

        # Goodman equivalent completely-reversed stress for S-N lookup
        s_rev = sa / max(1.0 - sm / mat.uts_mpa, 0.05) if sm < mat.uts_mpa else mat.uts_mpa
        if s_rev <= se:
            n_life = 1e9
        else:
            n_life = max((s_rev / max(a_coeff, 1e-6)) ** (1.0 / b_slope), 1.0)
        min_life = min(min_life, n_life)
        miner_d += blk.applied_cycles / n_life

    passes = worst_goodman >= cfg.target_min_goodman_sf and miner_d <= cfg.max_miner_damage
    return CoupledFatigueResult(
        material=cfg.material,
        min_fillet_radius_mm=round(fillet_radius_mm, 4) if fillet_radius_mm is not None else None,
        kt_geometric=kt,
        notch_sensitivity_q=q,
        kf_fatigue=kf,
        endurance_limit_se_mpa=round(se, 3),
        peak_alt_stress_mpa=round(peak_sa, 3),
        peak_mean_stress_mpa=round(peak_sm, 3),
        goodman_sf=round(min(worst_goodman, 999.0), 3),
        soderberg_sf=round(min(worst_soderberg, 999.0), 3),
        estimated_life_cycles=round(min(min_life, 1e9), 1),
        miner_damage_sum=round(miner_d, 5),
        passes_fatigue_gate=passes,
    )


def analyze_brep_fatigue(
    shape: Any,
    spectrum: Sequence[StressSpectrumBlock],
    spec: FatigueSpec | None = None,
) -> CoupledFatigueResult:
    """Extract live OCC fillet radius & section depth and solve fatigue life."""
    sec = extract_structural_section_from_brep(shape)
    return solve_coupled_fatigue(
        spectrum,
        fillet_radius_mm=sec.min_fillet_radius_mm,
        section_height_mm=sec.height_mm,
        spec=spec,
    )
