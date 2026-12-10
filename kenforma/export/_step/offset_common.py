"""Shared Offset leftover predicates used by every leftover family."""

from __future__ import annotations


def _stored_is_unsafe_offset_or_bspline(stored) -> bool:
    """True when the leftover wrap is Offset or a BSpline approximation.

    A clean ``Geom_ToroidalSurface`` (already MakeTorus) is
    fillet-safe. An Offset wrap whose ``Surface()`` is already
    that torus is not — those rims are the Wave 146 segfault.
    """
    if stored is None:
        return False
    from kenforma.drawing.binding.occ_attrs import (
        _downcast_offset_surface,
        _geom_dynamic_name,
        _peel_trimmed_surface,
    )

    peeled = _peel_trimmed_surface(stored)
    if _downcast_offset_surface(peeled) is not None:
        return True
    name = _geom_dynamic_name(peeled)
    if name and ('BSpline' in name or 'Bezier' in name or 'Offset' in name):
        return True
    return False
