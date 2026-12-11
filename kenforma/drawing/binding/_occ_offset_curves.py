"""Extracted OCC surface attribute helpers (_occ_offset_curves)."""

from __future__ import annotations


from kenforma.drawing.binding import occ_attrs as _oa


def offset_revolved_parabola_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a revolved-parabola leftover.

    Wave 156: the offset of a revolved parabola is the
    revolution of the offset curve, not another revolved
    parabola. Do **not** invent a grown focal. Identity
    is the basis parabola + axis + leftover offset. A
    collapsed branch (``focal + offset ≤ 0``) stays
    ``other``. A non-parabola basis returns ``None`` so
    the five analytics stay on :func:`offset_analytic_attrs`
    and an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. An extruded-
    parabola leftover stays on
    :func:`offset_extruded_parabola_attrs`. Opposite
    meridian / slab planes never take this path. Pure so
    the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'revolved_parabola':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _oa._dir3(basis.get('axis'))
    major_dir = _oa._dir3(basis.get('major_dir'))
    center = basis.get('center')
    axis_point = basis.get('axis_point')
    focal = basis.get('focal')
    if axis is None or major_dir is None or center is None:
        return None
    if focal is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        foc = float(focal)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or foc <= 0.0:
        return None
    if foc + delta <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    if axis_point is None:
        origin = loc
    else:
        try:
            origin = tuple(float(c) for c in axis_point)
        except (TypeError, ValueError):
            return None
        if len(origin) != 3:
            return None
    out = {
        'kind':       'revolved_parabola',
        'center':     loc,
        'axis':       axis,
        'axis_point': origin,
        'major_dir':  major_dir,
        'focal':      foc,
        'offset':     delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out


def offset_extruded_bezier_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an extruded-bezier leftover.

    Wave 157: the offset of a bezier cylinder is the
    extrusion of the offset curve, not another bezier.
    Do **not** invent grown poles. Identity is the
    basis bezier + pull + leftover offset. A collapsed
    branch (``span + offset ≤ 0``) stays ``other``. A
    non-bezier basis returns ``None`` so the five
    analytics stay on :func:`offset_analytic_attrs` and
    an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. A parabola
    leftover stays on
    :func:`offset_extruded_parabola_attrs` /
    :func:`offset_revolved_parabola_attrs`. A
    revolved-bezier leftover stays on
    :func:`offset_revolved_bezier_attrs`. Opposite
    slab planes never take this path. Pure so the
    sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'extruded_bezier':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _oa._dir3(basis.get('axis'))
    poles = _oa._parse_bezier_poles(basis.get('poles'))
    if axis is None or poles is None:
        return None
    weights = _oa._parse_bezier_weights(basis.get('weights'), len(poles))
    try:
        degree = int(basis.get('degree'))
    except (TypeError, ValueError):
        return None
    if weights is None or degree < 1:
        return None
    built = _oa._extruded_bezier_attrs(poles, weights, degree, axis, bbox)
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


def offset_revolved_bezier_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a revolved-bezier leftover.

    Wave 158: the offset of a revolved bezier is the
    revolution of the offset curve, not another revolved
    bezier. Do **not** invent grown poles. Identity is
    the basis bezier + axis + leftover offset. A
    collapsed branch (``span + offset ≤ 0``) stays
    ``other``. A leftover bezier that STEP stored as a
    single-span BSpline of the same poles is this
    leftover (Wave 157 laptop ``4fe45923``). A
    non-bezier basis returns ``None`` so the five
    analytics stay on :func:`offset_analytic_attrs` and
    an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. A parabola
    leftover stays on
    :func:`offset_extruded_parabola_attrs` /
    :func:`offset_revolved_parabola_attrs`. An
    extruded-bezier leftover stays on
    :func:`offset_extruded_bezier_attrs`. Opposite
    meridian / slab planes never take this path. Pure
    so the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'revolved_bezier':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _oa._dir3(basis.get('axis'))
    poles = _oa._parse_bezier_poles(basis.get('poles'))
    if axis is None or poles is None:
        return None
    weights = _oa._parse_bezier_weights(basis.get('weights'), len(poles))
    try:
        degree = int(basis.get('degree'))
    except (TypeError, ValueError):
        return None
    axis_point = basis.get('axis_point')
    if axis_point is None:
        axis_point = basis.get('center')
    if weights is None or degree < 1:
        return None
    built = _oa._revolved_bezier_attrs(
        poles, weights, degree, axis, axis_point, bbox)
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


def offset_extruded_bspline_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an extruded-bspline leftover.

    Wave 159: the offset of a bspline cylinder is the
    extrusion of the offset curve, not another bspline.
    Do **not** invent grown poles / knots. Identity is
    the basis bspline + pull + leftover offset. A
    collapsed branch (``span + offset ≤ 0``) stays
    ``other``. A single-span BSpline (``n == degree + 1``)
    is the Wave 157 bezier leftover — refuse it here.
    A non-bspline basis returns ``None`` so the five
    analytics stay on :func:`offset_analytic_attrs` and
    an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. A parabola
    leftover stays on
    :func:`offset_extruded_parabola_attrs` /
    :func:`offset_revolved_parabola_attrs`. A
    bezier     leftover stays on
    :func:`offset_extruded_bezier_attrs` /
    :func:`offset_revolved_bezier_attrs`. A
    revolved-bspline leftover stays on
    :func:`offset_revolved_bspline_attrs`. Opposite
    slab planes never take this path. Pure so the
    sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'extruded_bspline':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _oa._dir3(basis.get('axis'))
    poles = _oa._parse_bezier_poles(basis.get('poles'))
    if axis is None or poles is None:
        return None
    weights = _oa._parse_bezier_weights(basis.get('weights'), len(poles))
    knots = _oa._parse_bspline_knots(basis.get('knots'))
    try:
        degree = int(basis.get('degree'))
    except (TypeError, ValueError):
        return None
    if weights is None or knots is None or degree < 1:
        return None
    mults = _oa._parse_bspline_mults(basis.get('multiplicities'), len(knots))
    if mults is None:
        return None
    built = _oa._extruded_bspline_attrs(
        poles, weights, degree, knots, mults, axis, bbox)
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


def offset_revolved_bspline_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a revolved-bspline leftover.

    Wave 160: the offset of a revolved bspline is the
    revolution of the offset curve, not another revolved
    bspline. Do **not** invent grown poles / knots.
    Identity is the basis bspline + axis + leftover
    offset. A collapsed branch (``span + offset ≤ 0``)
    stays ``other``. A single-span BSpline
    (``n == degree + 1``) is the Wave 157 / 158 bezier
    leftover — refuse it here. A leftover bezier that
    STEP stored as a single-span BSpline of the same
    poles is that leftover (Wave 157 laptop
    ``4fe45923``). A non-bspline basis returns ``None``
    so the five analytics stay on
    :func:`offset_analytic_attrs` and an ellipse leftover
    stays on :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. A parabola
    leftover stays on
    :func:`offset_extruded_parabola_attrs` /
    :func:`offset_revolved_parabola_attrs`. A
    bezier leftover stays on
    :func:`offset_extruded_bezier_attrs` /
    :func:`offset_revolved_bezier_attrs`. An
    extruded-bspline leftover stays on
    :func:`offset_extruded_bspline_attrs`. Opposite
    meridian / slab planes never take this path. Pure
    so the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'revolved_bspline':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _oa._dir3(basis.get('axis'))
    poles = _oa._parse_bezier_poles(basis.get('poles'))
    if axis is None or poles is None:
        return None
    weights = _oa._parse_bezier_weights(basis.get('weights'), len(poles))
    knots = _oa._parse_bspline_knots(basis.get('knots'))
    try:
        degree = int(basis.get('degree'))
    except (TypeError, ValueError):
        return None
    axis_point = basis.get('axis_point')
    if axis_point is None:
        axis_point = basis.get('center')
    if weights is None or knots is None or degree < 1:
        return None
    mults = _oa._parse_bspline_mults(basis.get('multiplicities'), len(knots))
    if mults is None:
        return None
    built = _oa._revolved_bspline_attrs(
        poles, weights, degree, knots, mults, axis, axis_point, bbox)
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
