"""PLM v8: Reliability MTBF, Weibull Life & Series/Parallel Redundancy (MIL-HDBK-217).

Pure Python + NumPy analytical reliability module (zero OCC / PyQt6 / OpenGL):
- 2-parameter Weibull survival R(t), unreliability F(t), hazard rate h(t),
  B10 / B50 / arbitrary B-life percentiles, and MTTF = eta * Gamma(1 + 1/beta).
- Arrhenius thermal acceleration factor AF = exp((Ea / k_B) * (1/T_use - 1/T_test))
  for accelerated life testing and FIT scaling.
- MIL-HDBK-217 parts-count FIT / MTBF rollup and exact series, parallel, and
  k-out-of-n mission reliability (supporting both identical and heterogeneous units
  via exact Poisson-binomial dynamic programming).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

BOLTZMANN_EV_PER_K: float = 8.617333262e-5
CELSIUS_TO_KELVIN: float = 273.15
HOURS_PER_FIT_BASIS: float = 1.0e9

MIL_HDBK_217_ENV_FACTORS: dict[str, float] = {
    "GB": 1.0,   # Ground, Benign
    "GF": 2.0,   # Ground, Fixed
    "GM": 4.0,   # Ground, Mobile
    "NS": 4.0,   # Naval, Sheltered
    "NU": 6.0,   # Naval, Unsheltered
    "AIC": 4.0,  # Airborne, Inhabited Cargo
    "AIF": 6.0,  # Airborne, Inhabited Fighter
    "SF": 0.5,   # Space, Flight
}


def _require_positive(value: float, name: str) -> float:
    val = float(value)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(f"{name} must be finite and > 0, got {value!r}")
    return val


def _require_non_negative(value: float, name: str) -> float:
    val = float(value)
    if not math.isfinite(val) or val < 0.0:
        raise ValueError(f"{name} must be finite and >= 0, got {value!r}")
    return val


def weibull_b_life(beta: float, eta_hours: float, b_pct: float) -> float:
    """Return the B<pct> life in hours for a 2-parameter Weibull distribution."""
    b = _require_positive(beta, "beta")
    eta = _require_positive(eta_hours, "eta_hours")
    pct = float(b_pct)
    if not math.isfinite(pct) or not (0.0 < pct < 100.0):
        raise ValueError(f"b_pct must be strictly between 0 and 100, got {b_pct!r}")
    return eta * ((-math.log(1.0 - pct / 100.0)) ** (1.0 / b))


@dataclass(frozen=True)
class WeibullResult:
    """Result of a 2-parameter Weibull reliability analysis."""

    beta: float
    eta_hours: float
    mission_hours: float
    reliability: float
    unreliability: float
    hazard_rate_per_hour: float
    b10_hours: float
    b50_hours: float
    mttf_hours: float
    percentiles_hours: dict[str, float]
    failure_regime: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_weibull_life(
    beta: float,
    eta_hours: float,
    mission_hours: float,
    *,
    b_percentiles: Sequence[float] = (10.0, 50.0),
) -> WeibullResult:
    """Evaluate 2-parameter Weibull survival, hazard rate, B-lives, and MTTF."""
    b = _require_positive(beta, "beta")
    eta = _require_positive(eta_hours, "eta_hours")
    t = _require_non_negative(mission_hours, "mission_hours")

    if t == 0.0:
        reliability = 1.0
        if abs(b - 1.0) <= 1e-12:
            hazard = 1.0 / eta
        elif b > 1.0:
            hazard = 0.0
        else:
            hazard = math.inf
    else:
        ratio = t / eta
        reliability = math.exp(-(ratio ** b))
        hazard = (b / eta) * (ratio ** (b - 1.0))

    pct_map: dict[str, float] = {}
    for pct in b_percentiles:
        key = f"B{int(pct)}" if float(pct).is_integer() else f"B{pct:g}"
        pct_map[key] = weibull_b_life(b, eta, float(pct))

    if abs(b - 1.0) <= 1e-6:
        regime = "constant_random"
    elif b < 1.0:
        regime = "infant_mortality"
    else:
        regime = "wear_out"

    return WeibullResult(
        beta=b,
        eta_hours=eta,
        mission_hours=t,
        reliability=reliability,
        unreliability=1.0 - reliability,
        hazard_rate_per_hour=hazard,
        b10_hours=weibull_b_life(b, eta, 10.0),
        b50_hours=weibull_b_life(b, eta, 50.0),
        mttf_hours=eta * math.gamma(1.0 + 1.0 / b),
        percentiles_hours=pct_map,
        failure_regime=regime,
    )


def weibull_curve(
    beta: float,
    eta_hours: float,
    t_max_hours: float,
    *,
    n_points: int = 25,
) -> dict[str, list[float]]:
    """Sample Weibull reliability and unreliability curves over [0, t_max_hours]."""
    b = _require_positive(beta, "beta")
    eta = _require_positive(eta_hours, "eta_hours")
    t_max = _require_positive(t_max_hours, "t_max_hours")
    if int(n_points) < 2:
        raise ValueError(f"n_points must be >= 2, got {n_points!r}")

    t_arr = np.linspace(0.0, t_max, int(n_points), dtype=np.float64)
    r_arr = np.exp(-np.power(t_arr / eta, b))
    return {
        "hours": t_arr.tolist(),
        "reliability": r_arr.tolist(),
        "unreliability": (1.0 - r_arr).tolist(),
    }


@dataclass(frozen=True)
class ArrheniusResult:
    """Arrhenius thermal acceleration factor and optional scaled life/FIT."""

    activation_energy_ev: float
    t_use_c: float
    t_test_c: float
    t_use_k: float
    t_test_k: float
    acceleration_factor: float
    test_hours: float | None = None
    equivalent_field_hours: float | None = None
    base_fit: float | None = None
    accelerated_fit: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_arrhenius_acceleration(
    activation_energy_ev: float,
    t_use_c: float,
    t_test_c: float,
    *,
    test_hours: float | None = None,
    base_fit: float | None = None,
) -> ArrheniusResult:
    """Compute Arrhenius thermal acceleration AF = exp((Ea/k_B)*(1/T_use - 1/T_test))."""
    ea = _require_positive(activation_energy_ev, "activation_energy_ev")
    tu_c = float(t_use_c)
    tt_c = float(t_test_c)
    tu_k = _require_positive(tu_c + CELSIUS_TO_KELVIN, "t_use_k")
    tt_k = _require_positive(tt_c + CELSIUS_TO_KELVIN, "t_test_k")
    af = math.exp((ea / BOLTZMANN_EV_PER_K) * ((1.0 / tu_k) - (1.0 / tt_k)))

    t_hrs = _require_non_negative(test_hours, "test_hours") if test_hours is not None else None
    b_fit = _require_non_negative(base_fit, "base_fit") if base_fit is not None else None
    return ArrheniusResult(
        activation_energy_ev=ea,
        t_use_c=tu_c,
        t_test_c=tt_c,
        t_use_k=tu_k,
        t_test_k=tt_k,
        acceleration_factor=af,
        test_hours=t_hrs,
        equivalent_field_hours=t_hrs * af if t_hrs is not None else None,
        base_fit=b_fit,
        accelerated_fit=b_fit * af if b_fit is not None else None,
    )


@dataclass(frozen=True)
class ComponentReliabilitySpec:
    """Component reliability specification (MIL-HDBK-217 FIT or 2-param Weibull)."""

    name: str
    qty: int = 1
    failure_rate_fit: float | None = None
    beta: float | None = None
    eta_hours: float | None = None
    environment_factor: float = 1.0
    quality_factor: float = 1.0
    temperature_factor: float = 1.0


@dataclass(frozen=True)
class ComponentReliabilityItem:
    """Evaluated per-component reliability and MIL-HDBK-217 FIT summary."""

    name: str
    qty: int
    model: str
    unit_reliability: float
    effective_fit: float
    total_fit: float
    unit_mtbf_hours: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SystemReliabilityResult:
    """System-level reliability rollup across series, parallel, or k-of-n topology."""

    topology: str
    mission_hours: float
    total_units: int
    k_required: int
    system_reliability: float
    system_unreliability: float
    series_fit_sum: float
    equivalent_system_fit: float
    system_mtbf_hours: float
    items: tuple[ComponentReliabilityItem, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["items"] = [item.to_dict() for item in self.items]
        return data

    def to_markdown(self) -> str:
        lines = [
            f"### Reliability Summary ({self.topology}, t = {self.mission_hours:.1f} h)",
            "",
            f"- **System Reliability R(t):** {self.system_reliability:.6f}",
            f"- **Unreliability F(t):** {self.system_unreliability:.6f}",
            f"- **k-of-n Requirement:** {self.k_required} of {self.total_units}",
            f"- **MIL-HDBK-217 Series FIT Sum:** {self.series_fit_sum:.3f} FIT",
            f"- **Equivalent System FIT:** {self.equivalent_system_fit:.3f} FIT",
            f"- **Equivalent System MTBF:** {self.system_mtbf_hours:.1f} h",
            "",
            "| Component | Qty | Model | Unit R(t) | Unit FIT | Total FIT |",
            "|---|---:|---|---:|---:|---:|",
        ]
        for item in self.items:
            lines.append(
                f"| {item.name} | {item.qty} | {item.model} | "
                f"{item.unit_reliability:.6f} | {item.effective_fit:.3f} | "
                f"{item.total_fit:.3f} |"
            )
        return "\n".join(lines)


def _evaluate_component(
    spec: ComponentReliabilitySpec,
    mission_hours: float,
) -> ComponentReliabilityItem:
    if not spec.name or not spec.name.strip():
        raise ValueError("Component name must be non-empty")
    if isinstance(spec.qty, bool) or not isinstance(spec.qty, int) or spec.qty < 1:
        raise ValueError(f"Component {spec.name!r}: qty must be an int >= 1, got {spec.qty!r}")

    pi_total = (
        _require_positive(spec.environment_factor, "environment_factor")
        * _require_positive(spec.quality_factor, "quality_factor")
        * _require_positive(spec.temperature_factor, "temperature_factor")
    )

    has_fit = spec.failure_rate_fit is not None
    has_weibull = spec.beta is not None or spec.eta_hours is not None
    if has_fit == has_weibull:
        raise ValueError(
            f"Component {spec.name!r}: specify either failure_rate_fit or (beta, eta_hours)"
        )

    if has_fit:
        eff_fit = _require_non_negative(spec.failure_rate_fit, "failure_rate_fit") * pi_total
        unit_r = math.exp(-(eff_fit / HOURS_PER_FIT_BASIS) * mission_hours)
        mtbf = math.inf if eff_fit == 0.0 else HOURS_PER_FIT_BASIS / eff_fit
        model = "mil_hdbk_217_fit"
    else:
        if spec.beta is None or spec.eta_hours is None:
            raise ValueError(f"Component {spec.name!r}: both beta and eta_hours are required")
        w = analyze_weibull_life(spec.beta, _require_positive(spec.eta_hours, "eta_hours") / pi_total, mission_hours)
        unit_r = w.reliability
        mtbf = w.mttf_hours
        if mission_hours > 0.0 and 0.0 < unit_r < 1.0:
            eff_fit = (-math.log(unit_r) / mission_hours) * HOURS_PER_FIT_BASIS
        else:
            eff_fit = 0.0 if unit_r == 1.0 else math.inf
        model = "weibull"

    return ComponentReliabilityItem(
        name=spec.name,
        qty=spec.qty,
        model=model,
        unit_reliability=unit_r,
        effective_fit=eff_fit,
        total_fit=eff_fit * spec.qty,
        unit_mtbf_hours=mtbf,
    )


def _k_of_n_reliability(unit_reliabilities: Sequence[float], k_required: int) -> float:
    """Exact Poisson-binomial P(at least k_required surviving units)."""
    dp = np.zeros(len(unit_reliabilities) + 1, dtype=np.float64)
    dp[0] = 1.0
    for idx, r in enumerate(unit_reliabilities, start=1):
        q = 1.0 - r
        dp[1 : idx + 1] = dp[1 : idx + 1] * q + dp[0:idx] * r
        dp[0] *= q
    return float(np.clip(np.sum(dp[k_required:]), 0.0, 1.0))


def evaluate_system_reliability(
    components: Sequence[ComponentReliabilitySpec],
    mission_hours: float,
    *,
    topology: str = "series",
    k_required: int | None = None,
) -> SystemReliabilityResult:
    """Evaluate system mission reliability and MIL-HDBK-217 FIT/MTBF rollup."""
    if not components:
        raise ValueError("components must be non-empty")
    t = _require_non_negative(mission_hours, "mission_hours")
    topo = topology.strip().lower()
    if topo not in ("series", "parallel", "k_of_n"):
        raise ValueError(f"topology must be 'series', 'parallel', or 'k_of_n', got {topology!r}")

    items = tuple(_evaluate_component(spec, t) for spec in components)
    unit_rels: list[float] = []
    for item in items:
        unit_rels.extend([item.unit_reliability] * item.qty)
    total_units = len(unit_rels)

    if topo == "series":
        k_req = total_units
        r_sys = float(math.prod(unit_rels))
    elif topo == "parallel":
        k_req = 1
        r_sys = 1.0 - float(math.prod(1.0 - r for r in unit_rels))
    else:
        if k_required is None or isinstance(k_required, bool) or not isinstance(k_required, int):
            raise ValueError("k_required must be an integer for topology='k_of_n'")
        if not (1 <= k_required <= total_units):
            raise ValueError(
                f"k_required must satisfy 1 <= k_required <= {total_units}, got {k_required}"
            )
        k_req = k_required
        r_sys = _k_of_n_reliability(unit_rels, k_req)

    series_fit_sum = float(sum(item.total_fit for item in items))
    all_fit = all(item.model == "mil_hdbk_217_fit" for item in items)

    if topo == "series" and all_fit:
        eq_fit = series_fit_sum
    elif t == 0.0:
        eq_fit = series_fit_sum if topo == "series" else 0.0
    elif r_sys >= 1.0:
        eq_fit = 0.0
    elif r_sys <= 0.0:
        eq_fit = math.inf
    else:
        eq_fit = (-math.log(r_sys) / t) * HOURS_PER_FIT_BASIS

    mtbf = math.inf if eq_fit == 0.0 else (0.0 if math.isinf(eq_fit) else HOURS_PER_FIT_BASIS / eq_fit)

    return SystemReliabilityResult(
        topology=topo,
        mission_hours=t,
        total_units=total_units,
        k_required=k_req,
        system_reliability=r_sys,
        system_unreliability=1.0 - r_sys,
        series_fit_sum=series_fit_sum,
        equivalent_system_fit=eq_fit,
        system_mtbf_hours=mtbf,
        items=items,
    )
