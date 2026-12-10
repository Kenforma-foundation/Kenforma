"""ASME Y14.5 MMC/LMC Virtual Condition, Bonus Tolerance & Datum-Shift Budget.

Pure-Python GD&T tolerance engine covering:
- Internal (hole/slot) and external (pin/boss) features of size at MMC or LMC.
- Exact Virtual Condition (VC), Resultant Condition (RC), bonus tolerance &
  datum feature shift (MMB/LMB).
- Composite position (PLTZF vs FRTZF) compliance check & functional GO gage
  pin/ring sizing.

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
class FeatureOfSizeSpec:
    """ASME Y14.5 feature of size (internal hole or external pin) & position callout."""

    feature_kind: str  # 'internal' or 'external'
    nominal_size_mm: float
    plus_tol_mm: float
    minus_tol_mm: float
    position_tol_mm: float
    material_condition: str = 'MMC'  # 'MMC', 'LMC', or 'RFS'
    actual_mating_size_mm: float | None = None
    frtzf_position_tol_mm: float | None = None


@dataclass(frozen=True)
class DatumFeatureSpec:
    """Datum feature of size referenced at MMB/LMB/RMB for datum shift budget."""

    datum_letter: str
    feature_kind: str  # 'internal' or 'external'
    nominal_size_mm: float
    plus_tol_mm: float
    minus_tol_mm: float
    datum_boundary_tol_mm: float = 0.0
    boundary_modifier: str = 'MMB'  # 'MMB', 'LMB', or 'RMB'
    actual_mating_size_mm: float | None = None


@dataclass(frozen=True)
class DatumShiftMMCResult:
    """ASME Y14.5 virtual condition, bonus tolerance, datum shift & gage sizing."""

    feature_kind: str
    material_condition: str
    mmc_size_mm: float
    lmc_size_mm: float
    virtual_condition_mm: float
    resultant_condition_mm: float
    actual_size_mm: float
    bonus_tolerance_mm: float
    total_position_tol_mm: float
    frtzf_total_tol_mm: float | None
    datum_boundary_mm: float
    datum_shift_mm: float
    total_pattern_shift_budget_mm: float
    functional_gage_size_mm: float
    measured_position_error_mm: float | None
    passes_position: bool
    passes_frtzf: bool | None

    def to_dict(self) -> dict[str, Any]:
        return {
            'feature_kind': self.feature_kind, 'material_condition': self.material_condition,
            'mmc_size_mm': round(self.mmc_size_mm, 4), 'lmc_size_mm': round(self.lmc_size_mm, 4),
            'virtual_condition_mm': round(self.virtual_condition_mm, 4),
            'resultant_condition_mm': round(self.resultant_condition_mm, 4),
            'actual_size_mm': round(self.actual_size_mm, 4),
            'bonus_tolerance_mm': round(self.bonus_tolerance_mm, 4),
            'total_position_tol_mm': round(self.total_position_tol_mm, 4),
            'frtzf_total_tol_mm': round(self.frtzf_total_tol_mm, 4) if self.frtzf_total_tol_mm is not None else None,
            'datum_boundary_mm': round(self.datum_boundary_mm, 4),
            'datum_shift_mm': round(self.datum_shift_mm, 4),
            'total_pattern_shift_budget_mm': round(self.total_pattern_shift_budget_mm, 4),
            'functional_gage_size_mm': round(self.functional_gage_size_mm, 4),
            'measured_position_error_mm': round(self.measured_position_error_mm, 4) if self.measured_position_error_mm is not None else None,
            'passes_position': self.passes_position, 'passes_frtzf': self.passes_frtzf,
        }


def _mmc_lmc(kind: str, nom: float, plus_t: float, minus_t: float) -> tuple[float, float]:
    if kind not in ('internal', 'external'):
        raise ValueError(f'feature_kind must be "internal" or "external", got {kind!r}.')
    upper = nom + plus_t
    lower = nom - minus_t
    if lower <= 0.0:
        raise ValueError('Lower size limit must be > 0.')
    return (lower, upper) if kind == 'internal' else (upper, lower)


def analyze_datum_shift_mmc(
    feature: FeatureOfSizeSpec,
    *,
    datum: DatumFeatureSpec | None = None,
    measured_position_error_mm: float | None = None,
    measured_frtzf_error_mm: float | None = None,
) -> DatumShiftMMCResult:
    """Compute ASME Y14.5 VC/RC, bonus tolerance, datum shift & functional gage size."""
    nom = _pos(feature.nominal_size_mm, 'nominal_size_mm')
    pt = _pos(feature.plus_tol_mm, 'plus_tol_mm', allow_zero=True)
    mt = _pos(feature.minus_tol_mm, 'minus_tol_mm', allow_zero=True)
    pos_t = _pos(feature.position_tol_mm, 'position_tol_mm', allow_zero=True)
    if feature.material_condition not in ('MMC', 'LMC', 'RFS'):
        raise ValueError(f'material_condition must be MMC, LMC, or RFS, got {feature.material_condition!r}.')

    mmc, lmc = _mmc_lmc(feature.feature_kind, nom, pt, mt)
    actual = nom if feature.actual_mating_size_mm is None else _pos(feature.actual_mating_size_mm, 'actual_mating_size_mm')
    lo, hi = min(mmc, lmc), max(mmc, lmc)
    if not (lo - 1e-9 <= actual <= hi + 1e-9):
        raise ValueError(f'actual_mating_size_mm ({actual}) outside size limits [{lo}, {hi}].')

    # Virtual & Resultant Condition (ASME Y14.5-2018 Section 4.11)
    if feature.material_condition == 'MMC':
        if feature.feature_kind == 'internal':
            vc = mmc - pos_t
            rc = lmc + (pos_t + abs(lmc - mmc))
        else:
            vc = mmc + pos_t
            rc = lmc - (pos_t + abs(lmc - mmc))
        bonus = abs(actual - mmc)
    elif feature.material_condition == 'LMC':
        if feature.feature_kind == 'internal':
            vc = lmc + pos_t
            rc = mmc - (pos_t + abs(lmc - mmc))
        else:
            vc = lmc - pos_t
            rc = mmc + (pos_t + abs(lmc - mmc))
        bonus = abs(actual - lmc)
    else:
        vc = (mmc - pos_t) if feature.feature_kind == 'internal' else (mmc + pos_t)
        rc = (lmc + pos_t) if feature.feature_kind == 'internal' else (lmc - pos_t)
        bonus = 0.0

    tot_pos = pos_t + bonus
    frtzf_tot: float | None = None
    if feature.frtzf_position_tol_mm is not None:
        fr_t = _pos(feature.frtzf_position_tol_mm, 'frtzf_position_tol_mm', allow_zero=True)
        if fr_t > pos_t + 1e-9:
            raise ValueError('FRTZF position tolerance cannot exceed PLTZF position tolerance.')
        frtzf_tot = fr_t + bonus

    # Datum feature shift (MMB / LMB / RMB)
    d_bound = 0.0
    d_shift = 0.0
    if datum is not None:
        if datum.boundary_modifier not in ('MMB', 'LMB', 'RMB'):
            raise ValueError(f'boundary_modifier must be MMB, LMB, or RMB, got {datum.boundary_modifier!r}.')
        d_nom = _pos(datum.nominal_size_mm, 'datum.nominal_size_mm')
        d_pt = _pos(datum.plus_tol_mm, 'datum.plus_tol_mm', allow_zero=True)
        d_mt = _pos(datum.minus_tol_mm, 'datum.minus_tol_mm', allow_zero=True)
        d_gt = _pos(datum.datum_boundary_tol_mm, 'datum.datum_boundary_tol_mm', allow_zero=True)
        d_mmc, d_lmc = _mmc_lmc(datum.feature_kind, d_nom, d_pt, d_mt)
        d_act = d_nom if datum.actual_mating_size_mm is None else _pos(datum.actual_mating_size_mm, 'datum.actual_mating_size_mm')
        if datum.boundary_modifier == 'MMB':
            d_bound = (d_mmc - d_gt) if datum.feature_kind == 'internal' else (d_mmc + d_gt)
            d_shift = abs(d_act - d_bound)
        elif datum.boundary_modifier == 'LMB':
            d_bound = (d_lmc + d_gt) if datum.feature_kind == 'internal' else (d_lmc - d_gt)
            d_shift = abs(d_act - d_bound)
        else:
            d_bound = d_act
            d_shift = 0.0

    # Functional GO gage pin (for internal hole) or ring (for external pin) equals VC at MMC
    gage_sz = vc
    passes_pos = True
    if measured_position_error_mm is not None:
        err = _pos(measured_position_error_mm, 'measured_position_error_mm', allow_zero=True)
        passes_pos = err <= (tot_pos + d_shift + 1e-9)

    passes_fr: bool | None = None
    if frtzf_tot is not None and measured_frtzf_error_mm is not None:
        fr_err = _pos(measured_frtzf_error_mm, 'measured_frtzf_error_mm', allow_zero=True)
        passes_fr = fr_err <= (frtzf_tot + 1e-9)

    return DatumShiftMMCResult(
        feature_kind=feature.feature_kind, material_condition=feature.material_condition,
        mmc_size_mm=mmc, lmc_size_mm=lmc, virtual_condition_mm=vc, resultant_condition_mm=rc,
        actual_size_mm=actual, bonus_tolerance_mm=bonus, total_position_tol_mm=tot_pos,
        frtzf_total_tol_mm=frtzf_tot, datum_boundary_mm=d_bound, datum_shift_mm=d_shift,
        total_pattern_shift_budget_mm=tot_pos + d_shift, functional_gage_size_mm=gage_sz,
        measured_position_error_mm=measured_position_error_mm,
        passes_position=passes_pos, passes_frtzf=passes_fr,
    )


__all__ = [
    'DatumFeatureSpec', 'DatumShiftMMCResult', 'FeatureOfSizeSpec',
    'analyze_datum_shift_mmc',
]
