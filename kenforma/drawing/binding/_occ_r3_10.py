"""Extracted helper module `_occ_r3_10` (Wave 6A monolith burn-down)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _offset_revolved_bezier_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a revolved-bezier leftover, or ``None``.

    Wave 158: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the revolution basis as
    ``revolved_bezier``, then keep the leftover offset as an identity
    field. Do **not** invent grown poles —
    the offset of a revolved bezier is not a revolved
    bezier (plane-phantom 0 / Decision 9 style: do not
    invent an analytic). A leftover bezier that STEP
    stored as a single-span BSpline of the same poles is
    this leftover (Wave 157 laptop ``4fe45923``). A
    circle-revolution leftover is a sphere or torus —
    leave it on the #922 / #931 / #938 path. A
    line-revolution leftover is a cylinder or cone —
    leave it on the #922 / #944 path. An extruded-bezier
    leftover stays on the #999 path. A revolved-parabola
    leftover stays on the #993 path. Canonicalize swaps
    the leftover wrap for a fresh ``MakeRevol`` of the
    leftover ``OffsetCurve`` plus a closing chord (bezier
    is open; the chord is a first-class plane). Opposite
    meridian / slab planes never take this path. Not a
    redo of OffsetExtrudedBezierLeftover (#999),
    OffsetRevolvedParabolaLeftover (#993),
    OffsetExtrudedParabolaLeftover (#987),
    OffsetRevolvedHyperbolaLeftover (#978),
    OffsetExtrudedHyperbolaLeftover (#974),
    OffsetRevolvedEllipseLeftover (#967),
    OffsetExtrudedEllipseLeftover (#962),
    OffsetCylinderLeftover (#956), OffsetPlaneLeftover
    (#947), OffsetConeLeftover (#944), OffsetSphere
    (#938), OffsetTorus (#931), OffsetRevolution (#922),
    OffsetExtrusion (#915), or OffsetCone (#913).
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _oa._offset_basis_surface(offset_h)
        if basis is not None:
            revolution = _oa._geom_revolution_handle_as_analytic(basis, bbox)
            if (revolution is not None
                    and revolution.get('kind') == 'revolved_bezier'):
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(revolution.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return _oa.offset_revolved_bezier_attrs(
                    revolution, delta + existing, bbox)
            # Ellipse / hyperbola / parabola / circle / line leftovers
            # stay first-class.
            if revolution is not None:
                return None
        return None
    # After canonicalize: Revolution of OffsetCurve of a
    # bezier. Still this leftover identity, now fillet-safe.
    revolution = _oa._geom_revolution_handle_as_analytic(peeled, bbox)
    if revolution is None or revolution.get('kind') != 'revolved_bezier':
        return None
    try:
        delta = float(revolution.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(revolution)
        out['bbox'] = bbox
        return out
    return revolution


def _offset_curve_bezier_revolution_attrs(curve, ax_loc, ax_dir, bbox=None):
    """Revolution of ``OffsetCurve`` of a bezier, or ``None``.

    Wave 158 fillet-safe leftover: ``MakeRevol`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse / hyperbola / parabola OffsetCurve
    leftovers return ``None`` so #922 / #931 / #938 /
    #944 / #967 / #978 / #993 stay first-class.
    """
    if curve is None:
        return None
    inner, delta = _oa._peel_offset_curve(_oa._peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _oa._OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _oa._revolution_curve_as_analytic(inner, ax_loc, ax_dir, bbox)
    if attrs is None or attrs.get('kind') != 'revolved_bezier':
        return None
    return _oa.offset_revolved_bezier_attrs(attrs, delta, bbox)


def _offset_revolved_bspline_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a revolved-bspline leftover, or ``None``.

    Wave 160: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the revolution basis as
    ``revolved_bspline``, then keep the leftover offset as an identity
    field. Do **not** invent grown poles / knots —
    the offset of a revolved bspline is not a revolved
    bspline (plane-phantom 0 / Decision 9 style: do not
    invent an analytic). A leftover bezier that STEP
    stored as a single-span BSpline of the same poles is
    the Wave 157 / 158 leftover — leave it on that path.
    A circle-revolution leftover is a sphere or torus —
    leave it on the #922 / #931 / #938 path. A
    line-revolution leftover is a cylinder or cone —
    leave it on the #922 / #944 path. An extruded-bspline
    leftover stays on the #1011 path. A revolved-bezier
    leftover stays on the #1005 path. Canonicalize swaps
    only a true Offset leftover for a fresh ``MakeRevol``
    of the leftover ``OffsetCurve`` plus a closing chord
    (bspline is open; the chord is a first-class plane).
    Do **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when that
    swap replaced authored meridians. Opposite meridian /
    slab planes never take this path. Not a redo of
    OffsetExtrudedBsplineLeftover (#1011),
    OffsetRevolvedBezierLeftover (#1005),
    OffsetExtrudedBezierLeftover (#999),
    OffsetRevolvedParabolaLeftover (#993),
    OffsetExtrudedParabolaLeftover (#987),
    OffsetRevolvedHyperbolaLeftover (#978),
    OffsetExtrudedHyperbolaLeftover (#974),
    OffsetRevolvedEllipseLeftover (#967),
    OffsetExtrudedEllipseLeftover (#962),
    OffsetCylinderLeftover (#956), OffsetPlaneLeftover
    (#947), OffsetConeLeftover (#944), OffsetSphere
    (#938), OffsetTorus (#931), OffsetRevolution (#922),
    OffsetExtrusion (#915), or OffsetCone (#913).
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _oa._offset_basis_surface(offset_h)
        if basis is not None:
            revolution = _oa._geom_revolution_handle_as_analytic(basis, bbox)
            if (revolution is not None
                    and revolution.get('kind') == 'revolved_bspline'):
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(revolution.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return _oa.offset_revolved_bspline_attrs(
                    revolution, delta + existing, bbox)
            # Ellipse / hyperbola / parabola / bezier / circle /
            # line leftovers stay first-class.
            if revolution is not None:
                return None
        return None
    # After canonicalize: Revolution of OffsetCurve of a
    # multi-span bspline. Still this leftover identity,
    # now fillet-safe.
    revolution = _oa._geom_revolution_handle_as_analytic(peeled, bbox)
    if revolution is None or revolution.get('kind') != 'revolved_bspline':
        return None
    try:
        delta = float(revolution.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(revolution)
        out['bbox'] = bbox
        return out
    return revolution


def _offset_curve_bspline_revolution_attrs(curve, ax_loc, ax_dir, bbox=None):
    """Revolution of ``OffsetCurve`` of a multi-span bspline, or ``None``.

    Wave 160 fillet-safe leftover: ``MakeRevol`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse / hyperbola / parabola / bezier
    OffsetCurve leftovers return ``None`` so #922 / #931 /
    #938 / #944 / #967 / #978 / #993 / #1005 stay
    first-class. A single-span BSpline of the same poles
    is the Wave 157 / 158 bezier leftover.
    """
    if curve is None:
        return None
    inner, delta = _oa._peel_offset_curve(_oa._peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _oa._OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _oa._revolution_curve_as_analytic(inner, ax_loc, ax_dir, bbox)
    if attrs is None or attrs.get('kind') != 'revolved_bspline':
        return None
    return _oa.offset_revolved_bspline_attrs(attrs, delta, bbox)


def circle_revolution_analytic_attrs(center, circle_axis, revolute_point,
                                     revolute_dir, radius, bbox=None):
    """Sphere / torus attrs when a circle is revolved about a line.

    A meridian (centre on the axis, circle plane contains the
    axis) is a sphere. A generating circle offset from the axis
    is a torus — meridional (plane contains the pull) or
    parallel (plane ⟂ the pull). A circle already a parallel
    (centre on the axis, plane ⟂ the pull) is degenerate and
    returns ``None``. A tilted circle (axis neither // nor ⟂)
    is not this surface and returns ``None`` so the caller can
    fall through to ``other``. Opposite slab planes never take
    this path. Pure so the sandbox can pin the gate without OCC.
    """
    normal = _oa._dir3(circle_axis)
    axis = _oa._dir3(revolute_dir)
    if (normal is None or axis is None or center is None
            or revolute_point is None or radius is None):
        return None
    try:
        rad = float(radius)
        loc = tuple(float(c) for c in center)
        origin = tuple(float(c) for c in revolute_point)
    except (TypeError, ValueError):
        return None
    if rad <= 0.0 or len(loc) != 3 or len(origin) != 3:
        return None
    align = abs(sum(normal[i] * axis[i] for i in range(3)))
    parallel = abs(align - 1.0) <= _oa._CIRCLE_REVOLUTION_AXIS_TOL
    perpendicular = align <= _oa._CIRCLE_REVOLUTION_AXIS_TOL
    if not parallel and not perpendicular:
        return None
    delta = tuple(loc[i] - origin[i] for i in range(3))
    along = sum(delta[i] * axis[i] for i in range(3))
    torus_center = tuple(origin[i] + along * axis[i] for i in range(3))
    offset = tuple(loc[i] - torus_center[i] for i in range(3))
    dist = math.sqrt(sum(c * c for c in offset))
    on_axis = dist <= _oa._CIRCLE_REVOLUTION_LENGTH_TOL
    if on_axis and perpendicular:
        return {
            'kind':   'sphere',
            'center': loc,
            'radius': rad,
            'bbox':   bbox,
        }
    if on_axis:
        return None
    return {
        'kind':         'torus',
        'center':       torus_center,
        'axis':         axis,
        'major_radius': dist,
        'minor_radius': rad,
        'bbox':         bbox,
    }


def other_circle_revolution_leftover_attrs(center, circle_axis, revolute_point,
                                           revolute_dir, radius, bbox=None):
    """``other`` leftover identity for a tilted-circle revolution.

    Named sphere / torus already refused (circle axis
    neither // nor ⟂ the pull). Do **not** invent a kind.
    Leftover fields are identity so two trims of one
    Offset wall still match. Offset-0 is the authored
    leftover. Opposite slab planes never take this path.
    Pure so the sandbox can pin the gate without OCC.
    """
    normal = _oa._dir3(circle_axis)
    axis = _oa._dir3(revolute_dir)
    if (normal is None or axis is None or center is None
            or revolute_point is None or radius is None):
        return None
    try:
        rad = float(radius)
        loc = tuple(float(c) for c in center)
        origin = tuple(float(c) for c in revolute_point)
    except (TypeError, ValueError):
        return None
    if rad <= 0.0 or len(loc) != 3 or len(origin) != 3:
        return None
    align = abs(sum(normal[i] * axis[i] for i in range(3)))
    if (abs(align - 1.0) <= _oa._CIRCLE_REVOLUTION_AXIS_TOL
            or align <= _oa._CIRCLE_REVOLUTION_AXIS_TOL):
        return None
    out = {
        'kind':        'other',
        'leftover':    'revolution',
        'center':      loc,
        'axis':        axis,
        'axis_point':  origin,
        'circle_axis': normal,
        'radius':      rad,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def _revolved_circle_as_analytic(surf, basis, bbox):
    """``sphere`` / ``torus`` dict from a SurfaceOfRevolution of a circle.

    Missing Circle / Axe / Axis wraps return ``None`` so the
    caller can fall through to ``other``.
    """
    try:
        circ = basis.Circle()
        loc = circ.Location()
        circle_axis = circ.Axis().Direction()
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
        found = _oa.circle_revolution_analytic_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (circle_axis.X(), circle_axis.Y(), circle_axis.Z()),
            (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
            (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
            circ.Radius(),
            bbox,
        )
        if found is not None:
            return found
        return _oa.other_circle_revolution_leftover_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (circle_axis.X(), circle_axis.Y(), circle_axis.Z()),
            (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
            (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
            circ.Radius(),
            bbox,
        )
    except Exception:
        return None
