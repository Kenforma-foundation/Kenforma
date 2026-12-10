"""Multi-stage spur, helical, and planetary gear-train ratio synthesizer.

Solves stage tooth counts, involute profile-shifted center distances,
planetary assembly/clearance constraints, and AGMA 2101-D04 bending & contact
safety factor balancing.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from enum import Enum


class GearStageKind(str, Enum):
    """Supported gear stage topologies."""

    SPUR = "spur"
    HELICAL = "helical"
    PLANETARY = "planetary"


@dataclass(frozen=True)
class GearMaterial:
    """AGMA-style gear steel / alloy properties."""

    name: str = "4140-ThruHard-300HB"
    allowable_bending_mpa: float = 280.0
    allowable_contact_mpa: float = 950.0
    youngs_modulus_mpa: float = 205000.0
    poisson: float = 0.29
    density_kg_m3: float = 7850.0


@dataclass(frozen=True)
class GearStageResult:
    """Synthesized geometry and AGMA safety metrics for one gear stage."""

    stage_index: int
    kind: GearStageKind
    module_mm: float
    pressure_angle_deg: float
    helix_angle_deg: float
    face_width_mm: float
    z_pinion: int
    z_gear: int
    z_ring: int | None
    n_planets: int
    profile_shift_x1: float
    profile_shift_x2: float
    stage_ratio: float
    center_distance_mm: float
    working_pressure_angle_deg: float
    input_torque_nm: float
    tangential_load_n: float
    bending_stress_mpa: float
    contact_stress_mpa: float
    safety_bending_sf: float
    safety_contact_sh: float
    efficiency: float


@dataclass(frozen=True)
class GearTrainSynthesisResult:
    """Complete synthesized multi-stage gear train report."""

    target_ratio: float
    achieved_ratio: float
    ratio_error_pct: float
    stages: tuple[GearStageResult, ...]
    overall_efficiency: float
    min_safety_bending: float
    min_safety_contact: float
    total_center_distance_mm: float
    estimated_mass_kg: float
    sha256: str


def _inv(rad: float) -> float:
    return math.tan(rad) - rad


def solve_profile_shifted_center_distance(
    module_n_mm: float,
    z1: int,
    z2: int,
    pressure_angle_deg: float = 20.0,
    helix_angle_deg: float = 0.0,
    x1: float = 0.0,
    x2: float = 0.0,
) -> tuple[float, float]:
    """Solve operating center distance (mm) & working pressure angle (deg)."""
    alpha_n = math.radians(pressure_angle_deg)
    beta = math.radians(helix_angle_deg)
    cos_b = math.cos(beta)
    m_t = module_n_mm / cos_b
    alpha_t = math.atan(math.tan(alpha_n) / cos_b)
    a0 = 0.5 * m_t * (z1 + z2)
    if abs(x1 + x2) < 1e-12:
        return a0, math.degrees(alpha_t)

    target_inv = _inv(alpha_t) + 2.0 * (x1 + x2) * math.tan(alpha_n) / float(z1 + z2)
    alpha_w = alpha_t
    for _ in range(30):
        f = _inv(alpha_w) - target_inv
        df = math.tan(alpha_w) ** 2
        if df < 1e-12:
            break
        step = f / df
        alpha_w -= step
        if abs(step) < 1e-11:
            break
    a_w = a0 * (math.cos(alpha_t) / math.cos(alpha_w))
    return a_w, math.degrees(alpha_w)


def _min_teeth_no_undercut(pressure_angle_deg: float, helix_angle_deg: float) -> int:
    alpha_n = math.radians(pressure_angle_deg)
    beta = math.radians(helix_angle_deg)
    alpha_t = math.atan(math.tan(alpha_n) / math.cos(beta))
    z_min = 2.0 * (math.cos(beta) ** 3) / (math.sin(alpha_t) ** 2)
    return max(14, int(math.ceil(z_min)))


def _choose_spur_helical_teeth(
    stage_ratio: float,
    z_min: int,
    z_max: int = 160,
) -> tuple[int, int]:
    best_pair = (z_min, max(z_min, int(round(z_min * stage_ratio))))
    best_score = float("inf")
    for z1 in range(z_min, min(z_min + 22, 46)):
        z2 = int(round(z1 * stage_ratio))
        if z2 < z1 or z2 > z_max:
            continue
        err = abs((z2 / z1) - stage_ratio) / stage_ratio
        coprime_bonus = 0.0 if math.gcd(z1, z2) == 1 else 0.0025
        score = err + coprime_bonus + 0.00005 * (z1 + z2)
        if score < best_score:
            best_score = score
            best_pair = (z1, z2)
    return best_pair


def _choose_planetary_teeth(
    stage_ratio: float,
    z_min: int,
    n_planets: int = 3,
) -> tuple[int, int, int]:
    """Select (z_sun, z_planet, z_ring) satisfying assembly & clearance rules."""
    target_rs = max(2.0, stage_ratio - 1.0)
    best: tuple[int, int, int] = (18, 18, 54)
    best_err = float("inf")
    sin_half = math.sin(math.pi / n_planets)
    for z_sun in range(max(15, z_min), 42):
        z_ring_ideal = int(round(z_sun * target_rs))
        for z_ring in range(max(z_sun + 12, z_ring_ideal - 4), z_ring_ideal + 5):
            if (z_ring - z_sun) % 2 != 0:
                continue
            if (z_sun + z_ring) % n_planets != 0:
                continue
            z_planet = (z_ring - z_sun) // 2
            if z_planet < 12:
                continue
            # Adjacent planet tip clearance: (z_sun + z_planet) * sin(pi/N) > z_planet + 2
            if (z_sun + z_planet) * sin_half <= (z_planet + 2.0):
                continue
            achieved = 1.0 + z_ring / z_sun
            err = abs(achieved - stage_ratio) / stage_ratio
            if err < best_err:
                best_err = err
                best = (z_sun, z_planet, z_ring)
    return best


def _agma_stresses(
    module_mm: float,
    face_width_mm: float,
    z1: int,
    z2: int,
    pressure_angle_deg: float,
    helix_angle_deg: float,
    torque_nm: float,
    rpm: float,
    material: GearMaterial,
    load_share_branches: int = 1,
) -> tuple[float, float, float]:
    """Compute (Wt_N, sigma_b_MPa, sigma_c_MPa) per simplified AGMA 2101-D04."""
    beta = math.radians(helix_angle_deg)
    alpha_n = math.radians(pressure_angle_deg)
    m_t = module_mm / math.cos(beta)
    d1_mm = m_t * z1
    wt_n = (2000.0 * torque_nm) / (d1_mm * max(1, load_share_branches))

    # Pitch-line velocity & dynamic factor Kv (AGMA Q8 quality)
    v_ms = math.pi * d1_mm * rpm / 60000.0
    kv = (6.1 + math.sqrt(max(0.0, v_ms))) / 6.1
    ko = 1.15
    km = 1.2

    # Geometry factors J (bending) and I (pitting)
    j_factor = min(0.45, 0.22 + 0.004 * min(z1, 45) + 0.08 * math.sin(beta))
    u = max(1.0, z2 / float(z1))
    alpha_t = math.atan(math.tan(alpha_n) / math.cos(beta))
    i_factor = (math.cos(alpha_t) * math.sin(alpha_t) / 2.0) * (u / (u + 1.0))

    # Elastic coefficient Ze (MPa^0.5)
    ze = math.sqrt(material.youngs_modulus_mpa / (2.0 * math.pi * (1.0 - material.poisson ** 2)))

    sigma_b = (wt_n * ko * kv * km) / (face_width_mm * m_t * j_factor)
    sigma_c = ze * math.sqrt((wt_n * ko * kv * km) / (face_width_mm * d1_mm * i_factor))
    return wt_n, sigma_b, sigma_c


def synthesize_gear_train(
    target_ratio: float,
    input_torque_nm: float = 40.0,
    input_rpm: float = 1500.0,
    kind: GearStageKind = GearStageKind.SPUR,
    max_stages: int = 3,
    min_sf: float = 1.8,
    min_sh: float = 1.25,
    pressure_angle_deg: float = 20.0,
    helix_angle_deg: float = 0.0,
    material: GearMaterial | None = None,
) -> GearTrainSynthesisResult:
    """Synthesize a balanced multi-stage gear train meeting ratio & AGMA targets."""
    if target_ratio <= 1.0:
        raise ValueError("target_ratio must be > 1.0.")
    if input_torque_nm <= 0.0 or input_rpm <= 0.0:
        raise ValueError("input_torque_nm and input_rpm must be strictly positive.")
    if max_stages < 1 or max_stages > 5:
        raise ValueError("max_stages must be between 1 and 5.")

    mat = material or GearMaterial()
    helix = 15.0 if (kind == GearStageKind.HELICAL and helix_angle_deg == 0.0) else helix_angle_deg
    max_per_stage = 8.5 if kind == GearStageKind.PLANETARY else 5.5

    n_stages = 1
    while n_stages < max_stages and (target_ratio ** (1.0 / n_stages)) > max_per_stage:
        n_stages += 1

    z_min = _min_teeth_no_undercut(pressure_angle_deg, helix)
    std_modules = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0)

    stages: list[GearStageResult] = []
    cur_torque = input_torque_nm
    cur_rpm = input_rpm
    achieved_total = 1.0
    eff_total = 1.0
    total_mass = 0.0

    for idx in range(n_stages):
        rem_stages = n_stages - idx
        local_target = (target_ratio / achieved_total) ** (1.0 / rem_stages)
        if kind == GearStageKind.PLANETARY:
            n_planets = 3
            z1, z_p, z_ring = _choose_planetary_teeth(local_target, z_min, n_planets=n_planets)
            z2 = z_p
            ratio_i = 1.0 + z_ring / float(z1)
            branches = n_planets
            stage_eff = 0.975
        else:
            n_planets = 0
            z_ring = None
            z1, z2 = _choose_spur_helical_teeth(local_target, z_min)
            ratio_i = z2 / float(z1)
            branches = 1
            stage_eff = 0.985 if kind == GearStageKind.SPUR else 0.98

        # Pick smallest standard module + face width meeting AGMA safety factors
        chosen_m = std_modules[-1]
        chosen_b = chosen_m * 10.0
        wt_n, sb, sc = 0.0, 1.0, 1.0
        for m in std_modules:
            b = m * 10.0
            wt_n, sb, sc = _agma_stresses(
                m, b, z1, z2, pressure_angle_deg, helix, cur_torque, cur_rpm, mat, branches
            )
            sf = mat.allowable_bending_mpa / max(sb, 1e-6)
            sh = mat.allowable_contact_mpa / max(sc, 1e-6)
            if sf >= min_sf and sh >= min_sh:
                chosen_m, chosen_b = m, b
                break

        cd_mm, aw_deg = solve_profile_shifted_center_distance(
            chosen_m, z1, z2, pressure_angle_deg, helix, 0.0, 0.0
        )
        sf = mat.allowable_bending_mpa / max(sb, 1e-6)
        sh = mat.allowable_contact_mpa / max(sc, 1e-6)

        # Rough cylinder mass estimate for gears in stage
        m_t = chosen_m / math.cos(math.radians(helix))
        r1 = 0.5 * m_t * z1 * 1e-3
        r2 = 0.5 * m_t * z2 * 1e-3
        b_m = chosen_b * 1e-3
        vol_m3 = math.pi * b_m * (r1 * r1 + max(1, branches) * r2 * r2)
        total_mass += vol_m3 * mat.density_kg_m3

        stages.append(
            GearStageResult(
                stage_index=idx,
                kind=kind,
                module_mm=chosen_m,
                pressure_angle_deg=pressure_angle_deg,
                helix_angle_deg=helix,
                face_width_mm=chosen_b,
                z_pinion=z1,
                z_gear=z2,
                z_ring=z_ring,
                n_planets=n_planets,
                profile_shift_x1=0.0,
                profile_shift_x2=0.0,
                stage_ratio=ratio_i,
                center_distance_mm=cd_mm,
                working_pressure_angle_deg=aw_deg,
                input_torque_nm=cur_torque,
                tangential_load_n=wt_n,
                bending_stress_mpa=sb,
                contact_stress_mpa=sc,
                safety_bending_sf=sf,
                safety_contact_sh=sh,
                efficiency=stage_eff,
            )
        )
        achieved_total *= ratio_i
        eff_total *= stage_eff
        cur_torque = cur_torque * ratio_i * stage_eff
        cur_rpm = cur_rpm / ratio_i

    err_pct = abs(achieved_total - target_ratio) / target_ratio * 100.0
    total_cd = sum(s.center_distance_mm for s in stages)
    min_sf_val = min(s.safety_bending_sf for s in stages)
    min_sh_val = min(s.safety_contact_sh for s in stages)

    payload = {
        "target_ratio": round(target_ratio, 6),
        "achieved_ratio": round(achieved_total, 6),
        "stages": [
            {
                "stage": s.stage_index,
                "kind": s.kind.value,
                "m": s.module_mm,
                "z1": s.z_pinion,
                "z2": s.z_gear,
                "zr": s.z_ring,
                "cd": round(s.center_distance_mm, 4),
            }
            for s in stages
        ],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return GearTrainSynthesisResult(
        target_ratio=target_ratio,
        achieved_ratio=achieved_total,
        ratio_error_pct=err_pct,
        stages=tuple(stages),
        overall_efficiency=eff_total,
        min_safety_bending=min_sf_val,
        min_safety_contact=min_sh_val,
        total_center_distance_mm=total_cd,
        estimated_mass_kg=total_mass,
        sha256=digest,
    )
