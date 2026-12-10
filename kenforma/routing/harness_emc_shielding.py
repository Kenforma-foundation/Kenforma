"""3D cable harness EMC shielding, twist, separation, and backshell clearance analyzer.

Evaluates pairwise 3D harness routing separation, differential crosstalk with
shield attenuation and twisted-pair CMRR, strain-relief minimum bend radius,
and connector backshell clearance envelopes.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from enum import Enum
from typing import Sequence

Vec3 = tuple[float, float, float]


class SignalClass(str, Enum):
    """EMC harness wire signal classifications."""

    POWER_HV = "power_hv"
    MOTOR_PWM = "motor_pwm"
    DIGITAL_HS = "digital_hs"
    ANALOG_SENSITIVE = "analog_sensitive"
    RF_COAX = "rf_coax"


class ShieldType(str, Enum):
    """Cable shield constructions with nominal transfer attenuation."""

    UNSHIELDED = "unshielded"
    FOIL = "foil"
    BRAID_85 = "braid_85"
    BRAID_95 = "braid_95"
    DOUBLE_FOIL_BRAID = "double_foil_braid"


_SHIELD_ATTEN_DB: dict[ShieldType, float] = {
    ShieldType.UNSHIELDED: 0.0,
    ShieldType.FOIL: 28.0,
    ShieldType.BRAID_85: 35.0,
    ShieldType.BRAID_95: 45.0,
    ShieldType.DOUBLE_FOIL_BRAID: 65.0,
}

_AGGRESSOR_CLASSES = {SignalClass.POWER_HV, SignalClass.MOTOR_PWM, SignalClass.DIGITAL_HS}
_VICTIM_CLASSES = {SignalClass.ANALOG_SENSITIVE, SignalClass.RF_COAX}


@dataclass(frozen=True)
class HarnessWireRoute:
    """3D polyline route and electrical properties for a harness wire/bundle."""

    wire_id: str
    signal_class: SignalClass
    points_mm: tuple[Vec3, ...]
    outer_diam_mm: float = 4.0
    shield_type: ShieldType = ShieldType.UNSHIELDED
    twist_turns_per_m: float = 0.0
    voltage_v: float = 28.0
    current_a: float = 1.0
    freq_mhz: float = 1.0

    def __post_init__(self) -> None:
        if not self.wire_id:
            raise ValueError("wire_id must be non-empty.")
        if len(self.points_mm) < 2:
            raise ValueError("points_mm must contain at least 2 waypoints.")
        if self.outer_diam_mm <= 0.0:
            raise ValueError("outer_diam_mm must be strictly positive.")
        if self.twist_turns_per_m < 0.0 or self.freq_mhz < 0.0:
            raise ValueError("twist_turns_per_m and freq_mhz must be non-negative.")


@dataclass(frozen=True)
class BackshellSpec:
    """Connector backshell and strain-relief envelope specification."""

    connector_id: str
    wire_id: str
    position_mm: Vec3
    exit_axis: Vec3
    backshell_od_mm: float = 18.0
    min_straight_relief_mm: float = 15.0
    min_bend_radius_factor: float = 5.0
    keepout_radius_mm: float = 12.0


@dataclass(frozen=True)
class CrosstalkPairMetric:
    """Computed separation and differential crosstalk between two harness routes."""

    aggressor_id: str
    victim_id: str
    min_separation_mm: float
    parallel_run_mm: float
    crosstalk_db: float
    required_separation_mm: float
    passed: bool


@dataclass(frozen=True)
class EMCViolation:
    """Single EMC or mechanical harness routing violation."""

    code: str
    subject_id: str
    severity: str
    message: str


@dataclass(frozen=True)
class HarnessEMCReport:
    """Aggregated 3D harness EMC shielding and clearance verification report."""

    wire_count: int
    backshell_count: int
    crosstalk_pairs: tuple[CrosstalkPairMetric, ...]
    violations: tuple[EMCViolation, ...]
    worst_crosstalk_db: float
    emc_passed: bool
    sha256: str


def _v_sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _v_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _v_norm(a: Vec3) -> float:
    return math.sqrt(_v_dot(a, a))


def _point_to_segment_dist(p: Vec3, a: Vec3, b: Vec3) -> float:
    ab = _v_sub(b, a)
    len2 = _v_dot(ab, ab)
    if len2 <= 1e-12:
        return _v_norm(_v_sub(p, a))
    t = max(0.0, min(1.0, _v_dot(_v_sub(p, a), ab) / len2))
    proj = (a[0] + t * ab[0], a[1] + t * ab[1], a[2] + t * ab[2])
    return _v_norm(_v_sub(p, proj))


def _sample_polyline(points: Sequence[Vec3], step_mm: float = 5.0) -> list[tuple[Vec3, Vec3, float]]:
    """Sample polyline into (midpoint, unit_tangent, seg_len) tuples."""
    samples: list[tuple[Vec3, Vec3, float]] = []
    for i in range(len(points) - 1):
        a, b = points[i], points[i + 1]
        ab = _v_sub(b, a)
        seg_len = _v_norm(ab)
        if seg_len <= 1e-9:
            continue
        tan = (ab[0] / seg_len, ab[1] / seg_len, ab[2] / seg_len)
        n_sub = max(1, int(math.ceil(seg_len / step_mm)))
        ds = seg_len / n_sub
        for k in range(n_sub):
            t = (k + 0.5) / n_sub
            mid = (a[0] + t * ab[0], a[1] + t * ab[1], a[2] + t * ab[2])
            samples.append((mid, tan, ds))
    return samples


def _polyline_separation_and_parallel_run(
    route_a: HarnessWireRoute,
    route_b: HarnessWireRoute,
    parallel_threshold_mm: float = 60.0,
) -> tuple[float, float]:
    """Compute minimum 3D clearance (mm) and approximate parallel run length (mm)."""
    samples_a = _sample_polyline(route_a.points_mm, step_mm=5.0)
    pts_b = route_b.points_mm
    min_dist = float("inf")
    parallel_mm = 0.0
    for mid, tan_a, ds in samples_a:
        local_min = float("inf")
        best_cos = 0.0
        for j in range(len(pts_b) - 1):
            p0, p1 = pts_b[j], pts_b[j + 1]
            d = _point_to_segment_dist(mid, p0, p1)
            if d < local_min:
                local_min = d
                seg = _v_sub(p1, p0)
                sn = _v_norm(seg)
                if sn > 1e-9:
                    best_cos = abs(_v_dot(tan_a, (seg[0] / sn, seg[1] / sn, seg[2] / sn)))
        if local_min < min_dist:
            min_dist = local_min
        if local_min <= parallel_threshold_mm and best_cos >= 0.7:
            parallel_mm += ds
    surface_gap = max(0.0, min_dist - 0.5 * (route_a.outer_diam_mm + route_b.outer_diam_mm))
    return surface_gap, parallel_mm


def _estimate_crosstalk_db(
    agg: HarnessWireRoute,
    vic: HarnessWireRoute,
    sep_mm: float,
    parallel_mm: float,
) -> float:
    """Estimate differential crosstalk (dB, more negative is quieter)."""
    eff_sep = max(1.0, sep_mm)
    eff_run = max(1.0, parallel_mm)
    freq_factor = max(0.1, agg.freq_mhz)
    # Inductive/capacitive baseline coupling grows with length & freq, falls with separation^2
    base_coupling_db = 20.0 * math.log10(
        (eff_run * math.sqrt(freq_factor) * max(0.5, agg.current_a)) / (eff_sep * eff_sep * 25.0)
    )
    shield_db = _SHIELD_ATTEN_DB[agg.shield_type] + _SHIELD_ATTEN_DB[vic.shield_type]
    twist_db = 20.0 * math.log10(1.0 + (agg.twist_turns_per_m + vic.twist_turns_per_m) / 15.0)
    return float(min(0.0, base_coupling_db - shield_db - twist_db))


def _required_separation_mm(agg: HarnessWireRoute, vic: HarnessWireRoute) -> float:
    base = 50.0 if agg.signal_class in (SignalClass.POWER_HV, SignalClass.MOTOR_PWM) else 25.0
    if vic.shield_type in (ShieldType.BRAID_95, ShieldType.DOUBLE_FOIL_BRAID):
        base *= 0.35
    elif vic.shield_type in (ShieldType.FOIL, ShieldType.BRAID_85):
        base *= 0.6
    if agg.shield_type != ShieldType.UNSHIELDED:
        base *= 0.65
    return max(5.0, base)


def _check_min_bend_radius(route: HarnessWireRoute) -> float | None:
    """Return smallest local bend radius (mm) across interior waypoints, or None."""
    pts = route.points_mm
    if len(pts) < 3:
        return None
    min_r = float("inf")
    for i in range(1, len(pts) - 1):
        u = _v_sub(pts[i], pts[i - 1])
        v = _v_sub(pts[i + 1], pts[i])
        lu, lv = _v_norm(u), _v_norm(v)
        if lu <= 1e-6 or lv <= 1e-6:
            continue
        cos_th = max(-1.0, min(1.0, _v_dot(u, v) / (lu * lv)))
        theta = math.acos(cos_th)
        if theta > 1e-4:
            # Circumscribed bend radius across chord
            r = min(lu, lv) / (2.0 * math.tan(0.5 * theta))
            min_r = min(min_r, r)
    return None if min_r == float("inf") else min_r


def analyze_harness_emc(
    routes: Sequence[HarnessWireRoute],
    backshells: Sequence[BackshellSpec] = (),
    crosstalk_limit_db: float = -40.0,
) -> HarnessEMCReport:
    """Run full 3D harness EMC shielding, crosstalk, strain-relief & backshell checks."""
    route_map = {r.wire_id: r for r in routes}
    pairs: list[CrosstalkPairMetric] = []
    violations: list[EMCViolation] = []

    for i in range(len(routes)):
        for j in range(i + 1, len(routes)):
            a, b = routes[i], routes[j]
            if a.signal_class in _AGGRESSOR_CLASSES and b.signal_class in _VICTIM_CLASSES:
                agg, vic = a, b
            elif b.signal_class in _AGGRESSOR_CLASSES and a.signal_class in _VICTIM_CLASSES:
                agg, vic = b, a
            else:
                continue
            sep_mm, par_mm = _polyline_separation_and_parallel_run(agg, vic)
            xtalk_db = _estimate_crosstalk_db(agg, vic, sep_mm, par_mm)
            req_sep = _required_separation_mm(agg, vic)
            passed = (sep_mm >= req_sep) and (xtalk_db <= crosstalk_limit_db)
            pairs.append(
                CrosstalkPairMetric(
                    aggressor_id=agg.wire_id,
                    victim_id=vic.wire_id,
                    min_separation_mm=sep_mm,
                    parallel_run_mm=par_mm,
                    crosstalk_db=xtalk_db,
                    required_separation_mm=req_sep,
                    passed=passed,
                )
            )
            if sep_mm < req_sep:
                violations.append(
                    EMCViolation(
                        code="EMC_SEPARATION_VIOLATION",
                        subject_id=f"{agg.wire_id}:{vic.wire_id}",
                        severity="error",
                        message=f"Separation {sep_mm:.1f} mm < required {req_sep:.1f} mm",
                    )
                )
            if xtalk_db > crosstalk_limit_db:
                violations.append(
                    EMCViolation(
                        code="EMC_CROSSTALK_EXCEEDED",
                        subject_id=f"{agg.wire_id}:{vic.wire_id}",
                        severity="error",
                        message=f"Crosstalk {xtalk_db:.1f} dB > limit {crosstalk_limit_db:.1f} dB",
                    )
                )

    # Check wire bend radius & backshell strain relief / clearance
    for route in routes:
        min_r = _check_min_bend_radius(route)
        req_r = 5.0 * route.outer_diam_mm
        if min_r is not None and min_r < req_r:
            violations.append(
                EMCViolation(
                    code="BEND_RADIUS_VIOLATION",
                    subject_id=route.wire_id,
                    severity="error",
                    message=f"Min bend radius {min_r:.1f} mm < 5*OD ({req_r:.1f} mm)",
                )
            )

    for bs in backshells:
        rt = route_map.get(bs.wire_id)
        if rt is not None:
            first_seg = _v_sub(rt.points_mm[1], rt.points_mm[0])
            seg_len = _v_norm(first_seg)
            if seg_len < bs.min_straight_relief_mm:
                violations.append(
                    EMCViolation(
                        code="STRAIN_RELIEF_TOO_SHORT",
                        subject_id=bs.connector_id,
                        severity="error",
                        message=f"Exit straight length {seg_len:.1f} mm < {bs.min_straight_relief_mm:.1f} mm",
                    )
                )

    for i in range(len(backshells)):
        for j in range(i + 1, len(backshells)):
            ba, bb = backshells[i], backshells[j]
            dist = _v_norm(_v_sub(ba.position_mm, bb.position_mm))
            req = ba.keepout_radius_mm + bb.keepout_radius_mm
            if dist < req:
                violations.append(
                    EMCViolation(
                        code="BACKSHELL_CLEARANCE_COLLISION",
                        subject_id=f"{ba.connector_id}:{bb.connector_id}",
                        severity="error",
                        message=f"Backshell spacing {dist:.1f} mm < keepout {req:.1f} mm",
                    )
                )

    worst_xtalk = max((p.crosstalk_db for p in pairs), default=-120.0)
    emc_passed = not any(v.severity == "error" for v in violations)
    payload = {
        "wires": [r.wire_id for r in routes],
        "pairs": [
            {
                "a": p.aggressor_id,
                "v": p.victim_id,
                "sep": round(p.min_separation_mm, 3),
                "xtalk": round(p.crosstalk_db, 3),
            }
            for p in pairs
        ],
        "violations": [v.__dict__ for v in violations],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return HarnessEMCReport(
        wire_count=len(routes),
        backshell_count=len(backshells),
        crosstalk_pairs=tuple(pairs),
        violations=tuple(violations),
        worst_crosstalk_db=worst_xtalk,
        emc_passed=emc_passed,
        sha256=digest,
    )
