"""Real OCC B-Rep curved pipe-run swept solid and Darcy-Weisbach hydraulic bridge.

Constructs a continuous 3D centerline wire with smooth circular-arc fillet
elbows at interior corners, sweeps an annular pipe cross-section with
``BRepOffsetAPI_MakePipe`` to produce a ``BRepCheck_Analyzer``-valid hollow
pipe solid, and couples the exact centerline length and corner fittings to
``kenforma.routing.hydraulics.analyze_pipe_run``.

Zero OCC, PyQt6, or OpenGL imports at module load (lazy OCC imports only).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
from pint import Quantity

from kenforma.routing.hydraulics import HydraulicResult, PipeSegment, analyze_pipe_run
from kenforma.units import mm


def _length_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 25 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {mag!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0, got {mag}.')
    else:
        if mag <= 0.0:
            raise ValueError(f'{name} must be > 0, got {mag}.')
    return mag


@dataclass(frozen=True)
class PipeRunBRepResult:
    """Swept OCC B-Rep hollow pipe solid coupled with hydraulic analysis."""

    shape: Any
    valid: bool
    centerline_length_mm: float
    solid_volume_mm3: float
    internal_fluid_volume_mm3: float
    hydraulic_result: HydraulicResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'valid': self.valid,
            'centerline_length_mm': round(self.centerline_length_mm, 6),
            'solid_volume_mm3': round(self.solid_volume_mm3, 6),
            'internal_fluid_volume_mm3': round(self.internal_fluid_volume_mm3, 6),
            'hydraulic_result': self.hydraulic_result.to_dict(),
        }


def _plan_centerline(
    pts: np.ndarray,
    bend_radius_mm: float,
) -> tuple[list[tuple[str, Any]], float, tuple[str, ...]]:
    """Plan straight + circular-arc elbow primitives along 3D waypoints."""
    n = len(pts)
    dirs = []
    seg_lens = []
    for i in range(n - 1):
        vec = pts[i + 1] - pts[i]
        elen = float(np.linalg.norm(vec))
        if elen <= 1e-6:
            raise ValueError(f'Consecutive waypoints {i} and {i + 1} are identical or too close.')
        dirs.append(vec / elen)
        seg_lens.append(elen)

    # Compute tangent setbacks and elbow arcs for each interior corner.
    setbacks = [0.0] * n
    arcs: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray, float]] = {}
    fittings: list[str] = []

    for i in range(1, n - 1):
        u_in = dirs[i - 1]
        u_out = dirs[i]
        dot_val = float(np.clip(np.dot(u_in, u_out), -1.0, 1.0))
        theta = math.acos(dot_val)
        if theta <= 1e-6:
            continue
        if theta >= math.pi - 1e-3:
            raise ValueError(f'Waypoint {i} forms a 180-degree foldback.')
        t_dist = bend_radius_mm * math.tan(0.5 * theta)
        setbacks[i] = t_dist

        b_raw = u_out - u_in
        b_unit = b_raw / float(np.linalg.norm(b_raw))
        center = pts[i] + (bend_radius_mm / math.cos(0.5 * theta)) * b_unit
        p_t1 = pts[i] - t_dist * u_in
        p_t2 = pts[i] + t_dist * u_out
        p_mid = center - bend_radius_mm * b_unit
        arc_len = bend_radius_mm * theta
        arcs[i] = (p_t1, p_mid, p_t2, arc_len)
        fittings.append('elbow_90' if theta >= (math.pi / 3.0) else 'elbow_45')

    for i in range(n - 1):
        used = setbacks[i] + setbacks[i + 1]
        if used >= seg_lens[i] - 1e-6:
            raise ValueError(
                f'Segment {i} (length {seg_lens[i]:.3f} mm) is too short for bend_radius '
                f'{bend_radius_mm:.3f} mm (needs > {used:.3f} mm).'
            )

    primitives: list[tuple[str, Any]] = []
    total_length_mm = 0.0
    curr_pt = pts[0]
    for i in range(n - 1):
        end_pt = arcs[i + 1][0] if (i + 1) in arcs else pts[i + 1]
        seg_len = float(np.linalg.norm(end_pt - curr_pt))
        if seg_len > 1e-6:
            primitives.append(('line', (curr_pt, end_pt)))
            total_length_mm += seg_len
        if (i + 1) in arcs:
            p_t1, p_mid, p_t2, arc_len = arcs[i + 1]
            primitives.append(('arc', (p_t1, p_mid, p_t2)))
            total_length_mm += arc_len
            curr_pt = p_t2
        else:
            curr_pt = end_pt

    return primitives, total_length_mm, tuple(fittings)


def build_pipe_run_and_analyze(
    waypoints_mm: Sequence[Sequence[float]] | np.ndarray,
    outer_diameter: Any,
    wall_thickness: Any,
    flow_rate_lpm: float,
    fluid: str = 'water_20c',
    bend_radius: Any = None,
    roughness: Any = 0.045 * mm,
) -> PipeRunBRepResult:
    """Build a valid OCC B-Rep hollow pipe solid along 3D waypoints and run hydraulic analysis.

    Parameters
    ----------
    waypoints_mm:
        Sequence of at least 2 3D coordinates ``(x, y, z)`` in mm.
    outer_diameter:
        Pipe outer diameter as a Pint length Quantity (e.g. ``25.0 * mm``).
    wall_thickness:
        Pipe wall thickness as a Pint length Quantity (must satisfy ``2*wall < OD``).
    flow_rate_lpm:
        Volumetric flow rate in liters per minute (must be > 0).
    fluid:
        Fluid preset key (e.g. ``'water_20c'``) or ``FluidSpec``.
    bend_radius:
        Optional centerline bend radius as a Pint length Quantity (defaults to
        ``1.5 * outer_diameter``; must be strictly greater than ``outer_diameter / 2``).
    roughness:
        Internal pipe wall roughness as a Pint length Quantity (default ``0.045 * mm``).
    """
    od_mm = _length_mm(outer_diameter, 'outer_diameter')
    wall_mm = _length_mm(wall_thickness, 'wall_thickness')
    rough_mm = _length_mm(roughness, 'roughness', allow_zero=True)
    if 2.0 * wall_mm >= od_mm:
        raise ValueError(f'wall_thickness ({wall_mm} mm) must be < outer_diameter / 2 ({0.5 * od_mm} mm).')
    id_mm = od_mm - 2.0 * wall_mm

    flow = float(flow_rate_lpm)
    if not math.isfinite(flow) or flow <= 0.0:
        raise ValueError(f'flow_rate_lpm must be finite and > 0, got {flow_rate_lpm!r}.')

    pts = np.asarray(waypoints_mm, dtype=float)
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 2:
        raise ValueError('waypoints_mm must be an (N, 3) sequence with at least 2 waypoints.')
    if not np.all(np.isfinite(pts)):
        raise ValueError('waypoints_mm must contain only finite coordinates.')

    bend_r_mm = 1.5 * od_mm if bend_radius is None else _length_mm(bend_radius, 'bend_radius')
    if bend_r_mm <= 0.5 * od_mm:
        raise ValueError(f'bend_radius ({bend_r_mm} mm) must exceed outer_diameter / 2 ({0.5 * od_mm} mm).')

    primitives, centerline_length_mm, fittings = _plan_centerline(pts, bend_r_mm)

    # Lazy OCC imports — never imported at module load time.
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipe
    from OCC.Core.GC import GC_MakeArcOfCircle
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    wire_builder = BRepBuilderAPI_MakeWire()
    for kind, data in primitives:
        if kind == 'line':
            p0, p1 = data
            edge = BRepBuilderAPI_MakeEdge(gp_Pnt(*p0), gp_Pnt(*p1)).Edge()
        else:
            p_t1, p_mid, p_t2 = data
            arc = GC_MakeArcOfCircle(gp_Pnt(*p_t1), gp_Pnt(*p_mid), gp_Pnt(*p_t2)).Value()
            edge = BRepBuilderAPI_MakeEdge(arc).Edge()
        wire_builder.Add(edge)
    spine_wire = wire_builder.Wire()

    u0 = (pts[1] - pts[0]) / float(np.linalg.norm(pts[1] - pts[0]))
    profile_ax2 = gp_Ax2(gp_Pnt(*pts[0]), gp_Dir(*u0))
    r_outer = 0.5 * od_mm
    r_inner = 0.5 * id_mm

    outer_edge = BRepBuilderAPI_MakeEdge(gp_Circ(profile_ax2, r_outer)).Edge()
    outer_wire = BRepBuilderAPI_MakeWire(outer_edge).Wire()
    inner_edge = BRepBuilderAPI_MakeEdge(gp_Circ(profile_ax2, r_inner)).Edge()
    inner_wire = BRepBuilderAPI_MakeWire(inner_edge).Wire()

    face_builder = BRepBuilderAPI_MakeFace(outer_wire, True)
    face_builder.Add(inner_wire.Reversed())
    annular_face = face_builder.Face()

    pipe_shape = BRepOffsetAPI_MakePipe(spine_wire, annular_face).Shape()
    valid = bool(BRepCheck_Analyzer(pipe_shape).IsValid())

    props = GProp_GProps()
    brepgprop.VolumeProperties(pipe_shape, props)
    solid_volume_mm3 = float(props.Mass())
    internal_fluid_volume_mm3 = math.pi * (r_inner ** 2) * centerline_length_mm

    elev_mm = float(pts[-1][2] - pts[0][2])
    seg = PipeSegment(
        name='pipe_run',
        length=centerline_length_mm * mm,
        inner_diameter=id_mm * mm,
        roughness=rough_mm * mm,
        elevation_change=elev_mm * mm,
        fittings=fittings,
    )
    hydraulic_result = analyze_pipe_run([seg], flow_rate_lpm=flow, fluid=fluid)

    return PipeRunBRepResult(
        shape=pipe_shape,
        valid=valid,
        centerline_length_mm=centerline_length_mm,
        solid_volume_mm3=solid_volume_mm3,
        internal_fluid_volume_mm3=internal_fluid_volume_mm3,
        hydraulic_result=hydraulic_result,
    )
