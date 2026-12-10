"""FEM v12: Acoustic-Structural Panel Transmission Loss & Coincidence Frequency.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Provides:

1. :data:`PANEL_MATERIAL_PRESETS` — isotropic/composite panel presets.
2. :func:`analyze_single_panel_tl` — plate flexural rigidity ``D``, coincidence
   frequency ``f_c``, normal/field-incidence mass law, Cremer coincidence-region
   damped ``TL(f)``, and ASTM E413 STC rating.
3. :func:`analyze_double_wall_tl` — Sharp double-wall mass-air-mass cavity
   resonance ``f_0``, 3-region air-gap ``TL(f)``, and ASTM E413 STC rating.
4. :func:`compute_stc_rating` — exact ASTM E413 16-band STC contour solver.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

__all__ = [
    'ASTM_E413_BANDS_HZ',
    'PANEL_MATERIAL_PRESETS',
    'DoubleWallTLResult',
    'PanelMaterialSpec',
    'SinglePanelTLResult',
    'analyze_double_wall_tl',
    'analyze_single_panel_tl',
    'compute_stc_rating',
]

ASTM_E413_BANDS_HZ: tuple[float, ...] = (
    125.0, 160.0, 200.0, 250.0, 315.0, 400.0, 500.0, 630.0,
    800.0, 1000.0, 1250.0, 1600.0, 2000.0, 2500.0, 3150.0, 4000.0,
)
_STC_CONTOUR_OFFSETS: tuple[int, ...] = (
    -16, -13, -10, -7, -4, -1, 0, 1, 2, 3, 4, 4, 4, 4, 4, 4
)


@dataclass(frozen=True)
class PanelMaterialSpec:
    """Elastic, mass, and structural-damping properties of an acoustic panel."""

    name: str
    elastic_modulus_gpa: float
    poisson_ratio: float
    density_kg_m3: float
    loss_factor_eta: float = 0.01


PANEL_MATERIAL_PRESETS: dict[str, PanelMaterialSpec] = {
    'aluminum_6061': PanelMaterialSpec('aluminum_6061', 68.9, 0.33, 2700.0, 0.010),
    'steel_mild': PanelMaterialSpec('steel_mild', 207.0, 0.30, 7850.0, 0.005),
    'glass_soda_lime': PanelMaterialSpec('glass_soda_lime', 70.0, 0.22, 2500.0, 0.015),
    'plywood': PanelMaterialSpec('plywood', 9.0, 0.30, 600.0, 0.030),
    'gypsum_board': PanelMaterialSpec('gypsum_board', 2.5, 0.25, 700.0, 0.020),
    'cfrp_quasi': PanelMaterialSpec('cfrp_quasi', 65.0, 0.30, 1550.0, 0.012),
}


def _req_len_m(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 6.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('m').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 m, got {val!r}.')
    return mag


def _req_float(val: Any, name: str, *, min_val: float | None = None, strict_min: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if min_val is not None:
        if strict_min and f <= min_val:
            raise ValueError(f'{name} must be > {min_val}, got {f}.')
        if not strict_min and f < min_val:
            raise ValueError(f'{name} must be >= {min_val}, got {f}.')
    return f


def _resolve_material(mat: str | PanelMaterialSpec) -> PanelMaterialSpec:
    if isinstance(mat, PanelMaterialSpec):
        if (
            mat.elastic_modulus_gpa <= 0.0
            or not (0.0 <= mat.poisson_ratio < 0.5)
            or mat.density_kg_m3 <= 0.0
            or mat.loss_factor_eta <= 0.0
        ):
            raise ValueError(f'Invalid PanelMaterialSpec: {mat!r}.')
        return mat
    key = str(mat).strip().lower().replace('-', '_')
    if key not in PANEL_MATERIAL_PRESETS:
        raise ValueError(f'Unknown material preset {mat!r}; valid presets: {sorted(PANEL_MATERIAL_PRESETS)}.')
    return PANEL_MATERIAL_PRESETS[key]


def _normal_mass_law_db(freq_hz: float, surface_mass: float, rho0: float, c0: float) -> float:
    ratio = (math.pi * freq_hz * surface_mass) / (rho0 * c0)
    return 10.0 * math.log10(1.0 + ratio * ratio)


def _field_mass_law_db(freq_hz: float, surface_mass: float, rho0: float, c0: float) -> float:
    return max(0.0, _normal_mass_law_db(freq_hz, surface_mass, rho0, c0) - 5.0)


def _cremer_single_tl_db(
    freq_hz: float, surface_mass: float, f_c: float, eta: float, rho0: float, c0: float
) -> float:
    tl_field = _field_mass_law_db(freq_hz, surface_mass, rho0, c0)
    tl_dip = max(0.0, _normal_mass_law_db(f_c, surface_mass, rho0, c0) + 10.0 * math.log10(2.0 * eta / math.pi))
    f_lo = 0.5 * f_c
    if freq_hz <= f_lo:
        return tl_field
    if freq_hz < f_c:
        tl_lo = _field_mass_law_db(f_lo, surface_mass, rho0, c0)
        frac = (math.log10(freq_hz) - math.log10(f_lo)) / (math.log10(f_c) - math.log10(f_lo))
        return max(0.0, tl_lo + frac * (tl_dip - tl_lo))
    return max(0.0, _normal_mass_law_db(freq_hz, surface_mass, rho0, c0) + 10.0 * math.log10(2.0 * eta * freq_hz / (math.pi * f_c)))


def compute_stc_rating(tl_at_e413_bands_db: Sequence[float]) -> int:
    """Compute exact ASTM E413 Sound Transmission Class (STC) from 16 third-octave TLs."""
    if len(tl_at_e413_bands_db) != len(ASTM_E413_BANDS_HZ):
        raise ValueError(f'Expected {len(ASTM_E413_BANDS_HZ)} third-octave TL values, got {len(tl_at_e413_bands_db)}.')
    tls = [float(round(v)) for v in tl_at_e413_bands_db]
    best = 0
    for cand in range(0, 120):
        defs = [max(0.0, (cand + off) - tl_v) for off, tl_v in zip(_STC_CONTOUR_OFFSETS, tls)]
        if sum(defs) <= 32.0 and max(defs) <= 8.0:
            best = cand
        elif cand > best + 2:
            break
    return best


@dataclass(frozen=True)
class SinglePanelTLResult:
    """Single isotropic/orthotropic panel acoustic transmission-loss analysis."""

    material: str
    thickness_mm: float
    surface_mass_kg_m2: float
    flexural_rigidity_n_m: float
    coincidence_freq_hz: float
    loss_factor_eta: float
    stc_rating: int
    mean_tl_db: float
    freqs_hz: tuple[float, ...]
    normal_mass_law_db: tuple[float, ...]
    field_mass_law_db: tuple[float, ...]
    cremer_tl_db: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['freqs_hz'] = [round(v, 3) for v in self.freqs_hz]
        payload['normal_mass_law_db'] = [round(v, 4) for v in self.normal_mass_law_db]
        payload['field_mass_law_db'] = [round(v, 4) for v in self.field_mass_law_db]
        payload['cremer_tl_db'] = [round(v, 4) for v in self.cremer_tl_db]
        return payload


def analyze_single_panel_tl(
    thickness: Any,
    material: str | PanelMaterialSpec = 'aluminum_6061',
    freqs_hz: Sequence[float] | None = None,
    *,
    e2_gpa: float | None = None,
    air_density_kg_m3: float = 1.21,
    speed_of_sound_m_s: float = 343.0,
) -> SinglePanelTLResult:
    """Compute plate flexural rigidity ``D``, coincidence ``f_c``, mass-law & Cremer ``TL(f)``."""
    mat = _resolve_material(material)
    h = _req_len_m(thickness, 'thickness')
    rho0 = _req_float(air_density_kg_m3, 'air_density_kg_m3', min_val=0.0, strict_min=True)
    c0 = _req_float(speed_of_sound_m_s, 'speed_of_sound_m_s', min_val=0.0, strict_min=True)

    m_s = mat.density_kg_m3 * h
    e1_pa = mat.elastic_modulus_gpa * 1e9
    if e2_gpa is None:
        d_rig = (e1_pa * (h ** 3)) / (12.0 * (1.0 - mat.poisson_ratio ** 2))
    else:
        e2_pa = _req_float(e2_gpa, 'e2_gpa', min_val=0.0, strict_min=True) * 1e9
        nu21 = mat.poisson_ratio * (e2_pa / e1_pa)
        denom = 1.0 - mat.poisson_ratio * nu21
        if denom <= 0.0:
            raise ValueError('Orthotropic Poisson ratios violate positive-definiteness (1 - nu12*nu21 <= 0).')
        dx = (e1_pa * (h ** 3)) / (12.0 * denom)
        dy = (e2_pa * (h ** 3)) / (12.0 * denom)
        d_rig = math.sqrt(dx * dy)

    f_c = (c0 * c0 / (2.0 * math.pi)) * math.sqrt(m_s / d_rig)
    f_eval = ASTM_E413_BANDS_HZ if freqs_hz is None else tuple(
        _req_float(f, 'freqs_hz[]', min_val=0.0, strict_min=True) for f in freqs_hz
    )
    if not f_eval:
        raise ValueError('freqs_hz must be non-empty.')

    tl_norm = tuple(_normal_mass_law_db(f, m_s, rho0, c0) for f in f_eval)
    tl_field = tuple(_field_mass_law_db(f, m_s, rho0, c0) for f in f_eval)
    tl_cremer = tuple(_cremer_single_tl_db(f, m_s, f_c, mat.loss_factor_eta, rho0, c0) for f in f_eval)
    e413_tl = [_cremer_single_tl_db(f, m_s, f_c, mat.loss_factor_eta, rho0, c0) for f in ASTM_E413_BANDS_HZ]
    stc = compute_stc_rating(e413_tl)

    return SinglePanelTLResult(
        material=mat.name, thickness_mm=h * 1e3, surface_mass_kg_m2=m_s,
        flexural_rigidity_n_m=d_rig, coincidence_freq_hz=f_c, loss_factor_eta=mat.loss_factor_eta,
        stc_rating=stc, mean_tl_db=float(np.mean(tl_cremer)),
        freqs_hz=f_eval, normal_mass_law_db=tl_norm, field_mass_law_db=tl_field, cremer_tl_db=tl_cremer,
    )


@dataclass(frozen=True)
class DoubleWallTLResult:
    """Sharp double-wall cavity resonance & 3-region air-gap TL(f) analysis."""

    material_1: str
    material_2: str
    thickness_1_mm: float
    thickness_2_mm: float
    air_gap_mm: float
    surface_mass_1_kg_m2: float
    surface_mass_2_kg_m2: float
    cavity_resonance_f0_hz: float
    standing_wave_fl_hz: float
    stc_rating: int
    mean_tl_db: float
    freqs_hz: tuple[float, ...]
    double_wall_tl_db: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['freqs_hz'] = [round(v, 3) for v in self.freqs_hz]
        payload['double_wall_tl_db'] = [round(v, 4) for v in self.double_wall_tl_db]
        return payload


def _sharp_double_wall_tl_db(
    freq_hz: float, m1: float, m2: float, d_gap: float, f0: float, fl: float, abs_db: float, rho0: float, c0: float
) -> float:
    tl_comb = _field_mass_law_db(freq_hz, m1 + m2, rho0, c0)
    if freq_hz < f0:
        return tl_comb
    tl1 = _field_mass_law_db(freq_hz, m1, rho0, c0)
    tl2 = _field_mass_law_db(freq_hz, m2, rho0, c0)
    if freq_hz < fl:
        tl_mid = tl1 + tl2 + 20.0 * math.log10(4.0 * math.pi * freq_hz * d_gap / c0)
        return max(tl_comb, tl_mid)
    return max(tl_comb, tl1 + tl2 + 6.0 + abs_db)


def analyze_double_wall_tl(
    thickness_1: Any,
    thickness_2: Any,
    air_gap: Any,
    material_1: str | PanelMaterialSpec = 'gypsum_board',
    material_2: str | PanelMaterialSpec = 'gypsum_board',
    freqs_hz: Sequence[float] | None = None,
    *,
    cavity_absorption_db: float = 5.0,
    air_density_kg_m3: float = 1.21,
    speed_of_sound_m_s: float = 343.0,
) -> DoubleWallTLResult:
    """Compute Sharp double-wall mass-air-mass resonance ``f_0`` and air-gap ``TL(f)``."""
    mat1 = _resolve_material(material_1)
    mat2 = _resolve_material(material_2)
    h1 = _req_len_m(thickness_1, 'thickness_1')
    h2 = _req_len_m(thickness_2, 'thickness_2')
    d_gap = _req_len_m(air_gap, 'air_gap')
    abs_db = _req_float(cavity_absorption_db, 'cavity_absorption_db', min_val=0.0)
    rho0 = _req_float(air_density_kg_m3, 'air_density_kg_m3', min_val=0.0, strict_min=True)
    c0 = _req_float(speed_of_sound_m_s, 'speed_of_sound_m_s', min_val=0.0, strict_min=True)

    m1 = mat1.density_kg_m3 * h1
    m2 = mat2.density_kg_m3 * h2
    f0 = (1.0 / (2.0 * math.pi)) * math.sqrt((rho0 * c0 * c0 / d_gap) * (1.0 / m1 + 1.0 / m2))
    fl = c0 / (2.0 * math.pi * d_gap)

    f_eval = ASTM_E413_BANDS_HZ if freqs_hz is None else tuple(
        _req_float(f, 'freqs_hz[]', min_val=0.0, strict_min=True) for f in freqs_hz
    )
    if not f_eval:
        raise ValueError('freqs_hz must be non-empty.')

    tl_dw = tuple(_sharp_double_wall_tl_db(f, m1, m2, d_gap, f0, fl, abs_db, rho0, c0) for f in f_eval)
    e413_tl = [_sharp_double_wall_tl_db(f, m1, m2, d_gap, f0, fl, abs_db, rho0, c0) for f in ASTM_E413_BANDS_HZ]
    stc = compute_stc_rating(e413_tl)

    return DoubleWallTLResult(
        material_1=mat1.name, material_2=mat2.name,
        thickness_1_mm=h1 * 1e3, thickness_2_mm=h2 * 1e3, air_gap_mm=d_gap * 1e3,
        surface_mass_1_kg_m2=m1, surface_mass_2_kg_m2=m2,
        cavity_resonance_f0_hz=f0, standing_wave_fl_hz=fl,
        stc_rating=stc, mean_tl_db=float(np.mean(tl_dw)),
        freqs_hz=f_eval, double_wall_tl_db=tl_dw,
    )
