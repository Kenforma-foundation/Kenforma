"""Routing v9: ISO Cleanroom HEPA Filtration, Fan-Affinity Laws & Acoustic Power.

Pure Python + NumPy cleanroom HVAC & fan engineering engine:
- ISO 14644-1 Class 5-8 cleanroom ACH & volumetric airflow sizing
- EN 1822 HEPA/ULPA clean-vs-loaded pressure-drop curve, module count,
  face-velocity & ceiling-coverage checks
- Fan affinity laws (Q ~ N, dP ~ rho*N^2, P ~ rho*N^3), brake shaft power,
  VFD annual energy/cost savings, and ASHRAE fan sound-power level L_w (dB)

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

from kenforma.units import meter

_M3S_TO_CFM = 2118.880003
_PA_TO_INWG = 1.0 / 248.84


def _length_m(value: Any, name: str) -> float:
    """Validate a Pint length Quantity and return its magnitude in meters."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_m = float(value.to(meter).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_m) or val_m <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 m, got {val_m}.')
    return val_m


@dataclass(frozen=True)
class ISOCleanroomClass:
    """ISO 14644-1 cleanroom airflow & cleanliness target."""

    iso_class: int
    recommended_ach: float
    min_ach: float
    max_particles_0p5um_m3: int
    default_filter: str
    target_face_velocity_m_s: float = 0.45


@dataclass(frozen=True)
class FilterMediaSpec:
    """HEPA/ULPA filter pressure-drop and efficiency preset."""

    grade: str
    mpps_efficiency_pct: float
    rated_face_velocity_m_s: float
    clean_dp_pa: float
    final_dp_pa: float


ISO_CLEANROOM_CLASSES: dict[int, ISOCleanroomClass] = {
    5: ISOCleanroomClass(5, 300.0, 240.0, 3520, 'ulpa_u15'),
    6: ISOCleanroomClass(6, 110.0, 70.0, 35200, 'hepa_h14'),
    7: ISOCleanroomClass(7, 45.0, 30.0, 352000, 'hepa_h13'),
    8: ISOCleanroomClass(8, 20.0, 15.0, 3520000, 'hepa_h13'),
}

FILTER_MEDIA_PRESETS: dict[str, FilterMediaSpec] = {
    'hepa_h13': FilterMediaSpec('HEPA H13', 99.95, 0.45, 120.0, 300.0),
    'hepa_h14': FilterMediaSpec('HEPA H14', 99.995, 0.45, 140.0, 350.0),
    'ulpa_u15': FilterMediaSpec('ULPA U15', 99.9995, 0.45, 170.0, 420.0),
    'ulpa_u16': FilterMediaSpec('ULPA U16', 99.99995, 0.45, 200.0, 480.0),
}

ASHRAE_FAN_KW_DB: dict[str, float] = {
    'airfoil': 32.0,
    'backward_curved': 35.0,
    'forward_curved': 40.0,
    'vaneaxial': 42.0,
}


@dataclass(frozen=True)
class CleanroomHEPAResult:
    """ISO cleanroom airflow, HEPA/ULPA bank sizing & pressure-drop audit."""

    iso_class: int
    filter_grade: str
    room_volume_m3: float
    floor_area_m2: float
    ach: float
    airflow_m3_s: float
    airflow_cfm: float
    filter_module_count: int
    total_filter_area_m2: float
    ceiling_coverage_fraction: float
    face_velocity_m_s: float
    clean_filter_dp_pa: float
    final_filter_dp_pa: float
    operating_filter_dp_pa: float
    total_system_dp_pa: float
    fan_shaft_power_w: float
    electrical_power_w: float
    loading_curve_dp_pa: tuple[float, ...]
    meets_iso_ach: bool
    face_velocity_ok: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['loading_curve_dp_pa'] = list(self.loading_curve_dp_pa)
        data['warnings'] = list(self.warnings)
        return data


@dataclass(frozen=True)
class FanAffinityAcousticResult:
    """Fan affinity law scaling, VFD energy savings & ASHRAE sound power."""

    fan_type: str
    speed_ratio: float
    density_ratio: float
    q1_m3_s: float
    q2_m3_s: float
    dp1_pa: float
    dp2_pa: float
    shaft_power_1_w: float
    shaft_power_2_w: float
    electrical_power_1_w: float
    electrical_power_2_w: float
    power_reduction_pct: float
    annual_kwh_saved: float
    annual_cost_saved_usd: float
    sound_power_1_db: float
    sound_power_2_db: float
    sound_power_delta_db: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


def size_cleanroom_hepa_system(
    room_length: Any,
    room_width: Any,
    room_height: Any,
    *,
    iso_class: int = 7,
    ach: float | None = None,
    filter_grade: str | None = None,
    filter_module_width: Any = 0.61 * meter,
    filter_module_length: Any = 1.22 * meter,
    filter_module_count: int | None = None,
    loading_fraction: float = 0.5,
    system_duct_dp_pa: float = 250.0,
    fan_efficiency: float = 0.72,
    motor_efficiency: float = 0.92,
) -> CleanroomHEPAResult:
    """Size ISO Class 5-8 cleanroom airflow, HEPA/ULPA bank & fan power."""
    if iso_class not in ISO_CLEANROOM_CLASSES:
        raise ValueError(f'iso_class must be one of {sorted(ISO_CLEANROOM_CLASSES)}, got {iso_class!r}.')
    iso = ISO_CLEANROOM_CLASSES[iso_class]

    rl = _length_m(room_length, 'room_length')
    rw = _length_m(room_width, 'room_width')
    rh = _length_m(room_height, 'room_height')
    mw = _length_m(filter_module_width, 'filter_module_width')
    ml = _length_m(filter_module_length, 'filter_module_length')

    ach_val = iso.recommended_ach if ach is None else float(ach)
    if not math.isfinite(ach_val) or ach_val <= 0.0:
        raise ValueError(f'ach must be finite and > 0, got {ach_val}.')

    f_key = (iso.default_filter if filter_grade is None else filter_grade).strip().lower()
    if f_key not in FILTER_MEDIA_PRESETS:
        raise ValueError(f'Unknown filter_grade {filter_grade!r}. Available: {sorted(FILTER_MEDIA_PRESETS)}.')
    fmedia = FILTER_MEDIA_PRESETS[f_key]

    load_f = float(loading_fraction)
    duct_dp = float(system_duct_dp_pa)
    eta_f, eta_m = float(fan_efficiency), float(motor_efficiency)
    if not math.isfinite(load_f) or not (0.0 <= load_f <= 1.0):
        raise ValueError(f'loading_fraction must be in [0, 1], got {load_f}.')
    if not math.isfinite(duct_dp) or duct_dp < 0.0:
        raise ValueError(f'system_duct_dp_pa must be >= 0, got {duct_dp}.')
    if not (0.0 < eta_f <= 1.0 and 0.0 < eta_m <= 1.0):
        raise ValueError('fan_efficiency and motor_efficiency must be in (0, 1].')

    floor_area = rl * rw
    vol_m3 = floor_area * rh
    q_m3_s = (vol_m3 * ach_val) / 3600.0
    q_cfm = q_m3_s * _M3S_TO_CFM

    mod_area = mw * ml
    if filter_module_count is None:
        n_mod = max(1, int(math.ceil(q_m3_s / (mod_area * iso.target_face_velocity_m_s))))
    else:
        if not isinstance(filter_module_count, int) or isinstance(filter_module_count, bool) or filter_module_count < 1:
            raise ValueError(f'filter_module_count must be an int >= 1, got {filter_module_count!r}.')
        n_mod = filter_module_count

    total_filter_area = n_mod * mod_area
    coverage = total_filter_area / floor_area
    v_face = q_m3_s / total_filter_area

    v_ratio = v_face / fmedia.rated_face_velocity_m_s
    dp_clean = fmedia.clean_dp_pa * v_ratio
    dp_final = fmedia.final_dp_pa * v_ratio
    dp_op = dp_clean + load_f * (dp_final - dp_clean)
    dp_total = duct_dp + dp_op

    # 5-point clean-to-loaded pressure drop curve (0%, 25%, 50%, 75%, 100%)
    curve_fracs = np.linspace(0.0, 1.0, 5)
    curve_dp = tuple(float(dp_clean + f * (dp_final - dp_clean)) for f in curve_fracs)

    shaft_w = (q_m3_s * dp_total) / eta_f
    elec_w = shaft_w / eta_m

    meets_ach = ach_val >= iso.min_ach
    v_ok = v_face <= 0.55
    warnings: list[str] = []
    if not meets_ach:
        warnings.append(f'ACH ({ach_val:.1f}) below ISO Class {iso_class} minimum ({iso.min_ach:.1f}).')
    if not v_ok:
        warnings.append(f'Filter face velocity ({v_face:.2f} m/s > 0.55 m/s) risks turbulence / bypass.')
    if coverage > 1.0:
        warnings.append(f'Filter bank area exceeds ceiling area (coverage={coverage * 100.0:.1f}%).')

    return CleanroomHEPAResult(
        iso_class=iso_class,
        filter_grade=fmedia.grade,
        room_volume_m3=vol_m3,
        floor_area_m2=floor_area,
        ach=ach_val,
        airflow_m3_s=q_m3_s,
        airflow_cfm=q_cfm,
        filter_module_count=n_mod,
        total_filter_area_m2=total_filter_area,
        ceiling_coverage_fraction=coverage,
        face_velocity_m_s=v_face,
        clean_filter_dp_pa=dp_clean,
        final_filter_dp_pa=dp_final,
        operating_filter_dp_pa=dp_op,
        total_system_dp_pa=dp_total,
        fan_shaft_power_w=shaft_w,
        electrical_power_w=elec_w,
        loading_curve_dp_pa=curve_dp,
        meets_iso_ach=meets_ach,
        face_velocity_ok=v_ok,
        warnings=tuple(warnings),
    )


def analyze_fan_affinity_and_acoustics(
    q1_m3_s: float,
    dp1_pa: float,
    rpm1: float,
    rpm2: float,
    *,
    rho1_kg_m3: float = 1.2,
    rho2_kg_m3: float = 1.2,
    fan_efficiency: float = 0.72,
    motor_efficiency: float = 0.92,
    vfd_efficiency: float = 0.96,
    operating_hours_per_year: float = 8760.0,
    electricity_rate_usd_kwh: float = 0.12,
    fan_type: str = 'backward_curved',
) -> FanAffinityAcousticResult:
    """Apply fan affinity laws, compute VFD energy savings & ASHRAE sound power."""
    q1, dp1 = float(q1_m3_s), float(dp1_pa)
    n1, n2 = float(rpm1), float(rpm2)
    r1, r2 = float(rho1_kg_m3), float(rho2_kg_m3)
    eta_f, eta_m, eta_vfd = float(fan_efficiency), float(motor_efficiency), float(vfd_efficiency)
    hrs, rate = float(operating_hours_per_year), float(electricity_rate_usd_kwh)

    for nm, val in (
        ('q1_m3_s', q1), ('dp1_pa', dp1), ('rpm1', n1), ('rpm2', n2),
        ('rho1_kg_m3', r1), ('rho2_kg_m3', r2),
    ):
        if not math.isfinite(val) or val <= 0.0:
            raise ValueError(f'{nm} must be finite and > 0, got {val}.')
    if not (0.0 < eta_f <= 1.0 and 0.0 < eta_m <= 1.0 and 0.0 < eta_vfd <= 1.0):
        raise ValueError('fan_efficiency, motor_efficiency, and vfd_efficiency must be in (0, 1].')
    if not (math.isfinite(hrs) and hrs >= 0.0 and math.isfinite(rate) and rate >= 0.0):
        raise ValueError('operating_hours_per_year and electricity_rate_usd_kwh must be >= 0.')

    ft_key = fan_type.strip().lower()
    if ft_key not in ASHRAE_FAN_KW_DB:
        raise ValueError(f'Unknown fan_type {fan_type!r}. Available: {sorted(ASHRAE_FAN_KW_DB)}.')
    kw_db = ASHRAE_FAN_KW_DB[ft_key]

    r_n = n2 / n1
    r_rho = r2 / r1
    q2 = q1 * r_n
    dp2 = dp1 * r_rho * (r_n ** 2)

    p_shaft_1 = (q1 * dp1) / eta_f
    p_shaft_2 = p_shaft_1 * r_rho * (r_n ** 3)
    p_elec_1 = p_shaft_1 / eta_m
    p_elec_2 = p_shaft_2 / (eta_m * eta_vfd)

    kwh_saved = ((p_elec_1 - p_elec_2) / 1000.0) * hrs
    cost_saved = kwh_saved * rate
    red_pct = ((p_elec_1 - p_elec_2) / p_elec_1) * 100.0

    # ASHRAE overall sound power L_w = K_w + 10*log10(Q_cfm) + 20*log10(dP_inwg)
    lw1 = kw_db + 10.0 * math.log10(q1 * _M3S_TO_CFM) + 20.0 * math.log10(dp1 * _PA_TO_INWG)
    lw2 = kw_db + 10.0 * math.log10(q2 * _M3S_TO_CFM) + 20.0 * math.log10(dp2 * _PA_TO_INWG)

    warnings: list[str] = []
    if lw2 > 95.0:
        warnings.append(f'High fan sound power ({lw2:.1f} dB > 95 dB); add duct silencer / acoustic lining.')
    if r_n < 0.3:
        warnings.append(f'Low VFD turndown ratio ({r_n:.2f} < 0.30); verify motor cooling & stall margin.')

    return FanAffinityAcousticResult(
        fan_type=ft_key,
        speed_ratio=r_n,
        density_ratio=r_rho,
        q1_m3_s=q1,
        q2_m3_s=q2,
        dp1_pa=dp1,
        dp2_pa=dp2,
        shaft_power_1_w=p_shaft_1,
        shaft_power_2_w=p_shaft_2,
        electrical_power_1_w=p_elec_1,
        electrical_power_2_w=p_elec_2,
        power_reduction_pct=red_pct,
        annual_kwh_saved=kwh_saved,
        annual_cost_saved_usd=cost_saved,
        sound_power_1_db=lw1,
        sound_power_2_db=lw2,
        sound_power_delta_db=lw2 - lw1,
        warnings=tuple(warnings),
    )
