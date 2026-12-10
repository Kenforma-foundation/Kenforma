"""FEM v9: Nonlinear Elasto-Plastic Ramberg-Osgood & Neuber/Glinka Notch-Strain Analysis.

Pure Python + NumPy — ZERO OCC, PyQt6, OpenGL, or gmsh imports.
Provides:
1. :class:`RambergOsgoodMaterial` & :data:`RO_MATERIAL_PRESETS`
2. :class:`RambergOsgoodResult` & :func:`evaluate_ramberg_osgood` — exact total,
   elastic & plastic strain, secant modulus ``E_s``, and tangent modulus ``E_t``.
3. :class:`NeuberNotchResult` & :func:`solve_neuber_notch` — safeguarded
   Newton-Raphson solver for Neuber's rule (``sigma * eps = (Kt * S)^2 / E``)
   and Glinka's ESED rule (``W(sigma) = (Kt * S)^2 / (2 * E)``).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

__all__ = [
    'NeuberNotchResult',
    'RO_MATERIAL_PRESETS',
    'RambergOsgoodMaterial',
    'RambergOsgoodResult',
    'VALID_NOTCH_METHODS',
    'evaluate_ramberg_osgood',
    'solve_neuber_notch',
]

VALID_NOTCH_METHODS = ('neuber', 'glinka')


@dataclass(frozen=True)
class RambergOsgoodMaterial:
    """Cyclic/monotonic Ramberg-Osgood elasto-plastic material parameters (MPa)."""

    name: str
    e_mpa: float
    yield_mpa: float
    k_prime_mpa: float
    n_prime: float

    def __post_init__(self) -> None:
        for fname, val in (
            ('e_mpa', self.e_mpa),
            ('yield_mpa', self.yield_mpa),
            ('k_prime_mpa', self.k_prime_mpa),
        ):
            if not math.isfinite(val) or val <= 0.0:
                raise ValueError(f'{fname} must be finite and > 0, got {val!r}.')
        if not math.isfinite(self.n_prime) or not (0.0 < self.n_prime < 1.0):
            raise ValueError(f'n_prime must lie in (0, 1), got {self.n_prime!r}.')

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'e_mpa': round(self.e_mpa, 2),
            'yield_mpa': round(self.yield_mpa, 2),
            'k_prime_mpa': round(self.k_prime_mpa, 2),
            'n_prime': round(self.n_prime, 5),
        }


RO_MATERIAL_PRESETS: dict[str, RambergOsgoodMaterial] = {
    'aluminum_6061_t6': RambergOsgoodMaterial(
        name='aluminum_6061_t6', e_mpa=68900.0, yield_mpa=276.0, k_prime_mpa=410.0, n_prime=0.05
    ),
    'aluminum_7075_t6': RambergOsgoodMaterial(
        name='aluminum_7075_t6', e_mpa=71700.0, yield_mpa=503.0, k_prime_mpa=827.0, n_prime=0.088
    ),
    'steel_4140': RambergOsgoodMaterial(
        name='steel_4140', e_mpa=207000.0, yield_mpa=655.0, k_prime_mpa=1480.0, n_prime=0.14
    ),
    'stainless_304': RambergOsgoodMaterial(
        name='stainless_304', e_mpa=193000.0, yield_mpa=215.0, k_prime_mpa=1275.0, n_prime=0.22
    ),
    'titanium_ti6al4v': RambergOsgoodMaterial(
        name='titanium_ti6al4v', e_mpa=113800.0, yield_mpa=880.0, k_prime_mpa=1340.0, n_prime=0.068
    ),
}


def _resolve_material(material: str | RambergOsgoodMaterial) -> RambergOsgoodMaterial:
    if isinstance(material, RambergOsgoodMaterial):
        return material
    key = str(material).strip().lower()
    if key not in RO_MATERIAL_PRESETS:
        supported = ', '.join(sorted(RO_MATERIAL_PRESETS))
        raise ValueError(f'Unknown Ramberg-Osgood material {material!r}. Supported: {supported}.')
    return RO_MATERIAL_PRESETS[key]


@dataclass(frozen=True)
class RambergOsgoodResult:
    """Evaluated Ramberg-Osgood stress-strain state and tangent/secant moduli."""

    material: str
    stress_mpa: float
    elastic_strain: float
    plastic_strain: float
    total_strain: float
    secant_modulus_mpa: float
    tangent_modulus_mpa: float
    yielded: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'stress_mpa': round(self.stress_mpa, 4),
            'elastic_strain': self.elastic_strain,
            'plastic_strain': self.plastic_strain,
            'total_strain': self.total_strain,
            'secant_modulus_mpa': round(self.secant_modulus_mpa, 3),
            'tangent_modulus_mpa': round(self.tangent_modulus_mpa, 3),
            'yielded': self.yielded,
        }


def evaluate_ramberg_osgood(
    stress_mpa: float,
    material: str | RambergOsgoodMaterial = 'steel_4140',
) -> RambergOsgoodResult:
    """Evaluate exact Ramberg-Osgood total/elastic/plastic strain & moduli."""
    if isinstance(stress_mpa, bool) or not isinstance(stress_mpa, (int, float)):
        raise TypeError(f'stress_mpa must be a number, got {type(stress_mpa).__name__}.')
    sig = float(stress_mpa)
    if not math.isfinite(sig) or sig < 0.0:
        raise ValueError(f'stress_mpa must be finite and >= 0, got {stress_mpa!r}.')

    mat = _resolve_material(material)
    eps_e = sig / mat.e_mpa
    if sig == 0.0:
        eps_p = 0.0
        deps_dsig = 1.0 / mat.e_mpa
        e_sec = mat.e_mpa
    else:
        ratio = sig / mat.k_prime_mpa
        inv_n = 1.0 / mat.n_prime
        eps_p = ratio ** inv_n
        deps_dsig = (1.0 / mat.e_mpa) + (inv_n / mat.k_prime_mpa) * (ratio ** (inv_n - 1.0))
        e_sec = sig / (eps_e + eps_p)
    eps_tot = eps_e + eps_p
    e_tan = 1.0 / deps_dsig

    return RambergOsgoodResult(
        material=mat.name,
        stress_mpa=sig,
        elastic_strain=eps_e,
        plastic_strain=eps_p,
        total_strain=eps_tot,
        secant_modulus_mpa=e_sec,
        tangent_modulus_mpa=e_tan,
        yielded=eps_p >= 0.002 or sig >= mat.yield_mpa,
    )


@dataclass(frozen=True)
class NeuberNotchResult:
    """Solved local elasto-plastic notch stress & strain via Neuber or Glinka ESED."""

    material: str
    method: str
    nominal_stress_mpa: float
    kt: float
    elastic_peak_stress_mpa: float
    local_stress_mpa: float
    local_elastic_strain: float
    local_plastic_strain: float
    local_total_strain: float
    residual: float
    iterations: int
    yielded: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'method': self.method,
            'nominal_stress_mpa': round(self.nominal_stress_mpa, 4),
            'kt': round(self.kt, 4),
            'elastic_peak_stress_mpa': round(self.elastic_peak_stress_mpa, 4),
            'local_stress_mpa': round(self.local_stress_mpa, 4),
            'local_elastic_strain': self.local_elastic_strain,
            'local_plastic_strain': self.local_plastic_strain,
            'local_total_strain': self.local_total_strain,
            'residual': self.residual,
            'iterations': self.iterations,
            'yielded': self.yielded,
        }


def solve_neuber_notch(
    nominal_stress_mpa: float,
    kt: float,
    material: str | RambergOsgoodMaterial = 'steel_4140',
    method: str = 'neuber',
    *,
    tol: float = 1e-12,
    max_iter: int = 80,
) -> NeuberNotchResult:
    """Solve Neuber or Glinka ESED elasto-plastic notch-root stress & strain."""
    if isinstance(nominal_stress_mpa, bool) or not isinstance(nominal_stress_mpa, (int, float)):
        raise TypeError('nominal_stress_mpa must be a positive number.')
    s_nom = float(nominal_stress_mpa)
    if not math.isfinite(s_nom) or s_nom <= 0.0:
        raise ValueError(f'nominal_stress_mpa must be finite and > 0, got {nominal_stress_mpa!r}.')
    if isinstance(kt, bool) or not isinstance(kt, (int, float)) or not math.isfinite(float(kt)) or float(kt) < 1.0:
        raise ValueError(f'kt must be finite and >= 1.0, got {kt!r}.')
    meth = str(method).strip().lower()
    if meth not in VALID_NOTCH_METHODS:
        raise ValueError(f'method must be one of {VALID_NOTCH_METHODS}, got {method!r}.')

    mat = _resolve_material(material)
    e = mat.e_mpa
    kp = mat.k_prime_mpa
    np_ = mat.n_prime
    inv_n = 1.0 / np_
    sig_el = float(kt) * s_nom
    rhs = (sig_el * sig_el) / e
    c_p = 1.0 if meth == 'neuber' else (2.0 / (1.0 + np_))

    def _f_and_df(sig: float) -> tuple[float, float]:
        ratio = sig / kp
        pl = ratio ** inv_n
        f_val = (sig * sig) / e + c_p * sig * pl - rhs
        df_val = (2.0 * sig) / e + c_p * (1.0 + inv_n) * pl
        return f_val, df_val

    # Safeguarded Newton-Raphson on [0, sig_el] (monotone convex root in (0, sig_el])
    lo, hi = 0.0, sig_el
    sig = min(sig_el, mat.yield_mpa)
    iters = 0
    for iters in range(1, max_iter + 1):
        f_val, df_val = _f_and_df(sig)
        if abs(f_val) <= tol * max(1.0, rhs):
            break
        if f_val > 0.0:
            hi = sig
        else:
            lo = sig
        cand = sig - f_val / df_val
        if not (lo < cand < hi):
            cand = 0.5 * (lo + hi)
        if abs(cand - sig) <= 1e-13 * max(1.0, sig):
            sig = cand
            break
        sig = cand

    ro = evaluate_ramberg_osgood(sig, mat)
    if meth == 'neuber':
        res_val = abs(sig * ro.total_strain - rhs)
    else:
        w_sig = 0.5 * sig * ro.elastic_strain + (sig * ro.plastic_strain) / (1.0 + np_)
        res_val = abs(w_sig - 0.5 * rhs)

    return NeuberNotchResult(
        material=mat.name,
        method=meth,
        nominal_stress_mpa=s_nom,
        kt=float(kt),
        elastic_peak_stress_mpa=sig_el,
        local_stress_mpa=sig,
        local_elastic_strain=ro.elastic_strain,
        local_plastic_strain=ro.plastic_strain,
        local_total_strain=ro.total_strain,
        residual=res_val,
        iterations=iters,
        yielded=ro.yielded,
    )
