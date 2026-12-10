"""OCC builder for ``kind='thread'``.

A circular edge locates the cylinder. An ISO 68-1 V-profile is
swept along a helix and then cut or fused. Failures raise
:class:`FeatureBuildError` so evaluate cannot skip the feature.

Units next to the tolerances: ``_OVERLAP_MM`` is millimetres of
radial boolean overlap; ``_CLASSIFY_TOL_MM`` is millimetres;
``_VOLUME_EPS_MM3`` is cubic millimetres. Authoring stores SI
metres. Diameter match uses ``DIAMETER_TOL_SI`` (metres).
"""

from __future__ import annotations

import math

from kenforma.export._step.errors import FeatureBuildError
from kenforma.part.thread import (
    BUILD_FAILED,
    DIAMETER_MISMATCH,
    DIAMETER_TOL_SI,
    NO_BODY,
    NO_CHANGE,
    NOT_CIRCULAR,
    SPAN_EXCEEDED,
    SPAN_TOL_SI,
    at_major_diameter,
    expected_host_diameters,
    iso_68_1,
    iso_68_1_minor_si,
    refuse_tap_on_external_extrude,
)

_OVERLAP_MM = 0.05          # millimetres of radial boolean overlap
_CLASSIFY_TOL_MM = 1e-6     # millimetres
_VOLUME_EPS_MM3 = 1e-3      # cubic millimetres
_MM = 1000.0


def apply_thread(evaluator, node, params, current_solid):
    """Cut or fuse the helical thread tool into ``current_solid``."""
    name = getattr(node, 'name', 'thread')
    method = str(params.get('method') or 'cut')
    if current_solid is None:
        raise FeatureBuildError(NO_BODY.format(name=name), feature=name)
    try:
        tool = build_thread_tool(evaluator, node, params, current_solid)
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise FeatureBuildError(
            BUILD_FAILED.format(
                name=name, method=method, reason=f'{type(exc).__name__}: {exc}'),
            feature=name,
        ) from exc
    if evaluator._cut_tool_is_missing(tool):
        raise FeatureBuildError(
            BUILD_FAILED.format(
                name=name, method=method, reason='empty helical solid'),
            feature=name,
        )
    evaluator._cache_seed_shape(
        name, tool, additive=(method == 'extrude'), node=node)
    before = evaluator._solid_volume_mm3(current_solid)
    try:
        if method == 'extrude':
            result = evaluator._fuse(current_solid, tool)
        else:
            result = evaluator._cut(current_solid, tool)
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise FeatureBuildError(
            BUILD_FAILED.format(
                name=name, method=method, reason=f'{type(exc).__name__}: {exc}'),
            feature=name,
        ) from exc
    after = evaluator._solid_volume_mm3(result)
    if abs(after - before) < _VOLUME_EPS_MM3:
        raise FeatureBuildError(
            NO_CHANGE.format(name=name, method=method, volume=after),
            feature=name,
        )
    return result


def build_thread_tool(evaluator, node, params, current_solid):
    """Helical ISO 68-1 solid in millimetres, or raise."""
    name = getattr(node, 'name', 'thread')
    method = str(params.get('method') or 'cut')
    frame, occ_edge, cyl_face = _circular_edge(
        evaluator, node, params, current_solid)
    # Re-frame from the OCC edge so a reversed edge is actually
    # consumed. Direction still comes from the cylinder face.
    from kenforma.geometry.edge import edge_frame_from_occ
    reframed = edge_frame_from_occ(occ_edge)
    if reframed is not None:
        frame = reframed
    center_mm = _scale3(frame.point, _MM)
    axis = _axis_into_cylinder(cyl_face, center_mm)
    if axis is None:
        raise FeatureBuildError(
            NOT_CIRCULAR.format(
                name=name, edge=params.get('edge'), kind='no cylinder'),
            feature=name,
        )
    span_mm = _cylinder_span_mm(cyl_face, center_mm, axis)
    pitch_si = float(params['thread_pitch_si'])
    length_si = float(params['length_si'])
    offset_si = float(params.get('offset_si') or 0.0)
    if offset_si + length_si > span_mm / _MM + SPAN_TOL_SI:
        raise FeatureBuildError(
            SPAN_EXCEEDED.format(
                need=(offset_si + length_si) * 1000.0,
                span=span_mm),
            feature=name,
        )
    major_si = float(params['thread_major_si'])
    profile = str(params.get('thread_profile') or 'V60')
    hand = str(params.get('thread_hand') or 'right')
    internal = _cylinder_is_internal(
        current_solid, center_mm, axis,
        _radial(axis), float(frame.radius) * _MM,
        (offset_si + 0.5 * length_si) * _MM,
        pitch_si * _MM, cyl_face)
    _refuse_diameter_mismatch(
        name, params, frame, method, internal, major_si, pitch_si, profile)
    on_major = at_major_diameter(method, internal)
    helix_radius_si = (
        major_si / 2.0 if on_major
        else iso_68_1_minor_si(major_si, pitch_si, profile) / 2.0)
    radius_mm = helix_radius_si * _MM
    pitch_mm = pitch_si * _MM
    length_mm = length_si * _MM
    offset_mm = offset_si * _MM
    # Full-length helix (turns = L/P). The profile occupies
    # [-flare, surface_w+flare] along +axis, so the sweep is
    # clipped to [offset, offset+length]. The far-plane cut is
    # the explicit end-trim term. The ~0.03 mm flare before
    # offset sits inside the body for extrude and outside for
    # cut; the clip removes it from the tool.
    helix_len = length_mm
    turns = helix_len / pitch_mm
    radial = _radial(axis)
    outward = internal if method == 'cut' else (not internal)
    start = _add(
        _add(center_mm, _scale3(axis, offset_mm)),
        _scale3(radial, radius_mm),
    )
    spine = _helix_wire(
        center_mm, axis, radial, radius_mm, pitch_mm, turns, hand, offset_mm)
    section = _iso_profile_wire(
        start, radial, axis, pitch_mm, profile, outward, on_major)
    tool = _sweep_thread(spine, section, axis, name, method)
    return _clip_to_span(
        tool, center_mm, axis, offset_mm, offset_mm + length_mm,
        name, method)


def _refuse_diameter_mismatch(name, params, frame, method, internal,
                              major_si, pitch_si, profile):
    tap_si = params.get('thread_tap_si')
    if tap_si is None:
        tap_si = params.get('thread_minor_si')
    edge_dia = 2.0 * float(frame.radius)
    try:
        refuse_tap_on_external_extrude(
            method=method, internal=internal, edge_dia_si=edge_dia,
            tap_si=tap_si, major_si=major_si, pitch_si=pitch_si,
            profile=profile)
    except ValueError as exc:
        raise FeatureBuildError(str(exc), feature=name) from exc
    allowed, _on_major = expected_host_diameters(
        major_si, pitch_si, tap_si, method, internal, profile)
    if any(abs(edge_dia - dia) <= DIAMETER_TOL_SI for dia in allowed):
        return
    raise FeatureBuildError(
        DIAMETER_MISMATCH.format(
            name=name,
            spec=params.get('spec') or params.get('thread_spec'),
            spec_mm=major_si * 1000.0,
            edge=params.get('edge'),
            edge_mm=edge_dia * 1000.0,
        ),
        feature=name,
    )


def _circular_edge(evaluator, node, params, current_solid):
    from kenforma.geometry.edge import edge_frame_from_occ
    from kenforma.geometry.rounding_select import parse_edge_identifier

    selector = params.get('edge')
    parsed = parse_edge_identifier(selector) if selector else None
    if parsed is None:
        raise FeatureBuildError(
            NOT_CIRCULAR.format(
                name=getattr(node, 'name', 'thread'),
                edge=selector, kind='missing'),
            feature=getattr(node, 'name', 'thread'),
        )
    face_id, _index = parsed
    named = evaluator._rounding_target_face(node, 'thread', face_id)
    occ_faces = evaluator._matched_faces_on(
        current_solid, named, node, 'thread')
    edges = evaluator._edges_for_named_selectors(
        node, 'thread', occ_faces, [selector])
    if not edges:
        raise FeatureBuildError(
            NOT_CIRCULAR.format(
                name=getattr(node, 'name', 'thread'),
                edge=selector, kind='missing'),
            feature=getattr(node, 'name', 'thread'),
        )
    frame = edge_frame_from_occ(edges[0])
    if frame is None or not frame.is_circle:
        kind = getattr(frame, 'kind', None) or 'not circular'
        raise FeatureBuildError(
            NOT_CIRCULAR.format(
                name=getattr(node, 'name', 'thread'),
                edge=selector, kind=kind),
            feature=getattr(node, 'name', 'thread'),
        )
    cyl = _adjacent_cylinder_face(current_solid, edges[0], occ_faces)
    return frame, edges[0], cyl


def _adjacent_cylinder_face(solid, occ_edge, named_faces):
    """Cylindrical face that shares ``occ_edge``, or None."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    from kenforma.export._step.fillet_chamfer import _two_adjacent_faces

    def _is_cyl(face):
        try:
            return BRepAdaptor_Surface(face).GetType() == GeomAbs_Cylinder
        except Exception:
            return False

    for face in named_faces or ():
        if _is_cyl(face):
            return face
    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(solid, TopAbs_EDGE, TopAbs_FACE, ancestors)
    found = None
    for index in range(1, ancestors.Size() + 1):
        key = topods.Edge(ancestors.FindKey(index))
        if key.IsSame(occ_edge):
            found = ancestors.FindFromIndex(index)
            break
    pair = _two_adjacent_faces(found) if found is not None else None
    if pair is None:
        return None
    for face in pair:
        if _is_cyl(face):
            return face
    return None


def _axis_into_cylinder(occ_face, edge_center_mm):
    """Unit axis from the edge into the adjacent cylinder face."""
    if occ_face is None:
        return None
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder
    except ImportError:
        return None
    try:
        adapt = BRepAdaptor_Surface(occ_face)
        if adapt.GetType() != GeomAbs_Cylinder:
            return None
        cyl = adapt.Cylinder()
        direction = cyl.Axis().Direction()
        axis = _unit((direction.X(), direction.Y(), direction.Z()))
        if axis is None:
            return None
        loc = cyl.Location()
        origin = (loc.X(), loc.Y(), loc.Z())
        delta = (
            edge_center_mm[0] - origin[0],
            edge_center_mm[1] - origin[1],
            edge_center_mm[2] - origin[2],
        )
        v_edge = delta[0] * axis[0] + delta[1] * axis[1] + delta[2] * axis[2]
        v_mid = 0.5 * (adapt.FirstVParameter() + adapt.LastVParameter())
        if v_mid < v_edge:
            return (-axis[0], -axis[1], -axis[2])
        return axis
    except Exception:
        return None


def _cylinder_span_mm(occ_face, edge_center_mm, axis):
    if occ_face is None:
        return 0.0
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        adapt = BRepAdaptor_Surface(occ_face)
        return abs(float(adapt.LastVParameter()) - float(adapt.FirstVParameter()))
    except Exception:
        return 0.0


def _helix_wire(center_mm, axis, radial, radius_mm, pitch_mm, turns,
                hand, v0_mm):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepLib import breplib
    from OCC.Core.GCE2d import GCE2d_MakeSegment
    from OCC.Core.Geom import Geom_CylindricalSurface
    from OCC.Core.GeomAbs import GeomAbs_C2
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Pnt2d

    from kenforma.geometry.sweep_path import (
        BUILD_CURVE3D_MAX_DEGREE,
        BUILD_CURVE3D_TOLERANCE,
    )

    origin = gp_Pnt(float(center_mm[0]), float(center_mm[1]), float(center_mm[2]))
    zdir = gp_Dir(float(axis[0]), float(axis[1]), float(axis[2]))
    xdir = gp_Dir(float(radial[0]), float(radial[1]), float(radial[2]))
    surface = Geom_CylindricalSurface(gp_Ax3(origin, zdir, xdir), float(radius_mm))
    sign = 1.0 if hand == 'right' else -1.0
    theta = sign * 2.0 * math.pi * float(turns)
    v_end = float(v0_mm) + float(pitch_mm) * float(turns)
    segment = GCE2d_MakeSegment(
        gp_Pnt2d(0.0, float(v0_mm)), gp_Pnt2d(theta, v_end)).Value()
    edge = BRepBuilderAPI_MakeEdge(segment, surface).Edge()
    breplib.BuildCurve3d(
        edge, BUILD_CURVE3D_TOLERANCE, GeomAbs_C2, BUILD_CURVE3D_MAX_DEGREE)
    return BRepBuilderAPI_MakeWire(edge).Wire()


def _iso_profile_wire(start, radial, axis, pitch_mm, profile, outward,
                      on_major):
    """Exact ISO 68-1 trapezoid with a 60° overlap flare.

    The flanks stay at the basic-profile angle. The wide side is
    shifted ``_OVERLAP_MM`` into the body and widened by
    ``2·overlap·tan(α)`` so the ISO crest/root widths still fall at
    the cylinder and at depth 5H/8. Axial flare past each end of
    the ISO wide flat is ``overlap·tan(α)`` (~0.03 mm for M6).
    That lead-in sits inside the body for extrude and outside
    for cut; ``_clip_to_span`` then keeps the tool inside
    ``[offset, offset+length]``.
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon

    dims = iso_68_1(float(pitch_mm) * 1e-3, profile)
    depth_mm = dims['depth'] * _MM
    if on_major:
        wide = dims['major_surface_width'] * _MM
        narrow = dims['root_flat'] * _MM
    else:
        wide = dims['minor_surface_width'] * _MM
        narrow = dims['crest_flat'] * _MM
    half = 27.5 if profile == 'V55' else 30.0
    flare = _OVERLAP_MM * math.tan(math.radians(half))
    sign = 1.0 if outward else -1.0
    r_wide = _add(start, _scale3(radial, -sign * _OVERLAP_MM))
    r_narrow = _add(start, _scale3(radial, sign * depth_mm))
    mid = 0.5 * wide
    p0 = _add(r_wide, _scale3(axis, -flare))
    p1 = _add(r_wide, _scale3(axis, wide + flare))
    p2 = _add(r_narrow, _scale3(axis, mid + 0.5 * narrow))
    p3 = _add(r_narrow, _scale3(axis, mid - 0.5 * narrow))
    poly = BRepBuilderAPI_MakePolygon()
    for point in (p0, p1, p2, p3):
        poly.Add(_gp_pnt(point))
    poly.Close()
    if not poly.IsDone():
        raise RuntimeError('thread profile did not make a wire')
    return poly.Wire()


def _clip_to_span(solid, center_mm, axis, z0_mm, z1_mm, name, method):
    """Keep the tool inside ``[z0, z1]`` along ``axis`` (millimetres).

    ``axis`` is normalised first, as in :func:`_clip_extent_mm`, so the
    span is measured in millimetres along the axis whatever its length.
    """
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    axis = _unit(axis) or (0.0, 0.0, 1.0)
    radial = _radial(axis)
    ydir = _unit((
        axis[1] * radial[2] - axis[2] * radial[1],
        axis[2] * radial[0] - axis[0] * radial[2],
        axis[0] * radial[1] - axis[1] * radial[0],
    )) or (0.0, 1.0, 0.0)
    extent = _clip_extent_mm(solid, center_mm, axis)
    height = float(z1_mm) - float(z0_mm)
    if height <= 0.0:
        raise FeatureBuildError(
            BUILD_FAILED.format(
                name=name, method=method, reason='empty thread span'),
            feature=name,
        )
    origin = _add(center_mm, _scale3(axis, float(z0_mm)))
    corner = _add(
        _add(origin, _scale3(radial, -extent)),
        _scale3(ydir, -extent),
    )
    ax2 = gp_Ax2(
        gp_Pnt(float(corner[0]), float(corner[1]), float(corner[2])),
        gp_Dir(float(axis[0]), float(axis[1]), float(axis[2])),
        gp_Dir(float(radial[0]), float(radial[1]), float(radial[2])),
    )
    box = BRepPrimAPI_MakeBox(ax2, 2.0 * extent, 2.0 * extent, height).Shape()
    common = BRepAlgoAPI_Common(solid, box)
    common.Build()
    if not common.IsDone():
        raise FeatureBuildError(
            BUILD_FAILED.format(
                name=name, method=method, reason='span clip failed'),
            feature=name,
        )
    return common.Shape()


def _clip_extent_mm(solid, center_mm, axis) -> float:
    """Half-width (mm) of the span-clip box: 200 mm, or more for a bigger tool.

    A fixed 200 mm cut the outside off any thread tool reaching past
    200 mm from the axis (#3674). Radial reach is the half-width of the
    tool's optimal bounding box taken in the clip frame (origin
    ``center_mm``, X radial, Y across, Z along ``axis``), so length
    along the axis never counts and an oblique axis does not inflate
    it. A tool under 200 mm keeps the old 200 mm box and clips exactly
    as it did; a wider tool gets that reach plus 1 mm.
    """
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Trsf
    from OCC.Core.TopLoc import TopLoc_Location

    ax, ay, az = _unit(axis) or (0.0, 0.0, 1.0)
    radial = _radial((ax, ay, az))
    cx, cy, cz = (float(v) for v in center_mm)
    # World -> clip frame; the frame's Y is axis x radial, as in
    # _clip_to_span, so the box below is the clip box's own frame.
    trsf = gp_Trsf()
    trsf.SetTransformation(gp_Ax3(
        gp_Pnt(cx, cy, cz),
        gp_Dir(float(ax), float(ay), float(az)),
        gp_Dir(float(radial[0]), float(radial[1]), float(radial[2])),
    ))
    box = Bnd_Box()
    brepbndlib.AddOptimal(
        solid.Moved(TopLoc_Location(trsf)), box, False, False)
    if box.IsVoid():
        return 200.0
    x0, y0, _z0, x1, y1, _z1 = box.Get()
    reach = max(abs(float(x0)), abs(float(x1)),
                abs(float(y0)), abs(float(y1)))
    return 200.0 if reach < 200.0 else float(reach) + 1.0


def _sweep_thread(spine, profile, axis, name, method):
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
    from OCC.Core.gp import gp_Dir

    maker = BRepOffsetAPI_MakePipeShell(spine)
    # Binormal = cylinder axis keeps the V in an axial section.
    # Correction off: WithCorrection can radially invert the
    # trapezoid for some helix radii and host locations (M8/M10
    # internal extrude on an offset bore). The authored profile
    # already lies in the (radial, axis) plane.
    maker.SetMode(gp_Dir(float(axis[0]), float(axis[1]), float(axis[2])))
    maker.Add(profile, False, False)
    maker.Build()
    if not maker.IsDone():
        raise FeatureBuildError(
            BUILD_FAILED.format(
                name=name, method=method, reason='MakePipeShell was not done'),
            feature=name,
        )
    if not maker.MakeSolid():
        raise FeatureBuildError(
            BUILD_FAILED.format(
                name=name, method=method, reason='helical sweep is not a solid'),
            feature=name,
        )
    return maker.Shape()


def _cylinder_is_internal(solid, center_mm, axis, radial, radius_mm,
                          along_mm, pitch_mm, occ_face=None):
    """True when material lies outside the cylindrical face.

    An arbitrary perpendicular to ``axis`` can miss the solid on a
    partial cylinder (a through-cut whose wall is a sector, such as
    the official ``plane_from_face('Pad.top')`` tap-drill at a plate
    corner). Stations through the face UV put the radial through
    the wall that actually exists.
    """
    probe = max(min(0.25 * max(float(pitch_mm), 0.2),
                    0.35 * float(radius_mm)), 1e-3)
    for mid, rad, host_r in _classify_stations(
            occ_face, center_mm, axis, radial, radius_mm, along_mm):
        answer = _material_is_outside(solid, mid, rad, host_r, probe)
        if answer is not None:
            return answer
    return False


def _material_is_outside(solid, mid, radial, radius_mm, probe):
    outside = _add(mid, _scale3(radial, radius_mm + probe))
    inside = _add(mid, _scale3(radial, max(radius_mm - probe, radius_mm * 0.5)))
    out_in = _point_in_solid(solid, outside)
    in_in = _point_in_solid(solid, inside)
    if out_in == in_in:
        return None
    return bool(out_in)


def _classify_stations(occ_face, center_mm, axis, radial, radius_mm, along_mm):
    stations = list(_face_stations(occ_face))
    stations.append((
        _add(center_mm, _scale3(axis, along_mm)),
        radial,
        radius_mm,
    ))
    return stations


def _face_stations(occ_face):
    """Axis points and unit radials through interior UV on ``occ_face``."""
    if occ_face is None:
        return
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder

        adapt = BRepAdaptor_Surface(occ_face, True)
        if adapt.GetType() != GeomAbs_Cylinder:
            return
        cyl = adapt.Cylinder()
        direction = cyl.Axis().Direction()
        ax = _unit((direction.X(), direction.Y(), direction.Z()))
        if ax is None:
            return
        loc = cyl.Location()
        origin = (loc.X(), loc.Y(), loc.Z())
        radius = float(cyl.Radius())
        u1 = float(adapt.FirstUParameter())
        u2 = float(adapt.LastUParameter())
        v1 = float(adapt.FirstVParameter())
        v2 = float(adapt.LastVParameter())
        on_face = _uv_on_face(occ_face)
        missed = False
        for u_frac, v_frac in _BASE_FRACTIONS + _EXTRA_FRACTIONS:
            if (u_frac, v_frac) == _EXTRA_FRACTIONS[0] and not missed:
                break  # every base station is on the wall: same as before
            u = u1 + u_frac * (u2 - u1)
            v = v1 + v_frac * (v2 - v1)
            if not on_face(u, v):
                missed = True
                continue
            pnt = adapt.Value(u, v)
            surface = (pnt.X(), pnt.Y(), pnt.Z())
            delta = _add(surface, _scale3(origin, -1.0))
            axial = (
                delta[0] * ax[0] + delta[1] * ax[1] + delta[2] * ax[2])
            rad = _unit((
                delta[0] - axial * ax[0],
                delta[1] - axial * ax[1],
                delta[2] - axial * ax[2],
            ))
            if rad is None:
                continue
            yield _add(origin, _scale3(ax, axial)), rad, radius
    except Exception:
        return


# The original mid-height stations. A face they all land on yields exactly
# these three, as before.
_BASE_FRACTIONS = ((0.5, 0.5), (0.25, 0.5), (0.75, 0.5))

# Tried only when a base station is off the trimmed face (a cross-drilled
# port through the tap-drill wall, a notch), so some station still sees
# the wall that exists.
_EXTRA_FRACTIONS = tuple(
    (u / 16.0, v) for v in (0.5, 0.25, 0.75) for u in range(1, 16)
    if (u / 16.0, v) not in _BASE_FRACTIONS)


def _uv_on_face(occ_face):
    """``(u, v) -> bool``: the point lies on the *trimmed* face.

    The adaptor's UV box is the untrimmed bounds; a hole in the face
    (a cross-drilled port) is inside the box but has no wall behind it.
    """
    try:
        from OCC.Core.BRepTopAdaptor import BRepTopAdaptor_FClass2d
        from OCC.Core.TopAbs import TopAbs_IN
        from OCC.Core.gp import gp_Pnt2d
        clf = BRepTopAdaptor_FClass2d(occ_face, _CLASSIFY_TOL_MM)
    except Exception:
        return lambda u, v: True
    return lambda u, v: clf.Perform(gp_Pnt2d(u, v)) == TopAbs_IN


def _point_in_solid(solid, point):
    try:
        from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
        from OCC.Core.TopAbs import TopAbs_IN
    except ImportError:
        return False
    try:
        clf = BRepClass3d_SolidClassifier(solid)
        clf.Perform(_gp_pnt(point), _CLASSIFY_TOL_MM)
        return clf.State() == TopAbs_IN
    except Exception:
        return False


def _radial(axis):
    ax, ay, az = axis
    if abs(az) < 0.9:
        hx, hy, hz = 0.0, 0.0, 1.0
    else:
        hx, hy, hz = 1.0, 0.0, 0.0
    cross = (hy * az - hz * ay, hz * ax - hx * az, hx * ay - hy * ax)
    return _unit(cross) or (1.0, 0.0, 0.0)


def _unit(vec):
    if vec is None:
        return None
    values = [float(v) for v in vec]
    length = math.sqrt(sum(v * v for v in values))
    if length <= 1e-15:
        return None
    return tuple(v / length for v in values)


def _scale3(vec, scale):
    return (vec[0] * scale, vec[1] * scale, vec[2] * scale)


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _gp_pnt(point):
    from OCC.Core.gp import gp_Pnt
    return gp_Pnt(float(point[0]), float(point[1]), float(point[2]))
