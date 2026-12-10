"""AIAG MSA Gage R&R (2-Way ANOVA) & ISO GUM Measurement Uncertainty Budget.

Pure-Python + NumPy metrology engine (zero OCC, PyQt6, or OpenGL dependencies):
  1. Exact 2-way crossed ANOVA Gage R&R (AIAG MSA 4th Ed.) from an
     ``operators x parts x trials`` measurement tensor: repeatability (EV),
     reproducibility (AV), part-to-part (PV), ``%GRR`` (Study Variation &
     Tolerance), ``ndc`` distinct categories, and AIAG grade.
  2. ISO GUM (JCGM 100:2008) Type-A & Type-B measurement uncertainty combiner:
     combined standard uncertainty ``u_c``, Welch-Satterthwaite effective DOF
     ``nu_eff``, expanded uncertainty ``U = k * u_c``, and variance Pareto.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'GUMBudgetResult',
    'GUMComponentResult',
    'GUMComponentSpec',
    'GageRRResult',
    'analyze_gage_rr_anova',
    'analyze_gum_uncertainty',
]

_DIST_DIVISOR: dict[str, float] = {
    'normal': 1.0,
    'rectangular': math.sqrt(3.0),
    'triangular': math.sqrt(6.0),
    'u_shaped': math.sqrt(2.0),
}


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


def _student_t_95(nu_eff: float) -> float:
    """Two-sided 95% Student-t coverage factor k(nu_eff)."""
    if not math.isfinite(nu_eff) or nu_eff >= 1000.0:
        return 1.96
    nu = max(1.0, nu_eff)
    if nu < 2.0:
        return 12.706 if nu <= 1.1 else 4.303
    if nu < 3.0:
        return 4.303 - (nu - 2.0) * (4.303 - 3.182)
    return float(1.95996 + 2.37227 / nu + 2.8225 / (nu * nu) + 2.5558 / (nu ** 3))


def _gum_pareto_key(item: GUMComponentResult) -> tuple[float, str]:
    return (-item.variance_pct, item.name)


@dataclass(frozen=True)
class GageRRResult:
    """AIAG MSA 2-way crossed ANOVA Gage R&R result."""

    n_operators: int
    n_parts: int
    n_trials: int
    ms_operator: float
    ms_part: float
    ms_interaction: float
    ms_equipment: float
    sigma_repeatability_ev: float
    sigma_reproducibility_av: float
    sigma_grr: float
    sigma_part_pv: float
    sigma_total_tv: float
    pct_grr_study_var: float
    pct_grr_tolerance: float | None
    ndc: int
    aiag_grade: str
    passes_aiag: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class GUMComponentSpec:
    """Single ISO GUM Type-A or Type-B uncertainty source."""

    name: str
    kind: str = 'type_b'
    distribution: str = 'rectangular'
    value: float | None = None
    samples: tuple[float, ...] | None = None
    sensitivity_c: float = 1.0
    dof: float | None = None


@dataclass(frozen=True)
class GUMComponentResult:
    """Evaluated ISO GUM uncertainty component & variance share."""

    name: str
    kind: str
    distribution: str
    standard_uncertainty_u: float
    sensitivity_c: float
    effective_contribution: float
    dof: float
    variance_pct: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class GUMBudgetResult:
    """Combined ISO GUM uncertainty budget with Welch-Satterthwaite DOF & Pareto."""

    components: tuple[GUMComponentResult, ...]
    combined_standard_uncertainty_uc: float
    effective_dof_nu_eff: float
    coverage_factor_k: float
    expanded_uncertainty_u: float
    dominant_source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'components': [c.to_dict() for c in self.components],
            'combined_standard_uncertainty_uc': self.combined_standard_uncertainty_uc,
            'effective_dof_nu_eff': self.effective_dof_nu_eff if math.isfinite(self.effective_dof_nu_eff) else None,
            'coverage_factor_k': self.coverage_factor_k,
            'expanded_uncertainty_u': self.expanded_uncertainty_u,
            'dominant_source': self.dominant_source,
        }


def analyze_gage_rr_anova(
    measurements: Sequence[Sequence[Sequence[float]]] | np.ndarray,
    *,
    tolerance_width: float | None = None,
    study_sigma: float = 6.0,
) -> GageRRResult:
    """Compute AIAG MSA 4th Ed. 2-way crossed ANOVA Gage R&R."""
    arr = np.asarray(measurements, dtype=float)
    if arr.ndim != 3:
        raise ValueError(f'measurements must be a 3D (operators, parts, trials) array, got ndim={arr.ndim}.')
    n_op, n_part, n_rep = arr.shape
    if n_op < 2 or n_part < 2 or n_rep < 2:
        raise ValueError(f'Need >= 2 operators, parts, and trials; got shape {arr.shape}.')
    if not np.all(np.isfinite(arr)):
        raise ValueError('measurements must contain only finite numbers.')

    k_sig = _req_float(study_sigma, 'study_sigma', min_val=1.0)
    tol_w: float | None = None
    if tolerance_width is not None:
        tol_w = _req_float(tolerance_width, 'tolerance_width', min_val=0.0, strict_min=True)

    grand_mean = float(np.mean(arr))
    op_means = np.mean(arr, axis=(1, 2))
    part_means = np.mean(arr, axis=(0, 2))
    cell_means = np.mean(arr, axis=2)

    ss_op = float(n_part * n_rep * np.sum((op_means - grand_mean) ** 2))
    ss_part = float(n_op * n_rep * np.sum((part_means - grand_mean) ** 2))
    int_resid = cell_means - op_means[:, None] - part_means[None, :] + grand_mean
    ss_int = float(n_rep * np.sum(int_resid ** 2))
    ss_equip = float(np.sum((arr - cell_means[:, :, None]) ** 2))

    ms_op = ss_op / (n_op - 1)
    ms_part = ss_part / (n_part - 1)
    ms_int = ss_int / ((n_op - 1) * (n_part - 1))
    ms_equip = ss_equip / (n_op * n_part * (n_rep - 1))

    var_ev = max(0.0, ms_equip)
    var_int = max(0.0, (ms_int - ms_equip) / n_rep)
    var_op = max(0.0, (ms_op - ms_int) / (n_part * n_rep))
    var_av = var_op + var_int
    var_grr = var_ev + var_av
    var_pv = max(0.0, (ms_part - ms_int) / (n_op * n_rep))
    var_tv = var_grr + var_pv

    sig_ev = math.sqrt(var_ev)
    sig_av = math.sqrt(var_av)
    sig_grr = math.sqrt(var_grr)
    sig_pv = math.sqrt(var_pv)
    sig_tv = math.sqrt(var_tv)

    pct_sv = (100.0 * sig_grr / sig_tv) if sig_tv > 1e-15 else 0.0
    pct_tol = (100.0 * k_sig * sig_grr / tol_w) if tol_w is not None else None
    ndc = int(math.floor(1.41 * sig_pv / sig_grr)) if sig_grr > 1e-15 else (999 if sig_pv > 0.0 else 0)
    if sig_pv > 0.0 and ndc < 1:
        ndc = 1

    metric = pct_tol if pct_tol is not None else pct_sv
    if metric < 10.0:
        grade = 'ACCEPTABLE'
    elif metric <= 30.0:
        grade = 'MARGINAL'
    else:
        grade = 'UNACCEPTABLE'

    return GageRRResult(
        n_op, n_part, n_rep,
        float(ms_op), float(ms_part), float(ms_int), float(ms_equip),
        float(sig_ev), float(sig_av), float(sig_grr), float(sig_pv), float(sig_tv),
        float(pct_sv), float(pct_tol) if pct_tol is not None else None,
        ndc, grade, bool(grade == 'ACCEPTABLE' and ndc >= 5),
    )


def analyze_gum_uncertainty(
    components: Sequence[GUMComponentSpec],
    *,
    coverage_k_override: float | None = None,
) -> GUMBudgetResult:
    """Combine Type-A & Type-B uncertainty sources per ISO GUM (JCGM 100:2008)."""
    if not components:
        raise ValueError('components must contain at least one GUMComponentSpec.')

    raw_rows: list[tuple[str, str, str, float, float, float, float]] = []
    sum_var = 0.0
    ws_denom = 0.0

    for comp in components:
        if comp.kind not in ('type_a', 'type_b'):
            raise ValueError(f"kind must be 'type_a' or 'type_b', got {comp.kind!r}.")
        if comp.distribution not in _DIST_DIVISOR:
            raise ValueError(f'distribution must be one of {sorted(_DIST_DIVISOR)}, got {comp.distribution!r}.')
        c_sens = _req_float(comp.sensitivity_c, f'{comp.name}.sensitivity_c')

        if comp.kind == 'type_a' and comp.samples is not None:
            samp = np.asarray(comp.samples, dtype=float)
            if samp.ndim != 1 or samp.size < 2:
                raise ValueError(f'{comp.name}.samples requires at least 2 observations.')
            u_std = float(np.std(samp, ddof=1) / math.sqrt(samp.size))
            dof_val = float(samp.size - 1) if comp.dof is None else _req_float(comp.dof, f'{comp.name}.dof', min_val=1.0)
        else:
            if comp.value is None:
                raise ValueError(f'{comp.name} requires value (or samples for type_a).')
            v_in = _req_float(comp.value, f'{comp.name}.value', min_val=0.0)
            u_std = v_in / _DIST_DIVISOR[comp.distribution]
            dof_val = float('inf') if comp.dof is None else _req_float(comp.dof, f'{comp.name}.dof', min_val=1.0)

        contrib = abs(c_sens) * u_std
        sum_var += contrib * contrib
        if math.isfinite(dof_val) and contrib > 0.0:
            ws_denom += (contrib ** 4) / dof_val
        raw_rows.append((comp.name, comp.kind, comp.distribution, u_std, c_sens, contrib, dof_val))

    u_c = math.sqrt(sum_var)
    nu_eff = (u_c ** 4) / ws_denom if ws_denom > 1e-30 else float('inf')
    k_cov = _req_float(coverage_k_override, 'coverage_k_override', min_val=0.0, strict_min=True) if coverage_k_override is not None else _student_t_95(nu_eff)
    u_exp = k_cov * u_c

    evaluated: list[GUMComponentResult] = []
    for name, kind, dist, u_std, c_sens, contrib, dof_val in raw_rows:
        var_pct = (100.0 * (contrib * contrib) / sum_var) if sum_var > 1e-30 else 0.0
        evaluated.append(GUMComponentResult(
            name, kind, dist, float(u_std), float(c_sens), float(contrib), float(dof_val), float(var_pct),
        ))
    evaluated.sort(key=_gum_pareto_key)

    return GUMBudgetResult(
        components=tuple(evaluated),
        combined_standard_uncertainty_uc=float(u_c),
        effective_dof_nu_eff=float(nu_eff),
        coverage_factor_k=float(k_cov),
        expanded_uncertainty_u=float(u_exp),
        dominant_source=evaluated[0].name,
    )
