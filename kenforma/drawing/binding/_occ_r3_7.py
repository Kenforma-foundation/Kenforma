"""Extracted helper module `_occ_r3_7` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.drawing.binding import occ_attrs as _oa


def _offset_cone_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a cone leftover, or ``None``.

    Wave 148: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. A line revolved about a
    non-parallel intersecting axis (``SurfaceOfRevolution``
    leftover) is already a cone via
    :func:`_offset_revolution_handle_as_analytic`. A canonic
    cone basis whose ``Surface()`` is a BSpline (vendor STEP)
    classifies the basis and slides the apex. Half-angle
    stays. A torus / sphere / cylinder / plane leftover
    returns ``None`` so those paths stay first-class. A
    revolved-ellipse stays ``other``. An Offset of a canonic
    cone whose ``Surface()`` is already the slid cone still
    returns those attrs — identity binds, but the leftover
    wrap is not fillet-safe (same class as Wave 146 laptop
    ``9a813254``: ``MakeFillet.Add`` on Offset(BSpline) rims).
    Canonicalize swaps that leftover for a fresh
    ``MakeCone`` of the same axis / half-angle / cap span.
    #913 classified OffsetSurface of a cone (apex slides);
    this slice is the leftover fillet-safe swap, not a redo
    of that classification. |α| ≈ 0 or |α| ≈ π/2 stays
    ``other`` so plane-phantom 0 stays 0. Not a redo of
    OffsetSphere (#938), OffsetTorus (#931),
    OffsetRevolution (#922), OffsetExtrusion (#915), or
    OffsetCone (#913). A plane leftover still
    returns ``None`` so Wave 149
    (:func:`_offset_plane_handle_as_analytic`) stays
    first-class.
    """
    if geom is None:
        return None
    found = _oa._offset_revolution_handle_as_analytic(geom, bbox)
    if found is not None and found.get('kind') == 'cone':
        return found
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is None:
        return None
    equivalent = _oa._offset_equivalent_surface(offset_h)
    if equivalent is not None:
        equiv_attrs = _oa._geom_surface_analytic_attrs(equivalent)
        if equiv_attrs is not None and equiv_attrs.get('kind') == 'cone':
            # Still an Offset wrap. Surface() being the slid
            # cone is enough to bind Housing.offset_N, not
            # enough to hand the rims to MakeFillet.
            out = dict(equiv_attrs)
            if bbox is not None:
                out['bbox'] = bbox
            return out
    basis = _oa._offset_basis_surface(offset_h)
    if basis is None:
        return None
    if _oa._downcast_offset_surface(_oa._peel_trimmed_surface(basis)) is not None:
        # Nested wraps belong to the peel loop. Do not
        # apex-slide or grow them one delta at a time.
        return None
    basis_attrs = _oa._geom_surface_analytic_attrs(basis)
    if basis_attrs is None or basis_attrs.get('kind') != 'cone':
        return None
    delta = _oa._offset_distance(offset_h)
    if delta is None:
        return None
    return _oa.offset_analytic_attrs(basis_attrs, delta, bbox)


def _offset_plane_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a plane leftover, or ``None``.

    Wave 149: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. A line extruded along a
    non-parallel pull (``SurfaceOfLinearExtrusion`` leftover)
    is already a plane via the extrusion-then-offset path
    (#915). A canonic plane basis whose ``Surface()`` is a
    BSpline (vendor STEP) classifies the basis and slides
    the point along the normal. A torus / sphere / cone /
    cylinder leftover returns ``None`` so those paths stay
    first-class. A revolved-ellipse stays ``other``. An
    Offset of a canonic plane whose ``Surface()`` is already
    the slid plane still returns those attrs — identity
    binds, but the leftover wrap is not fillet-safe (same
    class as Wave 146 laptop ``9a813254``: ``MakeFillet.Add``
    on Offset(BSpline) rims). Canonicalize swaps that
    leftover for a fresh ``MakeBox`` of the leftover span.
    #896 classified OffsetSurface of a plane (point slides);
    this slice is the leftover fillet-safe swap, not a redo
    of that classification. #915 classified Offset of an
    extrusion leftover plane; this slice is the leftover
    swap, not a redo of that classification. A near-plane
    cone (|α| ≈ π/2) stays ``other`` so plane-phantom 0
    stays 0 — do not invent a plane. Opposite slab planes
    never take this path (they are not offsets of each
    other). Not a redo of OffsetConeLeftover (#944),
    OffsetSphere (#938), OffsetTorus (#931),
    OffsetRevolution (#922), OffsetExtrusion (#915), or
    OffsetCone (#913).
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _oa._offset_basis_surface(offset_h)
        if basis is not None:
            # Offset of a line-extrusion leftover (Wave 144
            # classified the extrusion; Wave 149 is the
            # leftover fillet-safe swap).
            extrusion = _oa._geom_extrusion_handle_as_analytic(basis)
            if extrusion is not None and extrusion.get('kind') == 'plane':
                delta = _oa._offset_distance(offset_h)
                if delta is not None:
                    return _oa.offset_analytic_attrs(extrusion, delta, bbox)
            # A circle-extrusion leftover is a cylinder —
            # leave it on the Wave 150 / #915 / #922 path.
            if extrusion is not None and extrusion.get('kind') != 'plane':
                return None
    equivalent = _oa._offset_equivalent_surface(offset_h) if offset_h is not None else None
    if equivalent is not None:
        equiv_attrs = _oa._geom_surface_analytic_attrs(equivalent)
        if equiv_attrs is not None and equiv_attrs.get('kind') == 'plane':
            # Still an Offset wrap. Surface() being the slid
            # plane is enough to bind Housing.offset_N, not
            # enough to hand the rims to MakeFillet.
            out = dict(equiv_attrs)
            if bbox is not None:
                out['bbox'] = bbox
            return out
        if equiv_attrs is not None and equiv_attrs.get('kind') in (
                'cylinder', 'cone', 'sphere', 'torus'):
            return None
    if offset_h is None:
        return None
    basis = _oa._offset_basis_surface(offset_h)
    if basis is None:
        return None
    if _oa._downcast_offset_surface(_oa._peel_trimmed_surface(basis)) is not None:
        # Nested wraps belong to the peel loop. Do not
        # apex-slide or grow them one delta at a time.
        return None
    basis_attrs = _oa._geom_surface_analytic_attrs(basis)
    if basis_attrs is None or basis_attrs.get('kind') != 'plane':
        return None
    delta = _oa._offset_distance(offset_h)
    if delta is None:
        return None
    return _oa.offset_analytic_attrs(basis_attrs, delta, bbox)


def _offset_cylinder_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a cylinder leftover, or ``None``.

    Wave 150: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. A line revolved about a parallel
    axis (``SurfaceOfRevolution`` leftover) is already a
    cylinder via :func:`_offset_revolution_handle_as_analytic`.
    A circle extruded along its own axis
    (``SurfaceOfLinearExtrusion`` leftover) is already a
    cylinder via the extrusion-then-offset path (#915). A
    canonic cylinder basis whose ``Surface()`` is a BSpline
    (vendor STEP) classifies the basis and grows the
    radius. Axis / point stay. A torus / sphere / cone /
    plane leftover returns ``None`` so those paths stay
    first-class. A revolved-ellipse stays ``other``. An
    Offset of a canonic cylinder whose ``Surface()`` is
    already the grown cylinder still returns those attrs
    — identity binds, but the leftover wrap is not
    fillet-safe (same class as Wave 146 laptop
    ``9a813254``: ``MakeFillet.Add`` on Offset(BSpline)
    rims). Canonicalize swaps that leftover for a fresh
    ``MakeCylinder`` of the same axis / radius / cap
    span. #896 classified OffsetSurface of a cylinder
    (radius grows); this slice is the leftover
    fillet-safe swap, not a redo of that classification.
    #915 classified Offset of a circle-extrusion leftover
    and filleted the *circle-extrusion* cylinder leftover;
    this slice is the leftover swap, not a redo. #922
    swapped Offset of a revolution leftover for
    ``MakeCylinder``; this slice is the canonic /
    extrusion leftover, not a redo of that revolution
    path. A collapsed radius stays ``other``. Opposite
    slab planes never take this path. Not a redo of
    OffsetPlaneLeftover (#947), OffsetConeLeftover
    (#944), OffsetSphere (#938), OffsetTorus (#931),
    OffsetRevolution (#922), OffsetExtrusion (#915), or
    OffsetCone (#913).
    """
    if geom is None:
        return None
    found = _oa._offset_revolution_handle_as_analytic(geom, bbox)
    if found is not None and found.get('kind') == 'cylinder':
        return found
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _oa._offset_basis_surface(offset_h)
        if basis is not None:
            # Offset of a circle-extrusion leftover (Wave
            # 144 classified the extrusion; Wave 150 is
            # the leftover fillet-safe swap).
            extrusion = _oa._geom_extrusion_handle_as_analytic(basis)
            if extrusion is not None and extrusion.get('kind') == 'cylinder':
                delta = _oa._offset_distance(offset_h)
                if delta is not None:
                    return _oa.offset_analytic_attrs(extrusion, delta, bbox)
            # A line-extrusion leftover is a plane —
            # leave it on the #947 / #915 path.
            if extrusion is not None and extrusion.get('kind') != 'cylinder':
                return None
    equivalent = _oa._offset_equivalent_surface(offset_h) if offset_h is not None else None
    if equivalent is not None:
        equiv_attrs = _oa._geom_surface_analytic_attrs(equivalent)
        if equiv_attrs is not None and equiv_attrs.get('kind') == 'cylinder':
            # Still an Offset wrap. Surface() being the
            # grown cylinder is enough to bind
            # Housing.offset_N, not enough to hand the
            # rims to MakeFillet.
            out = dict(equiv_attrs)
            if bbox is not None:
                out['bbox'] = bbox
            return out
        if equiv_attrs is not None and equiv_attrs.get('kind') in (
                'plane', 'cone', 'sphere', 'torus'):
            return None
    if offset_h is None:
        return None
    basis = _oa._offset_basis_surface(offset_h)
    if basis is None:
        return None
    if _oa._downcast_offset_surface(_oa._peel_trimmed_surface(basis)) is not None:
        # Nested wraps belong to the peel loop. Do not
        # apex-slide or grow them one delta at a time.
        return None
    basis_attrs = _oa._geom_surface_analytic_attrs(basis)
    if basis_attrs is None or basis_attrs.get('kind') != 'cylinder':
        return None
    delta = _oa._offset_distance(offset_h)
    if delta is None:
        return None
    return _oa.offset_analytic_attrs(basis_attrs, delta, bbox)


def _offset_extruded_ellipse_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an extruded-ellipse leftover, or ``None``.

    Wave 151: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the extrusion basis as
    ``extruded_ellipse``, then keep the leftover offset as an identity
    field. Do **not** invent grown major / minor —
    the offset of an ellipse is not an ellipse (plane-phantom
    0 / Decision 9 style: do not invent an analytic). A
    circle-extrusion leftover is a cylinder — leave it on
    the #956 / #915 path. A line-extrusion leftover is a
    plane — leave it on the #947 / #915 path. A
    revolved-ellipse stays ``other``. Canonicalize swaps
    the leftover wrap for a fresh ``MakePrism`` of the
    leftover ``OffsetCurve`` (same class as #956
    ``MakeCylinder`` / #947 ``MakeBox``). Opposite slab
    planes never take this path. Not a redo of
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
            if extrusion is not None and extrusion.get('kind') == 'extruded_ellipse':
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(extrusion.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return _oa.offset_extruded_ellipse_attrs(
                    extrusion, delta + existing, bbox)
            # Circle / line extrusion leftovers stay first-class.
            if extrusion is not None:
                return None
        return None
    # After canonicalize: Extrusion of OffsetCurve of an
    # ellipse. Still this leftover identity, now fillet-safe.
    extrusion = _oa._geom_extrusion_handle_as_analytic(peeled, bbox)
    if extrusion is None or extrusion.get('kind') != 'extruded_ellipse':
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


def _peel_offset_curve(curve, *, _depth: int = 0):
    """``Geom_OffsetCurve.BasisCurve`` until not an offset.

    Returns ``(curve, total_offset)``. Nested offset + trim
    peels accumulate. Missing wraps return the input and
    ``0.0``. Pure enough that a non-offset curve is a no-op.
    """
    if curve is None or _depth > 6:
        return curve, 0.0
    handle = _oa._downcast_named(curve, 'Geom_OffsetCurve', 'OffsetCurve')
    if handle is None:
        if (callable(getattr(curve, 'Offset', None))
                and callable(getattr(curve, 'BasisCurve', None))
                and not callable(getattr(curve, 'BasisSurface', None))):
            handle = curve
        else:
            return curve, 0.0
    try:
        delta = float(handle.Offset())
    except Exception:
        delta = 0.0
    getter = getattr(handle, 'BasisCurve', None)
    if not callable(getter):
        return curve, delta
    try:
        inner = getter()
    except Exception:
        return curve, delta
    if not _oa._handle_alive(inner):
        return curve, delta
    inner = _oa._peel_trimmed_curve(inner)
    deeper, rest = _oa._peel_offset_curve(inner, _depth=_depth + 1)
    return deeper, rest + delta


def _offset_curve_ellipse_extrusion_attrs(curve, direction, bbox=None):
    """Extrusion of ``OffsetCurve`` of an ellipse, or ``None``.

    Wave 151 fillet-safe leftover: ``MakePrism`` of the
    leftover offset curve. Line / circle OffsetCurve
    leftovers return ``None`` so #915 / #947 stay first-class.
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
    if attrs is None or attrs.get('kind') != 'extruded_ellipse':
        return None
    return _oa.offset_extruded_ellipse_attrs(attrs, delta, bbox)
