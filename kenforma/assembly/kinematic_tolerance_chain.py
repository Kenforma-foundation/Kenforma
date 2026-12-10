"""SE(3) small-displacement torsor 3D assembly tolerance propagation.

Transports 6-DOF Small-Displacement Torsors (SDT: translations u, v, w in mm
and small rotations alpha, beta, gamma in radians) from each mate frame to a
target inspection point via first-order Lie algebra kinematics
``dr = t + omega x (p_target - p_frame)``, computing worst-case and RSS 3D
tolerance envelopes and per-link sensitivity shares.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class SmallDisplacementTorsor:
    """Symmetric +/- 6-DOF small-displacement tolerance bounds at a mate frame."""

    u_mm: float = 0.0
    v_mm: float = 0.0
    w_mm: float = 0.0
    alpha_rad: float = 0.0
    beta_rad: float = 0.0
    gamma_rad: float = 0.0

    @classmethod
    def from_degrees(
        cls,
        *,
        u_mm: float = 0.0,
        v_mm: float = 0.0,
        w_mm: float = 0.0,
        alpha_deg: float = 0.0,
        beta_deg: float = 0.0,
        gamma_deg: float = 0.0,
    ) -> SmallDisplacementTorsor:
        return cls(
            u_mm=abs(float(u_mm)),
            v_mm=abs(float(v_mm)),
            w_mm=abs(float(w_mm)),
            alpha_rad=abs(math.radians(float(alpha_deg))),
            beta_rad=abs(math.radians(float(beta_deg))),
            gamma_rad=abs(math.radians(float(gamma_deg))),
        )


@dataclass(frozen=True)
class MateChainLink:
    """One mate interface in a 3D kinematic tolerance chain."""

    link_id: str
    frame_origin_mm: Vec3
    sdt: SmallDisplacementTorsor


@dataclass(frozen=True)
class LinkContribution:
    """Transported 3D worst-case & RSS displacement contribution of one mate link."""

    link_id: str
    lever_arm_mm: Vec3
    wc_xyz_mm: Vec3
    rss_xyz_mm: Vec3
    rss_magnitude_mm: float
    variance_share_pct: float


@dataclass(frozen=True)
class KinematicToleranceResult:
    """Aggregated 3D tolerance envelope at the target inspection point."""

    target_point_mm: Vec3
    worst_case_xyz_mm: Vec3
    rss_xyz_mm: Vec3
    worst_case_magnitude_mm: float
    rss_magnitude_mm: float
    contributions: tuple[LinkContribution, ...]
    max_allowed_mm: float | None
    within_spec: bool


def transport_sdt_to_point(
    sdt: SmallDisplacementTorsor,
    frame_origin_mm: Vec3,
    target_point_mm: Vec3,
) -> tuple[Vec3, Vec3]:
    """Transport +/- SDT bounds to target_point_mm; returns (wc_xyz, rss_xyz).

    Using dr = [u, v, w] + [alpha, beta, gamma] x [dx, dy, dz]:
      dr_x = u + beta*dz - gamma*dy
      dr_y = v + gamma*dx - alpha*dz
      dr_z = w + alpha*dy - beta*dx
    """
    dx = target_point_mm[0] - frame_origin_mm[0]
    dy = target_point_mm[1] - frame_origin_mm[1]
    dz = target_point_mm[2] - frame_origin_mm[2]

    u, v, w = abs(sdt.u_mm), abs(sdt.v_mm), abs(sdt.w_mm)
    a, b, g = abs(sdt.alpha_rad), abs(sdt.beta_rad), abs(sdt.gamma_rad)

    wc_x = u + b * abs(dz) + g * abs(dy)
    wc_y = v + g * abs(dx) + a * abs(dz)
    wc_z = w + a * abs(dy) + b * abs(dx)

    rss_x = math.sqrt(u * u + (b * dz) ** 2 + (g * dy) ** 2)
    rss_y = math.sqrt(v * v + (g * dx) ** 2 + (a * dz) ** 2)
    rss_z = math.sqrt(w * w + (a * dy) ** 2 + (b * dx) ** 2)
    return (wc_x, wc_y, wc_z), (rss_x, rss_y, rss_z)


def propagate_kinematic_tolerance_chain(
    links: Sequence[MateChainLink],
    target_point_mm: Vec3,
    *,
    max_allowed_mm: float | None = None,
) -> KinematicToleranceResult:
    """Propagate all mate SDTs through a serial chain to target_point_mm."""
    if not links:
        raise ValueError("Mate chain must contain at least one link")

    wc_sum = [0.0, 0.0, 0.0]
    rss_sq_sum = [0.0, 0.0, 0.0]
    raw_contribs: list[tuple[MateChainLink, Vec3, Vec3, Vec3, float]] = []

    for link in links:
        lever = (
            target_point_mm[0] - link.frame_origin_mm[0],
            target_point_mm[1] - link.frame_origin_mm[1],
            target_point_mm[2] - link.frame_origin_mm[2],
        )
        wc, rss = transport_sdt_to_point(link.sdt, link.frame_origin_mm, target_point_mm)
        for idx in range(3):
            wc_sum[idx] += wc[idx]
            rss_sq_sum[idx] += rss[idx] * rss[idx]
        rss_mag = math.sqrt(rss[0] ** 2 + rss[1] ** 2 + rss[2] ** 2)
        raw_contribs.append((link, lever, wc, rss, rss_mag))

    total_rss_sq = sum(rss_sq_sum)
    contributions = tuple(
        LinkContribution(
            link_id=link.link_id,
            lever_arm_mm=lever,
            wc_xyz_mm=tuple(round(v, 6) for v in wc),  # type: ignore[arg-type]
            rss_xyz_mm=tuple(round(v, 6) for v in rss),  # type: ignore[arg-type]
            rss_magnitude_mm=round(rss_mag, 6),
            variance_share_pct=round(
                100.0 * (rss_mag * rss_mag) / max(total_rss_sq, 1e-18), 3
            ),
        )
        for link, lever, wc, rss, rss_mag in raw_contribs
    )

    wc_xyz = (round(wc_sum[0], 6), round(wc_sum[1], 6), round(wc_sum[2], 6))
    rss_xyz = (
        round(math.sqrt(rss_sq_sum[0]), 6),
        round(math.sqrt(rss_sq_sum[1]), 6),
        round(math.sqrt(rss_sq_sum[2]), 6),
    )
    wc_mag = math.sqrt(wc_sum[0] ** 2 + wc_sum[1] ** 2 + wc_sum[2] ** 2)
    rss_mag = math.sqrt(total_rss_sq)
    within = True if max_allowed_mm is None else (rss_mag <= max_allowed_mm)

    return KinematicToleranceResult(
        target_point_mm=target_point_mm,
        worst_case_xyz_mm=wc_xyz,
        rss_xyz_mm=rss_xyz,
        worst_case_magnitude_mm=round(wc_mag, 6),
        rss_magnitude_mm=round(rss_mag, 6),
        contributions=contributions,
        max_allowed_mm=max_allowed_mm,
        within_spec=within,
    )


__all__ = [
    "KinematicToleranceResult",
    "LinkContribution",
    "MateChainLink",
    "SmallDisplacementTorsor",
    "Vec3",
    "propagate_kinematic_tolerance_chain",
    "transport_sdt_to_point",
]
