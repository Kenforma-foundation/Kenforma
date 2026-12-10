"""FEM v11: High-Temperature Creep & Stress Relaxation (Larson-Miller & Norton).

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Provides:

1. :data:`CREEP_ALLOY_PRESETS` — calibrated creep presets for ``Inconel_718``,
   ``Ti_6Al_4V``, ``SS_316H``, and ``CrMo_P91``.
2. :func:`analyze_norton_creep` — Arrhenius Norton-Bailey secondary creep strain
   rate ``eps_dot = A * sigma^n * exp(-Q / (R*T))`` and time to critical strain.
3. :func:`compute_lmp_value` & :func:`predict_larson_miller_rupture` —
   Larson-Miller Parameter ``LMP = T_K * (C + log10(t_r))`` rupture-life model.
4. :func:`analyze_robinson_creep_duty` — Robinson linear creep-damage summation
   across multi-stage temperature/stress duty cycles.
5. :func:`analyze_stress_relaxation` — exact closed-form constant-strain Norton
   stress relaxation ``sigma(t)`` for high-temperature bolts and flanges.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

__all__ = [
    'CREEP_ALLOY_PRESETS',
    'CreepAlloySpec',
    'CreepDutyStage',
    'LarsonMillerResult',
    'NortonCreepResult',
    'RobinsonDutyResult',
    'StressRelaxationResult',
    'analyze_norton_creep',
    'analyze_robinson_creep_duty',
    'analyze_stress_relaxation',
    'compute_lmp_value',
    'predict_larson_miller_rupture',
]

_R_KJ_MOL_K = 8.314462618e-3


@dataclass(frozen=True)
class CreepAlloySpec:
    """High-temperature alloy creep & Larson-Miller master-curve parameters."""

    name: str
    norton_a_per_hr_mpa_n: float
    norton_n: float
    activation_energy_kj_mol: float
    lmp_c: float
    lmp_a0: float
    lmp_a1: float
    elastic_modulus_gpa: float
    max_service_temp_c: float


CREEP_ALLOY_PRESETS: dict[str, CreepAlloySpec] = {
    'inconel_718': CreepAlloySpec(
        name='Inconel_718',
        norton_a_per_hr_mpa_n=2.5e-4,
        norton_n=6.5,
        activation_energy_kj_mol=380.0,
        lmp_c=20.0,
        lmp_a0=33500.0,
        lmp_a1=4400.0,
        elastic_modulus_gpa=170.0,
        max_service_temp_c=700.0,
    ),
    'ti_6al_4v': CreepAlloySpec(
        name='Ti_6Al_4V',
        norton_a_per_hr_mpa_n=4.0e-3,
        norton_n=4.8,
        activation_energy_kj_mol=280.0,
        lmp_c=20.0,
        lmp_a0=27000.0,
        lmp_a1=4200.0,
        elastic_modulus_gpa=95.0,
        max_service_temp_c=500.0,
    ),
    'ss_316h': CreepAlloySpec(
        name='SS_316H',
        norton_a_per_hr_mpa_n=6.0e-3,
        norton_n=5.5,
        activation_energy_kj_mol=310.0,
        lmp_c=18.0,
        lmp_a0=29000.0,
        lmp_a1=4600.0,
        elastic_modulus_gpa=155.0,
        max_service_temp_c=750.0,
    ),
    'crmo_p91': CreepAlloySpec(
        name='CrMo_P91',
        norton_a_per_hr_mpa_n=1.2e-3,
        norton_n=6.0,
        activation_energy_kj_mol=340.0,
        lmp_c=20.0,
        lmp_a0=30500.0,
        lmp_a1=4300.0,
        elastic_modulus_gpa=165.0,
        max_service_temp_c=650.0,
    ),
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


def _resolve_alloy(alloy: str | CreepAlloySpec) -> CreepAlloySpec:
    if isinstance(alloy, CreepAlloySpec):
        if alloy.norton_a_per_hr_mpa_n <= 0.0 or alloy.norton_n < 1.0 or alloy.elastic_modulus_gpa <= 0.0:
            raise ValueError(f'Invalid CreepAlloySpec: {alloy!r}.')
        return alloy
    key = str(alloy).strip().lower().replace('-', '_')
    if key not in CREEP_ALLOY_PRESETS:
        raise ValueError(f'Unknown alloy preset {alloy!r}; valid presets: {sorted(CREEP_ALLOY_PRESETS)}.')
    return CREEP_ALLOY_PRESETS[key]


def _temp_k(temp_c: float) -> float:
    tc = _req_float(temp_c, 'temp_c', min_val=-273.15, strict_min=True)
    return tc + 273.15


@dataclass(frozen=True)
class NortonCreepResult:
    """Arrhenius Norton-Bailey secondary creep rate & strain-limit time."""

    alloy: str
    stress_mpa: float
    temp_c: float
    temp_k: float
    creep_strain_rate_per_hr: float
    critical_strain: float
    time_to_critical_strain_hr: float
    strain_at_duration: float | None
    exceeds_service_temp: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_norton_creep(
    stress_mpa: float,
    temp_c: float,
    alloy: str | CreepAlloySpec = 'Inconel_718',
    critical_strain: float = 0.01,
    duration_hours: float | None = None,
) -> NortonCreepResult:
    """Compute Norton-Bailey secondary creep strain rate and time to ``critical_strain``."""
    al = _resolve_alloy(alloy)
    sig = _req_float(stress_mpa, 'stress_mpa', min_val=0.0, strict_min=True)
    tk = _temp_k(temp_c)
    eps_crit = _req_float(critical_strain, 'critical_strain', min_val=0.0, strict_min=True)

    arrhenius = math.exp(-al.activation_energy_kj_mol / (_R_KJ_MOL_K * tk))
    eps_dot = al.norton_a_per_hr_mpa_n * (sig ** al.norton_n) * arrhenius
    t_crit = eps_crit / eps_dot if eps_dot > 0.0 else float('inf')

    strain_dur: float | None = None
    if duration_hours is not None:
        dur = _req_float(duration_hours, 'duration_hours', min_val=0.0)
        strain_dur = eps_dot * dur

    return NortonCreepResult(
        alloy=al.name, stress_mpa=sig, temp_c=float(temp_c), temp_k=tk,
        creep_strain_rate_per_hr=eps_dot, critical_strain=eps_crit,
        time_to_critical_strain_hr=t_crit, strain_at_duration=strain_dur,
        exceeds_service_temp=float(temp_c) > al.max_service_temp_c,
    )


def compute_lmp_value(temp_c: float, rupture_hours: float, c_const: float = 20.0) -> float:
    """Compute Larson-Miller Parameter ``LMP = T_K * (C + log10(t_r))``."""
    tk = _temp_k(temp_c)
    tr = _req_float(rupture_hours, 'rupture_hours', min_val=0.0, strict_min=True)
    c_val = _req_float(c_const, 'c_const', min_val=0.0, strict_min=True)
    return tk * (c_val + math.log10(tr))


@dataclass(frozen=True)
class LarsonMillerResult:
    """Larson-Miller creep-rupture life prediction."""

    alloy: str
    stress_mpa: float
    temp_c: float
    temp_k: float
    lmp_value: float
    lmp_c: float
    rupture_life_hours: float
    exceeds_service_temp: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def predict_larson_miller_rupture(
    stress_mpa: float,
    temp_c: float,
    alloy: str | CreepAlloySpec = 'Inconel_718',
) -> LarsonMillerResult:
    """Predict creep-rupture life ``t_r`` (hours) via the alloy Larson-Miller master curve."""
    al = _resolve_alloy(alloy)
    sig = _req_float(stress_mpa, 'stress_mpa', min_val=0.0, strict_min=True)
    tk = _temp_k(temp_c)
    lmp = al.lmp_a0 - al.lmp_a1 * math.log10(sig)
    log10_tr = (lmp / tk) - al.lmp_c
    tr = 10.0 ** max(-30.0, min(30.0, log10_tr))
    return LarsonMillerResult(
        alloy=al.name, stress_mpa=sig, temp_c=float(temp_c), temp_k=tk,
        lmp_value=lmp, lmp_c=al.lmp_c, rupture_life_hours=tr,
        exceeds_service_temp=float(temp_c) > al.max_service_temp_c,
    )


@dataclass(frozen=True)
class CreepDutyStage:
    """Single isothermal/isostress stage in a Robinson creep duty cycle."""

    stress_mpa: float
    temp_c: float
    duration_hours: float


@dataclass(frozen=True)
class RobinsonDutyResult:
    """Robinson linear creep-damage summation across multi-stage duty cycles."""

    alloy: str
    n_stages: int
    stage_rupture_hours: tuple[float, ...]
    stage_damages: tuple[float, ...]
    cumulative_damage: float
    remaining_life_factor: float
    passes_robinson: bool

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['stage_rupture_hours'] = [round(v, 4) for v in self.stage_rupture_hours]
        payload['stage_damages'] = [round(v, 6) for v in self.stage_damages]
        return payload


def analyze_robinson_creep_duty(
    stages: Sequence[CreepDutyStage],
    alloy: str | CreepAlloySpec = 'Inconel_718',
    allowable_damage: float = 1.0,
) -> RobinsonDutyResult:
    """Compute Robinson linear creep damage ``D = sum(t_i / t_r,i)``."""
    al = _resolve_alloy(alloy)
    d_allow = _req_float(allowable_damage, 'allowable_damage', min_val=0.0, strict_min=True)
    if not stages:
        raise ValueError('stages must contain at least one CreepDutyStage.')

    rupture_hrs: list[float] = []
    damages: list[float] = []
    for st in stages:
        dur = _req_float(st.duration_hours, 'stage.duration_hours', min_val=0.0)
        lm = predict_larson_miller_rupture(st.stress_mpa, st.temp_c, al)
        rupture_hrs.append(lm.rupture_life_hours)
        damages.append(dur / lm.rupture_life_hours)

    d_tot = float(sum(damages))
    rem_factor = (d_allow / d_tot) if d_tot > 0.0 else float('inf')
    return RobinsonDutyResult(
        alloy=al.name, n_stages=len(stages),
        stage_rupture_hours=tuple(rupture_hrs), stage_damages=tuple(damages),
        cumulative_damage=d_tot, remaining_life_factor=rem_factor,
        passes_robinson=d_tot <= d_allow,
    )


@dataclass(frozen=True)
class StressRelaxationResult:
    """Closed-form constant-strain Norton bolt/flange stress relaxation result."""

    alloy: str
    initial_stress_mpa: float
    final_stress_mpa: float
    temp_c: float
    duration_hours: float
    remaining_preload_ratio: float
    preload_loss_pct: float
    min_required_stress_mpa: float | None
    passes_preload: bool | None
    time_grid_hours: tuple[float, ...]
    stress_curve_mpa: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['time_grid_hours'] = [round(v, 4) for v in self.time_grid_hours]
        payload['stress_curve_mpa'] = [round(v, 4) for v in self.stress_curve_mpa]
        return payload


def analyze_stress_relaxation(
    initial_stress_mpa: float,
    temp_c: float,
    duration_hours: float,
    alloy: str | CreepAlloySpec = 'Inconel_718',
    min_required_stress_mpa: float | None = None,
    n_points: int = 21,
) -> StressRelaxationResult:
    """Solve closed-form constant-strain Norton stress relaxation ``sigma(t)``."""
    al = _resolve_alloy(alloy)
    sig0 = _req_float(initial_stress_mpa, 'initial_stress_mpa', min_val=0.0, strict_min=True)
    tk = _temp_k(temp_c)
    dur = _req_float(duration_hours, 'duration_hours', min_val=0.0)
    if isinstance(n_points, bool) or not isinstance(n_points, int) or n_points < 2:
        raise ValueError(f'n_points must be an integer >= 2, got {n_points!r}.')

    e_mpa = al.elastic_modulus_gpa * 1000.0
    b_rate = al.norton_a_per_hr_mpa_n * math.exp(-al.activation_energy_kj_mol / (_R_KJ_MOL_K * tk))
    t_grid = np.linspace(0.0, dur, n_points)

    if abs(al.norton_n - 1.0) <= 1e-12:
        curve = sig0 * np.exp(-e_mpa * b_rate * t_grid)
    else:
        nm1 = al.norton_n - 1.0
        factor = 1.0 + nm1 * e_mpa * b_rate * (sig0 ** nm1) * t_grid
        curve = sig0 * (factor ** (-1.0 / nm1))

    sig_f = float(curve[-1])
    ratio = sig_f / sig0
    min_req: float | None = None
    passes: bool | None = None
    if min_required_stress_mpa is not None:
        min_req = _req_float(min_required_stress_mpa, 'min_required_stress_mpa', min_val=0.0)
        passes = sig_f >= min_req

    return StressRelaxationResult(
        alloy=al.name, initial_stress_mpa=sig0, final_stress_mpa=sig_f,
        temp_c=float(temp_c), duration_hours=dur,
        remaining_preload_ratio=ratio, preload_loss_pct=100.0 * (1.0 - ratio),
        min_required_stress_mpa=min_req, passes_preload=passes,
        time_grid_hours=tuple(float(v) for v in t_grid),
        stress_curve_mpa=tuple(float(v) for v in curve),
    )
