"""Extracted helper module `_occ_r3_1` (Wave 6A monolith burn-down)."""

from __future__ import annotations

import math

from kenforma.drawing.binding import occ_attrs as _oa


def _surface_and_location(occ_face):
    """The un-located surface handle and the location that places it.

    Identity of the surface is ``int(handle.this)`` — the pointer
    ``BRep_Tool`` hands back, not the cylinder's radius or any
    other value. The location is the composed ``TopLoc_Location``
    written by ``BRep_Tool.Surface(face, loc)``. One argument
    ``Surface(face)`` is a new located copy on every call when
    that location is not identity, and its pointer cannot be a
    memo key.
    """
    # Imports stay inside the try. The nest-loop tests install a
    # stand-in OCC that has no TopLoc and a one-argument Surface.
    # A failure here leaves the face uncached; the uncached read
    # still runs.
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.TopLoc import TopLoc_Location

        loc = TopLoc_Location()
        surf = BRep_Tool.Surface(occ_face, loc)
    except Exception:
        return None, None
    if surf is None:
        return None, None
    try:
        if surf.IsNull():
            return None, None
    except Exception:
        pass
    try:
        int(surf.this)
    except Exception:
        return None, None
    return surf, loc


def _occ_face_attrs_cache_key(occ_face, surf, loc):
    try:
        from kenforma.geometry.located import location_fingerprint

        return (
            int(occ_face.TShape().this),
            location_fingerprint(loc),
            int(occ_face.Orientation()),
            int(surf.this),
        )
    except Exception:
        return None


def _revolved_ellipse_attrs(surf, basis, bbox):
    """``revolved_ellipse`` / ``ellipsoid`` from a revolution adaptor.

    An on-axis ellipse (centre on the pull, major or
    minor // the pull) is the Wave 169 ellipsoid leftover.
    An off-axis ellipse stays ``revolved_ellipse``.
    ``Axe`` / ``Axis`` both appear on the wrap; missing either
    (or a basis that is not an ellipse) returns ``None`` so the
    caller can fall through to ``other``.
    """
    elips = basis.Ellipse()
    loc = elips.Location()
    major = elips.XAxis().Direction()
    minor = elips.YAxis().Direction()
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
    found = _oa.ellipse_revolution_ellipsoid_attrs(
        (loc.X(), loc.Y(), loc.Z()),
        (major.X(), major.Y(), major.Z()),
        (minor.X(), minor.Y(), minor.Z()),
        (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        elips.MajorRadius(),
        elips.MinorRadius(),
        bbox,
    )
    if found is not None:
        return found
    return {
        'kind':       'revolved_ellipse',
        'center':     (loc.X(), loc.Y(), loc.Z()),
        'axis':       (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        'axis_point': (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        'major_dir':  (major.X(), major.Y(), major.Z()),
        'major':      elips.MajorRadius(),
        'minor':      elips.MinorRadius(),
        'bbox':       bbox,
    }


def _revolved_hyperbola_attrs(surf, basis, bbox):
    """``revolved_hyperbola`` dict from a SurfaceOfRevolution adaptor.

    ``Axe`` / ``Axis`` both appear on the wrap; missing either
    (or a basis that is not a hyperbola) returns ``None`` so the
    caller can fall through to ``other``.
    """
    hypr = basis.Hyperbola()
    loc = hypr.Location()
    major = hypr.XAxis().Direction()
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
    return {
        'kind':       'revolved_hyperbola',
        'center':     (loc.X(), loc.Y(), loc.Z()),
        'axis':       (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        'axis_point': (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        'major_dir':  (major.X(), major.Y(), major.Z()),
        'major':      hypr.MajorRadius(),
        'minor':      hypr.MinorRadius(),
        'bbox':       bbox,
    }


def _revolved_parabola_attrs(surf, basis, bbox):
    """``revolved_parabola`` / ``paraboloid`` from a revolution adaptor.

    An on-axis parabola (vertex on the pull, symmetry //
    the pull) is the Wave 168 paraboloid leftover.
    An off-axis parabola stays ``revolved_parabola``.
    ``Axe`` / ``Axis`` both appear on the wrap; missing
    either (or a basis that is not a parabola) returns
    ``None`` so the caller can fall through to ``other``.
    """
    parab = basis.Parabola()
    loc = parab.Location()
    major = parab.XAxis().Direction()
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
    parab_axis = _oa._parab_symmetry_dir(parab)
    if parab_axis is not None:
        found = _oa.parabola_revolution_paraboloid_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            parab_axis,
            (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
            (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
            parab.Focal(),
            bbox,
        )
        if found is not None:
            return found
    return {
        'kind':       'revolved_parabola',
        'center':     (loc.X(), loc.Y(), loc.Z()),
        'axis':       (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        'axis_point': (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        'major_dir':  (major.X(), major.Y(), major.Z()),
        'focal':      parab.Focal(),
        'bbox':       bbox,
    }


def _dir3(vec):
    """Unit 3-vector, or ``None`` when the input is missing / zero."""
    if vec is None:
        return None
    try:
        length = math.sqrt(sum(float(c) * float(c) for c in vec))
    except (TypeError, ValueError):
        return None
    if length == 0.0:
        return None
    return tuple(float(c) / length for c in vec)


def circle_extrusion_cylinder_attrs(center, circle_axis, extrude_dir,
                                    radius, bbox=None):
    """Cylinder attrs when a circle is extruded along its own axis.

    A right circular cylinder. An oblique prism (pull not
    parallel to the circle axis) is not this surface and
    returns ``None`` so the caller can fall through to
    ``other``. Opposite slab planes never take this path.
    Pure so the sandbox can pin the gate without OCC.
    """
    axis = _oa._dir3(circle_axis)
    pull = _oa._dir3(extrude_dir)
    if axis is None or pull is None or center is None or radius is None:
        return None
    try:
        rad = float(radius)
    except (TypeError, ValueError):
        return None
    if rad <= 0.0:
        return None
    if abs(abs(sum(axis[i] * pull[i] for i in range(3))) - 1.0) > (
            _oa._CIRCLE_EXTRUSION_AXIS_TOL):
        return None
    try:
        point = tuple(float(c) for c in center)
    except (TypeError, ValueError):
        return None
    if len(point) != 3:
        return None
    return {
        'kind':   'cylinder',
        'point':  point,
        'axis':   pull,
        'radius': rad,
        'bbox':   bbox,
    }


def other_circle_extrusion_leftover_attrs(center, circle_axis, extrude_dir,
                                          radius, bbox=None):
    """``other`` leftover identity for an oblique circle extrusion.

    Named cylinder already refused (pull not // the circle
    axis). Do **not** invent a kind — Wave 178 stays
    ``other``. Leftover fields (pull, circle, radius) are
    identity so two RectangularTrimmed peels and a fillet
    remnant of ``Housing.extrusion_N`` still match. Offset-0
    is the authored leftover (``Housing.plane_0`` is a
    plane, not this path). Opposite slab planes never take
    this path. Pure so the sandbox can pin the gate
    without OCC.
    """
    axis = _oa._dir3(circle_axis)
    pull = _oa._dir3(extrude_dir)
    if axis is None or pull is None or center is None or radius is None:
        return None
    try:
        rad = float(radius)
        point = tuple(float(c) for c in center)
    except (TypeError, ValueError):
        return None
    if rad <= 0.0 or len(point) != 3:
        return None
    if abs(abs(sum(axis[i] * pull[i] for i in range(3))) - 1.0) <= (
            _oa._CIRCLE_EXTRUSION_AXIS_TOL):
        return None
    out = {
        'kind':        'other',
        'leftover':    'extrusion',
        'center':      point,
        'axis':        pull,
        'circle_axis': axis,
        'radius':      rad,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out


def _extruded_circle_as_cylinder(surf, basis, bbox):
    """``cylinder`` dict from a SurfaceOfExtrusion of a circle.

    Missing Circle / Direction / Axis wraps return ``None`` so
    the caller can fall through to ``other``.
    """
    try:
        circ = basis.Circle()
        loc = circ.Location()
        axis = circ.Axis().Direction()
        direction = surf.Direction()
        return _oa.circle_extrusion_cylinder_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (axis.X(), axis.Y(), axis.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            circ.Radius(),
            bbox,
        )
    except Exception:
        return None


def line_extrusion_plane_attrs(line_point, line_dir, extrude_dir, bbox=None):
    """Plane attrs when a line is extruded along a non-parallel pull.

    A line swept along a direction that is not parallel to the
    line is a plane (normal = line × pull). A parallel pull is
    degenerate — the leftover collapses to the line — and
    returns ``None`` so the caller can fall through to
    ``other``. Opposite slab planes never take this path; they
    are two faces, not one leftover. Pure so the sandbox can
    pin the gate without OCC.
    """
    generatrix = _oa._dir3(line_dir)
    pull = _oa._dir3(extrude_dir)
    if generatrix is None or pull is None or line_point is None:
        return None
    try:
        point = tuple(float(c) for c in line_point)
    except (TypeError, ValueError):
        return None
    if len(point) != 3:
        return None
    align = abs(sum(generatrix[i] * pull[i] for i in range(3)))
    if align >= 1.0 - _oa._LINE_EXTRUSION_AXIS_TOL:
        return None
    normal = _oa._dir3(_oa._cross3(generatrix, pull))
    if normal is None:
        return None
    return {
        'kind':   'plane',
        'point':  point,
        'normal': normal,
        'bbox':   bbox,
    }
