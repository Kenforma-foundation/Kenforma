"""
kenforma.geometry.sketch_frame
==============================
Where a sketch sits in world space — and what shape it is.

The module is named for its first job and has since grown a second:
alongside the plane frames it holds the kernel's answers about a
sketch's *profile* — ``annular_profile`` and ``revolve_segments`` —
which the STEP evaluator, the propagators and the drawings binder all
have to agree on. Both jobs are "one definition the kernel owns, that
three consumers were otherwise going to write down separately".

A sketch's entities live in the sketch's own 2D coordinates. Everything
downstream — the STEP evaluator, the named-face propagators, the
drawings binder's geometry predictions — has to lift those into world
coordinates, and all of them need the same four vectors to do it: the
world point of sketch (0, 0), the world directions of the sketch's x and
y axes, and the plane's outward normal.

That table was written down three times: privately in
``kenforma.geometry._propagation`` (without the plane's offset, so every
sketch appeared to sit at the world origin), again in
``kenforma.drawing.binding._frame`` when the drawings seat needed it,
and implicitly a third time inside ``kenforma.export.step``'s
``FeatureEvaluator._project_to_3d``. Three copies of a convention is two
too many; this module is the one the kernel owns.

Conventions, matching what ``export.step`` actually builds::

    XY @ off → (x, y, off)
    XZ @ off → (x, off, y)      sketch-y is world-z
    YZ @ off → (off, x, y)      sketch-x is world-y, sketch-y is world-z

Handedness
----------
XY and YZ are right-handed: ``normal == ax_x × ax_y``. **XZ is not.**
Its sketch-x is world-x and its sketch-y is world-z, whose cross product
is world −Y, but ``FeatureEvaluator._plane_normal`` returns **+Y** for an
XZ sketch, and every prism, named face and predicted normal in the tree
is built from that. The frame agrees with the geometry the exporter
actually produces rather than with the textbook; flipping it would
silently reverse every XZ-sketch extrude. Pinned by
``tests/test_geometry_sketch_frame.py``.

Units
-----
``origin`` is in **SI metres**, like every other length inside kenforma.
The axes are dimensionless unit vectors. Callers that work in
millimetres (the drawings binder and anything talking to OCC) scale the
origin by 1000 themselves — explicitly, at the boundary, rather than
having a metre-or-millimetre ambiguity live in the middle of the kernel.
"""

from __future__ import annotations

import math
from typing import NamedTuple, Optional, Sequence


class SketchPlaneFrame(NamedTuple):
    """A sketch plane's placement in world space.

    origin : tuple of 3 floats
        World point of sketch (0, 0) — the plane's origin pushed along
        its normal by the plane's offset. **SI metres.**
    ax_x, ax_y : tuple of 3 floats
        World directions of the sketch's x and y axes. Unit vectors.
    normal : tuple of 3 floats
        The plane's outward normal, ``ax_x × ax_y``. Unit vector.
    """

    origin: tuple
    ax_x:   tuple
    ax_y:   tuple
    normal: tuple


#: Canonical plane name → (sketch-x, sketch-y, normal) in world axes.
_PLANE_AXES: dict[str, tuple] = {
    'XY': ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    'XZ': ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
    'YZ': ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
}

#: Plane names this module can place. Anything else is unsupported —
#: which is the same set ``kenforma.export.step`` can build.
SUPPORTED_SKETCH_PLANES = tuple(_PLANE_AXES)

#: How close a face normal must be to a canonical Kenforma plane
#: before we reuse that plane's axes — including XZ's documented
#: left-handed convention. Same window the UI overlay already uses,
#: so a ``Boss.top`` on an XY extrude sits on XY's axes rather than
#: on a freshly built basis that happens to point the same way.
ALIGN_DEG = 5.0

_UNSET = object()
_Vec3 = tuple[float, float, float]


def sketch_plane_name(plane) -> Optional[str]:
    """Canonical ``'XY'`` / ``'XZ'`` / ``'YZ'`` for whatever names a plane.

    Accepts the string itself, a ``SketchPlane`` enum member (whose
    ``.value`` is that string and whose ``.name`` is the same), or a
    ``ReferencePlane`` (which carries the sketch plane on ``.plane``).
    Returns ``None`` for anything this module cannot place.
    """
    if plane is None:
        return None

    # A ReferencePlane wraps the sketch plane.
    inner = getattr(plane, 'plane', None)
    if inner is not None:
        plane = inner

    value = getattr(plane, 'value', plane)
    if isinstance(value, str) and value in _PLANE_AXES:
        return value

    # SketchPlane members stringify as 'SketchPlane.XY'; fall back to .name.
    name = getattr(plane, 'name', None)
    return name if name in _PLANE_AXES else None


def sketch_plane_frame(plane, offset=_UNSET) -> Optional[SketchPlaneFrame]:
    """The world frame of a sketch plane, offset included.

    Parameters
    ----------
    plane
        ``'XY'`` / ``'XZ'`` / ``'YZ'``, a ``SketchPlane`` member, or a
        ``ReferencePlane``. A ``ReferencePlane`` built from a named
        face carries its own :class:`SketchPlaneFrame` on ``.frame``;
        that placement is the authority (origin on the face, not
        reconstructed from the plane name and offset).
    offset : float, optional
        Distance along the plane's normal, in **SI metres**. When
        omitted, a ``ReferencePlane``'s own ``.offset`` is used, and a
        bare plane name means zero offset. Pass it explicitly to
        override, including to force zero. Ignored when ``plane``
        already carries a placed ``.frame`` — that origin is the
        face, and recomputing it from an offset would move it.

    Returns
    -------
    SketchPlaneFrame or None
        ``None`` when the plane is not one this module can place, or
        when the offset is not a finite number — callers already have a
        ``None`` path for unsupported planes and this keeps a malformed
        offset on it rather than producing a frame at a nonsense origin.

    Examples
    --------
    >>> sketch_plane_frame('XY').origin
    (0.0, 0.0, 0.0)
    >>> sketch_plane_frame('XY', 0.00635).origin
    (0.0, 0.0, 0.00635)
    >>> sketch_plane_frame('XZ', 0.01).origin       # normal is world +Y
    (0.0, 0.01, 0.0)
    """
    placed = placed_sketch_frame(plane)
    if placed is not None:
        return placed
    name = sketch_plane_name(plane)
    if name is None:
        return None
    ax_x, ax_y, normal = _PLANE_AXES[name]

    if offset is _UNSET:
        offset = getattr(plane, 'offset', 0.0)
        if offset is None:
            offset = 0.0

    # pint Quantities carry .magnitude; internals are already SI metres.
    offset = getattr(offset, 'magnitude', offset)
    try:
        offset = float(offset)
    except (TypeError, ValueError):
        return None
    if offset != offset or offset in (float('inf'), float('-inf')):
        return None    # NaN or infinity

    origin = tuple(c * offset for c in normal)
    return SketchPlaneFrame(origin=origin, ax_x=ax_x, ax_y=ax_y, normal=normal)


def placed_sketch_frame(plane) -> Optional[SketchPlaneFrame]:
    """The caller-supplied frame on a face-derived ``ReferencePlane``.

    ``None`` when ``plane`` has no ``.frame``, or when that frame is
    missing an origin or an axis — a half-built placement is not a
    placement. Standard XY / XZ / YZ planes have no ``.frame`` and
    take the name-and-offset path in :func:`sketch_plane_frame`.
    """
    if plane is None:
        return None
    frame = getattr(plane, 'frame', None)
    if frame is None:
        return None
    origin = getattr(frame, 'origin', None)
    ax_x = getattr(frame, 'ax_x', None)
    ax_y = getattr(frame, 'ax_y', None)
    normal = getattr(frame, 'normal', None)
    if origin is None or ax_x is None or ax_y is None or normal is None:
        return None
    try:
        origin_t = tuple(float(v) for v in origin)
        ax_x_t = tuple(float(v) for v in ax_x)
        ax_y_t = tuple(float(v) for v in ax_y)
        normal_t = tuple(float(v) for v in normal)
    except (TypeError, ValueError):
        return None
    if (len(origin_t) != 3 or len(ax_x_t) != 3
            or len(ax_y_t) != 3 or len(normal_t) != 3):
        return None
    if not all(math.isfinite(v)
               for v in (*origin_t, *ax_x_t, *ax_y_t, *normal_t)):
        return None
    return SketchPlaneFrame(
        origin=origin_t, ax_x=ax_x_t, ax_y=ax_y_t, normal=normal_t)


def sketch_frame_from_face(face) -> Optional[SketchPlaneFrame]:
    """The sketch frame of a planar face, or ``None``.

    ``None`` for a cylinder or anything without a usable normal and
    point. Origin is the face's point — a point *on* the face, in SI
    metres. Axes come from the face when it already carries them;
    otherwise from a canonical Kenforma plane whose normal agrees
    (so a box top reuses XY, including XZ's left-handed convention
    when that is the match); otherwise a stable right-handed basis
    (``ax_x × ax_y == normal``).

    This is the kernel's answer to the same question the UI overlay
    asked in ``kenforma.ui.sketch_on_plane.frame_from_face``. The
    overlay stays overlay-only this slice; ``@part.sketch`` takes a
    :class:`~kenforma.part.ReferencePlane`, and this is how one is
    placed on a named face.
    """
    if face is None:
        return None
    kind = getattr(face, 'kind', None)
    if kind is not None and kind != 'plane':
        return None
    if hasattr(face, 'is_plane') and not face.is_plane:
        return None

    origin = _as_point(getattr(face, 'point', None))
    if origin is None:
        return None

    stored_x = getattr(face, 'ax_x', None)
    stored_y = getattr(face, 'ax_y', None)
    stored_n = getattr(face, 'normal', None)
    if stored_x is not None and stored_y is not None and stored_n is not None:
        ax_x = _unit(stored_x)
        ax_y = _unit(stored_y)
        normal = _unit(stored_n)
        if ax_x is None or ax_y is None or normal is None:
            return None
        return SketchPlaneFrame(origin, ax_x, ax_y, normal)

    axes = axes_for_normal(getattr(face, 'normal', None))
    if axes is None:
        return None
    return SketchPlaneFrame(origin, axes.ax_x, axes.ax_y, axes.normal)


def axes_for_normal(normal) -> Optional[SketchPlaneFrame]:
    """``(ax_x, ax_y, normal)`` for ``normal``, origin unused.

    Prefers a canonical plane when the normal agrees with one;
    otherwise a right-handed basis (``ax_x × ax_y == normal``).
    """
    n = _unit(normal)
    if n is None:
        return None

    for name in SUPPORTED_SKETCH_PLANES:
        ax_x, ax_y, canon_n = _PLANE_AXES[name]
        if _angle_between_deg(n, canon_n) <= ALIGN_DEG:
            return SketchPlaneFrame((0.0, 0.0, 0.0), ax_x, ax_y, canon_n)
        flipped = _negate(canon_n)
        if _angle_between_deg(n, flipped) <= ALIGN_DEG:
            return SketchPlaneFrame((0.0, 0.0, 0.0),
                                    ax_x, _negate(ax_y), flipped)

    hint = (0.0, 0.0, 1.0) if abs(n[2]) < 0.9 else (1.0, 0.0, 0.0)
    ax_x = _unit(_cross(hint, n))
    if ax_x is None:
        return None
    ax_y = _unit(_cross(n, ax_x))
    if ax_y is None:
        return None
    return SketchPlaneFrame((0.0, 0.0, 0.0), ax_x, ax_y, n)


def sketch_plane_enum_for_frame(frame) -> Optional[str]:
    """Canonical ``'XY'`` / ``'XZ'`` / ``'YZ'`` matching ``frame``'s axes.

    Used so a face-derived ``ReferencePlane`` still carries a
    ``SketchPlane`` enum the existing readers understand — a box top
    is XY, a YZ side is YZ. ``None`` when the frame is not aligned
    with a canonical plane; the caller then keeps XY as a dummy
    (the placed ``.frame`` is the authority).
    """
    if frame is None:
        return None
    n = _unit(getattr(frame, 'normal', None))
    if n is None:
        return None
    for name in SUPPORTED_SKETCH_PLANES:
        _ax_x, _ax_y, canon_n = _PLANE_AXES[name]
        if (_angle_between_deg(n, canon_n) <= ALIGN_DEG
                or _angle_between_deg(n, _negate(canon_n)) <= ALIGN_DEG):
            return name
    return None


def _unit(vector) -> Optional[_Vec3]:
    if vector is None:
        return None
    try:
        values = [float(v) for v in vector]
    except (TypeError, ValueError):
        return None
    if len(values) != 3 or not all(math.isfinite(v) for v in values):
        return None
    length = math.sqrt(sum(v * v for v in values))
    if length == 0.0:
        return None
    return (values[0] / length, values[1] / length, values[2] / length)


def _as_point(point) -> Optional[_Vec3]:
    if point is None:
        return None
    try:
        values = [float(v) for v in point]
    except (TypeError, ValueError):
        return None
    if len(values) != 3 or not all(math.isfinite(v) for v in values):
        return None
    return (values[0], values[1], values[2])


def _negate(vector: Sequence[float]) -> _Vec3:
    return (-float(vector[0]), -float(vector[1]), -float(vector[2]))


def _cross(a: Sequence[float], b: Sequence[float]) -> _Vec3:
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _angle_between_deg(a: Sequence[float], b: Sequence[float]) -> float:
    denom = math.sqrt(_dot(a, a) * _dot(b, b))
    if denom == 0.0:
        return 180.0
    cos = max(-1.0, min(1.0, _dot(a, b) / denom))
    return math.degrees(math.acos(cos))


def annular_profile(feature_node, part) -> Optional[tuple]:
    """``(r_outer_si, r_inner_si)`` if the feature's sketch is an annulus.

    An annulus is exactly two concentric circles with distinct radii and
    no other boundary entity. It extrudes to *two* cylindrical faces
    rather than one, which is why the named-face propagators split it
    into ``.lateral_outer`` / ``.lateral_inner`` (and cuts into
    ``.wall_outer`` / ``.wall_inner``), and why the STEP evaluator has to
    build it as a ring rather than a disc.

    Returns ``None`` for everything else, including two circles that are
    not concentric (two holes, with no inner and outer to speak of),
    three or more circles, equal radii, and any sketch carrying a line,
    polyline, ellipse, arc or curve. Construction geometry is ignored,
    since it is not part of the profile.

    This lived in ``kenforma.geometry._propagation`` as
    ``_resolve_annular_profile`` until the drawings binder
    (``drawing/binding/expected.py``) and the STEP evaluator
    (``export/step.py``) both started reaching through the underscore to
    call it. Three consumers of one definition is a public function; the
    private name still works.
    """
    from kenforma.geometry._propagation import _resolve_annular_profile
    return _resolve_annular_profile(feature_node, part)


def revolve_segments(feature_node, part) -> Optional[list]:
    """Which of a revolve profile's segments sweep a face, in walk order.

    Returns a list of ``(polyline_index, max_radius_si)``, one entry per
    face the revolve builds, or ``None`` when the profile is neither a
    single closed polyline nor a closed chain of sketch lines and arcs
    this can read. For a line/arc chain the index is the chain index,
    walked from the first line away from its start point.

    The numbering rule — pinned here so it cannot drift
    ---------------------------------------------------
    ``docs/face-binding-status.md`` §4a states this rule for users; this
    is the code it describes, and the two must say the same thing.

    **``lateral_N`` is the N-th entry of this list.** The index counts
    the segments that actually sweep a face, in the profile's own walk
    order, starting at zero. A closed profile of N points has N
    segments, and two kinds sweep nothing and are skipped rather than
    numbered:

    * a segment **lying on the axis** — both endpoints at radius zero —
      which is the profile's return leg;
    * a **zero-length** segment, two identical consecutive points.

    So the naming is dense: ``lateral_0`` … ``lateral_{M-1}`` with no
    gaps, and M — ``len(...)`` of this list — equals the number of faces
    the revolve builds. nozzle's 132-point profile has two zero-length
    segments, so its last name is ``lateral_129`` for 130 faces;
    coffee_mug's 4-point profile has one axis segment, so it has three.

    **The name index is the position in this list, not the tuple's first
    element.** That element is the segment's index into the original
    polyline, which is what a caller needs to look the segment's
    endpoints back up, and it is larger than the position wherever a
    segment was skipped. Confusing the two is off-by-one on exactly the
    parts whose profiles are irregular enough to matter.

    Walk order is the order the points were written in the sketch's
    ``polyline``, wrapping from the last point back to the first.
    Reversing a profile therefore renumbers its faces: a ``.kendraw``
    that names ``lateral_7`` is pinned to the profile as authored, the
    same way ``side_3`` is.

    ``.lateral`` with no index is still emitted as an alias for the
    **outermost** segment — the largest ``max_radius_si`` — and is
    deprecated. Because a face is awarded to one name only, the alias
    and that segment's own index compete for the same face and exactly
    one binds.

    Why it is public
    ----------------
    Two modules count on this order meaning the same thing on both
    sides of a binding: ``kenforma.geometry._propagation`` emits the
    names from it, and ``kenforma.drawing.binding.expected`` asks it
    which segment ``lateral_N`` refers to rather than re-deriving the
    walk. It was private, and the binder reached through the underscore
    to reach it — the same shape that made ``annular_profile`` public.
    The private name still works.

    Parameters
    ----------
    feature_node : FeatureNode
        The ``revolve`` or ``cut_revolve`` node.
    part : Part
        Its owner, for the sketch lookup.
    """
    from kenforma.geometry._propagation import _revolve_segments
    return _revolve_segments(feature_node, part)


def sketch_frame_for_node(sketch_node) -> Optional[SketchPlaneFrame]:
    """The frame of the sketch a ``FeatureNode`` of kind ``'sketch'`` holds.

    The reference plane on ``params['plane_obj']`` is the authority,
    since it carries the offset. Sketches built by older code paths may
    not have one, in which case the sketch object's own ``_plane`` gives
    the orientation and ``params['plane_offset']`` the offset.

    Returns ``None`` if the node names no plane this module can place.
    """
    if sketch_node is None:
        return None
    params = getattr(sketch_node, 'params', None) or {}

    plane_obj = params.get('plane_obj')
    if sketch_plane_name(plane_obj) is not None:
        return sketch_plane_frame(plane_obj)

    sk = params.get('sketch')
    plane = getattr(sk, '_plane', None)
    if sketch_plane_name(plane) is None:
        return None

    offset = params.get('plane_offset')
    return sketch_plane_frame(plane, 0.0 if offset is None else offset)
