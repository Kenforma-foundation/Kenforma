"""Extracted OCC surface attribute helpers (_occ_bezier_bspline_a)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _bezier_surface_handle_as_analytic(geom, bbox=None):
    """Attrs from a BezierSurface leftover, or ``None``.

    Wave 161: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_BezierSurface`` (or a single-span
    BSplineSurface of the same poles). A planar patch
    stays on the #947 / #896 path. A ruled extrusion
    stays on the #999 path. A multi-span BSplineSurface
    stays ``other``. Not a redo of OffsetExtrudedBezier
    (#999) or OffsetRevolvedBezier (#1005).
    """
    if geom is None:
        return None
    found = _oa._bezier_surface_identity(geom)
    if found is None:
        return None
    poles, weights, du, dv = found
    return _oa._bezier_surface_attrs(poles, weights, du, dv, bbox)


def _offset_bezier_surface_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a BezierSurface leftover, or ``None``.

    Wave 161: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the basis as
    ``bezier_surface``, then keep the leftover offset as an
    identity field. Do **not** invent grown poles — the
    offset of a bezier patch is not a bezier patch
    (plane-phantom 0 / Decision 9 style: do not invent
    an analytic). A planar patch stays on the #947 /
    #896 path. A ruled extrusion stays on the #999
    path. Curve-based Offset leftovers stay first-class.
    A collapsed branch stays ``other``. Opposite slab
    planes never take this path. Not a redo of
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
            patch = _oa._bezier_surface_handle_as_analytic(basis, bbox)
            if patch is not None and patch.get('kind') == 'bezier_surface':
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(patch.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return _oa.offset_bezier_surface_attrs(
                    patch, delta + existing, bbox)
            # Plane / extrusion / curve leftovers stay first-class.
            if patch is not None:
                return None
        return None
    # After a fillet-safe leftover write: the dish itself
    # (no Offset wrap). Offset identity stays in-memory;
    # this path only claims a leftover that already
    # carries a non-zero offset field.
    patch = _oa._bezier_surface_handle_as_analytic(peeled, bbox)
    if patch is None or patch.get('kind') != 'bezier_surface':
        return None
    try:
        delta = float(patch.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(patch)
        out['bbox'] = bbox
        return out
    return patch


def offset_bezier_surface_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a BezierSurface leftover.

    Wave 161: the offset of a bezier patch is not another
    bezier patch. Do **not** invent grown poles. Identity
    is the basis poles / weights / degrees + leftover
    offset. A collapsed branch (``span + offset ≤ 0``)
    stays ``other``. A single-span BSplineSurface of the
    same poles is this leftover (Wave 157 laptop
    ``4fe45923``). A non-patch basis returns ``None`` so
    the five analytics stay on :func:`offset_analytic_attrs`
    and curve-based leftovers stay on their Wave 151–160
    paths. Opposite slab planes never take this path.
    Pure so the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'bezier_surface':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    poles = _oa._parse_bezier_surface_poles(basis.get('poles'))
    if poles is None:
        return None
    n_v = len(poles)
    n_u = len(poles[0])
    weights = _oa._parse_bezier_surface_weights(basis.get('weights'), n_u, n_v)
    try:
        du = int(basis.get('u_degree'))
        dv = int(basis.get('v_degree'))
    except (TypeError, ValueError):
        return None
    if weights is None or du < 1 or dv < 1:
        return None
    built = _oa._bezier_surface_attrs(poles, weights, du, dv, bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out


def _bspline_surface_attrs(poles, weights, u_degree, v_degree,
                           u_knots, v_knots, u_mults, v_mults, bbox=None):
    """Identity dict for a multi-span BSplineSurface leftover, or ``None``.

    Pure once poles / weights / degrees / knots are in hand so
    the sandbox can pin the gate without OCC. Do **not** invent
    grown poles / knots. A single-span BSplineSurface
    (``n_u == u_degree + 1`` and ``n_v == v_degree + 1``) is
    the Wave 161 bezier leftover — refuse it here. A planar
    patch returns ``None`` so #947 / #896 stay first-class.
    A ruled extrusion returns ``None`` so #999 / #1011 stay
    first-class. ``center`` is the first pole. ``major_dir``
    is first-row first→last. ``span`` is the max pole
    distance from the first pole — the collapse size for
    an inward offset.
    """
    parsed = _oa._parse_bezier_surface_poles(poles)
    try:
        du = int(u_degree)
        dv = int(v_degree)
    except (TypeError, ValueError):
        return None
    if parsed is None or du < 1 or dv < 1:
        return None
    n_v = len(parsed)
    n_u = len(parsed[0])
    if n_u == du + 1 and n_v == dv + 1:
        # Single-span BSplineSurface of the same poles is
        # the Wave 161 leftover — #999 honesty.
        return None
    wts = _oa._parse_bezier_surface_weights(weights, n_u, n_v)
    uk = _oa._parse_bspline_knots(u_knots)
    vk = _oa._parse_bspline_knots(v_knots)
    if wts is None or uk is None or vk is None:
        return None
    um = _oa._parse_bspline_mults(u_mults, len(uk))
    vm = _oa._parse_bspline_mults(v_mults, len(vk))
    if um is None or vm is None:
        return None
    if sum(um) != n_u + du + 1 or sum(vm) != n_v + dv + 1:
        return None
    if _oa._bezier_surface_poles_are_planar(parsed):
        return None
    if _oa._bezier_surface_poles_are_extrusion(parsed):
        return None
    # Wave 163: a canal leftover (circular sections along
    # an arc, linearly varying radius) is not a general
    # BSpline patch — #999 honesty. Leave it on the
    # canal path.
    if _oa._poles_as_canal(parsed) is not None:
        return None
    # Wave 164: a pipe leftover (circular sections along
    # a non-circular spine) is not a general BSpline
    # patch — #999 honesty. Leave it on the pipe path.
    if _oa._poles_as_pipe(parsed) is not None:
        return None
    # Wave 165: a loft leftover (ThruSections of
    # elliptical sections) is not a general BSpline
    # patch — #999 honesty. Leave it on the loft path.
    if _oa._poles_as_loft(parsed) is not None:
        return None
    center = parsed[0][0]
    chord = tuple(parsed[0][-1][i] - center[i] for i in range(3))
    major_dir = _oa._dir3(chord)
    if major_dir is None:
        nxt = tuple(parsed[0][1][i] - center[i] for i in range(3))
        major_dir = _oa._dir3(nxt)
    if major_dir is None:
        return None
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind': 'bspline_surface',
        'center': center,
        'major_dir': major_dir,
        'poles': parsed,
        'weights': wts,
        'u_degree': du,
        'v_degree': dv,
        'u_knots': uk,
        'v_knots': vk,
        'u_multiplicities': um,
        'v_multiplicities': vm,
        'span': span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def _bspline_surface_identity(geom):
    """``(poles, weights, degrees, knots, mults)`` from a leftover patch.

    Wave 162: a genuine multi-span ``Geom_BSplineSurface``.
    A leftover bezier that STEP stored as a single-span
    ``Geom_BSplineSurface`` of the **same** poles
    (``n_u == u_degree + 1`` and ``n_v == v_degree + 1``)
    is the Wave 161 leftover — leave it on that path.
    Extra knots grow the pole count — that is this leftover.
    Peel RectangularTrimmed first. Do not invent grown
    poles / knots. A ``Geom_BezierSurface`` is Wave 161.
    """
    peeled = _oa._peel_trimmed_surface(geom)
    if peeled is None:
        return None
    if _oa._downcast_named(peeled, 'Geom_BezierSurface', 'BezierSurface') is not None:
        return None
    handle = _oa._downcast_named(peeled, 'Geom_BSplineSurface', 'BSplineSurface')
    if handle is None:
        return None
    try:
        n_u = int(handle.NbUPoles())
        n_v = int(handle.NbVPoles())
        du = int(handle.UDegree())
        dv = int(handle.VDegree())
        nku = int(handle.NbUKnots())
        nkv = int(handle.NbVKnots())
    except Exception:
        return None
    if n_u < 2 or n_v < 2 or du < 1 or dv < 1 or nku < 2 or nkv < 2:
        return None
    # Single-span: n == degree + 1 in both U and V. That is
    # the Wave 161 bezier leftover, not this slice.
    if n_u == du + 1 and n_v == dv + 1:
        return None
    poles = []
    weights = []
    for j in range(1, n_v + 1):
        row = []
        wrow = []
        for i in range(1, n_u + 1):
            try:
                pnt = handle.Pole(i, j)
                row.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
            except Exception:
                return None
            try:
                wrow.append(float(handle.Weight(i, j)))
            except Exception:
                wrow.append(1.0)
        poles.append(tuple(row))
        weights.append(tuple(wrow))
    u_knots = []
    u_mults = []
    for i in range(1, nku + 1):
        try:
            u_knots.append(float(handle.UKnot(i)))
            u_mults.append(int(handle.UMultiplicity(i)))
        except Exception:
            return None
    v_knots = []
    v_mults = []
    for i in range(1, nkv + 1):
        try:
            v_knots.append(float(handle.VKnot(i)))
            v_mults.append(int(handle.VMultiplicity(i)))
        except Exception:
            return None
    parsed_uk = _oa._parse_bspline_knots(u_knots)
    parsed_um = _oa._parse_bspline_mults(u_mults, len(u_knots))
    parsed_vk = _oa._parse_bspline_knots(v_knots)
    parsed_vm = _oa._parse_bspline_mults(v_mults, len(v_knots))
    if None in (parsed_uk, parsed_um, parsed_vk, parsed_vm):
        return None
    return (tuple(poles), tuple(weights), du, dv,
            parsed_uk, parsed_vk, parsed_um, parsed_vm)
