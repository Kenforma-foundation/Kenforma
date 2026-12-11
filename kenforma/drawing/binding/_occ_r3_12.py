"""Extracted helper module `_occ_r3_12` (Wave 6A monolith burn-down)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _parab_symmetry_dir(parab):
    """Axis-of-symmetry direction of a ``gp_Parab``, or ``None``."""
    if parab is None:
        return None
    getter = getattr(parab, 'Axis', None)
    if callable(getter):
        try:
            ax = getter()
            d = ax.Direction()
            return (float(d.X()), float(d.Y()), float(d.Z()))
        except Exception:
            pass
    pos = getattr(parab, 'Position', None)
    if callable(pos):
        try:
            ax2 = pos()
            d = ax2.Direction()
            return (float(d.X()), float(d.Y()), float(d.Z()))
        except Exception:
            pass
    return None


def parabola_revolution_paraboloid_attrs(vertex, parab_axis, revolute_point,
                                         revolute_dir, focal, bbox=None):
    """Paraboloid attrs when an on-axis parabola is revolved.

    Vertex on the pull and symmetry // the pull is a
    circular paraboloid of revolution. An off-axis
    parabola is ``revolved_parabola`` — leave it on
    :func:`_revolved_parabola_attrs` / #993. A symmetry
    axis that is not parallel to the pull stays on
    that path. A collapsed / missing focal returns
    ``None``. Opposite slab planes never take this
    path. Pure so the sandbox can pin the gate
    without OCC.
    """
    axis = _oa._dir3(revolute_dir)
    symmetry = _oa._dir3(parab_axis)
    if (axis is None or symmetry is None or vertex is None
            or revolute_point is None or focal is None):
        return None
    try:
        foc = float(focal)
        loc = tuple(float(c) for c in vertex)
        origin = tuple(float(c) for c in revolute_point)
    except (TypeError, ValueError):
        return None
    if foc <= _oa._OFFSET_RADIUS_EPS_MM or len(loc) != 3 or len(origin) != 3:
        return None
    align = abs(sum(symmetry[i] * axis[i] for i in range(3)))
    if abs(align - 1.0) > _oa._LINE_REVOLUTION_AXIS_TOL:
        return None
    delta = tuple(loc[i] - origin[i] for i in range(3))
    cr = _oa._cross3(delta, axis)
    dist = math.sqrt(sum(c * c for c in cr))
    if dist > _oa._LINE_REVOLUTION_LENGTH_TOL:
        return None
    along = sum(delta[i] * axis[i] for i in range(3))
    point = tuple(origin[i] + along * axis[i] for i in range(3))
    out = {
        'kind':  'paraboloid',
        'point': point,
        'axis':  axis,
        'focal': foc,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def offset_paraboloid_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a paraboloid leftover.

    Wave 168: the offset of a paraboloid is not another
    paraboloid with a grown focal. Do **not** invent a
    grown focal. Identity is the basis paraboloid +
    leftover offset. A collapsed branch
    (``focal + offset ≤ 0``) stays ``other``. An
    off-axis revolved-parabola basis returns ``None``
    so #993 stays first-class. A hyperboloid /
    cylinder / cone basis returns ``None`` so those
    paths stay first-class. Opposite slab planes
    never take this path. Pure so the sandbox can
    pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'paraboloid':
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
    axis = _oa._dir3(basis.get('axis'))
    if axis is None or basis.get('point') is None:
        return None
    try:
        loc = tuple(float(c) for c in basis['point'])
        foc = float(basis['focal'])
    except (TypeError, ValueError, KeyError):
        return None
    if len(loc) != 3 or foc <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if foc + delta <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':   'paraboloid',
        'point':  loc,
        'axis':   axis,
        'focal':  foc,
        'offset': delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out


def _paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from a paraboloid leftover, or ``None``.

    Wave 168: unwrap ``RectangularTrimmedSurface`` and
    classify a SurfaceOfRevolution of an on-axis
    parabola. An off-axis parabola stays on the
    #993 leftover. A line-revolution leftover stays
    on the cylinder / cone / hyperboloid path. Not
    a redo of OffsetRevolvedParabolaLeftover (#993)
    or OffsetExtrudedParabolaLeftover (#987).
    """
    if geom is None:
        return None
    found = _oa._geom_revolution_handle_as_analytic(geom, bbox)
    if found is None or found.get('kind') != 'paraboloid':
        return None
    return found


def _offset_paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a paraboloid leftover, or ``None``.

    Wave 168: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the revolution
    basis as ``paraboloid``, then keep the leftover
    offset as an identity field. Do **not** invent a
    grown focal — the offset of a paraboloid is not
    a grown paraboloid (plane-phantom 0 / Decision 9
    style: do not invent an analytic). An off-axis
    parabola leftover stays on the #993 path. A
    line-revolution leftover that is a cylinder,
    cone, or hyperboloid stays on the #922 / #944 /
    #956 / #1059 path. A revolved-hyperbola leftover
    stays on the #978 path. An extruded-parabola
    leftover stays on the #987 path. A nested Offset
    wrap stays on the Wave 166 path. A collapsed
    branch stays ``other``. Opposite slab planes
    never take this path. Not a redo of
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
            para = _oa._paraboloid_handle_as_analytic(basis, bbox)
            if para is not None and para.get('kind') == 'paraboloid':
                delta = _oa._offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(para.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _oa._OFFSET_RADIUS_EPS_MM:
                    return None
                return _oa.offset_paraboloid_attrs(para, combined, bbox)
            # Off-axis / line-revolution leftovers stay first-class.
            if para is not None:
                return None
        return None
    # Sewn leftover write: revolution of an on-axis
    # parabola, no Offset wrap. Fillet-survival identity.
    return _oa._paraboloid_handle_as_analytic(peeled, bbox)


def _parabola_revolution_leftover_kind(geom, bbox=None):
    """Kind of a parabola-revolution leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A SurfaceOfRevolution
    of a parabola is a paraboloid (on-axis, Wave 168) or
    revolved_parabola (off-axis, #993) — not a canal or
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
    if kind in ('paraboloid', 'revolved_parabola'):
        return kind
    return None


def ellipse_revolution_ellipsoid_attrs(center, major_dir, minor_dir,
                                       revolute_point, revolute_dir,
                                       major, minor, bbox=None):
    """Ellipsoid attrs when an on-axis ellipse is revolved.

    Centre on the pull and major or minor // the pull is
    an ellipsoid of revolution. An off-axis ellipse is
    ``revolved_ellipse`` — leave it on
    :func:`_revolved_ellipse_attrs` / #967. A tilted
    ellipse (neither axis // the pull) stays on that
    path. A collapsed / missing semi-axis returns
    ``None``. Opposite slab planes never take this
    path. Pure so the sandbox can pin the gate
    without OCC.
    """
    axis = _oa._dir3(revolute_dir)
    major_u = _oa._dir3(major_dir)
    minor_u = _oa._dir3(minor_dir)
    if (axis is None or major_u is None or center is None
            or revolute_point is None or major is None or minor is None):
        return None
    try:
        r_maj = float(major)
        r_min = float(minor)
        loc = tuple(float(c) for c in center)
        origin = tuple(float(c) for c in revolute_point)
    except (TypeError, ValueError):
        return None
    if (r_maj <= _oa._OFFSET_RADIUS_EPS_MM or r_min <= _oa._OFFSET_RADIUS_EPS_MM
            or len(loc) != 3 or len(origin) != 3):
        return None
    major_align = abs(sum(major_u[i] * axis[i] for i in range(3)))
    minor_align = 0.0
    if minor_u is not None:
        minor_align = abs(sum(minor_u[i] * axis[i] for i in range(3)))
    axial = (abs(major_align - 1.0) <= _oa._LINE_REVOLUTION_AXIS_TOL
             or abs(minor_align - 1.0) <= _oa._LINE_REVOLUTION_AXIS_TOL)
    if not axial:
        return None
    delta = tuple(loc[i] - origin[i] for i in range(3))
    cr = _oa._cross3(delta, axis)
    dist = math.sqrt(sum(c * c for c in cr))
    if dist > _oa._LINE_REVOLUTION_LENGTH_TOL:
        return None
    along = sum(delta[i] * axis[i] for i in range(3))
    point = tuple(origin[i] + along * axis[i] for i in range(3))
    out = {
        'kind':      'ellipsoid',
        'center':    point,
        'axis':      axis,
        'major_dir': major_u,
        'major':     r_maj,
        'minor':     r_min,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def offset_ellipsoid_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an ellipsoid leftover.

    Wave 169: the offset of an ellipsoid is not another
    ellipsoid with grown major / minor. Do **not** invent
    grown semi-axes. Identity is the basis ellipsoid +
    leftover offset. A collapsed branch
    (``min(major, minor) + offset ≤ 0``) stays ``other``.
    An off-axis revolved-ellipse basis returns ``None``
    so #967 stays first-class. A paraboloid /
    hyperboloid / cylinder / cone basis returns ``None``
    so those paths stay first-class. Opposite slab
    planes never take this path. Pure so the sandbox
    can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'ellipsoid':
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
    axis = _oa._dir3(basis.get('axis'))
    major_dir = _oa._dir3(basis.get('major_dir'))
    if axis is None or basis.get('center') is None:
        return None
    if major_dir is None:
        return None
    try:
        loc = tuple(float(c) for c in basis['center'])
        r_maj = float(basis['major'])
        r_min = float(basis['minor'])
    except (TypeError, ValueError, KeyError):
        return None
    if (len(loc) != 3 or r_maj <= _oa._OFFSET_RADIUS_EPS_MM
            or r_min <= _oa._OFFSET_RADIUS_EPS_MM):
        return None
    if min(r_maj, r_min) + delta <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'ellipsoid',
        'center':    loc,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     r_maj,
        'minor':     r_min,
        'offset':    delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out
