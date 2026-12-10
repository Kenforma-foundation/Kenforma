"""OCC builder for ``Part.wrap`` — cylinder-chart emboss / deboss."""

from __future__ import annotations

import math

from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.face_ops import (
    _require_closed_solid,
    _resolve_op_faces,
)
from kenforma.export._step.occ_util import _occ_available
from kenforma.part.wrap import (
    CAP_AREA_MISMATCH,
    NO_BODY,
    NO_OCC,
    NO_SOLID,
    NOT_CYLINDRICAL,
    SKETCH_LARGER,
    sketch_bbox_si,
    sketch_box_fits_chart,
)


#: Bite the host so the wrap tool is not tangent to the cylinder.
_OVERLAP_MM = 0.05

#: Sketch that overruns the developed face by less than this still fits.
_FIT_TOL_MM = 1e-6

#: (u, v) samples on an arc / circle / ellipse pcurve. Odd so the
#: parametric midpoint is one of them.
_CURVE_SAMPLES = 33

#: Sewing tolerance for the near / far caps and ruled sides, mm.
_SEW_TOL_MM = 1e-4


def build_wrap(evaluator, node, params, current_solid):
    """Map the closed sketch onto a cylindrical face and offset by depth."""
    if not _occ_available():
        raise FeatureBuildError(NO_OCC)
    if current_solid is None:
        raise FeatureBuildError(NO_BODY.format(name=node.name))

    mode = str(params.get('mode') or 'emboss')
    depth_si = float(params.get('depth_si') or 0.0)
    depth_mm = depth_si * 1000.0
    if depth_mm <= 0.0 or not math.isfinite(depth_mm):
        raise FeatureBuildError(
            f"'{node.name}': wrap depth must be a positive length."
        )

    sk, _plane = evaluator._resolve_sketch(params)
    if sk is None:
        raise FeatureBuildError(
            f"'{node.name}': wrap sketch {params.get('sketch')!r} "
            f"was not found."
        )

    pairs = _resolve_op_faces(evaluator, node, params, current_solid, op='wrap')
    if len(pairs) != 1:
        raise FeatureBuildError(
            f"'{node.name}': wrap takes one cylindrical face."
        )
    named, occ_face = pairs[0]
    cyl, u_min, u_max, v_min, v_max = _cylinder_chart(node, named, occ_face)
    radius_mm = float(cyl.Radius())
    width_mm = radius_mm * abs(float(u_max) - float(u_min))
    height_mm = abs(float(v_max) - float(v_min))
    _refuse_if_sketch_misses_face(
        node, sk, radius_mm, width_mm, height_mm,
        u_min, u_max, v_min, v_max)

    groups = _classified_faces(sk, node)
    sign = _outward_radius_sign(occ_face, cyl, u_min, u_max, v_min, v_max)
    ax3 = cyl.Position()

    if mode == 'emboss':
        r_near = radius_mm - sign * _OVERLAP_MM
        r_far = radius_mm + sign * depth_mm
    else:
        r_near = radius_mm + sign * _OVERLAP_MM
        r_far = radius_mm - sign * depth_mm
    if r_near <= 0.0 or r_far <= 0.0:
        raise FeatureBuildError(
            f"'{node.name}': wrap depth reaches the cylinder axis."
        )

    tools = []
    for group in groups:
        tools.append(_tool_from_group(
            node, group, ax3, radius_mm, r_near, r_far, u_min, v_min))
    tool = tools[0]
    for extra in tools[1:]:
        tool = evaluator._fuse(tool, extra)
    _require_closed_solid(node, tool, pairs, op='wrap')

    if mode == 'emboss':
        solid = evaluator._fuse(current_solid, tool)
    else:
        solid = evaluator._cut(current_solid, tool)
    if solid is None:
        raise FeatureBuildError(NO_SOLID.format(name=node.name))
    _require_closed_solid(node, solid, pairs, op='wrap')
    return solid


def _classified_faces(sk, node):
    from kenforma.export.sketch_loops import classify_sketch_profile

    return classify_sketch_profile(sk, feature=node.name)


def _refuse_if_sketch_misses_face(
        node, sk, radius_mm, width_mm, height_mm,
        u_min, u_max, v_min, v_max):
    box = sketch_bbox_si(sk)
    if box is None:
        raise FeatureBuildError(SKETCH_LARGER.format(name=node.name))
    xmin, ymin, xmax, ymax = box
    sketch_w = (float(xmax) - float(xmin)) * 1000.0
    sketch_h = (float(ymax) - float(ymin)) * 1000.0
    if (sketch_w > width_mm + _FIT_TOL_MM
            or sketch_h > height_mm + _FIT_TOL_MM):
        raise FeatureBuildError(SKETCH_LARGER.format(name=node.name))
    if not sketch_box_fits_chart(
            box, radius_mm, u_min, u_max, v_min, v_max, tol_mm=_FIT_TOL_MM):
        raise FeatureBuildError(SKETCH_LARGER.format(name=node.name))


def _cylinder_chart(node, named, occ_face):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder

    surf = BRepAdaptor_Surface(occ_face)
    if surf.GetType() != GeomAbs_Cylinder:
        raise FeatureBuildError(
            NOT_CYLINDRICAL.format(
                name=node.name, face=named.identifier))
    return (
        surf.Cylinder(),
        float(surf.FirstUParameter()),
        float(surf.LastUParameter()),
        float(surf.FirstVParameter()),
        float(surf.LastVParameter()),
    )


def _outward_radius_sign(occ_face, cyl, u_min, u_max, v_min, v_max):
    """+1 when the face normal points away from the axis."""
    from OCC.Core.BRepLProp import BRepLProp_SLProps
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.TopAbs import TopAbs_REVERSED

    surf = BRepAdaptor_Surface(occ_face)
    u_mid = 0.5 * (float(u_min) + float(u_max))
    v_mid = 0.5 * (float(v_min) + float(v_max))
    props = BRepLProp_SLProps(surf, u_mid, v_mid, 1, 1e-9)
    if not props.IsNormalDefined():
        return 1.0
    normal = props.Normal()
    if occ_face.Orientation() == TopAbs_REVERSED:
        normal.Reverse()
    point = props.Value()
    loc = cyl.Location()
    rx = point.X() - loc.X()
    ry = point.Y() - loc.Y()
    rz = point.Z() - loc.Z()
    axis = cyl.Axis().Direction()
    along = rx * axis.X() + ry * axis.Y() + rz * axis.Z()
    rx -= along * axis.X()
    ry -= along * axis.Y()
    rz -= along * axis.Z()
    dot = normal.X() * rx + normal.Y() * ry + normal.Z() * rz
    return 1.0 if dot >= 0.0 else -1.0


def _uv_of(x_m, y_m, chart_radius_mm, u0, v0):
    return (
        float(u0) + (float(x_m) * 1000.0) / float(chart_radius_mm),
        float(v0) + (float(y_m) * 1000.0),
    )


def _tool_from_group(node, group, ax3, chart_radius_mm, r_near, r_far, u0, v0):
    from OCC.Core.Geom import Geom_CylindricalSurface

    near_s = Geom_CylindricalSurface(ax3, float(r_near))
    far_s = Geom_CylindricalSurface(ax3, float(r_far))
    near_outer, near_edges = _pcurve_wire(
        group.outer, near_s, chart_radius_mm, u0, v0)
    far_outer, far_edges = _pcurve_wire(
        group.outer, far_s, chart_radius_mm, u0, v0)
    near_holes = [
        _pcurve_wire(hole, near_s, chart_radius_mm, u0, v0)
        for hole in group.holes
    ]
    far_holes = [
        _pcurve_wire(hole, far_s, chart_radius_mm, u0, v0)
        for hole in group.holes
    ]
    expected = _cap_area_mm2(group, r_near, chart_radius_mm)
    near_face = _cap_face(
        node, near_s, near_outer, [wire for wire, _e in near_holes], expected)
    expected_far = _cap_area_mm2(group, r_far, chart_radius_mm)
    far_face = _cap_face(
        node, far_s, far_outer, [wire for wire, _e in far_holes],
        expected_far)
    sides = [_ruled_face(node, a, b) for a, b in zip(near_edges, far_edges)]
    for (_nw, near_e), (_fw, far_e) in zip(near_holes, far_holes):
        sides.extend(_ruled_face(node, a, b) for a, b in zip(near_e, far_e))
    return _sew_solid(node, [near_face, far_face, *sides])


def _cap_area_mm2(group, radius_mm, chart_radius_mm):
    from kenforma.export.sketch_loops import loop_abs_area_m2

    area = loop_abs_area_m2(group.outer)
    for hole in group.holes:
        area -= loop_abs_area_m2(hole)
    return abs(area) * 1.0e6 * (float(radius_mm) / float(chart_radius_mm))


def _face_area_mm2(face) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    return abs(float(props.Mass()))


def _cap_face(node, surface, outer_wire, hole_wires, expected_mm2):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    def _build(outer, reverse_holes):
        maker = BRepBuilderAPI_MakeFace(surface, outer)
        if not maker.IsDone():
            return None
        for hole in hole_wires:
            wire = hole.Reversed() if reverse_holes else hole
            maker.Add(wire)
            if not maker.IsDone():
                return None
        return maker.Face()

    candidates = []
    for outer in (outer_wire, outer_wire.Reversed()):
        for reverse_holes in (True, False):
            face = _build(outer, reverse_holes)
            if face is not None:
                candidates.append(face)
    if not candidates:
        raise FeatureBuildError(
            f"'{node.name}': wrap could not build a cylinder-chart face."
        )
    tol = max(1e-2, abs(expected_mm2) * 1e-2)
    for face in candidates:
        if abs(_face_area_mm2(face) - abs(expected_mm2)) <= tol:
            return face
    raise FeatureBuildError(CAP_AREA_MISMATCH.format(name=node.name))


def _ruled_face(node, edge_a, edge_b):
    from OCC.Core.BRepFill import brepfill

    face = brepfill.Face(edge_a, edge_b)
    if face is None or face.IsNull():
        raise FeatureBuildError(
            f"'{node.name}': wrap could not build a ruled side face."
        )
    return face


def _sew_solid(node, faces):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_Sewing,
    )
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    sew = BRepBuilderAPI_Sewing(_SEW_TOL_MM)
    for face in faces:
        sew.Add(face)
    sew.Perform()
    sewn = sew.SewedShape()
    walk = TopExp_Explorer(sewn, TopAbs_SHELL)
    if not walk.More():
        raise FeatureBuildError(
            f"'{node.name}': wrap sew produced no shell."
        )
    maker = BRepBuilderAPI_MakeSolid(topods.Shell(walk.Current()))
    if not maker.IsDone():
        raise FeatureBuildError(
            f"'{node.name}': wrap could not sew a closed solid."
        )
    solid = maker.Solid()
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    if float(props.Mass()) < 0.0:
        solid = solid.Reversed()
    return solid


def _pcurve_wire(loop, surface, chart_radius_mm, u0, v0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeWire

    edges = _pcurve_edges(loop, surface, chart_radius_mm, u0, v0)
    maker = BRepBuilderAPI_MakeWire()
    for edge in edges:
        maker.Add(edge)
    if not maker.IsDone():
        raise FeatureBuildError(
            'wrap could not build a closed cylinder-chart wire.')
    return maker.Wire(), edges


def _pcurve_edges(loop, surface, chart_radius_mm, u0, v0):
    if loop.kind == 'circle':
        return [_spline_edge(
            surface,
            _sample_circle_xy(loop.circle),
            chart_radius_mm, u0, v0,
        )]
    if loop.kind == 'ellipse':
        return [_spline_edge(
            surface,
            _sample_ellipse_xy(loop.ellipse),
            chart_radius_mm, u0, v0,
        )]
    edges = []
    for seg in loop.segments:
        kind = seg[0]
        if kind == 'line':
            x0, y0, x1, y1 = (float(v) for v in seg[1:5])
            edges.append(_line_edge(
                surface, x0, y0, x1, y1, chart_radius_mm, u0, v0))
        elif kind == 'arc':
            _k, cx, cy, radius, start, sweep = seg
            edges.append(_spline_edge(
                surface,
                _sample_arc_xy(
                    float(cx), float(cy), float(radius),
                    float(start), float(sweep)),
                chart_radius_mm, u0, v0,
            ))
        else:
            raise FeatureBuildError(
                f'wrap does not map {kind!r} segments.')
    return edges


def _segment_points(seg, chart_radius_mm, sag_mm=None):
    """Sketch-space samples of one segment. Unknown kinds are refused."""
    del chart_radius_mm, sag_mm
    kind = seg[0]
    if kind == 'line':
        return [(float(seg[1]), float(seg[2]))]
    if kind == 'arc':
        _k, cx, cy, radius, start, sweep = seg
        return _sample_arc_xy(
            float(cx), float(cy), float(radius),
            float(start), float(sweep))
    raise FeatureBuildError(
        f'wrap does not map {kind!r} segments.')


def _line_edge(surface, x0, y0, x1, y1, chart_radius_mm, u0, v0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.BRepLib import breplib
    from OCC.Core.Geom2d import Geom2d_Line, Geom2d_TrimmedCurve
    from OCC.Core.gp import gp_Dir2d, gp_Pnt2d

    ua, va = _uv_of(x0, y0, chart_radius_mm, u0, v0)
    ub, vb = _uv_of(x1, y1, chart_radius_mm, u0, v0)
    du, dv = ub - ua, vb - va
    length = math.hypot(du, dv)
    if length < 1e-15:
        raise FeatureBuildError('wrap chart edge has zero length.')
    line = Geom2d_Line(gp_Pnt2d(ua, va), gp_Dir2d(du, dv))
    trimmed = Geom2d_TrimmedCurve(line, 0.0, length)
    maker = BRepBuilderAPI_MakeEdge(trimmed, surface, 0.0, length)
    if not maker.IsDone():
        raise FeatureBuildError('wrap could not build a chart line edge.')
    edge = maker.Edge()
    breplib.BuildCurves3d(edge, 1e-7)
    return edge


def _spline_edge(surface, xys, chart_radius_mm, u0, v0):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.BRepLib import breplib
    from OCC.Core.Geom2dAPI import Geom2dAPI_Interpolate
    from OCC.Core.TColStd import TColStd_HArray1OfReal
    from OCC.Core.TColgp import TColgp_HArray1OfPnt2d
    from OCC.Core.gp import gp_Pnt2d

    count = len(xys)
    if count < 2:
        raise FeatureBuildError('wrap chart curve needs two samples.')
    points = TColgp_HArray1OfPnt2d(1, count)
    parameters = TColStd_HArray1OfReal(1, count)
    for index, (x, y) in enumerate(xys):
        u, v = _uv_of(x, y, chart_radius_mm, u0, v0)
        points.SetValue(index + 1, gp_Pnt2d(u, v))
        parameters.SetValue(index + 1, index / (count - 1))
    interp = Geom2dAPI_Interpolate(points, parameters, False, 1e-9)
    interp.Perform()
    curve = interp.Curve()
    maker = BRepBuilderAPI_MakeEdge(
        curve, surface, curve.FirstParameter(), curve.LastParameter())
    if not maker.IsDone():
        raise FeatureBuildError('wrap could not build a chart curve edge.')
    edge = maker.Edge()
    breplib.BuildCurves3d(edge, 1e-7)
    return edge


def _sample_arc_xy(cx, cy, radius, start, sweep, steps=_CURVE_SAMPLES):
    count = max(int(steps), 3)
    if count % 2 == 0:
        count += 1
    pts = []
    for i in range(count):
        ang = float(start) + (i / (count - 1)) * float(sweep)
        pts.append((
            float(cx) + float(radius) * math.cos(ang),
            float(cy) + float(radius) * math.sin(ang),
        ))
    return pts


def _sample_circle_xy(circle, steps=_CURVE_SAMPLES):
    cx, cy, radius = (float(v) for v in circle)
    count = max(int(steps), 8)
    pts = []
    for i in range(count):
        ang = 2.0 * math.pi * i / count
        pts.append((cx + radius * math.cos(ang),
                    cy + radius * math.sin(ang)))
    pts.append(pts[0])
    return pts


def _sample_ellipse_xy(ellipse, steps=_CURVE_SAMPLES):
    cx, cy, semi_a, semi_b, ang = (float(v) for v in ellipse)
    ca, sa = math.cos(ang), math.sin(ang)
    count = max(int(steps), 8)
    pts = []
    for i in range(count):
        t = 2.0 * math.pi * i / count
        lx = semi_a * math.cos(t)
        ly = semi_b * math.sin(t)
        pts.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca))
    pts.append(pts[0])
    return pts
