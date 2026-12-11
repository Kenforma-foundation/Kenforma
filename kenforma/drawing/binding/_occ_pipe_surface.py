"""Extracted OCC surface attribute helpers (_occ_pipe_surface)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _pipe_attrs(start, end, start_axis, end_axis, minor_start, minor_end,
                length, stations, bbox=None):
    """Identity dict for a pipe leftover, or ``None``.

    Wave 164: circular sections along a non-circular
    spine. Do **not** invent grown minor radii. A
    circular spine is the canal / torus leftover. A
    linear spine is the cylinder / cone leftover. A
    collapsed branch (``min(minor) ≤ 0``) stays
    ``other``. Equal radii are allowed — that is a
    constant-section pipe, not a torus. ``stations``
    are the section centres. Pure so the sandbox can
    pin the gate.
    """
    ax0 = _oa._dir3(start_axis)
    ax1 = _oa._dir3(end_axis)
    if ax0 is None or ax1 is None or start is None or end is None:
        return None
    if stations is None:
        return None
    try:
        p0 = tuple(float(c) for c in start)
        p1 = tuple(float(c) for c in end)
        r0 = float(minor_start)
        r1 = float(minor_end)
        span = float(length)
        stops = tuple(tuple(float(c) for c in s) for s in stations)
    except (TypeError, ValueError):
        return None
    if len(p0) != 3 or len(p1) != 3:
        return None
    if len(stops) < 3 or any(len(s) != 3 for s in stops):
        return None
    if min(r0, r1) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if span <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':        'pipe',
        'start':       p0,
        'end':         p1,
        'start_axis':  ax0,
        'end_axis':    ax1,
        'minor_start': r0,
        'minor_end':   r1,
        'length':      span,
        'stations':    stops,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def _poles_as_pipe(poles):
    """Pipe identity from a pole grid, or ``None``.

    Try each family of pole rows / columns as circular
    sections. A dish leftover refuses. A canal leftover
    refuses (#999 honesty: a canal BSpline is Wave 163).
    #999 honesty: a pipe BSpline is not a general patch.
    """
    parsed = _oa._parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if _oa._poles_as_canal(parsed) is not None:
        return None
    families = (parsed, tuple(zip(*parsed)))
    for family in families:
        circles = []
        ok = True
        for row in family:
            circ = _oa._fit_circle_3d(row)
            if circ is None:
                ok = False
                break
            circles.append(circ)
        if not ok:
            continue
        found = _oa._circles_as_pipe(circles)
        if found is not None:
            return found
    return None


def offset_pipe_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a pipe leftover.

    Wave 164: the offset of a pipe is not another pipe
    with grown minor radii. Do **not** invent grown
    ``minor_start`` / ``minor_end``. Identity is the
    basis pipe + leftover offset. A collapsed branch
    (``min(minor) + offset ≤ 0``) stays ``other``. A
    circular spine is the canal leftover. A linear
    spine is the cylinder / cone leftover. A non-pipe
    basis returns ``None`` so the five analytics stay
    on :func:`offset_analytic_attrs` and Wave 151–163
    leftovers stay on their paths. Opposite slab planes
    never take this path. Pure so the sandbox can pin
    the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'pipe':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    # Offset-0 is the authored leftover, not a rebuild.
    # Wave 158 laptop ``b0a1ff41`` lost Housing.plane_0
    # when that swap replaced authored meridians.
    if abs(delta) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    built = _oa._pipe_attrs(
        basis.get('start'), basis.get('end'),
        basis.get('start_axis'), basis.get('end_axis'),
        basis.get('minor_start'), basis.get('minor_end'),
        basis.get('length'), basis.get('stations'), bbox)
    if built is None:
        return None
    try:
        r0 = float(built['minor_start'])
        r1 = float(built['minor_end'])
    except (TypeError, ValueError, KeyError):
        return None
    if min(r0, r1) + delta <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out


def _pipe_from_geom_surface(geom):
    """Pipe identity by sampling isocurves, or ``None``.

    Wave 164: MakePipeShell leaves a BSpline. Sample each
    parameter family; circular sections whose centres do
    not lie on a circle or a line, with linearly varying
    radii, are this leftover. Peel RectangularTrimmed
    first. A dish leftover refuses. A canal leftover
    refuses. An equal-radius family on an arc is the
    torus leftover. A line-revolution leftover
    (cylinder / cone / hyperboloid) refuses. A
    parabola-revolution leftover (paraboloid /
    revolved_parabola) refuses. An ellipse-
    revolution leftover (ellipsoid /
    revolved_ellipse) refuses.
    """
    if geom is None:
        return None
    if _oa._line_revolution_leftover_kind(geom) is not None:
        return None
    if _oa._parabola_revolution_leftover_kind(geom) is not None:
        return None
    if _oa._ellipse_revolution_leftover_kind(geom) is not None:
        return None
    if _oa._other_leftover_kind(geom) is not None:
        return None
    if _oa._boolean_leftover_kind(geom) is not None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    from OCC.Core.GeomAdaptor import GeomAdaptor_Surface

    try:
        adapt = GeomAdaptor_Surface(peeled)
        u1, u2 = float(adapt.FirstUParameter()), float(adapt.LastUParameter())
        v1, v2 = float(adapt.FirstVParameter()), float(adapt.LastVParameter())
    except Exception:
        return None
    if not math.isfinite(u1 + u2 + v1 + v2):
        return None
    if abs(u2 - u1) <= 1e-12 or abs(v2 - v1) <= 1e-12:
        return None

    def _sample_iso(fixed_is_u, t):
        pts = []
        for k in range(8):
            s = k / 7.0
            try:
                if fixed_is_u:
                    pnt = adapt.Value(t, v1 + s * (v2 - v1))
                else:
                    pnt = adapt.Value(u1 + s * (u2 - u1), t)
            except Exception:
                return None
            pts.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        return _oa._fit_circle_3d(pts)

    for fixed_is_u, lo, hi in ((True, u1, u2), (False, v1, v2)):
        circles = []
        ok = True
        for k in range(5):
            t = lo + (k / 4.0) * (hi - lo)
            circ = _sample_iso(fixed_is_u, t)
            if circ is None:
                ok = False
                break
            circles.append(circ)
        if not ok:
            continue
        found = _oa._circles_as_pipe(circles)
        if found is not None:
            return found
    return None


def _pipe_handle_as_analytic(geom, bbox=None):
    """Attrs from a pipe leftover, or ``None``.

    Wave 164: unwrap ``RectangularTrimmedSurface`` and
    classify a circular-section pipe whose spine is not
    a circle and not a line. A canal leftover stays on
    the Wave 163 path. A torus leftover stays on the
    #931 / #922 path. A dish BSplineSurface stays
    on the Wave 162 path. A ruled extrusion stays on
    the #999 / #1011 path. Not a redo of
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028) or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    # Wave 167: a line-revolution leftover is not a pipe.
    if _oa._line_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 168: a parabola-revolution leftover is not a pipe.
    if _oa._parabola_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 169: an ellipse-revolution leftover is not a pipe.
    if _oa._ellipse_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 170: a hyperbolic-paraboloid leftover is not a pipe.
    if _oa._hyperbolic_paraboloid_leftover_kind(geom) is not None:
        return None
    # Wave 171: an elliptic-paraboloid leftover is not a pipe.
    if _oa._elliptic_paraboloid_leftover_kind(geom) is not None:
        return None
    # Wave 172: an elliptic-cone leftover is not a pipe.
    if _oa._elliptic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 173: an elliptic-cylinder leftover is not a pipe.
    if _oa._elliptic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 174: a hyperbolic-cylinder leftover is not a pipe.
    if _oa._hyperbolic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 175: a parabolic-cylinder leftover is not a pipe.
    if _oa._parabolic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 176: a hyperbolic-cone leftover is not a pipe.
    if _oa._hyperbolic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 177: a parabolic-cone leftover is not a pipe.
    if _oa._parabolic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 178: an other leftover Offset is not a pipe.
    if _oa._other_leftover_kind(geom) is not None:
        return None
    if _oa._boolean_leftover_kind(geom) is not None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    # Wave 186: a five-analytic leftover stays first-class.
    # Offset-iso sampling of a cone / cylinder leftover
    # must not steal the pipe path (laptop ``3dd75479``).
    try:
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone,
            GeomAbs_Cylinder,
            GeomAbs_Plane,
            GeomAbs_Sphere,
            GeomAbs_Torus,
        )
        from OCC.Core.GeomAdaptor import GeomAdaptor_Surface
        adapt_kind = GeomAdaptor_Surface(peeled).GetType()
    except Exception:
        adapt_kind = None
    if adapt_kind in (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone,
                      GeomAbs_Sphere, GeomAbs_Torus):
        return None
    identity = _oa._bspline_surface_identity(peeled)
    if identity is not None:
        poles = identity[0]
        found = _oa._poles_as_pipe(poles)
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    bezier = _oa._bezier_surface_identity(peeled)
    if bezier is not None:
        found = _oa._poles_as_pipe(bezier[0])
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    try:
        found = _oa._pipe_from_geom_surface(peeled)
    except Exception:
        found = None
    if found is None:
        return None
    if bbox is not None:
        found = dict(found)
        found['bbox'] = bbox
    return found
