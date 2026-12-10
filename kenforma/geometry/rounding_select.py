"""
kenforma.geometry.rounding_select
=================================
Shared spelling for fillet / chamfer selectors, shell openings,
and draft face sets.

The feature stores **identifiers**, not OCC edges. K1's outline §1:
resolving edges eagerly would bake in whatever the current tier could
see — empty on CI, real on a laptop. Both the STEP evaluator and the
GLSL compiler resolve late from this spelling.

``<face>.edge_<N>`` is ``NamedEdge``'s own index: lexicographic by the
``(start, midpoint, end)`` triple with endpoints unordered, the same
key ``kenforma.geometry.face.edge_sort_key`` uses. For a clean
polygonal extrude cap (no hole rims) that order is derivable from the
profile, so a tier without OpenCASCADE can still name
``<face>.side_<i>.fillet`` and place the seam in the viewport.
"""

from __future__ import annotations

import ast
import math
from typing import TYPE_CHECKING, Iterable, Optional

from kenforma.geometry.face import EDGE_KEY_PLACES

if TYPE_CHECKING:
    from kenforma.part import Part


def parse_edge_identifier(identifier: str) -> Optional[tuple[str, int]]:
    """``(face_identifier, N)`` for ``<face>.edge_<N>``, else ``None``."""
    if not isinstance(identifier, str) or not identifier:
        return None
    face, separator, index_text = identifier.rpartition('.edge_')
    if not separator or not face or not index_text.isdigit():
        return None
    return face, int(index_text)


def is_edge_identifier(identifier: str) -> bool:
    return parse_edge_identifier(identifier) is not None


def rounding_face_id(params) -> Optional[str]:
    """The named face a rounding feature targets, or ``None``.

    Whole-face: ``params['selector']`` is the face. Named-edge: the
    face half of every stored edge identifier — they must agree.
    """
    params = params or {}
    if params.get('whole_face') or params.get('selector_kind') == 'face':
        selector = params.get('selector')
        return selector if isinstance(selector, str) else None
    faces = []
    for raw in rounding_edge_ids(params):
        parsed = parse_edge_identifier(raw)
        if parsed is None:
            continue
        if parsed[0] not in faces:
            faces.append(parsed[0])
    if len(faces) == 1:
        return faces[0]
    selector = params.get('selector')
    if not isinstance(selector, str) or not selector:
        return None
    parsed = parse_edge_identifier(selector)
    if parsed is not None:
        return parsed[0]
    # Older nodes and test doubles store a face id with no flags.
    return selector


def rounding_edge_ids(params) -> tuple[str, ...]:
    """Canonical edge identifiers stored on a named-edge rounding."""
    params = params or {}
    raw = params.get('selectors')
    if isinstance(raw, (list, tuple)):
        return tuple(str(item) for item in raw if item)
    selector = params.get('selector')
    if isinstance(selector, str) and is_edge_identifier(selector):
        return (selector,)
    return ()


def shell_opening_ids(params) -> tuple[str, ...]:
    """Canonical face identifiers a shell opens, in stored order."""
    params = params or {}
    raw = params.get('openings')
    if not raw:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    return tuple(str(item) for item in raw if item)


def shell_face_thickness(params) -> dict[str, float]:
    """Face identifier → thickness in SI metres. Empty when unset.

    Stored only when the map is non-empty, the same way
    :func:`shell_opening_ids` omits an empty openings list.
    """
    params = params or {}
    raw = params.get('face_thickness')
    if not raw:
        return {}
    if not isinstance(raw, dict):
        raise TypeError(
            'Part.shell(face_thickness=...) takes a mapping of '
            'face identifiers to lengths.'
        )
    out: dict[str, float] = {}
    for key, value in raw.items():
        ident = str(key)
        if not ident:
            continue
        try:
            out[ident] = float(value)
        except (TypeError, ValueError) as exc:
            raise TypeError(
                f'Part.shell(face_thickness={ident!r}: ...) needs a '
                f'length, got {value!r}.'
            ) from exc
    return out


def thickness_for_shell_face(params, ident, default_si) -> float:
    """Override for ``ident``, or the default wall."""
    overrides = shell_face_thickness(params)
    if ident in overrides:
        return float(overrides[ident])
    return float(default_si)


def draft_face_ids(params) -> tuple[str, ...]:
    """Canonical face identifiers a draft tilts, in stored order."""
    params = params or {}
    raw = params.get('faces')
    if not raw:
        selector = params.get('selector')
        if isinstance(selector, str) and selector:
            return (selector,)
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    return tuple(str(item) for item in raw if item)


_PULL_AXES = {
    '+X': (1.0, 0.0, 0.0), '-X': (-1.0, 0.0, 0.0), 'X': (1.0, 0.0, 0.0),
    '+Y': (0.0, 1.0, 0.0), '-Y': (0.0, -1.0, 0.0), 'Y': (0.0, 1.0, 0.0),
    '+Z': (0.0, 0.0, 1.0), '-Z': (0.0, 0.0, -1.0), 'Z': (0.0, 0.0, 1.0),
}


def parse_pull_direction(raw) -> tuple[float, float, float]:
    """Unit pull direction from a ``'+Z'`` string or a 3-vector."""
    if isinstance(raw, str):
        key = raw.strip()
        if key in _PULL_AXES:
            return _PULL_AXES[key]
        raise ValueError(
            f'pull direction {raw!r} is not +X/-X/+Y/-Y/+Z/-Z'
        )
    try:
        x, y, z = float(raw[0]), float(raw[1]), float(raw[2])
    except (TypeError, IndexError, ValueError) as exc:
        raise ValueError(f"can't parse pull direction {raw!r}: {exc}") from exc
    mag = (x * x + y * y + z * z) ** 0.5
    if mag < 1e-12:
        raise ValueError(f'pull direction {raw!r} has zero magnitude')
    return (x / mag, y / mag, z / mag)


def draft_pull_direction(params) -> tuple[float, float, float]:
    """Unit pull direction stored on a draft feature."""
    params = params or {}
    return parse_pull_direction(params.get('direction', '+Z'))


def draft_neutral_origin_si(params, part=None) -> tuple[float, float, float]:
    """Neutral-plane origin in SI metres.

    Prefers a named planar face (``params['neutral']``), then a
    principal ``neutral_kind`` / ``neutral_offset_si``, then the
    origin.
    """
    params = params or {}
    ident = params.get('neutral')
    if isinstance(ident, str) and ident and part is not None:
        from kenforma.geometry.face_frame import named_face_frame
        frame = named_face_frame(part, ident)
        if frame is not None and getattr(frame, 'is_plane', False):
            return tuple(float(c) for c in frame.point)
    kind = params.get('neutral_kind')
    try:
        offset = float(params.get('neutral_offset_si') or 0.0)
    except (TypeError, ValueError):
        offset = 0.0
    if kind == 'XY':
        return (0.0, 0.0, offset)
    if kind == 'XZ':
        return (0.0, offset, 0.0)
    if kind == 'YZ':
        return (offset, 0.0, 0.0)
    return (0.0, 0.0, 0.0)


def drafted_plane(point, normal, pull, angle, neutral_point):
    """Tilt a planar face about its hinge with the neutral plane.

    ``point`` / ``normal`` are the original face (SI metres, outward).
    ``pull`` is the unit pull direction; the default neutral plane is
    through ``neutral_point`` with that same normal. ``angle`` is
    radians, OCC's sign: the face rotates around ``normal × pull`` so
    a positive angle on a +Z boss shrinks the free end.

    Returns ``(new_normal, hinge_point)`` or ``None`` when the face
    is parallel to the pull (a cap — OCC cannot draft it).
    """
    import math

    nx, ny, nz = (float(c) for c in normal)
    dx, dy, dz = (float(c) for c in pull)
    px, py, pz = (float(c) for c in point)
    ox, oy, oz = (float(c) for c in neutral_point)

    ax = ny * dz - nz * dy
    ay = nz * dx - nx * dz
    az = nx * dy - ny * dx
    alen = math.sqrt(ax * ax + ay * ay + az * az)
    if alen < 1e-12:
        return None
    ax, ay, az = ax / alen, ay / alen, az / alen

    c, s = math.cos(float(angle)), math.sin(float(angle))
    kx = ay * nz - az * ny
    ky = az * nx - ax * nz
    kz = ax * ny - ay * nx
    kdot = ax * nx + ay * ny + az * nz
    n2 = (
        nx * c + kx * s + ax * kdot * (1.0 - c),
        ny * c + ky * s + ay * kdot * (1.0 - c),
        nz * c + kz * s + az * kdot * (1.0 - c),
    )
    nlen = math.sqrt(n2[0] ** 2 + n2[1] ** 2 + n2[2] ** 2)
    if nlen < 1e-12:
        return None
    n2 = (n2[0] / nlen, n2[1] / nlen, n2[2] / nlen)

    nd = nx * dx + ny * dy + nz * dz
    tx, ty, tz = dx - nx * nd, dy - ny * nd, dz - nz * nd
    denom = dx * tx + dy * ty + dz * tz
    if abs(denom) < 1e-12:
        hinge = (px, py, pz)
    else:
        t = (dx * (ox - px) + dy * (oy - py) + dz * (oz - pz)) / denom
        hinge = (px + t * tx, py + t * ty, pz + t * tz)
    return n2, hinge


#: ``|axis · pull|`` at or above this means the cylinder is drafted
#: along its own axis, so OCC builds a right circular cone. A
#: pull across the axis is a different surface and is refused
#: rather than guessed at.
_DRAFT_CYLINDER_PARALLEL = 1.0 - 1e-6


def drafted_cylinder(point, axis, radius, pull, angle, neutral_point):
    """Cone from a cylinder drafted about the pull, or ``None``.

    ``point`` / ``axis`` / ``radius`` are the original cylinder
    (SI metres). ``pull`` is the unit mould direction; the
    neutral plane is through ``neutral_point`` with that normal.
    ``angle`` is radians, OCC's sign: a positive angle shrinks
    along +pull.

    Pull must be parallel to the axis — that is the right
    circular cone ``BRepOffsetAPI_DraftAngle`` builds. A cap
    (axis perpendicular to pull) or an oblique pull returns
    ``None`` rather than inventing a plane or a general cone.

    Returns ``(apex, axis, half_angle)`` in SI. ``half_angle``
    uses ``gp_Cone`` sign: negative when the radius shrinks
    along +axis, which here is +pull.
    """
    import math

    ax, ay, az = (float(c) for c in axis)
    dx, dy, dz = (float(c) for c in pull)
    px, py, pz = (float(c) for c in point)
    ox, oy, oz = (float(c) for c in neutral_point)
    try:
        radius = float(radius)
        angle = float(angle)
    except (TypeError, ValueError):
        return None
    alen = math.sqrt(ax * ax + ay * ay + az * az)
    dlen = math.sqrt(dx * dx + dy * dy + dz * dz)
    if alen < 1e-12 or dlen < 1e-12 or radius <= 0.0:
        return None
    ax, ay, az = ax / alen, ay / alen, az / alen
    dx, dy, dz = dx / dlen, dy / dlen, dz / dlen
    if abs(abs(ax * dx + ay * dy + az * dz) - 1.0) > (
            1.0 - _DRAFT_CYLINDER_PARALLEL):
        return None
    if abs(angle) < 1e-12 or abs(abs(angle) - math.pi / 2.0) < 1e-12:
        return None
    # Station of the hinge circle: where the axis meets the
    # neutral plane. Radius is constant, so that circle is
    # still radius ``radius``.
    t_hinge = (ox - px) * dx + (oy - py) * dy + (oz - pz) * dz
    hx, hy, hz = px + t_hinge * dx, py + t_hinge * dy, pz + t_hinge * dz
    tan_a = math.tan(angle)
    if abs(tan_a) < 1e-15:
        return None
    # r(s) = R − s tan(α) along +pull. Apex where r = 0.
    t_apex = radius / tan_a
    apex = (hx + t_apex * dx, hy + t_apex * dy, hz + t_apex * dz)
    # atan(dr/ds) = atan(−tan(α)) = −α. Same sign gp_Cone uses
    # when the radius shrinks along +axis.
    return apex, (dx, dy, dz), -angle


def predicted_cap_edge_keys(part: 'Part', face_id: str):
    """Write-order sides of a polygonal extrude cap, with OCC-matching keys.

    Returns ``[(side_index, sort_key), ...]`` in write order, or
    ``None`` when the face is not a ``.top`` / ``.bottom`` of a
    polygonal extrude this module can place. Units on the key are
    millimetres rounded to 1 µm — the same as ``edge_sort_key``.
    """
    from kenforma.geometry._propagation import (
        _extrude_axial_span, _outline_points, _rim_suffixes,
    )
    from kenforma.geometry.sketch_frame import sketch_frame_for_node

    if not isinstance(face_id, str) or '.' not in face_id:
        return None
    source_name, _, suffix = face_id.rpartition('.')
    if suffix not in ('top', 'bottom'):
        return None
    from kenforma.part.feature_names import lookup_face_source
    source = lookup_face_source(part, source_name)
    if source is None or getattr(source, 'kind', None) != 'extrude':
        return None
    # A hole on the cap inserts a rim into NamedEdge's order. Predicted
    # outline edges would then number differently from the solid.
    dummy = type('_RimProbe', (), {
        'params': {'selector': face_id, 'whole_face': True},
        'kind': 'fillet',
        'name': '',
    })()
    if _rim_suffixes(dummy, part, source, suffix):
        return None

    points = _outline_points(source, part)
    if not points or len(points) < 3:
        return None
    from kenforma.part.feature_names import lookup_sketch
    sketch_node = lookup_sketch(part, (source.params or {}).get('sketch'))
    frame = sketch_frame_for_node(sketch_node)
    if frame is None:
        return None
    span = _extrude_axial_span(source, part)
    if span is None:
        return None
    params = source.params or {}
    try:
        depth = float(params['depth_si'])
    except (KeyError, TypeError, ValueError):
        return None
    from kenforma.geometry._propagation import _extrude_signed_ends_si
    w0, w1 = _extrude_signed_ends_si(params, depth)
    # Binder: .bottom is the start cap, .top the far cap. Two-sided
    # puts those at −sign·d2 and +sign·d1 along the sketch normal,
    # not at 0 and d1+d2.
    lift = w0 if suffix == 'bottom' else w1

    n = (frame.normal[0], frame.normal[1], frame.normal[2])
    ox, oy, oz = frame.origin
    xx, xy, xz = frame.ax_x
    yx, yy, yz = frame.ax_y

    def world(u, v):
        return (
            ox + u * xx + v * yx + lift * n[0],
            oy + u * xy + v * yy + lift * n[1],
            oz + u * xz + v * yz + lift * n[2],
        )

    keys = []
    n_pts = len(points)
    for i in range(n_pts):
        a = world(float(points[i][0]), float(points[i][1]))
        b = world(float(points[(i + 1) % n_pts][0]),
                  float(points[(i + 1) % n_pts][1]))
        keys.append((i, _predicted_edge_sort_key(a, b)))
    return keys


def lateral_cap_edge(part: 'Part', face_id: str, edge_index: int):
    """``(cap, side_index)`` when ``face_id.edge_<N>`` is a cap edge.

    ``cap`` is ``'top'`` or ``'bottom'``. A vertical edge of the side
    face returns ``None``. Straight extrude only, no OCC.
    """
    if not isinstance(face_id, str) or '.' not in face_id:
        return None
    source_name, _, suffix = face_id.rpartition('.')
    if not suffix.startswith('side_') or not suffix[5:].isdigit():
        return None
    side_index = int(suffix[5:])
    keys = _lateral_edge_keys(part, source_name, side_index)
    if keys is None or edge_index < 0 or edge_index >= len(keys):
        return None
    ordered = sorted(keys, key=lambda item: item[1])
    role, _key = ordered[edge_index]
    if role in ('top', 'bottom'):
        return role, side_index
    return None


def _lateral_edge_keys(part, source_name: str, side_index: int):
    from kenforma.geometry._propagation import (
        _extrude_axial_span, _outline_points,
    )
    from kenforma.geometry.sketch_frame import sketch_frame_for_node

    from kenforma.part.feature_names import lookup_face_source, lookup_sketch
    source = lookup_face_source(part, source_name)
    if source is None or getattr(source, 'kind', None) != 'extrude':
        return None
    points = _outline_points(source, part)
    if not points or side_index < 0 or side_index >= len(points):
        return None
    sketch_node = lookup_sketch(part, (source.params or {}).get('sketch'))
    frame = sketch_frame_for_node(sketch_node)
    span = _extrude_axial_span(source, part)
    if frame is None or span is None:
        return None
    params = source.params or {}
    try:
        depth = float(params['depth_si'])
    except (KeyError, TypeError, ValueError):
        return None
    from kenforma.geometry._propagation import _extrude_signed_ends_si
    w0, w1 = _extrude_signed_ends_si(params, depth)
    n = (frame.normal[0], frame.normal[1], frame.normal[2])
    ox, oy, oz = frame.origin
    xx, xy, xz = frame.ax_x
    yx, yy, yz = frame.ax_y

    def world(u, v, lift):
        return (
            ox + u * xx + v * yx + lift * n[0],
            oy + u * xy + v * yy + lift * n[1],
            oz + u * xz + v * yz + lift * n[2],
        )

    i = side_index
    a = (float(points[i][0]), float(points[i][1]))
    b = (float(points[(i + 1) % len(points)][0]),
         float(points[(i + 1) % len(points)][1]))
    bottom_a = world(a[0], a[1], w0)
    bottom_b = world(b[0], b[1], w0)
    top_a = world(a[0], a[1], w1)
    top_b = world(b[0], b[1], w1)
    return [
        ('bottom', _predicted_edge_sort_key(bottom_a, bottom_b)),
        ('top', _predicted_edge_sort_key(top_a, top_b)),
        ('vertical', _predicted_edge_sort_key(bottom_a, top_a)),
        ('vertical', _predicted_edge_sort_key(bottom_b, top_b)),
    ]


def edge_index_to_side(part: 'Part', face_id: str, edge_index: int) -> Optional[int]:
    """``side_<i>`` write-order index for ``face_id.edge_<edge_index>``."""
    keys = predicted_cap_edge_keys(part, face_id)
    if keys is None:
        return None
    if edge_index < 0 or edge_index >= len(keys):
        return None
    ordered = sorted(keys, key=lambda item: item[1])
    return ordered[edge_index][0]


def predicted_fillet_edge_faces(
        part: 'Part', edge_id: str) -> Optional[tuple[str, str]]:
    """Host face and the predicted neighbour across a stored fillet edge.

    Straight extrude only, no OCC. ``None`` when the edge cannot be
    placed on the profile (a whole-face selector, an import, or a
    non-extrude host).
    """
    parsed = parse_edge_identifier(edge_id)
    if parsed is None:
        return None
    host, index = parsed
    if '.' not in host:
        return None
    source, _, suffix = host.rpartition('.')
    if suffix.startswith('side_') and suffix[5:].isdigit():
        side_index = int(suffix[5:])
        keys = _lateral_edge_keys(part, source, side_index)
        if keys is None or len(keys) != 4:
            return None
        from kenforma.geometry._propagation import _outline_points
        from kenforma.part.feature_names import lookup_face_source
        node = lookup_face_source(part, source)
        points = _outline_points(node, part) if node is not None else None
        count = len(points) if points else 0
        if count < 3:
            return None
        prev_id = f'{source}.side_{(side_index - 1) % count}'
        next_id = f'{source}.side_{(side_index + 1) % count}'
        tagged = (
            (keys[0][1], f'{source}.bottom'),
            (keys[1][1], f'{source}.top'),
            (keys[2][1], prev_id),
            (keys[3][1], next_id),
        )
        ordered = sorted(tagged, key=lambda item: item[0])
        if index < 0 or index >= len(ordered):
            return None
        return host, ordered[index][1]
    if suffix in ('top', 'bottom'):
        side = edge_index_to_side(part, host, index)
        if side is None:
            return None
        return host, f'{source}.side_{side}'
    return None


def selected_side_indices(part: 'Part', params) -> Optional[set[int]]:
    """Write-order side indices a named-edge rounding selected, or ``None``.

    ``None`` means whole-face (every outline edge, plus rims the
    propagator already names). An empty set means the edges could not
    be placed on the profile — the caller should name nothing rather
    than guess.
    """
    params = params or {}
    if params.get('whole_face') or params.get('selector_kind') == 'face':
        return None
    # A face-shaped selector and no edge list is whole-face — the
    # form older nodes and the GLSL refusal tests store.
    if not rounding_edge_ids(params):
        selector = params.get('selector')
        if isinstance(selector, str) and not is_edge_identifier(selector):
            return None
    face_id = rounding_face_id(params)
    if face_id is None:
        return set()
    sides: set[int] = set()
    for raw in rounding_edge_ids(params):
        parsed = parse_edge_identifier(raw)
        if parsed is None or parsed[0] != face_id:
            continue
        side = edge_index_to_side(part, face_id, parsed[1])
        if side is None:
            return set()
        sides.add(side)
    return sides


def _predicted_edge_sort_key(p0_si, p1_si) -> tuple:
    """``edge_sort_key`` for two SI-metre endpoints of a straight edge."""
    start = _mm_triple(p0_si)
    end = _mm_triple(p1_si)
    middle = tuple(round((start[k] + end[k]) / 2.0, EDGE_KEY_PLACES)
                   for k in range(3))
    if end < start:
        start, end = end, start
    return start, middle, end


def _mm_triple(point_si) -> tuple:
    return tuple(round(float(c) * 1000.0, EDGE_KEY_PLACES) for c in point_si)


def collect_rounding_targets(target) -> list:
    """Flatten one fillet/chamfer argument into a list of items.

    A single face, edge, or identifier is one item. A list or tuple is
    the items themselves — a nested collection is refused by the caller.
    """
    if isinstance(target, (list, tuple)):
        return list(target)
    return [target]


#: OCC's fillet chain cutoff. ``SetParams`` does not change it.
CHAIN_MIN_ABS_DOT = math.cos(0.1)


def authoring_call_lineno(frame, method: str) -> int:
    """Line of the call's first token, ``ast.Call.lineno``.

    A multi-line call's executing frame often points at the last
    line. The ``Call`` node that contains that line still starts at
    the first token, which is the line the refusal message names.
    """
    if frame is None:
        return 1
    hint = int(getattr(frame, 'f_lineno', 1) or 1)
    filename = getattr(frame.f_code, 'co_filename', '') or ''
    source = _source_text(filename)
    if not source:
        return hint
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return hint
    best = None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        attr = None
        if isinstance(func, ast.Attribute):
            attr = func.attr
        elif isinstance(func, ast.Name):
            attr = func.id
        if attr != method:
            continue
        end = getattr(node, 'end_lineno', None) or node.lineno
        if node.lineno <= hint <= end:
            span = end - node.lineno
            if best is None or span < best[0]:
                best = (span, node.lineno)
    return best[1] if best else hint


def _source_text(filename: str) -> str:
    if not filename or filename.startswith('<'):
        return ''
    try:
        with open(filename, encoding='utf-8') as handle:
            return handle.read()
    except OSError:
        return ''


def g1_chain(seeds, records, *, min_abs_dot=CHAIN_MIN_ABS_DOT):
    """Edge keys reachable from ``seeds`` at the 0.1 rad cutoff.

    ``records`` is a list of mappings with ``key``, ``p0``, ``p1``,
    ``t0``, ``t1``, and optional ``skip``. Tangents are unit vectors
    pointing away from that endpoint. The absolute dot product drops
    edge orientation. A skipped record (seam or degenerate) is never
    entered. Branching keeps every qualifying continuation. A closed
    loop stops when it returns to a visited key.
    """
    by_key = {}
    for record in records:
        key = record['key']
        if key not in by_key:
            by_key[key] = record
    buckets: dict[tuple, list] = {}
    for record in by_key.values():
        if record.get('skip'):
            continue
        for end in ('p0', 'p1'):
            buckets.setdefault(_vertex_key(record[end]), []).append(record)
    chosen = []
    seen = set()
    stack = list(reversed(list(seeds)))

    def _continuations(record):
        nxt = []
        for end, tangent_name in (('p0', 't0'), ('p1', 't1')):
            for other in buckets.get(_vertex_key(record[end]), ()):
                if other['key'] in seen or other.get('skip'):
                    continue
                other_tangent = _tangent_at(other, record[end])
                dot = abs(_dot(record[tangent_name], other_tangent))
                if dot + 1e-12 >= min_abs_dot:
                    nxt.append(other['key'])
        return nxt

    while stack:
        key = stack.pop()
        if key in seen or key not in by_key:
            continue
        record = by_key[key]
        if record.get('skip'):
            continue
        seen.add(key)
        chosen.append(key)
        for nxt in reversed(_continuations(record)):
            stack.append(nxt)
    return chosen


def _tangent_at(record, point) -> tuple:
    if _vertex_key(record['p0']) == _vertex_key(point):
        return record['t0']
    return record['t1']


def _vertex_key(point) -> tuple:
    return tuple(round(float(c), 7) for c in point)


def _dot(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def profile_cap_chain(points, seed_sides, *, min_abs_dot=CHAIN_MIN_ABS_DOT):
    """Write-order side indices on a straight extrude cap.

    ``points`` are profile vertices in order, closed. Each side is the
    straight edge from one vertex to the next. The same cosine test as
    :func:`g1_chain`, with no OCC. Returns ``None`` when a side has no
    length.
    """
    if not points or len(points) < 3:
        return None
    n = len(points)
    records = []
    for i in range(n):
        ax, ay = float(points[i][0]), float(points[i][1])
        bx, by = float(points[(i + 1) % n][0]), float(points[(i + 1) % n][1])
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        if length <= 1e-12:
            return None
        tangent = (dx / length, dy / length, 0.0)
        records.append({
            'key': i,
            'p0': (ax, ay, 0.0),
            'p1': (bx, by, 0.0),
            't0': tangent,
            't1': (-tangent[0], -tangent[1], 0.0),
        })
    return g1_chain(seed_sides, records, min_abs_dot=min_abs_dot)


def identifier_of(item) -> str:
    """Face or edge identifier string from a handle or a string."""
    if isinstance(item, str):
        return item
    ident = getattr(item, 'identifier', None)
    if isinstance(ident, str) and ident:
        return ident
    raise TypeError(
        f'expected a NamedFace, NamedEdge, or identifier string, '
        f'got {type(item).__name__}'
    )
