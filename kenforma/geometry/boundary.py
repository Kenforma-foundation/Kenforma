"""Boundary boss/base — SolidWorks Boundary Boss parity.

``part.boundary([c1, c2], dir2=[c3, c4])`` builds a solid through
two or more direction-1 profile curves, optionally guided by
direction-2 curves. Authoring refusals (too few dir-1 curves, open
or mismatched profiles, dir-2 curves that miss the profiles) are
pure Python. The OCC solid uses ``BRepOffsetAPI_ThruSections``
when there are no guides. One direction-2 curve is honoured
(``AddGuide`` if this wrap exposes it, else
``BRepOffsetAPI_MakePipeShell`` with that guide as spine, else
the loft one-guide helper) and then checked: samples along the
guide must lie on the solid's skin.

Two or more direction-2 curves are interpolation constraints of a
Gordon network: true curve/curve intersections (per-edge
``GeomAPI_ExtremaCurveCurve``, not nearest-of-N samples) split
each closed section into bays, and each bay is a Stretch
``GeomFill_BSplineCurves`` patch whose V-sides **are** the guide
segments. Adjacent bays are sewn G0 along each shared guide. G1
or G2 across guides is not claimed (not measured). Guides that
miss a section, cross each other in the span, or overshoot the
first/last section refuse with a pinned sentence rather than a
silent unguided loft.
"""

from __future__ import annotations

TOO_FEW_DIR1 = (
    "Part.boundary(...) needs at least two direction-1 profile curves."
)
OPEN_OR_MISMATCHED = (
    "'{name}': direction-1 profiles are open or mismatched."
)
DIR2_NOT_TOUCHING = (
    "'{name}': direction-2 curve '{guide}' does not touch the "
    "direction-1 profiles."
)
GUIDES_NOT_HONORED = (
    "'{name}': direction-2 guides cannot be honoured."
)
GUIDES_CROSS = (
    "'{name}': direction-2 guides cross and cannot be honoured."
)
GUIDES_OFF_SPAN = (
    "'{name}': direction-2 guide '{guide}' does not span the "
    "direction-1 sections."
)
GUIDES_MISS = (
    "'{name}': direction-2 guide '{guide}' does not meet the "
    "direction-1 profiles."
)
NO_OCC = "pythonocc-core is required for Part.boundary."

# Same touch as loft rails: 1e-4 mm, stored as metres.
_TOUCH_M = 1e-4 * 1e-3
# Loft post-check: a honoured guide must sit on the skin.
_GUIDE_ON_SKIN_MM = 0.05
# Post-build: every dir-1 profile sampled this many times must
# sit on the skin at the same 0.05 mm gate as the guides.
_PROFILE_ON_SKIN_SAMPLES = 33
# Curve/curve meet for the Gordon grid (mm). Tighter than the
# on-skin gate; looser than Precision.Confusion so analytic
# conversions still register as touching.
_MEET_GAP_MM = 1e-3
# A guide whose endpoint lies this far (mm) off the first/last
# section is off the boundary span — it would fail on-skin.
_SPAN_OVERHANG_MM = _GUIDE_ON_SKIN_MM
_THRU_SECTIONS_GUIDE_ATTRS = ('AddGuide', 'SetGuide', 'AddRail')

# pythonocc wraps OCC Standard_OutOfRange from NearestPoints /
# Points as IndexError ("OpenCASCADE Error [Standard_OutOfRange]").
# Standard_Failure exists as a SWIG type but is not a BaseException
# and cannot appear in an except clause.
_OCC_ERRORS = (RuntimeError, IndexError)


class BoundaryBuildError(RuntimeError):
    """A boundary boss failed to build and must not be skipped."""


def flatten_curves(value):
    """One curve ref, or a nested list of refs, as a flat list."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        names = []
        for item in value:
            names.extend(flatten_curves(item))
        return names
    return [value]


def require_occ() -> None:
    """Refuse when pythonocc-core is not importable."""
    try:
        import OCC.Core.BRepOffsetAPI  # noqa: F401
    except ImportError as exc:
        raise BoundaryBuildError(NO_OCC) from exc


def occ_available() -> bool:
    try:
        import OCC.Core.BRepOffsetAPI  # noqa: F401
    except ImportError:
        return False
    return True


def _non_construction(sketch, attr):
    from kenforma.sketch._spline_loop import construction_entity_ids

    skip = construction_entity_ids(sketch)
    return [
        item for item in (getattr(sketch, attr, None) or {}).values()
        if id(item) not in skip
    ]


def profile_signature(sketch):
    """Closed-profile identity, or ``None`` when the sketch is open.

    Returns ``('polygon', n)``, ``('circle', None)``, or
    ``('ellipse', None)``. A ring, a mixed sketch, or an open chain
    is ``None`` — those are the open/mismatched refusal.
    """
    from kenforma.sketch._spline_loop import lines_form_closed_cycle

    if sketch is None:
        return None
    circles = _non_construction(sketch, '_circles')
    ellipses = _non_construction(sketch, '_ellipses')
    polylines = _non_construction(sketch, '_polylines')
    lines = _non_construction(sketch, '_lines')
    arcs = _non_construction(sketch, '_arcs')
    curves = _non_construction(sketch, '_curves')
    if circles and not (ellipses or polylines or lines or arcs or curves):
        if len(circles) != 1:
            return None
        return ('circle', None)
    if ellipses and not (circles or polylines or lines or arcs or curves):
        if len(ellipses) != 1:
            return None
        return ('ellipse', None)
    if len(polylines) == 1 and not (
            circles or ellipses or lines or arcs or curves):
        poly = polylines[0]
        pts = list(getattr(poly, 'points_si', None) or ())
        if not getattr(poly, 'closed', True):
            return None
        n = len(pts)
        if n < 3:
            return None
        return ('polygon', n)
    if lines and not (circles or ellipses or polylines or arcs):
        if not lines_form_closed_cycle(sketch):
            return None
        return ('polygon', len(lines))
    return None


def check_dir1_profiles(name, sketches) -> None:
    """Refuse open or mismatched direction-1 profiles."""
    if len(sketches) < 2:
        raise ValueError(TOO_FEW_DIR1)
    sigs = [profile_signature(sk) for sk in sketches]
    if any(sig is None for sig in sigs):
        raise ValueError(OPEN_OR_MISMATCHED.format(name=name))
    kinds = {sig[0] for sig in sigs}
    if kinds == {'polygon'}:
        counts = {sig[1] for sig in sigs}
        if len(counts) != 1:
            raise ValueError(OPEN_OR_MISMATCHED.format(name=name))
        return
    if kinds <= {'circle', 'ellipse'}:
        return
    raise ValueError(OPEN_OR_MISMATCHED.format(name=name))


def _xy_to_m(plane_obj, x, y):
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.sketch._base import SketchPlane

    frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
    if frame is not None:
        o, ax, ay = frame.origin, frame.ax_x, frame.ax_y
        return (
            o[0] + x * ax[0] + y * ay[0],
            o[1] + x * ax[1] + y * ay[1],
            o[2] + x * ax[2] + y * ay[2],
        )
    offset = float(getattr(plane_obj, 'offset', 0.0) or 0.0)
    plane = getattr(plane_obj, 'plane', None)
    kind = getattr(plane, 'value', plane) or SketchPlane.XY
    if kind == SketchPlane.XZ or kind == 'XZ':
        return (x, offset, y)
    if kind == SketchPlane.YZ or kind == 'YZ':
        return (offset, x, y)
    return (x, y, offset)


def plane_for_sketch(part, sketch):
    if sketch is None:
        return None
    wanted = getattr(sketch, 'name', None)
    for feature in getattr(part, '_features', ()) or ():
        if getattr(feature, 'kind', '') != 'sketch':
            continue
        params = getattr(feature, 'params', None) or {}
        sk = params.get('sketch')
        if sk is sketch or (
                sk is not None and getattr(sk, 'name', None) == wanted):
            return params.get('plane_obj')
    return None


def section_points_m(part, sketch):
    """World-metre vertices of a closed polygon section."""
    plane = plane_for_sketch(part, sketch)
    polylines = _non_construction(sketch, '_polylines')
    if len(polylines) == 1:
        return [
            _xy_to_m(plane, float(x), float(y))
            for x, y in (polylines[0].points_si or ())
        ]
    lines = _non_construction(sketch, '_lines')
    if lines:
        pts = []
        seen = set()
        for ln in lines:
            for end in (ln.start, ln.end):
                key = (id(end),)
                if key in seen:
                    continue
                seen.add(key)
                pts.append(_xy_to_m(plane, float(end.x), float(end.y)))
        return pts
    return []


def path_points_m(part, sketch):
    """World-metre polyline of an open direction-2 curve."""
    plane = plane_for_sketch(part, sketch)
    polylines = _non_construction(sketch, '_polylines')
    lines = _non_construction(sketch, '_lines')
    arcs = _non_construction(sketch, '_arcs')
    if len(polylines) == 1 and not lines and not arcs:
        return [
            _xy_to_m(plane, float(x), float(y))
            for x, y in (polylines[0].points_si or ())
        ]
    if len(lines) == 1 and not polylines and not arcs:
        ln = lines[0]
        return [
            _xy_to_m(plane, float(ln.start.x), float(ln.start.y)),
            _xy_to_m(plane, float(ln.end.x), float(ln.end.y)),
        ]
    if len(arcs) == 1 and not polylines and not lines:
        arc = arcs[0]
        start, end = arc.start_point, arc.end_point
        return [
            _xy_to_m(plane, float(start.x), float(start.y)),
            _xy_to_m(plane, float(end.x), float(end.y)),
        ]
    return []


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a):
    length = _dot(a, a) ** 0.5
    if length <= 1e-30:
        return (0.0, 0.0, 0.0)
    return (a[0] / length, a[1] / length, a[2] / length)


def _plane_axes(plane, cx, cy):
    origin = _xy_to_m(plane, cx, cy)
    ax = _norm(_sub(_xy_to_m(plane, cx + 1.0, cy), origin))
    ay = _norm(_sub(_xy_to_m(plane, cx, cy + 1.0), origin))
    return origin, ax, ay


def _circle_geom(part, sketch):
    circles = _non_construction(sketch, '_circles')
    if len(circles) != 1:
        return None
    circle = circles[0]
    cx, cy = float(circle.center.x), float(circle.center.y)
    return (*_plane_axes(plane_for_sketch(part, sketch), cx, cy),
            float(circle.radius))


def _ellipse_geom(part, sketch):
    import math

    ellipses = _non_construction(sketch, '_ellipses')
    if len(ellipses) != 1:
        return None
    ellipse = ellipses[0]
    cx, cy = float(ellipse.center.x), float(ellipse.center.y)
    origin, ax, ay = _plane_axes(plane_for_sketch(part, sketch), cx, cy)
    ang = float(getattr(ellipse, 'angle_rad',
                        getattr(ellipse, 'angle', 0.0)) or 0.0)
    cos_a, sin_a = math.cos(ang), math.sin(ang)
    ex = (
        cos_a * ax[0] + sin_a * ay[0],
        cos_a * ax[1] + sin_a * ay[1],
        cos_a * ax[2] + sin_a * ay[2],
    )
    ey = (
        -sin_a * ax[0] + cos_a * ay[0],
        -sin_a * ax[1] + cos_a * ay[1],
        -sin_a * ax[2] + cos_a * ay[2],
    )
    return (
        origin, _norm(ex), _norm(ey),
        float(getattr(
            ellipse, 'semi_major',
            getattr(ellipse, 'radius_x',
                    getattr(ellipse, 'major_radius', 0.0)))),
        float(getattr(
            ellipse, 'semi_minor',
            getattr(ellipse, 'radius_y',
                    getattr(ellipse, 'minor_radius', 0.0)))),
    )


def _point_to_circle_m(point, center, ax, ay, radius):
    delta = _sub(point, center)
    u, v = _dot(delta, ax), _dot(delta, ay)
    normal = _cross(ax, ay)
    out = _dot(delta, normal)
    radial = (u * u + v * v) ** 0.5
    return ((radial - radius) ** 2 + out * out) ** 0.5


def _point_to_ellipse_m(point, center, ex, ey, major, minor):
    if major <= 0.0 or minor <= 0.0:
        return float('inf')
    delta = _sub(point, center)
    u, v = _dot(delta, ex), _dot(delta, ey)
    out = _dot(delta, _cross(ex, ey))
    rho = (u * u + v * v) ** 0.5
    if rho <= 1e-30:
        return ((min(major, minor)) ** 2 + out * out) ** 0.5
    cos_t, sin_t = u / rho, v / rho
    r_ell = (major * minor) / (
        (minor * cos_t) ** 2 + (major * sin_t) ** 2
    ) ** 0.5
    return ((rho - r_ell) ** 2 + out * out) ** 0.5


def _dist2(a, b):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def _point_to_segment_m(point, a, b):
    ax, ay, az = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    length2 = ax * ax + ay * ay + az * az
    if length2 <= 1e-30:
        return _dist2(point, a) ** 0.5
    t = ((point[0] - a[0]) * ax + (point[1] - a[1]) * ay
         + (point[2] - a[2]) * az) / length2
    t = 0.0 if t < 0.0 else 1.0 if t > 1.0 else t
    closest = (a[0] + t * ax, a[1] + t * ay, a[2] + t * az)
    return _dist2(point, closest) ** 0.5


def _point_to_polyline_m(point, pts):
    if not pts:
        return float('inf')
    if len(pts) == 1:
        return _dist2(point, pts[0]) ** 0.5
    return min(
        _point_to_segment_m(point, a, b)
        for a, b in zip(pts, pts[1:])
    )


def guide_touches_profile(part, guide, section) -> bool:
    """True when a dir-2 end meets the profile, or a vertex meets the rail.

    Circles and ellipses use the real curve (radius minus distance
    to the centre, in-plane), not four cardinal samples. The centre
    is not a profile point.
    """
    guide_pts = path_points_m(part, guide)
    if not guide_pts:
        return False
    circle = _circle_geom(part, section)
    if circle is not None:
        for end in (guide_pts[0], guide_pts[-1]):
            if _point_to_circle_m(end, *circle) <= _TOUCH_M:
                return True
        return False
    ellipse = _ellipse_geom(part, section)
    if ellipse is not None:
        for end in (guide_pts[0], guide_pts[-1]):
            if _point_to_ellipse_m(end, *ellipse) <= _TOUCH_M:
                return True
        return False
    section_pts = section_points_m(part, section)
    if not section_pts:
        return False
    for end in (guide_pts[0], guide_pts[-1]):
        if _point_to_polyline_m(end, section_pts) <= _TOUCH_M:
            return True
    for point in section_pts:
        if _point_to_polyline_m(point, guide_pts) <= _TOUCH_M:
            return True
    return False


def check_dir2_touch(part, name, profiles, guides) -> None:
    """Refuse a direction-2 curve that misses either dir-1 profile."""
    for guide in guides:
        for section in profiles:
            if guide_touches_profile(part, guide, section):
                continue
            raise ValueError(DIR2_NOT_TOUCHING.format(
                name=name, guide=getattr(guide, 'name', '?')))


def _thru_sections_guide_callable(maker):
    for attr in _THRU_SECTIONS_GUIDE_ATTRS:
        cand = getattr(maker, attr, None)
        if callable(cand):
            return cand
    return None


def _shape_is_solid(shape) -> bool:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    return walk.More()


def _solid_volume_mm3(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _require_valid_solid(node, shape):
    name = getattr(node, 'name', 'boundary')
    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        raise BoundaryBuildError(f"'{name}': boundary contributed no solid.")
    if not _shape_is_solid(shape):
        raise BoundaryBuildError(f"'{name}': boundary contributed no solid.")
    try:
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        valid = BRepCheck_Analyzer(shape).IsValid()
    except Exception:
        valid = False
    if not valid:
        raise BoundaryBuildError(f"'{name}': boundary is not a valid solid.")
    volume = _solid_volume_mm3(shape)
    if volume <= 0.0:
        raise BoundaryBuildError(
            f"'{name}': boundary produced no solid volume "
            f"({volume:.6f} mm3)."
        )
    return shape


def _thru_sections_solid(wires, guides=None):
    """Ruled ThruSections through ``wires``.

    When ``guides`` is a non-empty list this wrap must expose a
    guide-curve method; otherwise return ``None`` so the caller can
    honour another way or refuse. Never attach nothing and keep going.
    """
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

    ruled = len(wires) == 2
    maker = BRepOffsetAPI_ThruSections(True, ruled)
    if hasattr(maker, 'CheckCompatibility'):
        # Compatibility reorders start vertex and winding so a
        # rotated or reversed polygon does not twist the loft.
        maker.CheckCompatibility(True)
    for wire in wires:
        maker.AddWire(wire)
    if guides:
        add_guide = _thru_sections_guide_callable(maker)
        if add_guide is None:
            return None
        for guide in guides:
            add_guide(guide)
    maker.Build()
    if not maker.IsDone():
        raise RuntimeError('BRepOffsetAPI_ThruSections was not done')
    return maker.Shape()


def _honor_dir2_pipe_shell(wires, guides):
    """MakePipeShell along a single guide. Two-plus uses the Gordon path."""
    from kenforma.export._step.sweep import _make_pipe_shell

    try:
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
    except ImportError:
        return None
    if BRepOffsetAPI_MakePipeShell is None or len(guides) != 1:
        return None
    return _make_pipe_shell(
        guides[0], wires,
        frame=False,
        contact_mode=None,
        curvilinear_equivalence=None,
        with_contact=False,
        with_correction=False,
    )


def _honor_dir2_loft_helpers(evaluator, node, wires, guides, guide_names, dir1):
    """Reuse the loft one-guide pipe. Two-plus uses the Gordon path."""
    if len(guides) != 1:
        return None
    sections = []
    extracted = []
    for sketch_name in dir1:
        sk, plane_obj = evaluator._sketches_by_name.get(
            sketch_name, (None, None))
        if sk is None:
            return None
        sections.append((sk, plane_obj))
        extracted.append(evaluator._loft_section_nodes(sk, plane_obj))
    evaluator._loft_guide_precheck(
        node, sections, extracted, wires, guides[0], guide_names[0])
    return evaluator._guided_loft_solid(
        node, getattr(node, 'params', None) or {},
        sections, extracted, wires, guides[0], guide_names[0],
    )


def _guides_on_skin(evaluator, shape, guides) -> bool:
    """True when sampled points of every guide sit on the solid skin."""
    return _wires_on_skin(
        evaluator, shape, guides, n=_PROFILE_ON_SKIN_SAMPLES)


def _wires_on_skin(evaluator, shape, wires, *, n: int) -> bool:
    """True when ``n`` samples of every wire sit on the solid skin."""
    if not wires or not _usable_guided_solid(shape):
        return False
    try:
        skin = evaluator._loft_solid_skin(shape)
        for wire in wires:
            for point in evaluator._sample_wire_mm(wire, n):
                gap = evaluator._point_to_shape_mm(point, skin)
                if gap > _GUIDE_ON_SKIN_MM:
                    return False
    except Exception:
        return False
    return True


def _solid_self_intersects(solid) -> bool:
    """True when BOPAlgo reports a self-interference on ``solid``."""
    try:
        from OCC.Core.BOPAlgo import BOPAlgo_ArgumentAnalyzer
    except ImportError:
        return False
    try:
        analyzer = BOPAlgo_ArgumentAnalyzer()
        setter = getattr(analyzer, 'SetShape1', None) or analyzer.SetShape
        setter(solid)
        analyzer.SetSelfInterMode(True)
        analyzer.Perform()
        if analyzer.HasFaulty():
            return True
        result = analyzer.GetCheckResult()
        size = getattr(result, 'Size', None)
        if callable(size):
            return int(size()) > 0
    except _OCC_ERRORS:
        return False
    return False


def _usable_guided_solid(shape):
    """True when ``shape`` is a BRepCheck-valid solid with volume."""
    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return False
    if not _shape_is_solid(shape):
        return False
    try:
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        if not BRepCheck_Analyzer(shape).IsValid():
            return False
    except Exception:
        return False
    try:
        return _solid_volume_mm3(shape) > 0.0
    except Exception:
        return False


def _model_tolerance_mm(*shapes) -> float:
    """Sewing/face tolerance: OCC model tolerance, not a 1e-2 mm guess.

    Floor is ``Precision.Confusion()`` (1e-7 in model units). Raised
    to the largest vertex/edge/face tolerance already on ``shapes``
    so a sewn shell meets at the same tolerance the input B-rep uses.
    """
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.Precision import precision
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer

    tol = float(precision.Confusion())
    for shape in shapes:
        if shape is None or getattr(shape, 'IsNull', lambda: True)():
            continue
        for kind in (TopAbs_VERTEX, TopAbs_EDGE, TopAbs_FACE):
            walk = TopExp_Explorer(shape, kind)
            while walk.More():
                tol = max(tol, float(BRep_Tool.Tolerance(walk.Current())))
                walk.Next()
    return tol


def _wire_edges(wire):
    from OCC.Core.BRepTools import BRepTools_WireExplorer
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    edges = []
    exp = BRepTools_WireExplorer(wire)
    while exp.More():
        edges.append(topods.Edge(exp.Current()))
        exp.Next()
    if edges:
        return edges
    walk = TopExp_Explorer(wire, TopAbs_EDGE)
    while walk.More():
        edges.append(topods.Edge(walk.Current()))
        walk.Next()
    return edges


def _copy_bspline(curve):
    from OCC.Core.Geom import Geom_BSplineCurve

    copied = Geom_BSplineCurve.DownCast(curve.Copy())
    if copied is not None:
        return copied
    down = Geom_BSplineCurve.DownCast(curve)
    if down is not None:
        return down
    raise RuntimeError('curve is not a Geom_BSplineCurve')


def _as_bspline(curve):
    from OCC.Core.Geom import Geom_BSplineCurve
    from OCC.Core.GeomConvert import geomconvert

    down = Geom_BSplineCurve.DownCast(curve)
    if down is not None:
        return _copy_bspline(down)
    return geomconvert.CurveToBSplineCurve(curve)


def _reversed_bspline(curve):
    from OCC.Core.Geom import Geom_BSplineCurve

    rev = Geom_BSplineCurve.DownCast(curve.Reversed())
    if rev is not None:
        return rev
    copied = _copy_bspline(curve)
    copied.Reverse()
    return copied


def _edge_to_bspline(edge):
    """Exact analytic→BSpline conversion of one oriented edge (mm)."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.Geom import Geom_TrimmedCurve
    from OCC.Core.GeomConvert import geomconvert
    from OCC.Core.TopAbs import TopAbs_REVERSED

    got = BRep_Tool.Curve(edge)
    if isinstance(got, (tuple, list)) and len(got) >= 3:
        curve, u0, u1 = got[0], float(got[1]), float(got[2])
    elif isinstance(got, (tuple, list)) and len(got) >= 2:
        curve, u0 = got[0], float(got[1])
        u1 = float(curve.LastParameter())
    else:
        curve = got
        u0 = float(curve.FirstParameter())
        u1 = float(curve.LastParameter())
    loc = edge.Location()
    if loc is not None and not loc.IsIdentity():
        curve = curve.Transformed(loc.Transformation())
    if u0 > u1:
        u0, u1 = u1, u0
    trimmed = Geom_TrimmedCurve(curve, u0, u1)
    bspline = geomconvert.CurveToBSplineCurve(trimmed)
    if edge.Orientation() == TopAbs_REVERSED:
        return _reversed_bspline(bspline)
    return bspline


def _concatenate_bsplines(curves, tol: float):
    from OCC.Core.GeomConvert import GeomConvert_CompCurveToBSplineCurve

    if not curves:
        raise RuntimeError('no curves to concatenate')
    if len(curves) == 1:
        return _copy_bspline(curves[0])
    conv = GeomConvert_CompCurveToBSplineCurve(curves[0])
    for curve in curves[1:]:
        added = conv.Add(curve, float(tol), True, False)
        if added:
            continue
        acc = conv.BSplineCurve()
        snapped = _copy_bspline(curve)
        snapped.SetPole(1, acc.Value(acc.LastParameter()))
        added = conv.Add(snapped, float(tol), True, False)
        if not added:
            raise RuntimeError('GeomConvert_CompCurveToBSplineCurve.Add failed')
    result = conv.BSplineCurve()
    if result is None or getattr(result, 'IsNull', lambda: False)():
        raise RuntimeError('GeomConvert_CompCurveToBSplineCurve produced nothing')
    return result


def _wire_to_exact_bspline(wire, tol: float):
    """Closed or open wire as one BSpline, analytic edges kept exact."""
    edges = _wire_edges(wire)
    if not edges:
        raise RuntimeError('wire contains no edges')
    return _concatenate_bsplines([_edge_to_bspline(e) for e in edges], tol)


def _project_u(curve, pnt):
    from OCC.Core.GeomAPI import GeomAPI_ProjectPointOnCurve

    proj = GeomAPI_ProjectPointOnCurve(pnt, curve)
    if proj.NbPoints() == 0:
        raise RuntimeError('point does not project onto curve')
    return float(proj.LowerDistanceParameter()), float(proj.LowerDistance())


def _segment_bspline(curve, u0: float, u1: float):
    from OCC.Core.Geom import Geom_BSplineCurve

    if abs(u1 - u0) <= 1e-15:
        raise RuntimeError('degenerate curve segment')
    seg = Geom_BSplineCurve.DownCast(curve.Copy())
    if seg is None:
        seg = _as_bspline(curve)
    if u1 >= u0:
        seg.Segment(u0, u1)
        return seg
    seg.Segment(u1, u0)
    return _reversed_bspline(seg)


def _param_delta_for_length(curve, length_mm: float) -> float:
    """Convert a millimetre length to a parameter delta on ``curve``."""
    from OCC.Core.GCPnts import GCPnts_AbscissaPoint
    from OCC.Core.GeomAdaptor import GeomAdaptor_Curve

    ua = float(curve.FirstParameter())
    ub = float(curve.LastParameter())
    span = ub - ua
    if span <= 0.0:
        return 0.0
    try:
        curve_len = float(GCPnts_AbscissaPoint.Length(GeomAdaptor_Curve(curve)))
    except _OCC_ERRORS:
        curve_len = 0.0
    if curve_len <= 1e-30:
        return 0.0
    return abs(float(length_mm)) * span / curve_len


def _curve_is_closed(curve) -> bool:
    try:
        if bool(curve.IsClosed()):
            return True
    except RuntimeError:
        pass
    p0 = curve.Value(float(curve.FirstParameter()))
    p1 = curve.Value(float(curve.LastParameter()))
    return p0.Distance(p1) <= 1e-7


def _trim_forward(curve, u0: float, u1: float, tol_mm: float):
    """Arc from ``u0`` to ``u1``. Open curves never wrap.

    ``tol_mm`` is a length (mm), converted to a parameter delta via
    curve length / parameter span. It is never used as a raw ``du``.
    """
    ua = float(curve.FirstParameter())
    ub = float(curve.LastParameter())
    du = _param_delta_for_length(curve, tol_mm)
    if not _curve_is_closed(curve):
        if abs(u1 - u0) <= max(du, 1e-15):
            raise RuntimeError('degenerate open curve segment')
        return _segment_bspline(curve, u0, u1)
    if u1 + du >= u0:
        return _segment_bspline(curve, u0, max(u1, u0 + max(du, 1e-15)))
    pieces = []
    if abs(ub - u0) > max(du, 1e-15):
        pieces.append(_segment_bspline(curve, u0, ub))
    if abs(u1 - ua) > max(du, 1e-15):
        pieces.append(_segment_bspline(curve, ua, u1))
    if not pieces:
        raise RuntimeError('wrapped curve segment is empty')
    if len(pieces) == 1:
        return pieces[0]
    return _concatenate_bsplines(pieces, max(float(tol_mm), 1e-9))


def _trim_between_points(curve, p_start, p_end, tol: float):
    """Exact BSpline arc from ``p_start`` to ``p_end`` along ``curve``.

    Walks increasing parameter, wrapping a closed seam when ``p_end``
    sits before ``p_start``. Poles 1 and N are snapped so GeomFill
    corners coincide at 0.0 mm.
    """
    u0, _d0 = _project_u(curve, p_start)
    u1, _d1 = _project_u(curve, p_end)
    seg = _trim_forward(curve, u0, u1, tol)
    seg.SetPole(1, p_start)
    seg.SetPole(seg.NbPoles(), p_end)
    return seg


def _extrema_is_parallel(extrema) -> bool:
    is_par = getattr(extrema, 'IsParallel', None)
    if not callable(is_par):
        return False
    try:
        return bool(is_par())
    except _OCC_ERRORS:
        return False


def _extrema_nb(extrema) -> int:
    """``NbExtrema`` or 0. Never calls ``NearestPoints``."""
    try:
        return int(extrema.NbExtrema())
    except _OCC_ERRORS:
        return 0
    except (TypeError, ValueError):
        return 0


def _iter_extrema_points(extrema):
    """Yield ``(p_on_first, p_on_second, distance)`` for each discrete extremum.

    Parallel curves and ``NbExtrema() == 0`` have no unique nearest
    pair; this never calls ``NearestPoints``.
    """
    from OCC.Core.gp import gp_Pnt

    n = _extrema_nb(extrema)
    if n <= 0 or _extrema_is_parallel(extrema):
        return
    for index in range(1, n + 1):
        p1 = gp_Pnt()
        p2 = gp_Pnt()
        try:
            extrema.Points(index, p1, p2)
            dist = float(extrema.Distance(index))
        except _OCC_ERRORS:
            continue
        yield p1, p2, dist


def _curve_edge_meet(section_wire, guide_curve, *, max_gap: float):
    """True section/guide intersection via per-edge curve/curve extrema."""
    from OCC.Core.GeomAPI import GeomAPI_ExtremaCurveCurve

    best_d = float('inf')
    best_p = None
    saw_parallel = False
    for edge in _wire_edges(section_wire):
        try:
            section_curve = _edge_to_bspline(edge)
            extrema = GeomAPI_ExtremaCurveCurve(section_curve, guide_curve)
        except _OCC_ERRORS:
            continue
        n_ext = _extrema_nb(extrema)
        if _extrema_is_parallel(extrema) or n_ext <= 0:
            if _extrema_is_parallel(extrema):
                saw_parallel = True
            continue
        # Never NearestPoints when NbExtrema()==0 or IsParallel().
        for p_sec, _p_guide, gap in _iter_extrema_points(extrema):
            if gap >= best_d:
                continue
            best_d = gap
            best_p = p_sec
    if best_p is None or best_d > max_gap:
        return None, best_d, saw_parallel
    return best_p, best_d, False


def _guides_cross_in_span(guide_curves, grid_pts, *, max_gap: float) -> bool:
    """True when two guides meet away from every section intersection."""
    from OCC.Core.GeomAPI import GeomAPI_ExtremaCurveCurve

    n_g = len(guide_curves)
    for i in range(n_g):
        for j in range(i + 1, n_g):
            try:
                extrema = GeomAPI_ExtremaCurveCurve(
                    guide_curves[i], guide_curves[j])
            except _OCC_ERRORS:
                continue
            n_ext = _extrema_nb(extrema)
            if _extrema_is_parallel(extrema) or n_ext <= 0:
                if _extrema_is_parallel(extrema):
                    try:
                        gap = float(extrema.LowerDistance())
                    except _OCC_ERRORS:
                        gap = 0.0
                    if gap <= max_gap:
                        return True
                continue
            # Never NearestPoints: NbExtrema==0 / IsParallel are handled
            # above. Iterate every discrete extremum.
            for p1, p2, dist in _iter_extrema_points(extrema):
                if dist > max_gap:
                    continue
                at_section = False
                for row in grid_pts:
                    if (p1.Distance(row[i]) <= max_gap
                            or p1.Distance(row[j]) <= max_gap
                            or p2.Distance(row[i]) <= max_gap
                            or p2.Distance(row[j]) <= max_gap):
                        at_section = True
                        break
                if not at_section:
                    return True
    return False


def _cyclic_order_reversed(us) -> bool:
    """True when 3+ closed-section parameters are not cyclic-monotonic."""
    n = len(us)
    if n < 3:
        return False
    descents = 0
    for a, b in zip(us, list(us[1:]) + [us[0]]):
        if b < a:
            descents += 1
    return descents != 1


def _line_bspline(p0, p1):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge

    maker = BRepBuilderAPI_MakeEdge(p0, p1)
    if not maker.IsDone():
        raise RuntimeError('failed to make a linear rib between split points')
    return _edge_to_bspline(maker.Edge())


def _orient_open_to_span(curve, p_first, p_last):
    """Reverse an open guide so FirstParameter sits on the first section."""
    p_a = curve.Value(float(curve.FirstParameter()))
    p_b = curve.Value(float(curve.LastParameter()))
    if (p_a.Distance(p_first) + p_b.Distance(p_last)
            <= p_a.Distance(p_last) + p_b.Distance(p_first)):
        return curve
    return _reversed_bspline(curve)


def _curve_length_mm(curve) -> float:
    from OCC.Core.GCPnts import GCPnts_AbscissaPoint
    from OCC.Core.GeomAdaptor import GeomAdaptor_Curve

    try:
        return float(GCPnts_AbscissaPoint.Length(GeomAdaptor_Curve(curve)))
    except _OCC_ERRORS:
        return 0.0


def _section_bay_pieces(wire, p_start, p_end, *, meet_gap: float):
    """Smooth edge trims walking ``wire`` forward from ``p_start`` to ``p_end``.

    Each piece is one C0-smooth edge. GeomFill never spans a corner.
    """
    edges = _wire_edges(wire)
    if not edges:
        raise RuntimeError('section wire has no edges')
    candidates = []
    for i, edge in enumerate(edges):
        curve = _edge_to_bspline(edge)
        u, d = _project_u(curve, p_start)
        if d > meet_gap:
            continue
        remain = float(curve.LastParameter()) - u
        candidates.append((remain, i, u))
    if not candidates:
        raise RuntimeError('bay start is not on the section')
    candidates.sort(key=lambda item: (-item[0], item[1]))
    _remain, start_i, start_u = candidates[0]
    n = len(edges)
    pieces = []
    for k in range(n + 1):
        idx = (start_i + k) % n
        curve = _edge_to_bspline(edges[idx])
        u_a = start_u if k == 0 else float(curve.FirstParameter())
        u_last = float(curve.LastParameter())
        du = max(_param_delta_for_length(curve, meet_gap), 1e-12)
        u_end, d_end = _project_u(curve, p_end)
        if d_end <= meet_gap and u_end + du >= u_a:
            if abs(u_end - u_a) > du:
                pieces.append(_segment_bspline(curve, u_a, u_end))
            break
        if abs(u_last - u_a) > du:
            pieces.append(_segment_bspline(curve, u_a, u_last))
        if curve.Value(u_last).Distance(p_end) <= meet_gap:
            break
    else:
        raise RuntimeError('bay walk did not reach the end')
    if not pieces:
        raise RuntimeError('bay walk produced no edges')
    return pieces


def _piece_lengths(pieces):
    lengths = [_curve_length_mm(curve) for curve in pieces]
    return lengths, float(sum(lengths))


def _c0_fractions(lengths, total: float):
    if total <= 1e-30:
        return [0.0, 1.0]
    fracs = [0.0]
    acc = 0.0
    for length in lengths[:-1]:
        acc += length
        fracs.append(acc / total)
    fracs.append(1.0)
    return fracs


def _unique_fractions(values, *, eps: float):
    out = []
    for raw in sorted(float(v) for v in values):
        v = min(1.0, max(0.0, raw))
        if not out or abs(v - out[-1]) > eps:
            out.append(v)
    if not out:
        return [0.0, 1.0]
    out[0] = 0.0
    out[-1] = 1.0
    if len(out) == 1:
        out.append(1.0)
    return out


def _point_at_fraction(pieces, lengths, total, s):
    if s <= 0.0:
        curve = pieces[0]
        return curve.Value(float(curve.FirstParameter()))
    if s >= 1.0:
        curve = pieces[-1]
        return curve.Value(float(curve.LastParameter()))
    target = s * total
    acc = 0.0
    for curve, length in zip(pieces, lengths):
        if acc + length >= target - 1e-12:
            u_a = float(curve.FirstParameter())
            u_b = float(curve.LastParameter())
            local = 0.0 if length <= 1e-30 else (target - acc) / length
            local = min(1.0, max(0.0, local))
            return curve.Value(u_a + local * (u_b - u_a))
        acc += length
    curve = pieces[-1]
    return curve.Value(float(curve.LastParameter()))


def _trim_pieces_fraction(pieces, lengths, total, s0, s1):
    """One smooth BSpline covering arc-length fraction ``s0``..``s1``.

    Splits include every C0 joint, so this interval lies on one piece.
    """
    if s1 <= s0:
        raise RuntimeError('empty fraction trim')
    t0, t1 = s0 * total, s1 * total
    acc = 0.0
    segs = []
    for curve, length in zip(pieces, lengths):
        a, b = acc, acc + length
        acc = b
        if b <= t0 + 1e-12 or a >= t1 - 1e-12:
            continue
        u_a = float(curve.FirstParameter())
        u_b = float(curve.LastParameter())

        def _u_at(t):
            if length <= 1e-30:
                return u_a
            local = (t - a) / length
            local = min(1.0, max(0.0, local))
            return u_a + local * (u_b - u_a)

        ua = _u_at(max(t0, a))
        ub = _u_at(min(t1, b))
        if abs(ub - ua) <= 1e-15:
            continue
        segs.append(_segment_bspline(curve, ua, ub))
    if not segs:
        raise RuntimeError('fraction trim is empty')
    if len(segs) == 1:
        return segs[0]
    return _concatenate_bsplines(segs, 1e-9)


def _try_geomfill(c_u0, c_v1, c_u1, c_v0):
    """One 4-sided Stretch/Coons patch, or None if every orientation fails."""
    from OCC.Core.GeomFill import (
        GeomFill_BSplineCurves,
        GeomFill_CoonsStyle,
        GeomFill_StretchStyle,
    )

    styles = (GeomFill_StretchStyle, GeomFill_CoonsStyle)
    combos = (
        (c_u0, c_v1, c_u1, c_v0),
        (c_u0, c_v1, _reversed_bspline(c_u1), _reversed_bspline(c_v0)),
        (c_u0, _reversed_bspline(c_v1), _reversed_bspline(c_u1), c_v0),
        (_reversed_bspline(c_u0), c_v0, _reversed_bspline(c_u1), c_v1),
    )
    for style in styles:
        for curves in combos:
            try:
                filler = GeomFill_BSplineCurves(
                    _copy_bspline(curves[0]),
                    _copy_bspline(curves[1]),
                    _copy_bspline(curves[2]),
                    _copy_bspline(curves[3]),
                    style,
                )
            except _OCC_ERRORS:
                continue
            surf = filler.Surface()
            if surf is not None and not getattr(surf, 'IsNull', lambda: False)():
                return surf
    return None


def _make_face_from_surface(surf, tol: float):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    maker = BRepBuilderAPI_MakeFace(surf, float(tol))
    if not maker.IsDone():
        return None
    face = maker.Face()
    if face is None or face.IsNull():
        return None
    return face


def _make_face_from_wire(wire):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace

    face_maker = BRepBuilderAPI_MakeFace(wire, True)
    if face_maker.IsDone() and not face_maker.Face().IsNull():
        return face_maker.Face()
    face_maker = BRepBuilderAPI_MakeFace(wire)
    if face_maker.IsDone() and not face_maker.Face().IsNull():
        return face_maker.Face()
    return None


def _fix_solid_if_invalid(solid, *, name: str):
    """ShapeFix_Solid only when BRepCheck fails.

    A failed or still-invalid fix raises ``GUIDES_NOT_HONORED`` with
    the reason; it is never swallowed.
    """
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.ShapeFix import ShapeFix_Solid

    if BRepCheck_Analyzer(solid).IsValid():
        return solid
    try:
        fixer = ShapeFix_Solid(solid)
        fixer.Perform()
        fixed = fixer.Solid()
    except _OCC_ERRORS as exc:
        raise BoundaryBuildError(
            GUIDES_NOT_HONORED.format(name=name)
            + ' (the sewn solid could not be fixed)'
        ) from exc
    if fixed is None or getattr(fixed, 'IsNull', lambda: True)():
        raise BoundaryBuildError(
            GUIDES_NOT_HONORED.format(name=name)
            + ' (the sewn solid could not be fixed)'
        )
    if not BRepCheck_Analyzer(fixed).IsValid():
        raise BoundaryBuildError(
            GUIDES_NOT_HONORED.format(name=name)
            + ' (the sewn solid is not valid)'
        )
    return fixed


def _honor_dir2_multi_guides(wires, guides, *, name, guide_names=None):
    """Closed B-rep solid through ``wires`` with >= 2 dir-2 interpolation guides.

    Raises :class:`BoundaryBuildError` with a pinned sentence. Never
    returns an unguided ThruSections shape and never swallows a
    construction failure.
    """
    names = list(guide_names or [])
    while len(names) < len(guides):
        names.append(str(len(names)))

    try:
        return _build_dir2_multi_guide_solid(
            wires, guides, name=name, guide_names=names,
        )
    except BoundaryBuildError:
        raise
    except _OCC_ERRORS as exc:
        raise BoundaryBuildError(
            GUIDES_NOT_HONORED.format(name=name)
        ) from exc


def _split_c0_face(face):
    """Split a bay face at its remaining C0 knots before sewing.

    Section-vertex splitting leaves the C0 knots of a converted
    circle (rational degree 2, multiplicity 2) inside one face, and
    default ``VolumeProperties`` then reads two meridian rails on a
    10 mm cylinder as 3145.78 mm3 instead of 3141.59.
    """
    from OCC.Core.GeomAbs import GeomAbs_C1
    from OCC.Core.ShapeUpgrade import ShapeUpgrade_ShapeDivideContinuity
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    divider = ShapeUpgrade_ShapeDivideContinuity(face)
    divider.SetBoundaryCriterion(GeomAbs_C1)
    divider.SetPCurveCriterion(GeomAbs_C1)
    divider.SetSurfaceCriterion(GeomAbs_C1)
    try:
        if not divider.Perform():
            return [face]
    except _OCC_ERRORS:
        return [face]
    pieces = []
    walk = TopExp_Explorer(divider.Result(), TopAbs_FACE)
    while walk.More():
        pieces.append(walk.Current())
        walk.Next()
    return pieces or [face]


def _build_dir2_multi_guide_solid(wires, guides, *, name, guide_names):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCC.Core.BRepLib import breplib
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    if len(wires) < 2 or len(guides) < 2:
        raise BoundaryBuildError(GUIDES_NOT_HONORED.format(name=name))

    sew_tol = _model_tolerance_mm(*wires, *guides)
    meet_gap = max(_MEET_GAP_MM, sew_tol)

    sec_curves = [_wire_to_exact_bspline(w, sew_tol) for w in wires]
    guide_curves = [_wire_to_exact_bspline(w, sew_tol) for w in guides]
    sec_curves = [sec_curves[0]] + [
        _as_bspline(_orient_closed(sec_curves[0], c)) for c in sec_curves[1:]
    ]

    grid_pts = []
    for section_wire, section_curve in zip(wires, sec_curves):
        row = []
        for guide_curve, guide_name in zip(guide_curves, guide_names):
            point, gap, parallel = _curve_edge_meet(
                section_wire, guide_curve, max_gap=meet_gap)
            if point is None:
                from OCC.Core.GeomAPI import GeomAPI_ExtremaCurveCurve
                try:
                    extrema = GeomAPI_ExtremaCurveCurve(
                        section_curve, guide_curve)
                except _OCC_ERRORS as exc:
                    raise BoundaryBuildError(GUIDES_MISS.format(
                        name=name, guide=guide_name)) from exc
                n_ext = _extrema_nb(extrema)
                if _extrema_is_parallel(extrema):
                    raise BoundaryBuildError(
                        GUIDES_NOT_HONORED.format(name=name)
                        + f" (guide '{guide_name}' is parallel to a "
                        f"direction-1 profile)"
                    )
                if n_ext <= 0:
                    raise BoundaryBuildError(GUIDES_MISS.format(
                        name=name, guide=guide_name))
                # Never NearestPoints: NbExtrema()==0 and IsParallel()
                # are refused above.
                gap = float('inf')
                point = None
                hits = list(_iter_extrema_points(extrema))
                if hits:
                    point, _p_guide, gap = min(hits, key=lambda item: item[2])
                if point is None or gap > meet_gap:
                    if parallel:
                        raise BoundaryBuildError(
                            GUIDES_NOT_HONORED.format(name=name)
                            + f" (guide '{guide_name}' is parallel to a "
                            f"direction-1 profile)"
                        )
                    raise BoundaryBuildError(GUIDES_MISS.format(
                        name=name, guide=guide_name))
            row.append(point)
        grid_pts.append(row)

    def _u_on_sec0(index: int) -> float:
        u, _d = _project_u(sec_curves[0], grid_pts[0][index])
        return u

    order = sorted(range(len(guide_curves)), key=_u_on_sec0)
    guide_curves = [guide_curves[k] for k in order]
    guide_names = [guide_names[k] for k in order]
    grid_pts = [[row[k] for k in order] for row in grid_pts]

    for i, row in enumerate(grid_pts[1:], start=1):
        us = [_project_u(sec_curves[i], pnt)[0] for pnt in row]
        if _cyclic_order_reversed(us):
            raise BoundaryBuildError(GUIDES_CROSS.format(name=name))

    for j, curve in enumerate(guide_curves):
        guide_curves[j] = _orient_open_to_span(
            curve, grid_pts[0][j], grid_pts[-1][j])

    if _guides_cross_in_span(guide_curves, grid_pts, max_gap=meet_gap):
        raise BoundaryBuildError(GUIDES_CROSS.format(name=name))

    for j, (guide_curve, guide_name) in enumerate(
            zip(guide_curves, guide_names)):
        p_a = guide_curve.Value(guide_curve.FirstParameter())
        p_b = guide_curve.Value(guide_curve.LastParameter())
        if (p_a.Distance(grid_pts[0][j]) > _SPAN_OVERHANG_MM
                or p_b.Distance(grid_pts[-1][j]) > _SPAN_OVERHANG_MM):
            raise BoundaryBuildError(GUIDES_OFF_SPAN.format(
                name=name, guide=guide_name))
        us = []
        for row in grid_pts:
            u, d = _project_u(guide_curve, row[j])
            if d > max(meet_gap, _SPAN_OVERHANG_MM):
                raise BoundaryBuildError(GUIDES_OFF_SPAN.format(
                    name=name, guide=guide_name))
            us.append(u)
        du = _param_delta_for_length(guide_curve, _SPAN_OVERHANG_MM)
        for a, b in zip(us, us[1:]):
            if b + du < a:
                raise BoundaryBuildError(GUIDES_OFF_SPAN.format(
                    name=name, guide=guide_name))

    n_g = len(guide_curves)
    n_s = len(sec_curves)
    for row in grid_pts:
        for j in range(n_g):
            jn = (j + 1) % n_g
            if row[j].Distance(row[jn]) <= meet_gap:
                raise BoundaryBuildError(
                    GUIDES_NOT_HONORED.format(name=name)
                    + ' (guides meet on a direction-1 profile)'
                )

    faces = []
    for i in range(n_s - 1):
        for j in range(n_g):
            jn = (j + 1) % n_g
            p00, p01 = grid_pts[i][j], grid_pts[i][jn]
            p10, p11 = grid_pts[i + 1][j], grid_pts[i + 1][jn]
            bot = _section_bay_pieces(
                wires[i], p00, p01, meet_gap=meet_gap)
            top = _section_bay_pieces(
                wires[i + 1], p10, p11, meet_gap=meet_gap)
            bot_len, bot_tot = _piece_lengths(bot)
            top_len, top_tot = _piece_lengths(top)
            if bot_tot <= 1e-30 or top_tot <= 1e-30:
                raise BoundaryBuildError(
                    GUIDES_NOT_HONORED.format(name=name)
                    + ' (a section bay has no length)'
                )
            eps = max(meet_gap / max(bot_tot, top_tot), 1e-9)
            splits = _unique_fractions(
                _c0_fractions(bot_len, bot_tot)
                + _c0_fractions(top_len, top_tot),
                eps=eps,
            )
            for a, b in zip(splits, splits[1:]):
                c_u0 = _trim_pieces_fraction(bot, bot_len, bot_tot, a, b)
                c_u1 = _trim_pieces_fraction(top, top_len, top_tot, a, b)
                if abs(a) <= eps:
                    c_v0 = _trim_between_points(
                        guide_curves[j], p00, p10, sew_tol)
                else:
                    c_v0 = _line_bspline(
                        _point_at_fraction(bot, bot_len, bot_tot, a),
                        _point_at_fraction(top, top_len, top_tot, a),
                    )
                if abs(b - 1.0) <= eps:
                    c_v1 = _trim_between_points(
                        guide_curves[jn], p01, p11, sew_tol)
                else:
                    c_v1 = _line_bspline(
                        _point_at_fraction(bot, bot_len, bot_tot, b),
                        _point_at_fraction(top, top_len, top_tot, b),
                    )
                surf = _try_geomfill(c_u0, c_v1, c_u1, c_v0)
                if surf is None:
                    raise BoundaryBuildError(
                        GUIDES_NOT_HONORED.format(name=name)
                        + f' (GeomFill bay ({i}, {j}) failed)'
                    )
                face = _make_face_from_surface(surf, sew_tol)
                if face is None:
                    raise BoundaryBuildError(
                        GUIDES_NOT_HONORED.format(name=name)
                        + f' (face for bay ({i}, {j}) failed)'
                    )
                faces.append(face)

    start_face = _make_face_from_wire(wires[0])
    end_face = _make_face_from_wire(wires[-1])
    if start_face is None or end_face is None:
        raise BoundaryBuildError(
            GUIDES_NOT_HONORED.format(name=name)
            + ' (end cap face failed)'
        )
    faces.append(start_face)
    faces.append(end_face)

    sewer = BRepBuilderAPI_Sewing(float(sew_tol))
    for face in faces:
        for piece in _split_c0_face(face):
            sewer.Add(piece)
    sewer.Perform()
    sewed = sewer.SewedShape()
    if sewed is None or sewed.IsNull():
        raise BoundaryBuildError(
            GUIDES_NOT_HONORED.format(name=name) + ' (sew produced nothing)'
        )
    exp = TopExp_Explorer(sewed, TopAbs_SHELL)
    if not exp.More():
        raise BoundaryBuildError(
            GUIDES_NOT_HONORED.format(name=name) + ' (sew produced no shell)'
        )
    shell = topods.Shell(exp.Current())
    solid_maker = BRepBuilderAPI_MakeSolid(shell)
    if not solid_maker.IsDone():
        raise BoundaryBuildError(
            GUIDES_NOT_HONORED.format(name=name) + ' (MakeSolid failed)'
        )
    solid = solid_maker.Solid()
    try:
        breplib.OrientClosedSolid(solid)
    except _OCC_ERRORS as exc:
        raise BoundaryBuildError(
            GUIDES_NOT_HONORED.format(name=name)
            + ' (the sewn solid could not be oriented)'
        ) from exc
    solid = _fix_solid_if_invalid(solid, name=name)
    if _solid_self_intersects(solid):
        raise BoundaryBuildError(
            GUIDES_NOT_HONORED.format(name=name)
            + ' (the boundary solid self-intersects)'
        )
    return solid


def _orient_closed(c0, c1):
    """Keep ``c1`` winding with ``c0``.

    Closed curves have coincident start/end, so start-to-end
    comparison (class-A ``_orient_pair``) is a coin flip. Sample
    corresponding parameters and pick the orientation with the
    smaller chord sum.
    """
    def _score(curve) -> float:
        ua0, ub0 = float(c0.FirstParameter()), float(c0.LastParameter())
        ua1, ub1 = float(curve.FirstParameter()), float(curve.LastParameter())
        total = 0.0
        for k in range(8):
            t = k / 7.0
            p0 = c0.Value(ua0 + (ub0 - ua0) * t)
            p1 = curve.Value(ua1 + (ub1 - ua1) * t)
            total += p0.Distance(p1)
        return total

    reversed_c1 = _reversed_bspline(c1)
    if _score(reversed_c1) < _score(c1):
        return reversed_c1
    return c1


def _honor_dir2_guides(evaluator, node, wires, guides, guide_names, dir1):
    """A solid that follows ``guides``, or ``None`` when none can be built.

    Two or more guides are a Gordon Stretch network (G0 between bays).
    A one-guide result is kept only when every sampled point of the
    guide lies on the skin. Never returns an unguided ThruSections
    shape.
    """
    if len(guides) >= 2:
        name = getattr(node, 'name', 'boundary')
        shape = _honor_dir2_multi_guides(
            wires, guides, name=name, guide_names=guide_names)
        if not _guides_on_skin(evaluator, shape, guides):
            raise BoundaryBuildError(GUIDES_NOT_HONORED.format(name=name))
        if not _wires_on_skin(
                evaluator, shape, wires, n=_PROFILE_ON_SKIN_SAMPLES):
            raise BoundaryBuildError(
                GUIDES_NOT_HONORED.format(name=name)
                + ' (a direction-1 profile does not lie on the skin)'
            )
        return shape
    if len(guides) != 1:
        return None
    try:
        shape = _honor_dir2_pipe_shell(wires, guides)
        if _guides_on_skin(evaluator, shape, guides):
            return shape
    except Exception:
        shape = None
    try:
        shape = _honor_dir2_loft_helpers(
            evaluator, node, wires, guides, guide_names, dir1)
        if _guides_on_skin(evaluator, shape, guides):
            return shape
    except Exception:
        return None
    return None


def build_boundary_solid(evaluator, node, params):
    """OCC solid for ``kind='boundary'``, in millimetres, or raise.

    ``evaluator`` is the STEP ``FeatureEvaluator``: it already holds
    the sketch map and the wire builders a loft uses. The OCC calls
    live here so the kernel owns the boundary boss. Direction-2
    guides are honoured or this raises :data:`GUIDES_NOT_HONORED`.
    """
    require_occ()

    name = getattr(node, 'name', 'boundary')
    dir1 = list(params.get('dir1') or [])
    if len(dir1) < 2:
        raise BoundaryBuildError(TOO_FEW_DIR1)
    wires = []
    for sketch_name in dir1:
        sk, plane_obj = evaluator._sketches_by_name.get(
            sketch_name, (None, None))
        if sk is None:
            raise BoundaryBuildError(
                f"'{name}': direction-1 curve {sketch_name!r} is not a "
                f"sketch in this part."
            )
        wires.append(evaluator._loft_wire(sk, plane_obj, node))

    dir2 = list(params.get('dir2') or [])
    guides = []
    guide_names = []
    for sketch_name in dir2:
        sk, plane_obj = evaluator._sketches_by_name.get(
            sketch_name, (None, None))
        if sk is None:
            raise BoundaryBuildError(
                f"'{name}': direction-2 curve {sketch_name!r} is not a "
                f"sketch in this part."
            )
        guides.append(evaluator._open_wire(
            sk, plane_obj, node, role='boundary guide'))
        guide_names.append(sketch_name)

    try:
        if not guides:
            shape = _thru_sections_solid(wires)
            return _require_valid_solid(node, shape)
        if len(guides) >= 2:
            # Gordon network: guides are interpolation constraints.
            # Never silently ignore a rail, and never fall through
            # to unguided ThruSections.
            shape = _honor_dir2_guides(
                evaluator, node, wires, guides, guide_names, dir1)
            if shape is None:
                raise BoundaryBuildError(GUIDES_NOT_HONORED.format(name=name))
            return _require_valid_solid(node, shape)
        try:
            shape = _thru_sections_solid(wires, guides=guides)
            if not _guides_on_skin(evaluator, shape, guides):
                shape = None
        except Exception:
            shape = None
        if shape is None:
            shape = _honor_dir2_guides(
                evaluator, node, wires, guides, guide_names, dir1)
        if shape is None:
            raise BoundaryBuildError(GUIDES_NOT_HONORED.format(name=name))
        return _require_valid_solid(node, shape)
    except BoundaryBuildError:
        raise
    except Exception as exc:
        raise BoundaryBuildError(
            f"'{name}': boundary through {len(wires)} direction-1 "
            f"curves failed ({type(exc).__name__}: {exc})."
        ) from exc
