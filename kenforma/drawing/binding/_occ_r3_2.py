"""Extracted helper module `_occ_r3_2` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.drawing.binding import occ_attrs as _oa


def _extruded_line_as_plane(surf, basis, bbox):
    """``plane`` dict from a SurfaceOfExtrusion of a line.

    Missing Line / Direction wraps return ``None`` so the
    caller can fall through to ``other``.
    """
    try:
        lin = basis.Line()
        loc = lin.Location()
        line_dir = lin.Direction()
        direction = surf.Direction()
        return _oa.line_extrusion_plane_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (line_dir.X(), line_dir.Y(), line_dir.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            bbox,
        )
    except Exception:
        return None


def _adaptor_extrusion_as_analytic(surf, bbox):
    """Plane / cylinder / extruded_ellipse / extruded_hyperbola /
    extruded_parabola / extruded_bezier / extruded_bspline
    from an extrusion adaptor.

    Dispatches on the basis curve. Missing wraps or a profile
    this slice does not name return ``None``. A leftover
    bezier that STEP stored as a single-span BSpline is
    still that leftover — do not invent grown poles. A
    multi-span BSpline is the Wave 159 leftover.
    """
    from OCC.Core.GeomAbs import (
        GeomAbs_BezierCurve,
        GeomAbs_BSplineCurve,
        GeomAbs_Circle,
        GeomAbs_Ellipse,
        GeomAbs_Hyperbola,
        GeomAbs_Line,
        GeomAbs_Parabola,
    )

    try:
        basis = surf.BasisCurve()
    except Exception:
        return None
    if basis is None:
        return None
    try:
        kind = basis.GetType()
    except Exception:
        return None
    if kind == GeomAbs_Line:
        return _oa._extruded_line_as_plane(surf, basis, bbox)
    if kind == GeomAbs_Circle:
        found = _oa._extruded_circle_as_cylinder(surf, basis, bbox)
        if found is not None:
            return found
        try:
            circ = basis.Circle()
            loc = circ.Location()
            axis = circ.Axis().Direction()
            direction = surf.Direction()
        except Exception:
            return None
        return _oa.other_circle_extrusion_leftover_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (axis.X(), axis.Y(), axis.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            circ.Radius(),
            bbox)
    if kind == GeomAbs_Ellipse:
        try:
            elips = basis.Ellipse()
            loc = elips.Location()
            major = elips.XAxis().Direction()
            direction = surf.Direction()
        except Exception:
            return None
        return {
            'kind':      'extruded_ellipse',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      (direction.X(), direction.Y(), direction.Z()),
            'major_dir': (major.X(), major.Y(), major.Z()),
            'major':     elips.MajorRadius(),
            'minor':     elips.MinorRadius(),
            'bbox':      bbox,
        }
    if kind == GeomAbs_Hyperbola:
        try:
            hypr = basis.Hyperbola()
            loc = hypr.Location()
            major = hypr.XAxis().Direction()
            direction = surf.Direction()
        except Exception:
            return None
        return {
            'kind':      'extruded_hyperbola',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      (direction.X(), direction.Y(), direction.Z()),
            'major_dir': (major.X(), major.Y(), major.Z()),
            'major':     hypr.MajorRadius(),
            'minor':     hypr.MinorRadius(),
            'bbox':      bbox,
        }
    if kind == GeomAbs_Parabola:
        try:
            parab = basis.Parabola()
            loc = parab.Location()
            major = parab.XAxis().Direction()
            direction = surf.Direction()
        except Exception:
            return None
        return {
            'kind':      'extruded_parabola',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      (direction.X(), direction.Y(), direction.Z()),
            'major_dir': (major.X(), major.Y(), major.Z()),
                    'focal':     parab.Focal(),
                    'bbox':      bbox,
                }
    if kind in (GeomAbs_BezierCurve, GeomAbs_BSplineCurve):
        found = _oa._extruded_bezier_from_adaptor(surf, basis, bbox)
        if found is not None:
            return found
        return _oa._extruded_bspline_from_adaptor(surf, basis, bbox)
    return None


def _trimmed_extrusion_as_analytic(occ_face, surf, bbox):
    """Analytic attrs for a trimmed SurfaceOfExtrusion leftover.

    ``MakeFace(extrusion, umin, umax, vmin, vmax)`` stores a
    ``RectangularTrimmedSurface`` around the leftover. The
    adaptor then reports ``OtherSurface``, not
    ``SurfaceOfExtrusion``, until the trim is peeled. A line
    basis is a plane; a circle along its axis is a cylinder;
    an ellipse stays ``extruded_ellipse``; a hyperbola
    stays ``extruded_hyperbola``;     a parabola stays
    ``extruded_parabola``; a bezier stays
    ``extruded_bezier``; a multi-span bspline
    stays ``extruded_bspline``. Missing wraps or a
    non-extrusion leftover return ``None``.
    """
    from OCC.Core.GeomAbs import GeomAbs_SurfaceOfExtrusion
    from OCC.Core.GeomAdaptor import GeomAdaptor_Surface

    candidates = []
    stored = _oa._face_geom_surface(occ_face)
    if stored is not None:
        candidates.append(stored)
    adaptor_geom = _oa._adaptor_stored_surface(surf)
    if adaptor_geom is not None:
        candidates.append(adaptor_geom)
    for geom in candidates:
        extracted = _oa._geom_extrusion_handle_as_analytic(geom, bbox)
        if extracted is not None:
            return _oa._apply_plane_face_orientation(occ_face, extracted)
        peeled = _oa._peel_trimmed_surface(geom)
        try:
            adapt = GeomAdaptor_Surface(peeled)
            if adapt.GetType() != GeomAbs_SurfaceOfExtrusion:
                continue
        except Exception:
            continue
        extracted = _oa._adaptor_extrusion_as_analytic(adapt, bbox)
        if extracted is not None:
            return _oa._apply_plane_face_orientation(occ_face, extracted)
    return None


def _adaptor_revolution_as_analytic(surf, bbox):
    """Sphere / torus / cylinder / cone / revolved_ellipse /
    revolved_hyperbola / revolved_parabola / revolved_bezier /
    revolved_bspline from a revolution adaptor.

    Dispatches on the basis curve. Missing wraps or a profile
    this slice does not name return ``None``. A leftover
    bezier that STEP stored as a single-span BSpline is
    still this leftover — do not invent grown poles. A
    multi-span BSpline is the Wave 160 leftover.
    """
    from OCC.Core.GeomAbs import (
        GeomAbs_BezierCurve,
        GeomAbs_BSplineCurve,
        GeomAbs_Circle,
        GeomAbs_Ellipse,
        GeomAbs_Hyperbola,
        GeomAbs_Line,
        GeomAbs_Parabola,
    )

    try:
        basis = surf.BasisCurve()
    except Exception:
        return None
    if basis is None:
        return None
    try:
        kind = basis.GetType()
    except Exception:
        return None
    if kind == GeomAbs_Ellipse:
        return _oa._revolved_ellipse_attrs(surf, basis, bbox)
    if kind == GeomAbs_Hyperbola:
        return _oa._revolved_hyperbola_attrs(surf, basis, bbox)
    if kind == GeomAbs_Parabola:
        return _oa._revolved_parabola_attrs(surf, basis, bbox)
    if kind in (GeomAbs_BezierCurve, GeomAbs_BSplineCurve):
        found = _oa._revolved_bezier_from_adaptor(surf, basis, bbox)
        if found is not None:
            return found
        return _oa._revolved_bspline_from_adaptor(surf, basis, bbox)
    if kind == GeomAbs_Circle:
        return _oa._revolved_circle_as_analytic(surf, basis, bbox)
    if kind == GeomAbs_Line:
        return _oa._revolved_line_as_analytic(surf, basis, bbox)
    return None


def _trimmed_revolution_as_analytic(occ_face, surf, bbox):
    """Analytic attrs for a trimmed SurfaceOfRevolution leftover.

    ``MakeFace(revolution, umin, umax, vmin, vmax)`` stores a
    ``RectangularTrimmedSurface`` around the leftover. Wave 140:
    peel that trim and classify the *basis* surface — the face
    adaptor may report ``OtherSurface`` or ``SurfaceOfRevolution``
    with an empty ``Axe`` / ``BasisCurve``. Read
    ``Geom_SurfaceOfRevolution.Axis`` / ``BasisCurve`` off the
    handle. A circle basis is a sphere or torus; a line basis
    is a cylinder or cone; an ellipse stays
    ``revolved_ellipse``; a hyperbola stays
    ``revolved_hyperbola``; a parabola stays
    ``revolved_parabola``; a bezier stays
    ``revolved_bezier``; a multi-span bspline stays
    ``revolved_bspline``. Missing wraps or a non-revolution
    leftover return ``None``. Not a redo of the extruded-line
    peel (#902). An Offset of that leftover is
    :func:`_offset_revolution_handle_as_analytic` (Wave 145).
    """
    from OCC.Core.GeomAbs import GeomAbs_SurfaceOfRevolution
    from OCC.Core.GeomAdaptor import GeomAdaptor_Surface

    candidates = []
    stored = _oa._face_geom_surface(occ_face)
    if stored is not None:
        candidates.append(stored)
    adaptor_geom = _oa._adaptor_stored_surface(surf)
    if adaptor_geom is not None:
        inner = _oa._geom_from_maybe_adaptor(adaptor_geom)
        candidates.append(inner if inner is not None else adaptor_geom)
    for geom in candidates:
        extracted = _oa._geom_revolution_handle_as_analytic(geom, bbox)
        if extracted is not None:
            return _oa._apply_plane_face_orientation(occ_face, extracted)
        # Wave 145: stored leftover may be Offset of this
        # revolution (adaptor still says Revolution).
        extracted = _oa._offset_revolution_handle_as_analytic(geom, bbox)
        if extracted is not None:
            return _oa._apply_plane_face_orientation(occ_face, extracted)
        peeled = _oa._peel_trimmed_surface(geom)
        try:
            adapt = GeomAdaptor_Surface(peeled)
            if adapt.GetType() != GeomAbs_SurfaceOfRevolution:
                continue
        except Exception:
            continue
        extracted = _oa._adaptor_revolution_as_analytic(adapt, bbox)
        if extracted is not None:
            return _oa._apply_plane_face_orientation(occ_face, extracted)
    return None


def _downcast_extrusion_surface(geom):
    """``Geom_SurfaceOfLinearExtrusion`` handle, or ``None``."""
    handle = _oa._downcast_named(
        geom, 'Geom_SurfaceOfLinearExtrusion', 'SurfaceOfLinearExtrusion')
    if handle is not None:
        return handle
    handle = _oa._downcast_named(
        geom, 'Geom_SurfaceOfLinearExtrusion', 'LinearExtrusion')
    if handle is not None:
        return handle
    name = _oa._geom_dynamic_name(geom)
    if name and 'Extrusion' not in name:
        return None
    if name and 'Revolution' in name:
        return None
    # Direction + BasisCurve, no Offset (that is the leftover
    # OffsetSurface) and no Axis / Axe (that is a revolution).
    if (callable(getattr(geom, 'BasisCurve', None))
            and callable(getattr(geom, 'Direction', None))
            and not callable(getattr(geom, 'Offset', None))
            and not callable(getattr(geom, 'Axis', None))
            and not callable(getattr(geom, 'Axe', None))):
        return geom
    return None


def _geom_direction(obj):
    """``(dx, dy, dz)`` from ``Direction()``, or ``None``."""
    getter = getattr(obj, 'Direction', None)
    if not callable(getter):
        return None
    try:
        direction = getter()
    except Exception:
        return None
    if direction is None:
        return None
    try:
        return (
            float(direction.X()),
            float(direction.Y()),
            float(direction.Z()),
        )
    except Exception:
        return None


def _downcast_revolution_surface(geom):
    """``Geom_SurfaceOfRevolution`` handle, or ``None``."""
    handle = _oa._downcast_named(
        geom, 'Geom_SurfaceOfRevolution', 'SurfaceOfRevolution')
    if handle is not None:
        return handle
    name = _oa._geom_dynamic_name(geom)
    if name and 'Revolution' not in name:
        return None
    if (callable(getattr(geom, 'BasisCurve', None))
            and (callable(getattr(geom, 'Axis', None))
                 or callable(getattr(geom, 'Axe', None)))
            and not callable(getattr(geom, 'Offset', None))):
        return geom
    return None


def _geom_ax1(obj):
    """``((x, y, z), (dx, dy, dz))`` from ``Axis`` / ``Axe``, or ``None``."""
    for name in ('Axis', 'Axe'):
        getter = getattr(obj, name, None)
        if not callable(getter):
            continue
        try:
            axe = getter()
        except Exception:
            continue
        if axe is None:
            continue
        try:
            loc = axe.Location()
            direction = axe.Direction()
            return (
                (float(loc.X()), float(loc.Y()), float(loc.Z())),
                (float(direction.X()), float(direction.Y()),
                 float(direction.Z())),
            )
        except Exception:
            continue
    return None
