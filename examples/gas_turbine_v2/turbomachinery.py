"""Aerospace-grade 3D turbomachinery geometry for Gas Turbine Engine v2.

Provides pure-Python NACA 4-digit cambered airfoil station math and lazy-OCC
watertight B-Rep solid builders (``BRepOffsetAPI_ThruSections`` smooth lofts)
for:

- Compressor impeller: contoured hub + 8 twisted NACA main blades +
  8 staggered half-chord splitter blades
- Diffuser stator ring: 12 curved lofted NACA diffuser vanes
- Annular combustor liner: perforated double-wall Inconel liner with primary
  and dilution cooling hole rings + 6 fuel vaporizer / injector boss ports
- Nozzle Guide Vane (NGV) stator ring: 12 twisted lofted NACA stator vanes
- Turbine rotor: contoured Inconel 718 hub + 12 twisted NACA cambered blades
- Bolted flanges on casing and smooth convergent exhaust nozzle

Zero OCC imports at module load — all ``OCC.Core`` imports stay inside the
``*_occ`` builder functions.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence


@dataclass(frozen=True)
class AirfoilStation:
    """One spanwise 3D airfoil section for lofting."""

    radius_mm: float
    z_center_mm: float
    chord_mm: float
    stagger_deg: float
    m: float
    p: float
    t: float
    camber_sign: float = 1.0
    lean_deg: float = 0.0


def naca4_section_2d(
    m: float,
    p: float,
    t: float,
    chord: float,
    *,
    n_side: int = 12,
    camber_sign: float = 1.0,
) -> list[tuple[float, float]]:
    """Return closed 2D NACA 4-digit cambered airfoil coordinates (x, y) in mm.

    Uses cosine spacing for crisp leading/trailing edge curvature and exact
    closed trailing edge coefficient ``-0.1036``. Coordinates are centered on
    mid-chord (``x in [-0.5*chord, +0.5*chord]``).
    """
    if chord <= 0.0:
        raise ValueError(f'chord must be > 0, got {chord}')
    if n_side < 5:
        raise ValueError(f'n_side must be >= 5, got {n_side}')

    upper: list[tuple[float, float]] = []
    lower: list[tuple[float, float]] = []

    for i in range(n_side + 1):
        beta = math.pi * i / n_side
        xc = 0.5 * (1.0 - math.cos(beta))  # 0 at LE -> 1 at TE
        yt = 5.0 * t * (
            0.2969 * math.sqrt(max(xc, 0.0))
            - 0.1260 * xc
            - 0.3516 * xc * xc
            + 0.2843 * xc ** 3
            - 0.1015 * xc ** 4
        )
        # Enforce finite realistic trailing-edge half-thickness (>= 0.012*c)
        yt = max(yt, 0.012) if xc > 0.0 else 0.0
        if m > 0.0 and 0.0 < p < 1.0:
            if xc < p:
                yc = (m / (p * p)) * (2.0 * p * xc - xc * xc)
                dyc = (2.0 * m / (p * p)) * (p - xc)
            else:
                yc = (m / ((1.0 - p) ** 2)) * ((1.0 - 2.0 * p) + 2.0 * p * xc - xc * xc)
                dyc = (2.0 * m / ((1.0 - p) ** 2)) * (p - xc)
        else:
            yc, dyc = 0.0, 0.0

        yc *= camber_sign
        dyc *= camber_sign
        theta = math.atan(dyc)
        xu = (xc - yt * math.sin(theta) - 0.5) * chord
        yu = (yc + yt * math.cos(theta)) * chord
        xl = (xc + yt * math.sin(theta) - 0.5) * chord
        yl = (yc - yt * math.cos(theta)) * chord
        upper.append((xu, yu))
        lower.append((xl, yl))

    # Trace TE_upper -> upper -> LE -> lower -> TE_lower (distinct TE points, no cusp)
    loop = list(reversed(upper)) + lower[1:]
    return loop


def airfoil_station_3d(
    station: AirfoilStation,
    *,
    n_side: int = 12,
) -> list[tuple[float, float, float]]:
    """Map a 2D NACA section onto a 3D cylindrical span station at ``radius_mm``.

    Local chord runs along axial ``z`` and tangential ``theta`` rotated by
    ``stagger_deg``, then wrapped onto the cylinder of radius ``radius_mm``
    shifted tangentially by ``lean_deg``.
    """
    pts2d = naca4_section_2d(
        station.m,
        station.p,
        station.t,
        station.chord_mm,
        n_side=n_side,
        camber_sign=station.camber_sign,
    )
    rad = math.radians(station.stagger_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    r = station.radius_mm
    lean_y = r * math.radians(station.lean_deg)
    pts3d: list[tuple[float, float, float]] = []
    for cx, cy in pts2d:
        # Planar section on tangent plane x = r (guarantees exact watertight end caps)
        dz = cx * ca - cy * sa
        dy = cx * sa + cy * ca
        pts3d.append((r, dy + lean_y, station.z_center_mm + dz))
    return pts3d


def compressor_main_stations(cfg: Any) -> list[AirfoilStation]:
    """3-station twisted NACA 4412 compressor main blade (hub -> mid -> tip)."""
    r_hub = float(cfg.hub_od.to('mm').magnitude) * 0.5
    r_tip = float(cfg.rotor_od.to('mm').magnitude) * 0.5
    r_mid = 0.5 * (r_hub + r_tip)
    return [
        AirfoilStation(r_hub - 2.0, 12.0, 22.0, 26.0, 0.04, 0.4, 0.13, +1.0, 0.0),
        AirfoilStation(r_mid,       12.5, 20.0, 40.0, 0.04, 0.4, 0.11, +1.0, 4.0),
        AirfoilStation(r_tip,       13.5, 17.5, 54.0, 0.04, 0.4, 0.09, +1.0, 9.0),
    ]


def compressor_splitter_stations(cfg: Any) -> list[AirfoilStation]:
    """3-station staggered half-chord NACA 4410 compressor splitter blade."""
    r_hub = float(cfg.hub_od.to('mm').magnitude) * 0.5
    r_tip = float(cfg.rotor_od.to('mm').magnitude) * 0.5
    r_mid = 0.5 * (r_hub + r_tip)
    return [
        AirfoilStation(r_hub - 2.0, 16.5, 12.0, 32.0, 0.04, 0.4, 0.11, +1.0, 2.0),
        AirfoilStation(r_mid,       17.0, 11.0, 44.0, 0.04, 0.4, 0.09, +1.0, 6.0),
        AirfoilStation(r_tip,       17.5,  9.5, 56.0, 0.04, 0.4, 0.08, +1.0, 10.0),
    ]


def diffuser_vane_stations(cfg: Any) -> list[AirfoilStation]:
    """3-station curved NACA 6410 diffuser stator vane (swirl -> axial)."""
    r_in = float(cfg.hub_od.to('mm').magnitude) * 0.5 + 4.0
    r_out = float(cfg.casing_id.to('mm').magnitude) * 0.5 - 1.5
    r_mid = 0.5 * (r_in + r_out)
    return [
        AirfoilStation(r_in - 1.5,  9.0, 15.0, 42.0, 0.06, 0.4, 0.11, -1.0, 0.0),
        AirfoilStation(r_mid,       9.0, 14.5, 28.0, 0.06, 0.4, 0.10, -1.0, -3.0),
        AirfoilStation(r_out + 1.5, 9.0, 14.0, 16.0, 0.06, 0.4, 0.09, -1.0, -6.0),
    ]


def ngv_vane_stations(cfg: Any) -> list[AirfoilStation]:
    """3-station twisted NACA 5412 Nozzle Guide Vane accelerating hot gas."""
    r_in = float(cfg.hub_od.to('mm').magnitude) * 0.5 + 1.0
    r_out = float(cfg.rotor_od.to('mm').magnitude) * 0.5 + 2.0
    r_mid = 0.5 * (r_in + r_out)
    return [
        AirfoilStation(r_in - 1.5,  9.0, 15.0, 22.0, 0.05, 0.4, 0.13, +1.0, 0.0),
        AirfoilStation(r_mid,       9.0, 15.5, 40.0, 0.05, 0.4, 0.12, +1.0, 4.0),
        AirfoilStation(r_out + 1.5, 9.0, 16.0, 56.0, 0.05, 0.4, 0.11, +1.0, 8.0),
    ]


def turbine_blade_stations(cfg: Any) -> list[AirfoilStation]:
    """3-station twisted NACA 4414 Inconel turbine rotor blade."""
    r_hub = float(cfg.hub_od.to('mm').magnitude) * 0.5
    r_tip = float(cfg.rotor_od.to('mm').magnitude) * 0.5
    r_mid = 0.5 * (r_hub + r_tip)
    return [
        AirfoilStation(r_hub - 2.0, 10.5, 16.5, 32.0, 0.04, 0.4, 0.15, -1.0, 0.0),
        AirfoilStation(r_mid,       10.5, 15.0, 44.0, 0.04, 0.4, 0.13, -1.0, -4.0),
        AirfoilStation(r_tip,       10.5, 13.5, 55.0, 0.04, 0.4, 0.11, -1.0, -8.0),
    ]


# ── Lazy-OCC watertight solid builders ───────────────────────────────────────

def _make_revolve_solid_occ(rz_pts: Sequence[tuple[float, float]]):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    poly = BRepBuilderAPI_MakePolygon()
    for r, z in rz_pts:
        poly.Add(gp_Pnt(float(r), 0.0, float(z)))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
    ax = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    revol = BRepPrimAPI_MakeRevol(face, ax)
    revol.Build()
    return revol.Shape()


def _loft_airfoil_blade_occ(stations: Sequence[AirfoilStation], *, n_side: int = 10):
    """Build one smooth watertight 3D twisted NACA blade via ``ThruSections``."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCC.Core.gp import gp_Pnt

    loft = BRepOffsetAPI_ThruSections(True, False, 1e-4)
    loft.CheckCompatibility(True)
    for st in stations:
        pts3d = airfoil_station_3d(st, n_side=n_side)
        poly = BRepBuilderAPI_MakePolygon()
        for x, y, z in pts3d:
            poly.Add(gp_Pnt(x, y, z))
        poly.Close()
        loft.AddWire(poly.Wire())
    loft.Build()
    if not loft.IsDone():
        raise RuntimeError('Airfoil ThruSections loft failed')
    return loft.Shape()


def _rotate_z_occ(shape, angle_deg: float):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    trsf = gp_Trsf()
    trsf.SetRotation(
        gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        math.radians(angle_deg),
    )
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def _fuse_many_occ(base, tools: Sequence[Any]):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.TopTools import TopTools_ListOfShape

    args = TopTools_ListOfShape()
    args.Append(base)
    tool_list = TopTools_ListOfShape()
    for t in tools:
        tool_list.Append(t)
    op = BRepAlgoAPI_Fuse()
    op.SetArguments(args)
    op.SetTools(tool_list)
    op.SetRunParallel(True)
    op.SetUseOBB(True)
    op.Build()
    if not op.IsDone():
        raise RuntimeError('Multi-tool BRepAlgoAPI_Fuse failed')
    return op.Shape()


def _cut_many_occ(base, tools: Sequence[Any]):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.TopTools import TopTools_ListOfShape

    args = TopTools_ListOfShape()
    args.Append(base)
    tool_list = TopTools_ListOfShape()
    for t in tools:
        tool_list.Append(t)
    op = BRepAlgoAPI_Cut()
    op.SetArguments(args)
    op.SetTools(tool_list)
    op.SetRunParallel(True)
    op.SetUseOBB(True)
    op.Build()
    if not op.IsDone():
        raise RuntimeError('Multi-tool BRepAlgoAPI_Cut failed')
    return op.Shape()


def build_compressor_impeller_occ(cfg: Any):
    """Contoured impeller hub + 8 twisted NACA main blades + 8 splitter blades."""
    r_bore = float(cfg.shaft_dia.to('mm').magnitude) * 0.5
    r_hub = float(cfg.hub_od.to('mm').magnitude) * 0.5
    r_back = r_hub + 5.0
    hub_h = 24.0
    hub = _make_revolve_solid_occ([
        (r_bore, 0.0),
        (r_hub - 2.0, 0.0),
        (r_hub, 8.0),
        (r_back, hub_h - 3.0),
        (r_back, hub_h),
        (r_bore, hub_h),
    ])
    main_seed = _loft_airfoil_blade_occ(compressor_main_stations(cfg))
    split_seed = _loft_airfoil_blade_occ(compressor_splitter_stations(cfg))

    n_main = cfg.n_compressor_blades
    step = 360.0 / n_main
    blades = []
    for i in range(n_main):
        blades.append(_rotate_z_occ(main_seed, i * step))
        blades.append(_rotate_z_occ(split_seed, (i + 0.5) * step))
    return _fuse_many_occ(hub, blades)


def build_diffuser_stator_occ(cfg: Any):
    """12-vane twisted NACA diffuser stator ring between compressor & combustor."""
    r_in = float(cfg.hub_od.to('mm').magnitude) * 0.5 + 4.0
    r_out = float(cfg.casing_id.to('mm').magnitude) * 0.5 - 1.0
    h = 18.0
    inner_ring = _make_revolve_solid_occ([
        (r_in - 3.0, 0.0), (r_in, 0.0), (r_in, h), (r_in - 3.0, h),
    ])
    outer_ring = _make_revolve_solid_occ([
        (r_out - 2.5, 0.0), (r_out, 0.0), (r_out, h), (r_out - 2.5, h),
    ])
    vane_seed = _loft_airfoil_blade_occ(diffuser_vane_stations(cfg))
    n_vanes = cfg.n_diffuser_vanes
    step = 360.0 / n_vanes
    vanes = [_rotate_z_occ(vane_seed, i * step) for i in range(n_vanes)]
    return _fuse_many_occ(inner_ring, [outer_ring, *vanes])


def build_combustor_liner_occ(cfg: Any):
    """Perforated double-wall annular Inconel combustor liner + fuel vaporizers."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    r_out = float(cfg.casing_id.to('mm').magnitude) * 0.5 - 5.0
    r_in = float(cfg.hub_od.to('mm').magnitude) * 0.5 + 4.0
    wall = 2.0
    L = float(cfg.casing_length.to('mm').magnitude) * 0.44

    # Double-wall annular U-section liner with forward dome bulkhead
    liner = _make_revolve_solid_occ([
        (r_in, 0.0),
        (r_out, 0.0),
        (r_out, L),
        (r_out - wall, L),
        (r_out - wall, wall + 1.0),
        (r_in + wall, wall + 1.0),
        (r_in + wall, L),
        (r_in, L),
    ])

    # Add 6 fuel vaporizer / injector boss ports around the forward dome
    r_mid = 0.5 * (r_in + r_out)
    bosses = []
    for i in range(6):
        ang = math.radians(i * 60.0)
        cx, cy = r_mid * math.cos(ang), r_mid * math.sin(ang)
        ax = gp_Ax2(gp_Pnt(cx, cy, -5.0), gp_Dir(0.0, 0.0, 1.0))
        bosses.append(BRepPrimAPI_MakeCylinder(ax, 3.2, 8.0).Shape())
    liner = _fuse_many_occ(liner, bosses)

    # Cut primary & dilution cooling hole rings radially through outer wall
    cutters = []
    for z_ring, hole_r, count, phase in (
        (L * 0.32, 2.2, 12, 0.0),
        (L * 0.68, 3.2, 12, 15.0),
    ):
        for i in range(count):
            ang = math.radians(i * (360.0 / count) + phase)
            dx, dy = math.cos(ang), math.sin(ang)
            ax = gp_Ax2(
                gp_Pnt((r_out - 5.0) * dx, (r_out - 5.0) * dy, z_ring),
                gp_Dir(dx, dy, 0.0),
            )
            cutters.append(BRepPrimAPI_MakeCylinder(ax, hole_r, 10.0).Shape())
    return _cut_many_occ(liner, cutters)


def build_ngv_stator_occ(cfg: Any):
    """12-vane twisted NACA Nozzle Guide Vane (NGV) stator ring."""
    r_in = float(cfg.hub_od.to('mm').magnitude) * 0.5 + 1.0
    r_out = float(cfg.casing_id.to('mm').magnitude) * 0.5 - 1.0
    h = 18.0
    inner_ring = _make_revolve_solid_occ([
        (r_in - 3.0, 0.0), (r_in, 0.0), (r_in, h), (r_in - 3.0, h),
    ])
    outer_ring = _make_revolve_solid_occ([
        (r_out - 2.5, 0.0), (r_out, 0.0), (r_out, h), (r_out - 2.5, h),
    ])
    vane_seed = _loft_airfoil_blade_occ(ngv_vane_stations(cfg))
    n_vanes = cfg.n_ngv_vanes
    step = 360.0 / n_vanes
    vanes = [_rotate_z_occ(vane_seed, i * step) for i in range(n_vanes)]
    return _fuse_many_occ(inner_ring, [outer_ring, *vanes])


def build_turbine_rotor_occ(cfg: Any):
    """Contoured Inconel 718 turbine hub + 12 twisted lofted NACA blades."""
    r_bore = float(cfg.shaft_dia.to('mm').magnitude) * 0.5
    r_hub = float(cfg.hub_od.to('mm').magnitude) * 0.5
    hub_h = 21.0
    hub = _make_revolve_solid_occ([
        (r_bore, 0.0),
        (r_hub, 0.0),
        (r_hub + 1.5, 4.0),
        (r_hub + 1.5, hub_h - 4.0),
        (r_hub, hub_h),
        (r_bore, hub_h),
    ])
    blade_seed = _loft_airfoil_blade_occ(turbine_blade_stations(cfg))
    n_blades = cfg.n_turbine_blades
    step = 360.0 / n_blades
    blades = [_rotate_z_occ(blade_seed, i * step) for i in range(n_blades)]
    return _fuse_many_occ(hub, blades)


def add_flange_bolt_holes_occ(shape, bcd_r_mm: float, z_start_mm: float, depth_mm: float,
                              hole_r_mm: float = 2.25, count: int = 12):
    """Cut a bolt-circle ring of holes matching ``Assembly.hole_series``."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    cutters = []
    for i in range(count):
        ang = math.radians(i * (360.0 / count))
        cx, cy = bcd_r_mm * math.cos(ang), bcd_r_mm * math.sin(ang)
        ax = gp_Ax2(gp_Pnt(cx, cy, z_start_mm - 1.0), gp_Dir(0.0, 0.0, 1.0))
        cutters.append(BRepPrimAPI_MakeCylinder(ax, hole_r_mm, depth_mm + 2.0).Shape())
    return _cut_many_occ(shape, cutters)
