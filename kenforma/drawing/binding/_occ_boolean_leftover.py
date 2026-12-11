"""Extracted OCC surface attribute helpers (_occ_boolean_leftover)."""

from __future__ import annotations


from kenforma.drawing.binding import occ_attrs as _oa


def boolean_leftover_attrs(basis, operation, bbox=None):
    """Identity for a leftover wall after Union / Difference / Intersection.

    Wave 209: the remnant of an unclassified leftover
    (oblique circle extrusion, tilted-circle revolution)
    after a Kernel boolean is still ``other``. Do **not**
    invent an analytic kind. Identity is leftover fields
    + ``operation``. Face bbox is not identity — two
    RectangularTrimmed peels and a fillet remnant of
    ``Housing.extrusion_N`` disagree. An Offset wrap
    stays on Wave 178–357. A named leftover basis
    (plane / cylinder / cone / sphere / torus / curve
    leftovers / dishes / canal / pipe / loft / quadrics)
    returns ``None`` so those paths stay first-class.
    ``smooth_union`` is not this leftover. Offset-0 is
    the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``.
    Opposite slab planes never take this path. Pure so
    the sandbox can pin the gate without OCC. DualBrep /
    CADFS parked. Not a redo of #1363.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'other':
        return None
    leftover = basis.get('leftover')
    if leftover not in ('extrusion', 'revolution'):
        return None
    try:
        existing = float(basis.get('offset') or 0.0)
    except (TypeError, ValueError):
        existing = 0.0
    if abs(existing) > _oa._OFFSET_RADIUS_EPS_MM:
        return None
    op = str(operation or '').strip().lower()
    from kenforma.geometry._propagation import BOOLEAN_BUILD_KINDS
    if op not in BOOLEAN_BUILD_KINDS or op not in _oa.BOOLEAN_LEFTOVER_OPERATIONS:
        return None
    already = str(basis.get('operation') or '').strip().lower()
    if already and already != op:
        return None
    out = {'kind': 'other', 'leftover': leftover, 'operation': op}
    for key in _oa._OTHER_LEFTOVER_IDENTITY_KEYS:
        if key in ('leftover', 'operation'):
            continue
        if basis.get(key) is not None:
            out[key] = basis[key]
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out


def boolean_union_leftover_attrs(basis, bbox=None):
    """Identity for a leftover wall after Union. See ``boolean_leftover_attrs``."""
    return _oa.boolean_leftover_attrs(basis, 'union', bbox)


def boolean_difference_leftover_attrs(basis, bbox=None):
    """Identity for a leftover wall after Difference."""
    return _oa.boolean_leftover_attrs(basis, 'difference', bbox)


def boolean_intersection_leftover_attrs(basis, bbox=None):
    """Identity for a leftover wall after Intersection."""
    return _oa.boolean_leftover_attrs(basis, 'intersection', bbox)


def _other_leftover_attrs_from_geom(geom, bbox=None):
    """Unclassified leftover-other attrs, or ``None``.

    Wave 209: peel RectangularTrimmed. Refuse an Offset
    wrap — that leftover stays on Wave 178–357. A named
    extrusion / revolution leftover stays first-class.
    DualBrep / CADFS parked.
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    if _oa._downcast_offset_surface(peeled) is not None:
        return None
    if (_oa._downcast_extrusion_surface(peeled) is None
            and _oa._downcast_revolution_surface(peeled) is None):
        return None
    named = _oa._geom_extrusion_handle_as_analytic(peeled, bbox)
    if named is None:
        named = _oa._geom_revolution_handle_as_analytic(peeled, bbox)
    if named is None or named.get('kind') != 'other':
        return None
    leftover = named.get('leftover')
    if leftover not in ('extrusion', 'revolution'):
        return None
    try:
        existing = float(named.get('offset') or 0.0)
    except (TypeError, ValueError):
        existing = 0.0
    if abs(existing) > _oa._OFFSET_RADIUS_EPS_MM:
        return None
    return named


def _boolean_leftover_handle_as_analytic(geom, bbox=None, *, operation=None):
    """Attrs from a leftover wall after a boolean, or ``None``.

    Wave 209: unwrap ``RectangularTrimmedSurface``. The
    basis is a ``SurfaceOfLinearExtrusion`` or
    ``SurfaceOfRevolution`` that named leftover handles
    already refused (oblique circle extrusion,
    tilted-circle revolution). Keep leftover fields +
    ``operation``. Do **not** invent an analytic kind.
    An Offset wrap stays on Wave 178–357. A named
    leftover stays first-class. ``smooth_union`` is not
    this leftover. Offset-0 stays authored
    (``Housing.plane_0``). Opposite slab planes never
    take this path. Not a redo of #1363.
    """
    leftover_basis = _oa._other_leftover_attrs_from_geom(geom, bbox)
    if leftover_basis is None:
        return None
    return _oa.boolean_leftover_attrs(leftover_basis, operation, bbox)


def _boolean_union_handle_as_analytic(geom, bbox=None):
    """Attrs from a leftover wall after Union, or ``None``."""
    return _oa._boolean_leftover_handle_as_analytic(
        geom, bbox, operation='union')


def _boolean_difference_handle_as_analytic(geom, bbox=None):
    """Attrs from a leftover wall after Difference, or ``None``."""
    return _oa._boolean_leftover_handle_as_analytic(
        geom, bbox, operation='difference')


def _boolean_intersection_handle_as_analytic(geom, bbox=None):
    """Attrs from a leftover wall after Intersection, or ``None``.

    A plane-only Common has no leftover wall to stamp
    (``Housing.plane_*`` — Wave 158 trap). The remnant
    must still be leftover extrusion / revolution after
    Intersection. Do not invent an analytic kind.
    """
    return _oa._boolean_leftover_handle_as_analytic(
        geom, bbox, operation='intersection')
