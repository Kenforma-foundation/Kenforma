"""Hyperbolic cone surface-attribute extraction helpers (extracted from occ_attrs)."""

from __future__ import annotations

import math

from kenforma.drawing.binding._occ_elliptic_cone import (
    _lines_meet,
    _point_on_line,
    _section_radii,
)
from kenforma.drawing.binding.occ_attrs import (
    _OFFSET_RADIUS_EPS_MM,
    _bezier_surface_identity,
    _bezier_surface_poles_are_extrusion,
    _bezier_surface_poles_are_planar,
    _dir3,
    _downcast_offset_surface,
    _offset_basis_surface,
    _offset_distance,
    _parse_bezier_surface_poles,
    _peel_trimmed_surface,
)


def _normalize_hyperbolic_cone_sections(poles):
    """Return two 3-pole sections (rulings along V), or ``None``."""
    if poles is None or len(poles) < 2 or len(poles[0]) < 2:
        return None
    n_v = len(poles)
    n_u = len(poles[0])
    if n_u == 3 and n_v == 2:
        return poles[0], poles[1]
    if n_u == 2 and n_v == 3:
        return (
            (poles[0][0], poles[1][0], poles[2][0]),
            (poles[0][1], poles[1][1], poles[2][1]),
        )
    return None

def _hyperbolic_cone_row_is_point(row, eps=1e-9):
    origin = row[0]
    return all(
        math.sqrt(sum((pt[i] - origin[i]) ** 2 for i in range(3))) <= eps
        for pt in row[1:])

def _poles_are_hyperbolic_cone(poles, eps=1e-9):
    """True when 3×2 / 2×3 poles are a hyperbolic-cone leftover.

    Concurrent rulings meet at one apex. The larger
    section is not circular — a circular cone stays
    on #944 / #913. The mid-pole sits *outside* the
    circular case (farther from the axis than the
    endpoints). The flattened complementary branch
    (r_mid < r_end) is the Wave 172 elliptic-cone
    leftover (#1089). Parallel rulings stay on the
    cylinder leftovers. A planar patch is not this
    leftover. Pure so the sandbox can pin the gate
    without OCC.
    """
    sections = _normalize_hyperbolic_cone_sections(poles)
    if sections is None:
        return False
    if _bezier_surface_poles_are_planar(poles, eps):
        return False
    # Concurrent rulings. Parallel rulings are the
    # cylinder leftovers (#1094 / #1100 / #1107).
    if _bezier_surface_poles_are_extrusion(poles, eps):
        return False
    row0, row1 = sections
    if _hyperbolic_cone_row_is_point(row0, eps) and (
            _hyperbolic_cone_row_is_point(row1, eps)):
        return False
    if _hyperbolic_cone_row_is_point(row1, eps):
        apex = row1[0]
    elif _hyperbolic_cone_row_is_point(row0, eps):
        apex = row0[0]
        row0, row1 = row1, row0
    else:
        apex = _lines_meet(row0[0], row1[0], row0[1], row1[1], eps)
        if apex is None:
            return False
        if not _point_on_line(apex, row0[2], row1[2], eps):
            return False
    larger = row0
    mid0 = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    mid1 = tuple(0.5 * (row1[0][k] + row1[-1][k]) for k in range(3))
    if math.sqrt(sum((mid1[i] - apex[i]) ** 2 for i in range(3))) > (
            math.sqrt(sum((mid0[i] - apex[i]) ** 2 for i in range(3)))):
        larger = row1
        mid0 = mid1
    axis = _dir3(tuple(mid0[i] - apex[i] for i in range(3)))
    if axis is None:
        return False
    radii = _section_radii(larger, apex, axis)
    if min(radii) <= eps:
        return False
    if max(radii) - min(radii) <= eps * max(1.0, max(radii)):
        return False
    # Mid-pole farther than the endpoints: hyperbolic.
    # Flattened (r_mid < r_end) stays on #1089.
    r_mid = radii[1]
    r_end = max(radii[0], radii[-1])
    if r_mid <= r_end + eps * max(1.0, r_mid):
        return False
    return True

def hyperbolic_cone_attrs(poles, bbox=None):
    """Identity dict for a hyperbolic-cone leftover, or ``None``.

    Wave 176: a degree 2×1 (3×2 poles) or 1×2 (2×3)
    ruled leftover whose rulings meet at one apex and
    whose section opens wider than a circle. Do
    **not** invent grown poles / semi-axes. A
    circular cone returns ``None`` so #944 / #913 stay
    first-class. A flattened elliptic cone returns
    ``None`` so #1089 stays first-class. A planar
    patch returns ``None`` so #947 / #896 stay
    first-class. A ruled extrusion returns ``None`` so
    #999 stays first-class. A bilinear saddle returns
    ``None`` so #1077 stays first-class. A degree-2
    elliptic paraboloid returns ``None`` so #1083
    stays first-class. A generic dish returns ``None``
    so #1022 stays first-class. ``center`` is the pole
    centroid. ``span`` is the max pole distance from
    the centre — the collapse size for an inward
    offset. Pure so the sandbox can pin the gate
    without OCC.
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if not _poles_are_hyperbolic_cone(parsed):
        return None
    sections = _normalize_hyperbolic_cone_sections(parsed)
    if sections is None:
        return None
    row0, row1 = sections
    if _hyperbolic_cone_row_is_point(row1):
        apex = row1[0]
    elif _hyperbolic_cone_row_is_point(row0):
        apex = row0[0]
        row0, row1 = row1, row0
    else:
        apex = _lines_meet(row0[0], row1[0], row0[1], row1[1])
        if apex is None:
            return None
    mid0 = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    mid1 = tuple(0.5 * (row1[0][k] + row1[-1][k]) for k in range(3))
    larger = row0
    if math.sqrt(sum((mid1[i] - apex[i]) ** 2 for i in range(3))) > (
            math.sqrt(sum((mid0[i] - apex[i]) ** 2 for i in range(3)))):
        larger = row1
        mid0 = mid1
    axis = _dir3(tuple(mid0[i] - apex[i] for i in range(3)))
    if axis is None:
        return None
    radii = _section_radii(larger, apex, axis)
    r_maj = max(radii)
    r_min = min(radii)
    chord = tuple(larger[-1][i] - larger[0][i] for i in range(3))
    major_dir = _dir3(chord)
    if major_dir is None:
        nxt = tuple(larger[1][i] - larger[0][i] for i in range(3))
        major_dir = _dir3(nxt)
    if major_dir is None:
        return None
    n_poles = sum(len(row) for row in parsed)
    center = tuple(
        sum(pt[k] for row in parsed for pt in row) / float(n_poles)
        for k in range(3))
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'hyperbolic_cone',
        'apex':      apex,
        'center':    center,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     r_maj,
        'minor':     r_min,
        'poles':     parsed,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_hyperbolic_cone_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a hyperbolic-cone leftover.

    Wave 176: the offset of a hyperbolic cone is not
    another hyperbolic cone with grown poles / semi-axes.
    Do **not** invent grown poles. Identity is the basis
    leftover + leftover offset. A collapsed branch
    (``span + offset ≤ 0``) stays ``other``. Offset-0
    is the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. A
    circular cone / elliptic cone / elliptic paraboloid
    / bilinear saddle / generic dish / plane / extrusion
    basis returns ``None`` so those paths stay
    first-class. Opposite slab planes never take this
    path. Pure so the sandbox can pin the gate without
    OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'hyperbolic_cone':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    built = hyperbolic_cone_attrs(basis.get('poles'), bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _hyperbolic_cone_handle_as_analytic(geom, bbox=None):
    """Attrs from a hyperbolic-cone leftover, or ``None``.

    Wave 176: unwrap ``RectangularTrimmedSurface`` and
    classify a degree 2×1 hyperbolic cone (BezierSurface
    or a single-span BSplineSurface of the same poles).
    A circular cone stays on the #944 / #913 path. A
    flattened elliptic cone stays on the #1089 path. A
    degree-2 elliptic paraboloid stays on the #1083
    path. A bilinear saddle stays on the #1077 path. A
    planar patch stays on the #947 / #896 path. A
    ruled extrusion stays on the #999 path. A generic
    dish stays on the #1022 path. Not a redo of
    OffsetConeLeftover (#944), OffsetCone (#913),
    OffsetEllipticConeLeftover (#1089),
    OffsetEllipticParaboloidLeftover (#1083), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    found = _bezier_surface_identity(geom)
    if found is None:
        return None
    poles, _weights, du, dv = found
    if not ((du == 2 and dv == 1) or (du == 1 and dv == 2)):
        return None
    return hyperbolic_cone_attrs(poles, bbox)

def _offset_hyperbolic_cone_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a hyperbolic-cone leftover, or ``None``.

    Wave 176: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``hyperbolic_cone``, then keep the leftover offset as
    an identity field. Do **not** invent grown poles /
    semi-axes — the offset of a hyperbolic cone is not
    a grown hyperbolic cone (plane-phantom 0 / Decision 9
    style: do not invent an analytic). A circular cone
    stays on the #944 / #913 path. An elliptic cone
    stays on the #1089 path. An elliptic paraboloid
    stays on the #1083 path. A nested Offset wrap stays
    on the Wave 166 path. A collapsed branch stays
    ``other``. Opposite slab planes never take this
    path. Not a redo of
    OffsetParabolicCylinderLeftover (#1107),
    OffsetHyperbolicCylinderLeftover (#1100),
    OffsetEllipticCylinderLeftover (#1094),
    OffsetEllipticConeLeftover (#1089),
    OffsetEllipticParaboloidLeftover (#1083),
    OffsetHyperbolicParaboloidLeftover (#1077),
    OffsetConeLeftover (#944), OffsetCone (#913), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            leftover = _hyperbolic_cone_handle_as_analytic(basis, bbox)
            if (leftover is not None
                    and leftover.get('kind') == 'hyperbolic_cone'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(leftover.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_hyperbolic_cone_attrs(
                    leftover, combined, bbox)
            if leftover is not None:
                return None
        return None
    # Sewn leftover write: degree 2×1 hyperbolic cone,
    # no Offset wrap.
    return _hyperbolic_cone_handle_as_analytic(peeled, bbox)

def _hyperbolic_cone_leftover_kind(geom, bbox=None):
    """Kind of a hyperbolic-cone leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A degree 2×1
    hyperbolic cone is ``hyperbolic_cone`` — not a
    canal, pipe, circular cone, elliptic cone, or
    generic bezier dish. Canal / pipe Offset-iso
    sampling must not steal this leftover (laptop
    ``3dd75479``).
    """
    if geom is None:
        return None
    found = _hyperbolic_cone_handle_as_analytic(geom, bbox)
    if found is None:
        found = _offset_hyperbolic_cone_handle_as_analytic(geom, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind == 'hyperbolic_cone':
        return kind
    return None
