"""Extracted helper module `_occ_r3_9` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.drawing.binding import occ_attrs as _oa


def _offset_curve_bezier_extrusion_attrs(curve, direction, bbox=None):
    """Extrusion of ``OffsetCurve`` of a bezier, or ``None``.

    Wave 157 fillet-safe leftover: ``MakePrism`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse / hyperbola / parabola OffsetCurve
    leftovers return ``None`` so #915 / #947 / #962 /
    #974 / #987 stay first-class.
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
    attrs = _oa._extrusion_curve_as_analytic(inner, direction, bbox)
    if attrs is None or attrs.get('kind') != 'extruded_bezier':
        return None
    return _oa.offset_extruded_bezier_attrs(attrs, delta, bbox)


def _offset_extruded_bspline_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an extruded-bspline leftover, or ``None``.

    Wave 159: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the extrusion basis as
    ``extruded_bspline``, then keep the leftover offset as an identity
    field. Do **not** invent grown poles / knots —
    the offset of a bspline is not a bspline (plane-phantom
    0 / Decision 9 style: do not invent an analytic). A
    single-span BSpline of the same poles is the Wave
    157 / 158 bezier leftover — leave it on that path.
    A circle-extrusion leftover is a cylinder — leave it
    on the #956 / #915 path. A line-extrusion leftover
    is a plane — leave it on the #947 / #915 path. An
    extruded-ellipse leftover stays on the #962 path. A
    revolved-ellipse leftover stays on the #967 path. An
    extruded-hyperbola leftover stays on the #974 path. A
    revolved-hyperbola leftover stays on the #978 path. An
    extruded-parabola leftover stays on the #987 path. A
    revolved-parabola leftover stays on the #993 path. An
    extruded-bezier leftover stays on the #999 path. A
    revolved-bezier leftover stays on the #1005 path.
    Canonicalize swaps only a true Offset leftover for a
    fresh ``MakePrism`` of the leftover ``OffsetCurve``
    plus a closing chord (bspline is open; the chord is a
    first-class plane). Do **not** rebuild an offset-0
    leftover — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Opposite slab planes never take this path.
    Not a redo of OffsetRevolvedBezierLeftover (#1005),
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
            extrusion = _oa._geom_extrusion_handle_as_analytic(basis, bbox)
            if (extrusion is not None
                    and extrusion.get('kind') == 'extruded_bspline'):
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(extrusion.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return _oa.offset_extruded_bspline_attrs(
                    extrusion, delta + existing, bbox)
            # Bezier / ellipse / hyperbola / parabola / circle /
            # line leftovers stay first-class.
            if extrusion is not None:
                return None
        return None
    # After canonicalize: Extrusion of OffsetCurve of a
    # multi-span bspline. Still this leftover identity,
    # now fillet-safe.
    extrusion = _oa._geom_extrusion_handle_as_analytic(peeled, bbox)
    if extrusion is None or extrusion.get('kind') != 'extruded_bspline':
        return None
    try:
        delta = float(extrusion.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(extrusion)
        out['bbox'] = bbox
        return out
    return extrusion


def _offset_curve_bspline_extrusion_attrs(curve, direction, bbox=None):
    """Extrusion of ``OffsetCurve`` of a multi-span bspline, or ``None``.

    Wave 159 fillet-safe leftover: ``MakePrism`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse / hyperbola / parabola / bezier
    OffsetCurve leftovers return ``None`` so #915 / #947 /
    #962 / #974 / #987 / #999 stay first-class. A
    single-span BSpline of the same poles is the Wave
    157 bezier leftover.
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
    attrs = _oa._extrusion_curve_as_analytic(inner, direction, bbox)
    if attrs is None or attrs.get('kind') != 'extruded_bspline':
        return None
    return _oa.offset_extruded_bspline_attrs(attrs, delta, bbox)


def _offset_revolved_hyperbola_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a revolved-hyperbola leftover, or ``None``.

    Wave 154: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the revolution basis as
    ``revolved_hyperbola``, then keep the leftover offset as an identity
    field. Do **not** invent grown major / minor —
    the offset of a revolved hyperbola is not a revolved
    hyperbola (plane-phantom 0 / Decision 9 style: do not
    invent an analytic). A circle-revolution leftover is
    a sphere or torus — leave it on the #922 / #931 /
    #938 path. A line-revolution leftover is a cylinder
    or cone — leave it on the #922 / #944 path. An
    extruded-hyperbola leftover stays on the #974 path.
    A revolved-ellipse leftover stays on the #967 path.
    Canonicalize swaps the leftover wrap for a fresh
    ``MakeRevol`` of the leftover ``OffsetCurve`` plus a
    closing chord (hyperbola is open; the chord is a
    first-class plane). Opposite meridian / slab planes
    never take this path. Not a redo of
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
                    and revolution.get('kind') == 'revolved_hyperbola'):
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(revolution.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return _oa.offset_revolved_hyperbola_attrs(
                    revolution, delta + existing, bbox)
            # Ellipse / circle / line revolution leftovers stay first-class.
            if revolution is not None:
                return None
        return None
    # After canonicalize: Revolution of OffsetCurve of a
    # hyperbola. Still this leftover identity, now fillet-safe.
    revolution = _oa._geom_revolution_handle_as_analytic(peeled, bbox)
    if revolution is None or revolution.get('kind') != 'revolved_hyperbola':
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


def _offset_curve_hyperbola_revolution_attrs(curve, ax_loc, ax_dir, bbox=None):
    """Revolution of ``OffsetCurve`` of a hyperbola, or ``None``.

    Wave 154 fillet-safe leftover: ``MakeRevol`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse OffsetCurve leftovers return ``None``
    so #922 / #931 / #938 / #944 / #967 stay first-class.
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
    if attrs is None or attrs.get('kind') != 'revolved_hyperbola':
        return None
    return _oa.offset_revolved_hyperbola_attrs(attrs, delta, bbox)


def _offset_revolved_parabola_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a revolved-parabola leftover, or ``None``.

    Wave 156: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the revolution basis as
    ``revolved_parabola``, then keep the leftover offset as an identity
    field. Do **not** invent a grown focal —
    the offset of a revolved parabola is not a revolved
    parabola (plane-phantom 0 / Decision 9 style: do not
    invent an analytic). A circle-revolution leftover is
    a sphere or torus — leave it on the #922 / #931 /
    #938 path. A line-revolution leftover is a cylinder
    or cone — leave it on the #922 / #944 path. An
    extruded-parabola leftover stays on the #987 path.
    A revolved-hyperbola leftover stays on the #978 path.
    A revolved-ellipse leftover stays on the #967 path.
    Canonicalize swaps the leftover wrap for a fresh
    ``MakeRevol`` of the leftover ``OffsetCurve`` plus a
    closing chord (parabola is open; the chord is a
    first-class plane). Opposite meridian / slab planes
    never take this path. Not a redo of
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
                    and revolution.get('kind') == 'revolved_parabola'):
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(revolution.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return _oa.offset_revolved_parabola_attrs(
                    revolution, delta + existing, bbox)
            # Ellipse / hyperbola / circle / line leftovers stay first-class.
            if revolution is not None:
                return None
        return None
    # After canonicalize: Revolution of OffsetCurve of a
    # parabola. Still this leftover identity, now fillet-safe.
    revolution = _oa._geom_revolution_handle_as_analytic(peeled, bbox)
    if revolution is None or revolution.get('kind') != 'revolved_parabola':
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


def _offset_curve_parabola_revolution_attrs(curve, ax_loc, ax_dir, bbox=None):
    """Revolution of ``OffsetCurve`` of a parabola, or ``None``.

    Wave 156 fillet-safe leftover: ``MakeRevol`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse / hyperbola OffsetCurve leftovers
    return ``None`` so #922 / #931 / #938 / #944 / #967 /
    #978 stay first-class.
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
    if attrs is None or attrs.get('kind') != 'revolved_parabola':
        return None
    return _oa.offset_revolved_parabola_attrs(attrs, delta, bbox)
