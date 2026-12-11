"""Extracted OCC surface attribute helpers (_occ_offset_conics)."""

from __future__ import annotations


from kenforma.drawing.binding import occ_attrs as _oa


def offset_extruded_ellipse_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an extruded-ellipse leftover.

    Wave 151: the offset of an elliptical cylinder is the
    extrusion of the offset curve, not another ellipse.
    Do **not** invent grown major / minor. Identity is the
    basis oval + pull + leftover offset. A collapsed oval
    (``min(major, minor) + offset ≤ 0``) stays ``other``.
    A non-ellipse basis returns ``None`` so the five
    analytics stay on :func:`offset_analytic_attrs`. Opposite
    slab planes never take this path. Pure so the sandbox
    can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'extruded_ellipse':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _oa._dir3(basis.get('axis'))
    major_dir = _oa._dir3(basis.get('major_dir'))
    center = basis.get('center')
    major = basis.get('major')
    minor = basis.get('minor')
    if axis is None or major_dir is None or center is None:
        return None
    if major is None or minor is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        r_maj = float(major)
        r_min = float(minor)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or r_maj <= 0.0 or r_min <= 0.0:
        return None
    if min(r_maj, r_min) + delta <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'extruded_ellipse',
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


def offset_revolved_ellipse_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a revolved-ellipse leftover.

    Wave 152: the offset of a revolved ellipse is the
    revolution of the offset curve, not another revolved
    ellipse. Do **not** invent grown major / minor.
    Identity is the basis oval + axis + leftover offset.
    A collapsed oval (``min(major, minor) + offset ≤ 0``)
    stays ``other``. A non-ellipse basis returns ``None``
    so the five analytics stay on :func:`offset_analytic_attrs`
    and an extruded-ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs`. Opposite
    meridian / slab planes never take this path. Pure so
    the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'revolved_ellipse':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _oa._dir3(basis.get('axis'))
    major_dir = _oa._dir3(basis.get('major_dir'))
    center = basis.get('center')
    axis_point = basis.get('axis_point')
    major = basis.get('major')
    minor = basis.get('minor')
    if axis is None or major_dir is None or center is None:
        return None
    if major is None or minor is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        r_maj = float(major)
        r_min = float(minor)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or r_maj <= 0.0 or r_min <= 0.0:
        return None
    if min(r_maj, r_min) + delta <= _oa._OFFSET_RADIUS_EPS_MM:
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
        'kind':       'revolved_ellipse',
        'center':     loc,
        'axis':       axis,
        'axis_point': origin,
        'major_dir':  major_dir,
        'major':      r_maj,
        'minor':      r_min,
        'offset':     delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out


def offset_extruded_hyperbola_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an extruded-hyperbola leftover.

    Wave 153: the offset of a hyperbolic cylinder is the
    extrusion of the offset curve, not another hyperbola.
    Do **not** invent grown major / minor. Identity is the
    basis hyperbola + pull + leftover offset. A collapsed
    branch (``min(major, minor) + offset ≤ 0``) stays
    ``other``. A non-hyperbola basis returns ``None`` so
    the five analytics stay on :func:`offset_analytic_attrs`
    and an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. Opposite slab
    planes never take this path. Pure so the sandbox can
    pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'extruded_hyperbola':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _oa._dir3(basis.get('axis'))
    major_dir = _oa._dir3(basis.get('major_dir'))
    center = basis.get('center')
    major = basis.get('major')
    minor = basis.get('minor')
    if axis is None or major_dir is None or center is None:
        return None
    if major is None or minor is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        r_maj = float(major)
        r_min = float(minor)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or r_maj <= 0.0 or r_min <= 0.0:
        return None
    if min(r_maj, r_min) + delta <= _oa._OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'extruded_hyperbola',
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


def offset_revolved_hyperbola_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a revolved-hyperbola leftover.

    Wave 154: the offset of a revolved hyperbola is the
    revolution of the offset curve, not another revolved
    hyperbola. Do **not** invent grown major / minor.
    Identity is the basis hyperbola + axis + leftover offset.
    A collapsed branch (``min(major, minor) + offset ≤ 0``)
    stays ``other``. A non-hyperbola basis returns ``None``
    so the five analytics stay on :func:`offset_analytic_attrs`
    and an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. An extruded-
    hyperbola leftover stays on
    :func:`offset_extruded_hyperbola_attrs`. Opposite
    meridian / slab planes never take this path. Pure so
    the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'revolved_hyperbola':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _oa._dir3(basis.get('axis'))
    major_dir = _oa._dir3(basis.get('major_dir'))
    center = basis.get('center')
    axis_point = basis.get('axis_point')
    major = basis.get('major')
    minor = basis.get('minor')
    if axis is None or major_dir is None or center is None:
        return None
    if major is None or minor is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        r_maj = float(major)
        r_min = float(minor)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or r_maj <= 0.0 or r_min <= 0.0:
        return None
    if min(r_maj, r_min) + delta <= _oa._OFFSET_RADIUS_EPS_MM:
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
        'kind':       'revolved_hyperbola',
        'center':     loc,
        'axis':       axis,
        'axis_point': origin,
        'major_dir':  major_dir,
        'major':      r_maj,
        'minor':      r_min,
        'offset':     delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out


def offset_extruded_parabola_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an extruded-parabola leftover.

    Wave 155: the offset of a parabolic cylinder is the
    extrusion of the offset curve, not another parabola.
    Do **not** invent a grown focal. Identity is the
    basis parabola + pull + leftover offset. A collapsed
    branch (``focal + offset ≤ 0``) stays ``other``. A
    non-parabola basis returns ``None`` so the five
    analytics stay on :func:`offset_analytic_attrs` and
    an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. Opposite
    slab planes never take this path. Pure so the
    sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'extruded_parabola':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _oa._dir3(basis.get('axis'))
    major_dir = _oa._dir3(basis.get('major_dir'))
    center = basis.get('center')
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
    out = {
        'kind':      'extruded_parabola',
        'center':    loc,
        'axis':      axis,
        'major_dir': major_dir,
        'focal':     foc,
        'offset':    delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out
