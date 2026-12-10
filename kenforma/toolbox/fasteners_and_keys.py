"""
kenforma.toolbox.fasteners_and_keys
===================================
ISO 898-1 metric bolt preload & tightening torque calculator plus
DIN 6885 parallel shaft key sizing (shear & bearing/crushing).

Pure Python — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pint

from kenforma.units import mm


def _require_length_mm(val, name: str) -> float:
    if not isinstance(val, pint.Quantity):
        raise TypeError(
            f'{name} requires a Pint length Quantity (e.g. 25.0 * mm), '
            f'got {type(val).__name__}.'
        )
    try:
        mag = float(val.to(mm).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(f'{name} requires a length Quantity, got {val.dimensionality}.') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return mag


def _require_pos_float(val, name: str) -> float:
    f = float(val)
    if not math.isfinite(f) or f <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return f


@dataclass(frozen=True)
class MetricBoltSpec:
    """ISO 261 / ISO 273 coarse-pitch metric bolt geometry."""

    size: str
    nominal_diameter_mm: float
    pitch_mm: float
    tensile_stress_area_mm2: float
    tap_drill_mm: float
    clearance_close_mm: float
    clearance_normal_mm: float
    clearance_loose_mm: float


METRIC_BOLT_TABLE: dict[str, MetricBoltSpec] = {
    'M3': MetricBoltSpec('M3', 3.0, 0.50, 5.03, 2.5, 3.2, 3.4, 3.6),
    'M4': MetricBoltSpec('M4', 4.0, 0.70, 8.78, 3.3, 4.3, 4.5, 4.8),
    'M5': MetricBoltSpec('M5', 5.0, 0.80, 14.2, 4.2, 5.3, 5.5, 5.8),
    'M6': MetricBoltSpec('M6', 6.0, 1.00, 20.1, 5.0, 6.4, 6.6, 7.0),
    'M8': MetricBoltSpec('M8', 8.0, 1.25, 36.6, 6.8, 8.4, 9.0, 10.0),
    'M10': MetricBoltSpec('M10', 10.0, 1.50, 58.0, 8.5, 10.5, 11.0, 12.0),
    'M12': MetricBoltSpec('M12', 12.0, 1.75, 84.3, 10.2, 13.0, 13.5, 14.5),
    'M16': MetricBoltSpec('M16', 16.0, 2.00, 157.0, 14.0, 17.0, 17.5, 18.5),
    'M20': MetricBoltSpec('M20', 20.0, 2.50, 245.0, 17.5, 21.0, 22.0, 24.0),
    'M24': MetricBoltSpec('M24', 24.0, 3.00, 353.0, 21.0, 25.0, 26.0, 28.0),
}


@dataclass(frozen=True)
class PropertyClassSpec:
    """ISO 898-1 steel fastener property class strengths in MPa."""

    property_class: str
    proof_strength_mpa: float
    yield_strength_mpa: float
    uts_mpa: float


PROPERTY_CLASSES: dict[str, PropertyClassSpec] = {
    '4.8': PropertyClassSpec('4.8', 310.0, 340.0, 420.0),
    '8.8': PropertyClassSpec('8.8', 600.0, 640.0, 800.0),
    '10.9': PropertyClassSpec('10.9', 830.0, 940.0, 1040.0),
    '12.9': PropertyClassSpec('12.9', 970.0, 1100.0, 1220.0),
}


@dataclass(frozen=True)
class BoltPreloadResult:
    """ISO 898-1 bolt preload, tightening torque, and thread engagement result."""

    size: str
    property_class: str
    nominal_diameter_mm: float
    pitch_mm: float
    tensile_stress_area_mm2: float
    proof_load_kn: float
    target_preload_kn: float
    tightening_torque_nm: float
    tensile_stress_mpa: float
    min_thread_engagement_mm: float
    nut_factor_k: float
    preload_fraction: float

    def to_dict(self) -> dict:
        return {
            'size': self.size,
            'property_class': self.property_class,
            'nominal_diameter_mm': self.nominal_diameter_mm,
            'pitch_mm': self.pitch_mm,
            'tensile_stress_area_mm2': self.tensile_stress_area_mm2,
            'proof_load_kn': self.proof_load_kn,
            'target_preload_kn': self.target_preload_kn,
            'tightening_torque_nm': self.tightening_torque_nm,
            'tensile_stress_mpa': self.tensile_stress_mpa,
            'min_thread_engagement_mm': self.min_thread_engagement_mm,
            'nut_factor_k': self.nut_factor_k,
            'preload_fraction': self.preload_fraction,
        }


def compute_bolt_torque_and_preload(
    size: str,
    property_class: str,
    *,
    nut_factor_k: float = 0.20,
    preload_fraction: float = 0.75,
    engagement_factor: float = 1.0,
) -> BoltPreloadResult:
    """Compute ISO 898-1 proof load, target preload, and tightening torque."""
    sz_key = str(size).upper().strip()
    if sz_key not in METRIC_BOLT_TABLE:
        raise KeyError(
            f'Unknown metric bolt size {size!r}; expected one of {sorted(METRIC_BOLT_TABLE)}.'
        )
    cls_key = str(property_class).strip()
    if cls_key not in PROPERTY_CLASSES:
        raise KeyError(
            f'Unknown property class {property_class!r}; '
            f'expected one of {sorted(PROPERTY_CLASSES)}.'
        )

    k = _require_pos_float(nut_factor_k, 'nut_factor_k')
    pf = _require_pos_float(preload_fraction, 'preload_fraction')
    if pf > 1.0:
        raise ValueError(f'preload_fraction must be in (0, 1], got {preload_fraction!r}.')
    ef = _require_pos_float(engagement_factor, 'engagement_factor')

    bolt = METRIC_BOLT_TABLE[sz_key]
    pcls = PROPERTY_CLASSES[cls_key]

    # Proof load: MPa * mm^2 = N -> kN
    proof_load_kn = (pcls.proof_strength_mpa * bolt.tensile_stress_area_mm2) * 1e-3
    target_preload_kn = pf * proof_load_kn
    # T (N*m) = K * F_i (kN) * d (mm)  [since 1 kN * 1 mm = 1 N*m]
    torque_nm = k * target_preload_kn * bolt.nominal_diameter_mm
    tensile_stress_mpa = (target_preload_kn * 1e3) / bolt.tensile_stress_area_mm2
    min_engagement_mm = ef * bolt.nominal_diameter_mm

    return BoltPreloadResult(
        size=bolt.size,
        property_class=pcls.property_class,
        nominal_diameter_mm=bolt.nominal_diameter_mm,
        pitch_mm=bolt.pitch_mm,
        tensile_stress_area_mm2=bolt.tensile_stress_area_mm2,
        proof_load_kn=proof_load_kn,
        target_preload_kn=target_preload_kn,
        tightening_torque_nm=torque_nm,
        tensile_stress_mpa=tensile_stress_mpa,
        min_thread_engagement_mm=min_engagement_mm,
        nut_factor_k=k,
        preload_fraction=pf,
    )


# DIN 6885-A parallel key standard: (d_min_excl, d_max_incl, b_mm, h_mm, t1_shaft_mm, t2_hub_mm)
DIN_6885_KEY_TABLE: tuple[tuple[float, float, float, float, float, float], ...] = (
    (6.0, 8.0, 2.0, 2.0, 1.2, 1.0),
    (8.0, 10.0, 3.0, 3.0, 1.8, 1.4),
    (10.0, 12.0, 4.0, 4.0, 2.5, 1.8),
    (12.0, 17.0, 5.0, 5.0, 3.0, 2.3),
    (17.0, 22.0, 6.0, 6.0, 3.5, 2.8),
    (22.0, 30.0, 8.0, 7.0, 4.0, 3.3),
    (30.0, 38.0, 10.0, 8.0, 5.0, 3.3),
    (38.0, 44.0, 12.0, 8.0, 5.0, 3.3),
    (44.0, 50.0, 14.0, 9.0, 5.5, 3.8),
    (50.0, 58.0, 16.0, 10.0, 6.0, 4.3),
    (58.0, 65.0, 18.0, 11.0, 7.0, 4.4),
    (65.0, 75.0, 20.0, 12.0, 7.5, 4.9),
    (75.0, 85.0, 22.0, 14.0, 9.0, 5.4),
    (85.0, 95.0, 25.0, 14.0, 9.0, 5.4),
    (95.0, 110.0, 28.0, 16.0, 10.0, 6.4),
    (110.0, 130.0, 32.0, 18.0, 11.0, 7.4),
)


def lookup_din_6885_key(shaft_diameter_mm: float) -> tuple[float, float, float, float]:
    """Return ``(b_mm, h_mm, t1_shaft_mm, t2_hub_mm)`` for ``shaft_diameter_mm``."""
    for d_min, d_max, b, h, t1, t2 in DIN_6885_KEY_TABLE:
        if d_min < shaft_diameter_mm <= d_max:
            return (b, h, t1, t2)
    raise ValueError(
        f'shaft_diameter ({shaft_diameter_mm:g} mm) outside DIN 6885 table range (6..130 mm).'
    )


@dataclass(frozen=True)
class ShaftKeyResult:
    """DIN 6885 parallel shaft key sizing result."""

    shaft_diameter_mm: float
    key_width_b_mm: float
    key_height_h_mm: float
    shaft_groove_depth_t1_mm: float
    hub_groove_depth_t2_mm: float
    torque_nm: float
    tangential_force_n: float
    required_length_shear_mm: float
    required_length_bearing_mm: float
    required_length_mm: float
    governing_mode: str  # 'shear' | 'bearing'

    def to_dict(self) -> dict:
        return {
            'shaft_diameter_mm': self.shaft_diameter_mm,
            'key_width_b_mm': self.key_width_b_mm,
            'key_height_h_mm': self.key_height_h_mm,
            'shaft_groove_depth_t1_mm': self.shaft_groove_depth_t1_mm,
            'hub_groove_depth_t2_mm': self.hub_groove_depth_t2_mm,
            'torque_nm': self.torque_nm,
            'tangential_force_n': self.tangential_force_n,
            'required_length_shear_mm': self.required_length_shear_mm,
            'required_length_bearing_mm': self.required_length_bearing_mm,
            'required_length_mm': self.required_length_mm,
            'governing_mode': self.governing_mode,
        }


def design_parallel_key(
    shaft_diameter: pint.Quantity,
    torque_nm: float,
    allowable_shear_mpa: float,
    allowable_bearing_mpa: float,
) -> ShaftKeyResult:
    """Size a DIN 6885 parallel shaft key for shear and bearing/crushing."""
    d_mm = _require_length_mm(shaft_diameter, 'design_parallel_key.shaft_diameter')
    tq = _require_pos_float(torque_nm, 'torque_nm')
    tau_allow = _require_pos_float(allowable_shear_mpa, 'allowable_shear_mpa')
    sig_b_allow = _require_pos_float(allowable_bearing_mpa, 'allowable_bearing_mpa')

    b, h, t1, t2 = lookup_din_6885_key(d_mm)
    # Tangential force at shaft surface: F_t = 2 * T / d_m = 2000 * T_nm / d_mm
    ft_n = (2000.0 * tq) / d_mm
    l_shear = ft_n / (b * tau_allow)
    l_bearing = ft_n / (0.5 * h * sig_b_allow)
    l_req = max(l_shear, l_bearing)
    governing = 'bearing' if l_bearing >= l_shear else 'shear'

    return ShaftKeyResult(
        shaft_diameter_mm=d_mm,
        key_width_b_mm=b,
        key_height_h_mm=h,
        shaft_groove_depth_t1_mm=t1,
        hub_groove_depth_t2_mm=t2,
        torque_nm=tq,
        tangential_force_n=ft_n,
        required_length_shear_mm=l_shear,
        required_length_bearing_mm=l_bearing,
        required_length_mm=l_req,
        governing_mode=governing,
    )
