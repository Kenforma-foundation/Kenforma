"""FEM v16: Hyperelastic Elastomer O-Ring/Seal & Mooney-Rivlin / Neo-Hookean Compression.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Provides:

1. :func:`shore_a_to_modulus_mpa` — Gent (1958) Shore-A hardness to Young's
   modulus ``E``, shear modulus ``G = E/3``, and Neo-Hookean / Mooney-Rivlin
   ``(C10, C01)`` constants.
2. :func:`evaluate_mooney_rivlin_stress` — incompressible Neo-Hookean &
   2-parameter Mooney-Rivlin uniaxial, equibiaxial, and planar stress-stretch curves.
3. :func:`analyze_oring_gland` — static/dynamic O-ring gland squeeze %, gland
   fill % (thermal + fluid swell), Lindley compression force, peak Hertzian
   contact pressure vs sealed pressure, and extrusion-gap clearance audit with
   strict Pint length validation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

__all__ = [
    'ElastomerModulusResult',
    'MooneyRivlinCurveResult',
    'ORingGlandSpec',
    'ORingSealResult',
    'analyze_oring_gland',
    'evaluate_mooney_rivlin_stress',
    'shore_a_to_modulus_mpa',
]

_VALID_MODES = ('uniaxial', 'equibiaxial', 'planar')
_VALID_SERVICES = ('static', 'dynamic')


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 3.53 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0 mm, got {mag}.')
    elif mag <= 0.0:
        raise ValueError(f'{name} must be > 0 mm, got {mag}.')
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


@dataclass(frozen=True)
class ElastomerModulusResult:
    """Gent Shore-A hardness conversion to elastic and hyperelastic constants."""

    shore_a: float
    youngs_modulus_mpa: float
    shear_modulus_mpa: float
    neo_hookean_c10_mpa: float
    mooney_rivlin_c10_mpa: float
    mooney_rivlin_c01_mpa: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def shore_a_to_modulus_mpa(shore_a: float, *, c01_fraction: float = 0.2) -> ElastomerModulusResult:
    """Convert Shore-A hardness (20..95) to Young's ``E``, shear ``G``, and ``C10/C01``."""
    s = _req_float(shore_a, 'shore_a', min_val=20.0)
    if s > 95.0:
        raise ValueError(f'shore_a must be in [20, 95], got {s}.')
    frac = _req_float(c01_fraction, 'c01_fraction', min_val=0.0)
    if frac >= 1.0:
        raise ValueError(f'c01_fraction must be in [0, 1), got {frac}.')

    e_mpa = (0.0981 * (56.0 + 7.62336 * s)) / (0.137505 * (254.0 - 2.54 * s))
    g_mpa = e_mpa / 3.0
    c_tot = 0.5 * g_mpa
    return ElastomerModulusResult(
        shore_a=s,
        youngs_modulus_mpa=e_mpa,
        shear_modulus_mpa=g_mpa,
        neo_hookean_c10_mpa=c_tot,
        mooney_rivlin_c10_mpa=(1.0 - frac) * c_tot,
        mooney_rivlin_c01_mpa=frac * c_tot,
    )


@dataclass(frozen=True)
class MooneyRivlinCurveResult:
    """Incompressible Neo-Hookean / 2-parameter Mooney-Rivlin stress-stretch response."""

    mode: str
    c10_mpa: float
    c01_mpa: float
    initial_shear_modulus_mpa: float
    stretches: tuple[float, ...]
    engineering_stress_mpa: tuple[float, ...]
    true_stress_mpa: tuple[float, ...]
    strain_energy_mj_m3: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['stretches'] = [round(v, 4) for v in self.stretches]
        payload['engineering_stress_mpa'] = [round(v, 4) for v in self.engineering_stress_mpa]
        payload['true_stress_mpa'] = [round(v, 4) for v in self.true_stress_mpa]
        payload['strain_energy_mj_m3'] = [round(v, 4) for v in self.strain_energy_mj_m3]
        return payload


def evaluate_mooney_rivlin_stress(
    stretches: Sequence[float],
    c10_mpa: float,
    c01_mpa: float = 0.0,
    mode: str = 'uniaxial',
) -> MooneyRivlinCurveResult:
    """Evaluate incompressible Neo-Hookean (``c01=0``) or Mooney-Rivlin stress-stretch."""
    m = str(mode).strip().lower()
    if m not in _VALID_MODES:
        raise ValueError(f'mode must be one of {_VALID_MODES}, got {mode!r}.')
    c10 = _req_float(c10_mpa, 'c10_mpa', min_val=0.0, strict_min=True)
    c01 = _req_float(c01_mpa, 'c01_mpa', min_val=0.0)
    if len(stretches) == 0:
        raise ValueError('stretches must be non-empty.')
    lam = np.array([_req_float(v, 'stretches[]', min_val=0.0, strict_min=True) for v in stretches], dtype=float)

    if m == 'uniaxial':
        eng = 2.0 * (lam - lam ** -2) * (c10 + c01 / lam)
        i1 = lam ** 2 + 2.0 / lam
        i2 = 2.0 * lam + lam ** -2
    elif m == 'equibiaxial':
        eng = 2.0 * (lam - lam ** -5) * (c10 + c01 * (lam ** 2))
        i1 = 2.0 * (lam ** 2) + lam ** -4
        i2 = lam ** 4 + 2.0 * (lam ** -2)
    else:
        eng = 2.0 * (lam - lam ** -3) * (c10 + c01)
        i1 = lam ** 2 + 1.0 + lam ** -2
        i2 = i1

    true_s = lam * eng
    w_energy = c10 * (i1 - 3.0) + c01 * (i2 - 3.0)
    return MooneyRivlinCurveResult(
        mode=m, c10_mpa=c10, c01_mpa=c01, initial_shear_modulus_mpa=2.0 * (c10 + c01),
        stretches=tuple(float(v) for v in lam),
        engineering_stress_mpa=tuple(float(v) for v in eng),
        true_stress_mpa=tuple(float(v) for v in true_s),
        strain_energy_mj_m3=tuple(float(v) for v in w_energy),
    )


@dataclass(frozen=True)
class ORingGlandSpec:
    """Static or dynamic O-ring gland specification (strict Pint lengths)."""

    cord_diameter: Any
    gland_depth: Any
    gland_width: Any
    oring_mean_diameter: Any
    extrusion_gap: Any
    shore_a: float = 70.0
    sealed_pressure_mpa: float = 10.0
    service_type: str = 'static'
    delta_temp_c: float = 50.0
    cte_elastomer_ppm_k: float = 180.0
    volume_swell_pct: float = 5.0


@dataclass(frozen=True)
class ORingSealResult:
    """O-ring compression, gland fill, Lindley force, contact pressure & extrusion audit."""

    service_type: str
    shore_a: float
    youngs_modulus_mpa: float
    cord_diameter_mm: float
    gland_depth_mm: float
    gland_width_mm: float
    squeeze_pct: float
    gland_fill_pct: float
    lindley_force_n_per_mm: float
    total_compression_force_n: float
    contact_width_mm: float
    initial_peak_contact_mpa: float
    operating_peak_contact_mpa: float
    sealed_pressure_mpa: float
    max_allowable_extrusion_gap_mm: float
    extrusion_gap_mm: float
    squeeze_ok: bool
    gland_fill_ok: bool
    sealing_ok: bool
    extrusion_ok: bool
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _max_extrusion_gap_mm(shore_a: float, pressure_mpa: float) -> float:
    """Empirical Parker-handbook allowable radial extrusion gap (mm) vs Shore A & pressure."""
    hardness_scale = 0.08 * math.exp(0.062 * (shore_a - 60.0))
    return hardness_scale / max(pressure_mpa / 10.0, 0.25) ** 0.75


def analyze_oring_gland(spec: ORingGlandSpec) -> ORingSealResult:
    """Evaluate O-ring gland squeeze, thermal/swell fill, Lindley force & extrusion safety."""
    d2 = _req_len_mm(spec.cord_diameter, 'cord_diameter')
    h = _req_len_mm(spec.gland_depth, 'gland_depth')
    w = _req_len_mm(spec.gland_width, 'gland_width')
    dm = _req_len_mm(spec.oring_mean_diameter, 'oring_mean_diameter')
    g_ext = _req_len_mm(spec.extrusion_gap, 'extrusion_gap', allow_zero=True)
    p_seal = _req_float(spec.sealed_pressure_mpa, 'sealed_pressure_mpa', min_val=0.0)
    dt_c = _req_float(spec.delta_temp_c, 'delta_temp_c')
    cte_ppm = _req_float(spec.cte_elastomer_ppm_k, 'cte_elastomer_ppm_k', min_val=0.0)
    swell = _req_float(spec.volume_swell_pct, 'volume_swell_pct', min_val=0.0)

    svc = str(spec.service_type).strip().lower()
    if svc not in _VALID_SERVICES:
        raise ValueError(f'service_type must be one of {_VALID_SERVICES}, got {spec.service_type!r}.')
    if h >= d2:
        raise ValueError(f'gland_depth ({h} mm) must be < cord_diameter ({d2} mm) for positive squeeze.')

    mod = shore_a_to_modulus_mpa(spec.shore_a)
    e_mpa = mod.youngs_modulus_mpa
    x = (d2 - h) / d2
    squeeze_pct = 100.0 * x

    vol_factor = max(0.5, 1.0 + 3.0 * (cte_ppm * 1e-6) * dt_c + swell / 100.0)
    a_ring = 0.25 * math.pi * (d2 ** 2) * vol_factor
    a_gland = h * w
    fill_pct = 100.0 * a_ring / a_gland

    # Lindley (1967) compression force per unit circumference (N/mm)
    f_per_mm = e_mpa * d2 * (1.25 * (x ** 1.5) + 50.0 * (x ** 6))
    f_tot = f_per_mm * math.pi * dm
    b_contact = d2 * math.sqrt((6.0 / math.pi) * x)
    p0_init = (4.0 / math.pi) * (f_per_mm / b_contact)
    p0_op = p0_init + p_seal
    g_max = _max_extrusion_gap_mm(spec.shore_a, max(p_seal, 0.1))

    sq_lo, sq_hi = (15.0, 30.0) if svc == 'static' else (8.0, 20.0)
    squeeze_ok = sq_lo <= squeeze_pct <= sq_hi
    gland_fill_ok = fill_pct <= 85.0
    sealing_ok = p0_op > p_seal and p0_init >= 0.3
    extrusion_ok = g_ext <= g_max

    return ORingSealResult(
        service_type=svc, shore_a=spec.shore_a, youngs_modulus_mpa=e_mpa,
        cord_diameter_mm=d2, gland_depth_mm=h, gland_width_mm=w,
        squeeze_pct=squeeze_pct, gland_fill_pct=fill_pct,
        lindley_force_n_per_mm=f_per_mm, total_compression_force_n=f_tot,
        contact_width_mm=b_contact, initial_peak_contact_mpa=p0_init,
        operating_peak_contact_mpa=p0_op, sealed_pressure_mpa=p_seal,
        max_allowable_extrusion_gap_mm=g_max, extrusion_gap_mm=g_ext,
        squeeze_ok=squeeze_ok, gland_fill_ok=gland_fill_ok,
        sealing_ok=sealing_ok, extrusion_ok=extrusion_ok,
        passes_design=(squeeze_ok and gland_fill_ok and sealing_ok and extrusion_ok),
    )
