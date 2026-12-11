"""Extracted helper module `_occ_r3_6` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.drawing.binding import occ_attrs as _oa


def _geom_extrusion_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from a stored / peeled extrusion leftover.

    Wave 144: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_SurfaceOfLinearExtrusion`` handle (``Direction`` +
    ``BasisCurve``) before trusting a face-adaptor
    classification. An ``OffsetSurface`` of that leftover is
    classified by :func:`_geom_surface_analytic_attrs` (basis
    first, then the offset). An ``OffsetCurve`` of an
    ellipse leftover (Wave 151 fillet-safe ``MakePrism``)
    reports ``extruded_ellipse`` plus the leftover offset.
    Missing wraps return ``None``.
    Not a redo of the adaptor extrusion path (#902) or the
    revolution handle (#906).
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    ext = _oa._downcast_extrusion_surface(peeled)
    if ext is None:
        return None
    direction = _oa._geom_direction(ext)
    if direction is None:
        return None
    getter = getattr(ext, 'BasisCurve', None)
    if not callable(getter):
        return None
    try:
        curve = getter()
    except Exception:
        return None
    if not _oa._handle_alive(curve):
        return None
    found = _oa._extrusion_curve_as_analytic(curve, direction, bbox)
    if found is not None:
        return found
    # Wave 151: Extrusion of OffsetCurve of an ellipse
    # (fillet-safe MakePrism leftover). Line / circle
    # OffsetCurve leftovers stay on the #915 / #947 path.
    found = _oa._offset_curve_ellipse_extrusion_attrs(curve, direction, bbox)
    if found is not None:
        return found
    # Wave 153: Extrusion of OffsetCurve of a hyperbola
    # (fillet-safe MakePrism leftover). Ellipse OffsetCurve
    # leftovers stay on the #962 path.
    found = _oa._offset_curve_hyperbola_extrusion_attrs(curve, direction, bbox)
    if found is not None:
        return found
    # Wave 155: Extrusion of OffsetCurve of a parabola
    # (fillet-safe MakePrism leftover). Hyperbola OffsetCurve
    # leftovers stay on the #974 path.
    found = _oa._offset_curve_parabola_extrusion_attrs(curve, direction, bbox)
    if found is not None:
        return found
    # Wave 157: Extrusion of OffsetCurve of a bezier
    # (fillet-safe MakePrism leftover). Parabola OffsetCurve
    # leftovers stay on the #987 path.
    found = _oa._offset_curve_bezier_extrusion_attrs(curve, direction, bbox)
    if found is not None:
        return found
    # Wave 159: Extrusion of OffsetCurve of a multi-span
    # bspline (fillet-safe MakePrism leftover). A
    # single-span BSpline of the same poles is the
    # Wave 157 bezier leftover — leave it on that path.
    return _oa._offset_curve_bspline_extrusion_attrs(curve, direction, bbox)


def _geom_revolution_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from a stored / peeled revolution leftover.

    Wave 140: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_SurfaceOfRevolution`` handle (``Axis`` +
    ``BasisCurve``) before trusting a face-adaptor
    classification.     An ``OffsetCurve`` of an ellipse leftover
    (Wave 152 fillet-safe ``MakeRevol``) reports
    ``revolved_ellipse`` plus the leftover offset.
    An ``OffsetCurve`` of a hyperbola leftover
    (Wave 154 fillet-safe ``MakeRevol``) reports
    ``revolved_hyperbola`` plus the leftover offset.
    An ``OffsetCurve`` of a parabola leftover
    (Wave 156 fillet-safe ``MakeRevol``) reports
    ``revolved_parabola`` plus the leftover offset.
    An ``OffsetCurve`` of a bezier leftover
    (Wave 158 fillet-safe ``MakeRevol``) reports
    ``revolved_bezier`` plus the leftover offset.
    An ``OffsetCurve`` of a multi-span bspline leftover
    (Wave 160 fillet-safe ``MakeRevol``) reports
    ``revolved_bspline`` plus the leftover offset.
    Missing wraps return ``None``.
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    rev = _oa._downcast_revolution_surface(peeled)
    if rev is None:
        return None
    axe = _oa._geom_ax1(rev)
    if axe is None:
        return None
    ax_loc, ax_dir = axe
    getter = getattr(rev, 'BasisCurve', None)
    if not callable(getter):
        return None
    try:
        curve = getter()
    except Exception:
        return None
    if not _oa._handle_alive(curve):
        return None
    found = _oa._revolution_curve_as_analytic(curve, ax_loc, ax_dir, bbox)
    if found is not None:
        return found
    # Wave 152: Revolution of OffsetCurve of an ellipse
    # (fillet-safe MakeRevol leftover). Circle / line
    # OffsetCurve leftovers stay on the #922 / #931 /
    # #938 / #944 path.
    found = _oa._offset_curve_ellipse_revolution_attrs(curve, ax_loc, ax_dir, bbox)
    if found is not None:
        return found
    # Wave 154: Revolution of OffsetCurve of a hyperbola
    # (fillet-safe MakeRevol leftover). Ellipse OffsetCurve
    # leftovers stay on the #967 path.
    found = _oa._offset_curve_hyperbola_revolution_attrs(curve, ax_loc, ax_dir, bbox)
    if found is not None:
        return found
    # Wave 156: Revolution of OffsetCurve of a parabola
    # (fillet-safe MakeRevol leftover). Hyperbola OffsetCurve
    # leftovers stay on the #978 path.
    found = _oa._offset_curve_parabola_revolution_attrs(curve, ax_loc, ax_dir, bbox)
    if found is not None:
        return found
    # Wave 158: Revolution of OffsetCurve of a bezier
    # (fillet-safe MakeRevol leftover). Parabola OffsetCurve
    # leftovers stay on the #993 path.
    found = _oa._offset_curve_bezier_revolution_attrs(curve, ax_loc, ax_dir, bbox)
    if found is not None:
        return found
    # Wave 160: Revolution of OffsetCurve of a multi-span
    # bspline (fillet-safe MakeRevol leftover). A
    # single-span BSpline of the same poles is the
    # Wave 157 / 158 bezier leftover — leave it on
    # that path.
    return _oa._offset_curve_bspline_revolution_attrs(curve, ax_loc, ax_dir, bbox)


def _offset_revolution_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a SurfaceOfRevolution leftover.

    Wave 145: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface`` handle. Classify the revolution
    basis (circle → sphere / torus, line → cylinder / cone)
    before trusting a face-adaptor type — MakeFace of
    Offset(Revolution) may report Revolution / Offset /
    OtherSurface with an empty Axe. Then apply the offset.
    A revolved-ellipse basis stays ``other`` here —
    Wave 152 (:func:`_offset_revolved_ellipse_handle_as_analytic`)
    keeps the leftover offset without inventing grown
    major / minor. Missing wraps, or a basis that is already a canonic
    OffsetSurface leftover (#896 / #913), return ``None``
    so those paths stay first-class. Offset of a torus
    leftover that this returns as ``torus`` is Wave 146
    (:func:`_offset_torus_handle_as_analytic`). A leftover
    that this returns as ``sphere`` is Wave 147
    (:func:`_offset_sphere_handle_as_analytic`). A leftover
    that this returns as ``cone`` is Wave 148
    (:func:`_offset_cone_handle_as_analytic`). Not a redo
    of Offset of extrusion (#915), OffsetCone (#913),
    trimmed revolution (#906), extruded-line (#902), or
    the five canonic analytics (#896).
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is None:
        return None
    basis = _oa._offset_basis_surface(offset_h)
    if basis is None:
        return None
    # Require a revolution leftover. A canonic plane /
    # cylinder / cone / sphere / torus basis is Wave 140 /
    # 143 and must not take this path.
    basis_attrs = _oa._geom_revolution_handle_as_analytic(basis)
    if basis_attrs is None:
        return None
    kind = basis_attrs.get('kind')
    if kind in ('revolved_ellipse', 'revolved_hyperbola',
                'revolved_parabola', 'revolved_bezier',
                'revolved_bspline', 'hyperboloid', 'paraboloid',
                'ellipsoid'):
        return None
    if kind not in _oa._OFFSET_ANALYTIC_KINDS:
        return None
    delta = _oa._offset_distance(offset_h)
    if delta is None:
        return None
    return _oa.offset_analytic_attrs(basis_attrs, delta, bbox)


def _offset_torus_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a torus leftover, or ``None``.

    Wave 146: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. A generating circle offset from the
    axis (``SurfaceOfRevolution`` leftover) is already a torus
    via :func:`_offset_revolution_handle_as_analytic`. A canonic
    torus basis whose ``Surface()`` is a BSpline (vendor STEP)
    classifies the basis and grows the minor radius. Major
    stays — the tube centreline does not move. A sphere /
    cylinder / cone / plane leftover returns ``None`` so those
    paths stay first-class. A revolved-ellipse stays ``other``.
    An Offset of a canonic torus whose ``Surface()`` is already
    the grown torus still returns those attrs — identity binds,
    but the leftover wrap is not fillet-safe (Wave 146 laptop
    ``9a813254``: ``MakeFillet.Add`` segfaulted on the
    Offset(BSpline) rims). Canonicalize swaps that leftover
    for a fresh ``MakeTorus``. A sphere leftover still
    returns ``None`` so Wave 147
    (:func:`_offset_sphere_handle_as_analytic`) stays
    first-class. A cylinder / cone / plane leftover still
    returns ``None``. Not a redo of OffsetRevolution
    (#922), OffsetExtrusion (#915), OffsetCone (#913),
    trimmed revolution (#906), or the five canonic
    analytics (#896).
    """
    if geom is None:
        return None
    found = _oa._offset_revolution_handle_as_analytic(geom, bbox)
    if found is not None and found.get('kind') == 'torus':
        return found
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is None:
        return None
    equivalent = _oa._offset_equivalent_surface(offset_h)
    if equivalent is not None:
        equiv_attrs = _oa._geom_surface_analytic_attrs(equivalent)
        if equiv_attrs is not None and equiv_attrs.get('kind') == 'torus':
            # Still an Offset wrap. Surface() being the grown
            # torus is enough to bind Housing.offset_N, not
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
    if basis_attrs is None or basis_attrs.get('kind') != 'torus':
        return None
    delta = _oa._offset_distance(offset_h)
    if delta is None:
        return None
    return _oa.offset_analytic_attrs(basis_attrs, delta, bbox)


def _offset_sphere_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a sphere leftover, or ``None``.

    Wave 147: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. A meridian circle on the axis
    (``SurfaceOfRevolution`` leftover) is already a sphere
    via :func:`_offset_revolution_handle_as_analytic`. A canonic
    sphere basis whose ``Surface()`` is a BSpline (vendor STEP)
    classifies the basis and grows the radius. Centre stays.
    A torus / cylinder / cone / plane leftover returns
    ``None`` so those paths stay first-class. A revolved-ellipse
    stays ``other``. An Offset of a canonic sphere whose
    ``Surface()`` is already the grown sphere still returns
    those attrs — identity binds, but the leftover wrap is
    not fillet-safe (same class as Wave 146 laptop
    ``9a813254``: ``MakeFillet.Add`` on Offset(BSpline) rims).
    Canonicalize swaps that leftover for a fresh
    ``MakeSphere`` of the same centre / radius. A torus /
    cylinder / cone / plane leftover still returns ``None``.
    Not a redo of OffsetTorus (#931), OffsetRevolution
    (#922), OffsetExtrusion (#915), OffsetCone (#913),
    trimmed revolution (#906), extruded-line plane (#902),
    or the five canonic analytics (#896).
    """
    if geom is None:
        return None
    found = _oa._offset_revolution_handle_as_analytic(geom, bbox)
    if found is not None and found.get('kind') == 'sphere':
        return found
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is None:
        return None
    equivalent = _oa._offset_equivalent_surface(offset_h)
    if equivalent is not None:
        equiv_attrs = _oa._geom_surface_analytic_attrs(equivalent)
        if equiv_attrs is not None and equiv_attrs.get('kind') == 'sphere':
            # Still an Offset wrap. Surface() being the grown
            # sphere is enough to bind Housing.offset_N, not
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
    if basis_attrs is None or basis_attrs.get('kind') != 'sphere':
        return None
    delta = _oa._offset_distance(offset_h)
    if delta is None:
        return None
    return _oa.offset_analytic_attrs(basis_attrs, delta, bbox)
