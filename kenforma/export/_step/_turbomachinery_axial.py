"""OCC B-Rep builder for ``Part.axial_blade_row(...)`` (Issue #234).

Constructs a watertight 3D axial rotor blisk or shrouded stator ring with
spanwise-twisted G2-smooth lofted airfoils, circular pattern fuse, optional
hub root fillet, and optional mid-passage diametral split (``split_stator``).
All OCC imports are strictly lazy inside builder functions.
"""

from __future__ import annotations

import math
from typing import Any, Sequence


def _interp_meridional_r(profile_mm: Sequence[tuple[float, float]], z_mm: float) -> float:
    """Piecewise-linear meridional radius interpolation along z."""
    if z_mm <= profile_mm[0][0]:
        return float(profile_mm[0][1])
    if z_mm >= profile_mm[-1][0]:
        return float(profile_mm[-1][1])
    for (z0, r0), (z1, r1) in zip(profile_mm, profile_mm[1:]):
        if z0 <= z_mm <= z1 and z1 > z0:
            t = (z_mm - z0) / (z1 - z0)
            return float(r0 + t * (r1 - r0))
    return float(profile_mm[-1][1])


def _interp_station(stations: Sequence[dict[str, float]], s: float) -> dict[str, float]:
    """Linearly interpolate normalized station parameters at span ``s``."""
    s_clamped = max(0.0, min(1.0, float(s)))
    if s_clamped <= stations[0]['s']:
        return dict(stations[0])
    if s_clamped >= stations[-1]['s']:
        return dict(stations[-1])
    for a, b in zip(stations, stations[1:]):
        if a['s'] <= s_clamped <= b['s'] and b['s'] > a['s']:
            w = (s_clamped - a['s']) / (b['s'] - a['s'])
            return {k: a[k] + w * (b[k] - a[k]) for k in a}
    return dict(stations[-1])


def _camber_offset(u: float, camber_rad: float, family: str) -> float:
    """Normalized camberline offset y_c / chord at chord fraction u in [0, 1]."""
    if abs(camber_rad) < 1e-6:
        return 0.0
    if family == 'parabolic':
        f_max = 0.25 * math.tan(0.25 * camber_rad)
        return 4.0 * f_max * u * (1.0 - u)
    if family == 'bezier':
        f_max = 0.28 * math.tan(0.25 * camber_rad)
        return 2.0 * (1.0 - u) * u * (2.0 * f_max) * (0.85 + 0.3 * (1.0 - u))
    # Default: circular_arc
    half_th = 0.5 * camber_rad
    if abs(half_th) < 1e-5:
        return 0.0
    r_c = 0.5 / math.sin(abs(half_th))
    sag = r_c * (1.0 - math.cos(half_th))
    x_rel = u - 0.5
    val = math.sqrt(max(0.0, r_c * r_c - x_rel * x_rel)) - (r_c - sag)
    return math.copysign(val, camber_rad)


def _thickness_envelope(u: float, family: str) -> float:
    """Smooth dimensionless thickness envelope multiplier for periodic airfoil loop."""
    if family == 'dca':
        return 1.0
    if family == 'custom':
        return 0.72 + 0.42 * (1.0 - u)
    # NACA-like forward-loaded thickness distribution (max thickness near 30% chord)
    return 0.58 + 0.68 * (1.0 - u)


def _section_points_3d(
    station: dict[str, float],
    radius_mm: float,
    z_mid_mm: float,
    camber_family: str,
    thickness_family: str,
    stacking: str,
    n_pts: int = 20,
) -> list[tuple[float, float, float]]:
    """Build C2-smooth closed 3D airfoil loop wrapped onto cylinder of ``radius_mm``."""
    chord = station['chord_mm']
    t_max = station['thickness_mm']
    stagger = math.radians(station['stagger_deg'])
    camber = math.radians(station['camber_deg'])
    lean = station['lean_mm']
    sweep = station['sweep_mm']

    u_ref = {'le': 0.0, 'cg': 0.4, 'te': 1.0}[stacking]
    cs, sn = math.cos(stagger), math.sin(stagger)
    pts_3d: list[tuple[float, float, float]] = []

    for k in range(n_pts):
        phi = 2.0 * math.pi * k / float(n_pts)
        u = 0.5 * (1.0 - math.cos(phi))
        xc = (u - u_ref) * chord
        yc = _camber_offset(u, camber, camber_family) * chord
        du = 1e-3
        u_hi, u_lo = min(1.0, u + du), max(0.0, u - du)
        dy = (
            _camber_offset(u_hi, camber, camber_family)
            - _camber_offset(u_lo, camber, camber_family)
        ) / max(u_hi - u_lo, 1e-6)
        ang = math.atan(dy)
        nx, ny = -math.sin(ang), math.cos(ang)
        signed_ht = 0.5 * t_max * math.sin(phi) * _thickness_envelope(u, thickness_family)
        x_loc = xc + signed_ht * nx
        y_loc = yc + signed_ht * ny
        z_local = x_loc * cs - y_loc * sn + z_mid_mm + sweep
        s_tang = x_loc * sn + y_loc * cs + lean
        # Keep each span section strictly planar at x = radius_mm so
        # ThruSections(isSolid=True) caps both root and tip cleanly.
        pts_3d.append((float(radius_mm), float(s_tang), float(z_local)))
    return pts_3d


def _wire_from_closed_points(pts_3d: Sequence[tuple[float, float, float]]):
    """Build a closed 2-edge (suction + pressure) C2 B-spline wire."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCC.Core.GeomAPI import GeomAPI_Interpolate
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.TColgp import TColgp_HArray1OfPnt

    mid = len(pts_3d) // 2
    suction = list(pts_3d[:mid + 1])
    pressure = list(pts_3d[mid:]) + [pts_3d[0]]
    mk_wire = BRepBuilderAPI_MakeWire()
    for seg in (suction, pressure):
        arr = TColgp_HArray1OfPnt(1, len(seg))
        for i, (x, y, z) in enumerate(seg, start=1):
            arr.SetValue(i, gp_Pnt(float(x), float(y), float(z)))
        interp = GeomAPI_Interpolate(arr, False, 1e-4)
        interp.Perform()
        mk_wire.Add(BRepBuilderAPI_MakeEdge(interp.Curve()).Edge())
    return mk_wire.Wire()


def _build_single_axial_blade(params: dict[str, Any]):
    """Loft a single G2-smooth closed axial blade solid across span stations."""
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

    r_hub = params['hub_radius_mm']
    r_tip = params['tip_radius_mm']
    t_clear = params['tip_clearance_mm']
    z_mid = params['z_start_mm'] + 0.5 * params['axial_chord_mm']
    stations = params['stations']
    hub_kind = params['hub_kind']
    shroud_t = params['shroud_thickness_mm']
    span = r_tip - r_hub

    r_root_start = (
        max(0.35 * r_hub, r_hub - 0.18 * span)
        if hub_kind != 'blades_only' else r_hub
    )
    r_tip_end = (
        r_tip + 0.35 * shroud_t
        if (hub_kind == 'stator_rings' or shroud_t > 0.0)
        else (r_tip - t_clear)
    )

    n_span = max(5, len(stations) + 2)
    wires = []
    for i in range(n_span):
        frac = i / float(n_span - 1)
        r_i = r_root_start + frac * (r_tip_end - r_root_start)
        s_i = (r_i - r_hub) / max(span, 1e-6)
        st = _interp_station(stations, s_i)
        pts = _section_points_3d(
            st, r_i, z_mid,
            params['camber_family'], params['thickness_family'], params['stacking'],
        )
        wires.append(_wire_from_closed_points(pts))

    loft = BRepOffsetAPI_ThruSections(True, False, 1e-4)
    loft.CheckCompatibility(True)
    for w in wires:
        loft.AddWire(w)
    loft.Build()
    if not loft.IsDone():
        raise RuntimeError("axial_blade_row blade ThruSections loft failed")
    return loft.Shape()


def _revolve_meridional_ring(
    inner_pts: Sequence[tuple[float, float]],
    outer_pts: Sequence[tuple[float, float]],
):
    """Revolve a closed meridional polygon around Z to produce a solid ring/hub."""
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    poly = BRepBuilderAPI_MakePolygon()
    for z, r in inner_pts:
        poly.Add(gp_Pnt(float(r), 0.0, float(z)))
    for z, r in reversed(outer_pts):
        poly.Add(gp_Pnt(float(r), 0.0, float(z)))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    ax = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    return BRepPrimAPI_MakeRevol(face, ax, 2.0 * math.pi).Shape()


def _fuse_multi(base, tools: Sequence[Any]):
    """Single multi-tool OCC Fuse for fast, clean circular blade patterns."""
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
        raise RuntimeError("axial_blade_row multi-tool fuse failed")
    return fuse.Shape()


def _try_root_fillet(shape, r_hub_mm: float, fillet_mm: float):
    """Best-effort fillet on hub-blade root intersection edges."""
    if fillet_mm <= 0.0:
        return shape
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    mk = BRepFilletAPI_MakeFillet(shape)
    added = 0
    exp = TopExp_Explorer(shape, TopAbs_EDGE)
    while exp.More():
        edge = topods.Edge(exp.Current())
        try:
            c = BRepAdaptor_Curve(edge)
            p_mid = c.Value(0.5 * (c.FirstParameter() + c.LastParameter()))
            r_mid = math.hypot(p_mid.X(), p_mid.Y())
            p0 = c.Value(c.FirstParameter())
            p1 = c.Value(c.LastParameter())
            # Hub-blade intersection curve sits near r_hub and spans axial Z
            if abs(r_mid - r_hub_mm) < 1.5 and abs(p1.Z() - p0.Z()) > 0.5:
                mk.Add(fillet_mm, edge)
                added += 1
        except Exception:
            pass
        exp.Next()
    if added == 0:
        return shape
    try:
        mk.Build()
        if mk.IsDone():
            cand = mk.Shape()
            if BRepCheck_Analyzer(cand).IsValid():
                return cand
    except Exception:
        pass
    return shape


def _split_stator_halves(shape, split_angle_deg: float, r_bound_mm: float, z_lo: float, z_hi: float):
    """Split a stator ring cleanly along the mid-passage diametral plane."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf
    from OCC.Core.TopoDS import TopoDS_Compound

    span_r = r_bound_mm * 1.5 + 10.0
    z_pad = 10.0
    ang = math.radians(split_angle_deg)
    ax = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))

    halves = []
    for y_start, y_end in ((0.0, span_r), (-span_r, 0.0)):
        box = BRepPrimAPI_MakeBox(
            gp_Pnt(-span_r, y_start, z_lo - z_pad),
            gp_Pnt(span_r, y_end, z_hi + z_pad),
        ).Shape()
        trsf = gp_Trsf()
        trsf.SetRotation(ax, ang)
        rot_box = BRepBuilderAPI_Transform(box, trsf, True).Shape()
        common = BRepAlgoAPI_Common(shape, rot_box)
        common.SetFuzzyValue(1e-4)
        common.Build()
        if common.IsDone():
            halves.append(common.Shape())

    comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(comp)
    for h in halves:
        builder.Add(comp, h)
    return comp


def build_axial_blade_row(params: dict[str, Any]):
    """Build the complete OCC B-Rep solid for an ``axial_blade_row`` feature."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf
    from OCC.Core.TopoDS import TopoDS_Compound

    n_blades = int(params['blade_count'])
    hub_kind = params['hub_kind']
    hub_prof = params['hub_profile_mm']
    shroud_prof = params['shroud_profile_mm']
    bore_mm = float(params['hub_bore_radius_mm'])
    shroud_t = float(params['shroud_thickness_mm'])

    seed_blade = _build_single_axial_blade(params)
    ax = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    blades = []
    for k in range(n_blades):
        if k == 0:
            blades.append(seed_blade)
        else:
            trsf = gp_Trsf()
            trsf.SetRotation(ax, 2.0 * math.pi * k / float(n_blades))
            blades.append(BRepBuilderAPI_Transform(seed_blade, trsf, True).Shape())

    if hub_kind == 'blades_only':
        comp = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(comp)
        for b in blades:
            builder.Add(comp, b)
        return comp

    z_lo, z_hi = hub_prof[0][0], hub_prof[-1][0]
    inner_hub = ((z_lo, bore_mm), (z_hi, bore_mm))
    hub_solid = _revolve_meridional_ring(inner_hub, hub_prof)

    tools = list(blades)
    if hub_kind == 'stator_rings' or shroud_t > 0.0:
        outer_shroud = tuple((z, r + shroud_t) for z, r in shroud_prof)
        shroud_solid = _revolve_meridional_ring(shroud_prof, outer_shroud)
        tools.append(shroud_solid)

    solid = _fuse_multi(hub_solid, tools)
    solid = _try_root_fillet(solid, params['hub_radius_mm'], params['root_fillet_mm'])

    if params.get('split_stator'):
        r_max = max(r for _, r in shroud_prof) + shroud_t
        solid = _split_stator_halves(
            solid, params['split_angle_deg'], r_max, z_lo, z_hi,
        )
    return solid


__all__ = ['build_axial_blade_row']
