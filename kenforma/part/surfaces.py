"""
kenforma.part.surfaces
======================
Authoring for surface bodies: ``surface_extrude``,
``surface_revolve``, ``surface_offset``, ``planar_surface``,
``surface_trim``, ``surface_extend``, ``knit``, and ``replace_face``.

Pure Python — no OCC. The evaluator sews and replaces from the
params this mixin stores. A surface body is a new body kind
(``surface``); solid-only paths such as mass properties refuse it
exactly.
"""

from __future__ import annotations

import math
import re
from typing import Optional, TYPE_CHECKING, Union

if TYPE_CHECKING:
    from kenforma.part import FeatureNode
    from kenforma.sketch import Sketch


BODY_KIND_SURFACE = 'surface'
BODY_KIND_SOLID = 'solid'

#: Default sew tolerance, millimetres. Matches the IGES sewer.
DEFAULT_KNIT_TOLERANCE_MM = 1e-4
DEFAULT_KNIT_TOLERANCE_SI = DEFAULT_KNIT_TOLERANCE_MM * 1e-3

NO_SURFACES = (
    'Part.knit needs a non-empty list of surface bodies.'
)

NESTED_SURFACES = (
    'Part.knit(...) takes surface features or names, '
    'not a nested collection.'
)

KNIT_NOT_A_LIST = (
    'Part.knit(...) takes a list of surface features.'
)

NO_SURFACE_SKETCH = (
    'Part.surface_extrude needs a sketch.'
)

NONPOSITIVE_DEPTH = (
    'Part.surface_extrude(depth=...) must be a positive length.'
)

NO_REVOLVE_SKETCH = (
    'Part.surface_revolve needs a sketch.'
)

SURFACE_REVOLVE_BAD_ANGLE = (
    'Part.surface_revolve(angle=...) must be more than 0 degrees '
    'and at most 360 degrees.'
)

SURFACE_REVOLVE_BAD_AXIS = (
    "Part.surface_revolve(axis=...) takes 'X', 'Y', or 'Z'."
)

SURFACE_REVOLVE_ON_AXIS = (
    'Part.surface_revolve refuses a profile that lies on the rotation axis.'
)
SURFACE_REVOLVE_ON_AXIS_CODE = 'on_axis'

SURFACE_REVOLVE_CROSSES_AXIS = (
    'Part.surface_revolve refuses a profile that crosses the rotation axis.'
)
SURFACE_REVOLVE_CROSSES_AXIS_CODE = 'crosses_axis'

SURFACE_REVOLVE_AXIS_NORMAL = (
    'Part.surface_revolve refuses an axis perpendicular to the sketch plane.'
)
SURFACE_REVOLVE_AXIS_NORMAL_CODE = 'axis_normal'

#: Revolve axes this slice accepts: a world axis through the origin.
SURFACE_REVOLVE_AXES = {
    'X': (1.0, 0.0, 0.0),
    'Y': (0.0, 1.0, 0.0),
    'Z': (0.0, 0.0, 1.0),
}

_FULL_TURN_RAD = 2.0 * 3.141592653589793

#: Radius / length below which a revolve profile segment is degenerate.
#: SI metres. Matches OCC ``Precision::Confusion`` (1e-7 mm = 1e-10 m),
#: not the solid-revolve 1 nm skip: a sliver inside Confusion still
#: builds a face, so naming must count it.
_AXIS_TOL_SI = 1e-10

#: |n · axis| above this (unit vectors) is perpendicular to the sketch plane.
_AXIS_NORMAL_COS = 1.0 - 1e-9

KNIT_GAP = (
    "'{name}': knit gap {gap:.6f} mm exceeds tolerance {tol:.6f} mm. "
    "The surfaces do not meet closely enough to sew."
)

KNIT_OPEN_SOLID = (
    "'{name}': knit(solid=True) needs a closed shell. "
    "The sewn surfaces are open."
)

KNIT_MANY_SHELLS = (
    "'{name}': knit(solid=True) needs exactly one closed shell. "
    "The sewn surfaces formed {n} closed shells."
)

KNIT_STRAY_FACES = (
    "'{name}': knit(solid=True) needs exactly one closed shell. "
    "Loose faces or open sheets were left over."
)

REPLACE_NO_INTERSECT = (
    "'{name}': replace_face {old!r} with {new!r} does not intersect "
    "the solid. The replacement surface must meet the body."
)

REPLACE_NO_SEPARATE = (
    "'{name}': replace_face {old!r} with {new!r} does not separate "
    "the old face. The replacement surface must cover it, not "
    "only touch or partially cross it."
)

REPLACE_NO_ADJACENT = (
    "'{name}': replace_face {old!r} with {new!r} does not meet "
    "the old face's neighbouring sides. The cut must sit against "
    "that face, not a distant piece of the solid."
)

REPLACE_MANY_KEEPERS = (
    "'{name}': replace_face {old!r} with {new!r} leaves more than "
    "one solid piece. The cut must keep a single body."
)

REPLACE_NO_BODY = (
    "'{name}': replace_face needs an existing solid. Add a pad "
    "or imported body first."
)

REPLACE_NO_SURFACE = (
    "'{name}': replace_face surface {surface!r} is not a surface body."
)

KNIT_NO_SURFACE = (
    "'{name}': knit surface {surface!r} is not a surface body."
)

MASS_PROPERTIES_SURFACE_BODY = (
    'Mass properties need a solid body; this part is a surface body.'
)

MASS_PROPERTIES_SURFACE_BODY_CODE = 'surface_body'

SURFACE_EXTRUDE_VIEWPORT_UNAVAILABLE = (
    'Surface extrude built; viewport preview unavailable for this body'
)
SURFACE_REVOLVE_VIEWPORT_UNAVAILABLE = (
    'Surface revolve built; viewport preview unavailable for this body'
)
SURFACE_OFFSET_VIEWPORT_UNAVAILABLE = (
    'Surface offset built; viewport preview unavailable for this body'
)

PLANAR_SURFACE_VIEWPORT_UNAVAILABLE = (
    'Planar surface built; viewport preview unavailable for this body'
)

SURFACE_TRIM_VIEWPORT_UNAVAILABLE = (
    'Surface trim built; viewport preview unavailable for this body'
)

SURFACE_EXTEND_VIEWPORT_UNAVAILABLE = (
    'Surface extend built; viewport preview unavailable for this body'
)

#: v1 extend modes. ``linear`` is accepted as a keyword and refused.
EXTEND_MODES = ('same',)

EXTEND_NONPOSITIVE = (
    'Part.surface_extend(distance=...) must be a positive length, '
    'got {distance}.'
)

EXTEND_NO_EDGE = (
    'Part.surface_extend needs at least one named edge '
    '(<face>.edge_<N>).'
)

EXTEND_BAD_EDGE = (
    'Part.surface_extend(edges=...) takes named edges '
    '(<face>.edge_<N>), got {edge!r}.'
)

EXTEND_NESTED = (
    'Part.surface_extend(edges=...) takes edges or a list of edges, '
    'not a nested collection.'
)

EXTEND_MODE_NOT_V1 = (
    "Part.surface_extend(mode={mode!r}) is not in v1. Use "
    "mode='same', which continues the face's own plane."
)

EXTEND_BAD_MODE = (
    "Part.surface_extend(mode=...) must be 'same', got {mode!r}."
)

#: A surface operand named by a string that no feature has (#4386
#: OCC LOW-2). Without it the name resolved to '' and the refusal
#: said "'' is a solid feature", or replace_face kept surface ''.
SURFACE_NOT_FOUND = "No feature named {surface!r} on part {part!r}."

#: Longest operand name a surface refusal echoes back. A longer name
#: is cut with an ellipsis, so a pasted paragraph cannot push the
#: refusal past the status line (#4412 UXC LOW; bounded like the
#: #4392/#4402 scale echo).
SURFACE_NAME_ECHO_MAX = 40

#: A surface operand that names a reference plane, axis, point or
#: coordinate system (#4399 OCC MED-1). Those live outside the
#: feature list, so get_feature misses them; they are not bodies.
#: The sentence names all four kinds and the fix (#4412 UXC MED/NIT).
SURFACE_IS_REFERENCE = (
    "{surface!r} is a reference plane, axis, point or coordinate "
    "system. Pick a surface body."
)

EXTEND_NO_SURFACE = (
    "'{name}': surface_extend surface {surface!r} is not a "
    "surface body."
)

#: Call-time refusal when the target is a live solid feature.
EXTEND_SOLID_TARGET = (
    "'{name}': surface_extend needs a surface body; {surface!r} is a "
    "solid feature."
)

#: Call-time refusal when the target is a sketch, path, reference
#: axis or other feature kind with no body (#4386 OCC LOW-1). A plane
#: outside the feature list gets SURFACE_IS_REFERENCE instead.
EXTEND_REFERENCE_TARGET = (
    "'{name}': surface_extend needs a surface body; {surface!r} is a "
    "sketch or reference feature, not a body."
)

EXTEND_NOT_ON_SURFACE = (
    "'{name}': surface_extend edge {edge!r} is not on "
    "surface {surface!r}."
)

EXTEND_ONE_PER_FACE = (
    "'{name}': surface_extend takes at most one edge per face; "
    "{face!r} has {count}."
)

EXTEND_SHARED_EDGE = (
    "'{name}': {edge!r} is shared with another face of {surface!r}. "
    "Extend a free (boundary) edge."
)

EXTEND_CURVED_FACE = (
    "'{name}': surface_extend needs a planar face {face!r}."
)

EXTEND_CURVED_EDGE = (
    "'{name}': surface_extend cannot extend a curved edge {edge!r}."
)

EXTEND_CURVED_NEIGHBOR = (
    "'{name}': surface_extend cannot rebuild a curved edge "
    "adjacent to {edge!r}."
)

EXTEND_STALE = (
    "'{name}': surface_extend now builds {got} face(s) of {surface!r}, "
    "but its face names were made for {want}. Delete the extend and "
    "extend again."
)

#: Build-time refusal when ``<face>`` of a picked edge does not bind to
#: exactly one face of the evaluated surface body (was an inline
#: f-string, #4378 Kernel NIT-3).
EXTEND_NOT_BOUND = (
    "'{name}': surface_extend could not bind {face!r} to one face of "
    "{surface!r} (found {count})."
)

#: Pick-point distance, millimetres. A viewport pick on a tessellated
#: curved surface may need a looser value; that is a follow-up.
TRIM_PICK_TOL_MM = 1e-3

TRIM_NO_SURFACE = (
    "'{name}': surface_trim surface {surface!r} is not a surface body."
)

TRIM_NO_TOOL = (
    "'{name}': surface_trim tool {tool!r} is not a surface body."
)

TRIM_SAME = (
    "'{name}': surface_trim cannot use {surf!r} as its own tool."
)

TRIM_NO_INTERSECT = (
    "'{name}': surface_trim {surf!r} with {tool!r} does not intersect. "
    "The tool must cut the surface."
)

TRIM_NONPLANAR_TOOL = (
    "'{name}': surface_trim tool {tool!r} needs a planar face. "
    "Use a planar surface as the tool."
)

TRIM_UNDECIDED = (
    "'{name}': surface_trim {surf!r} with {tool!r} left a face on "
    "both sides of the tool, or a face in the tool plane. "
    "Move the tool so it cuts through and is not coplanar with "
    "a target face."
)

TRIM_KEEP_OFF = (
    "'{name}': surface_trim keep point {point} is not on {surf!r}. "
    "Pick a point on the piece to keep."
)

TRIM_KEEP_ON_CUT = (
    "'{name}': surface_trim keep point {point} lies on the cut. "
    "Pick a point on one side of the tool."
)

TRIM_STALE = (
    "'{name}': surface_trim kept {got} face(s); the file recorded {want}. "
    "Re-run the trim so n_faces matches the kept piece."
)

PLANAR_SURFACE_OPEN = (
    "'{name}': planar_surface needs a closed profile. Sketch "
    "{sketch!r} has an open chain."
)

PLANAR_SURFACE_MANY_FACES = (
    "'{name}': planar_surface needs one outer boundary. "
    "The sketch fills {n} separate faces."
)

NO_PLANAR_SKETCH = (
    'Part.planar_surface needs a sketch.'
)

OFFSET_ZERO = (
    'Part.surface_offset(d=...) must be a non-zero length.'
)

OFFSET_NO_FACE = (
    'Part.surface_offset needs a named face.'
)

OFFSET_NOT_PLANAR = (
    "'{name}': surface_offset needs a planar face."
)
KNIT_VIEWPORT_UNAVAILABLE = (
    'Knit built; viewport preview unavailable for this body'
)
REPLACE_FACE_VIEWPORT_UNAVAILABLE = (
    'Replace face built; viewport preview unavailable for this body'
)


class SurfaceRevolveError(ValueError):
    """Authoring refusal for a surface revolve that would not name faces.

    ``code`` is the stable contract: ``on_axis``, ``crosses_axis``,
    or ``axis_normal``.
    """

    def __init__(self, message: str, code: str):
        self.code = code
        super().__init__(message)


class SurfacesMixin:
    """Adds ``Part.surface_extrude``, ``Part.surface_revolve``,
    ``Part.surface_offset``, ``Part.planar_surface``,
    ``Part.surface_trim``, ``Part.surface_extend``, ``Part.knit``,
    ``Part.replace_face``."""

    # ``planar_surface``, ``surface_trim``, ``surface_extend``,
    # ``surface_extrude``, ``surface_revolve``, ``surface_offset``, ``knit``,
    # and ``replace_face`` are registered as ``@register_feature`` plugins
    # in ``kenforma/features/``.


def collect_surface_names(part, surfaces) -> list[str]:
    """Feature names for ``Part.knit`` operands."""
    if not isinstance(surfaces, (list, tuple)):
        raise TypeError(KNIT_NOT_A_LIST)
    if not surfaces:
        raise ValueError(NO_SURFACES)
    names = []
    seen = set()
    for item in surfaces:
        if isinstance(item, (list, tuple, set)):
            raise TypeError(NESTED_SURFACES)
        name = resolve_surface_name(part, item)
        if name not in seen:
            seen.add(name)
            names.append(name)
    return names


def resolve_surface_name(part, surface) -> str:
    """Occurrence stem of a live surface handle or a name string.

    Rank 1 keeps the bare name. A later duplicate is ``Name.occ_k``,
    so knit/trim/extend/replace_face params name that occurrence
    (#4378 FU-1 HIGH-2).
    """
    from kenforma.part import ReferenceAxis, ReferencePlane, ReferencePoint
    from kenforma.part.feature_names import face_stem

    from kenforma.part import CoordinateSystem

    if isinstance(surface, (ReferencePlane, ReferenceAxis, ReferencePoint,
                            CoordinateSystem)):
        # A reference handle is not a feature node, so it is never
        # called stale (#4399 OCC LOW-2; a coordinate system too,
        # #4412 OCC LOW-1). An unframed offset plane is in no store,
        # so the handle itself says what it is.
        if part.get_feature(surface.name) is None:
            raise TypeError(SURFACE_IS_REFERENCE.format(
                surface=_name_echo(surface.name)))
        surface = surface.name
    if isinstance(surface, str):
        node = part.get_feature(surface)
        if node is None:
            if _is_reference_name(part, surface):
                raise TypeError(SURFACE_IS_REFERENCE.format(
                    surface=_name_echo(surface)))
            raise ValueError(SURFACE_NOT_FOUND.format(
                surface=_name_echo(surface), part=_name_echo(part.name)))
        return face_stem(node)
    part._require_live_feature(surface)
    return face_stem(surface)


class _Echo(str):
    """A pre-quoted name: ``{x!r}`` prints it as is."""

    def __repr__(self) -> str:
        return str(self)


def _name_echo(name: str) -> str:
    """``repr`` of ``name``, cut to ``SURFACE_NAME_ECHO_MAX`` with an ellipsis.

    A cut name is shortened until its ``repr`` (quotes and escapes
    included) fits ``SURFACE_NAME_ECHO_MAX + 2``, as the scale echo
    does (#4392 Drawings NOTE-1). A name that fits echoes unchanged.
    """
    limit = SURFACE_NAME_ECHO_MAX + 2
    if len(name) <= SURFACE_NAME_ECHO_MAX and len(repr(name)) <= limit:
        return name
    keep = min(len(name), SURFACE_NAME_ECHO_MAX - 1)
    while keep > 0 and len(repr(name[:keep] + '\u2026')) > limit:
        keep -= 1
    return _Echo(repr(name[:keep] + '\u2026'))


#: Feature kinds with no body at all: sketches, paths and references.
#: The surface kinds in active._NON_SOLID_KINDS are bodies, so they
#: are not here even when an older document lacks ``body_kind``.
_BODILESS_KINDS = frozenset({
    'sketch', 'plane', 'datum', 'datum_plane', 'axis', 'point', 'helix',
    'polyline_path', 'sketch_3d', 'reference_axis', 'reference_point',
    'coordinate_system', 'derived_sketch',
})


def _refuse_bodiless_operand(part, sentence: str, preview: str,
                             surf_name: str) -> None:
    """Refuse a sketch or reference feature as a knit/replace_face operand.

    Call-time parity with surface_extend (#4412 OCC LOW-2): a live
    sketch, axis, point or coordinate system registered and only the
    build said it is not a surface body. Solids and imported seeds are
    left to the build, which knows their shapes.
    """
    if _is_surface_body(part, surf_name):
        return
    kind = getattr(part.get_feature(surf_name), 'kind', None)
    if kind in _BODILESS_KINDS:
        # A live feature name is echoed bounded too (#4422 UXC LOW).
        raise TypeError(sentence.format(
            name=preview, surface=_name_echo(surf_name)))


def _is_reference_name(part, name: str) -> bool:
    """True when ``name`` is a plane, axis, point or frame, not a feature."""
    return (name in part._RESERVED_PLANE_NAMES
            or name in part._RESERVED_AXIS_NAMES
            or any(name in getattr(part, store, {}) for store in (
                '_datum_planes', '_datum_axes', '_datum_points',
                '_datum_csys')))


def named_face_on_surface(named, surface_name: str) -> bool:
    """True when ``named`` belongs to the surface occurrence ``surface_name``.

    An occ_ stem must match exactly (``Wall.occ_2`` from
    ``Wall.occ_2.side_0``). ``created_by`` is the bare name on every
    occurrence, so it is not a fallback for occ_ stems. A unique,
    non-occ identifier still uses ``created_by`` when the stem does
    not equal ``surface_name`` (#4387 OCC MED-1).
    """
    ident = getattr(named, 'identifier', None)
    if isinstance(ident, str) and ident:
        if '.side_' in ident:
            stem = ident.rsplit('.side_', 1)[0]
        else:
            stem, sep, _rest = ident.rpartition('.')
            stem = stem if sep else ident
        if stem == surface_name:
            return True
        if re.search(r'\.occ_\d+$', stem):
            return False
    return getattr(named, 'created_by', None) == surface_name


def _is_surface_body(part, name: str) -> bool:
    """True when ``name`` is a feature whose params mark a surface body."""
    node = part._feature_index.get(name)
    body = (getattr(node, 'params', None) or {}).get('body_kind')
    return body == BODY_KIND_SURFACE


def collect_extend_edges(part, edges, surface_name: str, preview: str) -> list[str]:
    """Canonical ``<face>.edge_<N>`` ids on ``surface_name``. No OCC."""
    from kenforma.geometry.rounding_select import (
        identifier_of, parse_edge_identifier,
    )

    if isinstance(edges, (set, frozenset)):
        # A set has no stable order; the id order is the list order.
        items = sorted(edges, key=lambda item: str(identifier_of(item)))
    elif isinstance(edges, (list, tuple)):
        items = list(edges)
    else:
        items = [edges]
    if not items:
        raise ValueError(EXTEND_NO_EDGE)
    ids = []
    faces = []
    for item in items:
        if isinstance(item, (list, tuple, set, frozenset)):
            raise TypeError(EXTEND_NESTED)
        raw = identifier_of(item)
        parsed = parse_edge_identifier(raw)
        if parsed is None:
            raise ValueError(EXTEND_BAD_EDGE.format(edge=raw))
        face_id, index = parsed
        named = part.named_face(face_id)
        if not named_face_on_surface(named, surface_name):
            raise ValueError(EXTEND_NOT_ON_SURFACE.format(
                name=preview, edge=raw, surface=surface_name))
        canonical = f'{named.identifier}.edge_{index}'
        faces.append(named.identifier)
        ids.append(canonical)
    for face in faces:
        count = faces.count(face)
        if count > 1:
            raise ValueError(EXTEND_ONE_PER_FACE.format(
                name=preview, face=face, count=count))
    return ids


def format_trim_point(keep_si) -> str:
    """Format a keep point stored in metres as millimetres."""
    x, y, z = (float(c) * 1000.0 for c in keep_si)
    return f'({x:g}, {y:g}, {z:g}) mm'


def refuse_surface_revolve_profile(sk, axis_dir, axis_point) -> None:
    """Refuse a profile/axis pair that would mint a dangling name.

    An axis perpendicular to the sketch plane flattens every face
    (zero volume if later knit). A profile that crosses the axis
    makes MakeRevol fail. A profile whose every segment lies on
    the axis builds an empty, BRepCheck-invalid shell.
    """
    if _axis_normal_to_sketch(sk, axis_dir):
        raise SurfaceRevolveError(
            SURFACE_REVOLVE_AXIS_NORMAL,
            SURFACE_REVOLVE_AXIS_NORMAL_CODE,
        )
    if _profile_crosses_axis(sk, axis_dir, axis_point):
        raise SurfaceRevolveError(
            SURFACE_REVOLVE_CROSSES_AXIS,
            SURFACE_REVOLVE_CROSSES_AXIS_CODE,
        )
    n_faces = count_surface_revolve_faces(sk, axis_dir, axis_point)
    if n_faces == 0:
        raise SurfaceRevolveError(
            SURFACE_REVOLVE_ON_AXIS,
            SURFACE_REVOLVE_ON_AXIS_CODE,
        )


def count_surface_revolve_faces(sk, axis_dir, axis_point) -> int | None:
    """Face-producing segments of a surface revolve, or ``None``.

    A segment collinear with the axis, or of zero length, sweeps
    nothing and is not counted; the remaining names compact. An
    unreadable profile (not one polyline and not a closed
    ``sk.line`` chain) returns ``None`` so the propagator can fall
    back to a single ``.face``.
    """
    points, closed, frame = _surface_revolve_profile(sk)
    if points is None or frame is None:
        return None
    origin = _as_xyz(axis_point)
    direction = _as_xyz(axis_dir)
    n = len(points)
    n_seg = n if closed else n - 1
    count = 0
    for i in range(n_seg):
        a = points[i]
        b = points[(i + 1) % n]
        pa = _world_point(frame, a[0], a[1])
        pb = _world_point(frame, b[0], b[1])
        r0 = _radius_si(pa, origin, direction)
        r1 = _radius_si(pb, origin, direction)
        if r0 <= _AXIS_TOL_SI and r1 <= _AXIS_TOL_SI:
            continue
        if (_dist_sq(pa, pb) <= _AXIS_TOL_SI * _AXIS_TOL_SI):
            continue
        count += 1
    return count


def _surface_revolve_profile(sk):
    """``(points_si, closed, frame)`` for one polyline or line chain."""
    if sk is None:
        return None, None, None
    frame = _sketch_frame(sk)
    if frame is None:
        return None, None, None
    polylines = list((getattr(sk, '_polylines', None) or {}).values())
    lines = getattr(sk, '_lines', None) or {}
    others = sum(
        len(getattr(sk, attr, None) or {})
        for attr in (
            '_circles', '_ellipses', '_curves',
            '_conics', '_parabolas',
        )
    )
    if others or (polylines and lines):
        return None, None, None
    if len(polylines) == 1 and not lines:
        pl = polylines[0]
        points = (
            getattr(pl, 'points_si', None)
            or getattr(pl, '_points_si', None)
        )
        if not points or len(points) < 2:
            return None, None, None
        return list(points), bool(getattr(pl, 'closed', True)), frame
    if lines and not polylines:
        points = _closed_line_chain_points(lines)
        if not points:
            return None, None, None
        return points, True, frame
    return None, None, None


def _closed_line_chain_points(lines) -> list | None:
    """Vertices of a closed ``sk.line`` cycle, in walk order.

    Same start and direction as the surface_extrude line-chain
    walk, so ``side_<i>`` is the same mapping.
    """
    if not lines:
        return None
    adj: dict = {}
    line_endpoints: list = []
    for name, ln in lines.items():
        sid = id(ln.start)
        eid = id(ln.end)
        adj.setdefault(sid, []).append(name)
        adj.setdefault(eid, []).append(name)
        line_endpoints.append((name, ln.start, ln.end, sid, eid))
    if any(len(uses) != 2 for uses in adj.values()):
        return None
    n_lines = len(line_endpoints)
    if n_lines < 3:
        return None
    first = line_endpoints[0]
    walk = [first[0]]
    visited = {first[0]}
    start_vid = first[3]
    current_vid = first[4]
    by_name = {
        name: (start, end, sid, eid)
        for name, start, end, sid, eid in line_endpoints
    }
    for _ in range(n_lines - 1):
        next_line = None
        for ln_name in adj[current_vid]:
            if ln_name not in visited:
                next_line = ln_name
                break
        if next_line is None:
            return None
        start, end, sid, eid = by_name[next_line]
        current_vid = eid if sid == current_vid else sid
        visited.add(next_line)
        walk.append(next_line)
    if current_vid != start_vid:
        return None
    points = []
    current_vid = start_vid
    for name in walk:
        start, end, sid, eid = by_name[name]
        if sid == current_vid:
            points.append((float(start.x), float(start.y)))
            current_vid = eid
        else:
            points.append((float(end.x), float(end.y)))
            current_vid = sid
    return points


def _axis_normal_to_sketch(sk, axis_dir) -> bool:
    frame = _sketch_frame(sk)
    if frame is None:
        return False
    n = frame.normal
    d = _as_xyz(axis_dir)
    mag_n = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]) or 1.0
    mag_d = math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]) or 1.0
    cos = abs(n[0] * d[0] + n[1] * d[1] + n[2] * d[2]) / (mag_n * mag_d)
    return cos >= _AXIS_NORMAL_COS


def _profile_crosses_axis(sk, axis_dir, axis_point) -> bool:
    from kenforma.polygon_validation import polygon_crosses_axis

    points, _closed, frame = _surface_revolve_profile(sk)
    if points is None or frame is None:
        return False
    axis_2d = _axis_in_sketch_2d(frame, axis_dir, axis_point)
    if axis_2d is None:
        return False
    pt2, dir2 = axis_2d
    return polygon_crosses_axis(list(points), pt2, dir2)


def _axis_in_sketch_2d(frame, axis_dir, axis_point):
    """2D (point, dir) of the world axis in the sketch plane, or None."""
    d = _as_xyz(axis_dir)
    ax2 = (
        d[0] * frame.ax_x[0] + d[1] * frame.ax_x[1] + d[2] * frame.ax_x[2],
        d[0] * frame.ax_y[0] + d[1] * frame.ax_y[1] + d[2] * frame.ax_y[2],
    )
    if ax2[0] * ax2[0] + ax2[1] * ax2[1] < 1e-12:
        return None
    origin = frame.origin
    p = _as_xyz(axis_point)
    rel = (p[0] - origin[0], p[1] - origin[1], p[2] - origin[2])
    pt2 = (
        rel[0] * frame.ax_x[0] + rel[1] * frame.ax_x[1] + rel[2] * frame.ax_x[2],
        rel[0] * frame.ax_y[0] + rel[1] * frame.ax_y[1] + rel[2] * frame.ax_y[2],
    )
    return pt2, ax2


def _sketch_frame(sk):
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    # Same lookup as sk.pierce: Sketch.plane is only the base enum.
    # The Part wrapper keeps the real ReferencePlane (offset or face
    # frame) on _reference_plane / _plane_obj.
    plane = (
        getattr(sk, '_reference_plane', None)
        or getattr(sk, '_plane_obj', None)
        or getattr(sk, 'plane', None)
        or getattr(sk, '_plane', None)
    )
    return sketch_plane_frame(plane)


def _world_point(frame, x, y):
    o, ax, ay = frame.origin, frame.ax_x, frame.ax_y
    return (
        o[0] + x * ax[0] + y * ay[0],
        o[1] + x * ax[1] + y * ay[1],
        o[2] + x * ax[2] + y * ay[2],
    )


def _radius_si(point, origin, direction) -> float:
    vx = point[0] - origin[0]
    vy = point[1] - origin[1]
    vz = point[2] - origin[2]
    dx, dy, dz = direction
    mag = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
    dx, dy, dz = dx / mag, dy / mag, dz / mag
    cx = vy * dz - vz * dy
    cy = vz * dx - vx * dz
    cz = vx * dy - vy * dx
    return math.sqrt(cx * cx + cy * cy + cz * cz)


def _as_xyz(value) -> tuple[float, float, float]:
    return (float(value[0]), float(value[1]), float(value[2]))


def _dist_sq(a, b) -> float:
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    dz = a[2] - b[2]
    return dx * dx + dy * dy + dz * dz


def _preflight_or_pass(func_name: str, part, *args) -> bool:
    """Run an OCC authoring preflight. ``False`` when OCC is missing.

    ``ExportUnavailableError`` (and the preflight's own
    ``_occ_available`` False) is the only skip. A ``FeatureBuildError``
    becomes the call's ``ValueError``. An ``ImportError`` or
    ``AttributeError`` from a broken helper is not swallowed.
    """
    from kenforma.export._step import surfaces as surf_mod
    from kenforma.export._step.errors import (
        ExportUnavailableError, FeatureBuildError,
    )
    func = getattr(surf_mod, func_name)
    try:
        return bool(func(part, *args))
    except FeatureBuildError as exc:
        raise ValueError(str(exc)) from exc
    except ExportUnavailableError:
        return False


def _preflight_result(func_name: str, part, *args):
    """Run an OCC authoring preflight. ``None`` when OCC is missing.

    On success the helper's return (the kept face count) is an
    ``int``. A ``FeatureBuildError`` becomes the call's
    ``ValueError``.
    """
    from kenforma.export._step import surfaces as surf_mod
    from kenforma.export._step.errors import (
        ExportUnavailableError, FeatureBuildError,
    )
    func = getattr(surf_mod, func_name)
    try:
        result = func(part, *args)
    except FeatureBuildError as exc:
        raise ValueError(str(exc)) from exc
    except ExportUnavailableError:
        return None
    if result is None or result is False:
        return None
    return int(result)


def _finite_nonzero(value) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return number != 0.0 and number == number and abs(number) != float('inf')


def _finite_positive(value) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return number > 0.0 and number == number and number != float('inf')


def _finite_nonnegative(value) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return number >= 0.0 and number == number and number != float('inf')
