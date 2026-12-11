"""Extracted helper module `_occ_r3_13` (Wave 6A monolith burn-down)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _ellipsoid_handle_as_analytic(geom, bbox=None):
    """Attrs from an ellipsoid leftover, or ``None``.

    Wave 169: unwrap ``RectangularTrimmedSurface`` and
    classify a SurfaceOfRevolution of an on-axis
    ellipse. An off-axis ellipse stays on the
    #967 leftover. A line-revolution leftover stays
    on the cylinder / cone / hyperboloid path. A
    paraboloid leftover stays on Wave 168. Not
    a redo of OffsetRevolvedEllipseLeftover (#967)
    or OffsetExtrudedEllipseLeftover (#962).
    """
    if geom is None:
        return None
    found = _oa._geom_revolution_handle_as_analytic(geom, bbox)
    if found is None or found.get('kind') != 'ellipsoid':
        return None
    return found


def _offset_ellipsoid_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an ellipsoid leftover, or ``None``.

    Wave 169: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the revolution
    basis as ``ellipsoid``, then keep the leftover
    offset as an identity field. Do **not** invent
    grown major / minor — the offset of an ellipsoid
    is not a grown ellipsoid (plane-phantom 0 /
    Decision 9 style: do not invent an analytic). An
    off-axis ellipse leftover stays on the #967 path.
    A line-revolution leftover that is a cylinder,
    cone, or hyperboloid stays on the #922 / #944 /
    #956 / #1059 path. A paraboloid leftover stays
    on the #1065 path. A revolved-hyperbola leftover
    stays on the #978 path. A nested Offset wrap
    stays on the Wave 166 path. A collapsed branch
    stays ``other``. Opposite slab planes never take
    this path. Not a redo of
    OffsetParaboloidLeftover (#1065),
    OffsetHyperboloidLeftover (#1059),
    OffsetNestedOffsetLeftover (#1053),
    OffsetLoftLeftover (#1047),
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedEllipseLeftover (#967), or
    OffsetExtrudedEllipseLeftover (#962).
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _oa._offset_basis_surface(offset_h)
        if basis is not None:
            ell = _oa._ellipsoid_handle_as_analytic(basis, bbox)
            if ell is not None and ell.get('kind') == 'ellipsoid':
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(ell.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _oa._OFFSET_RADIUS_EPS_MM:
                    return None
                return _oa.offset_ellipsoid_attrs(ell, combined, bbox)
            # Off-axis / line-revolution leftovers stay first-class.
            if ell is not None:
                return None
        return None
    # Sewn leftover write: revolution of an on-axis
    # ellipse, no Offset wrap. Fillet-survival identity.
    return _oa._ellipsoid_handle_as_analytic(peeled, bbox)


def _ellipse_revolution_leftover_kind(geom, bbox=None):
    """Kind of an ellipse-revolution leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A SurfaceOfRevolution
    of an ellipse is an ellipsoid (on-axis, Wave 169) or
    revolved_ellipse (off-axis, #967) — not a canal or
    pipe. Canal / pipe Offset-iso sampling must not steal
    this leftover (laptop ``3dd75479``).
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
    if kind in ('ellipsoid', 'revolved_ellipse'):
        return kind
    return None


def hyperbolic_paraboloid_attrs(poles, bbox=None):
    """Identity dict for a hyperbolic-paraboloid leftover, or ``None``.

    Wave 170: a bilinear saddle (degree 1×1, 2×2 poles)
    that is not a plane and not a ruled extrusion. Do
    **not** invent grown poles. A planar patch returns
    ``None`` so #947 / #896 stay first-class. A ruled
    extrusion returns ``None`` so #999 stays first-class.
    A degree-2 dish returns ``None`` so #1022 stays
    first-class. ``center`` is the bilinear midpoint.
    ``major_dir`` is first-row first→last. ``span`` is
    the max pole distance from the centre — the collapse
    size for an inward offset. Pure so the sandbox can
    pin the gate without OCC.
    """
    parsed = _oa._parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    n_v = len(parsed)
    n_u = len(parsed[0])
    if n_u != 2 or n_v != 2:
        return None
    if _oa._bezier_surface_poles_are_planar(parsed):
        return None
    if _oa._bezier_surface_poles_are_extrusion(parsed):
        return None
    center = tuple(
        0.25 * sum(parsed[j][i][k] for j in range(2) for i in range(2))
        for k in range(3))
    chord = tuple(parsed[0][1][i] - parsed[0][0][i] for i in range(3))
    major_dir = _oa._dir3(chord)
    if major_dir is None:
        nxt = tuple(parsed[1][0][i] - parsed[0][0][i] for i in range(3))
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
        'kind':      'hyperbolic_paraboloid',
        'center':    center,
        'major_dir': major_dir,
        'poles':     parsed,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def offset_hyperbolic_paraboloid_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a hyperbolic-paraboloid leftover.

    Wave 170: the offset of a hyperbolic paraboloid is
    not another hyperbolic paraboloid with grown poles.
    Do **not** invent grown poles. Identity is the basis
    leftover + leftover offset. A collapsed branch
    (``span + offset ≤ 0``) stays ``other``. Offset-0
    is the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. A
    degree-2 dish / plane / extrusion / hyperboloid /
    paraboloid / ellipsoid basis returns ``None`` so
    those paths stay first-class. Opposite slab planes
    never take this path. Pure so the sandbox can pin
    the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'hyperbolic_paraboloid':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    built = _oa.hyperbolic_paraboloid_attrs(basis.get('poles'), bbox)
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


def _hyperbolic_paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from a hyperbolic-paraboloid leftover, or ``None``.

    Wave 170: unwrap ``RectangularTrimmedSurface`` and
    classify a bilinear saddle (BezierSurface or a
    single-span BSplineSurface of the same poles). A
    planar patch stays on the #947 / #896 path. A
    ruled extrusion stays on the #999 path. A degree-2
    dish stays on the #1022 path. Not a redo of
    OffsetBezierSurfaceLeftover (#1022) or
    OffsetExtrudedBezierLeftover (#999).
    """
    if geom is None:
        return None
    found = _oa._bezier_surface_identity(geom)
    if found is None:
        return None
    poles, _weights, du, dv = found
    if du != 1 or dv != 1:
        return None
    return _oa.hyperbolic_paraboloid_attrs(poles, bbox)


def _offset_hyperbolic_paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a hyperbolic-paraboloid leftover, or ``None``.

    Wave 170: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``hyperbolic_paraboloid``, then keep the leftover
    offset as an identity field. Do **not** invent
    grown poles — the offset of a hyperbolic paraboloid
    is not a grown hyperbolic paraboloid (plane-phantom
    0 / Decision 9 style: do not invent an analytic).
    A planar patch stays on the #947 / #896 path. A
    ruled extrusion stays on the #999 path. A degree-2
    dish stays on the #1022 path. A nested Offset wrap
    stays on the Wave 166 path. A collapsed branch
    stays ``other``. Opposite slab planes never take
    this path. Not a redo of
    OffsetEllipsoidLeftover (#1071),
    OffsetParaboloidLeftover (#1065),
    OffsetHyperboloidLeftover (#1059),
    OffsetNestedOffsetLeftover (#1053),
    OffsetLoftLeftover (#1047),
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
            leftover = _oa._hyperbolic_paraboloid_handle_as_analytic(basis, bbox)
            if (leftover is not None
                    and leftover.get('kind') == 'hyperbolic_paraboloid'):
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(leftover.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _oa._OFFSET_RADIUS_EPS_MM:
                    return None
                return _oa.offset_hyperbolic_paraboloid_attrs(
                    leftover, combined, bbox)
            if leftover is not None:
                return None
        return None
    # Sewn leftover write: bilinear saddle, no Offset wrap.
    return _oa._hyperbolic_paraboloid_handle_as_analytic(peeled, bbox)


def _hyperbolic_paraboloid_leftover_kind(geom, bbox=None):
    """Kind of a hyperbolic-paraboloid leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A bilinear saddle
    is ``hyperbolic_paraboloid`` — not a canal, pipe, or
    generic bezier dish. Canal / pipe Offset-iso
    sampling must not steal this leftover (laptop
    ``3dd75479``).
    """
    if geom is None:
        return None
    found = _oa._hyperbolic_paraboloid_handle_as_analytic(geom, bbox)
    if found is None:
        found = _oa._offset_hyperbolic_paraboloid_handle_as_analytic(geom, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind == 'hyperbolic_paraboloid':
        return kind
    return None


def _bezier_constant_second_diff(poles, along_u=True, eps=1e-9):
    """Constant second-difference vector along one parameter, or ``None``.

    Wave 171: an elliptic paraboloid leftover is a
    degree 2×2 patch whose second differences do not
    change along the other parameter. A generic dish
    (#1022) has a second difference that varies.
    """
    n_v = len(poles)
    n_u = len(poles[0])
    if along_u:
        if n_u != 3:
            return None
        first = None
        for j in range(n_v):
            d2 = tuple(
                poles[j][0][k] - 2.0 * poles[j][1][k] + poles[j][2][k]
                for k in range(3))
            if first is None:
                first = d2
                continue
            delta = tuple(d2[k] - first[k] for k in range(3))
            if sum(c * c for c in delta) > eps * eps:
                return None
        return first
    if n_v != 3:
        return None
    first = None
    for i in range(n_u):
        d2 = tuple(
            poles[0][i][k] - 2.0 * poles[1][i][k] + poles[2][i][k]
            for k in range(3))
        if first is None:
            first = d2
            continue
        delta = tuple(d2[k] - first[k] for k in range(3))
        if sum(c * c for c in delta) > eps * eps:
            return None
    return first
