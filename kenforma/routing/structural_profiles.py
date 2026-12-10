"""
kenforma.routing.structural_profiles
====================================
Standard structural profiles (AISC / ISO), exact cross-section properties,
mitered structural members, Weldment BOM cut-lists, and lazy-OCC 3-D
structural solid builder (Phase 3 Structural Weldments & Routing).

Pure Python at module load time — all ``OCC.Core`` imports are lazily
guarded inside :func:`build_member_shape`.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
import io
import json
import math
from typing import Any, Iterable, Optional

_STEEL_DENSITY_KG_M3 = 7850.0
_INCH_MM = 25.4


class _CatalogLengthMM:
    """Internal length carrier so built-in catalog loads without importing pint/scipy."""

    __slots__ = ('_mm',)

    def __init__(self, val_mm: float) -> None:
        self._mm = float(val_mm)


def _length_mm(value: Any, arg_name: str) -> float:
    """Convert strict Pint length Quantity to mm; refuse bare numbers."""
    if isinstance(value, _CatalogLengthMM):
        return value._mm
    if isinstance(value, (int, float, bool)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{arg_name} requires a Pint length Quantity (e.g. 50 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        val = float(value.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{arg_name} must be a length Quantity, got {value!r}.') from exc
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(f'{arg_name} must be finite and > 0, got {value!r}.')
    return val


def _coord_mm(value: Any, arg_name: str) -> float:
    """Convert strict Pint length Quantity coordinate (may be <= 0) to mm."""
    if isinstance(value, (int, float, bool)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{arg_name} requires Pint length Quantities, got {type(value).__name__}.'
        )
    try:
        val = float(value.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{arg_name} must be a length Quantity, got {value!r}.') from exc
    if not math.isfinite(val):
        raise ValueError(f'{arg_name} coordinate must be finite.')
    return val


def _angle_deg(value: Any, arg_name: str) -> float:
    """Convert strict Pint angle Quantity to degrees in (-75, 75)."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float, bool)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{arg_name} requires a Pint angle Quantity (e.g. 45 * degree), '
            f'got {type(value).__name__}.'
        )
    try:
        deg = float(value.to('degree').magnitude)
    except Exception as exc:
        raise TypeError(f'{arg_name} must be an angle Quantity, got {value!r}.') from exc
    if not math.isfinite(deg) or abs(deg) >= 75.0:
        raise ValueError(
            f'{arg_name} must be finite with |angle| < 75 deg, got {deg:.2f} deg.'
        )
    return deg


class StructuralProfile:
    """Base mixin for parametric structural cross-sections."""

    name: str
    standard: str
    density_kg_m3: float

    @property
    def area_mm2(self) -> float:
        raise NotImplementedError

    @property
    def ix_mm4(self) -> float:
        raise NotImplementedError

    @property
    def iy_mm4(self) -> float:
        raise NotImplementedError

    @property
    def sx_mm3(self) -> float:
        raise NotImplementedError

    @property
    def sy_mm3(self) -> float:
        raise NotImplementedError

    @property
    def linear_mass_kg_per_m(self) -> float:
        return self.area_mm2 * 1e-6 * self.density_kg_m3

    def section_properties(self) -> dict[str, float]:
        return {
            'area_mm2': round(self.area_mm2, 6),
            'ix_mm4': round(self.ix_mm4, 6),
            'iy_mm4': round(self.iy_mm4, 6),
            'sx_mm3': round(self.sx_mm3, 6),
            'sy_mm3': round(self.sy_mm3, 6),
            'linear_mass_kg_per_m': round(self.linear_mass_kg_per_m, 6),
        }


@dataclass(frozen=True)
class ISection(StructuralProfile):
    """Wide-flange / I-beam section (W-shape, HEA, IPE)."""

    depth_mm: float
    flange_width_mm: float
    web_thickness_mm: float
    flange_thickness_mm: float
    name: str = ''
    standard: str = 'custom'
    density_kg_m3: float = _STEEL_DENSITY_KG_M3

    def __init__(
        self,
        depth: Any,
        flange_width: Any,
        web_thickness: Any,
        flange_thickness: Any,
        *,
        name: str = '',
        standard: str = 'custom',
        density_kg_m3: float = _STEEL_DENSITY_KG_M3,
    ) -> None:
        d = _length_mm(depth, 'ISection.depth')
        bf = _length_mm(flange_width, 'ISection.flange_width')
        tw = _length_mm(web_thickness, 'ISection.web_thickness')
        tf = _length_mm(flange_thickness, 'ISection.flange_thickness')
        if 2.0 * tf >= d:
            raise ValueError('ISection: 2 * flange_thickness must be < depth.')
        if tw >= bf:
            raise ValueError('ISection: web_thickness must be < flange_width.')
        object.__setattr__(self, 'depth_mm', d)
        object.__setattr__(self, 'flange_width_mm', bf)
        object.__setattr__(self, 'web_thickness_mm', tw)
        object.__setattr__(self, 'flange_thickness_mm', tf)
        object.__setattr__(self, 'name', name or f'I_{d:.1f}x{bf:.1f}')
        object.__setattr__(self, 'standard', standard)
        object.__setattr__(self, 'density_kg_m3', float(density_kg_m3))

    @property
    def area_mm2(self) -> float:
        hw = self.depth_mm - 2.0 * self.flange_thickness_mm
        return 2.0 * self.flange_width_mm * self.flange_thickness_mm + hw * self.web_thickness_mm

    @property
    def ix_mm4(self) -> float:
        hw = self.depth_mm - 2.0 * self.flange_thickness_mm
        return (
            self.flange_width_mm * (self.depth_mm ** 3)
            - (self.flange_width_mm - self.web_thickness_mm) * (hw ** 3)
        ) / 12.0

    @property
    def iy_mm4(self) -> float:
        hw = self.depth_mm - 2.0 * self.flange_thickness_mm
        return (
            2.0 * self.flange_thickness_mm * (self.flange_width_mm ** 3)
            + hw * (self.web_thickness_mm ** 3)
        ) / 12.0

    @property
    def sx_mm3(self) -> float:
        return self.ix_mm4 / (self.depth_mm / 2.0)

    @property
    def sy_mm3(self) -> float:
        return self.iy_mm4 / (self.flange_width_mm / 2.0)

    def outer_polygon_mm(self) -> list[tuple[float, float]]:
        hb = self.flange_width_mm / 2.0
        hd = self.depth_mm / 2.0
        hw = self.web_thickness_mm / 2.0
        hi = hd - self.flange_thickness_mm
        return [
            (-hb, -hd), (hb, -hd), (hb, -hi), (hw, -hi),
            (hw, hi), (hb, hi), (hb, hd), (-hb, hd),
            (-hb, hi), (-hw, hi), (-hw, -hi), (-hb, -hi),
        ]


@dataclass(frozen=True)
class RectangularTube(StructuralProfile):
    """Hollow structural section (HSS / RHS / SHS)."""

    width_mm: float
    height_mm: float
    wall_thickness_mm: float
    name: str = ''
    standard: str = 'custom'
    density_kg_m3: float = _STEEL_DENSITY_KG_M3

    def __init__(
        self,
        width: Any,
        height: Any,
        wall_thickness: Any,
        *,
        name: str = '',
        standard: str = 'custom',
        density_kg_m3: float = _STEEL_DENSITY_KG_M3,
    ) -> None:
        b = _length_mm(width, 'RectangularTube.width')
        h = _length_mm(height, 'RectangularTube.height')
        t = _length_mm(wall_thickness, 'RectangularTube.wall_thickness')
        if 2.0 * t >= min(b, h):
            raise ValueError('RectangularTube: 2 * wall_thickness must be < min(width, height).')
        object.__setattr__(self, 'width_mm', b)
        object.__setattr__(self, 'height_mm', h)
        object.__setattr__(self, 'wall_thickness_mm', t)
        object.__setattr__(self, 'name', name or f'HSS_{b:.1f}x{h:.1f}x{t:.1f}')
        object.__setattr__(self, 'standard', standard)
        object.__setattr__(self, 'density_kg_m3', float(density_kg_m3))

    @property
    def area_mm2(self) -> float:
        bi = self.width_mm - 2.0 * self.wall_thickness_mm
        hi = self.height_mm - 2.0 * self.wall_thickness_mm
        return self.width_mm * self.height_mm - bi * hi

    @property
    def ix_mm4(self) -> float:
        bi = self.width_mm - 2.0 * self.wall_thickness_mm
        hi = self.height_mm - 2.0 * self.wall_thickness_mm
        return (self.width_mm * (self.height_mm ** 3) - bi * (hi ** 3)) / 12.0

    @property
    def iy_mm4(self) -> float:
        bi = self.width_mm - 2.0 * self.wall_thickness_mm
        hi = self.height_mm - 2.0 * self.wall_thickness_mm
        return (self.height_mm * (self.width_mm ** 3) - hi * (bi ** 3)) / 12.0

    @property
    def sx_mm3(self) -> float:
        return self.ix_mm4 / (self.height_mm / 2.0)

    @property
    def sy_mm3(self) -> float:
        return self.iy_mm4 / (self.width_mm / 2.0)

    def outer_polygon_mm(self) -> list[tuple[float, float]]:
        hb = self.width_mm / 2.0
        hh = self.height_mm / 2.0
        return [(-hb, -hh), (hb, -hh), (hb, hh), (-hb, hh)]

    def inner_polygon_mm(self) -> list[tuple[float, float]]:
        hb = self.width_mm / 2.0 - self.wall_thickness_mm
        hh = self.height_mm / 2.0 - self.wall_thickness_mm
        return [(-hb, -hh), (hb, -hh), (hb, hh), (-hb, hh)]


@dataclass(frozen=True)
class CircularTube(StructuralProfile):
    """Round pipe / circular hollow section (CHS)."""

    outer_diameter_mm: float
    wall_thickness_mm: float
    name: str = ''
    standard: str = 'custom'
    density_kg_m3: float = _STEEL_DENSITY_KG_M3

    def __init__(
        self,
        outer_diameter: Any,
        wall_thickness: Any,
        *,
        name: str = '',
        standard: str = 'custom',
        density_kg_m3: float = _STEEL_DENSITY_KG_M3,
    ) -> None:
        od = _length_mm(outer_diameter, 'CircularTube.outer_diameter')
        t = _length_mm(wall_thickness, 'CircularTube.wall_thickness')
        if 2.0 * t >= od:
            raise ValueError('CircularTube: 2 * wall_thickness must be < outer_diameter.')
        object.__setattr__(self, 'outer_diameter_mm', od)
        object.__setattr__(self, 'wall_thickness_mm', t)
        object.__setattr__(self, 'name', name or f'PIPE_{od:.1f}x{t:.1f}')
        object.__setattr__(self, 'standard', standard)
        object.__setattr__(self, 'density_kg_m3', float(density_kg_m3))

    @property
    def area_mm2(self) -> float:
        ro = self.outer_diameter_mm / 2.0
        ri = ro - self.wall_thickness_mm
        return math.pi * (ro * ro - ri * ri)

    @property
    def ix_mm4(self) -> float:
        ro = self.outer_diameter_mm / 2.0
        ri = ro - self.wall_thickness_mm
        return (math.pi / 4.0) * (ro ** 4 - ri ** 4)

    @property
    def iy_mm4(self) -> float:
        return self.ix_mm4

    @property
    def sx_mm3(self) -> float:
        return self.ix_mm4 / (self.outer_diameter_mm / 2.0)

    @property
    def sy_mm3(self) -> float:
        return self.sx_mm3


@dataclass(frozen=True)
class AngleIron(StructuralProfile):
    """Equal or unequal L-angle section."""

    leg_a_mm: float
    leg_b_mm: float
    thickness_mm: float
    name: str = ''
    standard: str = 'custom'
    density_kg_m3: float = _STEEL_DENSITY_KG_M3

    def __init__(
        self,
        leg_a: Any,
        leg_b: Any,
        thickness: Any,
        *,
        name: str = '',
        standard: str = 'custom',
        density_kg_m3: float = _STEEL_DENSITY_KG_M3,
    ) -> None:
        a = _length_mm(leg_a, 'AngleIron.leg_a')
        b = _length_mm(leg_b, 'AngleIron.leg_b')
        t = _length_mm(thickness, 'AngleIron.thickness')
        if t >= min(a, b):
            raise ValueError('AngleIron: thickness must be < min(leg_a, leg_b).')
        object.__setattr__(self, 'leg_a_mm', a)
        object.__setattr__(self, 'leg_b_mm', b)
        object.__setattr__(self, 'thickness_mm', t)
        object.__setattr__(self, 'name', name or f'L_{a:.1f}x{b:.1f}x{t:.1f}')
        object.__setattr__(self, 'standard', standard)
        object.__setattr__(self, 'density_kg_m3', float(density_kg_m3))

    def _centroid_mm(self) -> tuple[float, float]:
        a, b, t = self.leg_a_mm, self.leg_b_mm, self.thickness_mm
        a1 = b * t
        a2 = t * (a - t)
        xc = (a1 * (b / 2.0) + a2 * (t / 2.0)) / (a1 + a2)
        yc = (a1 * (t / 2.0) + a2 * (t + (a - t) / 2.0)) / (a1 + a2)
        return xc, yc

    @property
    def area_mm2(self) -> float:
        return (self.leg_a_mm + self.leg_b_mm - self.thickness_mm) * self.thickness_mm

    @property
    def ix_mm4(self) -> float:
        a, b, t = self.leg_a_mm, self.leg_b_mm, self.thickness_mm
        _, yc = self._centroid_mm()
        a1, y1 = b * t, t / 2.0
        a2, y2 = t * (a - t), t + (a - t) / 2.0
        i1 = (b * (t ** 3)) / 12.0 + a1 * ((y1 - yc) ** 2)
        i2 = (t * ((a - t) ** 3)) / 12.0 + a2 * ((y2 - yc) ** 2)
        return i1 + i2

    @property
    def iy_mm4(self) -> float:
        a, b, t = self.leg_a_mm, self.leg_b_mm, self.thickness_mm
        xc, _ = self._centroid_mm()
        a1, x1 = b * t, b / 2.0
        a2, x2 = t * (a - t), t / 2.0
        i1 = (t * (b ** 3)) / 12.0 + a1 * ((x1 - xc) ** 2)
        i2 = ((a - t) * (t ** 3)) / 12.0 + a2 * ((x2 - xc) ** 2)
        return i1 + i2

    @property
    def sx_mm3(self) -> float:
        _, yc = self._centroid_mm()
        return self.ix_mm4 / max(yc, self.leg_a_mm - yc)

    @property
    def sy_mm3(self) -> float:
        xc, _ = self._centroid_mm()
        return self.iy_mm4 / max(xc, self.leg_b_mm - xc)

    def outer_polygon_mm(self) -> list[tuple[float, float]]:
        a, b, t = self.leg_a_mm, self.leg_b_mm, self.thickness_mm
        xc, yc = self._centroid_mm()
        pts = [(0.0, 0.0), (b, 0.0), (b, t), (t, t), (t, a), (0.0, a)]
        return [(x - xc, y - yc) for x, y in pts]


@dataclass(frozen=True)
class CChannel(StructuralProfile):
    """Standard C-channel section."""

    depth_mm: float
    flange_width_mm: float
    web_thickness_mm: float
    flange_thickness_mm: float
    name: str = ''
    standard: str = 'custom'
    density_kg_m3: float = _STEEL_DENSITY_KG_M3

    def __init__(
        self,
        depth: Any,
        flange_width: Any,
        web_thickness: Any,
        flange_thickness: Any,
        *,
        name: str = '',
        standard: str = 'custom',
        density_kg_m3: float = _STEEL_DENSITY_KG_M3,
    ) -> None:
        d = _length_mm(depth, 'CChannel.depth')
        bf = _length_mm(flange_width, 'CChannel.flange_width')
        tw = _length_mm(web_thickness, 'CChannel.web_thickness')
        tf = _length_mm(flange_thickness, 'CChannel.flange_thickness')
        if 2.0 * tf >= d:
            raise ValueError('CChannel: 2 * flange_thickness must be < depth.')
        if tw >= bf:
            raise ValueError('CChannel: web_thickness must be < flange_width.')
        object.__setattr__(self, 'depth_mm', d)
        object.__setattr__(self, 'flange_width_mm', bf)
        object.__setattr__(self, 'web_thickness_mm', tw)
        object.__setattr__(self, 'flange_thickness_mm', tf)
        object.__setattr__(self, 'name', name or f'C_{d:.1f}x{bf:.1f}')
        object.__setattr__(self, 'standard', standard)
        object.__setattr__(self, 'density_kg_m3', float(density_kg_m3))

    def _xc_mm(self) -> float:
        hw = self.depth_mm - 2.0 * self.flange_thickness_mm
        a_flanges = 2.0 * self.flange_width_mm * self.flange_thickness_mm
        a_web = hw * self.web_thickness_mm
        return (
            a_flanges * (self.flange_width_mm / 2.0)
            + a_web * (self.web_thickness_mm / 2.0)
        ) / (a_flanges + a_web)

    @property
    def area_mm2(self) -> float:
        hw = self.depth_mm - 2.0 * self.flange_thickness_mm
        return 2.0 * self.flange_width_mm * self.flange_thickness_mm + hw * self.web_thickness_mm

    @property
    def ix_mm4(self) -> float:
        hw = self.depth_mm - 2.0 * self.flange_thickness_mm
        return (
            self.flange_width_mm * (self.depth_mm ** 3)
            - (self.flange_width_mm - self.web_thickness_mm) * (hw ** 3)
        ) / 12.0

    @property
    def iy_mm4(self) -> float:
        hw = self.depth_mm - 2.0 * self.flange_thickness_mm
        xc = self._xc_mm()
        a_f = self.flange_width_mm * self.flange_thickness_mm
        a_w = hw * self.web_thickness_mm
        i_flanges = 2.0 * (
            (self.flange_thickness_mm * (self.flange_width_mm ** 3)) / 12.0
            + a_f * ((self.flange_width_mm / 2.0 - xc) ** 2)
        )
        i_web = (hw * (self.web_thickness_mm ** 3)) / 12.0 + a_w * (
            (self.web_thickness_mm / 2.0 - xc) ** 2
        )
        return i_flanges + i_web

    @property
    def sx_mm3(self) -> float:
        return self.ix_mm4 / (self.depth_mm / 2.0)

    @property
    def sy_mm3(self) -> float:
        xc = self._xc_mm()
        return self.iy_mm4 / max(xc, self.flange_width_mm - xc)

    def outer_polygon_mm(self) -> list[tuple[float, float]]:
        d, bf, tw, tf = (
            self.depth_mm,
            self.flange_width_mm,
            self.web_thickness_mm,
            self.flange_thickness_mm,
        )
        xc = self._xc_mm()
        hd = d / 2.0
        pts = [
            (0.0, -hd), (bf, -hd), (bf, -hd + tf), (tw, -hd + tf),
            (tw, hd - tf), (bf, hd - tf), (bf, hd), (0.0, hd),
        ]
        return [(x - xc, y) for x, y in pts]


# ── Built-in AISC / ISO Standard Catalog ─────────────────────────────────────

def _cat_in(v: float) -> _CatalogLengthMM:
    return _CatalogLengthMM(v * _INCH_MM)


def _cat_mm(v: float) -> _CatalogLengthMM:
    return _CatalogLengthMM(v)


STRUCTURAL_CATALOG: dict[str, StructuralProfile] = {
    'W8x18': ISection(
        _cat_in(8.14), _cat_in(5.25), _cat_in(0.230), _cat_in(0.330),
        name='W8x18', standard='AISC',
    ),
    'HSS_2x2x0.125': RectangularTube(
        _cat_in(2.0), _cat_in(2.0), _cat_in(0.125),
        name='HSS_2x2x0.125', standard='AISC',
    ),
    'L2x2x0.25': AngleIron(
        _cat_in(2.0), _cat_in(2.0), _cat_in(0.25),
        name='L2x2x0.25', standard='AISC',
    ),
    'C6x8.2': CChannel(
        _cat_in(6.0), _cat_in(1.92), _cat_in(0.200), _cat_in(0.343),
        name='C6x8.2', standard='AISC',
    ),
    'PIPE_2_SCH40': CircularTube(
        _cat_in(2.375), _cat_in(0.154),
        name='PIPE_2_SCH40', standard='AISC',
    ),
    'ISO_HEA100': ISection(
        _cat_mm(96.0), _cat_mm(100.0), _cat_mm(5.0), _cat_mm(8.0),
        name='ISO_HEA100', standard='ISO',
    ),
}

_CATALOG_LOWER: dict[str, str] = {k.lower(): k for k in STRUCTURAL_CATALOG}


def get_structural_profile(designation: str) -> StructuralProfile:
    """Look up a built-in AISC/ISO structural profile by designation."""
    if not isinstance(designation, str) or not designation.strip():
        raise ValueError('Profile designation must be a non-empty string.')
    key = _CATALOG_LOWER.get(designation.strip().lower())
    if key is None:
        raise KeyError(
            f'Unknown structural profile {designation!r}; '
            f'available: {sorted(STRUCTURAL_CATALOG)}.'
        )
    return STRUCTURAL_CATALOG[key]


# ── StructuralMember & Weldment BOM Cut-List ─────────────────────────────────

@dataclass(frozen=True)
class StructuralMember:
    """One structural weldment member with optional start/end miter trims."""

    profile: StructuralProfile
    start_mm: tuple[float, float, float]
    end_mm: tuple[float, float, float]
    start_miter_deg: float = 0.0
    end_miter_deg: float = 0.0
    name: str = ''
    material: str = 'A36 Steel'

    def __init__(
        self,
        profile: StructuralProfile | str,
        start: tuple[Any, Any, Any],
        end: tuple[Any, Any, Any],
        *,
        start_miter_angle: Any = None,
        end_miter_angle: Any = None,
        name: str = '',
        material: str = 'A36 Steel',
    ) -> None:
        prof = get_structural_profile(profile) if isinstance(profile, str) else profile
        if not isinstance(prof, StructuralProfile):
            raise TypeError(
                f'StructuralMember.profile must be a StructuralProfile or catalog name, '
                f'got {type(profile).__name__}.'
            )
        if not isinstance(start, (tuple, list)) or len(start) != 3:
            raise TypeError('StructuralMember.start must be a 3-tuple of length Quantities.')
        if not isinstance(end, (tuple, list)) or len(end) != 3:
            raise TypeError('StructuralMember.end must be a 3-tuple of length Quantities.')

        s_mm = tuple(_coord_mm(c, 'StructuralMember.start') for c in start)
        e_mm = tuple(_coord_mm(c, 'StructuralMember.end') for c in end)
        dx, dy, dz = e_mm[0] - s_mm[0], e_mm[1] - s_mm[1], e_mm[2] - s_mm[2]
        if math.sqrt(dx * dx + dy * dy + dz * dz) <= 1e-6:
            raise ValueError('StructuralMember: start and end points must be distinct.')

        sm = _angle_deg(start_miter_angle, 'StructuralMember.start_miter_angle')
        em = _angle_deg(end_miter_angle, 'StructuralMember.end_miter_angle')

        object.__setattr__(self, 'profile', prof)
        object.__setattr__(self, 'start_mm', s_mm)
        object.__setattr__(self, 'end_mm', e_mm)
        object.__setattr__(self, 'start_miter_deg', sm)
        object.__setattr__(self, 'end_miter_deg', em)
        object.__setattr__(self, 'name', str(name or prof.name))
        object.__setattr__(self, 'material', str(material))

    @property
    def length_mm(self) -> float:
        dx = self.end_mm[0] - self.start_mm[0]
        dy = self.end_mm[1] - self.start_mm[1]
        dz = self.end_mm[2] - self.start_mm[2]
        return math.sqrt(dx * dx + dy * dy + dz * dz)

    @property
    def unit_axis(self) -> tuple[float, float, float]:
        L = self.length_mm
        return (
            (self.end_mm[0] - self.start_mm[0]) / L,
            (self.end_mm[1] - self.start_mm[1]) / L,
            (self.end_mm[2] - self.start_mm[2]) / L,
        )

    @property
    def mass_kg(self) -> float:
        return self.profile.linear_mass_kg_per_m * (self.length_mm / 1000.0)


@dataclass(frozen=True)
class CutListItem:
    """One grouped row in a Weldment BOM Cut-List."""

    item_no: int
    profile: str
    standard: str
    material: str
    quantity: int
    length_mm: float
    start_miter_deg: float
    end_miter_deg: float
    unit_mass_kg: float
    total_length_mm: float
    total_mass_kg: float
    member_names: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            'item_no': self.item_no,
            'profile': self.profile,
            'standard': self.standard,
            'material': self.material,
            'quantity': self.quantity,
            'length_mm': round(self.length_mm, 3),
            'start_miter_deg': round(self.start_miter_deg, 3),
            'end_miter_deg': round(self.end_miter_deg, 3),
            'unit_mass_kg': round(self.unit_mass_kg, 4),
            'total_length_mm': round(self.total_length_mm, 3),
            'total_mass_kg': round(self.total_mass_kg, 4),
            'member_names': list(self.member_names),
        }


@dataclass(frozen=True)
class WeldmentCutList:
    """Grouped Weldment BOM Cut-List with deterministic dict/JSON/CSV export."""

    items: tuple[CutListItem, ...] = field(default_factory=tuple)

    @property
    def total_members(self) -> int:
        return sum(i.quantity for i in self.items)

    @property
    def total_length_mm(self) -> float:
        return sum(i.total_length_mm for i in self.items)

    @property
    def total_mass_kg(self) -> float:
        return sum(i.total_mass_kg for i in self.items)

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_items': len(self.items),
            'total_members': self.total_members,
            'total_length_mm': round(self.total_length_mm, 3),
            'total_mass_kg': round(self.total_mass_kg, 4),
            'items': [i.as_dict() for i in self.items],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    def to_csv(self) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            'item_no', 'profile', 'standard', 'material', 'quantity',
            'length_mm', 'start_miter_deg', 'end_miter_deg',
            'unit_mass_kg', 'total_length_mm', 'total_mass_kg',
        ])
        for it in self.items:
            writer.writerow([
                it.item_no, it.profile, it.standard, it.material, it.quantity,
                f'{it.length_mm:.3f}', f'{it.start_miter_deg:.2f}', f'{it.end_miter_deg:.2f}',
                f'{it.unit_mass_kg:.4f}', f'{it.total_length_mm:.3f}', f'{it.total_mass_kg:.4f}',
            ])
        return buf.getvalue()


def build_weldment_cut_list(members: Iterable[StructuralMember]) -> WeldmentCutList:
    """Group structural members into a deterministic Weldment BOM Cut-List."""
    groups: dict[tuple, list[StructuralMember]] = {}
    for m in members:
        m_pair = tuple(sorted((round(abs(m.start_miter_deg), 2), round(abs(m.end_miter_deg), 2))))
        key = (m.profile.name, m.profile.standard, m.material, round(m.length_mm, 3), m_pair)
        groups.setdefault(key, []).append(m)

    items: list[CutListItem] = []
    for idx, key in enumerate(sorted(groups.keys()), start=1):
        grp = groups[key]
        rep = grp[0]
        qty = len(grp)
        items.append(CutListItem(
            item_no=idx,
            profile=rep.profile.name,
            standard=rep.profile.standard,
            material=rep.material,
            quantity=qty,
            length_mm=rep.length_mm,
            start_miter_deg=key[4][0],
            end_miter_deg=key[4][1],
            unit_mass_kg=rep.mass_kg,
            total_length_mm=rep.length_mm * qty,
            total_mass_kg=rep.mass_kg * qty,
            member_names=tuple(m.name for m in grp),
        ))
    return WeldmentCutList(items=tuple(items))


# ── Lazy-OCC 3-D Structural Solid Builder ────────────────────────────────────

def _wire_from_polygon_2d(pts: list[tuple[float, float]], ax2):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCC.Core.gp import gp_Pnt

    origin = ax2.Location()
    ux, vx = ax2.XDirection(), ax2.YDirection()
    gp_pts = [
        gp_Pnt(
            origin.X() + x * ux.X() + y * vx.X(),
            origin.Y() + x * ux.Y() + y * vx.Y(),
            origin.Z() + x * ux.Z() + y * vx.Z(),
        )
        for x, y in pts
    ]
    wb = BRepBuilderAPI_MakeWire()
    n = len(gp_pts)
    for i in range(n):
        wb.Add(BRepBuilderAPI_MakeEdge(gp_pts[i], gp_pts[(i + 1) % n]).Edge())
    return wb.Wire()


def build_member_shape(member: StructuralMember):
    """Build a watertight 3-D OCCT solid for ``member`` (with optional miter trims).

    Lazily imports ``OCC.Core`` so plain-tier code never depends on OCC.
    """
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Transform,
    )
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Ax3, gp_Circ, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    ax = member.unit_axis
    z_dir = gp_Dir(ax[0], ax[1], ax[2])
    start_pt = gp_Pnt(*member.start_mm)
    ax2 = gp_Ax2(start_pt, z_dir)

    prof = member.profile
    if isinstance(prof, CircularTube):
        ro = prof.outer_diameter_mm / 2.0
        ri = ro - prof.wall_thickness_mm
        outer_w = BRepBuilderAPI_MakeWire(
            BRepBuilderAPI_MakeEdge(gp_Circ(ax2, ro)).Edge()
        ).Wire()
        inner_w = BRepBuilderAPI_MakeWire(
            BRepBuilderAPI_MakeEdge(gp_Circ(ax2, ri)).Edge()
        ).Wire()
        inner_w.Reverse()
        fb = BRepBuilderAPI_MakeFace(outer_w)
        fb.Add(inner_w)
        face = fb.Face()
    else:
        outer_w = _wire_from_polygon_2d(prof.outer_polygon_mm(), ax2)
        fb = BRepBuilderAPI_MakeFace(outer_w)
        if isinstance(prof, RectangularTube):
            inner_w = _wire_from_polygon_2d(prof.inner_polygon_mm(), ax2)
            inner_w.Reverse()
            fb.Add(inner_w)
        face = fb.Face()

    axis_vec = gp_Vec(ax[0], ax[1], ax[2])
    ext = max(200.0, member.length_mm * 0.25) if (
        member.start_miter_deg != 0.0 or member.end_miter_deg != 0.0
    ) else 0.0

    if ext > 0.0:
        shift = gp_Trsf()
        shift.SetTranslation(axis_vec.Multiplied(-ext))
        face = BRepBuilderAPI_Transform(face, shift, True).Shape()

    solid = BRepPrimAPI_MakePrism(
        face, axis_vec.Multiplied(member.length_mm + 2.0 * ext)
    ).Shape()

    # Apply miter trim planes at start and/or end
    def _trim_end(shape, pt: gp_Pnt, outward_dir: gp_Dir, miter_deg: float):
        if abs(miter_deg) < 1e-6:
            return shape
        # Tilt the cutting plane normal by miter_deg around local Y axis
        tilt = gp_Trsf()
        tilt.SetRotation(gp_Ax1(pt, ax2.YDirection()), math.radians(miter_deg))
        cut_dir = outward_dir.Transformed(tilt)
        cut_ax2 = gp_Ax2(pt, cut_dir)
        box_sz = max(500.0, member.length_mm)
        half = BRepPrimAPI_MakeBox(
            gp_Pnt(-box_sz / 2.0, -box_sz / 2.0, 0.0),
            gp_Pnt(box_sz / 2.0, box_sz / 2.0, box_sz),
        ).Solid()
        place = gp_Trsf()
        place.SetTransformation(
            gp_Ax3(cut_ax2),
            gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        )
        cutter = BRepBuilderAPI_Transform(half, place, True).Shape()
        op = BRepAlgoAPI_Cut(shape, cutter)
        op.Build()
        if not op.IsDone():
            raise RuntimeError(f'Miter cut failed for member {member.name!r}.')
        return op.Shape()

    if ext > 0.0:
        # Trim back un-mitered ends cleanly at 0 deg too
        solid = _trim_end(
            solid, start_pt, z_dir.Reversed(),
            member.start_miter_deg if member.start_miter_deg != 0.0 else 1e-4,
        )
        end_pt = gp_Pnt(*member.end_mm)
        solid = _trim_end(
            solid, end_pt, z_dir,
            member.end_miter_deg if member.end_miter_deg != 0.0 else 1e-4,
        )

    if not BRepCheck_Analyzer(solid).IsValid():
        raise RuntimeError(f'Structural member {member.name!r} failed BRepCheck_Analyzer.')
    return solid
