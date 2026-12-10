"""Pure-Python + NumPy GD&T & 1D tolerance stack-up engine (zero OCC/Qt imports).

Provides:
1. :class:`ToleranceDimension` — Pint-validated nominal & bilateral/asymmetric tolerances.
2. :func:`analyze_stackup` — Worst-Case, RSS (3-sigma, Cp/Cpk, % variance contribution),
   and deterministic seeded Monte Carlo simulation.
3. :func:`compute_bonus_tolerance` — exact ASME Y14.5 MMC/LMC bonus tolerance &
   virtual condition for internal (``'hole'``) and external (``'shaft'``) features of size.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np


def _req_len_mm(val: Any, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.'
        )
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}')
    return mag


class ToleranceDimension:
    """Single 1D tolerance chain contributor with strict Pint length validation.

    ``plus_tol`` and ``minus_tol`` are non-negative length quantities defining the
    allowed range ``[nominal - minus_tol, nominal + plus_tol]``.
    """

    __slots__ = (
        'name', 'nominal_mm', 'plus_tol_mm', 'minus_tol_mm',
        'sign', 'distribution', 'sigma_level',
    )

    def __init__(
        self,
        name: str,
        nominal: Any,
        plus_tol: Any,
        minus_tol: Any,
        sign: int = 1,
        distribution: str = 'normal',
        sigma_level: float = 3.0,
    ) -> None:
        if not str(name).strip():
            raise ValueError('ToleranceDimension.name must be non-empty.')
        if sign not in (1, -1) or isinstance(sign, bool):
            raise ValueError(f'sign must be +1 or -1, got {sign!r}')
        if distribution not in ('normal', 'uniform'):
            raise ValueError(f"distribution must be 'normal' or 'uniform', got {distribution!r}")
        sig = float(sigma_level)
        if not math.isfinite(sig) or sig <= 0.0:
            raise ValueError(f'sigma_level must be finite and > 0, got {sigma_level!r}')

        nom_mm = _req_len_mm(nominal, f'{name}.nominal')
        plus_mm = _req_len_mm(plus_tol, f'{name}.plus_tol')
        minus_mm = _req_len_mm(minus_tol, f'{name}.minus_tol')
        if plus_mm < 0.0:
            raise ValueError(f'{name}.plus_tol must be >= 0 mm, got {plus_mm}')
        if minus_mm < 0.0:
            raise ValueError(f'{name}.minus_tol must be >= 0 mm, got {minus_mm}')

        self.name: str = str(name)
        self.nominal_mm: float = nom_mm
        self.plus_tol_mm: float = plus_mm
        self.minus_tol_mm: float = minus_mm
        self.sign: int = int(sign)
        self.distribution: str = distribution
        self.sigma_level: float = sig

    @property
    def mean_mm(self) -> float:
        return self.nominal_mm + 0.5 * (self.plus_tol_mm - self.minus_tol_mm)

    @property
    def half_tol_mm(self) -> float:
        return 0.5 * (self.plus_tol_mm + self.minus_tol_mm)

    @property
    def std_mm(self) -> float:
        half = self.half_tol_mm
        if self.distribution == 'uniform':
            return half / math.sqrt(3.0)
        return half / self.sigma_level

    @property
    def min_mm(self) -> float:
        return self.nominal_mm - self.minus_tol_mm

    @property
    def max_mm(self) -> float:
        return self.nominal_mm + self.plus_tol_mm

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'nominal_mm': round(self.nominal_mm, 6),
            'plus_tol_mm': round(self.plus_tol_mm, 6),
            'minus_tol_mm': round(self.minus_tol_mm, 6),
            'sign': self.sign,
            'distribution': self.distribution,
            'sigma_level': round(self.sigma_level, 6),
            'std_mm': round(self.std_mm, 6),
        }


@dataclass(frozen=True)
class DimensionContribution:
    """Per-dimension RSS variance contribution ranking entry."""

    name: str
    sign: int
    half_tol_mm: float
    std_mm: float
    variance_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'sign': self.sign,
            'half_tol_mm': round(self.half_tol_mm, 6),
            'std_mm': round(self.std_mm, 6),
            'variance_pct': round(self.variance_pct, 6),
        }


@dataclass(frozen=True)
class StackupResult:
    """Combined Worst-Case, RSS, and Monte Carlo tolerance stack-up report."""

    nominal_gap_mm: float
    mean_gap_mm: float
    spec_min_mm: float
    spec_max_mm: float
    # Worst-Case
    wc_min_mm: float
    wc_max_mm: float
    wc_pass: bool
    # RSS (3-sigma)
    rss_sigma_mm: float
    rss_min_mm: float
    rss_max_mm: float
    rss_pass: bool
    cp: float
    cpk: float
    contributions: tuple[DimensionContribution, ...]
    # Monte Carlo
    seed: int
    samples: int
    mc_mean_mm: float
    mc_std_mm: float
    mc_min_mm: float
    mc_max_mm: float
    mc_yield_pct: float
    mc_ppm_defects: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'nominal_gap_mm': round(self.nominal_gap_mm, 6),
            'mean_gap_mm': round(self.mean_gap_mm, 6),
            'spec_min_mm': round(self.spec_min_mm, 6),
            'spec_max_mm': round(self.spec_max_mm, 6),
            'worst_case': {
                'min_mm': round(self.wc_min_mm, 6),
                'max_mm': round(self.wc_max_mm, 6),
                'pass': self.wc_pass,
            },
            'rss': {
                'sigma_mm': round(self.rss_sigma_mm, 6),
                'min_mm': round(self.rss_min_mm, 6),
                'max_mm': round(self.rss_max_mm, 6),
                'pass': self.rss_pass,
                'cp': round(self.cp, 6) if math.isfinite(self.cp) else None,
                'cpk': round(self.cpk, 6) if math.isfinite(self.cpk) else None,
                'contributions': [c.to_dict() for c in self.contributions],
            },
            'monte_carlo': {
                'seed': self.seed,
                'samples': self.samples,
                'mean_mm': round(self.mc_mean_mm, 6),
                'std_mm': round(self.mc_std_mm, 6),
                'min_mm': round(self.mc_min_mm, 6),
                'max_mm': round(self.mc_max_mm, 6),
                'yield_pct': round(self.mc_yield_pct, 6),
                'ppm_defects': round(self.mc_ppm_defects, 3),
            },
        }


def analyze_stackup(
    dimensions: Sequence[ToleranceDimension],
    spec_min: Any,
    spec_max: Any,
    seed: int = 42,
    samples: int = 10000,
) -> StackupResult:
    """Run Worst-Case, RSS, and seeded Monte Carlo tolerance stack-up analysis."""
    if not dimensions:
        raise ValueError('dimensions must be non-empty.')
    for idx, d in enumerate(dimensions):
        if not isinstance(d, ToleranceDimension):
            raise TypeError(f'dimensions[{idx}] must be a ToleranceDimension, got {type(d).__name__}.')

    smin = _req_len_mm(spec_min, 'spec_min')
    smax = _req_len_mm(spec_max, 'spec_max')
    if smax <= smin:
        raise ValueError(f'spec_max ({smax} mm) must exceed spec_min ({smin} mm).')
    if not isinstance(samples, int) or isinstance(samples, bool) or samples < 1:
        raise ValueError(f'samples must be an integer >= 1, got {samples!r}')

    nom_gap = sum(d.sign * d.nominal_mm for d in dimensions)
    mean_gap = sum(d.sign * d.mean_mm for d in dimensions)

    # Worst-Case bounds
    wc_min = sum(d.min_mm if d.sign > 0 else -d.max_mm for d in dimensions)
    wc_max = sum(d.max_mm if d.sign > 0 else -d.min_mm for d in dimensions)
    wc_pass = (wc_min >= smin - 1e-12) and (wc_max <= smax + 1e-12)

    # RSS (3-sigma), Cp/Cpk, and % variance contribution ranking
    variances = [d.std_mm ** 2 for d in dimensions]
    total_var = sum(variances)
    rss_sigma = math.sqrt(total_var)
    rss_min = mean_gap - 3.0 * rss_sigma
    rss_max = mean_gap + 3.0 * rss_sigma
    rss_pass = (rss_min >= smin - 1e-12) and (rss_max <= smax + 1e-12)

    if rss_sigma > 0.0:
        cp = (smax - smin) / (6.0 * rss_sigma)
        cpk = min(smax - mean_gap, mean_gap - smin) / (3.0 * rss_sigma)
        contribs = [
            DimensionContribution(d.name, d.sign, d.half_tol_mm, d.std_mm, 100.0 * v / total_var)
            for d, v in zip(dimensions, variances)
        ]
    else:
        cp = float('inf')
        cpk = float('inf') if (smin <= mean_gap <= smax) else float('-inf')
        contribs = [DimensionContribution(d.name, d.sign, d.half_tol_mm, 0.0, 0.0) for d in dimensions]
    contribs.sort(key=lambda c: (-c.variance_pct, c.name))

    # Deterministic seeded Monte Carlo
    rng = np.random.default_rng(seed)
    gap_draws = np.zeros(samples, dtype=np.float64)
    for d in dimensions:
        if d.half_tol_mm == 0.0:
            draw = np.full(samples, d.nominal_mm, dtype=np.float64)
        elif d.distribution == 'uniform':
            draw = rng.uniform(d.min_mm, d.max_mm, size=samples)
        else:
            draw = rng.normal(d.mean_mm, d.std_mm, size=samples)
        gap_draws += d.sign * draw

    in_spec = int(np.count_nonzero((gap_draws >= smin) & (gap_draws <= smax)))
    out_of_spec = samples - in_spec
    mc_yield = 100.0 * in_spec / samples
    mc_ppm = 1_000_000.0 * out_of_spec / samples

    return StackupResult(
        nominal_gap_mm=nom_gap,
        mean_gap_mm=mean_gap,
        spec_min_mm=smin,
        spec_max_mm=smax,
        wc_min_mm=wc_min,
        wc_max_mm=wc_max,
        wc_pass=wc_pass,
        rss_sigma_mm=rss_sigma,
        rss_min_mm=rss_min,
        rss_max_mm=rss_max,
        rss_pass=rss_pass,
        cp=cp,
        cpk=cpk,
        contributions=tuple(contribs),
        seed=int(seed),
        samples=samples,
        mc_mean_mm=float(np.mean(gap_draws)),
        mc_std_mm=float(np.std(gap_draws, ddof=1)) if samples > 1 else 0.0,
        mc_min_mm=float(np.min(gap_draws)),
        mc_max_mm=float(np.max(gap_draws)),
        mc_yield_pct=mc_yield,
        mc_ppm_defects=mc_ppm,
    )


@dataclass(frozen=True)
class BonusToleranceResult:
    """ASME Y14.5 MMC/LMC bonus tolerance & virtual condition report."""

    feature_type: str
    modifier: str
    feature_size_mm: float
    mmc_size_mm: float
    lmc_size_mm: float
    geometric_tol_mm: float
    bonus_tol_mm: float
    total_tol_mm: float
    virtual_condition_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'feature_type': self.feature_type,
            'modifier': self.modifier,
            'feature_size_mm': round(self.feature_size_mm, 6),
            'mmc_size_mm': round(self.mmc_size_mm, 6),
            'lmc_size_mm': round(self.lmc_size_mm, 6),
            'geometric_tol_mm': round(self.geometric_tol_mm, 6),
            'bonus_tol_mm': round(self.bonus_tol_mm, 6),
            'total_tol_mm': round(self.total_tol_mm, 6),
            'virtual_condition_mm': round(self.virtual_condition_mm, 6),
        }


def compute_bonus_tolerance(
    feature_type: str,
    mmc_or_lmc: str,
    feature_size: Any,
    mmc_size: Any,
    lmc_size: Any,
    geometric_tol: Any,
) -> BonusToleranceResult:
    """Compute ASME Y14.5 MMC/LMC bonus tolerance and virtual condition.

    - ``feature_type='hole'`` (internal): ``mmc_size < lmc_size``;
      ``VC(MMC) = mmc_size - geometric_tol``, ``VC(LMC) = lmc_size + geometric_tol``.
    - ``feature_type='shaft'`` (external): ``mmc_size > lmc_size``;
      ``VC(MMC) = mmc_size + geometric_tol``, ``VC(LMC) = lmc_size - geometric_tol``.
    """
    ftype = str(feature_type).strip().lower()
    if ftype not in ('hole', 'shaft'):
        raise ValueError(f"feature_type must be 'hole' or 'shaft', got {feature_type!r}")
    mod = str(mmc_or_lmc).strip().upper()
    if mod not in ('MMC', 'LMC'):
        raise ValueError(f"mmc_or_lmc must be 'MMC' or 'LMC', got {mmc_or_lmc!r}")

    f_mm = _req_len_mm(feature_size, 'feature_size')
    mmc_mm = _req_len_mm(mmc_size, 'mmc_size')
    lmc_mm = _req_len_mm(lmc_size, 'lmc_size')
    gtol_mm = _req_len_mm(geometric_tol, 'geometric_tol')
    if gtol_mm < 0.0:
        raise ValueError(f'geometric_tol must be >= 0 mm, got {gtol_mm}')

    if ftype == 'hole' and not (mmc_mm < lmc_mm):
        raise ValueError(f'For internal hole, mmc_size ({mmc_mm} mm) must be < lmc_size ({lmc_mm} mm).')
    if ftype == 'shaft' and not (mmc_mm > lmc_mm):
        raise ValueError(f'For external shaft, mmc_size ({mmc_mm} mm) must be > lmc_size ({lmc_mm} mm).')

    lo, hi = min(mmc_mm, lmc_mm), max(mmc_mm, lmc_mm)
    if f_mm < lo - 1e-9 or f_mm > hi + 1e-9:
        raise ValueError(
            f'feature_size ({f_mm:.4f} mm) is outside size limits [{lo:.4f}, {hi:.4f}] mm.'
        )

    bonus = abs(f_mm - mmc_mm) if mod == 'MMC' else abs(f_mm - lmc_mm)
    total = gtol_mm + bonus
    if ftype == 'hole':
        vc = (mmc_mm - gtol_mm) if mod == 'MMC' else (lmc_mm + gtol_mm)
    else:
        vc = (mmc_mm + gtol_mm) if mod == 'MMC' else (lmc_mm - gtol_mm)

    return BonusToleranceResult(
        feature_type=ftype,
        modifier=mod,
        feature_size_mm=f_mm,
        mmc_size_mm=mmc_mm,
        lmc_size_mm=lmc_mm,
        geometric_tol_mm=gtol_mm,
        bonus_tol_mm=bonus,
        total_tol_mm=total,
        virtual_condition_mm=vc,
    )
