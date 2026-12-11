"""Extracted OCC surface attribute helpers (_occ_canal_surface)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _circles_as_canal(circles, bbox=None):
    """Canal identity from circular sections, or ``None``.

    Wave 163: circular sections whose centres lie on one
    major circle, whose axes follow the spine tangent, and
    whose radii vary linearly with angle. Equal radii are
    the torus leftover — refuse. Collinear centres with a
    linear radius are the cone leftover — refuse. Pure so
    the sandbox can pin the gate without OCC.
    """
    if circles is None or len(circles) < 3:
        return None
    try:
        radii = [float(c['radius']) for c in circles]
        centers = [tuple(float(v) for v in c['center']) for c in circles]
        axes = [_oa._dir3(c['axis']) for c in circles]
    except (KeyError, TypeError, ValueError):
        return None
    if any(ax is None or len(ctr) != 3 for ax, ctr in zip(axes, centers)):
        return None
    if min(radii) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    # Equal radii → torus leftover (#931 / #922).
    if max(radii) - min(radii) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    major = _oa._fit_circle_3d(centers)
    if major is None:
        return None
    major_center = major['center']
    major_axis = _oa._dir3(major['axis'])
    major_r = float(major['radius'])
    if major_axis is None or major_r <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    r0 = _oa._dir3(tuple(centers[0][i] - major_center[i] for i in range(3)))
    if r0 is None:
        return None
    angles = []
    for center, axis in zip(centers, axes):
        radial = _oa._dir3(tuple(center[i] - major_center[i] for i in range(3)))
        if radial is None:
            return None
        tangent = _oa._dir3(_oa._cross3(major_axis, radial))
        if tangent is None:
            return None
        if abs(abs(sum(tangent[i] * axis[i] for i in range(3))) - 1.0) > _oa._CANAL_AXIS_DOT:
            return None
        cr = _oa._cross3(r0, radial)
        sin_a = sum(cr[i] * major_axis[i] for i in range(3))
        cos_a = sum(r0[i] * radial[i] for i in range(3))
        angles.append(math.atan2(sin_a, cos_a))
    sweep = angles[-1] - angles[0]
    if abs(sweep) < 1e-12:
        return None
    r_start, r_end = radii[0], radii[-1]
    for ang, rad in zip(angles, radii):
        t = (ang - angles[0]) / sweep
        expected = r_start + (r_end - r_start) * t
        if abs(rad - expected) > max(1e-6, _oa._CANAL_RADIUS_REL * max(r_start, r_end)):
            return None
    start = centers[0]
    end = centers[-1]
    return _oa._canal_attrs(
        major_center, major_axis, major_r, r_start, r_end,
        start, end, sweep, bbox)


def _canal_attrs(center, axis, major_radius, minor_start, minor_end,
                 start, end, sweep_angle, bbox=None):
    """Identity dict for a canal leftover, or ``None``.

    Wave 163: a tapered-arc pipe. Do **not** invent grown
    minor radii. Equal radii are the torus leftover.
    A collapsed branch (``min(minor) ≤ 0``) stays
    ``other``. ``center`` / ``axis`` / ``major_radius``
    locate the spine. ``start`` / ``end`` are the section
    centres. Pure so the sandbox can pin the gate.
    """
    ax = _oa._dir3(axis)
    if ax is None or center is None or start is None or end is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        p0 = tuple(float(c) for c in start)
        p1 = tuple(float(c) for c in end)
        major = float(major_radius)
        r0 = float(minor_start)
        r1 = float(minor_end)
        sweep = float(sweep_angle)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or len(p0) != 3 or len(p1) != 3:
        return None
    if major <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if min(r0, r1) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if abs(r0 - r1) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if abs(sweep) < 1e-12:
        return None
    if any(not math.isfinite(v) for v in (
            loc + ax + p0 + p1 + (major, r0, r1, sweep))):
        return None
    out = {
        'kind':         'canal',
        'center':       loc,
        'axis':         ax,
        'major_radius': major,
        'minor_start':  r0,
        'minor_end':    r1,
        'start':        p0,
        'end':          p1,
        'sweep_angle':  sweep,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def _poles_as_canal(poles):
    """Canal identity from a pole grid, or ``None``.

    Try each family of pole rows / columns as circular
    sections. A dish leftover refuses. #999 honesty: a
    canal BSpline is not a general patch.
    """
    parsed = _oa._parse_bezier_surface_poles(poles)
    if parsed is None:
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
        found = _oa._circles_as_canal(circles)
        if found is not None:
            return found
    return None


def offset_canal_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a canal leftover.

    Wave 163: the offset of a canal is not another canal
    with grown minor radii. Do **not** invent grown
    ``minor_start`` / ``minor_end``. Identity is the
    basis canal + leftover offset. A collapsed branch
    (``min(minor) + offset ≤ 0``) stays ``other``. Equal
    radii are the torus leftover. A non-canal basis
    returns ``None`` so the five analytics stay on
    :func:`offset_analytic_attrs` and Wave 151–162
    leftovers stay on their paths. Opposite slab planes
    never take this path. Pure so the sandbox can pin
    the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'canal':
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
    built = _oa._canal_attrs(
        basis.get('center'), basis.get('axis'),
        basis.get('major_radius'), basis.get('minor_start'),
        basis.get('minor_end'), basis.get('start'),
        basis.get('end'), basis.get('sweep_angle'), bbox)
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


def _canal_from_geom_surface(geom):
    """Canal identity by sampling isocurves, or ``None``.

    Wave 163: MakePipeShell leaves a BSpline. Sample each
    parameter family; circular sections whose centres lie
    on a major circle with linearly varying radii are this
    leftover. Peel RectangularTrimmed first. A dish
    leftover refuses. An equal-radius family is the torus
    leftover. A line-revolution leftover (cylinder /
    cone / hyperboloid) refuses — Offset-iso sampling
    of a skew-line revolution is not a canal. A
    parabola-revolution leftover (paraboloid /
    revolved_parabola) refuses — Offset-iso sampling
    of an on-axis parabola is not a canal. An
    ellipse-revolution leftover (ellipsoid /
    revolved_ellipse) refuses — Offset-iso sampling
    of an on-axis ellipse is not a canal.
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
        found = _oa._circles_as_canal(circles)
        if found is not None:
            return found
    return None
