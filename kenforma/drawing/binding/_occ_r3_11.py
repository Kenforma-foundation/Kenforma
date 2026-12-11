"""Extracted helper module `_occ_r3_11` (Wave 6A monolith burn-down)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _cross3(a, b):
    """3-vector cross product."""
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def line_revolution_analytic_attrs(line_point, line_dir, revolute_point,
                                   revolute_dir, bbox=None):
    """Cylinder / cone attrs when a line is revolved about a line.

    A parallel offset generatrix is a cylinder (radius = the
    line-to-axis distance). An intersecting generatrix that is
    not parallel is a cone (apex at the intersection, half-angle
    the angle between the lines). A coincident line is
    degenerate and returns ``None``. A skew line is a
    hyperboloid and returns ``None``. A line through the apex
    perpendicular to the axis is a plane — do not invent one;
    returns ``None`` so the caller can fall through to
    ``other``. Opposite slab planes never take this path.
    Pure so the sandbox can pin the gate without OCC.
    """
    generatrix = _oa._dir3(line_dir)
    axis = _oa._dir3(revolute_dir)
    if (generatrix is None or axis is None or line_point is None
            or revolute_point is None):
        return None
    try:
        origin = tuple(float(c) for c in revolute_point)
        point = tuple(float(c) for c in line_point)
    except (TypeError, ValueError):
        return None
    if len(origin) != 3 or len(point) != 3:
        return None
    align = abs(sum(generatrix[i] * axis[i] for i in range(3)))
    parallel = abs(align - 1.0) <= _oa._LINE_REVOLUTION_AXIS_TOL
    delta = tuple(point[i] - origin[i] for i in range(3))
    if parallel:
        cr = _oa._cross3(delta, axis)
        dist = math.sqrt(sum(c * c for c in cr))
        if dist <= _oa._LINE_REVOLUTION_LENGTH_TOL:
            return None
        return {
            'kind':   'cylinder',
            'point':  origin,
            'axis':   axis,
            'radius': dist,
            'bbox':   bbox,
        }
    cr = _oa._cross3(generatrix, axis)
    cr_len = math.sqrt(sum(c * c for c in cr))
    if cr_len == 0.0:
        return None
    dist = abs(sum(delta[i] * cr[i] for i in range(3))) / cr_len
    if dist > _oa._LINE_REVOLUTION_LENGTH_TOL:
        return None
    # Closest point on the axis is the apex (distance ≈ 0).
    # Line 1 (generatrix) P+s D1, line 2 (axis) Q+t D2; r = P-Q.
    # t = (D2·r - (D1·D2)(D1·r)) / (1 - (D1·D2)²) for unit dirs.
    b = sum(generatrix[i] * axis[i] for i in range(3))
    d = sum(generatrix[i] * delta[i] for i in range(3))
    e = sum(axis[i] * delta[i] for i in range(3))
    denom = 1.0 - b * b
    if abs(denom) <= _oa._LINE_REVOLUTION_AXIS_TOL:
        return None
    t_axis = (e - b * d) / denom
    apex = tuple(origin[i] + t_axis * axis[i] for i in range(3))
    half_angle = math.acos(min(1.0, max(0.0, align)))
    if (half_angle <= _oa._LINE_REVOLUTION_AXIS_TOL
            or abs(half_angle - 0.5 * math.pi) <= _oa._LINE_REVOLUTION_AXIS_TOL):
        return None
    return {
        'kind':       'cone',
        'apex':       apex,
        'axis':       axis,
        'half_angle': half_angle,
        'bbox':       bbox,
    }


def _revolved_line_as_analytic(surf, basis, bbox):
    """``cylinder`` / ``cone`` / ``hyperboloid`` from a line revolution.

    A parallel offset is a cylinder. An intersecting
    generatrix is a cone. A tilted skew line is a
    hyperboloid leftover (Wave 167). Missing Line /
    Axe / Axis wraps return ``None`` so the caller
    can fall through to ``other``.
    """
    try:
        lin = basis.Line()
        loc = lin.Location()
        direction = lin.Direction()
    except Exception:
        return None
    axe = None
    for name in ('Axe', 'Axis'):
        getter = getattr(surf, name, None)
        if not callable(getter):
            continue
        try:
            axe = getter()
        except Exception:
            continue
        if axe is not None:
            break
    if axe is None:
        return None
    try:
        ax_loc = axe.Location()
        ax_dir = axe.Direction()
        found = _oa.line_revolution_analytic_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
            (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
            bbox,
        )
        if found is not None:
            return found
        return _oa.line_revolution_hyperboloid_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
            (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
            bbox,
        )
    except Exception:
        return None


def line_revolution_hyperboloid_attrs(line_point, line_dir, revolute_point,
                                      revolute_dir, bbox=None):
    """Hyperboloid attrs when a tilted skew line is revolved.

    A parallel offset is a cylinder — leave it on
    :func:`line_revolution_analytic_attrs`. An intersecting
    generatrix is a cone. A coincident line is degenerate.
    A perpendicular generatrix (the whole line sits in a
    plane ⟂ the axis) is a plane — do not invent one
    (plane-phantom 0). A tilted skew line is a
    hyperboloid of one sheet. Pure so the sandbox can
    pin the gate without OCC.
    """
    generatrix = _oa._dir3(line_dir)
    axis = _oa._dir3(revolute_dir)
    if (generatrix is None or axis is None or line_point is None
            or revolute_point is None):
        return None
    try:
        origin = tuple(float(c) for c in revolute_point)
        point = tuple(float(c) for c in line_point)
    except (TypeError, ValueError):
        return None
    if len(origin) != 3 or len(point) != 3:
        return None
    align = sum(generatrix[i] * axis[i] for i in range(3))
    if abs(abs(align) - 1.0) <= _oa._LINE_REVOLUTION_AXIS_TOL:
        return None
    if abs(align) <= _oa._LINE_REVOLUTION_AXIS_TOL:
        return None
    delta = tuple(point[i] - origin[i] for i in range(3))
    cr = _oa._cross3(generatrix, axis)
    cr_len = math.sqrt(sum(c * c for c in cr))
    if cr_len == 0.0:
        return None
    dist = abs(sum(delta[i] * cr[i] for i in range(3))) / cr_len
    if dist <= _oa._LINE_REVOLUTION_LENGTH_TOL:
        return None
    b = align
    d = sum(generatrix[i] * delta[i] for i in range(3))
    e = sum(axis[i] * delta[i] for i in range(3))
    denom = 1.0 - b * b
    if abs(denom) <= _oa._LINE_REVOLUTION_AXIS_TOL:
        return None
    t_axis = (e - b * d) / denom
    throat = tuple(origin[i] + t_axis * axis[i] for i in range(3))
    out = {
        'kind':   'hyperboloid',
        'point':  throat,
        'axis':   axis,
        'radius': dist,
        'slant':  abs(align),
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def offset_hyperboloid_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a hyperboloid leftover.

    Wave 167: the offset of a hyperboloid is not another
    hyperboloid with a grown throat. Do **not** invent a
    grown radius. Identity is the basis hyperboloid +
    leftover offset. A collapsed branch
    (``radius + offset ≤ 0``) stays ``other``. A
    cylinder / cone / revolved-hyperbola basis returns
    ``None`` so those paths stay first-class. Opposite
    slab planes never take this path. Pure so the
    sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'hyperboloid':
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
    axis = _oa._dir3(basis.get('axis'))
    if axis is None or basis.get('point') is None:
        return None
    try:
        loc = tuple(float(c) for c in basis['point'])
        radius = float(basis['radius'])
        slant = float(basis['slant'])
    except (TypeError, ValueError, KeyError):
        return None
    if len(loc) != 3 or radius <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if radius + delta <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if (abs(slant) <= _oa._LINE_REVOLUTION_AXIS_TOL
            or abs(abs(slant) - 1.0) <= _oa._LINE_REVOLUTION_AXIS_TOL):
        return None
    out = {
        'kind':   'hyperboloid',
        'point':  loc,
        'axis':   axis,
        'radius': radius,
        'slant':  abs(slant),
        'offset': delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out


def _hyperboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from a hyperboloid leftover, or ``None``.

    Wave 167: unwrap ``RectangularTrimmedSurface`` and
    classify a SurfaceOfRevolution of a tilted skew
    line. A parallel offset stays on the cylinder
    leftover. An intersecting generatrix stays on
    the cone leftover. A revolved-hyperbola curve
    stays on the #978 path. Not a redo of
    OffsetRevolvedHyperbolaLeftover (#978) or
    OffsetExtrudedHyperbolaLeftover (#974).
    """
    if geom is None:
        return None
    found = _oa._geom_revolution_handle_as_analytic(geom, bbox)
    if found is None or found.get('kind') != 'hyperboloid':
        return None
    return found


def _offset_hyperboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a hyperboloid leftover, or ``None``.

    Wave 167: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the revolution
    basis as ``hyperboloid``, then keep the leftover
    offset as an identity field. Do **not** invent a
    grown throat — the offset of a hyperboloid is not
    a grown hyperboloid (plane-phantom 0 / Decision 9
    style: do not invent an analytic). A line-revolution
    leftover that is a cylinder or cone stays on the
    #922 / #944 / #956 path. A revolved-hyperbola
    leftover stays on the #978 path. An extruded-hyperbola
    leftover stays on the #974 path. A nested Offset
    wrap stays on the Wave 166 path. A collapsed branch
    stays ``other``. Opposite slab planes never take
    this path. Not a redo of OffsetNestedOffsetLeftover
    (#1053), OffsetLoftLeftover (#1047),
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedHyperbolaLeftover (#978), or
    OffsetExtrudedHyperbolaLeftover (#974).
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _oa._offset_basis_surface(offset_h)
        if basis is not None:
            hyper = _oa._hyperboloid_handle_as_analytic(basis, bbox)
            if hyper is not None and hyper.get('kind') == 'hyperboloid':
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(hyper.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _oa._OFFSET_RADIUS_EPS_MM:
                    return None
                return _oa.offset_hyperboloid_attrs(hyper, combined, bbox)
            # Cylinder / cone / revolved-hyperbola leftovers stay first-class.
            if hyper is not None:
                return None
        return None
    # Sewn leftover write: revolution of a tilted skew line,
    # no Offset wrap. Fillet-survival identity.
    return _oa._hyperboloid_handle_as_analytic(peeled, bbox)


def _line_revolution_leftover_kind(geom, bbox=None):
    """Kind of a line-revolution leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A SurfaceOfRevolution
    of a line is a cylinder / cone / hyperboloid — not a
    canal or pipe. Parallel → cylinder. Intersecting →
    cone. A tilted skew line → hyperboloid (Wave 167).
    A revolved-hyperbola curve is #978 and is not this
    leftover. Canal / pipe Offset-iso sampling must not
    steal this leftover (laptop ``3dd75479``).
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    target = peeled
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _oa._offset_basis_surface(offset_h)
        if basis is not None:
            target = basis
    found = _oa._geom_revolution_handle_as_analytic(target, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind in ('cylinder', 'cone', 'hyperboloid'):
        return kind
    return None
