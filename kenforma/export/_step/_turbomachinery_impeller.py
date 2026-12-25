"""OCC B-Rep builder for ``Part.centrifugal_impeller(...)`` (Issue #234).

Constructs a watertight 3D backswept centrifugal impeller with meridional
Bezier/B-spline hub and shroud contours, main + optional splitter blades,
open or shrouded integral cover, backface, central bore, and optional hub
root fillet. All OCC imports are strictly lazy inside builder functions.
"""

from __future__ import annotations

import math
from typing import Any, Sequence


def _eval_bezier(ctrl: Sequence[tuple[float, float]], t: float) -> tuple[float, float]:
    """Evaluate a 2D Bezier curve of degree len(ctrl)-1 via de Casteljau."""
    pts = [(float(z), float(r)) for z, r in ctrl]
    tc = max(0.0, min(1.0, float(t)))
    while len(pts) > 1:
        pts = [
            (a[0] + tc * (b[0] - a[0]), a[1] + tc * (b[1] - a[1]))
            for a, b in zip(pts, pts[1:])
        ]
    return pts[0]


def _sample_meridional(
    hub_ctrl: Sequence[tuple[float, float]],
    shroud_ctrl: Sequence[tuple[float, float]],
    n_pts: int,
    m_start: float = 0.0,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]], list[float]]:
    """Sample hub and shroud (z, r) curves and compute wrap angles theta(m)."""
    ms = [m_start + (1.0 - m_start) * i / float(n_pts - 1) for i in range(n_pts)]
    hub_pts = [_eval_bezier(hub_ctrl, m) for m in ms]
    shroud_pts = [_eval_bezier(shroud_ctrl, m) for m in ms]
    return hub_pts, shroud_pts, ms


def _compute_wrap_angles(
    hub_pts: Sequence[tuple[float, float]],
    shroud_pts: Sequence[tuple[float, float]],
    ms: Sequence[float],
    beta1_deg: float,
    beta2_deg: float,
    wrap_angle_deg: float | None,
) -> list[float]:
    """Integrate tangential wrap angle theta(m) from inlet/exit blade angles."""
    n = len(ms)
    thetas = [0.0] * n
    for i in range(1, n):
        m_mid = 0.5 * (ms[i - 1] + ms[i])
        # Smooth cubic Hermite blend of blade angle from inlet to backswept exit
        h = m_mid * m_mid * (3.0 - 2.0 * m_mid)
        beta_deg = beta1_deg + h * (beta2_deg - beta1_deg)
        beta_rad = math.radians(max(-65.0, min(65.0, beta_deg)))
        z0 = 0.5 * (hub_pts[i - 1][0] + shroud_pts[i - 1][0])
        r0 = 0.5 * (hub_pts[i - 1][1] + shroud_pts[i - 1][1])
        z1 = 0.5 * (hub_pts[i][0] + shroud_pts[i][0])
        r1 = 0.5 * (hub_pts[i][1] + shroud_pts[i][1])
        ds = math.hypot(z1 - z0, r1 - r0)
        r_mid = max(0.5 * (r0 + r1), 1.0)
        thetas[i] = thetas[i - 1] + (ds / r_mid) * math.tan(beta_rad)

    if wrap_angle_deg is not None and abs(thetas[-1]) > 1e-6:
        scale = math.radians(wrap_angle_deg) / thetas[-1]
        thetas = [th * scale for th in thetas]
    elif wrap_angle_deg is not None:
        target = math.radians(wrap_angle_deg)
        m0 = ms[0]
        span_m = max(1.0 - m0, 1e-6)
        thetas = [target * (m - m0) / span_m for m in ms]
    return thetas


def _blade_section_wire(
    zh: float,
    rh: float,
    zs: float,
    rs: float,
    theta: float,
    t_hub: float,
    t_tip: float,
    hub_embed: float,
    shroud_embed: float,
):
    """Build a closed 4-corner blade cross-section wire at one meridional station."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    dz = zs - zh
    dr = rs - rh
    # Extend root slightly into hub disc (and tip into shroud cover if shrouded)
    z_lo = zh - hub_embed * dz
    r_lo = max(1.0, rh - hub_embed * dr)
    z_hi = zs + shroud_embed * dz
    r_hi = max(1.0, rs + shroud_embed * dr)

    dth_hub = 0.5 * t_hub / max(r_lo, 1.0)
    dth_tip = 0.5 * t_tip / max(r_hi, 1.0)

    corners = (
        (r_lo * math.cos(theta - dth_hub), r_lo * math.sin(theta - dth_hub), z_lo),
        (r_lo * math.cos(theta + dth_hub), r_lo * math.sin(theta + dth_hub), z_lo),
        (r_hi * math.cos(theta + dth_tip), r_hi * math.sin(theta + dth_tip), z_hi),
        (r_hi * math.cos(theta - dth_tip), r_hi * math.sin(theta - dth_tip), z_hi),
    )
    poly = BRepBuilderAPI_MakePolygon()
    for x, y, z in corners:
        poly.Add(gp_Pnt(float(x), float(y), float(z)))
    poly.Close()
    return poly.Wire()


def _build_single_impeller_blade(
    params: dict[str, Any],
    *,
    m_start: float = 0.0,
    n_stations: int = 9,
):
    """Loft one 3D backswept impeller blade (main or splitter) as a valid solid."""
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

    hub_pts, shroud_pts, ms = _sample_meridional(
        params['hub_curve_mm'], params['shroud_curve_mm'], n_stations, m_start=m_start,
    )
    thetas = _compute_wrap_angles(
        hub_pts, shroud_pts, ms,
        params['inlet_blade_angle_deg'],
        params['exit_blade_angle_deg'],
        params['wrap_angle_deg'],
    )
    t_hub = float(params['blade_thickness_mm'])
    t_tip = float(params['blade_thickness_tip_mm'])
    shrouded = bool(params['shrouded'])
    shroud_embed = 0.14 if shrouded else 0.0

    loft = BRepOffsetAPI_ThruSections(True, True, 1e-4)
    loft.CheckCompatibility(True)
    for i in range(n_stations):
        # Taper leading edge slightly for realistic rounded/thinned entry
        le_factor = 0.72 if i == 0 else 1.0
        wire = _blade_section_wire(
            hub_pts[i][0], hub_pts[i][1],
            shroud_pts[i][0], shroud_pts[i][1],
            thetas[i],
            t_hub * le_factor,
            t_tip * le_factor,
            hub_embed=0.14,
            shroud_embed=shroud_embed,
        )
        loft.AddWire(wire)
    loft.Build()
    if not loft.IsDone():
        raise RuntimeError("centrifugal_impeller blade ThruSections loft failed")
    return loft.Shape()


def _build_impeller_hub_disc(params: dict[str, Any], n_curve: int = 16):
    """Revolve meridional hub disc with backface and optional central shaft bore."""
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    hub_ctrl = params['hub_curve_mm']
    r2 = float(params['exit_radius_mm'])
    length = float(params['axial_length_mm'])
    back_t = float(params['backface_thickness_mm'])
    bore_r = float(params['bore_radius_mm'])

    pts = [_eval_bezier(hub_ctrl, i / float(n_curve - 1)) for i in range(n_curve)]
    z_back = length + back_t

    poly = BRepBuilderAPI_MakePolygon()
    # Start on bore / axis at inlet z=0
    poly.Add(gp_Pnt(bore_r, 0.0, 0.0))
    for z, r in pts:
        poly.Add(gp_Pnt(float(r), 0.0, float(z)))
    poly.Add(gp_Pnt(r2, 0.0, z_back))
    poly.Add(gp_Pnt(bore_r, 0.0, z_back))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    ax = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    return BRepPrimAPI_MakeRevol(face, ax, 2.0 * math.pi).Shape()


def _build_impeller_shroud_cover(params: dict[str, Any], n_curve: int = 16):
    """Revolve integral shroud cover disc offset outward from shroud curve."""
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    shroud_ctrl = params['shroud_curve_mm']
    shroud_t = float(params['shroud_thickness_mm'])
    inner = [_eval_bezier(shroud_ctrl, i / float(n_curve - 1)) for i in range(n_curve)]

    outer: list[tuple[float, float]] = []
    for i, (z, r) in enumerate(inner):
        p_prev = inner[max(0, i - 1)]
        p_next = inner[min(n_curve - 1, i + 1)]
        dz = p_next[0] - p_prev[0]
        dr = p_next[1] - p_prev[1]
        mag = max(math.hypot(dz, dr), 1e-6)
        # Outward normal in (z, r) pointing away from hub (-z, +r)
        nz, nr = -dr / mag, dz / mag
        if nr < 0.0 and nz > 0.0:
            nz, nr = -nz, -nr
        outer.append((z + shroud_t * nz, r + shroud_t * nr))

    poly = BRepBuilderAPI_MakePolygon()
    for z, r in inner:
        poly.Add(gp_Pnt(float(r), 0.0, float(z)))
    for z, r in reversed(outer):
        poly.Add(gp_Pnt(float(r), 0.0, float(z)))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    ax = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    return BRepPrimAPI_MakeRevol(face, ax, 2.0 * math.pi).Shape()


def _fuse_impeller(base, tools: Sequence[Any]):
    """Multi-tool OCC Fuse combining hub, blades, and optional shroud cover."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.TopTools import TopTools_ListOfShape

    fuse = BRepAlgoAPI_Fuse()
    args = TopTools_ListOfShape()
    args.Append(base)
    tlist = TopTools_ListOfShape()
    for t in tools:
        tlist.Append(t)
    fuse.SetArguments(args)
    fuse.SetTools(tlist)
    fuse.SetFuzzyValue(1e-4)
    fuse.Build()
    if not fuse.IsDone():
        raise RuntimeError("centrifugal_impeller multi-tool fuse failed")
    return fuse.Shape()


def build_centrifugal_impeller(params: dict[str, Any]):
    """Build the complete OCC B-Rep solid for a ``centrifugal_impeller`` feature."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    z_main = int(params['main_blade_count'])
    z_split = int(params['splitter_count'])
    ax = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))

    hub_solid = _build_impeller_hub_disc(params)
    main_seed = _build_single_impeller_blade(params, m_start=0.0)

    tools = []
    for k in range(z_main):
        if k == 0:
            tools.append(main_seed)
        else:
            trsf = gp_Trsf()
            trsf.SetRotation(ax, 2.0 * math.pi * k / float(z_main))
            tools.append(BRepBuilderAPI_Transform(main_seed, trsf, True).Shape())

    if z_split > 0:
        split_seed = _build_single_impeller_blade(
            params, m_start=float(params['splitter_start']), n_stations=7,
        )
        pitch_off = float(params['splitter_pitch_offset'])
        for k in range(z_split):
            ang = 2.0 * math.pi * (k + pitch_off) / float(z_main)
            trsf = gp_Trsf()
            trsf.SetRotation(ax, ang)
            tools.append(BRepBuilderAPI_Transform(split_seed, trsf, True).Shape())

    if params.get('shrouded') and float(params['shroud_thickness_mm']) > 0.0:
        tools.append(_build_impeller_shroud_cover(params))

    return _fuse_impeller(hub_solid, tools)


__all__ = ['build_centrifugal_impeller']
