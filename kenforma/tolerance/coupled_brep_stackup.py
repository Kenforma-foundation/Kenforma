"""Live OCC B-Rep Tolerance Stack-Up: Named-Face Extraction -> Worst-Case, RSS & Monte-Carlo Cpk.

Extracts nominal planar-face distances directly from OCC ``TopoDS_Shape`` solids
along a measurement axis and evaluates:
  - Worst-Case (WC) tolerance stack-up bounds
  - Root-Sum-Square (RSS) 3-sigma statistical stack-up
  - Deterministic seeded Monte-Carlo simulation (`C_p`, `C_pk`, DPMO, yield %)
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Sequence

import numpy as np


@dataclass(frozen=True)
class StackupContributor:
    """Single tolerance contributor extracted from live B-Rep faces or mating parts."""

    name: str
    nominal_mm: float
    plus_tol_mm: float
    minus_tol_mm: float
    sign: int = 1
    cp_assumed: float = 1.33

    def __post_init__(self) -> None:
        if self.sign not in (-1, 1):
            raise ValueError('sign must be +1 or -1.')
        if self.plus_tol_mm < 0.0 or self.minus_tol_mm < 0.0:
            raise ValueError('Tolerance bands must be >= 0.')
        if self.cp_assumed <= 0.0:
            raise ValueError('cp_assumed must be > 0.')


@dataclass(frozen=True)
class CoupledStackupResult:
    """Worst-Case, RSS & Monte-Carlo Cpk stack-up analysis result."""

    stack_name: str
    nominal_gap_mm: float
    wc_min_mm: float
    wc_max_mm: float
    rss_mean_mm: float
    rss_3sigma_mm: float
    mc_mean_mm: float
    mc_std_mm: float
    cp: float
    cpk: float
    yield_pct: float
    dpmo: float
    spec_min_mm: float
    spec_max_mm: float
    passes_wc: bool
    passes_cpk: bool
    contributors: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def extract_planar_span_along_axis(
    shape: Any,
    axis: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> tuple[float, float, float]:
    """Extract min, max, and nominal span (mm) of planar faces normal to ``axis``."""
    ax_norm = math.hypot(axis[0], axis[1], axis[2])
    if ax_norm < 1e-9:
        raise ValueError('axis must be non-zero.')
    ux, uy, uz = axis[0] / ax_norm, axis[1] / ax_norm, axis[2] / ax_norm

    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    projections: list[float] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() == GeomAbs_Plane:
            pln = surf.Plane()
            d = pln.Axis().Direction()
            dot = abs(float(d.X()) * ux + float(d.Y()) * uy + float(d.Z()) * uz)
            if dot > 0.99:
                loc = pln.Location()
                proj = float(loc.X()) * ux + float(loc.Y()) * uy + float(loc.Z()) * uz
                projections.append(proj)
        exp.Next()

    if len(projections) < 2:
        raise ValueError('Fewer than 2 planar faces aligned with the requested axis.')
    pmin, pmax = min(projections), max(projections)
    return round(pmin, 6), round(pmax, 6), round(pmax - pmin, 6)


def run_brep_tolerance_stackup(
    stack_name: str,
    contributors: Sequence[StackupContributor],
    *,
    spec_min_mm: float,
    spec_max_mm: float,
    target_cpk: float = 1.33,
    mc_samples: int = 20_000,
    seed: int = 42,
) -> CoupledStackupResult:
    """Evaluate Worst-Case, RSS & deterministic Monte-Carlo Cpk for a tolerance loop."""
    if not contributors:
        raise ValueError('contributors must be non-empty.')
    if spec_max_mm <= spec_min_mm:
        raise ValueError('spec_max_mm must be > spec_min_mm.')
    if mc_samples < 100:
        raise ValueError('mc_samples must be >= 100.')

    nominal = 0.0
    wc_min = 0.0
    wc_max = 0.0
    rss_mean = 0.0
    rss_var = 0.0

    rng = np.random.default_rng(seed)
    mc_total = np.zeros(mc_samples, dtype=np.float64)

    for c in contributors:
        nominal += c.sign * c.nominal_mm
        mid = c.nominal_mm + 0.5 * (c.plus_tol_mm - c.minus_tol_mm)
        half = 0.5 * (c.plus_tol_mm + c.minus_tol_mm)
        sigma = half / (3.0 * c.cp_assumed)
        rss_mean += c.sign * mid
        rss_var += sigma * sigma

        if c.sign > 0:
            wc_min += c.nominal_mm - c.minus_tol_mm
            wc_max += c.nominal_mm + c.plus_tol_mm
        else:
            wc_min -= c.nominal_mm + c.plus_tol_mm
            wc_max -= c.nominal_mm - c.minus_tol_mm

        draws = rng.normal(loc=mid, scale=max(sigma, 1e-12), size=mc_samples)
        mc_total += c.sign * draws

    rss_std = math.sqrt(rss_var)
    mc_mean = float(np.mean(mc_total))
    mc_std = float(np.std(mc_total, ddof=1))
    spec_width = spec_max_mm - spec_min_mm
    cp = spec_width / (6.0 * max(mc_std, 1e-12))
    cpk = min(spec_max_mm - mc_mean, mc_mean - spec_min_mm) / (3.0 * max(mc_std, 1e-12))

    in_spec = int(np.sum((mc_total >= spec_min_mm) & (mc_total <= spec_max_mm)))
    yield_pct = 100.0 * in_spec / mc_samples
    dpmo = 1_000_000.0 * (mc_samples - in_spec) / mc_samples

    return CoupledStackupResult(
        stack_name=stack_name,
        nominal_gap_mm=round(nominal, 6),
        wc_min_mm=round(wc_min, 6),
        wc_max_mm=round(wc_max, 6),
        rss_mean_mm=round(rss_mean, 6),
        rss_3sigma_mm=round(3.0 * rss_std, 6),
        mc_mean_mm=round(mc_mean, 6),
        mc_std_mm=round(mc_std, 6),
        cp=round(cp, 4),
        cpk=round(cpk, 4),
        yield_pct=round(yield_pct, 4),
        dpmo=round(dpmo, 2),
        spec_min_mm=spec_min_mm,
        spec_max_mm=spec_max_mm,
        passes_wc=(wc_min >= spec_min_mm and wc_max <= spec_max_mm),
        passes_cpk=(cpk >= target_cpk),
        contributors=tuple(asdict(c) for c in contributors),
    )


def analyze_two_body_axial_clearance(
    housing_shape: Any,
    insert_shape: Any,
    *,
    axis: tuple[float, float, float] = (0.0, 0.0, 1.0),
    housing_tol_mm: float = 0.05,
    insert_tol_mm: float = 0.05,
    spec_min_mm: float = 0.20,
    spec_max_mm: float = 1.80,
) -> CoupledStackupResult:
    """Extract live axial spans of two OCC solids and run clearance stack-up."""
    _, _, h_span = extract_planar_span_along_axis(housing_shape, axis=axis)
    _, _, i_span = extract_planar_span_along_axis(insert_shape, axis=axis)
    contributors = (
        StackupContributor('HousingSpan', h_span, housing_tol_mm, housing_tol_mm, sign=1),
        StackupContributor('InsertSpan', i_span, insert_tol_mm, insert_tol_mm, sign=-1),
    )
    return run_brep_tolerance_stackup(
        'LiveBRepAxialClearance',
        contributors,
        spec_min_mm=spec_min_mm,
        spec_max_mm=spec_max_mm,
    )
