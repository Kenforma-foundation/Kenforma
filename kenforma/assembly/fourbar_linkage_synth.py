"""Planar 4-bar and slider-crank kinematic synthesis and coupler-curve analyzer.

Implements Grashof classification, Freudenstein 3-point function-generator
synthesis, loop-closure kinematics, transmission-angle audit, coupler-point
tracing, and slider-crank stroke/pressure-angle analysis.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from enum import Enum

import numpy as np

Vec2 = tuple[float, float]


class GrashofClass(str, Enum):
    """Grashof mobility classification for planar 4-bar linkages."""

    CRANK_ROCKER = "crank_rocker"
    DOUBLE_CRANK = "double_crank"
    DOUBLE_ROCKER_GRASHOF = "double_rocker_grashof"
    NON_GRASHOF_TRIPLE_ROCKER = "non_grashof_triple_rocker"
    CHANGE_POINT = "change_point"


@dataclass(frozen=True)
class FourBarSpec:
    """Link lengths (mm) and optional coupler-point offset for a 4-bar linkage."""

    a_crank_mm: float
    b_coupler_mm: float
    c_rocker_mm: float
    d_ground_mm: float
    coupler_pt_r_mm: float = 0.0
    coupler_pt_alpha_deg: float = 0.0

    def __post_init__(self) -> None:
        if min(self.a_crank_mm, self.b_coupler_mm, self.c_rocker_mm, self.d_ground_mm) <= 0.0:
            raise ValueError("All link lengths must be strictly positive.")


@dataclass(frozen=True)
class FourBarAnalysisResult:
    """Kinematic sweep results for a planar 4-bar linkage."""

    grashof_class: GrashofClass
    is_grashof: bool
    min_transmission_angle_deg: float
    max_transmission_angle_deg: float
    transmission_angle_ok: bool
    rocker_sweep_deg: float
    coupler_curve_xy_mm: tuple[Vec2, ...]
    valid_samples: int
    sha256: str


@dataclass(frozen=True)
class SliderCrankResult:
    """Kinematic summary for an offset or inline planar slider-crank mechanism."""

    stroke_mm: float
    max_pressure_angle_deg: float
    peak_velocity_ratio: float
    is_valid_crank_rotation: bool
    sha256: str


def classify_grashof(spec: FourBarSpec) -> tuple[GrashofClass, bool]:
    """Classify a 4-bar linkage via Grashof's law (S + L <= P + Q)."""
    links = [spec.a_crank_mm, spec.b_coupler_mm, spec.c_rocker_mm, spec.d_ground_mm]
    s_sorted = sorted(links)
    s, p, q, l_max = s_sorted
    diff = (s + l_max) - (p + q)
    if abs(diff) < 1e-6:
        return GrashofClass.CHANGE_POINT, True
    if diff > 0.0:
        return GrashofClass.NON_GRASHOF_TRIPLE_ROCKER, False
    if abs(spec.d_ground_mm - s) < 1e-6:
        return GrashofClass.DOUBLE_CRANK, True
    if abs(spec.b_coupler_mm - s) < 1e-6:
        return GrashofClass.DOUBLE_ROCKER_GRASHOF, True
    return GrashofClass.CRANK_ROCKER, True


def synthesize_freudenstein_3pt(
    theta_in_deg: tuple[float, float, float],
    phi_out_deg: tuple[float, float, float],
    d_ground_mm: float = 100.0,
) -> FourBarSpec:
    """Solve Freudenstein's exact 3-point precision synthesis for link lengths."""
    if d_ground_mm <= 0.0:
        raise ValueError("d_ground_mm must be strictly positive.")
    mat = np.zeros((3, 3), dtype=np.float64)
    rhs = np.zeros(3, dtype=np.float64)
    for i in range(3):
        th = math.radians(theta_in_deg[i])
        ph = math.radians(phi_out_deg[i])
        mat[i, 0] = math.cos(ph)
        mat[i, 1] = -math.cos(th)
        mat[i, 2] = 1.0
        rhs[i] = math.cos(th - ph)
    k1, k2, k3 = np.linalg.solve(mat, rhs)
    if abs(k1) < 1e-9 or abs(k2) < 1e-9:
        raise ValueError("Degenerate Freudenstein precision points.")
    a = abs(d_ground_mm / float(k1))
    c = abs(d_ground_mm / float(k2))
    b_sq = a * a + c * c + d_ground_mm * d_ground_mm - 2.0 * a * c * float(k3)
    if b_sq <= 0.0:
        raise ValueError("Precision points yield non-real coupler length.")
    b = math.sqrt(b_sq)
    return FourBarSpec(a_crank_mm=a, b_coupler_mm=b, c_rocker_mm=c, d_ground_mm=d_ground_mm)


def analyze_fourbar_kinematics(
    spec: FourBarSpec,
    n_steps: int = 72,
    assembly_branch: int = 1,
) -> FourBarAnalysisResult:
    """Sweep crank angle [0, 360) deg, compute transmission angles & coupler trace."""
    if n_steps < 12:
        raise ValueError("n_steps must be >= 12.")
    g_class, is_g = classify_grashof(spec)
    a, b, c, d = spec.a_crank_mm, spec.b_coupler_mm, spec.c_rocker_mm, spec.d_ground_mm
    alpha = math.radians(spec.coupler_pt_alpha_deg)
    r_p = spec.coupler_pt_r_mm if spec.coupler_pt_r_mm > 0.0 else 0.5 * b

    coupler_pts: list[Vec2] = []
    mus: list[float] = []
    phis: list[float] = []
    sign = 1.0 if assembly_branch >= 0 else -1.0

    for k in range(n_steps):
        th = 2.0 * math.pi * k / n_steps
        ax, ay = a * math.cos(th), a * math.sin(th)
        dx, dy = d - ax, -ay
        dist = math.hypot(dx, dy)
        if dist < abs(b - c) + 1e-9 or dist > (b + c) - 1e-9:
            continue
        cos_mu = max(-1.0, min(1.0, (b * b + c * c - dist * dist) / (2.0 * b * c)))
        mu_deg = math.degrees(math.acos(cos_mu))
        mus.append(mu_deg)

        cos_beta = max(-1.0, min(1.0, (b * b + dist * dist - c * c) / (2.0 * b * dist)))
        base_ang = math.atan2(dy, dx)
        theta_3 = base_ang + sign * math.acos(cos_beta)
        bx = ax + b * math.cos(theta_3)
        by = ay + b * math.sin(theta_3)
        phi = math.degrees(math.atan2(by, bx - d))
        phis.append(phi)

        px = ax + r_p * math.cos(theta_3 + alpha)
        py = ay + r_p * math.sin(theta_3 + alpha)
        coupler_pts.append((px, py))

    min_mu = min(mus) if mus else 0.0
    max_mu = max(mus) if mus else 0.0
    sweep = (max(phis) - min(phis)) if phis else 0.0
    mu_ok = bool(mus) and (min_mu >= 35.0) and (max_mu <= 145.0)

    payload = {
        "class": g_class.value,
        "valid": len(coupler_pts),
        "min_mu": round(min_mu, 3),
        "max_mu": round(max_mu, 3),
        "sweep": round(sweep, 3),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return FourBarAnalysisResult(
        grashof_class=g_class,
        is_grashof=is_g,
        min_transmission_angle_deg=min_mu,
        max_transmission_angle_deg=max_mu,
        transmission_angle_ok=mu_ok,
        rocker_sweep_deg=sweep,
        coupler_curve_xy_mm=tuple(coupler_pts),
        valid_samples=len(coupler_pts),
        sha256=digest,
    )


def analyze_slider_crank(
    r_crank_mm: float,
    l_rod_mm: float,
    offset_e_mm: float = 0.0,
) -> SliderCrankResult:
    """Analyze stroke, peak pressure angle, and velocity ratio of a slider-crank."""
    if r_crank_mm <= 0.0 or l_rod_mm <= 0.0:
        raise ValueError("r_crank_mm and l_rod_mm must be strictly positive.")
    valid_full = l_rod_mm > (r_crank_mm + abs(offset_e_mm))
    if not valid_full:
        stroke = 0.0
        max_pa = 90.0
        peak_vr = 0.0
    else:
        s_max = math.sqrt((l_rod_mm + r_crank_mm) ** 2 - offset_e_mm ** 2)
        s_min = math.sqrt((l_rod_mm - r_crank_mm) ** 2 - offset_e_mm ** 2)
        stroke = s_max - s_min
        max_pa = math.degrees(math.asin((r_crank_mm + abs(offset_e_mm)) / l_rod_mm))
        lam = r_crank_mm / l_rod_mm
        peak_vr = r_crank_mm * (1.0 + 0.5 * lam)

    payload = {
        "r": r_crank_mm,
        "l": l_rod_mm,
        "e": offset_e_mm,
        "stroke": round(stroke, 4),
        "pa": round(max_pa, 4),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return SliderCrankResult(
        stroke_mm=stroke,
        max_pressure_angle_deg=max_pa,
        peak_velocity_ratio=peak_vr,
        is_valid_crank_rotation=valid_full,
        sha256=digest,
    )
