"""Physics: Heat-Pipe Transport Limits & Liquid Cold-Plate Microchannel Cooling.

Pure Python (zero OCC, PyQt6, or OpenGL imports at module load time) providing:
- :class:`HeatPipeFluidSpec` & :data:`HEAT_PIPE_PRESETS` (``water_copper``,
  ``ammonia_aluminum``, ``methanol_copper``)
- :class:`HeatPipeResult` & :func:`analyze_heat_pipe`:
  Chi/Faghri capillary, sonic, entrainment, and boiling heat-transport limits
  vs. tilt angle & operating temperature, governing limit, and effective
  evaporator-to-condenser thermal resistance.
- :class:`CoolantSpec` & :data:`COLD_PLATE_COOLANTS` (``water_25c``,
  ``glycol_50_50``)
- :class:`ColdPlateResult` & :func:`analyze_liquid_cold_plate`:
  parallel microchannel liquid cold plate with laminar/turbulent Nusselt,
  Darcy pressure drop, pumping power, base + convective + caloric thermal
  resistance, coolant exit ``dT``, and junction temperature.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

from kenforma.units import mm

_G_ACCEL = 9.80665


@dataclass(frozen=True)
class HeatPipeFluidSpec:
    """Working-fluid and envelope/wick thermophysical properties."""

    name: str
    t_min_c: float
    t_max_c: float
    latent_heat_j_kg: float
    surface_tension_n_m: float
    liquid_density_kg_m3: float
    liquid_viscosity_pa_s: float
    vapor_density_kg_m3: float
    vapor_sonic_speed_m_s: float
    wall_k_w_mk: float
    wick_k_w_mk: float
    nucleation_radius_m: float = 2.5e-7


HEAT_PIPE_PRESETS: dict[str, HeatPipeFluidSpec] = {
    'water_copper': HeatPipeFluidSpec(
        name='water_copper',
        t_min_c=20.0,
        t_max_c=180.0,
        latent_heat_j_kg=2.358e6,
        surface_tension_n_m=0.0662,
        liquid_density_kg_m3=983.2,
        liquid_viscosity_pa_s=4.67e-4,
        vapor_density_kg_m3=0.130,
        vapor_sonic_speed_m_s=448.0,
        wall_k_w_mk=398.0,
        wick_k_w_mk=40.0,
    ),
    'ammonia_aluminum': HeatPipeFluidSpec(
        name='ammonia_aluminum',
        t_min_c=-40.0,
        t_max_c=60.0,
        latent_heat_j_kg=1.187e6,
        surface_tension_n_m=0.0212,
        liquid_density_kg_m3=610.0,
        liquid_viscosity_pa_s=1.35e-4,
        vapor_density_kg_m3=6.70,
        vapor_sonic_speed_m_s=430.0,
        wall_k_w_mk=205.0,
        wick_k_w_mk=25.0,
    ),
    'methanol_copper': HeatPipeFluidSpec(
        name='methanol_copper',
        t_min_c=-20.0,
        t_max_c=100.0,
        latent_heat_j_kg=1.100e6,
        surface_tension_n_m=0.0201,
        liquid_density_kg_m3=770.0,
        liquid_viscosity_pa_s=4.0e-4,
        vapor_density_kg_m3=0.65,
        vapor_sonic_speed_m_s=335.0,
        wall_k_w_mk=398.0,
        wick_k_w_mk=30.0,
    ),
}


@dataclass(frozen=True)
class CoolantSpec:
    """Liquid coolant thermophysical properties."""

    name: str
    density_kg_m3: float
    cp_j_kg_k: float
    viscosity_pa_s: float
    k_w_mk: float


COLD_PLATE_COOLANTS: dict[str, CoolantSpec] = {
    'water_25c': CoolantSpec(
        name='water_25c',
        density_kg_m3=997.0,
        cp_j_kg_k=4182.0,
        viscosity_pa_s=8.90e-4,
        k_w_mk=0.607,
    ),
    'glycol_50_50': CoolantSpec(
        name='glycol_50_50',
        density_kg_m3=1065.0,
        cp_j_kg_k=3350.0,
        viscosity_pa_s=3.40e-3,
        k_w_mk=0.390,
    ),
}


def _require_length_m(value: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{name} must be a Pint length Quantity (e.g. 6.0 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must have length dimensionality, got {value!r}.') from exc
    if not math.isfinite(val_mm):
        raise ValueError(f'{name} must be finite, got {val_mm!r}.')
    if allow_zero:
        if val_mm < 0.0:
            raise ValueError(f'{name} must be >= 0, got {val_mm} mm.')
    elif val_mm <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val_mm} mm.')
    return val_mm * 1e-3


def _require_positive_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f'{name} must be a positive number, got {type(value).__name__}.')
    val = float(value)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val!r}.')
    return val


@dataclass(frozen=True)
class HeatPipeResult:
    """Evaluated heat-pipe transport limits and effective thermal resistance."""

    preset: str
    operating_temp_c: float
    tilt_angle_deg: float
    effective_length_mm: float
    capillary_limit_w: float
    sonic_limit_w: float
    entrainment_limit_w: float
    boiling_limit_w: float
    q_max_w: float
    governing_limit: str
    effective_r_th_c_per_w: float
    heat_load_w: float
    delta_t_c: float
    within_limits: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out['warnings'] = list(self.warnings)
        return out


def analyze_heat_pipe(
    outer_diameter: Any,
    wall_thickness: Any,
    wick_thickness: Any,
    evaporator_length: Any,
    adiabatic_length: Any,
    condenser_length: Any,
    pore_radius: Any,
    *,
    wick_permeability_m2: float = 1.5e-10,
    tilt_angle_deg: float = 0.0,
    preset: str | HeatPipeFluidSpec = 'water_copper',
    operating_temp_c: float = 60.0,
    heat_load_w: float = 50.0,
) -> HeatPipeResult:
    """Compute Chi/Faghri heat-pipe transport limits and thermal resistance.

    ``tilt_angle_deg > 0`` means evaporator above condenser (adverse against
    gravity); ``tilt_angle_deg < 0`` means gravity-assisted thermosyphon mode.
    """
    r_o = 0.5 * _require_length_m(outer_diameter, 'outer_diameter')
    t_wall = _require_length_m(wall_thickness, 'wall_thickness')
    t_wick = _require_length_m(wick_thickness, 'wick_thickness')
    l_evap = _require_length_m(evaporator_length, 'evaporator_length')
    l_adiab = _require_length_m(adiabatic_length, 'adiabatic_length', allow_zero=True)
    l_cond = _require_length_m(condenser_length, 'condenser_length')
    r_pore = _require_length_m(pore_radius, 'pore_radius')
    k_perm = _require_positive_float(wick_permeability_m2, 'wick_permeability_m2')
    q_load = _require_positive_float(heat_load_w, 'heat_load_w')

    if isinstance(tilt_angle_deg, bool) or not isinstance(tilt_angle_deg, (int, float)) or not (-90.0 <= float(tilt_angle_deg) <= 90.0):
        raise ValueError(f'tilt_angle_deg must be in [-90, 90], got {tilt_angle_deg!r}.')
    tilt_deg = float(tilt_angle_deg)
    t_op = float(operating_temp_c)

    if isinstance(preset, HeatPipeFluidSpec):
        fl = preset
    else:
        key = str(preset).strip().lower()
        if key not in HEAT_PIPE_PRESETS:
            known = ', '.join(sorted(HEAT_PIPE_PRESETS))
            raise ValueError(f'Unknown heat-pipe preset {preset!r}. Known: {known}.')
        fl = HEAT_PIPE_PRESETS[key]

    r_i = r_o - t_wall
    r_v = r_i - t_wick
    if r_v <= 0.0:
        raise ValueError(
            'outer_diameter must be > 2 * (wall_thickness + wick_thickness) to leave a vapor core.'
        )

    l_total = l_evap + l_adiab + l_cond
    l_eff = 0.5 * l_evap + l_adiab + 0.5 * l_cond
    a_wick = math.pi * (r_i * r_i - r_v * r_v)
    a_vapor = math.pi * r_v * r_v

    # 1. Capillary limit (adverse tilt > 0 reduces available capillary head)
    dp_cap = 2.0 * fl.surface_tension_n_m / r_pore
    dp_grav = fl.liquid_density_kg_m3 * _G_ACCEL * l_total * math.sin(math.radians(tilt_deg))
    dp_avail = max(0.0, dp_cap - dp_grav)
    f_l = fl.liquid_viscosity_pa_s / (k_perm * a_wick * fl.liquid_density_kg_m3 * fl.latent_heat_j_kg)
    q_cap = dp_avail / (f_l * l_eff)

    # 2. Sonic limit (choked vapor flow at evaporator exit)
    q_sonic = 0.474 * a_vapor * fl.vapor_density_kg_m3 * fl.latent_heat_j_kg * fl.vapor_sonic_speed_m_s

    # 3. Entrainment limit (vapor shear tearing liquid from wick)
    q_entrain = a_vapor * fl.latent_heat_j_kg * math.sqrt(
        (fl.surface_tension_n_m * fl.vapor_density_kg_m3) / (2.0 * r_pore)
    )

    # 4. Boiling limit (nucleation inside evaporator wick)
    t_k = t_op + 273.15
    dp_boil = max(0.0, (2.0 * fl.surface_tension_n_m / fl.nucleation_radius_m) - dp_cap)
    q_boil = (
        (2.0 * math.pi * l_evap * fl.wick_k_w_mk * t_k)
        / (fl.latent_heat_j_kg * fl.vapor_density_kg_m3 * math.log(r_i / r_v))
    ) * dp_boil

    limits = {
        'capillary': q_cap,
        'sonic': q_sonic,
        'entrainment': q_entrain,
        'boiling': q_boil,
    }
    governing = min(limits, key=limits.__getitem__)
    q_max = limits[governing]

    # Radial wall + wick thermal resistance at evaporator and condenser
    r_wall_e = math.log(r_o / r_i) / (2.0 * math.pi * fl.wall_k_w_mk * l_evap)
    r_wick_e = math.log(r_i / r_v) / (2.0 * math.pi * fl.wick_k_w_mk * l_evap)
    r_wall_c = math.log(r_o / r_i) / (2.0 * math.pi * fl.wall_k_w_mk * l_cond)
    r_wick_c = math.log(r_i / r_v) / (2.0 * math.pi * fl.wick_k_w_mk * l_cond)
    r_th = r_wall_e + r_wick_e + r_wick_c + r_wall_c
    within = q_load <= q_max

    warnings_list: list[str] = []
    if not (fl.t_min_c <= t_op <= fl.t_max_c):
        warnings_list.append(
            f'operating_temp_c {t_op:.1f} C is outside {fl.name} range [{fl.t_min_c}, {fl.t_max_c}] C.'
        )
    if not within:
        warnings_list.append(
            f'Heat load {q_load:.1f} W exceeds {governing} limit {q_max:.1f} W.'
        )

    return HeatPipeResult(
        preset=fl.name,
        operating_temp_c=t_op,
        tilt_angle_deg=tilt_deg,
        effective_length_mm=l_eff * 1000.0,
        capillary_limit_w=q_cap,
        sonic_limit_w=q_sonic,
        entrainment_limit_w=q_entrain,
        boiling_limit_w=q_boil,
        q_max_w=q_max,
        governing_limit=governing,
        effective_r_th_c_per_w=r_th,
        heat_load_w=q_load,
        delta_t_c=q_load * r_th,
        within_limits=within,
        warnings=tuple(warnings_list),
    )


@dataclass(frozen=True)
class ColdPlateResult:
    """Parallel microchannel liquid cold-plate thermal and hydraulic summary."""

    coolant: str
    n_channels: int
    hydraulic_diameter_mm: float
    channel_velocity_m_s: float
    reynolds_number: float
    flow_regime: str
    nusselt_number: float
    convective_htc_w_m2k: float
    pressure_drop_kpa: float
    pumping_power_w: float
    base_r_th_c_per_w: float
    convective_r_th_c_per_w: float
    caloric_r_th_c_per_w: float
    total_r_th_c_per_w: float
    coolant_delta_t_c: float
    outlet_temp_c: float
    junction_temp_c: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_liquid_cold_plate(
    n_channels: int,
    channel_width: Any,
    channel_height: Any,
    channel_length: Any,
    base_thickness: Any,
    flow_rate_lpm: float,
    heat_load_w: float,
    *,
    fin_thickness: Any = None,
    inlet_temp_c: float = 25.0,
    coolant: str | CoolantSpec = 'water_25c',
    plate_k_w_mk: float = 205.0,
) -> ColdPlateResult:
    """Analyze a parallel-channel liquid cold plate (thermal + pressure drop)."""
    if isinstance(n_channels, bool) or not isinstance(n_channels, int) or n_channels < 1:
        raise ValueError(f'n_channels must be an integer >= 1, got {n_channels!r}.')
    w = _require_length_m(channel_width, 'channel_width')
    h = _require_length_m(channel_height, 'channel_height')
    length = _require_length_m(channel_length, 'channel_length')
    t_base = _require_length_m(base_thickness, 'base_thickness')
    t_fin = _require_length_m(fin_thickness, 'fin_thickness') if fin_thickness is not None else w
    q_lpm = _require_positive_float(flow_rate_lpm, 'flow_rate_lpm')
    q_heat = _require_positive_float(heat_load_w, 'heat_load_w')
    k_plate = _require_positive_float(plate_k_w_mk, 'plate_k_w_mk')

    if isinstance(coolant, CoolantSpec):
        fl = coolant
    else:
        key = str(coolant).strip().lower()
        if key not in COLD_PLATE_COOLANTS:
            known = ', '.join(sorted(COLD_PLATE_COOLANTS))
            raise ValueError(f'Unknown coolant {coolant!r}. Known: {known}.')
        fl = COLD_PLATE_COOLANTS[key]

    q_m3_s = q_lpm / 60_000.0
    m_dot = fl.density_kg_m3 * q_m3_s
    a_chan = w * h
    d_h = (2.0 * w * h) / (w + h)
    vel = (q_m3_s / n_channels) / a_chan
    re = (fl.density_kg_m3 * vel * d_h) / fl.viscosity_pa_s
    pr = (fl.cp_j_kg_k * fl.viscosity_pa_s) / fl.k_w_mk

    if re < 2300.0:
        regime = 'laminar'
        # Shah-London rectangular-duct fully developed laminar Nu (constant heat flux)
        alpha = min(w, h) / max(w, h)
        nu = 8.235 * (
            1.0 - 2.0421 * alpha + 3.0853 * (alpha ** 2) - 2.4765 * (alpha ** 3)
            + 1.0578 * (alpha ** 4) - 0.1861 * (alpha ** 5)
        )
        f_darcy = 64.0 / max(re, 1e-6)
    else:
        regime = 'turbulent'
        nu = 0.023 * (re ** 0.8) * (pr ** 0.4)
        f_darcy = 0.3164 / (re ** 0.25)

    htc = (nu * fl.k_w_mk) / d_h
    dp_pa = f_darcy * (length / d_h) * 0.5 * fl.density_kg_m3 * (vel * vel)
    p_pump = q_m3_s * dp_pa

    # Fin efficiency for channel side walls
    m_fin = math.sqrt((2.0 * htc) / (k_plate * t_fin))
    eta_fin = math.tanh(m_fin * h) / max(m_fin * h, 1e-9)
    a_conv = n_channels * (w + 2.0 * eta_fin * h) * length
    a_footprint = (n_channels * w + (n_channels + 1) * t_fin) * length

    r_base = t_base / (k_plate * a_footprint)
    r_conv = 1.0 / (htc * a_conv)
    r_cal = 1.0 / (2.0 * m_dot * fl.cp_j_kg_k)
    r_total = r_base + r_conv + r_cal

    coolant_dt = q_heat / (m_dot * fl.cp_j_kg_k)
    t_out = float(inlet_temp_c) + coolant_dt
    t_junc = float(inlet_temp_c) + q_heat * r_total

    return ColdPlateResult(
        coolant=fl.name,
        n_channels=n_channels,
        hydraulic_diameter_mm=d_h * 1000.0,
        channel_velocity_m_s=vel,
        reynolds_number=re,
        flow_regime=regime,
        nusselt_number=nu,
        convective_htc_w_m2k=htc,
        pressure_drop_kpa=dp_pa / 1000.0,
        pumping_power_w=p_pump,
        base_r_th_c_per_w=r_base,
        convective_r_th_c_per_w=r_conv,
        caloric_r_th_c_per_w=r_cal,
        total_r_th_c_per_w=r_total,
        coolant_delta_t_c=coolant_dt,
        outlet_temp_c=t_out,
        junction_temp_c=t_junc,
    )
