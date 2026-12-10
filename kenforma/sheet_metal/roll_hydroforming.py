"""Sheet-Metal Roll-Forming Flower Progression & Tube Hydroforming Process Window.

Pure Python + NumPy (zero OCC, PyQt6, or OpenGL imports at module load time):
- :class:`FormingAlloySpec` & :data:`FORMING_ALLOY_PRESETS`:
  curated sheet/tube forming alloys (mild steel, HSLA 350, 304 stainless,
  5052-H32, 6061-T6).
- :class:`RollFormingStation`, :class:`RollFormingResult`, &
  :func:`design_roll_forming_flower`:
  Halmos minimum forming length, station count, smooth angle progression,
  3D helical longitudinal edge membrane strain vs. material yield strain
  (edge-buckling / oil-canning audit), and Gardiner springback overbend angle.
- :class:`TubeHydroformingResult` & :func:`analyze_tube_hydroforming`:
  initial yield internal pressure, bursting pressure, axial wrinkling force
  boundary, Koç/Altan corner-fill calibration pressure vs. corner radius,
  and die clamping force / metric tonnage.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from kenforma.units import mm

_KN_PER_METRIC_TON = 9.80665


@dataclass(frozen=True)
class FormingAlloySpec:
    """Elastic-plastic sheet/tube forming material properties."""

    name: str
    e_mpa: float
    yield_mpa: float
    uts_mpa: float
    n_strain_hardening: float

    def __post_init__(self) -> None:
        for attr in ('e_mpa', 'yield_mpa', 'uts_mpa', 'n_strain_hardening'):
            val = getattr(self, attr)
            if not math.isfinite(val) or val <= 0.0:
                raise ValueError(f'FormingAlloySpec.{attr} must be positive and finite.')
        if self.yield_mpa >= self.uts_mpa:
            raise ValueError('FormingAlloySpec requires yield_mpa < uts_mpa.')


FORMING_ALLOY_PRESETS: dict[str, FormingAlloySpec] = {
    'steel_mild_1018': FormingAlloySpec(
        name='steel_mild_1018',
        e_mpa=205_000.0,
        yield_mpa=250.0,
        uts_mpa=440.0,
        n_strain_hardening=0.22,
    ),
    'hsla_350': FormingAlloySpec(
        name='hsla_350',
        e_mpa=205_000.0,
        yield_mpa=350.0,
        uts_mpa=480.0,
        n_strain_hardening=0.16,
    ),
    'stainless_304': FormingAlloySpec(
        name='stainless_304',
        e_mpa=193_000.0,
        yield_mpa=290.0,
        uts_mpa=580.0,
        n_strain_hardening=0.35,
    ),
    'aluminum_5052_h32': FormingAlloySpec(
        name='aluminum_5052_h32',
        e_mpa=70_300.0,
        yield_mpa=193.0,
        uts_mpa=228.0,
        n_strain_hardening=0.13,
    ),
    'aluminum_6061_t6': FormingAlloySpec(
        name='aluminum_6061_t6',
        e_mpa=68_900.0,
        yield_mpa=276.0,
        uts_mpa=310.0,
        n_strain_hardening=0.08,
    ),
}


def _require_length_mm(value: Any, name: str) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{name} must be a Pint length Quantity (e.g. 2.0 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must have length dimensionality, got {value!r}.') from exc
    if not math.isfinite(val_mm) or val_mm <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val_mm!r} mm.')
    return val_mm


def _require_positive_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f'{name} must be a positive number, got {type(value).__name__}.')
    val = float(value)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val!r}.')
    return val


def _resolve_alloy(material: str | FormingAlloySpec) -> FormingAlloySpec:
    if isinstance(material, FormingAlloySpec):
        return material
    key = str(material).strip().lower()
    if key not in FORMING_ALLOY_PRESETS:
        known = ', '.join(sorted(FORMING_ALLOY_PRESETS))
        raise ValueError(f'Unknown forming alloy {material!r}. Known: {known}.')
    return FORMING_ALLOY_PRESETS[key]


@dataclass(frozen=True)
class RollFormingStation:
    """One stand in a roll-forming flower progression."""

    station_index: int
    bend_angle_deg: float
    delta_angle_deg: float
    edge_membrane_strain: float


@dataclass(frozen=True)
class RollFormingResult:
    """Roll-forming flower-diagram progression, edge-buckling, and springback."""

    material: str
    leg_height_mm: float
    thickness_mm: float
    bend_radius_mm: float
    final_angle_deg: float
    station_pitch_mm: float
    forming_angle_deg: float
    min_forming_length_mm: float
    n_stations: int
    stations: tuple[RollFormingStation, ...]
    max_edge_membrane_strain: float
    material_yield_strain: float
    edge_buckling_safe: bool
    springback_factor: float
    springback_overbend_deg: float
    recommended_die_angle_deg: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'leg_height_mm': self.leg_height_mm,
            'thickness_mm': self.thickness_mm,
            'bend_radius_mm': self.bend_radius_mm,
            'final_angle_deg': self.final_angle_deg,
            'station_pitch_mm': self.station_pitch_mm,
            'forming_angle_deg': self.forming_angle_deg,
            'min_forming_length_mm': self.min_forming_length_mm,
            'n_stations': self.n_stations,
            'stations': [
                {
                    'station_index': st.station_index,
                    'bend_angle_deg': st.bend_angle_deg,
                    'delta_angle_deg': st.delta_angle_deg,
                    'edge_membrane_strain': st.edge_membrane_strain,
                }
                for st in self.stations
            ],
            'max_edge_membrane_strain': self.max_edge_membrane_strain,
            'material_yield_strain': self.material_yield_strain,
            'edge_buckling_safe': self.edge_buckling_safe,
            'springback_factor': self.springback_factor,
            'springback_overbend_deg': self.springback_overbend_deg,
            'recommended_die_angle_deg': self.recommended_die_angle_deg,
            'warnings': list(self.warnings),
        }


def design_roll_forming_flower(
    leg_height: Any,
    thickness: Any,
    bend_radius: Any,
    final_angle_deg: float,
    station_pitch: Any,
    *,
    material: str | FormingAlloySpec = 'steel_mild_1018',
    forming_angle_deg: float = 1.25,
    n_stations_override: int | None = None,
) -> RollFormingResult:
    """Design a roll-forming flower progression and audit edge buckling."""
    h_mm = _require_length_mm(leg_height, 'leg_height')
    t_mm = _require_length_mm(thickness, 'thickness')
    r_mm = _require_length_mm(bend_radius, 'bend_radius')
    pitch_mm = _require_length_mm(station_pitch, 'station_pitch')
    theta_final = _require_positive_float(final_angle_deg, 'final_angle_deg')
    if theta_final > 180.0:
        raise ValueError(f'final_angle_deg must be <= 180, got {theta_final}.')
    alpha_deg = _require_positive_float(forming_angle_deg, 'forming_angle_deg')
    if alpha_deg >= 45.0:
        raise ValueError(f'forming_angle_deg must be < 45 deg, got {alpha_deg}.')
    mat = _resolve_alloy(material)

    # Halmos minimum forming length based on vertical leg rise
    theta_rad = math.radians(theta_final)
    vertical_rise = h_mm * math.sin(theta_rad) if theta_final <= 90.0 else h_mm
    l_min_mm = vertical_rise / math.tan(math.radians(alpha_deg))

    if n_stations_override is not None:
        if isinstance(n_stations_override, bool) or not isinstance(n_stations_override, int) or n_stations_override < 2:
            raise ValueError(f'n_stations_override must be an integer >= 2, got {n_stations_override!r}.')
        n_stations = n_stations_override
    else:
        n_stations = max(2, int(math.ceil(l_min_mm / pitch_mm)))

    # Smooth sine-eased flower progression 0 -> theta_final
    stations: list[RollFormingStation] = []
    prev_rad = 0.0
    max_strain = 0.0
    for idx in range(1, n_stations + 1):
        u = idx / n_stations
        eased = 0.5 * (1.0 - math.cos(math.pi * u))
        cur_deg = theta_final * eased
        cur_rad = math.radians(cur_deg)
        dy = h_mm * (math.cos(cur_rad) - math.cos(prev_rad))
        dz = h_mm * (math.sin(cur_rad) - math.sin(prev_rad))
        edge_len = math.sqrt(pitch_mm * pitch_mm + dy * dy + dz * dz)
        eps_long = (edge_len - pitch_mm) / pitch_mm
        max_strain = max(max_strain, eps_long)
        stations.append(RollFormingStation(
            station_index=idx,
            bend_angle_deg=cur_deg,
            delta_angle_deg=cur_deg - math.degrees(prev_rad),
            edge_membrane_strain=eps_long,
        ))
        prev_rad = cur_rad

    yield_strain = mat.yield_mpa / mat.e_mpa
    edge_safe = max_strain <= yield_strain

    # Gardiner springback factor K_s = 1 - 3*(R*Sy/(E*t)) + 4*(R*Sy/(E*t))^3
    ratio = (r_mm * mat.yield_mpa) / (mat.e_mpa * t_mm)
    k_s = 1.0 - 3.0 * ratio + 4.0 * (ratio ** 3)
    k_s = max(0.5, min(1.0, k_s))
    die_angle_deg = theta_final / k_s
    overbend_deg = die_angle_deg - theta_final

    warnings_list: list[str] = []
    if not edge_safe:
        warnings_list.append(
            f'Max longitudinal edge strain {max_strain:.5f} exceeds yield strain '
            f'{yield_strain:.5f}: edge-buckling / oil-canning risk; add stations or increase pitch.'
        )

    return RollFormingResult(
        material=mat.name,
        leg_height_mm=h_mm,
        thickness_mm=t_mm,
        bend_radius_mm=r_mm,
        final_angle_deg=theta_final,
        station_pitch_mm=pitch_mm,
        forming_angle_deg=alpha_deg,
        min_forming_length_mm=l_min_mm,
        n_stations=n_stations,
        stations=tuple(stations),
        max_edge_membrane_strain=max_strain,
        material_yield_strain=yield_strain,
        edge_buckling_safe=edge_safe,
        springback_factor=k_s,
        springback_overbend_deg=overbend_deg,
        recommended_die_angle_deg=die_angle_deg,
        warnings=tuple(warnings_list),
    )


@dataclass(frozen=True)
class TubeHydroformingResult:
    """Tube hydroforming pressure window, wrinkling load, and clamp tonnage."""

    material: str
    outer_diameter_mm: float
    wall_thickness_mm: float
    tube_length_mm: float
    target_corner_radius_mm: float
    yield_pressure_mpa: float
    burst_pressure_mpa: float
    corner_fill_pressure_mpa: float
    wrinkling_axial_force_kn: float
    corner_fill_feasible: bool
    clamping_force_kn: float
    clamping_tonnes: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'outer_diameter_mm': self.outer_diameter_mm,
            'wall_thickness_mm': self.wall_thickness_mm,
            'tube_length_mm': self.tube_length_mm,
            'target_corner_radius_mm': self.target_corner_radius_mm,
            'yield_pressure_mpa': self.yield_pressure_mpa,
            'burst_pressure_mpa': self.burst_pressure_mpa,
            'corner_fill_pressure_mpa': self.corner_fill_pressure_mpa,
            'wrinkling_axial_force_kn': self.wrinkling_axial_force_kn,
            'corner_fill_feasible': self.corner_fill_feasible,
            'clamping_force_kn': self.clamping_force_kn,
            'clamping_tonnes': self.clamping_tonnes,
            'warnings': list(self.warnings),
        }


def analyze_tube_hydroforming(
    outer_diameter: Any,
    wall_thickness: Any,
    tube_length: Any,
    target_corner_radius: Any,
    *,
    material: str | FormingAlloySpec = 'steel_mild_1018',
    die_projected_area_mm2: float | None = None,
    safety_factor_clamp: float = 1.25,
) -> TubeHydroformingResult:
    """Evaluate tube hydroforming pressure window, wrinkling force, and clamp tonnage."""
    od_mm = _require_length_mm(outer_diameter, 'outer_diameter')
    t_mm = _require_length_mm(wall_thickness, 'wall_thickness')
    l_mm = _require_length_mm(tube_length, 'tube_length')
    rc_mm = _require_length_mm(target_corner_radius, 'target_corner_radius')
    sf_clamp = _require_positive_float(safety_factor_clamp, 'safety_factor_clamp')
    mat = _resolve_alloy(material)

    if 2.0 * t_mm >= od_mm:
        raise ValueError(
            f'2 * wall_thickness ({2.0 * t_mm:.3f} mm) must be < outer_diameter ({od_mm:.3f} mm).'
        )
    if rc_mm <= t_mm:
        raise ValueError(
            f'target_corner_radius ({rc_mm:.3f} mm) must exceed wall_thickness ({t_mm:.3f} mm).'
        )

    d_mean = od_mm - t_mm
    r_mean = 0.5 * d_mean

    # Initial yield and ultimate bursting internal pressures (MPa)
    p_yield = mat.yield_mpa * (2.0 * t_mm / d_mean)
    p_burst = mat.uts_mpa * (2.0 * t_mm / d_mean)

    # Koç / Altan corner-fill calibration pressure: p_c = (2/sqrt(3)) * UTS * (t / r_c)
    # Inside a closed die, corner fill is limited by local wall thinning (r_c >= 2.5 * t)
    p_corner = (2.0 / math.sqrt(3.0)) * mat.uts_mpa * (t_mm / rc_mm)
    feasible = rc_mm >= 2.5 * t_mm

    # Axial wrinkling boundary (critical axisymmetric shell buckling capped by yield)
    a_cross_mm2 = math.pi * d_mean * t_mm
    sigma_buckling = 0.605 * mat.e_mpa * (t_mm / r_mean)
    sigma_wrinkle = min(mat.yield_mpa, sigma_buckling)
    f_wrinkle_kn = (sigma_wrinkle * a_cross_mm2) / 1000.0

    # Die clamping force at calibration pressure
    proj_area = (
        _require_positive_float(die_projected_area_mm2, 'die_projected_area_mm2')
        if die_projected_area_mm2 is not None
        else od_mm * l_mm
    )
    f_clamp_kn = (sf_clamp * p_corner * proj_area) / 1000.0
    clamp_tonnes = f_clamp_kn / _KN_PER_METRIC_TON

    warnings_list: list[str] = []
    if not feasible:
        warnings_list.append(
            f'target_corner_radius {rc_mm:.2f} mm is below 2.5*t ({2.5 * t_mm:.2f} mm): '
            f'severe corner thinning/splitting risk at {p_corner:.1f} MPa calibration pressure.'
        )

    return TubeHydroformingResult(
        material=mat.name,
        outer_diameter_mm=od_mm,
        wall_thickness_mm=t_mm,
        tube_length_mm=l_mm,
        target_corner_radius_mm=rc_mm,
        yield_pressure_mpa=p_yield,
        burst_pressure_mpa=p_burst,
        corner_fill_pressure_mpa=p_corner,
        wrinkling_axial_force_kn=f_wrinkle_kn,
        corner_fill_feasible=feasible,
        clamping_force_kn=f_clamp_kn,
        clamping_tonnes=clamp_tonnes,
        warnings=tuple(warnings_list),
    )
