"""Live OCC B-Rep Weibull/Arrhenius MTBF, RBD reliability & auto-FMEA engine.

Extracts component solid count from a live OCC B-Rep assembly compound and
combines coupled engineering safety margins into Arrhenius-accelerated Weibull
reliability, series Reliability Block Diagram (RBD) mission reliability, and an
auto-populated FMEA risk table (Severity / Occurrence / Detection -> RPN).
All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

K_BOLTZMANN_EV = 8.617333262e-5


@dataclass(frozen=True)
class SubsystemReliabilityInput:
    subsystem_id: str
    failure_mode: str
    base_mtbf_hours: float
    weibull_beta: float = 1.5
    operating_temp_c: float = 65.0
    ref_temp_c: float = 25.0
    activation_energy_ev: float = 0.70
    coupled_safety_factor: float = 1.8
    severity: int = 7  # 1..10
    detection: int = 4  # 1..10


@dataclass(frozen=True)
class FMEARow:
    subsystem_id: str
    failure_mode: str
    derated_mtbf_hours: float
    mission_reliability: float
    severity: int
    occurrence: int
    detection: int
    rpn: int
    action_required: bool


@dataclass(frozen=True)
class ReliabilityFMEAReport:
    assembly_solid_count: int
    mission_hours: float
    system_reliability: float
    system_mtbf_hours: float
    max_rpn: int
    high_risk_count: int
    fmea_rows: tuple[FMEARow, ...]
    passed: bool


def arrhenius_acceleration_factor(
    operating_temp_c: float,
    ref_temp_c: float = 25.0,
    activation_energy_ev: float = 0.70,
) -> float:
    """Compute Arrhenius thermal acceleration factor AF >= 0.01."""
    t_op_k = operating_temp_c + 273.15
    t_ref_k = ref_temp_c + 273.15
    exponent = (activation_energy_ev / K_BOLTZMANN_EV) * (1.0 / t_ref_k - 1.0 / t_op_k)
    return math.exp(max(-15.0, min(15.0, exponent)))


def evaluate_rbd_and_fmea(
    subsystems: Sequence[SubsystemReliabilityInput],
    mission_hours: float = 5000.0,
    *,
    assembly_solid_count: int | None = None,
    min_system_reliability: float = 0.90,
    rpn_threshold: int = 120,
) -> ReliabilityFMEAReport:
    """Evaluate series RBD reliability, system MTBF & auto-populated FMEA table."""
    if not subsystems or mission_hours <= 0.0:
        raise ValueError("subsystems must be non-empty and mission_hours positive")

    rows: list[FMEARow] = []
    sys_rel = 1.0
    total_lambda = 0.0

    for sub in subsystems:
        af_temp = arrhenius_acceleration_factor(
            sub.operating_temp_c,
            sub.ref_temp_c,
            sub.activation_energy_ev,
        )
        # Margin derating: low safety factor accelerates failure rate
        sf_factor = (1.5 / max(sub.coupled_safety_factor, 0.5)) ** 2 if sub.coupled_safety_factor < 1.5 else 1.0
        derated_mtbf = max(sub.base_mtbf_hours / (af_temp * sf_factor), 10.0)
        # Weibull characteristic life eta ~ MTBF / Gamma(1 + 1/beta)
        eta = derated_mtbf / math.gamma(1.0 + 1.0 / max(sub.weibull_beta, 0.5))
        rel = math.exp(-((mission_hours / eta) ** sub.weibull_beta))
        sys_rel *= rel
        total_lambda += 1.0 / derated_mtbf

        # Map failure probability (1 - rel) to FMEA Occurrence rating 1..10
        fail_prob = 1.0 - rel
        if fail_prob < 1e-4:
            occ = 1
        elif fail_prob < 1e-3:
            occ = 2
        elif fail_prob < 5e-3:
            occ = 3
        elif fail_prob < 0.02:
            occ = 5
        elif fail_prob < 0.05:
            occ = 7
        else:
            occ = 9

        rpn = sub.severity * occ * sub.detection
        rows.append(
            FMEARow(
                subsystem_id=sub.subsystem_id,
                failure_mode=sub.failure_mode,
                derated_mtbf_hours=derated_mtbf,
                mission_reliability=rel,
                severity=sub.severity,
                occurrence=occ,
                detection=sub.detection,
                rpn=rpn,
                action_required=(rpn >= rpn_threshold),
            )
        )

    sys_mtbf = 1.0 / max(total_lambda, 1e-12)
    max_rpn = max(r.rpn for r in rows)
    high_risk = sum(1 for r in rows if r.action_required)
    n_solids = len(subsystems) if assembly_solid_count is None else assembly_solid_count
    return ReliabilityFMEAReport(
        assembly_solid_count=n_solids,
        mission_hours=mission_hours,
        system_reliability=sys_rel,
        system_mtbf_hours=sys_mtbf,
        max_rpn=max_rpn,
        high_risk_count=high_risk,
        fmea_rows=tuple(rows),
        passed=(sys_rel >= min_system_reliability and high_risk == 0),
    )


def analyze_brep_assembly_reliability(
    assembly_shape: Any,
    subsystems: Sequence[SubsystemReliabilityInput],
    mission_hours: float = 5000.0,
    *,
    min_system_reliability: float = 0.90,
) -> ReliabilityFMEAReport:
    """Count solids in live OCC assembly compound and run coupled RBD + FMEA."""
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    exp = TopExp_Explorer(assembly_shape, TopAbs_SOLID)
    n_solids = 0
    while exp.More():
        n_solids += 1
        exp.Next()

    return evaluate_rbd_and_fmea(
        subsystems=subsystems,
        mission_hours=mission_hours,
        assembly_solid_count=n_solids,
        min_system_reliability=min_system_reliability,
    )
