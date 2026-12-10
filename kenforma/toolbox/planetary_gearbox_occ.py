"""Parametric OpenCASCADE B-Rep Planetary Gearbox Hero Assembly.

Builds a validated multi-body planetary gearbox B-Rep assembly (sun gear,
``N`` equally spaced planet gears, annular carrier plate, and outer ring
housing) alongside exact kinematic reduction ratio, sun-planet AGMA/Lewis
bending & Hertz contact stress analysis, steel mass rollup, and a production
:class:`kenforma.drawing.tables.BOMTable`.

All ``OCC.Core`` imports are deferred inside :func:`_load_occ` so importing
this module pulls zero OCC, PyQt6, or OpenGL dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from types import SimpleNamespace
from typing import Any

from pint import Quantity

from kenforma.drawing.tables import BOMRow, BOMTable
from kenforma.toolbox.mechanical import SpurGearPairResult, design_spur_gear_pair

__all__ = [
    'PlanetaryGearboxSpec',
    'PlanetaryGearboxBRepResult',
    'build_planetary_gearbox_assembly',
]

STEEL_DENSITY_G_PER_MM3 = 7.85e-3  # 7850 kg/m^3


def _require_len_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    mm_val = float(val.to('mm').magnitude)
    if not math.isfinite(mm_val) or mm_val <= 0.0:
        raise ValueError(f'{name} must be finite and strictly positive, got {mm_val!r}.')
    return mm_val


def _require_int(val: Any, name: str, minimum: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


@dataclass(frozen=True)
class PlanetaryGearboxSpec:
    """Validated parametric specification for a single-stage planetary gearbox."""

    module: Any
    z_sun: int
    z_planet: int
    face_width: Any
    num_planets: int = 3
    input_torque_nm: float = 25.0
    pressure_angle_deg: float = 20.0

    def __post_init__(self) -> None:
        _require_len_mm(self.module, 'module')
        _require_len_mm(self.face_width, 'face_width')
        z_s = _require_int(self.z_sun, 'z_sun', 8)
        z_p = _require_int(self.z_planet, 'z_planet', 8)
        n_p = _require_int(self.num_planets, 'num_planets', 2)
        if isinstance(self.input_torque_nm, bool) or not isinstance(self.input_torque_nm, (int, float)):
            raise TypeError(f'input_torque_nm must be a number, got {type(self.input_torque_nm).__name__}.')
        if not math.isfinite(float(self.input_torque_nm)) or float(self.input_torque_nm) <= 0.0:
            raise ValueError('input_torque_nm must be finite and strictly positive.')
        if not (10.0 <= float(self.pressure_angle_deg) <= 30.0):
            raise ValueError('pressure_angle_deg must be in [10.0, 30.0].')

        z_r = z_s + 2 * z_p
        if (z_s + z_r) % n_p != 0:
            raise ValueError(
                f'Planetary assembly constraint violated: (z_sun + z_ring) = {z_s + z_r} '
                f'is not divisible by num_planets = {n_p}.'
            )
        if (z_p + 2.0) >= (z_s + z_p) * math.sin(math.pi / n_p):
            raise ValueError(
                f'Adjacent planets overlap: (z_planet + 2) = {z_p + 2} >= '
                f'(z_sun + z_planet) * sin(pi / {n_p}) = {(z_s + z_p) * math.sin(math.pi / n_p):.3f}.'
            )

    @property
    def module_mm(self) -> float:
        return _require_len_mm(self.module, 'module')

    @property
    def face_width_mm(self) -> float:
        return _require_len_mm(self.face_width, 'face_width')

    @property
    def z_ring(self) -> int:
        return self.z_sun + 2 * self.z_planet

    @property
    def reduction_ratio(self) -> float:
        return 1.0 + (self.z_ring / float(self.z_sun))

    @property
    def orbit_radius_mm(self) -> float:
        return 0.5 * self.module_mm * (self.z_sun + self.z_planet)


def _load_occ() -> SimpleNamespace:
    """Lazily import required OpenCASCADE symbols."""
    try:
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakePolygon,
            BRepBuilderAPI_Transform,
        )
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
        from OCC.Core.GProp import GProp_GProps
    except ImportError as exc:
        raise RuntimeError(
            'pythonocc-core is required to build the planetary gearbox OCC assembly.'
        ) from exc

    return SimpleNamespace(
        BRepAlgoAPI_Cut=BRepAlgoAPI_Cut,
        BRepBuilderAPI_MakeFace=BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon=BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_Transform=BRepBuilderAPI_Transform,
        BRepCheck_Analyzer=BRepCheck_Analyzer,
        brepgprop=brepgprop,
        BRepPrimAPI_MakeCylinder=BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakePrism=BRepPrimAPI_MakePrism,
        gp_Ax2=gp_Ax2,
        gp_Dir=gp_Dir,
        gp_Pnt=gp_Pnt,
        gp_Trsf=gp_Trsf,
        gp_Vec=gp_Vec,
        GProp_GProps=GProp_GProps,
    )


def _solid_volume_mm3(occ: SimpleNamespace, shape: Any) -> float:
    props = occ.GProp_GProps()
    occ.brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _involute_gear_xy_points(
    module_mm: float,
    z: int,
    pressure_angle_deg: float,
    flank_samples: int = 4,
) -> list[tuple[float, float]]:
    """Generate a strictly CCW, non-self-intersecting 2D involute spur-gear polygon."""
    alpha = math.radians(pressure_angle_deg)
    r_p = 0.5 * module_mm * z
    r_a = r_p + module_mm
    r_f = max(r_p - 1.25 * module_mm, 0.25 * module_mm)
    r_b = r_p * math.cos(alpha)

    pitch_ang = (2.0 * math.pi) / z
    inv_alpha = math.tan(alpha) - alpha
    half_b = (math.pi / (2.0 * z)) + inv_alpha
    r_start = max(r_f, r_b)
    radii = [
        r_start + (r_a - r_start) * (i / float(flank_samples - 1))
        for i in range(flank_samples)
    ]

    def _inv_at(r: float) -> float:
        if r <= r_b:
            return 0.0
        phi = math.acos(min(1.0, r_b / r))
        return math.tan(phi) - phi

    # Clamp root half-angle strictly inside half the angular pitch so adjacent roots never cross
    half_root = min(0.44 * pitch_ang, half_b + 0.03 * pitch_ang)
    pts: list[tuple[float, float]] = []
    for k in range(z):
        tc = k * pitch_ang
        pts.append((r_f * math.cos(tc - half_root), r_f * math.sin(tc - half_root)))
        for r in radii:
            ang = tc - half_b + _inv_at(r)
            pts.append((r * math.cos(ang), r * math.sin(ang)))
        for r in reversed(radii):
            ang = tc + half_b - _inv_at(r)
            pts.append((r * math.cos(ang), r * math.sin(ang)))
        pts.append((r_f * math.cos(tc + half_root), r_f * math.sin(tc + half_root)))
    return pts


def _make_gear_prism_solid(
    occ: SimpleNamespace,
    module_mm: float,
    z: int,
    pressure_angle_deg: float,
    face_width_mm: float,
    bore_radius_mm: float,
) -> Any:
    """Build a valid OCC B-Rep spur gear prism with an optional central bore."""
    poly = occ.BRepBuilderAPI_MakePolygon()
    for x, y in _involute_gear_xy_points(module_mm, z, pressure_angle_deg):
        poly.Add(occ.gp_Pnt(x, y, 0.0))
    poly.Close()
    face = occ.BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    prism = occ.BRepPrimAPI_MakePrism(face, occ.gp_Vec(0.0, 0.0, face_width_mm)).Shape()

    r_f = max(0.5 * module_mm * z - 1.25 * module_mm, 0.25 * module_mm)
    if 0.0 < bore_radius_mm < 0.75 * r_f:
        ax = occ.gp_Ax2(occ.gp_Pnt(0.0, 0.0, -1.0), occ.gp_Dir(0.0, 0.0, 1.0))
        bore = occ.BRepPrimAPI_MakeCylinder(ax, bore_radius_mm, face_width_mm + 2.0).Shape()
        cut = occ.BRepAlgoAPI_Cut(prism, bore)
        cut.Build()
        if not cut.IsDone():
            raise RuntimeError('Failed to cut central bore from gear solid.')
        return cut.Shape()
    return prism


def _make_hollow_cylinder(
    occ: SimpleNamespace,
    r_inner: float,
    r_outer: float,
    z_start: float,
    height: float,
) -> Any:
    """Build a valid hollow cylindrical OCC solid."""
    ax_out = occ.gp_Ax2(occ.gp_Pnt(0.0, 0.0, z_start), occ.gp_Dir(0.0, 0.0, 1.0))
    outer = occ.BRepPrimAPI_MakeCylinder(ax_out, r_outer, height).Shape()
    ax_in = occ.gp_Ax2(occ.gp_Pnt(0.0, 0.0, z_start - 1.0), occ.gp_Dir(0.0, 0.0, 1.0))
    inner = occ.BRepPrimAPI_MakeCylinder(ax_in, r_inner, height + 2.0).Shape()
    cut = occ.BRepAlgoAPI_Cut(outer, inner)
    cut.Build()
    if not cut.IsDone():
        raise RuntimeError('Failed to build hollow cylinder solid.')
    return cut.Shape()


@dataclass(frozen=True)
class PlanetaryGearboxBRepResult:
    """Complete B-Rep geometry, stress, mass, and BOM result for a planetary gearbox."""

    spec: PlanetaryGearboxSpec
    z_ring: int
    reduction_ratio: float
    orbit_radius_mm: float
    sun_gear: Any
    planet_gears: tuple[Any, ...]
    carrier_plate: Any
    ring_housing: Any
    sun_planet_stress: SpurGearPairResult
    bom_table: BOMTable
    body_validity: dict[str, bool]
    all_bodies_valid: bool
    total_volume_mm3: float
    total_steel_mass_kg: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'z_sun': self.spec.z_sun,
            'z_planet': self.spec.z_planet,
            'z_ring': self.z_ring,
            'num_planets': self.spec.num_planets,
            'module_mm': round(self.spec.module_mm, 4),
            'face_width_mm': round(self.spec.face_width_mm, 4),
            'reduction_ratio': round(self.reduction_ratio, 6),
            'orbit_radius_mm': round(self.orbit_radius_mm, 4),
            'all_bodies_valid': self.all_bodies_valid,
            'body_count': len(self.body_validity),
            'body_validity': dict(self.body_validity),
            'total_volume_mm3': round(self.total_volume_mm3, 3),
            'total_steel_mass_kg': round(self.total_steel_mass_kg, 6),
            'sun_planet_stress': self.sun_planet_stress.to_dict(),
            'bom_table': self.bom_table.to_dict(),
        }


def build_planetary_gearbox_assembly(spec: PlanetaryGearboxSpec) -> PlanetaryGearboxBRepResult:
    """Build all B-Rep bodies, stress checks, steel mass, and BOM for *spec*."""
    if not isinstance(spec, PlanetaryGearboxSpec):
        raise TypeError(f'spec must be a PlanetaryGearboxSpec, got {type(spec).__name__}.')

    m_mm = spec.module_mm
    b_mm = spec.face_width_mm
    r_orbit = spec.orbit_radius_mm
    r_f_sun = max(0.5 * m_mm * spec.z_sun - 1.25 * m_mm, 0.25 * m_mm)
    r_f_planet = max(0.5 * m_mm * spec.z_planet - 1.25 * m_mm, 0.25 * m_mm)
    r_a_planet = 0.5 * m_mm * spec.z_planet + m_mm

    # Per-planet shared torque for sun-planet mesh stress analysis
    per_planet_torque = float(spec.input_torque_nm) / float(spec.num_planets)
    stress = design_spur_gear_pair(
        spec.module,
        spec.z_sun,
        spec.z_planet,
        spec.face_width,
        per_planet_torque,
        pressure_angle_deg=spec.pressure_angle_deg,
    )

    occ = _load_occ()

    sun_bore_r = 0.35 * r_f_sun
    planet_bore_r = 0.35 * r_f_planet

    sun_shape = _make_gear_prism_solid(occ, m_mm, spec.z_sun, spec.pressure_angle_deg, b_mm, sun_bore_r)
    planet_proto = _make_gear_prism_solid(occ, m_mm, spec.z_planet, spec.pressure_angle_deg, b_mm, planet_bore_r)

    planets: list[Any] = []
    for k in range(spec.num_planets):
        theta = (2.0 * math.pi * k) / float(spec.num_planets)
        trsf = occ.gp_Trsf()
        trsf.SetTranslation(occ.gp_Vec(r_orbit * math.cos(theta), r_orbit * math.sin(theta), 0.0))
        planets.append(occ.BRepBuilderAPI_Transform(planet_proto, trsf, True).Shape())

    carrier_t = max(3.0, 0.35 * b_mm)
    carrier_shape = _make_hollow_cylinder(
        occ,
        r_inner=sun_bore_r,
        r_outer=r_orbit + 0.55 * r_f_planet,
        z_start=-carrier_t,
        height=carrier_t,
    )

    housing_r_in = r_orbit + r_a_planet + 0.25 * m_mm
    housing_r_out = housing_r_in + max(4.0, 2.0 * m_mm)
    housing_shape = _make_hollow_cylinder(
        occ,
        r_inner=housing_r_in,
        r_outer=housing_r_out,
        z_start=-carrier_t,
        height=b_mm + carrier_t,
    )

    body_validity: dict[str, bool] = {
        'sun_gear': bool(occ.BRepCheck_Analyzer(sun_shape).IsValid()),
        'carrier_plate': bool(occ.BRepCheck_Analyzer(carrier_shape).IsValid()),
        'ring_housing': bool(occ.BRepCheck_Analyzer(housing_shape).IsValid()),
    }
    for idx, p_shape in enumerate(planets):
        body_validity[f'planet_gear_{idx}'] = bool(occ.BRepCheck_Analyzer(p_shape).IsValid())

    v_sun = _solid_volume_mm3(occ, sun_shape)
    v_planet = _solid_volume_mm3(occ, planets[0])
    v_carrier = _solid_volume_mm3(occ, carrier_shape)
    v_housing = _solid_volume_mm3(occ, housing_shape)
    total_vol = v_sun + spec.num_planets * v_planet + v_carrier + v_housing
    total_mass_kg = (total_vol * STEEL_DENSITY_G_PER_MM3) / 1000.0

    bom = BOMTable(
        rows=(
            BOMRow(1, 'Sun Gear', 'AISI 4140 Steel', 1, v_sun * STEEL_DENSITY_G_PER_MM3, 'PG-SUN-01'),
            BOMRow(2, 'Planet Gear', 'AISI 4140 Steel', spec.num_planets, v_planet * STEEL_DENSITY_G_PER_MM3, 'PG-PLN-02'),
            BOMRow(3, 'Carrier Plate', 'AISI 4140 Steel', 1, v_carrier * STEEL_DENSITY_G_PER_MM3, 'PG-CAR-03'),
            BOMRow(4, 'Ring Housing', 'AISI 4140 Steel', 1, v_housing * STEEL_DENSITY_G_PER_MM3, 'PG-HSG-04'),
        ),
        title='PLANETARY GEARBOX BOM',
        mass_unit='g',
    )

    return PlanetaryGearboxBRepResult(
        spec=spec,
        z_ring=spec.z_ring,
        reduction_ratio=spec.reduction_ratio,
        orbit_radius_mm=r_orbit,
        sun_gear=sun_shape,
        planet_gears=tuple(planets),
        carrier_plate=carrier_shape,
        ring_housing=housing_shape,
        sun_planet_stress=stress,
        bom_table=bom,
        body_validity=body_validity,
        all_bodies_valid=all(body_validity.values()),
        total_volume_mm3=total_vol,
        total_steel_mass_kg=total_mass_kg,
    )
