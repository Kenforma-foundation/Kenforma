"""Extracted OCC surface attribute helpers (_occ_loft_surface)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _loft_sections_from_attrs(attrs):
    """Rebuild section dicts from a loft identity, or ``None``."""
    if not isinstance(attrs, dict):
        return None
    raw = attrs.get('sections')
    if raw:
        parsed = []
        for item in raw:
            if isinstance(item, dict):
                one = _oa._normalize_loft_section(item)
            else:
                try:
                    center, axis, major_dir, major, minor = item
                except (TypeError, ValueError):
                    return None
                one = _oa._normalize_loft_section({
                    'center': center, 'axis': axis,
                    'major_dir': major_dir, 'major': major, 'minor': minor,
                })
            if one is None:
                return None
            parsed.append(one)
        if len(parsed) >= 3:
            return parsed
    return None


def _poles_as_loft(poles):
    """Loft identity from a pole grid, or ``None``.

    Try each family of pole rows / columns as elliptical
    sections. A dish leftover refuses. Circular rows
    stay on the pipe / canal path (#999 honesty).
    """
    parsed = _oa._parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if _oa._poles_as_canal(parsed) is not None:
        return None
    if _oa._poles_as_pipe(parsed) is not None:
        return None
    families = (parsed, tuple(zip(*parsed)))
    for family in families:
        ellipses = []
        ok = True
        for row in family:
            elips = _oa._fit_ellipse_3d(row)
            if elips is None:
                ok = False
                break
            ellipses.append(elips)
        if not ok:
            continue
        found = _oa._ellipses_as_loft(ellipses)
        if found is not None:
            return found
    return None


def offset_loft_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a loft leftover.

    Wave 165: the offset of a loft is not another loft
    with grown sections. Do **not** invent grown
    ``major`` / ``minor``. Identity is the basis loft
    + leftover offset. A collapsed branch
    (``min(major, minor) + offset ≤ 0``) stays
    ``other``. Circular sections stay on the pipe /
    canal path. A non-loft basis returns ``None`` so
    the five analytics stay on :func:`offset_analytic_attrs`
    and Wave 151–164 leftovers stay on their paths.
    Opposite slab planes never take this path. Pure
    so the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'loft':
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
    sections = _oa._loft_sections_from_attrs(basis)
    if sections is None:
        return None
    built = _oa._loft_attrs(sections, bbox)
    if built is None:
        return None
    try:
        sizes = [min(float(s['major']), float(s['minor'])) for s in sections]
    except (TypeError, ValueError, KeyError):
        return None
    if min(sizes) + delta <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out


def _loft_from_geom_surface(geom):
    """Loft identity by sampling isocurves, or ``None``.

    Wave 165: ThruSections leaves a BSpline. Sample each
    parameter family; elliptical sections that are not
    circles are this leftover. Peel RectangularTrimmed
    first. A dish leftover refuses. A pipe / canal
    leftover refuses.
    """
    if geom is None:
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
    # A plane / cylinder / cone / sphere / torus is not a loft.
    # Sampling its isocurves cannot change that — the fit
    # refuses — and the sample is what the shipped-face walk
    # was spending its time on. Same refusal the canal and
    # pipe samplers already make.
    try:
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone,
            GeomAbs_Cylinder,
            GeomAbs_Plane,
            GeomAbs_Sphere,
            GeomAbs_Torus,
        )
        if adapt.GetType() in (
                GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone,
                GeomAbs_Sphere, GeomAbs_Torus):
            return None
    except Exception:
        pass

    def _sample_iso(fixed_is_u, t):
        # Eight stations. More does not move the ellipse fit on
        # the shipped set, and an unbounded count is how an iso
        # walk stops being a classifier and becomes a hang.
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
        return _oa._fit_ellipse_3d(pts)

    for fixed_is_u, lo, hi in ((True, u1, u2), (False, v1, v2)):
        ellipses = []
        ok = True
        for k in range(5):
            t = lo + (k / 4.0) * (hi - lo)
            elips = _sample_iso(fixed_is_u, t)
            if elips is None:
                ok = False
                break
            ellipses.append(elips)
        if not ok:
            continue
        found = _oa._ellipses_as_loft(ellipses)
        if found is not None:
            return found
    return None


def _loft_handle_as_analytic(geom, bbox=None):
    """Attrs from a loft leftover, or ``None``.

    Wave 165: unwrap ``RectangularTrimmedSurface`` and
    classify a ThruSections leftover of elliptical
    sections. A pipe leftover stays on the Wave 164
    path. A canal leftover stays on the Wave 163
    path. A dish BSplineSurface stays on the Wave
    162 path. A ruled extrusion stays on the
    #999 / #1011 path. Not a redo of
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028) or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    identity = _oa._bspline_surface_identity(peeled)
    if identity is not None:
        poles = identity[0]
        found = _oa._poles_as_loft(poles)
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    bezier = _oa._bezier_surface_identity(peeled)
    if bezier is not None:
        found = _oa._poles_as_loft(bezier[0])
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    try:
        found = _oa._loft_from_geom_surface(peeled)
    except Exception:
        found = None
    if found is None:
        return None
    if bbox is not None:
        found = dict(found)
        found['bbox'] = bbox
    return found


def _offset_loft_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a loft leftover, or ``None``.

    Wave 165: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``loft``, then keep the leftover offset as an
    identity field. Do **not** invent grown loft
    sections — the offset of a loft is not a grown
    loft (plane-phantom 0 / Decision 9 style: do not
    invent an analytic). Circular sections stay on
    the pipe / canal / torus / cylinder / cone path.
    A dish BSplineSurface stays on the Wave 162 path.
    Curve-based Offset leftovers stay first-class.
    A collapsed branch stays ``other``. Opposite slab
    planes never take this path. Not a redo of
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedBsplineLeftover (#1016),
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
            loft = _oa._loft_handle_as_analytic(basis, bbox)
            if loft is not None and loft.get('kind') == 'loft':
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(loft.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _oa._OFFSET_RADIUS_EPS_MM:
                    return None
                return _oa.offset_loft_attrs(loft, combined, bbox)
            if loft is not None:
                return None
        return None
    # After a fillet-safe leftover write: the loft itself
    # (no Offset wrap). Offset identity stays in-memory;
    # this path only claims a leftover that already
    # carries a non-zero offset field.
    loft = _oa._loft_handle_as_analytic(peeled, bbox)
    if loft is None or loft.get('kind') != 'loft':
        return None
    try:
        delta = float(loft.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(loft)
        out['bbox'] = bbox
        return out
    return loft
