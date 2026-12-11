"""Extracted helper module `_occ_r3_4` (Wave 6A monolith burn-down)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _bezier_curve_identity(curve):
    """``(poles, weights, degree)`` from a leftover bezier, or ``None``.

    Wave 157 laptop ``4fe45923``: STEP of a leftover bezier
    commonly stores a single-span BSpline of the **same**
    poles. That is this leftover, not a grown bezier. A
    multi-span BSpline is not this leftover and stays
    ``other``.
    """
    from OCC.Core.GeomAbs import GeomAbs_BezierCurve, GeomAbs_BSplineCurve
    from OCC.Core.GeomAdaptor import GeomAdaptor_Curve

    curve = _oa._peel_trimmed_curve(curve)
    if curve is None:
        return None
    handle = None
    try:
        if callable(getattr(curve, 'NbPoles', None)) and (
                'Bezier' in type(curve).__name__
                or 'BSpline' in type(curve).__name__):
            handle = curve
    except Exception:
        handle = None
    if handle is None:
        for getter_name in ('Bezier', 'BSpline'):
            try:
                getter = getattr(curve, getter_name, None)
                if callable(getter):
                    candidate = getter()
                    if candidate is not None:
                        handle = candidate
                        break
            except Exception:
                continue
    if handle is None:
        try:
            cadapt = GeomAdaptor_Curve(curve)
            kind = cadapt.GetType()
        except Exception:
            return None
        if kind == GeomAbs_BezierCurve:
            getter = getattr(cadapt, 'Bezier', None)
        elif kind == GeomAbs_BSplineCurve:
            getter = getattr(cadapt, 'BSpline', None)
        else:
            return None
        if not callable(getter):
            return None
        try:
            handle = getter()
        except Exception:
            return None
    if handle is None:
        return None
    try:
        n = int(handle.NbPoles())
        degree = int(handle.Degree())
    except Exception:
        return None
    if n < 2 or degree < 1:
        return None
    # A leftover bezier that STEP stored as BSpline is
    # single-span: poles == degree + 1. Extra knots grow
    # the pole count — that is not this leftover.
    name = type(handle).__name__
    if 'BSpline' in name and n != degree + 1:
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
    return tuple(poles), tuple(weights), degree


def _extruded_bezier_from_curve(curve, direction, bbox=None):
    """``extruded_bezier`` from an extrusion basis curve, or ``None``."""
    found = _oa._bezier_curve_identity(curve)
    if found is None:
        return None
    poles, weights, degree = found
    pull = _oa._dir3(direction)
    if pull is None:
        return None
    return _oa._extruded_bezier_attrs(poles, weights, degree, pull, bbox)


def _extruded_bezier_attrs(poles, weights, degree, axis, bbox=None):
    """Identity dict for an extruded-bezier leftover, or ``None``.

    Pure once poles / weights / degree / axis are in hand so
    the sandbox can pin the gate without OCC. Do **not**
    invent grown poles. ``center`` is the first pole
    (station analog). ``major_dir`` is first→last in the
    profile plane. ``span`` is the max planar distance from
    the first pole — the collapse size for an inward offset.
    """
    parsed = _oa._parse_bezier_poles(poles)
    wts = _oa._parse_bezier_weights(weights, len(parsed) if parsed else 0)
    pull = _oa._dir3(axis)
    try:
        deg = int(degree)
    except (TypeError, ValueError):
        return None
    if parsed is None or wts is None or pull is None or deg < 1:
        return None
    if len(parsed) < 2 or len(parsed) != len(wts):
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
        'kind':      'extruded_bezier',
        'center':    center,
        'axis':      pull,
        'major_dir': major_dir,
        'poles':     parsed,
        'weights':   wts,
        'degree':    deg,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def _revolved_bezier_from_adaptor(surf, basis, bbox=None):
    """``revolved_bezier`` dict from a revolution adaptor + bezier basis."""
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
    return _oa._revolved_bezier_from_curve(
        basis,
        (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        bbox,
    )


def _revolved_bezier_from_curve(curve, ax_loc, ax_dir, bbox=None):
    """``revolved_bezier`` from a revolution basis curve, or ``None``."""
    found = _oa._bezier_curve_identity(curve)
    if found is None:
        return None
    poles, weights, degree = found
    return _oa._revolved_bezier_attrs(
        poles, weights, degree, ax_dir, ax_loc, bbox)


def _revolved_bezier_attrs(poles, weights, degree, axis, axis_point,
                           bbox=None):
    """Identity dict for a revolved-bezier leftover, or ``None``.

    Pure once poles / weights / degree / axis are in hand so
    the sandbox can pin the gate without OCC. Do **not**
    invent grown poles. ``center`` is the first pole
    (station analog). ``major_dir`` is first→last in the
    meridian (perp to the pull). ``span`` is the max
    planar distance from the first pole — the collapse
    size for an inward offset. STEP may store the leftover
    bezier as a single-span BSpline of the same poles
    (Wave 157 laptop ``4fe45923``); that is this leftover.
    """
    parsed = _oa._parse_bezier_poles(poles)
    wts = _oa._parse_bezier_weights(weights, len(parsed) if parsed else 0)
    pull = _oa._dir3(axis)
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
    if len(parsed) < 2 or len(parsed) != len(wts):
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
        'kind':       'revolved_bezier',
        'center':     center,
        'axis':       pull,
        'axis_point': origin,
        'major_dir':  major_dir,
        'poles':      parsed,
        'weights':    wts,
        'degree':     deg,
        'span':       span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def _parse_bezier_poles(poles):
    """Tuple of XYZ poles, or ``None``."""
    if poles is None:
        return None
    try:
        out = []
        for pole in poles:
            pt = tuple(float(c) for c in pole)
            if len(pt) != 3:
                return None
            out.append(pt)
    except (TypeError, ValueError):
        return None
    if len(out) < 2:
        return None
    return tuple(out)


def _parse_bezier_weights(weights, n):
    """Tuple of ``n`` weights (default 1), or ``None``."""
    if n < 2:
        return None
    if weights is None:
        return tuple(1.0 for _ in range(n))
    try:
        out = tuple(float(w) for w in weights)
    except (TypeError, ValueError):
        return None
    if len(out) != n:
        return None
    if any(w <= 0.0 for w in out):
        return None
    return out


def _parse_bspline_knots(knots):
    """Tuple of strictly non-decreasing knots, or ``None``."""
    if knots is None:
        return None
    try:
        out = tuple(float(k) for k in knots)
    except (TypeError, ValueError):
        return None
    if len(out) < 2:
        return None
    if any(out[i] < out[i - 1] for i in range(1, len(out))):
        return None
    return out


def _parse_bspline_mults(mults, n_knots):
    """Tuple of ``n_knots`` positive multiplicities, or ``None``."""
    if n_knots < 2:
        return None
    if mults is None:
        return None
    try:
        out = tuple(int(m) for m in mults)
    except (TypeError, ValueError):
        return None
    if len(out) != n_knots:
        return None
    if any(m < 1 for m in out):
        return None
    return out
