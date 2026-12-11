"""Extracted OCC surface attribute helpers (_occ_bspline_surface)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _bspline_surface_handle_as_analytic(geom, bbox=None):
    """Attrs from a multi-span BSplineSurface leftover, or ``None``.

    Wave 162: unwrap ``RectangularTrimmedSurface`` and read
    the multi-span ``Geom_BSplineSurface``. A planar patch
    stays on the #947 / #896 path. A ruled extrusion
    stays on the #999 / #1011 path. A single-span
    BSplineSurface of the same poles stays on the Wave
    161 bezier path. A ``Geom_BezierSurface`` stays on
    Wave 161. Not a redo of OffsetBezierSurfaceLeftover
    (#1022), OffsetRevolvedBsplineLeftover (#1016),
    OffsetExtrudedBsplineLeftover (#1011),
    OffsetRevolvedBezierLeftover (#1005), or
    OffsetExtrudedBezierLeftover (#999).
    """
    if geom is None:
        return None
    found = _oa._bspline_surface_identity(geom)
    if found is None:
        return None
    poles, weights, du, dv, uk, vk, um, vm = found
    return _oa._bspline_surface_attrs(
        poles, weights, du, dv, uk, vk, um, vm, bbox)


def _offset_bspline_surface_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a multi-span BSplineSurface leftover, or ``None``.

    Wave 162: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the basis as
    ``bspline_surface``, then keep the leftover offset as an
    identity field. Do **not** invent grown poles / knots —
    the offset of a bspline patch is not a bspline patch
    (plane-phantom 0 / Decision 9 style: do not invent
    an analytic). A planar patch stays on the #947 /
    #896 path. A ruled extrusion stays on the #999 /
    #1011 path. A single-span BSplineSurface of the
    same poles stays on the Wave 161 path. Curve-based
    Offset leftovers stay first-class. A collapsed
    branch stays ``other``. Opposite slab planes never
    take this path. Not a redo of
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
            patch = _oa._bspline_surface_handle_as_analytic(basis, bbox)
            if patch is not None and patch.get('kind') == 'bspline_surface':
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(patch.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return _oa.offset_bspline_surface_attrs(
                    patch, delta + existing, bbox)
            # Plane / extrusion / bezier / curve leftovers stay first-class.
            if patch is not None:
                return None
        return None
    # After a fillet-safe leftover write: the dish itself
    # (no Offset wrap). Offset identity stays in-memory;
    # this path only claims a leftover that already
    # carries a non-zero offset field.
    patch = _oa._bspline_surface_handle_as_analytic(peeled, bbox)
    if patch is None or patch.get('kind') != 'bspline_surface':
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


def offset_bspline_surface_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a multi-span BSplineSurface leftover.

    Wave 162: the offset of a bspline patch is not another
    bspline patch. Do **not** invent grown poles / knots.
    Identity is the basis poles / weights / degrees / knots
    + leftover offset. A collapsed branch
    (``span + offset ≤ 0``) stays ``other``. A single-span
    BSplineSurface of the same poles is the Wave 161
    leftover (Wave 157 laptop ``4fe45923``). A non-patch
    basis returns ``None`` so the five analytics stay on
    :func:`offset_analytic_attrs` and curve-based leftovers
    stay on their Wave 151–161 paths. Opposite slab planes
    never take this path. Pure so the sandbox can pin the
    gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'bspline_surface':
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
    uk = _oa._parse_bspline_knots(basis.get('u_knots'))
    vk = _oa._parse_bspline_knots(basis.get('v_knots'))
    if weights is None or uk is None or vk is None or du < 1 or dv < 1:
        return None
    um = _oa._parse_bspline_mults(basis.get('u_multiplicities'), len(uk))
    vm = _oa._parse_bspline_mults(basis.get('v_multiplicities'), len(vk))
    if um is None or vm is None:
        return None
    built = _oa._bspline_surface_attrs(
        poles, weights, du, dv, uk, vk, um, vm, bbox)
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


def _fit_circle_3d(points, eps=1e-6):
    """Best-fit circle through 3-D points, or ``None``.

    Plane + algebraic 2-D fit. Residuals wider than
    ``eps`` of the radius refuse — a dish leftover is
    not a canal. Pure so the sandbox can pin the gate.
    """
    if points is None or len(points) < 3:
        return None
    try:
        pts = [tuple(float(c) for c in p) for p in points]
    except (TypeError, ValueError):
        return None
    if any(len(p) != 3 for p in pts):
        return None
    origin = pts[0]
    basis_u = None
    normal = None
    for pt in pts[1:]:
        vec = tuple(pt[i] - origin[i] for i in range(3))
        length = math.sqrt(sum(c * c for c in vec))
        if length <= eps:
            continue
        if basis_u is None:
            basis_u = tuple(c / length for c in vec)
            continue
        cross = _oa._cross3(basis_u, vec)
        clen = math.sqrt(sum(c * c for c in cross))
        if clen <= eps:
            continue
        if normal is None:
            normal = tuple(c / clen for c in cross)
            continue
        if abs(sum(normal[i] * vec[i] for i in range(3))) > eps * max(1.0, length):
            return None
    if basis_u is None or normal is None:
        return None
    basis_v = _oa._dir3(_oa._cross3(normal, basis_u))
    if basis_v is None:
        return None
    xy = []
    for pt in pts:
        delta = tuple(pt[i] - origin[i] for i in range(3))
        xy.append((
            sum(delta[i] * basis_u[i] for i in range(3)),
            sum(delta[i] * basis_v[i] for i in range(3)),
        ))
    # Algebraic circle: x^2 + y^2 + d x + e y + f = 0
    n = len(xy)
    sxx = sum(x * x for x, _y in xy)
    syy = sum(y * y for _x, y in xy)
    sxy = sum(x * y for x, y in xy)
    sx = sum(x for x, _y in xy)
    sy = sum(y for _x, y in xy)
    sxxx = sum((x * x + y * y) * x for x, y in xy)
    syyy = sum((x * x + y * y) * y for x, y in xy)
    # Solve 2x2 for (d, e) from the normal equations of
    # (x^2+y^2 + d x + e y + f) after eliminating f.
    # Use the Kåsa linear system on centered moments.
    try:
        # [sxx sxy sx] [d]   [-sxxx]
        # [sxy syy sy] [e] = [-syyy]
        # [sx  sy  n ] [f]   [-(sxx+syy)]
        a11, a12, a13 = sxx, sxy, sx
        a21, a22, a23 = sxy, syy, sy
        a31, a32, a33 = sx, sy, float(n)
        b1, b2, b3 = -sxxx, -syyy, -(sxx + syy)
        det = (
            a11 * (a22 * a33 - a23 * a32)
            - a12 * (a21 * a33 - a23 * a31)
            + a13 * (a21 * a32 - a22 * a31)
        )
        if abs(det) <= eps:
            return None
        d = (
            b1 * (a22 * a33 - a23 * a32)
            - a12 * (b2 * a33 - a23 * b3)
            + a13 * (b2 * a32 - a22 * b3)
        ) / det
        e = (
            a11 * (b2 * a33 - a23 * b3)
            - b1 * (a21 * a33 - a23 * a31)
            + a13 * (a21 * b3 - b2 * a31)
        ) / det
        f = (
            a11 * (a22 * b3 - b2 * a32)
            - a12 * (a21 * b3 - b2 * a31)
            + b1 * (a21 * a32 - a22 * a31)
        ) / det
    except (ZeroDivisionError, TypeError, ValueError):
        return None
    cx = -0.5 * d
    cy = -0.5 * e
    r2 = cx * cx + cy * cy - f
    if r2 <= eps * eps:
        return None
    radius = math.sqrt(r2)
    for x, y in xy:
        residual = abs(math.hypot(x - cx, y - cy) - radius)
        if residual > max(eps, _oa._CANAL_RADIUS_REL * radius):
            return None
    center = tuple(
        origin[i] + cx * basis_u[i] + cy * basis_v[i]
        for i in range(3)
    )
    axis = _oa._dir3(normal)
    if axis is None:
        return None
    return {'center': center, 'axis': axis, 'radius': radius}
