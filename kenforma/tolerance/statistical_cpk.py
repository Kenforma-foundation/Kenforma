"""Tolerance v6: Monte-Carlo & RSS Statistical Tolerance Optimizer + Cp/Cpk Capability.

Pure Python + NumPy module (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`analyze_statistical_stackup` — sensitivity-weighted 1D/3D-projected
   tolerance chain with worst-case, Bender/RSS, deterministic-seed Monte-Carlo
   (``normal``, ``uniform``, ``triangular``), ``Cp``/``Cpk``/``Pp``/``Ppk``,
   DPMO/yield %, and variance-contribution Pareto.
2. :func:`optimize_tolerance_allocation` — Lagrange-multiplier cost-weighted
   tolerance allocation minimizing ``sum(a_i + b_i / t_i^k_i)`` subject to a
   target RSS stackup limit or target ``Cpk``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np
from pint import Quantity

__all__ = [
    'ToleranceContributor',
    'StatisticalStackupResult',
    'ToleranceAllocationResult',
    'analyze_statistical_stackup',
    'optimize_tolerance_allocation',
]

VALID_DISTRIBUTIONS = ('normal', 'uniform', 'triangular')


def _req_len_mm(val: Any, name: str, *, allow_nonpositive: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 0.05 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out) or (not allow_nonpositive and out <= 0.0):
        raise ValueError(f'{name} must be finite' + ('' if allow_nonpositive else ' and > 0') + f', got {out!r}.')
    return out


def _req_num(val: Any, name: str, *, positive: bool = False, nonneg: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if positive and out <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val!r}.')
    if nonneg and out < 0.0:
        raise ValueError(f'{name} must be >= 0, got {val!r}.')
    return out


def _req_int(val: Any, name: str, minimum: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


@dataclass(frozen=True)
class ToleranceContributor:
    """One dimensional contributor in a 1D or 3D-projected tolerance chain."""

    name: str
    nominal: Any
    plus_tol: Any
    minus_tol: Any = None
    sensitivity: float = 1.0
    distribution: str = 'normal'
    cp_assumed: float = 1.0
    mean_shift_sigma: float = 0.0
    cost_a: float = 0.0
    cost_b: float = 1.0
    cost_k: float = 1.0
    min_tol: Any = None
    max_tol: Any = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('name must be a non-empty string.')
        _req_len_mm(self.nominal, 'nominal', allow_nonpositive=True)
        _req_len_mm(self.plus_tol, 'plus_tol')
        if self.minus_tol is not None:
            _req_len_mm(self.minus_tol, 'minus_tol')
        sens = _req_num(self.sensitivity, 'sensitivity')
        if sens == 0.0:
            raise ValueError('sensitivity must be non-zero.')
        if self.distribution not in VALID_DISTRIBUTIONS:
            raise ValueError(f'distribution must be one of {VALID_DISTRIBUTIONS}, got {self.distribution!r}.')
        _req_num(self.cp_assumed, 'cp_assumed', positive=True)
        _req_num(self.mean_shift_sigma, 'mean_shift_sigma')
        _req_num(self.cost_a, 'cost_a', nonneg=True)
        _req_num(self.cost_b, 'cost_b', positive=True)
        _req_num(self.cost_k, 'cost_k', positive=True)
        lo = None if self.min_tol is None else _req_len_mm(self.min_tol, 'min_tol')
        hi = None if self.max_tol is None else _req_len_mm(self.max_tol, 'max_tol')
        if lo is not None and hi is not None and lo >= hi:
            raise ValueError(f'min_tol ({lo} mm) must be < max_tol ({hi} mm).')

    @property
    def nominal_mm(self) -> float:
        return _req_len_mm(self.nominal, 'nominal', allow_nonpositive=True)

    @property
    def plus_tol_mm(self) -> float:
        return _req_len_mm(self.plus_tol, 'plus_tol')

    @property
    def minus_tol_mm(self) -> float:
        return self.plus_tol_mm if self.minus_tol is None else _req_len_mm(self.minus_tol, 'minus_tol')

    @property
    def midpoint_mm(self) -> float:
        return self.nominal_mm + 0.5 * (self.plus_tol_mm - self.minus_tol_mm)

    @property
    def half_tol_mm(self) -> float:
        return 0.5 * (self.plus_tol_mm + self.minus_tol_mm)

    @property
    def sigma_mm(self) -> float:
        half = self.half_tol_mm
        if self.distribution == 'normal':
            return half / (3.0 * float(self.cp_assumed))
        if self.distribution == 'uniform':
            return half / math.sqrt(3.0)
        return half / math.sqrt(6.0)

    def cost_at(self, half_tol_mm: float) -> float:
        return float(self.cost_a) + float(self.cost_b) / (half_tol_mm ** float(self.cost_k))


@dataclass(frozen=True)
class StatisticalStackupResult:
    """Worst-case, Bender/RSS, Monte-Carlo, Cp/Cpk/Pp/Ppk, and Pareto report."""

    lsl_mm: float
    usl_mm: float
    nominal_mean_mm: float
    shifted_mean_mm: float
    worst_case_half_mm: float
    bender_half_mm: float
    rss_sigma_mm: float
    rss_3sigma_mm: float
    rss_6sigma_mm: float
    cp: float
    cpk: float
    mc_samples: int
    mc_seed: int
    mc_mean_mm: float
    mc_sigma_mm: float
    mc_3sigma_bounds_mm: tuple[float, float]
    mc_6sigma_bounds_mm: tuple[float, float]
    pp: float
    ppk: float
    mc_yield_pct: float
    mc_dpmo: float
    variance_pareto: tuple[tuple[str, float], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'lsl_mm': round(self.lsl_mm, 6), 'usl_mm': round(self.usl_mm, 6),
            'nominal_mean_mm': round(self.nominal_mean_mm, 6),
            'shifted_mean_mm': round(self.shifted_mean_mm, 6),
            'worst_case_half_mm': round(self.worst_case_half_mm, 6),
            'bender_half_mm': round(self.bender_half_mm, 6),
            'rss_sigma_mm': round(self.rss_sigma_mm, 6),
            'rss_3sigma_mm': round(self.rss_3sigma_mm, 6),
            'rss_6sigma_mm': round(self.rss_6sigma_mm, 6),
            'cp': round(self.cp, 4), 'cpk': round(self.cpk, 4),
            'mc_samples': self.mc_samples, 'mc_seed': self.mc_seed,
            'mc_mean_mm': round(self.mc_mean_mm, 6), 'mc_sigma_mm': round(self.mc_sigma_mm, 6),
            'mc_3sigma_bounds_mm': [round(v, 6) for v in self.mc_3sigma_bounds_mm],
            'mc_6sigma_bounds_mm': [round(v, 6) for v in self.mc_6sigma_bounds_mm],
            'pp': round(self.pp, 4), 'ppk': round(self.ppk, 4),
            'mc_yield_pct': round(self.mc_yield_pct, 4), 'mc_dpmo': round(self.mc_dpmo, 2),
            'variance_pareto': [[n, round(p, 4)] for n, p in self.variance_pareto],
        }


def analyze_statistical_stackup(
    contributors: Sequence[ToleranceContributor],
    lsl: Any,
    usl: Any,
    *,
    n_samples: int = 20000,
    seed: int = 42,
    bender_factor: float = 1.5,
) -> StatisticalStackupResult:
    """Run worst-case, Bender/RSS, and deterministic Monte-Carlo stackup analysis."""
    items = list(contributors)
    if not items or not all(isinstance(c, ToleranceContributor) for c in items):
        raise ValueError('contributors must be a non-empty sequence of ToleranceContributor.')
    lsl_mm = _req_len_mm(lsl, 'lsl', allow_nonpositive=True)
    usl_mm = _req_len_mm(usl, 'usl', allow_nonpositive=True)
    if usl_mm <= lsl_mm:
        raise ValueError(f'usl ({usl_mm} mm) must exceed lsl ({lsl_mm} mm).')
    n_mc = _req_int(n_samples, 'n_samples', 100)
    mc_seed = _req_int(seed, 'seed', 0)
    b_fac = _req_num(bender_factor, 'bender_factor', positive=True)

    nom_mean = sum(c.sensitivity * c.midpoint_mm for c in items)
    shifted_mean = sum(c.sensitivity * (c.midpoint_mm + c.mean_shift_sigma * c.sigma_mm) for c in items)
    wc_half = sum(abs(c.sensitivity) * c.half_tol_mm for c in items)
    bender_half = b_fac * math.sqrt(sum((c.sensitivity * c.half_tol_mm) ** 2 for c in items))

    var_terms = [(c.name, (c.sensitivity * c.sigma_mm) ** 2) for c in items]
    total_var = sum(v for _, v in var_terms)
    rss_sigma = math.sqrt(total_var)
    cp = (usl_mm - lsl_mm) / (6.0 * rss_sigma)
    cpk = min((usl_mm - shifted_mean) / (3.0 * rss_sigma), (shifted_mean - lsl_mm) / (3.0 * rss_sigma))

    pareto = tuple(
        sorted(((name, 100.0 * v / total_var) for name, v in var_terms), key=lambda kv: kv[1], reverse=True)
    )

    rng = np.random.default_rng(mc_seed)
    acc = np.zeros(n_mc, dtype=float)
    for c in items:
        mid = c.midpoint_mm
        half = c.half_tol_mm
        shift = c.mean_shift_sigma * c.sigma_mm
        if c.distribution == 'normal':
            draw = rng.normal(mid + shift, c.sigma_mm, size=n_mc)
        elif c.distribution == 'uniform':
            draw = rng.uniform(mid - half, mid + half, size=n_mc) + shift
        else:
            draw = rng.triangular(mid - half, mid, mid + half, size=n_mc) + shift
        acc += float(c.sensitivity) * draw

    mc_mean = float(np.mean(acc))
    mc_sigma = float(np.std(acc, ddof=1))
    in_spec = int(np.sum((acc >= lsl_mm) & (acc <= usl_mm)))
    yield_pct = 100.0 * (in_spec / float(n_mc))
    dpmo = 1e6 * (1.0 - (in_spec / float(n_mc)))
    pp = (usl_mm - lsl_mm) / (6.0 * mc_sigma)
    ppk = min((usl_mm - mc_mean) / (3.0 * mc_sigma), (mc_mean - lsl_mm) / (3.0 * mc_sigma))

    return StatisticalStackupResult(
        lsl_mm=lsl_mm, usl_mm=usl_mm, nominal_mean_mm=nom_mean, shifted_mean_mm=shifted_mean,
        worst_case_half_mm=wc_half, bender_half_mm=bender_half, rss_sigma_mm=rss_sigma,
        rss_3sigma_mm=3.0 * rss_sigma, rss_6sigma_mm=6.0 * rss_sigma, cp=cp, cpk=cpk,
        mc_samples=n_mc, mc_seed=mc_seed, mc_mean_mm=mc_mean, mc_sigma_mm=mc_sigma,
        mc_3sigma_bounds_mm=(mc_mean - 3.0 * mc_sigma, mc_mean + 3.0 * mc_sigma),
        mc_6sigma_bounds_mm=(mc_mean - 6.0 * mc_sigma, mc_mean + 6.0 * mc_sigma),
        pp=pp, ppk=ppk, mc_yield_pct=yield_pct, mc_dpmo=dpmo, variance_pareto=pareto,
    )


@dataclass(frozen=True)
class ToleranceAllocationResult:
    """Cost-optimal tolerance allocation meeting a target RSS stackup or Cpk."""

    target_rss_half_tol_mm: float
    achieved_rss_half_tol_mm: float
    baseline_cost: float
    optimized_cost: float
    cost_savings_pct: float
    allocated_tolerances_mm: dict[str, float]
    feasible: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'target_rss_half_tol_mm': round(self.target_rss_half_tol_mm, 6),
            'achieved_rss_half_tol_mm': round(self.achieved_rss_half_tol_mm, 6),
            'baseline_cost': round(self.baseline_cost, 4),
            'optimized_cost': round(self.optimized_cost, 4),
            'cost_savings_pct': round(self.cost_savings_pct, 4),
            'allocated_tolerances_mm': {k: round(v, 6) for k, v in self.allocated_tolerances_mm.items()},
            'feasible': self.feasible,
        }


def optimize_tolerance_allocation(
    contributors: Sequence[ToleranceContributor],
    target_rss_half_tol: Any,
    *,
    target_cpk: float | None = None,
    lsl: Any = None,
    usl: Any = None,
) -> ToleranceAllocationResult:
    """Minimize ``sum(a_i + b_i / t_i^k_i)`` subject to target RSS/Cpk stack limit."""
    items = list(contributors)
    if not items or not all(isinstance(c, ToleranceContributor) for c in items):
        raise ValueError('contributors must be a non-empty sequence of ToleranceContributor.')
    target_half_mm = _req_len_mm(target_rss_half_tol, 'target_rss_half_tol')

    if target_cpk is not None:
        cpk_req = _req_num(target_cpk, 'target_cpk', positive=True)
        if lsl is None or usl is None:
            raise ValueError('lsl and usl must be provided when target_cpk is specified.')
        lsl_mm = _req_len_mm(lsl, 'lsl', allow_nonpositive=True)
        usl_mm = _req_len_mm(usl, 'usl', allow_nonpositive=True)
        if usl_mm <= lsl_mm:
            raise ValueError('usl must exceed lsl.')
        nom_mean = sum(c.sensitivity * c.midpoint_mm for c in items)
        margin = min(usl_mm - nom_mean, nom_mean - lsl_mm)
        if margin <= 0.0:
            raise ValueError('Nominal stackup mean lies outside [lsl, usl].')
        target_half_mm = min(target_half_mm, margin / cpk_req)

    # Effective variance weight w_i such that (3 * sigma_stack)^2 = sum(w_i * t_i^2)
    weights: list[float] = []
    bounds: list[tuple[float, float]] = []
    for c in items:
        if c.distribution == 'normal':
            scale = 1.0 / float(c.cp_assumed)
        elif c.distribution == 'uniform':
            scale = math.sqrt(3.0)
        else:
            scale = math.sqrt(1.5)
        weights.append((float(c.sensitivity) * scale) ** 2)
        lo = 1e-5 if c.min_tol is None else _req_len_mm(c.min_tol, 'min_tol')
        hi = 1e3 if c.max_tol is None else _req_len_mm(c.max_tol, 'max_tol')
        bounds.append((lo, hi))

    target_var9 = target_half_mm * target_half_mm
    min_var9 = sum(w * (lo * lo) for w, (lo, _) in zip(weights, bounds))
    baseline_cost = sum(c.cost_at(c.half_tol_mm) for c in items)

    if min_var9 > target_var9 * (1.0 + 1e-12):
        alloc = {c.name: lo for c, (lo, _) in zip(items, bounds)}
        opt_cost = sum(c.cost_at(alloc[c.name]) for c in items)
        return ToleranceAllocationResult(
            target_rss_half_tol_mm=target_half_mm, achieved_rss_half_tol_mm=math.sqrt(min_var9),
            baseline_cost=baseline_cost, optimized_cost=opt_cost,
            cost_savings_pct=100.0 * (baseline_cost - opt_cost) / max(baseline_cost, 1e-12),
            allocated_tolerances_mm=alloc, feasible=False,
        )

    def _tols_for_lam(lam: float) -> list[float]:
        res: list[float] = []
        for c, w, (lo, hi) in zip(items, weights, bounds):
            k = float(c.cost_k)
            t = ((k * float(c.cost_b)) / (2.0 * lam * w)) ** (1.0 / (k + 2.0))
            res.append(min(hi, max(lo, t)))
        return res

    def _var9_for_lam(lam: float) -> float:
        return sum(w * (t * t) for w, t in zip(weights, _tols_for_lam(lam)))

    lam_lo, lam_hi = 1e-18, 1e18
    for _ in range(96):
        lam_mid = math.sqrt(lam_lo * lam_hi)
        if _var9_for_lam(lam_mid) > target_var9:
            lam_lo = lam_mid
        else:
            lam_hi = lam_mid

    best_tols = _tols_for_lam(lam_hi)
    alloc_map = {c.name: t for c, t in zip(items, best_tols)}
    opt_cost = sum(c.cost_at(t) for c, t in zip(items, best_tols))
    achieved = math.sqrt(sum(w * (t * t) for w, t in zip(weights, best_tols)))
    savings = 100.0 * (baseline_cost - opt_cost) / max(baseline_cost, 1e-12)
    return ToleranceAllocationResult(
        target_rss_half_tol_mm=target_half_mm, achieved_rss_half_tol_mm=achieved,
        baseline_cost=baseline_cost, optimized_cost=opt_cost, cost_savings_pct=savings,
        allocated_tolerances_mm=alloc_map, feasible=True,
    )
