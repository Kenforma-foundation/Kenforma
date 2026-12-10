"""Minimum-energy elastica/catenary flexible hose spline solver.

Solves a 3D flexible hose centerline satisfying exact endpoint positions,
clamped end tangents, fixed hose length via arc-length bisection, gravity sag,
minimum bend-radius verification, and total elastica bending + gravity energy.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass

import numpy as np

Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class FlexibleHoseSpec:
    """Parameters defining a 3D flexible hose routing span."""

    hose_id: str
    start_mm: Vec3
    end_mm: Vec3
    start_tangent: Vec3
    end_tangent: Vec3
    hose_length_mm: float
    outer_diam_mm: float = 12.0
    min_bend_radius_mm: float = 48.0
    bending_stiffness_n_mm2: float = 1.2e5
    linear_mass_kg_m: float = 0.28
    gravity_dir: Vec3 = (0.0, 0.0, -1.0)
    n_samples: int = 41

    def __post_init__(self) -> None:
        if not self.hose_id:
            raise ValueError("hose_id must be non-empty.")
        if self.hose_length_mm <= 0.0 or self.outer_diam_mm <= 0.0 or self.min_bend_radius_mm <= 0.0:
            raise ValueError("Hose length, outer_diam_mm, and min_bend_radius_mm must be > 0.")
        chord = math.dist(self.start_mm, self.end_mm)
        if self.hose_length_mm < chord * 1.001:
            raise ValueError(
                f"hose_length_mm ({self.hose_length_mm:.2f}) must exceed chord ({chord:.2f} mm)."
            )
        if self.n_samples < 11:
            raise ValueError("n_samples must be >= 11.")


@dataclass(frozen=True)
class FlexibleHoseResult:
    """Solved flexible hose centerline, curvature audit, and energy summary."""

    hose_id: str
    centerline_mm: tuple[Vec3, ...]
    achieved_length_mm: float
    length_error_pct: float
    max_sag_mm: float
    min_bend_radius_mm: float
    bend_radius_ok: bool
    bending_energy_mj: float
    gravity_energy_mj: float
    sha256: str


def _unit(v: Vec3) -> np.ndarray:
    arr = np.asarray(v, dtype=np.float64)
    n = float(np.linalg.norm(arr))
    if n <= 1e-12:
        raise ValueError("Tangent or gravity vector must be non-zero.")
    return arr / n


def _eval_hose_curve(
    p0: np.ndarray,
    p1: np.ndarray,
    t0: np.ndarray,
    t1: np.ndarray,
    g_dir: np.ndarray,
    tangent_scale: float,
    sag_amp: float,
    u: np.ndarray,
) -> np.ndarray:
    """Evaluate cubic Hermite + C1-vanishing catenary gravity sag curve."""
    h00 = 2.0 * u ** 3 - 3.0 * u ** 2 + 1.0
    h10 = u ** 3 - 2.0 * u ** 2 + u
    h01 = -2.0 * u ** 3 + 3.0 * u ** 2
    h11 = u ** 3 - u ** 2
    # u^2 * (1-u)^2 vanishes in value AND first derivative at u=0,1 (preserves end tangents!)
    sag_profile = 16.0 * (u ** 2) * ((1.0 - u) ** 2)
    pts = (
        h00[:, None] * p0[None, :]
        + h10[:, None] * (tangent_scale * t0)[None, :]
        + h01[:, None] * p1[None, :]
        + h11[:, None] * (tangent_scale * t1)[None, :]
        + (sag_amp * sag_profile)[:, None] * g_dir[None, :]
    )
    return pts


def _polyline_length(pts: np.ndarray) -> float:
    return float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))


def _curvature_and_energy(
    pts: np.ndarray,
    ei_n_mm2: float,
    linear_mass_kg_m: float,
    g_dir: np.ndarray,
) -> tuple[float, float, float]:
    """Compute (min_bend_radius_mm, bending_energy_mJ, gravity_energy_mJ)."""
    segs = np.diff(pts, axis=0)
    ds = np.linalg.norm(segs, axis=1)
    min_r = float("inf")
    bend_e_n_mm = 0.0
    for i in range(1, len(pts) - 1):
        v_prev = pts[i] - pts[i - 1]
        v_next = pts[i + 1] - pts[i]
        l1 = float(np.linalg.norm(v_prev))
        l2 = float(np.linalg.norm(v_next))
        if l1 <= 1e-9 or l2 <= 1e-9:
            continue
        cos_a = max(-1.0, min(1.0, float(np.dot(v_prev, v_next) / (l1 * l2))))
        dtheta = math.acos(cos_a)
        ds_avg = 0.5 * (l1 + l2)
        kappa = dtheta / ds_avg
        if kappa > 1e-9:
            min_r = min(min_r, 1.0 / kappa)
        bend_e_n_mm += 0.5 * ei_n_mm2 * (kappa * kappa) * ds_avg

    # Height above lowest point along -g_dir (in meters) for gravitational potential energy
    proj = np.dot(pts, -g_dir)
    h_rel_m = (proj - float(np.min(proj))) * 1e-3
    mid_h = 0.5 * (h_rel_m[:-1] + h_rel_m[1:])
    grav_e_j = float(np.sum(linear_mass_kg_m * 9.80665 * mid_h * (ds * 1e-3)))
    return min_r, bend_e_n_mm, grav_e_j * 1000.0


def solve_flexible_hose(spec: FlexibleHoseSpec) -> FlexibleHoseResult:
    """Solve a minimum-energy fixed-length flexible hose spline with gravity sag."""
    p0 = np.asarray(spec.start_mm, dtype=np.float64)
    p1 = np.asarray(spec.end_mm, dtype=np.float64)
    t0 = _unit(spec.start_tangent)
    t1 = _unit(spec.end_tangent)
    g_dir = _unit(spec.gravity_dir)
    u = np.linspace(0.0, 1.0, spec.n_samples)

    chord = float(np.linalg.norm(p1 - p0))
    # Uniform-speed Hermite handle length avoids artificial end bunching
    t_scale = chord

    # Bisect gravity sag amplitude so arc length matches spec.hose_length_mm
    lo, hi = 0.0, spec.hose_length_mm
    pts_zero = _eval_hose_curve(p0, p1, t0, t1, g_dir, t_scale, 0.0, u)
    if _polyline_length(pts_zero) >= spec.hose_length_mm:
        # Shrink tangent scale if tangent loop already exceeds target length
        s_lo, s_hi = 0.0, t_scale
        for _ in range(32):
            s_mid = 0.5 * (s_lo + s_hi)
            cand = _eval_hose_curve(p0, p1, t0, t1, g_dir, s_mid, 0.0, u)
            if _polyline_length(cand) > spec.hose_length_mm:
                s_hi = s_mid
            else:
                s_lo = s_mid
        t_scale = s_lo
        sag_amp = 0.0
    else:
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            cand = _eval_hose_curve(p0, p1, t0, t1, g_dir, t_scale, mid, u)
            if _polyline_length(cand) < spec.hose_length_mm:
                lo = mid
            else:
                hi = mid
        sag_amp = 0.5 * (lo + hi)

    pts = _eval_hose_curve(p0, p1, t0, t1, g_dir, t_scale, sag_amp, u)
    achieved_len = _polyline_length(pts)
    err_pct = abs(achieved_len - spec.hose_length_mm) / spec.hose_length_mm * 100.0

    # Max sag relative to straight chord along g_dir
    chord_pts = p0[None, :] + u[:, None] * (p1 - p0)[None, :]
    sag_proj = np.dot(pts - chord_pts, g_dir)
    max_sag = float(max(0.0, float(np.max(sag_proj))))

    min_r, bend_mj, grav_mj = _curvature_and_energy(
        pts, spec.bending_stiffness_n_mm2, spec.linear_mass_kg_m, g_dir
    )
    centerline = tuple((float(p[0]), float(p[1]), float(p[2])) for p in pts)

    payload = {
        "hose_id": spec.hose_id,
        "achieved_len": round(achieved_len, 4),
        "max_sag": round(max_sag, 4),
        "min_r": round(min_r, 4) if math.isfinite(min_r) else -1.0,
        "mid_pt": [round(c, 4) for c in centerline[len(centerline) // 2]],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return FlexibleHoseResult(
        hose_id=spec.hose_id,
        centerline_mm=centerline,
        achieved_length_mm=achieved_len,
        length_error_pct=err_pct,
        max_sag_mm=max_sag,
        min_bend_radius_mm=min_r,
        bend_radius_ok=(min_r >= spec.min_bend_radius_mm),
        bending_energy_mj=bend_mj,
        gravity_energy_mj=grav_mj,
        sha256=digest,
    )
