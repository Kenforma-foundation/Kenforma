"""OCC parametric wing / blade lofted airfoil builder (NACA 4-digit).

Pure-Python + NumPy aerodynamics & geometry:
- NACA 4-digit airfoil coordinate generator (cosine-spaced closed contour).
- Tapered & twisted wing planform sizing (MAC, aspect ratio, taper ratio,
  finite-wing Oswald lift & induced drag, L/D, and root bending moment).

OCC B-Rep builder (``build_airfoil_wing_occ``, lazy OCC imports only):
- Root-to-tip tapered, swept, and twisted NACA airfoil loft via
  ``BRepOffsetAPI_ThruSections(True, True)`` with ``BRepCheck_Analyzer``
  validity, volume, and bounding-box checks.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from pint import Quantity

from kenforma.units import mm


def _length_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 200 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {mag!r}.')
    return mag


def _pos_float(val: Any, name: str) -> float:
    fval = float(val)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return fval


def parse_naca4_code(code: str) -> tuple[float, float, float]:
    """Parse a 4-digit NACA airfoil code into ``(max_camber, camber_pos, thickness)``."""
    s = str(code).strip()
    if len(s) != 4 or not s.isdigit():
        raise ValueError(f'NACA 4-digit code must be 4 digits (e.g. "2412"), got {code!r}.')
    m = int(s[0]) / 100.0
    p = int(s[1]) / 10.0
    t = int(s[2:4]) / 100.0
    if t <= 0.0:
        raise ValueError(f'NACA thickness digits must be > 0, got {code!r}.')
    if m > 0.0 and (p <= 0.0 or p >= 1.0):
        raise ValueError(f'NACA camber position digit must be 1..9 when camber > 0, got {code!r}.')
    return m, p, t


def generate_naca4_coordinates(
    code: str = '2412',
    n_points_per_surface: int = 24,
    closed_te: bool = True,
) -> tuple[tuple[float, float], ...]:
    """Generate unit-chord closed NACA 4-digit airfoil coordinates (upper TE->LE, lower LE->TE)."""
    m, p, t = parse_naca4_code(code)
    n = int(n_points_per_surface)
    if n < 8:
        raise ValueError(f'n_points_per_surface must be >= 8, got {n_points_per_surface!r}.')

    beta = np.linspace(0.0, math.pi, n)
    xc = 0.5 * (1.0 - np.cos(beta))
    a4 = -0.1036 if closed_te else -0.1015
    yt = 5.0 * t * (
        0.2969 * np.sqrt(np.maximum(xc, 0.0))
        - 0.1260 * xc
        - 0.3516 * (xc ** 2)
        + 0.2843 * (xc ** 3)
        + a4 * (xc ** 4)
    )

    yc = np.zeros_like(xc)
    dyc = np.zeros_like(xc)
    if m > 0.0 and p > 0.0:
        front = xc < p
        back = ~front
        yc[front] = (m / (p ** 2)) * (2.0 * p * xc[front] - xc[front] ** 2)
        dyc[front] = (2.0 * m / (p ** 2)) * (p - xc[front])
        yc[back] = (m / ((1.0 - p) ** 2)) * ((1.0 - 2.0 * p) + 2.0 * p * xc[back] - xc[back] ** 2)
        dyc[back] = (2.0 * m / ((1.0 - p) ** 2)) * (p - xc[back])

    theta = np.arctan(dyc)
    xu = xc - yt * np.sin(theta)
    yu = yc + yt * np.cos(theta)
    xl = xc + yt * np.sin(theta)
    yl = yc - yt * np.cos(theta)

    # Assemble closed loop: TE -> upper -> LE -> lower -> (just before TE)
    pts: list[tuple[float, float]] = []
    for i in range(n - 1, -1, -1):
        pts.append((float(xu[i]), float(yu[i])))
    for i in range(1, n - 1):
        pts.append((float(xl[i]), float(yl[i])))
    return tuple(pts)


def airfoil_unit_area(coords: tuple[tuple[float, float], ...]) -> float:
    """Compute dimensionless cross-sectional area of a unit-chord airfoil loop."""
    arr = np.asarray(coords, dtype=float)
    x, y = arr[:, 0], arr[:, 1]
    return 0.5 * abs(float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)))


@dataclass(frozen=True)
class WingPlanformResult:
    """Tapered/twisted wing planform geometry, aerodynamics, and root bending moment."""

    naca_code: str
    semi_span_mm: float
    full_span_mm: float
    root_chord_mm: float
    tip_chord_mm: float
    taper_ratio: float
    mac_mm: float
    wing_area_m2: float
    aspect_ratio: float
    cl: float
    cd_induced: float
    cd_total: float
    l_over_d: float
    lift_n: float
    drag_n: float
    root_bending_moment_nm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'naca_code': self.naca_code,
            'semi_span_mm': round(self.semi_span_mm, 4),
            'full_span_mm': round(self.full_span_mm, 4),
            'root_chord_mm': round(self.root_chord_mm, 4),
            'tip_chord_mm': round(self.tip_chord_mm, 4),
            'taper_ratio': round(self.taper_ratio, 4),
            'mac_mm': round(self.mac_mm, 4),
            'wing_area_m2': round(self.wing_area_m2, 6),
            'aspect_ratio': round(self.aspect_ratio, 4),
            'cl': round(self.cl, 4),
            'cd_induced': round(self.cd_induced, 6),
            'cd_total': round(self.cd_total, 6),
            'l_over_d': round(self.l_over_d, 4),
            'lift_n': round(self.lift_n, 4),
            'drag_n': round(self.drag_n, 4),
            'root_bending_moment_nm': round(self.root_bending_moment_nm, 4),
        }


@dataclass(frozen=True)
class OCCAirfoilWingResult:
    """OCC B-Rep lofted NACA wing solid coupled with planform sizing."""

    shape: Any
    valid: bool
    solid_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    planform_result: WingPlanformResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'valid': self.valid,
            'solid_volume_mm3': round(self.solid_volume_mm3, 4),
            'bbox_mm': [round(v, 4) for v in self.bbox_mm],
            'planform_result': self.planform_result.to_dict(),
        }


def size_wing_planform(
    semi_span: Any = 600.0 * mm,
    root_chord: Any = 220.0 * mm,
    tip_chord: Any = 120.0 * mm,
    naca_code: str = '2412',
    twist_deg: float = -2.0,
    airspeed_m_s: float = 45.0,
    alpha_deg: float = 4.0,
    air_density_kg_m3: float = 1.225,
    oswald_e: float = 0.82,
    cd0: float = 0.015,
) -> WingPlanformResult:
    """Size a tapered, twisted finite wing for MAC, Oswald lift/drag, and root bending."""
    m, _p, _t = parse_naca4_code(naca_code)
    b_half_mm = _length_mm(semi_span, 'semi_span')
    c_root_mm = _length_mm(root_chord, 'root_chord')
    c_tip_mm = _length_mm(tip_chord, 'tip_chord')
    v_ms = _pos_float(airspeed_m_s, 'airspeed_m_s')
    rho = _pos_float(air_density_kg_m3, 'air_density_kg_m3')
    e_osw = _pos_float(oswald_e, 'oswald_e')
    if e_osw > 1.0:
        raise ValueError(f'oswald_e must be in (0, 1], got {oswald_e!r}.')
    cd0_f = float(cd0)
    if not math.isfinite(cd0_f) or cd0_f < 0.0:
        raise ValueError(f'cd0 must be finite and >= 0, got {cd0!r}.')

    full_span_mm = 2.0 * b_half_mm
    taper = c_tip_mm / c_root_mm
    mac_mm = (2.0 / 3.0) * c_root_mm * (1.0 + taper + taper ** 2) / (1.0 + taper)
    s_m2 = 0.5 * (c_root_mm + c_tip_mm) * full_span_mm * 1e-6
    ar = ((full_span_mm * 1e-3) ** 2) / s_m2

    alpha_l0_deg = -1.1 * (m * 100.0)
    a_3d = (2.0 * math.pi) / (1.0 + 2.0 / (e_osw * ar))
    eff_alpha_rad = math.radians(float(alpha_deg) - alpha_l0_deg + 0.5 * float(twist_deg))
    cl = a_3d * eff_alpha_rad
    cd_i = (cl ** 2) / (math.pi * e_osw * ar)
    cd_tot = cd0_f + cd_i
    l_over_d = cl / cd_tot if cd_tot > 1e-12 else 0.0

    q_dyn = 0.5 * rho * (v_ms ** 2)
    lift_n = q_dyn * s_m2 * cl
    drag_n = q_dyn * s_m2 * cd_tot
    y_cp_m = (b_half_mm * 1e-3 / 3.0) * (1.0 + 2.0 * taper) / (1.0 + taper)
    root_bm_nm = (0.5 * lift_n) * y_cp_m

    return WingPlanformResult(
        naca_code=str(naca_code).strip(),
        semi_span_mm=b_half_mm,
        full_span_mm=full_span_mm,
        root_chord_mm=c_root_mm,
        tip_chord_mm=c_tip_mm,
        taper_ratio=taper,
        mac_mm=mac_mm,
        wing_area_m2=s_m2,
        aspect_ratio=ar,
        cl=cl,
        cd_induced=cd_i,
        cd_total=cd_tot,
        l_over_d=l_over_d,
        lift_n=lift_n,
        drag_n=drag_n,
        root_bending_moment_nm=root_bm_nm,
    )


def _transform_section_3d(
    unit_coords: tuple[tuple[float, float], ...],
    chord_mm: float,
    y_span_mm: float,
    x_le_mm: float,
    twist_deg: float,
) -> list[tuple[float, float, float]]:
    rad = math.radians(twist_deg)
    ct, st = math.cos(rad), math.sin(rad)
    pivot = 0.25 * chord_mm
    pts_3d: list[tuple[float, float, float]] = []
    for ux, uz in unit_coords:
        dx = ux * chord_mm - pivot
        dz = uz * chord_mm
        rx = dx * ct + dz * st + pivot + x_le_mm
        rz = -dx * st + dz * ct
        pts_3d.append((rx, y_span_mm, rz))
    return pts_3d


def build_airfoil_wing_occ(
    semi_span: Any = 600.0 * mm,
    root_chord: Any = 220.0 * mm,
    tip_chord: Any = 120.0 * mm,
    naca_code: str = '2412',
    twist_deg: float = -2.0,
    sweep_le_deg: float = 10.0,
    n_points_per_surface: int = 24,
    airspeed_m_s: float = 45.0,
    alpha_deg: float = 4.0,
) -> OCCAirfoilWingResult:
    """Build a valid OCC B-Rep lofted NACA 4-digit tapered/twisted semi-wing solid."""
    planform = size_wing_planform(
        semi_span=semi_span,
        root_chord=root_chord,
        tip_chord=tip_chord,
        naca_code=naca_code,
        twist_deg=twist_deg,
        airspeed_m_s=airspeed_m_s,
        alpha_deg=alpha_deg,
    )
    unit_coords = generate_naca4_coordinates(naca_code, n_points_per_surface=n_points_per_surface, closed_te=True)
    x_tip_le = planform.semi_span_mm * math.tan(math.radians(float(sweep_le_deg)))

    root_pts = _transform_section_3d(unit_coords, planform.root_chord_mm, 0.0, 0.0, 0.0)
    tip_pts = _transform_section_3d(unit_coords, planform.tip_chord_mm, planform.semi_span_mm, x_tip_le, float(twist_deg))

    # Lazy OCC imports — never imported at module load time.
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Pnt

    loft = BRepOffsetAPI_ThruSections(True, True)
    for sec_pts in (root_pts, tip_pts):
        poly = BRepBuilderAPI_MakePolygon()
        for x, y, z in sec_pts:
            poly.Add(gp_Pnt(x, y, z))
        poly.Close()
        loft.AddWire(poly.Wire())
    loft.Build()
    solid = loft.Shape()

    valid = bool(BRepCheck_Analyzer(solid).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    vol = abs(float(props.Mass()))

    box = Bnd_Box()
    brepbndlib.Add(solid, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return OCCAirfoilWingResult(
        shape=solid,
        valid=valid,
        solid_volume_mm3=vol,
        bbox_mm=(float(xmin), float(ymin), float(zmin), float(xmax), float(ymax), float(zmax)),
        planform_result=planform,
    )
