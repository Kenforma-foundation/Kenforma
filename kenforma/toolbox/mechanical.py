"""Mechanical Power Transmission Toolbox (Sprint 19 Track 3).

Pure Python + NumPy (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`design_spur_gear_pair` — AGMA/Shigley involute spur & helical gear
   geometry, transverse contact ratio, undercut check, Lewis bending stress,
   and Hertzian contact stress.
2. :func:`design_compression_spring` — Helical compression spring index, Wahl
   factor, rate, deflection, solid height, shear stress, and buckling check.
3. :func:`compute_bearing_l10_life` — ISO 281 rolling-element bearing L10
   (million revolutions) and L10h (hours) life for ball & roller bearings.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

VALID_SPRING_ENDS = ('plain', 'plain_ground', 'squared', 'squared_ground')
VALID_BEARING_TYPES = ('ball', 'roller')


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.')
    try:
        out = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


# ---------------------------------------------------------------------------
# 1. Involute Spur / Helical Gear Pair
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SpurGearPairResult:
    """Geometry, contact ratio, undercut, and Lewis/Hertz stress for a gear pair."""

    normal_module_mm: float
    transverse_module_mm: float
    z1: int
    z2: int
    face_width_mm: float
    pressure_angle_deg: float
    helix_angle_deg: float
    gear_ratio: float
    pitch_diameter_1_mm: float
    pitch_diameter_2_mm: float
    base_diameter_1_mm: float
    base_diameter_2_mm: float
    addendum_diameter_1_mm: float
    addendum_diameter_2_mm: float
    root_diameter_1_mm: float
    root_diameter_2_mm: float
    center_distance_mm: float
    transverse_contact_ratio: float
    z_min_undercut: int
    undercut_risk: bool
    tangential_load_n: float
    lewis_bending_stress_mpa: float
    hertz_contact_stress_mpa: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'normal_module_mm': round(self.normal_module_mm, 4),
            'transverse_module_mm': round(self.transverse_module_mm, 4),
            'z1': self.z1,
            'z2': self.z2,
            'gear_ratio': round(self.gear_ratio, 4),
            'pitch_diameter_1_mm': round(self.pitch_diameter_1_mm, 4),
            'pitch_diameter_2_mm': round(self.pitch_diameter_2_mm, 4),
            'center_distance_mm': round(self.center_distance_mm, 4),
            'transverse_contact_ratio': round(self.transverse_contact_ratio, 4),
            'z_min_undercut': self.z_min_undercut,
            'undercut_risk': self.undercut_risk,
            'tangential_load_n': round(self.tangential_load_n, 2),
            'lewis_bending_stress_mpa': round(self.lewis_bending_stress_mpa, 3),
            'hertz_contact_stress_mpa': round(self.hertz_contact_stress_mpa, 3),
        }


def design_spur_gear_pair(
    module: Any,
    z1: int,
    z2: int,
    face_width: Any,
    torque_nm: float,
    *,
    pressure_angle_deg: float = 20.0,
    helix_angle_deg: float = 0.0,
    elastic_modulus_gpa: float = 207.0,
    poisson_ratio: float = 0.3,
) -> SpurGearPairResult:
    """Design an involute spur or helical gear pair with Lewis & Hertz stress checks."""
    mn = _req_len_mm(module, 'module')
    b = _req_len_mm(face_width, 'face_width')
    if int(z1) < 5 or int(z2) < 5:
        raise ValueError('Tooth counts z1 and z2 must be >= 5.')
    if torque_nm <= 0.0 or not math.isfinite(torque_nm):
        raise ValueError('torque_nm must be finite and > 0.')
    if not (10.0 <= pressure_angle_deg <= 35.0):
        raise ValueError('pressure_angle_deg must be in [10, 35].')
    if not (0.0 <= helix_angle_deg < 60.0):
        raise ValueError('helix_angle_deg must be in [0, 60).')
    if elastic_modulus_gpa <= 0.0 or not (0.0 < poisson_ratio < 0.5):
        raise ValueError('Invalid elastic_modulus_gpa or poisson_ratio.')

    alpha_n = math.radians(pressure_angle_deg)
    beta = math.radians(helix_angle_deg)
    cos_b = math.cos(beta)
    mt = mn / cos_b
    alpha_t = math.atan(math.tan(alpha_n) / cos_b)
    cos_at, sin_at = math.cos(alpha_t), math.sin(alpha_t)

    d1, d2 = mt * z1, mt * z2
    db1, db2 = d1 * cos_at, d2 * cos_at
    addendum = mn
    dedendum = 1.25 * mn
    da1, da2 = d1 + 2.0 * addendum, d2 + 2.0 * addendum
    df1, df2 = d1 - 2.0 * dedendum, d2 - 2.0 * dedendum
    center_dist = 0.5 * (d1 + d2)
    ratio = float(z2) / float(z1)

    ra1, ra2 = 0.5 * da1, 0.5 * da2
    rb1, rb2 = 0.5 * db1, 0.5 * db2
    contact_path = (
        math.sqrt(max(0.0, ra1 * ra1 - rb1 * rb1))
        + math.sqrt(max(0.0, ra2 * ra2 - rb2 * rb2))
        - center_dist * sin_at
    )
    eps_alpha = contact_path / (math.pi * mt * cos_at)

    z_min = int(math.ceil(2.0 * cos_b / (sin_at * sin_at)))
    undercut = min(int(z1), int(z2)) < z_min

    wt = (2000.0 * float(torque_nm)) / d1
    lewis_y = max(0.15, 0.484 - 2.87 / float(z1))
    sigma_b = wt / (b * mn * lewis_y)

    e_mpa = elastic_modulus_gpa * 1000.0
    cp = math.sqrt(1.0 / (math.pi * 2.0 * (1.0 - poisson_ratio * poisson_ratio) / e_mpa))
    geom_i = 0.5 * cos_at * sin_at * (ratio / (ratio + 1.0))
    sigma_h = cp * math.sqrt(wt / (b * d1 * geom_i))

    return SpurGearPairResult(
        normal_module_mm=mn,
        transverse_module_mm=mt,
        z1=int(z1),
        z2=int(z2),
        face_width_mm=b,
        pressure_angle_deg=float(pressure_angle_deg),
        helix_angle_deg=float(helix_angle_deg),
        gear_ratio=ratio,
        pitch_diameter_1_mm=d1,
        pitch_diameter_2_mm=d2,
        base_diameter_1_mm=db1,
        base_diameter_2_mm=db2,
        addendum_diameter_1_mm=da1,
        addendum_diameter_2_mm=da2,
        root_diameter_1_mm=df1,
        root_diameter_2_mm=df2,
        center_distance_mm=center_dist,
        transverse_contact_ratio=eps_alpha,
        z_min_undercut=z_min,
        undercut_risk=undercut,
        tangential_load_n=wt,
        lewis_bending_stress_mpa=sigma_b,
        hertz_contact_stress_mpa=sigma_h,
    )


# ---------------------------------------------------------------------------
# 2. Helical Compression Spring
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CompressionSpringResult:
    """Helical compression spring stiffness, Wahl stress, solid height & buckling report."""

    wire_diameter_mm: float
    mean_diameter_mm: float
    active_coils: float
    total_coils: float
    free_length_mm: float
    end_type: str
    spring_index_c: float
    wahl_factor_kw: float
    spring_rate_n_per_mm: float
    deflection_mm: float
    loaded_length_mm: float
    solid_height_mm: float
    coil_bind: bool
    shear_stress_mpa: float
    slenderness_ratio: float
    buckling_risk: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'wire_diameter_mm': round(self.wire_diameter_mm, 4),
            'mean_diameter_mm': round(self.mean_diameter_mm, 4),
            'active_coils': self.active_coils,
            'total_coils': self.total_coils,
            'spring_index_c': round(self.spring_index_c, 4),
            'wahl_factor_kw': round(self.wahl_factor_kw, 4),
            'spring_rate_n_per_mm': round(self.spring_rate_n_per_mm, 4),
            'deflection_mm': round(self.deflection_mm, 4),
            'solid_height_mm': round(self.solid_height_mm, 4),
            'coil_bind': self.coil_bind,
            'shear_stress_mpa': round(self.shear_stress_mpa, 3),
            'slenderness_ratio': round(self.slenderness_ratio, 4),
            'buckling_risk': self.buckling_risk,
        }


def design_compression_spring(
    wire_diameter: Any,
    mean_diameter: Any,
    active_coils: float,
    free_length: Any,
    load_n: float,
    *,
    shear_modulus_gpa: float = 79.3,
    end_type: str = 'squared_ground',
) -> CompressionSpringResult:
    """Design a helical compression spring with Wahl stress & buckling diagnostics."""
    d = _req_len_mm(wire_diameter, 'wire_diameter')
    dm = _req_len_mm(mean_diameter, 'mean_diameter')
    l0 = _req_len_mm(free_length, 'free_length')
    na = float(active_coils)
    if na <= 0.0 or not math.isfinite(na):
        raise ValueError('active_coils must be finite and > 0.')
    if load_n < 0.0 or not math.isfinite(load_n):
        raise ValueError('load_n must be finite and >= 0.')
    if shear_modulus_gpa <= 0.0 or not math.isfinite(shear_modulus_gpa):
        raise ValueError('shear_modulus_gpa must be > 0.')
    et = str(end_type).lower()
    if et not in VALID_SPRING_ENDS:
        raise ValueError(f'end_type must be one of {VALID_SPRING_ENDS}, got {end_type!r}.')

    c = dm / d
    if c <= 1.0:
        raise ValueError(f'Spring index C = D/d must exceed 1.0, got {c:.3f}.')

    kw = (4.0 * c - 1.0) / (4.0 * c - 4.0) + 0.615 / c
    g_mpa = shear_modulus_gpa * 1000.0
    rate = (g_mpa * (d ** 4)) / (8.0 * (dm ** 3) * na)
    deflection = float(load_n) / rate

    if et == 'plain':
        nt = na
        ls = d * (nt + 1.0)
    elif et == 'plain_ground':
        nt = na + 1.0
        ls = d * nt
    elif et == 'squared':
        nt = na + 2.0
        ls = d * (nt + 1.0)
    else:  # squared_ground
        nt = na + 2.0
        ls = d * nt

    loaded_len = l0 - deflection
    coil_bind = loaded_len <= ls
    tau = kw * (8.0 * float(load_n) * dm) / (math.pi * (d ** 3))
    slenderness = l0 / dm
    buckling = slenderness > 4.0

    return CompressionSpringResult(
        wire_diameter_mm=d,
        mean_diameter_mm=dm,
        active_coils=na,
        total_coils=nt,
        free_length_mm=l0,
        end_type=et,
        spring_index_c=c,
        wahl_factor_kw=kw,
        spring_rate_n_per_mm=rate,
        deflection_mm=deflection,
        loaded_length_mm=loaded_len,
        solid_height_mm=ls,
        coil_bind=coil_bind,
        shear_stress_mpa=tau,
        slenderness_ratio=slenderness,
        buckling_risk=buckling,
    )


# ---------------------------------------------------------------------------
# 3. ISO 281 Rolling-Element Bearing L10 Life
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BearingLifeResult:
    """ISO 281 bearing L10 (million revolutions) and L10h (hours) life result."""

    bearing_type: str
    dynamic_rating_kn: float
    equivalent_load_kn: float
    rpm: float
    life_exponent_p: float
    l10_million_revs: float
    l10h_hours: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'bearing_type': self.bearing_type,
            'dynamic_rating_kn': round(self.dynamic_rating_kn, 4),
            'equivalent_load_kn': round(self.equivalent_load_kn, 4),
            'rpm': round(self.rpm, 2),
            'life_exponent_p': round(self.life_exponent_p, 4),
            'l10_million_revs': round(self.l10_million_revs, 4),
            'l10h_hours': round(self.l10h_hours, 2),
        }


def compute_bearing_l10_life(
    dynamic_rating_kn: float,
    equivalent_load_kn: float,
    rpm: float,
    *,
    bearing_type: str = 'ball',
) -> BearingLifeResult:
    """Compute ISO 281 basic rating life ``L10`` (million revs) and ``L10h`` (hours)."""
    bt = str(bearing_type).lower()
    if bt not in VALID_BEARING_TYPES:
        raise ValueError(f'bearing_type must be one of {VALID_BEARING_TYPES}, got {bearing_type!r}.')
    if dynamic_rating_kn <= 0.0 or equivalent_load_kn <= 0.0 or rpm <= 0.0:
        raise ValueError('dynamic_rating_kn, equivalent_load_kn, and rpm must be > 0.')

    p = 3.0 if bt == 'ball' else (10.0 / 3.0)
    l10 = (float(dynamic_rating_kn) / float(equivalent_load_kn)) ** p
    l10h = (1.0e6 / (60.0 * float(rpm))) * l10
    return BearingLifeResult(
        bearing_type=bt,
        dynamic_rating_kn=float(dynamic_rating_kn),
        equivalent_load_kn=float(equivalent_load_kn),
        rpm=float(rpm),
        life_exponent_p=p,
        l10_million_revs=l10,
        l10h_hours=l10h,
    )
