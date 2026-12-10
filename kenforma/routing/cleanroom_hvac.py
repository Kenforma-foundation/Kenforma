"""ISO 14644 cleanroom HVAC sizing, duct friction, pressure cascade & HEPA SFP.

Pure-Python engineering solver for cleanroom air-change-rate (ACH) sizing,
Darcy-Weisbach duct pressure drop (round & Huebscher equivalent rectangular),
multi-room door-undercut pressure-cascade leakage, HEPA/ULPA filter loading,
and EN 13779 Specific Fan Power (SFP) classification.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from kenforma.units import meter

AIR_DENSITY_STD_KG_M3 = 1.204
AIR_KINEMATIC_VISCOSITY_M2_S = 1.516e-5
M3_S_TO_CFM = 2118.8800032893
STANDARD_HEPA_2X4_AREA_M2 = 0.61 * 1.22


@dataclass(frozen=True)
class IsoClassSpec:
    iso_class: int
    max_particles_0_5um_m3: float
    ach_min: float
    ach_max: float
    ach_default: float
    filter_grade: str
    unidirectional: bool


ISO_14644_SPECS: Dict[int, IsoClassSpec] = {
    1: IsoClassSpec(1, 0.0, 600.0, 900.0, 750.0, "ULPA U17", True),
    2: IsoClassSpec(2, 4.0, 500.0, 750.0, 600.0, "ULPA U16", True),
    3: IsoClassSpec(3, 35.0, 400.0, 600.0, 500.0, "ULPA U15", True),
    4: IsoClassSpec(4, 352.0, 300.0, 500.0, 360.0, "ULPA U15", True),
    5: IsoClassSpec(5, 3520.0, 240.0, 480.0, 300.0, "HEPA H14", True),
    6: IsoClassSpec(6, 35200.0, 70.0, 160.0, 110.0, "HEPA H14", False),
    7: IsoClassSpec(7, 352000.0, 30.0, 70.0, 50.0, "HEPA H13", False),
    8: IsoClassSpec(8, 3520000.0, 10.0, 25.0, 20.0, "HEPA H13", False),
    9: IsoClassSpec(9, 35200000.0, 4.0, 10.0, 6.0, "EPA E11", False),
}

HEPA_EFFICIENCY_MPPS: Dict[str, float] = {
    "EPA E11": 0.95,
    "HEPA H13": 0.9995,
    "HEPA H14": 0.99995,
    "ULPA U15": 0.999995,
    "ULPA U16": 0.9999995,
    "ULPA U17": 0.99999995,
}

SFP_LIMITS_W_PER_M3_S: Tuple[Tuple[str, float], ...] = (
    ("SFP 1", 500.0),
    ("SFP 2", 750.0),
    ("SFP 3", 1250.0),
    ("SFP 4", 2000.0),
    ("SFP 5", 3000.0),
    ("SFP 6", 4500.0),
)


def _to_meters(value: object, name: str) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, "to"):
        raise TypeError(f"{name} must be a pint length Quantity, got {type(value).__name__}")
    val = float(value.to(meter).magnitude)
    if val <= 0.0:
        raise ValueError(f"{name} must be positive, got {val} m")
    return val


def _to_meters_nonneg(value: object, name: str) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, "to"):
        raise TypeError(f"{name} must be a pint length Quantity, got {type(value).__name__}")
    val = float(value.to(meter).magnitude)
    if val < 0.0:
        raise ValueError(f"{name} must be non-negative, got {val} m")
    return val


@dataclass(frozen=True)
class CleanroomSpec:
    name: str
    iso_class: int
    length: object
    width: object
    height: object
    target_ach: Optional[float] = None
    pressure_pa: float = 15.0
    hepa_face_velocity_m_s: float = 0.45


@dataclass(frozen=True)
class CleanroomSizingResult:
    name: str
    iso_class: int
    volume_m3: float
    floor_area_m2: float
    ach: float
    supply_flow_m3_s: float
    supply_flow_cfm: float
    filter_grade: str
    unidirectional: bool
    hepa_face_area_m2: float
    filter_count_2x4: int
    ach_in_iso_band: bool


@dataclass(frozen=True)
class DuctSegment:
    name: str
    length: object
    flow_m3_s: float
    diameter: Optional[object] = None
    width: Optional[object] = None
    height: Optional[object] = None
    roughness: Optional[object] = None
    k_fittings: float = 0.0


@dataclass(frozen=True)
class DuctDropResult:
    name: str
    hydraulic_diameter_m: float
    area_m2: float
    velocity_m_s: float
    reynolds: float
    friction_factor: float
    straight_dp_pa: float
    fitting_dp_pa: float
    total_dp_pa: float


@dataclass(frozen=True)
class PressureDoor:
    from_room: str
    to_room: str
    door_width: object
    undercut_height: object
    delta_p_pa: float
    discharge_coeff: float = 0.65
    perimeter_gap_area_m2: float = 0.0


@dataclass(frozen=True)
class DoorLeakageResult:
    from_room: str
    to_room: str
    delta_p_pa: float
    effective_area_m2: float
    leakage_flow_m3_s: float
    leakage_flow_cfm: float
    cascade_compliant: bool


@dataclass(frozen=True)
class HepaFilterBank:
    grade: str = "HEPA H14"
    clean_dp_pa: float = 120.0
    dirty_dp_pa: float = 250.0
    loading_fraction: float = 0.5
    prefilter_dp_pa: float = 80.0
    coil_and_ahu_dp_pa: float = 220.0


@dataclass(frozen=True)
class FanPowerResult:
    total_flow_m3_s: float
    total_static_pa: float
    hepa_dp_pa: float
    duct_dp_pa: float
    fan_efficiency: float
    motor_efficiency: float
    shaft_power_w: float
    electrical_power_w: float
    sfp_w_per_m3_s: float
    sfp_class: str
    annual_kwh: float


@dataclass(frozen=True)
class CleanroomHvacReport:
    rooms: Tuple[CleanroomSizingResult, ...]
    ducts: Tuple[DuctDropResult, ...]
    doors: Tuple[DoorLeakageResult, ...]
    fan: FanPowerResult
    total_supply_m3_s: float
    total_cascade_leakage_m3_s: float
    all_cascades_compliant: bool
    warnings: Tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> Dict[str, object]:
        return {
            "total_supply_m3_s": round(self.total_supply_m3_s, 4),
            "total_cascade_leakage_m3_s": round(self.total_cascade_leakage_m3_s, 4),
            "all_cascades_compliant": self.all_cascades_compliant,
            "sfp_w_per_m3_s": round(self.fan.sfp_w_per_m3_s, 2),
            "sfp_class": self.fan.sfp_class,
            "electrical_power_w": round(self.fan.electrical_power_w, 2),
            "rooms": [r.name for r in self.rooms],
            "warnings": list(self.warnings),
        }


def size_cleanroom(spec: CleanroomSpec) -> CleanroomSizingResult:
    if spec.iso_class not in ISO_14644_SPECS:
        raise ValueError(f"iso_class must be 1..9, got {spec.iso_class}")
    iso = ISO_14644_SPECS[spec.iso_class]
    length_m = _to_meters(spec.length, "length")
    width_m = _to_meters(spec.width, "width")
    height_m = _to_meters(spec.height, "height")
    if spec.hepa_face_velocity_m_s <= 0.0:
        raise ValueError("hepa_face_velocity_m_s must be positive")

    ach = iso.ach_default if spec.target_ach is None else float(spec.target_ach)
    if ach <= 0.0:
        raise ValueError("target_ach must be positive")

    area_m2 = length_m * width_m
    vol_m3 = area_m2 * height_m
    flow_m3_s = (vol_m3 * ach) / 3600.0
    face_area_m2 = flow_m3_s / spec.hepa_face_velocity_m_s
    filter_count = max(1, math.ceil(face_area_m2 / STANDARD_HEPA_2X4_AREA_M2))
    in_band = iso.ach_min <= ach <= iso.ach_max

    return CleanroomSizingResult(
        name=spec.name,
        iso_class=spec.iso_class,
        volume_m3=vol_m3,
        floor_area_m2=area_m2,
        ach=ach,
        supply_flow_m3_s=flow_m3_s,
        supply_flow_cfm=flow_m3_s * M3_S_TO_CFM,
        filter_grade=iso.filter_grade,
        unidirectional=iso.unidirectional,
        hepa_face_area_m2=face_area_m2,
        filter_count_2x4=filter_count,
        ach_in_iso_band=in_band,
    )


def swamee_jain_friction(reynolds: float, rel_roughness: float) -> float:
    if reynolds <= 0.0:
        raise ValueError("reynolds must be positive")
    if reynolds < 2300.0:
        return 64.0 / reynolds
    term = (rel_roughness / 3.7) + (5.74 / (reynolds ** 0.9))
    return 0.25 / (math.log10(term) ** 2)


def compute_duct_drop(
    seg: DuctSegment,
    air_density: float = AIR_DENSITY_STD_KG_M3,
    kinematic_viscosity: float = AIR_KINEMATIC_VISCOSITY_M2_S,
) -> DuctDropResult:
    length_m = _to_meters(seg.length, "length")
    if seg.flow_m3_s <= 0.0:
        raise ValueError("flow_m3_s must be positive")
    if seg.k_fittings < 0.0:
        raise ValueError("k_fittings must be non-negative")

    if seg.diameter is not None:
        d_h = _to_meters(seg.diameter, "diameter")
        area = 0.25 * math.pi * d_h * d_h
    elif seg.width is not None and seg.height is not None:
        w = _to_meters(seg.width, "width")
        h = _to_meters(seg.height, "height")
        area = w * h
        d_h = 1.30 * ((w * h) ** 0.625) / ((w + h) ** 0.25)
    else:
        raise ValueError("DuctSegment requires either diameter or (width and height)")

    eps_m = 0.00009 if seg.roughness is None else _to_meters_nonneg(seg.roughness, "roughness")
    vel = seg.flow_m3_s / area
    re = (vel * d_h) / kinematic_viscosity
    f_d = swamee_jain_friction(re, eps_m / d_h)
    dyn_p = 0.5 * air_density * vel * vel
    dp_straight = f_d * (length_m / d_h) * dyn_p
    dp_fittings = seg.k_fittings * dyn_p
    return DuctDropResult(
        name=seg.name,
        hydraulic_diameter_m=d_h,
        area_m2=area,
        velocity_m_s=vel,
        reynolds=re,
        friction_factor=f_d,
        straight_dp_pa=dp_straight,
        fitting_dp_pa=dp_fittings,
        total_dp_pa=dp_straight + dp_fittings,
    )


def compute_door_leakage(
    door: PressureDoor,
    min_cascade_pa: float = 10.0,
    air_density: float = AIR_DENSITY_STD_KG_M3,
) -> DoorLeakageResult:
    w_m = _to_meters(door.door_width, "door_width")
    u_m = _to_meters(door.undercut_height, "undercut_height")
    if not (0.0 < door.discharge_coeff <= 1.0):
        raise ValueError("discharge_coeff must be in (0, 1]")
    if door.perimeter_gap_area_m2 < 0.0:
        raise ValueError("perimeter_gap_area_m2 must be non-negative")

    eff_area = w_m * u_m + door.perimeter_gap_area_m2
    sign = 1.0 if door.delta_p_pa >= 0.0 else -1.0
    flow = sign * door.discharge_coeff * eff_area * math.sqrt(2.0 * abs(door.delta_p_pa) / air_density)
    return DoorLeakageResult(
        from_room=door.from_room,
        to_room=door.to_room,
        delta_p_pa=door.delta_p_pa,
        effective_area_m2=eff_area,
        leakage_flow_m3_s=flow,
        leakage_flow_cfm=flow * M3_S_TO_CFM,
        cascade_compliant=door.delta_p_pa >= min_cascade_pa,
    )


def classify_sfp(sfp_w_per_m3_s: float) -> str:
    for label, limit in SFP_LIMITS_W_PER_M3_S:
        if sfp_w_per_m3_s <= limit:
            return label
    return "SFP 7"


def compute_hepa_dp(bank: HepaFilterBank) -> float:
    if not (0.0 <= bank.loading_fraction <= 1.0):
        raise ValueError("loading_fraction must be in [0, 1]")
    if bank.clean_dp_pa < 0.0 or bank.dirty_dp_pa < bank.clean_dp_pa:
        raise ValueError("dirty_dp_pa must be >= clean_dp_pa >= 0")
    return bank.clean_dp_pa + bank.loading_fraction * (bank.dirty_dp_pa - bank.clean_dp_pa)


def evaluate_cleanroom_hvac(
    rooms: Sequence[CleanroomSpec],
    ducts: Sequence[DuctSegment],
    doors: Sequence[PressureDoor] = (),
    hepa_bank: Optional[HepaFilterBank] = None,
    fan_efficiency: float = 0.72,
    motor_efficiency: float = 0.92,
    min_cascade_pa: float = 10.0,
    operating_hours_per_year: float = 8760.0,
) -> CleanroomHvacReport:
    if not rooms:
        raise ValueError("At least one CleanroomSpec is required")
    if not (0.0 < fan_efficiency <= 1.0) or not (0.0 < motor_efficiency <= 1.0):
        raise ValueError("fan_efficiency and motor_efficiency must be in (0, 1]")

    bank = hepa_bank or HepaFilterBank()
    room_results = tuple(size_cleanroom(r) for r in rooms)
    duct_results = tuple(compute_duct_drop(d) for d in ducts)
    door_results = tuple(compute_door_leakage(dr, min_cascade_pa=min_cascade_pa) for dr in doors)

    total_supply = sum(r.supply_flow_m3_s for r in room_results)
    total_leakage = sum(max(0.0, d.leakage_flow_m3_s) for d in door_results)
    duct_dp = sum(d.total_dp_pa for d in duct_results)
    hepa_dp = compute_hepa_dp(bank)
    total_static_pa = duct_dp + hepa_dp + bank.prefilter_dp_pa + bank.coil_and_ahu_dp_pa

    shaft_w = (total_supply * total_static_pa) / fan_efficiency
    elec_w = shaft_w / motor_efficiency
    sfp = elec_w / total_supply
    annual_kwh = (elec_w / 1000.0) * operating_hours_per_year

    fan = FanPowerResult(
        total_flow_m3_s=total_supply,
        total_static_pa=total_static_pa,
        hepa_dp_pa=hepa_dp,
        duct_dp_pa=duct_dp,
        fan_efficiency=fan_efficiency,
        motor_efficiency=motor_efficiency,
        shaft_power_w=shaft_w,
        electrical_power_w=elec_w,
        sfp_w_per_m3_s=sfp,
        sfp_class=classify_sfp(sfp),
        annual_kwh=annual_kwh,
    )

    warnings: List[str] = []
    for r in room_results:
        if not r.ach_in_iso_band:
            warnings.append(f"Room {r.name!r} ACH={r.ach:.1f} outside ISO {r.iso_class} recommended band")
    for d in duct_results:
        if d.velocity_m_s > 10.0:
            warnings.append(f"Duct {d.name!r} velocity {d.velocity_m_s:.1f} m/s exceeds 10 m/s acoustic limit")
    for dr in door_results:
        if not dr.cascade_compliant:
            warnings.append(f"Door {dr.from_room}->{dr.to_room} dP={dr.delta_p_pa:.1f} Pa < {min_cascade_pa:.1f} Pa")

    return CleanroomHvacReport(
        rooms=room_results,
        ducts=duct_results,
        doors=door_results,
        fan=fan,
        total_supply_m3_s=total_supply,
        total_cascade_leakage_m3_s=total_leakage,
        all_cascades_compliant=all(d.cascade_compliant for d in door_results),
        warnings=tuple(warnings),
    )
