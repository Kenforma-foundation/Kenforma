"""Extracted OCC boolean leftover handle helpers."""

from __future__ import annotations

from typing import Optional

from kenforma.drawing.binding import occ_attrs as _oa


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
