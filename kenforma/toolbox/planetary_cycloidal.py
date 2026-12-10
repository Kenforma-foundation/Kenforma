"""Mechanical Toolbox: Planetary & Cycloidal Gearbox Assembly, Efficiency & Backlash.

Pure-Python engineering module (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`analyze_planetary_gearset` — coaxial (``Z_r = Z_s + 2*Z_p``),
   equal-spacing assembly (``(Z_s + Z_r) % N_p == 0``), adjacent-planet
   tip-clearance check, Willis gear ratio & meshing efficiency, load-sharing
   torque, and output angular backlash (arcmin).
2. :func:`analyze_cycloidal_drive` — cycloidal reducer ratio
   (``Z_p / (Z_p - Z_c)``), epitrochoid short-width coefficient ``k1``,
   exact minimum curvature radius & pin-undercut check, max pin contact load,
   and Hertzian line-contact stress.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from pint import Quantity

from kenforma.units import mm

__all__ = [
    'PlanetaryGearsetSpec',
    'PlanetaryGearsetResult',
    'CycloidalDriveSpec',
    'CycloidalDriveResult',
    'analyze_planetary_gearset',
    'analyze_cycloidal_drive',
]

VALID_PLANETARY_MODES = ('ring_fixed', 'carrier_fixed', 'sun_fixed')


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {out!r}.')
    return out


def _req_num(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return out


def _req_int(val: Any, name: str, minimum: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


def _to_rounded_dict(obj: Any, digits: int = 6) -> dict[str, Any]:
    return {
        k: (round(v, digits) if isinstance(v, float) else v)
        for k, v in obj.__dict__.items()
    }


# ---------------------------------------------------------------------------
# 1. Simple Planetary Gearset
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PlanetaryGearsetSpec:
    """Validated parametric specification for a simple epicyclic planetary gearset."""

    module: Any
    z_sun: int
    z_planet: int
    num_planets: int
    input_torque_nm: float
    mode: str = 'ring_fixed'
    sun_planet_mesh_eff: float = 0.985
    planet_ring_mesh_eff: float = 0.990
    load_sharing_factor_k_gamma: float = 1.15
    mesh_backlash: Any = 0.08 * mm

    def __post_init__(self) -> None:
        _req_len_mm(self.module, 'module')
        _req_int(self.z_sun, 'z_sun', 8)
        _req_int(self.z_planet, 'z_planet', 8)
        _req_int(self.num_planets, 'num_planets', 2)
        _req_num(self.input_torque_nm, 'input_torque_nm')
        if self.mode not in VALID_PLANETARY_MODES:
            raise ValueError(f'mode must be one of {VALID_PLANETARY_MODES}, got {self.mode!r}.')
        e1 = _req_num(self.sun_planet_mesh_eff, 'sun_planet_mesh_eff')
        e2 = _req_num(self.planet_ring_mesh_eff, 'planet_ring_mesh_eff')
        if not (0.5 <= e1 <= 1.0 and 0.5 <= e2 <= 1.0):
            raise ValueError('Mesh efficiencies must be in [0.5, 1.0].')
        kg = _req_num(self.load_sharing_factor_k_gamma, 'load_sharing_factor_k_gamma')
        if kg < 1.0:
            raise ValueError(f'load_sharing_factor_k_gamma must be >= 1.0, got {kg}.')
        _req_len_mm(self.mesh_backlash, 'mesh_backlash', allow_zero=True)


@dataclass(frozen=True)
class PlanetaryGearsetResult:
    """Coaxial/assembly checks, Willis ratio & efficiency, planet load, and backlash."""

    mode: str
    z_sun: int
    z_planet: int
    z_ring: int
    num_planets: int
    orbit_radius_mm: float
    equal_spacing_ok: bool
    adjacent_tip_clearance_mm: float
    tip_clearance_ok: bool
    assembly_feasible: bool
    gear_ratio: float
    basic_mesh_efficiency: float
    planetary_efficiency: float
    output_torque_nm: float
    per_planet_torque_nm: float
    per_planet_tangential_force_n: float
    output_backlash_arcmin: float

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_planetary_gearset(spec: PlanetaryGearsetSpec) -> PlanetaryGearsetResult:
    """Evaluate simple planetary gearset assembly constraints, Willis efficiency & backlash."""
    if not isinstance(spec, PlanetaryGearsetSpec):
        raise TypeError(f'spec must be PlanetaryGearsetSpec, got {type(spec).__name__}.')

    m = _req_len_mm(spec.module, 'module')
    z_s = spec.z_sun
    z_p = spec.z_planet
    z_r = z_s + 2 * z_p
    n_p = spec.num_planets

    orbit_r = 0.5 * m * (z_s + z_p)
    equal_ok = ((z_s + z_r) % n_p) == 0
    center_chord = 2.0 * orbit_r * math.sin(math.pi / float(n_p))
    planet_tip_dia = m * (z_p + 2.0)
    tip_clear = center_chord - planet_tip_dia
    tip_ok = tip_clear > 0.0

    eta_basic = float(spec.sun_planet_mesh_eff) * float(spec.planet_ring_mesh_eff)
    alpha = float(z_r) / float(z_s)
    if spec.mode == 'ring_fixed':
        ratio = 1.0 + alpha
        eta_plan = (1.0 + eta_basic * alpha) / (1.0 + alpha)
    elif spec.mode == 'carrier_fixed':
        ratio = -alpha
        eta_plan = eta_basic
    else:  # sun_fixed (ring input, carrier output)
        ratio = 1.0 + (1.0 / alpha)
        eta_plan = (alpha + eta_basic) / (alpha + 1.0)

    t_in = float(spec.input_torque_nm)
    t_out = abs(ratio) * t_in * eta_plan
    t_planet = (t_in * float(spec.load_sharing_factor_k_gamma)) / float(n_p)
    d_sun = m * z_s
    f_t_planet = (2000.0 * t_planet) / d_sun

    # Reflected output angular backlash (sum of sun-planet and planet-ring mesh play)
    j_mesh = _req_len_mm(spec.mesh_backlash, 'mesh_backlash', allow_zero=True)
    r_sun = 0.5 * d_sun
    r_ring = 0.5 * m * z_r
    if spec.mode == 'ring_fixed':
        # Carrier angular play ~= (j_sp / r_sun + j_pr / r_ring) / ratio -> simplified radial play
        backlash_rad = (j_mesh / r_sun) / abs(ratio) + (j_mesh / r_ring)
    elif spec.mode == 'carrier_fixed':
        backlash_rad = (j_mesh / r_sun) / abs(ratio) + (j_mesh / r_ring)
    else:
        backlash_rad = (j_mesh / r_ring) / abs(ratio) + (j_mesh / r_sun) / (alpha + 1.0)
    backlash_arcmin = math.degrees(backlash_rad) * 60.0

    return PlanetaryGearsetResult(
        mode=spec.mode, z_sun=z_s, z_planet=z_p, z_ring=z_r, num_planets=n_p,
        orbit_radius_mm=orbit_r, equal_spacing_ok=equal_ok,
        adjacent_tip_clearance_mm=tip_clear, tip_clearance_ok=tip_ok,
        assembly_feasible=bool(equal_ok and tip_ok),
        gear_ratio=ratio, basic_mesh_efficiency=eta_basic,
        planetary_efficiency=eta_plan, output_torque_nm=t_out,
        per_planet_torque_nm=t_planet, per_planet_tangential_force_n=f_t_planet,
        output_backlash_arcmin=backlash_arcmin,
    )


# ---------------------------------------------------------------------------
# 2. Cycloidal Drive Reducer
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CycloidalDriveSpec:
    """Validated parametric specification for a cycloidal pin-wheel reducer."""

    num_ring_pins: int
    num_cycloid_lobes: int
    pin_circle_radius: Any
    pin_radius: Any
    eccentricity: Any
    disc_width: Any
    output_torque_nm: float
    num_discs: int = 2
    elastic_modulus_gpa: float = 207.0
    poisson_ratio: float = 0.30

    def __post_init__(self) -> None:
        z_p = _req_int(self.num_ring_pins, 'num_ring_pins', 5)
        z_c = _req_int(self.num_cycloid_lobes, 'num_cycloid_lobes', 4)
        if z_c >= z_p:
            raise ValueError(f'num_cycloid_lobes ({z_c}) must be < num_ring_pins ({z_p}).')
        r_p_circ = _req_len_mm(self.pin_circle_radius, 'pin_circle_radius')
        r_pin = _req_len_mm(self.pin_radius, 'pin_radius')
        e_mm = _req_len_mm(self.eccentricity, 'eccentricity')
        _req_len_mm(self.disc_width, 'disc_width')
        if r_pin >= 0.5 * r_p_circ:
            raise ValueError('pin_radius must be < 0.5 * pin_circle_radius.')
        if (e_mm * z_p) / r_p_circ >= 1.0:
            raise ValueError(
                f'Short-width coefficient k1 = e*Z_p/R_p = {(e_mm * z_p) / r_p_circ:.3f} must be < 1.0.'
            )
        _req_num(self.output_torque_nm, 'output_torque_nm')
        _req_int(self.num_discs, 'num_discs', 1)
        _req_num(self.elastic_modulus_gpa, 'elastic_modulus_gpa')
        nu = _req_num(self.poisson_ratio, 'poisson_ratio')
        if not (0.0 < nu < 0.5):
            raise ValueError(f'poisson_ratio must be in (0, 0.5), got {nu}.')


@dataclass(frozen=True)
class CycloidalDriveResult:
    """Cycloidal reducer ratio, epitrochoid curvature/undercut check, and Hertz stress."""

    num_ring_pins: int
    num_cycloid_lobes: int
    pin_ratio: float
    disc_ratio: float
    short_width_coeff_k1: float
    min_pitch_curvature_radius_mm: float
    undercut_risk: bool
    torque_per_disc_nm: float
    max_pin_contact_load_n: float
    hertz_contact_stress_mpa: float
    passes_geometry: bool

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def _min_epitrochoid_curvature_mm(r_p: float, z_p: int, k1: float) -> float:
    """Minimum positive radius of curvature of shortened epitrochoid pitch curve."""
    min_rho = math.inf
    n_samples = 720
    for i in range(n_samples + 1):
        c = math.cos((math.pi * i) / float(n_samples))
        num = (1.0 + k1 * k1 - 2.0 * k1 * c) ** 1.5
        den = 1.0 + z_p * k1 * k1 - (z_p + 1.0) * k1 * c
        if den > 1e-12:
            rho = r_p * (num / den)
            if rho < min_rho:
                min_rho = rho
    return min_rho


def analyze_cycloidal_drive(spec: CycloidalDriveSpec) -> CycloidalDriveResult:
    """Analyze cycloidal drive ratio, undercut curvature limit, pin load & Hertz stress."""
    if not isinstance(spec, CycloidalDriveSpec):
        raise TypeError(f'spec must be CycloidalDriveSpec, got {type(spec).__name__}.')

    z_p = spec.num_ring_pins
    z_c = spec.num_cycloid_lobes
    r_p_circ = _req_len_mm(spec.pin_circle_radius, 'pin_circle_radius')
    r_pin = _req_len_mm(spec.pin_radius, 'pin_radius')
    e_mm = _req_len_mm(spec.eccentricity, 'eccentricity')
    b_mm = _req_len_mm(spec.disc_width, 'disc_width')

    pin_ratio = float(z_p) / float(z_p - z_c)
    disc_ratio = float(z_c) / float(z_p - z_c)
    k1 = (e_mm * z_p) / r_p_circ
    rho_min = _min_epitrochoid_curvature_mm(r_p_circ, z_p, k1)
    undercut = r_pin >= rho_min

    t_disc = float(spec.output_torque_nm) / float(spec.num_discs)
    f_max = (4.0 * t_disc) / (float(z_p) * (r_p_circ * 1e-3))

    e_mpa = float(spec.elastic_modulus_gpa) * 1000.0
    nu = float(spec.poisson_ratio)
    e_star = e_mpa / (2.0 * (1.0 - nu * nu))
    # Equivalent contact radius between convex roller pin and flank at minimum curvature
    if undercut:
        r_eq = r_pin
    else:
        r_flank = max(rho_min - r_pin, 0.25 * r_pin)
        r_eq = (r_pin * r_flank) / (r_pin + r_flank)
    sigma_h = math.sqrt((f_max / (math.pi * b_mm)) * (e_star / r_eq))

    return CycloidalDriveResult(
        num_ring_pins=z_p,
        num_cycloid_lobes=z_c,
        pin_ratio=pin_ratio,
        disc_ratio=disc_ratio,
        short_width_coeff_k1=k1,
        min_pitch_curvature_radius_mm=rho_min,
        undercut_risk=undercut,
        torque_per_disc_nm=t_disc,
        max_pin_contact_load_n=f_max,
        hertz_contact_stress_mpa=sigma_h,
        passes_geometry=not undercut,
    )
