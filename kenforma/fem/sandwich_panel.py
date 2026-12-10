"""FEM v14: Composite Sandwich-Panel Core Shear, Face-Sheet Wrinkling & Dimpling.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Implements Allen / Zenkert /
MIL-HDBK-23A composite sandwich-panel mechanics:

1. :data:`CORE_PRESETS` — ``nomex_honeycomb``, ``al_5052_honeycomb``,
   ``pvc_foam_h100``, and ``rohacell_110``.
2. :func:`analyze_sandwich_panel` — flexural rigidity ``D``, transverse shear
   stiffness ``U``, Allen bending + core-shear deflection, face-sheet stress,
   core shear stress, Hoff/Plantema face-sheet wrinkling, shear crimping,
   intracell honeycomb dimpling, and governing safety factor with strict Pint
   length validation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'CORE_PRESETS',
    'SandwichCoreSpec',
    'SandwichPanelResult',
    'SandwichPanelSpec',
    'analyze_sandwich_panel',
]

_VALID_LOAD_CASES = ('3pt_bending', 'udl_ss', 'cantilever_tip')


@dataclass(frozen=True)
class SandwichCoreSpec:
    """Honeycomb or structural foam core mechanical & physical properties."""

    name: str
    e_core_mpa: float
    g_core_mpa: float
    shear_strength_mpa: float
    flatwise_comp_mpa: float
    density_kg_m3: float
    cell_size_mm: float = 0.0


CORE_PRESETS: dict[str, SandwichCoreSpec] = {
    'nomex_honeycomb': SandwichCoreSpec('nomex_honeycomb', 138.0, 45.0, 1.4, 2.4, 48.0, cell_size_mm=3.2),
    'al_5052_honeycomb': SandwichCoreSpec('al_5052_honeycomb', 1000.0, 310.0, 2.4, 4.3, 72.0, cell_size_mm=4.8),
    'pvc_foam_h100': SandwichCoreSpec('pvc_foam_h100', 105.0, 35.0, 1.6, 2.0, 100.0, cell_size_mm=0.0),
    'rohacell_110': SandwichCoreSpec('rohacell_110', 180.0, 70.0, 2.4, 3.6, 110.0, cell_size_mm=0.0),
}


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 20.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val!r}.')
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


def _resolve_core(core: str | SandwichCoreSpec) -> SandwichCoreSpec:
    if isinstance(core, SandwichCoreSpec):
        if core.e_core_mpa <= 0.0 or core.g_core_mpa <= 0.0 or core.shear_strength_mpa <= 0.0 or core.cell_size_mm < 0.0:
            raise ValueError(f'Invalid SandwichCoreSpec: {core!r}.')
        return core
    key = str(core).strip().lower().replace('-', '_')
    if key not in CORE_PRESETS:
        raise ValueError(f'Unknown core preset {core!r}; valid presets: {sorted(CORE_PRESETS)}.')
    return CORE_PRESETS[key]


@dataclass(frozen=True)
class SandwichPanelSpec:
    """Symmetric composite sandwich-panel specification (strict Pint lengths)."""

    span_length: Any
    panel_width: Any
    face_thickness: Any
    core_thickness: Any
    total_load_n: float
    core: str | SandwichCoreSpec = 'nomex_honeycomb'
    face_modulus_gpa: float = 65.0
    face_poisson: float = 0.30
    face_strength_mpa: float = 450.0
    face_density_kg_m3: float = 1550.0
    load_case: str = '3pt_bending'


@dataclass(frozen=True)
class SandwichPanelResult:
    """Complete Allen sandwich-panel deflection, stress, wrinkling & dimpling audit."""

    core_name: str
    load_case: str
    span_length_mm: float
    panel_width_mm: float
    face_thickness_mm: float
    core_thickness_mm: float
    flexural_rigidity_d_n_mm2: float
    shear_stiffness_u_n: float
    bending_deflection_mm: float
    shear_deflection_mm: float
    total_deflection_mm: float
    shear_deflection_pct: float
    max_moment_n_mm: float
    max_shear_n: float
    face_stress_mpa: float
    core_shear_stress_mpa: float
    wrinkling_critical_mpa: float
    crimping_critical_load_n_per_mm: float
    crimping_critical_stress_mpa: float
    dimpling_critical_mpa: float | None
    face_yield_sf: float
    core_shear_sf: float
    wrinkling_sf: float
    crimping_sf: float
    dimpling_sf: float | None
    governing_mode: str
    min_safety_factor: float
    passes_design: bool
    areal_mass_kg_m2: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_sandwich_panel(spec: SandwichPanelSpec) -> SandwichPanelResult:
    """Compute Allen sandwich deflection, core shear, Hoff wrinkling, crimping & dimpling."""
    l_mm = _req_len_mm(spec.span_length, 'span_length')
    b_mm = _req_len_mm(spec.panel_width, 'panel_width')
    tf = _req_len_mm(spec.face_thickness, 'face_thickness')
    tc = _req_len_mm(spec.core_thickness, 'core_thickness')
    p_n = _req_float(spec.total_load_n, 'total_load_n', min_val=0.0, strict_min=True)
    e_f = _req_float(spec.face_modulus_gpa, 'face_modulus_gpa', min_val=0.0, strict_min=True) * 1e3
    nu_f = _req_float(spec.face_poisson, 'face_poisson', min_val=0.0)
    if nu_f >= 0.5:
        raise ValueError(f'face_poisson must be in [0, 0.5), got {nu_f}.')
    s_f_allow = _req_float(spec.face_strength_mpa, 'face_strength_mpa', min_val=0.0, strict_min=True)
    rho_f = _req_float(spec.face_density_kg_m3, 'face_density_kg_m3', min_val=0.0, strict_min=True)
    case = str(spec.load_case).strip().lower()
    if case not in _VALID_LOAD_CASES:
        raise ValueError(f'load_case must be one of {_VALID_LOAD_CASES}, got {spec.load_case!r}.')

    core = _resolve_core(spec.core)
    d = tc + tf

    d_rig = (e_f * b_mm * (tf ** 3)) / 6.0 + 0.5 * e_f * b_mm * tf * (d * d) + (core.e_core_mpa * b_mm * (tc ** 3)) / 12.0
    u_shear = (core.g_core_mpa * b_mm * d * d) / tc

    if case == '3pt_bending':
        m_max, v_max = 0.25 * p_n * l_mm, 0.5 * p_n
        w_bend = (p_n * (l_mm ** 3)) / (48.0 * d_rig)
        w_shear = (p_n * l_mm) / (4.0 * u_shear)
    elif case == 'udl_ss':
        m_max, v_max = 0.125 * p_n * l_mm, 0.5 * p_n
        w_bend = (5.0 * p_n * (l_mm ** 3)) / (384.0 * d_rig)
        w_shear = (p_n * l_mm) / (8.0 * u_shear)
    else:
        m_max, v_max = p_n * l_mm, p_n
        w_bend = (p_n * (l_mm ** 3)) / (3.0 * d_rig)
        w_shear = (p_n * l_mm) / u_shear

    w_tot = w_bend + w_shear
    shear_pct = 100.0 * w_shear / w_tot if w_tot > 0.0 else 0.0

    sig_f = m_max / (b_mm * tf * d)
    tau_c = v_max / (b_mm * d)

    # Hoff/Plantema conservative symmetric face-sheet wrinkling
    sig_wr = 0.5 * ((e_f * core.e_core_mpa * core.g_core_mpa) ** (1.0 / 3.0))
    # Shear crimping critical compressive load per unit width & equivalent face stress
    n_crimp = core.g_core_mpa * (d * d) / tc
    sig_crimp = n_crimp / (2.0 * tf)

    # Intracell dimpling for honeycomb cores (MIL-HDBK-23A)
    sig_dimp: float | None = None
    dimp_sf: float | None = None
    if core.cell_size_mm > 0.0:
        sig_dimp = (2.0 * e_f / (1.0 - nu_f * nu_f)) * ((tf / core.cell_size_mm) ** 2)
        dimp_sf = sig_dimp / sig_f

    sf_map: dict[str, float] = {
        'face_yield': s_f_allow / sig_f,
        'core_shear': core.shear_strength_mpa / tau_c,
        'face_wrinkling': sig_wr / sig_f,
        'shear_crimping': sig_crimp / sig_f,
    }
    if dimp_sf is not None:
        sf_map['intracell_dimpling'] = dimp_sf

    def _sf_key(mode_name: str) -> tuple[float, str]:
        return (sf_map[mode_name], mode_name)

    gov = min(sf_map, key=_sf_key)
    min_sf = sf_map[gov]
    areal_mass = (2.0 * tf * 1e-3) * rho_f + (tc * 1e-3) * core.density_kg_m3

    return SandwichPanelResult(
        core_name=core.name, load_case=case, span_length_mm=l_mm, panel_width_mm=b_mm,
        face_thickness_mm=tf, core_thickness_mm=tc,
        flexural_rigidity_d_n_mm2=d_rig, shear_stiffness_u_n=u_shear,
        bending_deflection_mm=w_bend, shear_deflection_mm=w_shear,
        total_deflection_mm=w_tot, shear_deflection_pct=shear_pct,
        max_moment_n_mm=m_max, max_shear_n=v_max,
        face_stress_mpa=sig_f, core_shear_stress_mpa=tau_c,
        wrinkling_critical_mpa=sig_wr, crimping_critical_load_n_per_mm=n_crimp,
        crimping_critical_stress_mpa=sig_crimp, dimpling_critical_mpa=sig_dimp,
        face_yield_sf=sf_map['face_yield'], core_shear_sf=sf_map['core_shear'],
        wrinkling_sf=sf_map['face_wrinkling'], crimping_sf=sf_map['shear_crimping'],
        dimpling_sf=dimp_sf, governing_mode=gov, min_safety_factor=min_sf,
        passes_design=(min_sf >= 1.0), areal_mass_kg_m2=areal_mass,
    )
