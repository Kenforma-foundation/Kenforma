"""Extracted helper module `_occ_r3_14` (Wave 6A monolith burn-down)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _bezier22_eval(poles, u, v):
    """Point on a degree 2×2 Bezier patch at ``(u, v)``."""
    ou, ov = 1.0 - u, 1.0 - v
    bu = (ou * ou, 2.0 * u * ou, u * u)
    bv = (ov * ov, 2.0 * v * ov, v * v)
    pt = [0.0, 0.0, 0.0]
    for j in range(3):
        for i in range(3):
            w = bu[i] * bv[j]
            for k in range(3):
                pt[k] += w * poles[j][i][k]
    return tuple(pt)


def _poles_are_elliptic_paraboloid(poles, eps=1e-9):
    """True when 3×3 poles are an elliptic-paraboloid leftover.

    Constant second differences, parallel, same sign.
    Opposite-sign second differences are a hyperbolic
    paraboloid (stay on #1077 / #1022). A vanishing
    second difference is a cylinder leftover. A
    varying second difference is the Wave 161 dish.
    A planar patch / ruled extrusion is not this
    leftover. Pure so the sandbox can pin the gate.
    """
    if len(poles) != 3 or len(poles[0]) != 3:
        return False
    if _oa._bezier_surface_poles_are_planar(poles, eps):
        return False
    # Do not call ``_bezier_surface_poles_are_extrusion``:
    # an elliptic paraboloid is a translational surface
    # (parabola along a parabola). A true ruled extrusion
    # has a vanishing second difference and is refused
    # below. #999 stays first-class that way.
    d2u = _oa._bezier_constant_second_diff(poles, along_u=True, eps=eps)
    d2v = _oa._bezier_constant_second_diff(poles, along_u=False, eps=eps)
    if d2u is None or d2v is None:
        return False
    nu = math.sqrt(sum(c * c for c in d2u))
    nv = math.sqrt(sum(c * c for c in d2v))
    if nu <= eps or nv <= eps:
        return False
    cross = (
        d2u[1] * d2v[2] - d2u[2] * d2v[1],
        d2u[2] * d2v[0] - d2u[0] * d2v[2],
        d2u[0] * d2v[1] - d2u[1] * d2v[0],
    )
    if math.sqrt(sum(c * c for c in cross)) > eps * max(1.0, nu * nv):
        return False
    # Same sign → elliptic. Opposite sign is a saddle.
    if sum(d2u[k] * d2v[k] for k in range(3)) <= eps * nu * nv:
        return False
    return True


def elliptic_paraboloid_attrs(poles, bbox=None):
    """Identity dict for an elliptic-paraboloid leftover, or ``None``.

    Wave 171: a degree 2×2 dish (3×3 poles) whose
    second differences are constant, parallel, and
    same-sign. Do **not** invent grown poles. A
    bilinear saddle returns ``None`` so #1077 stays
    first-class. A revolution paraboloid is not this
    path. A planar patch returns ``None`` so #947 /
    #896 stay first-class. A ruled extrusion returns
    ``None`` so #999 stays first-class. A generic
    degree-2 dish returns ``None`` so #1022 stays
    first-class. ``center`` is the Bezier midpoint.
    ``axis`` is the second-difference direction.
    ``major_dir`` is first-row first→last. ``span``
    is the max pole distance from the centre — the
    collapse size for an inward offset. Pure so the
    sandbox can pin the gate without OCC.
    """
    parsed = _oa._parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if len(parsed) != 3 or len(parsed[0]) != 3:
        return None
    if not _oa._poles_are_elliptic_paraboloid(parsed):
        return None
    d2u = _oa._bezier_constant_second_diff(parsed, along_u=True)
    axis = _oa._dir3(d2u)
    if axis is None:
        return None
    center = _oa._bezier22_eval(parsed, 0.5, 0.5)
    chord = tuple(parsed[0][-1][i] - parsed[0][0][i] for i in range(3))
    major_dir = _oa._dir3(chord)
    if major_dir is None:
        nxt = tuple(parsed[-1][0][i] - parsed[0][0][i] for i in range(3))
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
        'kind':      'elliptic_paraboloid',
        'center':    center,
        'axis':      axis,
        'major_dir': major_dir,
        'poles':     parsed,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def offset_elliptic_paraboloid_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an elliptic-paraboloid leftover.

    Wave 171: the offset of an elliptic paraboloid is
    not another elliptic paraboloid with grown poles.
    Do **not** invent grown poles. Identity is the basis
    leftover + leftover offset. A collapsed branch
    (``span + offset ≤ 0``) stays ``other``. Offset-0
    is the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. A
    bilinear saddle / revolution paraboloid / generic
    dish / plane / extrusion / hyperboloid / ellipsoid
    basis returns ``None`` so those paths stay
    first-class. Opposite slab planes never take this
    path. Pure so the sandbox can pin the gate without
    OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'elliptic_paraboloid':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    built = _oa.elliptic_paraboloid_attrs(basis.get('poles'), bbox)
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


def _elliptic_paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from an elliptic-paraboloid leftover, or ``None``.

    Wave 171: unwrap ``RectangularTrimmedSurface`` and
    classify a degree 2×2 elliptic paraboloid
    (BezierSurface or a single-span BSplineSurface of
    the same poles). A bilinear saddle stays on the
    #1077 path. A revolution paraboloid stays on the
    #1065 path. A planar patch stays on the #947 /
    #896 path. A ruled extrusion stays on the #999
    path. A generic degree-2 dish stays on the #1022
    path. Not a redo of OffsetBezierSurfaceLeftover
    (#1022), OffsetParaboloidLeftover (#1065), or
    OffsetHyperbolicParaboloidLeftover (#1077).
    """
    if geom is None:
        return None
    found = _oa._bezier_surface_identity(geom)
    if found is None:
        return None
    poles, _weights, du, dv = found
    if du != 2 or dv != 2:
        return None
    return _oa.elliptic_paraboloid_attrs(poles, bbox)


def _offset_elliptic_paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an elliptic-paraboloid leftover, or ``None``.

    Wave 171: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``elliptic_paraboloid``, then keep the leftover
    offset as an identity field. Do **not** invent
    grown poles — the offset of an elliptic paraboloid
    is not a grown elliptic paraboloid (plane-phantom
    0 / Decision 9 style: do not invent an analytic).
    A bilinear saddle stays on the #1077 path. A
    revolution paraboloid stays on the #1065 path. A
    planar patch stays on the #947 / #896 path. A
    ruled extrusion stays on the #999 path. A generic
    degree-2 dish stays on the #1022 path. A nested
    Offset wrap stays on the Wave 166 path. A
    collapsed branch stays ``other``. Opposite slab
    planes never take this path. Not a redo of
    OffsetHyperbolicParaboloidLeftover (#1077),
    OffsetEllipsoidLeftover (#1071),
    OffsetParaboloidLeftover (#1065),
    OffsetHyperboloidLeftover (#1059),
    OffsetNestedOffsetLeftover (#1053),
    OffsetLoftLeftover (#1047),
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedParabolaLeftover (#993), or
    OffsetExtrudedParabolaLeftover (#987).
    """
    if geom is None:
        return None
    peeled = _oa._peel_trimmed_surface(geom)
    offset_h = _oa._downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _oa._offset_basis_surface(offset_h)
        if basis is not None:
            leftover = _oa._elliptic_paraboloid_handle_as_analytic(basis, bbox)
            if (leftover is not None
                    and leftover.get('kind') == 'elliptic_paraboloid'):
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
                return _oa.offset_elliptic_paraboloid_attrs(
                    leftover, combined, bbox)
            if leftover is not None:
                return None
        return None
    # Sewn leftover write: degree-2 elliptic paraboloid,
    # no Offset wrap.
    return _oa._elliptic_paraboloid_handle_as_analytic(peeled, bbox)


def _elliptic_paraboloid_leftover_kind(geom, bbox=None):
    """Kind of an elliptic-paraboloid leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A degree 2×2
    elliptic paraboloid is ``elliptic_paraboloid`` —
    not a canal, pipe, bilinear saddle, or generic
    bezier dish. Canal / pipe Offset-iso sampling
    must not steal this leftover (laptop
    ``3dd75479``).
    """
    if geom is None:
        return None
    found = _oa._elliptic_paraboloid_handle_as_analytic(geom, bbox)
    if found is None:
        found = _oa._offset_elliptic_paraboloid_handle_as_analytic(geom, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind == 'elliptic_paraboloid':
        return kind
    return None


def offset_other_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an ``other`` leftover.

    Wave 178: the offset of an unclassified leftover
    (oblique circle extrusion, tilted-circle
    revolution) is not a grown analytic. Do **not**
    invent a kind. Identity is ``other`` + leftover
    offset + leftover fields (pull / circle). Face
    bbox is not identity — two RectangularTrimmed
    peels of one Offset wall disagree. Offset-0 is
    the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. A
    named leftover basis (plane / cylinder / cone /
    sphere / torus / curve leftovers / dishes /
    canal / pipe / loft / quadrics) returns ``None``
    so those paths stay first-class. Opposite slab
    planes never take this path. Pure so the sandbox
    can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'other':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = {'kind': 'other', 'offset': delta}
    for key in _oa._OTHER_LEFTOVER_IDENTITY_KEYS:
        if basis.get(key) is not None:
            out[key] = basis[key]
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out
