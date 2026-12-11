"""Extracted helper module `_occ_r3_5` (Wave 6A monolith burn-down)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _bspline_curve_identity(curve):
    """``(poles, weights, degree, knots, mults)`` from a leftover bspline.

    Wave 159: a multi-span BSpline leftover. A leftover
    bezier that STEP stored as a single-span BSpline of
    the same poles (``n == degree + 1``) is the Wave
    157 / 158 leftover — leave it on that path. Extra
    knots grow the pole count — that is this leftover.
    Do not invent grown poles / knots.
    """
    from OCC.Core.GeomAbs import GeomAbs_BSplineCurve
    from OCC.Core.GeomAdaptor import GeomAdaptor_Curve

    curve = _oa._peel_trimmed_curve(curve)
    if curve is None:
        return None
    handle = None
    try:
        if (callable(getattr(curve, 'NbPoles', None))
                and 'BSpline' in type(curve).__name__):
            handle = curve
    except Exception:
        handle = None
    if handle is None:
        try:
            getter = getattr(curve, 'BSpline', None)
            if callable(getter):
                candidate = getter()
                if candidate is not None and 'BSpline' in type(
                        candidate).__name__:
                    handle = candidate
        except Exception:
            handle = None
    if handle is None:
        try:
            cadapt = GeomAdaptor_Curve(curve)
            kind = cadapt.GetType()
        except Exception:
            return None
        if kind != GeomAbs_BSplineCurve:
            return None
        getter = getattr(cadapt, 'BSpline', None)
        if not callable(getter):
            return None
        try:
            handle = getter()
        except Exception:
            return None
    if handle is None or 'BSpline' not in type(handle).__name__:
        return None
    try:
        n = int(handle.NbPoles())
        degree = int(handle.Degree())
        nk = int(handle.NbKnots())
    except Exception:
        return None
    if n < 3 or degree < 1 or nk < 2:
        return None
    # Single-span: poles == degree + 1. That is the
    # Wave 157 / 158 bezier leftover, not this slice.
    if n == degree + 1:
        return None
    poles = []
    weights = []
    for i in range(1, n + 1):
        try:
            pnt = handle.Pole(i)
            poles.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        except Exception:
            return None
        try:
            weights.append(float(handle.Weight(i)))
        except Exception:
            weights.append(1.0)
    knots = []
    mults = []
    for i in range(1, nk + 1):
        try:
            knots.append(float(handle.Knot(i)))
            mults.append(int(handle.Multiplicity(i)))
        except Exception:
            return None
    parsed_knots = _oa._parse_bspline_knots(knots)
    parsed_mults = _oa._parse_bspline_mults(mults, len(knots))
    if parsed_knots is None or parsed_mults is None:
        return None
    return (tuple(poles), tuple(weights), degree,
            parsed_knots, parsed_mults)


def _extruded_bspline_from_adaptor(surf, basis, bbox=None):
    """``extruded_bspline`` dict from an extrusion adaptor + bspline basis."""
    try:
        direction = surf.Direction()
    except Exception:
        return None
    return _oa._extruded_bspline_from_curve(basis, direction, bbox)


def _extruded_bspline_from_curve(curve, direction, bbox=None):
    """``extruded_bspline`` from an extrusion basis curve, or ``None``."""
    found = _oa._bspline_curve_identity(curve)
    if found is None:
        return None
    poles, weights, degree, knots, mults = found
    pull = _oa._dir3(direction)
    if pull is None:
        return None
    return _oa._extruded_bspline_attrs(
        poles, weights, degree, knots, mults, pull, bbox)


def _extruded_bspline_attrs(poles, weights, degree, knots, mults,
                            axis, bbox=None):
    """Identity dict for an extruded-bspline leftover, or ``None``.

    Pure once poles / weights / degree / knots / axis are
    in hand so the sandbox can pin the gate without OCC.
    Do **not** invent grown poles / knots. A single-span
    BSpline (``n == degree + 1``) is the Wave 157 bezier
    leftover — refuse it here. ``center`` is the first
    pole. ``major_dir`` is first→last in the profile
    plane. ``span`` is the max planar distance from the
    first pole — the collapse size for an inward offset.
    """
    parsed = _oa._parse_bezier_poles(poles)
    wts = _oa._parse_bezier_weights(weights, len(parsed) if parsed else 0)
    pull = _oa._dir3(axis)
    knot_vals = _oa._parse_bspline_knots(knots)
    try:
        deg = int(degree)
    except (TypeError, ValueError):
        return None
    if parsed is None or wts is None or pull is None or deg < 1:
        return None
    if knot_vals is None:
        return None
    mvals = _oa._parse_bspline_mults(mults, len(knot_vals))
    if mvals is None:
        return None
    if len(parsed) < 3 or len(parsed) != len(wts):
        return None
    if len(parsed) == deg + 1:
        return None
    if sum(mvals) != len(parsed) + deg + 1:
        return None
    center = parsed[0]
    chord = tuple(parsed[-1][i] - center[i] for i in range(3))
    along = sum(chord[i] * pull[i] for i in range(3))
    planar = tuple(chord[i] - along * pull[i] for i in range(3))
    major_dir = _oa._dir3(planar)
    if major_dir is None and len(parsed) > 2:
        nxt = tuple(parsed[1][i] - center[i] for i in range(3))
        along = sum(nxt[i] * pull[i] for i in range(3))
        planar = tuple(nxt[i] - along * pull[i] for i in range(3))
        major_dir = _oa._dir3(planar)
    if major_dir is None:
        return None
    span = 0.0
    for pole in parsed:
        delta = tuple(pole[i] - center[i] for i in range(3))
        along = sum(delta[i] * pull[i] for i in range(3))
        perp2 = sum((delta[i] - along * pull[i]) ** 2 for i in range(3))
        if perp2 > span * span:
            span = math.sqrt(perp2)
    if span <= 0.0:
        return None
    out = {
        'kind':           'extruded_bspline',
        'center':         center,
        'axis':           pull,
        'major_dir':      major_dir,
        'poles':          parsed,
        'weights':        wts,
        'degree':         deg,
        'knots':          knot_vals,
        'multiplicities': mvals,
        'span':           span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def _revolved_bspline_from_adaptor(surf, basis, bbox=None):
    """``revolved_bspline`` dict from a revolution adaptor + bspline basis."""
    axe = None
    for name in ('Axe', 'Axis'):
        getter = getattr(surf, name, None)
        if not callable(getter):
            continue
        try:
            axe = getter()
        except Exception:
            continue
        if axe is not None:
            break
    if axe is None:
        return None
    try:
        ax_loc = axe.Location()
        ax_dir = axe.Direction()
    except Exception:
        return None
    return _oa._revolved_bspline_from_curve(
        basis,
        (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        bbox,
    )


def _revolved_bspline_from_curve(curve, ax_loc, ax_dir, bbox=None):
    """``revolved_bspline`` from a revolution basis curve, or ``None``."""
    found = _oa._bspline_curve_identity(curve)
    if found is None:
        return None
    poles, weights, degree, knots, mults = found
    return _oa._revolved_bspline_attrs(
        poles, weights, degree, knots, mults, ax_dir, ax_loc, bbox)


def _revolved_bspline_attrs(poles, weights, degree, knots, mults,
                            axis, axis_point, bbox=None):
    """Identity dict for a revolved-bspline leftover, or ``None``.

    Pure once poles / weights / degree / knots / axis are
    in hand so the sandbox can pin the gate without OCC.
    Do **not** invent grown poles / knots. A single-span
    BSpline (``n == degree + 1``) is the Wave 157 / 158
    bezier leftover — refuse it here. ``center`` is the
    first pole. ``major_dir`` is first→last in the
    meridian (perp to the pull). ``span`` is the max
    planar distance from the first pole — the collapse
    size for an inward offset.
    """
    parsed = _oa._parse_bezier_poles(poles)
    wts = _oa._parse_bezier_weights(weights, len(parsed) if parsed else 0)
    pull = _oa._dir3(axis)
    knot_vals = _oa._parse_bspline_knots(knots)
    try:
        origin = tuple(float(c) for c in axis_point)
    except (TypeError, ValueError):
        origin = None
    try:
        deg = int(degree)
    except (TypeError, ValueError):
        return None
    if parsed is None or wts is None or pull is None or origin is None:
        return None
    if deg < 1 or len(origin) != 3:
        return None
    if knot_vals is None:
        return None
    mvals = _oa._parse_bspline_mults(mults, len(knot_vals))
    if mvals is None:
        return None
    if len(parsed) < 3 or len(parsed) != len(wts):
        return None
    if len(parsed) == deg + 1:
        return None
    if sum(mvals) != len(parsed) + deg + 1:
        return None
    center = parsed[0]
    chord = tuple(parsed[-1][i] - center[i] for i in range(3))
    along = sum(chord[i] * pull[i] for i in range(3))
    planar = tuple(chord[i] - along * pull[i] for i in range(3))
    major_dir = _oa._dir3(planar)
    if major_dir is None and len(parsed) > 2:
        nxt = tuple(parsed[1][i] - center[i] for i in range(3))
        along = sum(nxt[i] * pull[i] for i in range(3))
        planar = tuple(nxt[i] - along * pull[i] for i in range(3))
        major_dir = _oa._dir3(planar)
    if major_dir is None:
        radial = tuple(center[i] - origin[i] for i in range(3))
        along = sum(radial[i] * pull[i] for i in range(3))
        planar = tuple(radial[i] - along * pull[i] for i in range(3))
        major_dir = _oa._dir3(planar)
    if major_dir is None:
        return None
    span = 0.0
    for pole in parsed:
        delta = tuple(pole[i] - center[i] for i in range(3))
        along = sum(delta[i] * pull[i] for i in range(3))
        perp2 = sum((delta[i] - along * pull[i]) ** 2 for i in range(3))
        if perp2 > span * span:
            span = math.sqrt(perp2)
    if span <= 0.0:
        return None
    out = {
        'kind':           'revolved_bspline',
        'center':         center,
        'axis':           pull,
        'axis_point':     origin,
        'major_dir':      major_dir,
        'poles':          parsed,
        'weights':        wts,
        'degree':         deg,
        'knots':          knot_vals,
        'multiplicities': mvals,
        'span':           span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out
