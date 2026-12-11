"""Extracted helper module `_occ_r3_3` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.drawing.binding import occ_attrs as _oa


def _peel_trimmed_curve(curve, *, _depth: int = 0):
    """``Geom_TrimmedCurve.BasisCurve`` until not a trim."""
    if curve is None or _depth > 6:
        return curve
    trimmed = _oa._downcast_named(curve, 'Geom_TrimmedCurve', 'TrimmedCurve')
    if trimmed is None:
        return curve
    getter = getattr(trimmed, 'BasisCurve', None)
    if not callable(getter):
        return curve
    try:
        inner = getter()
    except Exception:
        return curve
    if not _oa._handle_alive(inner):
        return curve
    return _oa._peel_trimmed_curve(inner, _depth=_depth + 1)


def _revolution_curve_as_analytic(curve, ax_loc, ax_dir, bbox=None):
    """Sphere / torus / cylinder / cone / revolved_ellipse /
    revolved_hyperbola / revolved_parabola / revolved_bezier /
    revolved_bspline from a revolution basis curve, or ``None``.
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
    from OCC.Core.GeomAdaptor import GeomAdaptor_Curve

    curve = _oa._peel_trimmed_curve(curve)
    if not _oa._handle_alive(curve):
        return None
    try:
        cadapt = GeomAdaptor_Curve(curve)
        kind = cadapt.GetType()
    except Exception:
        return None
    if kind == GeomAbs_Line:
        try:
            lin = cadapt.Line()
            loc = lin.Location()
            direction = lin.Direction()
        except Exception:
            return None
        found = _oa.line_revolution_analytic_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            ax_loc, ax_dir, bbox)
        if found is not None:
            return found
        return _oa.line_revolution_hyperboloid_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            ax_loc, ax_dir, bbox)
    if kind == GeomAbs_Circle:
        try:
            circ = cadapt.Circle()
            loc = circ.Location()
            circle_axis = circ.Axis().Direction()
            radius = circ.Radius()
        except Exception:
            return None
        found = _oa.circle_revolution_analytic_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (circle_axis.X(), circle_axis.Y(), circle_axis.Z()),
            ax_loc, ax_dir, radius, bbox)
        if found is not None:
            return found
        return _oa.other_circle_revolution_leftover_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (circle_axis.X(), circle_axis.Y(), circle_axis.Z()),
            ax_loc, ax_dir, radius, bbox)
    if kind == GeomAbs_Ellipse:
        try:
            elips = cadapt.Ellipse()
            loc = elips.Location()
            major = elips.XAxis().Direction()
            minor = elips.YAxis().Direction()
        except Exception:
            return None
        found = _oa.ellipse_revolution_ellipsoid_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (major.X(), major.Y(), major.Z()),
            (minor.X(), minor.Y(), minor.Z()),
            ax_loc, ax_dir,
            elips.MajorRadius(),
            elips.MinorRadius(),
            bbox,
        )
        if found is not None:
            return found
        return {
            'kind':       'revolved_ellipse',
            'center':     (loc.X(), loc.Y(), loc.Z()),
            'axis':       ax_dir,
            'axis_point': ax_loc,
            'major_dir':  (major.X(), major.Y(), major.Z()),
            'major':      elips.MajorRadius(),
            'minor':      elips.MinorRadius(),
            'bbox':       bbox,
        }
    if kind == GeomAbs_Hyperbola:
        try:
            hypr = cadapt.Hyperbola()
            loc = hypr.Location()
            major = hypr.XAxis().Direction()
        except Exception:
            return None
        return {
            'kind':       'revolved_hyperbola',
            'center':     (loc.X(), loc.Y(), loc.Z()),
            'axis':       ax_dir,
            'axis_point': ax_loc,
            'major_dir':  (major.X(), major.Y(), major.Z()),
            'major':      hypr.MajorRadius(),
            'minor':      hypr.MinorRadius(),
            'bbox':       bbox,
        }
    if kind == GeomAbs_Parabola:
        try:
            parab = cadapt.Parabola()
            loc = parab.Location()
            major = parab.XAxis().Direction()
        except Exception:
            return None
        parab_axis = _oa._parab_symmetry_dir(parab)
        if parab_axis is not None:
            found = _oa.parabola_revolution_paraboloid_attrs(
                (loc.X(), loc.Y(), loc.Z()),
                parab_axis,
                ax_loc, ax_dir, parab.Focal(), bbox)
            if found is not None:
                return found
        return {
            'kind':       'revolved_parabola',
            'center':     (loc.X(), loc.Y(), loc.Z()),
            'axis':       ax_dir,
            'axis_point': ax_loc,
            'major_dir':  (major.X(), major.Y(), major.Z()),
            'focal':      parab.Focal(),
            'bbox':       bbox,
        }
    if kind in (GeomAbs_BezierCurve, GeomAbs_BSplineCurve):
        found = _oa._revolved_bezier_from_curve(curve, ax_loc, ax_dir, bbox)
        if found is not None:
            return found
        return _oa._revolved_bspline_from_curve(curve, ax_loc, ax_dir, bbox)
    return None


def _extrusion_curve_as_analytic(curve, direction, bbox=None):
    """Plane / cylinder / extruded_ellipse / extruded_hyperbola /
    extruded_parabola / extruded_bezier / extruded_bspline
    from an extrusion basis curve, or ``None``.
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
    from OCC.Core.GeomAdaptor import GeomAdaptor_Curve

    curve = _oa._peel_trimmed_curve(curve)
    if not _oa._handle_alive(curve):
        return None
    try:
        cadapt = GeomAdaptor_Curve(curve)
        kind = cadapt.GetType()
    except Exception:
        return None
    if kind == GeomAbs_Line:
        try:
            lin = cadapt.Line()
            loc = lin.Location()
            line_dir = lin.Direction()
        except Exception:
            return None
        return _oa.line_extrusion_plane_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (line_dir.X(), line_dir.Y(), line_dir.Z()),
            direction,
            bbox)
    if kind == GeomAbs_Circle:
        try:
            circ = cadapt.Circle()
            loc = circ.Location()
            axis = circ.Axis().Direction()
            radius = circ.Radius()
        except Exception:
            return None
        found = _oa.circle_extrusion_cylinder_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (axis.X(), axis.Y(), axis.Z()),
            direction,
            radius,
            bbox)
        if found is not None:
            return found
        return _oa.other_circle_extrusion_leftover_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (axis.X(), axis.Y(), axis.Z()),
            direction,
            radius,
            bbox)
    if kind == GeomAbs_Ellipse:
        try:
            elips = cadapt.Ellipse()
            loc = elips.Location()
            major = elips.XAxis().Direction()
            pull = _oa._dir3(direction)
        except Exception:
            return None
        if pull is None:
            return None
        return {
            'kind':      'extruded_ellipse',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      pull,
            'major_dir': (major.X(), major.Y(), major.Z()),
            'major':     elips.MajorRadius(),
            'minor':     elips.MinorRadius(),
            'bbox':      bbox,
        }
    if kind == GeomAbs_Hyperbola:
        try:
            hypr = cadapt.Hyperbola()
            loc = hypr.Location()
            major = hypr.XAxis().Direction()
            pull = _oa._dir3(direction)
        except Exception:
            return None
        if pull is None:
            return None
        return {
            'kind':      'extruded_hyperbola',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      pull,
            'major_dir': (major.X(), major.Y(), major.Z()),
            'major':     hypr.MajorRadius(),
            'minor':     hypr.MinorRadius(),
            'bbox':      bbox,
        }
    if kind == GeomAbs_Parabola:
        try:
            parab = cadapt.Parabola()
            loc = parab.Location()
            major = parab.XAxis().Direction()
            pull = _oa._dir3(direction)
        except Exception:
            return None
        if pull is None:
            return None
        return {
            'kind':      'extruded_parabola',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      pull,
            'major_dir': (major.X(), major.Y(), major.Z()),
            'focal':     parab.Focal(),
            'bbox':      bbox,
        }
    if kind in (GeomAbs_BezierCurve, GeomAbs_BSplineCurve):
        found = _oa._extruded_bezier_from_curve(curve, direction, bbox)
        if found is not None:
            return found
        return _oa._extruded_bspline_from_curve(curve, direction, bbox)
    return None


def _extruded_bezier_from_adaptor(surf, basis, bbox=None):
    """``extruded_bezier`` dict from an extrusion adaptor + bezier basis."""
    try:
        direction = surf.Direction()
    except Exception:
        return None
    return _oa._extruded_bezier_from_curve(basis, direction, bbox)
