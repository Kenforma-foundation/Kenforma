"""Closed-loop collection and even-odd nesting for sketch profiles.

Pure Python — no OpenCASCADE. ``FeatureEvaluator._sketch_to_face`` turns
the :class:`ClassifiedFace` groups this module returns into planar faces.

Every closed loop in the sketch is kept: line/arc/style-spline chains,
full circles, ellipses, closed polylines, and sketch-text glyph outlines.
Loops are nested by containment. An
outermost loop is an outer boundary, a loop inside it is a hole, and a
loop inside a hole is an island (its own face). Depth is the even-odd
count of containers. Disjoint outermost loops are separate faces.

``FeatureBuildError`` is raised when loops intersect or overlap, when a
line/arc chain does not close, or when the sketch holds a closed
curve. An open curve beside a real profile stays a reference. A closed
``curve_points`` is a loop the builder does not read, so keeping the
other profile and dropping the curve would export a different solid.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


# 1 nm. Below any sketch a machinist can author, above float noise on
# metre-scale coordinates, so a hole that clears its wall is nested and
# a loop that actually touches another is an overlap.
_TOL_M = 1e-9

# A line-only cycle shorter than this does not enclose a profile.
_MIN_LINE_EDGES = 3


def _fail(message: str):
    from kenforma.export.step import FeatureBuildError
    raise FeatureBuildError(message)


@dataclass(frozen=True)
class ProfileLoop:
    """One closed loop, in sketch coordinates (metres).

    ``segments`` is the boundary in walk order. A circle is one
    ``('circle', cx, cy, r)`` segment; an ellipse is one
    ``('ellipse', cx, cy, semi_major, semi_minor, angle_rad)``;
    a chain is ``('line', x0, y0, x1, y1)``,
    ``('arc', cx, cy, r, start_rad, sweep_rad)``,
    ``('conic', x0, y0, x1, y1, ax, ay, rho)``,
    ``('parabola', x0, y0, x1, y1, fx, fy, vx, vy)``, and
    ``('style_spline', poles, degree, forward)`` segments.
    ``vertices`` is a closed sample of that boundary (exact corners
    for a line loop) used for point-in-polygon tests.
    """

    label: str
    order: int
    kind: str
    segments: tuple
    vertices: tuple
    circle: tuple | None = None
    ellipse: tuple | None = None
    # True for a chain of ``sk.line`` / ``sk.arc`` entities. A polyline
    # is a sampled contour: ``polygon_validation`` already warns when
    # one crosses itself, and shipped revolves (the impeller meridional
    # profile, the nozzle wall) still build. Refusing those here would
    # drop the solid.
    authored: bool = False


@dataclass(frozen=True)
class ClassifiedFace:
    """One planar face: an outer loop and the holes cut from it.

    Islands are further faces, not holes of a hole.
    """

    outer: ProfileLoop
    holes: tuple


def closed_profile_loops(sk, *, feature: str) -> list[ProfileLoop]:
    """Every closed loop in ``sk``, or raise ``FeatureBuildError``.

    Open line/arc chains and a vertex shared by more than two edges
    are refused here, naming the entities in sketch order. A closed
    curve is refused too: it is not collected as a loop, and dropping
    it beside a square would extrude the square alone. Nesting is
    separate: the pure-Python classifier and the OCC builder both
    start from this list. The builder decides containment with
    ``BRepClass_FaceClassifier`` on the face it builds, not from a
    bounding box, and treats a wire-to-wire distance at or below
    tolerance as a crossing.
    """
    sketch_name = getattr(sk, 'name', '?') or '?'
    loops, open_groups, branching, zeros, duplicates = _collect_loops(sk)
    if zeros or duplicates:
        _fail(_degenerate_message(
            feature, sketch_name, zeros, duplicates))
    if open_groups or branching:
        _fail(_invalid_chain_message(
            feature, sketch_name, open_groups, branching))
    closed = _closed_curve_labels(sk)
    if closed or not loops:
        _fail(_profile_capability_message(
            sk, feature, sketch_name, closed_labels=closed))
    crossed = [
        loop for loop in loops
        if loop.authored and _loop_crosses_itself(loop)
    ]
    if crossed:
        _fail(_self_cross_message(feature, sketch_name, crossed))
    return loops


def classify_sketch_profile(sk, *, feature: str) -> tuple[ClassifiedFace, ...]:
    """Group ``sk`` into faces, or raise ``FeatureBuildError``.

    ``feature`` is the feature name that goes in the error. Loops are
    named from the sketch entities, in creation order. Containment
    here is geometric, so the plain-tier tests can run without
    OpenCASCADE. ``FeatureEvaluator._sketch_to_face`` classifies the
    same loops with ``BRepClass_FaceClassifier`` on the built face.
    """
    sketch_name = getattr(sk, 'name', '?') or '?'
    return nest_loops(
        closed_profile_loops(sk, feature=feature),
        feature=feature,
        sketch_name=sketch_name,
    )


def loop_signed_area_m2(loop: ProfileLoop) -> float:
    """Signed area in square metres. Positive is counter-clockwise."""
    if loop.kind == 'circle':
        _cx, _cy, radius = loop.circle
        return math.pi * radius * radius
    if loop.kind == 'ellipse':
        _cx, _cy, semi_a, semi_b, _ang = loop.ellipse
        return math.pi * abs(semi_a * semi_b)
    return _path_signed_area(loop.segments)


def loop_is_ccw(loop: ProfileLoop) -> bool:
    """True when the wire this loop builds is counter-clockwise.

    Circles and ellipses are built counter-clockwise about the plane
    normal. A chain's sign is the sign of its signed area.
    """
    if loop.kind in ('circle', 'ellipse'):
        return True
    return loop_signed_area_m2(loop) > 0.0


def loop_abs_area_m2(loop: ProfileLoop) -> float:
    return abs(loop_signed_area_m2(loop))


# ── Collection ────────────────────────────────────────────────────────────────

def _entity_index(sk) -> dict[int, int]:
    entities = list(getattr(sk, '_entities', None) or [])
    return {id(entity): i for i, entity in enumerate(entities)}


def _label_of(entity, order: int, kind: str) -> str:
    name = getattr(entity, 'name', None)
    if name:
        return str(name)
    return f'{kind}[{order}]'


def _construction_ids(sk) -> set[int]:
    """Ids of entities wrapped by ``sk.construction()``.

    The wrapper does not remove the entity from ``_lines`` or
    ``_circles``. Construction geometry is a reference, not a profile
    boundary, so those entities are left out of loop collection.
    """
    found: set[int] = set()
    for item in getattr(sk, '_constructions', {}).values():
        underlying = getattr(item, 'underlying', None)
        if underlying is not None:
            found.add(id(underlying))
    return found


def _collect_loops(sk):
    index = _entity_index(sk)
    skip = _construction_ids(sk)
    loops: list[ProfileLoop] = []

    for circle in getattr(sk, '_circles', {}).values():
        if id(circle) in skip:
            continue
        order = index.get(id(circle), 0)
        label = _label_of(circle, order, 'circle')
        cx = float(circle.center.x)
        cy = float(circle.center.y)
        radius = float(circle.radius)
        loops.append(ProfileLoop(
            label=label,
            order=order,
            kind='circle',
            segments=(('circle', cx, cy, radius),),
            vertices=(),
            circle=(cx, cy, radius),
        ))

    for ellipse in getattr(sk, '_ellipses', {}).values():
        if id(ellipse) in skip:
            continue
        order = index.get(id(ellipse), 0)
        label = _label_of(ellipse, order, 'ellipse')
        cx = float(ellipse.center.x)
        cy = float(ellipse.center.y)
        semi_a = float(ellipse.semi_major)
        semi_b = float(ellipse.semi_minor)
        ang = float(ellipse.angle_rad)
        loops.append(ProfileLoop(
            label=label,
            order=order,
            kind='ellipse',
            segments=(('ellipse', cx, cy, semi_a, semi_b, ang),),
            vertices=(),
            ellipse=(cx, cy, semi_a, semi_b, ang),
        ))

    for polyline in getattr(sk, '_polylines', {}).values():
        if id(polyline) in skip:
            continue
        order = index.get(id(polyline), 0)
        label = _label_of(polyline, order, 'polyline')
        pts = [(float(x), float(y)) for x, y in polyline.points_si]
        if len(pts) < 3:
            continue
        segments = tuple(
            ('line', pts[i][0], pts[i][1],
             pts[(i + 1) % len(pts)][0], pts[(i + 1) % len(pts)][1])
            for i in range(len(pts))
        )
        loops.append(ProfileLoop(
            label=label,
            order=order,
            kind='polygon',
            segments=segments,
            vertices=tuple(pts),
        ))

    for text in getattr(sk, '_texts', {}).values():
        if id(text) in skip:
            continue
        if getattr(text, 'construction', False):
            continue
        order = index.get(id(text), 0)
        contours = list(getattr(text, 'profile_loops', None) or [])
        for i, contour in enumerate(contours):
            pts = [(float(x), float(y)) for x, y in contour]
            if len(pts) < 3:
                continue
            label = _label_of(text, order, 'text')
            if len(contours) > 1:
                label = f'{label}.{i}'
            segments = tuple(
                ('line', pts[j][0], pts[j][1],
                 pts[(j + 1) % len(pts)][0], pts[(j + 1) % len(pts)][1])
                for j in range(len(pts))
            )
            loops.append(ProfileLoop(
                label=label,
                order=order,
                kind='polygon',
                segments=segments,
                vertices=tuple(pts),
            ))

    chain_loops, open_groups, branching, zeros, duplicates = _chain_loops(
        sk, index, skip)
    loops.extend(chain_loops)
    loops.sort(key=lambda loop: (loop.order, loop.label))
    return loops, open_groups, branching, zeros, duplicates


class _ChainEdge:
    __slots__ = (
        'label', 'order', 'kind', 'va', 'vb', 'pa', 'pb',
        'center', 'radius', 'start_angle', 'sweep',
        'apex', 'rho', 'focus', 'vertex',
        'poles', 'degree',
    )

    def __init__(self, label, order, kind, va, vb, pa, pb,
                 center=None, radius=None, start_angle=None, sweep=None,
                 apex=None, rho=None, focus=None, vertex=None,
                 poles=None, degree=None):
        self.label = label
        self.order = order
        self.kind = kind
        self.va = va
        self.vb = vb
        self.pa = pa
        self.pb = pb
        self.center = center
        self.radius = radius
        self.start_angle = start_angle
        self.sweep = sweep
        self.apex = apex
        self.rho = rho
        self.focus = focus
        self.vertex = vertex
        self.poles = poles
        self.degree = degree


def _chain_loops(sk, index, skip):
    """Closed line/arc/style-spline chains, plus chains that do not close.

    Line ends, arc ends and style-spline ends join when they lie
    within ``_TOL_M`` of each other. A shared ``SketchPoint`` is that
    close to itself, and a slot whose corners are separate points a
    fraction of a nanometre apart still closes. Construction entities
    are not edges.
    """
    lines = [line for line in getattr(sk, '_lines', {}).values()
             if id(line) not in skip]
    arcs = [arc for arc in getattr(sk, '_arcs', {}).values()
            if id(arc) not in skip]
    conics = [entity for entity in getattr(sk, '_conics', {}).values()
              if id(entity) not in skip]
    parabolas = [entity for entity in getattr(sk, '_parabolas', {}).values()
                 if id(entity) not in skip]
    style_splines = [
        spline for spline in getattr(sk, '_style_splines', {}).values()
        if id(spline) not in skip
    ]
    if not lines and not arcs and not conics and not parabolas and not style_splines:
        return [], [], [], [], []

    clusters: list[tuple] = []

    def snap(x, y):
        best = None
        best_d = _TOL_M
        for key, cx, cy in clusters:
            dist = math.hypot(x - cx, y - cy)
            if dist <= best_d:
                best_d = dist
                best = key
        if best is not None:
            return best
        key = ('v', len(clusters))
        clusters.append((key, x, y))
        return key

    edges: list[_ChainEdge] = []
    for line in lines:
        order = index.get(id(line), 0)
        start, end = line.start, line.end
        pa = (float(start.x), float(start.y))
        pb = (float(end.x), float(end.y))
        edges.append(_ChainEdge(
            label=_label_of(line, order, 'line'),
            order=order,
            kind='line',
            va=snap(*pa),
            vb=snap(*pb),
            pa=pa,
            pb=pb,
        ))
    for arc in arcs:
        order = index.get(id(arc), 0)
        start = arc.start_point
        end = arc.end_point
        pa = (float(start.x), float(start.y))
        pb = (float(end.x), float(end.y))
        edges.append(_ChainEdge(
            label=_label_of(arc, order, 'arc'),
            order=order,
            kind='arc',
            va=snap(*pa),
            vb=snap(*pb),
            pa=pa,
            pb=pb,
            center=(float(arc.center.x), float(arc.center.y)),
            radius=float(arc.radius),
            start_angle=float(arc.start_angle),
            sweep=float(arc.sweep_angle),
        ))
    for entity in conics:
        order = index.get(id(entity), 0)
        pa = (float(entity.start.x), float(entity.start.y))
        pb = (float(entity.end.x), float(entity.end.y))
        edges.append(_ChainEdge(
            label=_label_of(entity, order, 'conic'),
            order=order,
            kind='conic',
            va=snap(*pa),
            vb=snap(*pb),
            pa=pa,
            pb=pb,
            apex=(float(entity.apex.x), float(entity.apex.y)),
            rho=float(entity.rho),
        ))
    for entity in parabolas:
        order = index.get(id(entity), 0)
        pa = (float(entity.start.x), float(entity.start.y))
        pb = (float(entity.end.x), float(entity.end.y))
        edges.append(_ChainEdge(
            label=_label_of(entity, order, 'parabola'),
            order=order,
            kind='parabola',
            va=snap(*pa),
            vb=snap(*pb),
            pa=pa,
            pb=pb,
            focus=(float(entity.focus.x), float(entity.focus.y)),
            vertex=(float(entity.vertex.x), float(entity.vertex.y)),
        ))
    for spline in style_splines:
        order = index.get(id(spline), 0)
        start, end = spline.start, spline.end
        pa = (float(start.x), float(start.y))
        pb = (float(end.x), float(end.y))
        poles = tuple(
            (float(point.x), float(point.y))
            for point in spline.control_points
        )
        edges.append(_ChainEdge(
            label=_label_of(spline, order, 'style_spline'),
            order=order,
            kind='style_spline',
            va=snap(*pa),
            vb=snap(*pb),
            pa=pa,
            pb=pb,
            poles=poles,
            degree=int(spline.degree),
        ))

    if not edges:
        return [], [], [], [], []

    zeros, duplicates = _line_defects(edges)

    adjacency: dict = {}
    for edge in edges:
        adjacency.setdefault(edge.va, []).append(edge)
        adjacency.setdefault(edge.vb, []).append(edge)

    seen: set[int] = set()
    loops: list[ProfileLoop] = []
    open_groups: list[tuple] = []
    branching: list[tuple] = []

    for edge in edges:
        if id(edge) in seen:
            continue
        component = _component_edges(edge, adjacency, seen)
        labels = [item.label for item in sorted(component, key=lambda e: e.order)]
        earliest = min(item.order for item in component)
        degrees = _degrees(component)
        if any(deg != 2 for deg in degrees.values()):
            if any(deg == 1 for deg in degrees.values()):
                open_groups.append((earliest, labels))
            else:
                branching.append((earliest, labels))
            continue
        walked = _walk_cycle(component, adjacency)
        if walked is None:
            open_groups.append((earliest, labels))
            continue
        if _line_only(walked) and len(walked) < _MIN_LINE_EDGES:
            open_groups.append((earliest, labels))
            continue
        loops.append(_loop_from_walk(walked))
    open_groups.sort(key=lambda item: item[0])
    branching.sort(key=lambda item: item[0])
    return (
        loops,
        [labels for _, labels in open_groups],
        [labels for _, labels in branching],
        zeros,
        duplicates,
    )


def _line_defects(edges):
    """Zero-length lines, and lines that repeat the same span.

    A zero-length line and a second copy of an edge used to come out
    as a self-intersecting loop, because the vertex degree is not 2
    and nothing has a free end. They are neither.
    """
    zeros = []
    seen = {}
    duplicates = []
    for edge in edges:
        if edge.kind != 'line':
            continue
        span = math.hypot(edge.pb[0] - edge.pa[0], edge.pb[1] - edge.pa[1])
        if edge.va == edge.vb or span <= _TOL_M:
            zeros.append(edge.label)
            continue
        key = tuple(sorted((edge.va, edge.vb)))
        previous = seen.get(key)
        if previous is not None:
            duplicates.append((previous, edge.label))
        else:
            seen[key] = edge.label
    return zeros, duplicates


def _component_edges(start, adjacency, seen) -> list[_ChainEdge]:
    stack = [start]
    seen.add(id(start))
    out = []
    while stack:
        edge = stack.pop()
        out.append(edge)
        for vertex in (edge.va, edge.vb):
            for other in adjacency.get(vertex, ()):
                if id(other) not in seen:
                    seen.add(id(other))
                    stack.append(other)
    return out


def _degrees(component) -> dict:
    degree: dict = {}
    for edge in component:
        degree[edge.va] = degree.get(edge.va, 0) + 1
        degree[edge.vb] = degree.get(edge.vb, 0) + 1
    return degree


def _walk_cycle(component, adjacency):
    """Edges of one simple cycle, each ``(edge, forward)``.

    ``forward`` means the entity's own direction (line start→end, arc
    sweep as authored). The walk starts at the earliest entity so a
    single line loop leaves the same vertex the historical chainer did.
    """
    if len(component) == 1 and component[0].va == component[0].vb:
        return [(component[0], True)]

    start = min(component, key=lambda edge: (edge.order, edge.label))
    ordered = [(start, True)]
    visited = {id(start)}
    current = start.vb
    guard = 0
    while len(visited) < len(component):
        guard += 1
        if guard > len(component) + 1:
            return None
        nxt = None
        for candidate in adjacency.get(current, ()):
            if id(candidate) in visited:
                continue
            nxt = candidate
            break
        if nxt is None:
            return None
        forward = nxt.va == current
        if not forward and nxt.vb != current:
            return None
        ordered.append((nxt, forward))
        visited.add(id(nxt))
        current = nxt.vb if forward else nxt.va
    if current != start.va:
        return None
    return ordered


def _line_only(walked) -> bool:
    return all(edge.kind == 'line' for edge, _forward in walked)


def _style_spline_polyline(segment):
    """Walk-order samples of a style-spline segment (SI metres)."""
    from kenforma.sketch._style_spline import sample_style_spline

    import numpy as np

    poles = segment[1]
    degree = int(segment[2])
    forward = segment[3]
    samples = sample_style_spline(
        np.asarray(poles, dtype=float), int(degree),
    )
    if not forward:
        samples = samples[::-1]
    return [
        (float(row[0]), float(row[1])) for row in samples
    ]


def _style_spline_as_lines(segment):
    pts = _style_spline_polyline(segment)
    return [
        ('line', pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1])
        for i in range(len(pts) - 1)
    ]


def _loop_from_walk(walked) -> ProfileLoop:
    segments = []
    vertices = []
    for edge, forward in walked:
        if edge.kind == 'line':
            if forward:
                x0, y0 = edge.pa
                x1, y1 = edge.pb
            else:
                x0, y0 = edge.pb
                x1, y1 = edge.pa
            segments.append(('line', x0, y0, x1, y1))
            vertices.append((x0, y0))
        elif edge.kind == 'style_spline':
            poles = tuple(edge.poles)
            degree = int(edge.degree)
            segment = ('style_spline', poles, degree, forward)
            segments.append(segment)
            samples = _style_spline_polyline(segment)
            vertices.extend(samples[:-1])
        elif edge.kind == 'arc':
            start = edge.start_angle
            sweep = edge.sweep
            if not forward:
                start = start + sweep
                sweep = -sweep
            cx, cy = edge.center
            radius = edge.radius
            segments.append(('arc', cx, cy, radius, start, sweep))
            # Samples follow the walk so point-in-polygon and the
            # signed area see the same orientation as the wire.
            n = max(8, int(abs(sweep) / (math.pi / 16)))
            for i in range(n):
                ang = start + sweep * (i / n)
                vertices.append((
                    cx + radius * math.cos(ang),
                    cy + radius * math.sin(ang),
                ))
        elif edge.kind == 'conic':
            if forward:
                x0, y0 = edge.pa
                x1, y1 = edge.pb
            else:
                x0, y0 = edge.pb
                x1, y1 = edge.pa
            segments.append((
                'conic', x0, y0, x1, y1,
                edge.apex[0], edge.apex[1], edge.rho,
            ))
            for point in _conic_segment_samples(segments[-1])[:-1]:
                vertices.append(point)
        else:
            if forward:
                x0, y0 = edge.pa
                x1, y1 = edge.pb
            else:
                x0, y0 = edge.pb
                x1, y1 = edge.pa
            segments.append((
                'parabola', x0, y0, x1, y1,
                edge.focus[0], edge.focus[1],
                edge.vertex[0], edge.vertex[1],
            ))
            for point in _parabola_segment_samples(segments[-1])[:-1]:
                vertices.append(point)
    earliest = min(walked, key=lambda item: item[0].order)[0]
    names = []
    seen = set()
    for edge, _forward in sorted(walked, key=lambda item: item[0].order):
        if edge.label not in seen:
            seen.add(edge.label)
            names.append(edge.label)
    kind = 'polygon' if _line_only(walked) else 'path'
    return ProfileLoop(
        label=', '.join(names),
        order=earliest.order,
        kind=kind,
        segments=tuple(segments),
        vertices=tuple(vertices),
        authored=True,
    )


def _invalid_chain_message(feature, sketch_name, open_groups, branching) -> str:
    def _fmt(groups, word):
        parts = ['(' + ', '.join(labels) + ')' for labels in groups]
        if len(parts) == 1:
            article = 'an' if word[:1].lower() in 'aeiou' else 'a'
            return f"{article} {word} {parts[0]}"
        return f"{word}s " + ' and '.join(parts)

    bits = []
    if open_groups:
        bits.append(_fmt(open_groups, 'open loop'))
    if branching:
        # A vertex shared by more than two edges is two loops crossing,
        # not a profile with a hole.
        bits.append(_fmt(branching, 'self-intersecting loop'))
    detail = ' and '.join(bits)
    return (
        f"'{feature}': sketch {sketch_name!r} has {detail}."
    )


def _overlap_message(feature, sketch_name, pairs) -> str:
    """Every intersecting pair, lower creation order first in each pair."""
    bits = [f"{left!r} and {right!r}" for left, right in pairs]
    if len(bits) == 1:
        listed = bits[0]
    else:
        listed = ', '.join(bits[:-1]) + ', and ' + bits[-1]
    return (
        f"'{feature}': sketch {sketch_name!r} loops {listed} "
        f"intersect or overlap."
    )


def _degenerate_message(feature, sketch_name, zeros, duplicates) -> str:
    bits = []
    if len(zeros) == 1:
        bits.append(f"a zero-length line ({zeros[0]})")
    elif zeros:
        bits.append(
            "zero-length lines (" + ', '.join(zeros) + ")"
        )
    if duplicates:
        pairs = [f"({left}, {right})" for left, right in duplicates]
        word = 'duplicate line' if len(pairs) == 1 else 'duplicate lines'
        bits.append(f"{word} " + ' and '.join(pairs))
    return (
        f"'{feature}': sketch {sketch_name!r} has {' and '.join(bits)}."
    )


def _self_cross_message(feature, sketch_name, loops) -> str:
    if len(loops) == 1:
        return (
            f"'{feature}': sketch {sketch_name!r} loop "
            f"{loops[0].label!r} crosses itself."
        )
    named = ', '.join(repr(loop.label) for loop in loops)
    return (
        f"'{feature}': sketch {sketch_name!r} loops {named} "
        f"cross themselves."
    )


def _loop_crosses_itself(loop: ProfileLoop) -> bool:
    """True when non-adjacent spans of one authored loop cross.

    Adjacent spans share a vertex, so that contact is a corner.
    Sharing an endpoint without crossing — a T, or two spans that
    only meet because a zero-length span sits between them — is not
    a crossing either. A circle or an ellipse has one span.
    """
    segments = loop.segments
    count = len(segments)
    if count < 4:
        return False
    for i in range(count):
        for j in range(i + 1, count):
            adjacent = j == i + 1 or (i == 0 and j == count - 1)
            if adjacent:
                continue
            if _spans_cross(segments[i], segments[j]):
                return True
    return False


def _spans_cross(left, right) -> bool:
    """True when two spans cross in their interiors."""
    if left[0] == 'line' and right[0] == 'line':
        return _proper_line_cross(left, right)
    if _share_span_end(left, right):
        return False
    return _segments_meet(left, right)


def _span_ends(segment) -> tuple:
    kind = segment[0]
    if kind == 'line':
        return ((segment[1], segment[2]), (segment[3], segment[4]))
    if kind == 'arc':
        _k, cx, cy, radius, start, sweep = segment
        return (
            (cx + radius * math.cos(start), cy + radius * math.sin(start)),
            (cx + radius * math.cos(start + sweep),
             cy + radius * math.sin(start + sweep)),
        )
    if kind in ('conic', 'parabola'):
        return ((segment[1], segment[2]), (segment[3], segment[4]))
    if kind == 'style_spline':
        poles = segment[1]
        start = (float(poles[0][0]), float(poles[0][1]))
        end = (float(poles[-1][0]), float(poles[-1][1]))
        if segment[3]:
            return (start, end)
        return (end, start)
    return ()


def _share_span_end(left, right) -> bool:
    ends = _span_ends(left)
    other = _span_ends(right)
    if not ends or not other:
        return False
    for a in ends:
        for b in other:
            if math.hypot(a[0] - b[0], a[1] - b[1]) <= _TOL_M:
                return True
    return False


def _proper_line_cross(left, right) -> bool:
    """True when two line spans cross, not merely touch at an end."""
    a = (left[1], left[2])
    b = (left[3], left[4])
    c = (right[1], right[2])
    d = (right[3], right[4])
    o1 = _orient(a, b, c)
    o2 = _orient(a, b, d)
    o3 = _orient(c, d, a)
    o4 = _orient(c, d, b)
    return o1 * o2 < 0.0 and o3 * o4 < 0.0


# What a profile may be, now that holes, islands, disjoint outers and
# closed arc chains build. A closed curve is named in the refusal
# rather than dropped.
_SUPPORTED_PROFILES = (
    "A closed loop of lines, arcs, conics and parabolas, a polyline, "
    "a circle, an ellipse, and nested or disjoint combinations of "
    "those are supported."
)


def _held_kinds(sk) -> str:
    """Entity kinds the sketch actually holds, in a stable order."""
    names = sorted(
        attr[1:] for attr in (
            '_arcs', '_circles', '_conics', '_curves', '_ellipses',
            '_lines', '_parabolas', '_polylines', '_style_splines', '_texts',
        )
        if getattr(sk, attr, None)
    )
    if not names:
        return 'no entities'
    if len(names) == 1:
        return names[0]
    return ', '.join(names[:-1]) + ' and ' + names[-1]


def _closed_curve_labels(sk) -> list[str]:
    """Names of closed curves, in sketch creation order."""
    index = _entity_index(sk)
    skip = _construction_ids(sk)
    curves = [
        curve for curve in getattr(sk, '_curves', {}).values()
        if getattr(curve, 'closed', False) and id(curve) not in skip
    ]
    curves.sort(key=lambda curve: (
        index.get(id(curve), 0), getattr(curve, 'name', '') or ''))
    return [
        _label_of(curve, index.get(id(curve), order), 'curve')
        for order, curve in enumerate(curves)
    ]


def _profile_capability_message(sk, feature, sketch_name, *,
                                closed_labels) -> str:
    """Name the kinds the sketch holds, and what a profile may be."""
    if len(closed_labels) == 1:
        detail = (
            f"closed curve {closed_labels[0]!r} is not a profile loop"
        )
    elif closed_labels:
        named = ', '.join(repr(label) for label in closed_labels)
        detail = f"closed curves {named} are not profile loops"
    else:
        detail = "it has no closed profile loop"
    return (
        f"'{feature}': sketch {sketch_name!r} holds {_held_kinds(sk)}, "
        f"and {detail}. {_SUPPORTED_PROFILES}"
    )


# ── Intersection and nesting ──────────────────────────────────────────────────

def nest_loops(loops: list[ProfileLoop], *, feature: str,
               sketch_name: str, relate=None) -> tuple[ClassifiedFace, ...]:
    """Even-odd faces from a pairwise ``relate(a, b)`` answer.

    ``relate`` returns ``a_inside_b``, ``b_inside_a``, ``disjoint`` or
    ``intersect``. The default is the pure-Python test. The OCC
    builder passes a classifier that asks ``BRepClass_FaceClassifier``
    where the smaller loop sits on the larger loop's face.
    """
    if relate is None:
        relate = _relation
    parents: list[list[int]] = [[] for _ in loops]
    overlaps = []
    for i, left in enumerate(loops):
        for j in range(i + 1, len(loops)):
            right = loops[j]
            relation = relate(left, right)
            if relation == 'intersect':
                first, second = ((left, right) if left.order <= right.order
                                 else (right, left))
                overlaps.append((first.label, second.label))
                continue
            if relation == 'a_inside_b':
                parents[i].append(j)
            elif relation == 'b_inside_a':
                parents[j].append(i)
    if overlaps:
        _fail(_overlap_message(feature, sketch_name, overlaps))
    depth = [len(containers) for containers in parents]
    faces: list[ClassifiedFace] = []
    for i, loop in enumerate(loops):
        if depth[i] % 2 != 0:
            continue
        holes = []
        for j, other in enumerate(loops):
            if depth[j] == depth[i] + 1 and i in parents[j]:
                holes.append(other)
        holes.sort(key=lambda item: (item.order, item.label))
        faces.append(ClassifiedFace(outer=loop, holes=tuple(holes)))
    faces.sort(key=lambda face: (face.outer.order, face.outer.label))
    return tuple(faces)


def _relation(a: ProfileLoop, b: ProfileLoop) -> str:
    """``a_inside_b``, ``b_inside_a``, ``disjoint`` or ``intersect``.

    Boundaries that meet are an intersection. Otherwise the smaller
    loop is tested against the larger one: a single interior point of
    the smaller loop decides containment. Testing both ways is wrong
    for a circle centred on a square, because the square's centroid
    sits inside the hole as well as inside the square.
    """
    if _boundaries_meet(a, b):
        return 'intersect'
    area_a = loop_abs_area_m2(a)
    area_b = loop_abs_area_m2(b)
    if area_a <= area_b:
        smaller, larger, contained = a, b, 'a_inside_b'
    else:
        smaller, larger, contained = b, a, 'b_inside_a'
    where = _locate(larger, _interior_point(smaller))
    if where == 'on':
        return 'intersect'
    if where == 'in':
        return contained
    return 'disjoint'


def _interior_point(loop: ProfileLoop) -> tuple[float, float]:
    if loop.kind == 'circle':
        return (loop.circle[0], loop.circle[1])
    if loop.kind == 'ellipse':
        return (loop.ellipse[0], loop.ellipse[1])
    verts = loop.vertices
    cx = sum(p[0] for p in verts) / len(verts)
    cy = sum(p[1] for p in verts) / len(verts)
    if _polygon_location(verts, (cx, cy)) == 'in':
        return (cx, cy)
    n = len(verts)
    for i in range(n):
        a = verts[i]
        b = verts[(i + 1) % n]
        c = verts[(i + 2) % n]
        cross = ((b[0] - a[0]) * (c[1] - a[1])
                 - (b[1] - a[1]) * (c[0] - a[0]))
        if abs(cross) < 1e-24:
            continue
        point = ((a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0)
        if _polygon_location(verts, point) == 'in':
            return point
    raise RuntimeError(
        f"loop {loop.label!r} has no interior point this classifier "
        f"can use"
    )


def _locate(loop: ProfileLoop, point) -> str:
    if loop.kind == 'circle':
        cx, cy, radius = loop.circle
        dist = math.hypot(point[0] - cx, point[1] - cy)
        if abs(dist - radius) <= _TOL_M:
            return 'on'
        return 'in' if dist < radius else 'out'
    if loop.kind == 'ellipse':
        return _ellipse_location(loop.ellipse, point)
    return _polygon_location(loop.vertices, point)


def _ellipse_location(ellipse, point) -> str:
    cx, cy, semi_a, semi_b, ang = ellipse
    dx, dy = point[0] - cx, point[1] - cy
    cos_a, sin_a = math.cos(ang), math.sin(ang)
    local_x = dx * cos_a + dy * sin_a
    local_y = -dx * sin_a + dy * cos_a
    if semi_a <= 0.0 or semi_b <= 0.0:
        return 'on'
    value = (local_x / semi_a) ** 2 + (local_y / semi_b) ** 2
    rho = math.sqrt(max(0.0, value))
    if abs(rho - 1.0) * min(semi_a, semi_b) <= _TOL_M:
        return 'on'
    return 'in' if value < 1.0 else 'out'


def _polygon_location(verts, point) -> str:
    if len(verts) < 3:
        return 'out'
    n = len(verts)
    for i in range(n):
        if _dist_point_seg(point, verts[i], verts[(i + 1) % n]) <= _TOL_M:
            return 'on'
    x, y = point
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = verts[i]
        xj, yj = verts[j]
        if (yi > y) != (yj > y):
            x_cross = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < x_cross:
                inside = not inside
        j = i
    return 'in' if inside else 'out'


# ── Boundary intersection ─────────────────────────────────────────────────────

def _boundaries_meet(a: ProfileLoop, b: ProfileLoop) -> bool:
    for left in a.segments:
        for right in b.segments:
            if _segments_meet(left, right):
                return True
    return False


def _segments_meet(left, right) -> bool:
    pair = (left[0], right[0])
    if pair == ('circle', 'circle'):
        return _circles_meet(left[1:3], left[3], right[1:3], right[3])
    if pair == ('circle', 'line'):
        return _segment_hits_circle(right, left[1:3], left[3])
    if pair == ('line', 'circle'):
        return _segment_hits_circle(left, right[1:3], right[3])
    if pair == ('line', 'line'):
        return _lines_meet(left, right)
    if pair == ('circle', 'arc'):
        return _circle_hits_arc(left, right)
    if pair == ('arc', 'circle'):
        return _circle_hits_arc(right, left)
    if pair == ('arc', 'arc'):
        return _arcs_meet(left, right)
    if pair == ('line', 'arc'):
        return _line_hits_arc(left, right)
    if pair == ('arc', 'line'):
        return _line_hits_arc(right, left)
    if 'ellipse' in pair:
        return _ellipse_pair_meets(left, right)
    if left[0] == 'style_spline' or right[0] == 'style_spline':
        lefts = (
            _style_spline_as_lines(left) if left[0] == 'style_spline'
            else (left,)
        )
        rights = (
            _style_spline_as_lines(right) if right[0] == 'style_spline'
            else (right,)
        )
        return any(
            _segments_meet(a, b) for a in lefts for b in rights
        )
    if left[0] in ('conic', 'parabola') or right[0] in ('conic', 'parabola'):
        return _sampled_segments_meet(left, right)
    return False


def _circles_meet(c1, r1, c2, r2) -> bool:
    dist = math.hypot(c1[0] - c2[0], c1[1] - c2[1])
    if dist > r1 + r2 + _TOL_M:
        return False
    if dist < abs(r1 - r2) - _TOL_M:
        return False
    return True


def _lines_meet(left, right) -> bool:
    a = (left[1], left[2])
    b = (left[3], left[4])
    c = (right[1], right[2])
    d = (right[3], right[4])
    o1 = _orient(a, b, c)
    o2 = _orient(a, b, d)
    o3 = _orient(c, d, a)
    o4 = _orient(c, d, b)
    if o1 * o2 < 0.0 and o3 * o4 < 0.0:
        return True
    if _dist_point_seg(c, a, b) <= _TOL_M:
        return True
    if _dist_point_seg(d, a, b) <= _TOL_M:
        return True
    if _dist_point_seg(a, c, d) <= _TOL_M:
        return True
    if _dist_point_seg(b, c, d) <= _TOL_M:
        return True
    return False


def _orient(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _dist_point_seg(p, a, b) -> float:
    abx, aby = b[0] - a[0], b[1] - a[1]
    ab2 = abx * abx + aby * aby
    if ab2 <= 0.0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = ((p[0] - a[0]) * abx + (p[1] - a[1]) * aby) / ab2
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    return math.hypot(p[0] - (a[0] + t * abx), p[1] - (a[1] + t * aby))


def _segment_hits_circle(segment, center, radius) -> bool:
    """True when the line segment meets the circle's boundary."""
    a = (segment[1], segment[2])
    b = (segment[3], segment[4])
    return _chord_hits_circle(a, b, center, radius)


def loop_interior_point(loop: ProfileLoop) -> tuple[float, float]:
    """A point in the interior of ``loop``, in metres."""
    return _interior_point(loop)


def loop_boundary_samples(loop: ProfileLoop) -> tuple:
    """Points on the wire, in metres, one per span of the loop.

    The OCC builder classifies each of these on the other loop's
    face. A sample that lands on that face is a tangent or an
    overlap; samples on both sides of it are a crossing.
    """
    if loop.kind == 'circle':
        cx, cy, radius = loop.circle
        return tuple(
            (cx + radius * math.cos(2.0 * math.pi * i / 8.0),
             cy + radius * math.sin(2.0 * math.pi * i / 8.0))
            for i in range(8)
        )
    if loop.kind == 'ellipse':
        return tuple(_ellipse_samples(
            ('ellipse', *loop.ellipse), 8))
    points = []
    for seg in loop.segments:
        kind = seg[0]
        if kind == 'line':
            points.append((
                0.5 * (seg[1] + seg[3]),
                0.5 * (seg[2] + seg[4]),
            ))
        elif kind == 'arc':
            _k, cx, cy, radius, start, sweep = seg
            ang = start + 0.5 * sweep
            points.append((
                cx + radius * math.cos(ang),
                cy + radius * math.sin(ang),
            ))
        elif kind == 'conic':
            samples = _conic_segment_samples(seg)
            points.append(samples[len(samples) // 2])
        elif kind == 'parabola':
            samples = _parabola_segment_samples(seg)
            points.append(samples[len(samples) // 2])
    return tuple(points)


def loops_touch(a: ProfileLoop, b: ProfileLoop) -> bool:
    """True when the two boundaries meet, including a tangent."""
    return _boundaries_meet(a, b)


def _chord_hits_circle(a, b, center, radius) -> bool:
    # Distance to the segment, not the discriminant. A tangent lands
    # a hair below zero from roundoff and would otherwise look like a
    # hole that clears the wall.
    if abs(_dist_point_seg(center, a, b) - radius) <= _TOL_M:
        return True
    dx, dy = b[0] - a[0], b[1] - a[1]
    fx, fy = a[0] - center[0], a[1] - center[1]
    quad_a = dx * dx + dy * dy
    quad_b = 2.0 * (fx * dx + fy * dy)
    quad_c = fx * fx + fy * fy - radius * radius
    if quad_a <= 0.0:
        return abs(math.hypot(fx, fy) - radius) <= _TOL_M
    disc = quad_b * quad_b - 4.0 * quad_a * quad_c
    # A near-tangent can land just below zero from roundoff.
    if disc < -1e-18:
        return False
    if disc < 0.0:
        disc = 0.0
    root = math.sqrt(disc)
    for t in ((-quad_b - root) / (2.0 * quad_a),
              (-quad_b + root) / (2.0 * quad_a)):
        if -1e-9 <= t <= 1.0 + 1e-9:
            return True
    return False


def _circle_hits_arc(circle, arc) -> bool:
    if _circles_meet(circle[1:3], circle[3], arc[1:3], arc[3]):
        if _same_circle(circle[1:3], circle[3], arc[1:3], arc[3]):
            return True
        points = _circle_circle_points(
            circle[1:3], circle[3], arc[1:3], arc[3])
        return any(_point_on_arc(point, arc) for point in points)
    return False


def _arcs_meet(left, right) -> bool:
    if not _circles_meet(left[1:3], left[3], right[1:3], right[3]):
        return False
    if _same_circle(left[1:3], left[3], right[1:3], right[3]):
        return _arc_angles_overlap(left, right)
    points = _circle_circle_points(left[1:3], left[3], right[1:3], right[3])
    return any(_point_on_arc(point, left) and _point_on_arc(point, right)
               for point in points)


def _line_hits_arc(line, arc) -> bool:
    a = (line[1], line[2])
    b = (line[3], line[4])
    ts = _circle_params_on_segment(a, b, arc[1:3], arc[3])
    for t in ts:
        point = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        if _point_on_arc(point, arc):
            return True
    return False


def _same_circle(c1, r1, c2, r2) -> bool:
    return (math.hypot(c1[0] - c2[0], c1[1] - c2[1]) <= _TOL_M
            and abs(r1 - r2) <= _TOL_M)


def _circle_circle_points(c1, r1, c2, r2):
    dx, dy = c2[0] - c1[0], c2[1] - c1[1]
    dist = math.hypot(dx, dy)
    if dist <= _TOL_M or dist > r1 + r2 + _TOL_M or dist < abs(r1 - r2) - _TOL_M:
        return []
    along = (r1 * r1 - r2 * r2 + dist * dist) / (2.0 * dist)
    height2 = r1 * r1 - along * along
    if height2 < 0.0:
        height2 = 0.0
    height = math.sqrt(height2)
    mx = c1[0] + along * dx / dist
    my = c1[1] + along * dy / dist
    rx = -dy * height / dist
    ry = dx * height / dist
    return [(mx + rx, my + ry), (mx - rx, my - ry)]


def _circle_params_on_segment(a, b, center, radius):
    dx, dy = b[0] - a[0], b[1] - a[1]
    fx, fy = a[0] - center[0], a[1] - center[1]
    quad_a = dx * dx + dy * dy
    if quad_a <= 0.0:
        return []
    quad_b = 2.0 * (fx * dx + fy * dy)
    quad_c = fx * fx + fy * fy - radius * radius
    disc = quad_b * quad_b - 4.0 * quad_a * quad_c
    if disc < -1e-18:
        return []
    if disc < 0.0:
        disc = 0.0
    root = math.sqrt(disc)
    out = []
    for t in ((-quad_b - root) / (2.0 * quad_a),
              (-quad_b + root) / (2.0 * quad_a)):
        if -1e-9 <= t <= 1.0 + 1e-9:
            out.append(min(1.0, max(0.0, t)))
    return out


def _point_on_arc(point, arc) -> bool:
    _kind, cx, cy, radius, start, sweep = arc
    if radius <= 0.0:
        return False
    ang = math.atan2(point[1] - cy, point[0] - cx)
    slack = max(1e-8, _TOL_M / radius)
    if sweep >= 0.0:
        if sweep >= 2.0 * math.pi - slack:
            return True
        delta = (ang - start) % (2.0 * math.pi)
        return delta <= sweep + slack
    if -sweep >= 2.0 * math.pi - slack:
        return True
    delta = (start - ang) % (2.0 * math.pi)
    return delta <= -sweep + slack


def _arc_angles_overlap(left, right) -> bool:
    """Two arcs of one circle overlap when a sample of one lies on the other."""
    for arc, other in ((left, right), (right, left)):
        _k, cx, cy, radius, start, sweep = arc
        for frac in (0.25, 0.5, 0.75):
            ang = start + sweep * frac
            point = (cx + radius * math.cos(ang), cy + radius * math.sin(ang))
            if _point_on_arc(point, other):
                return True
    return False


def _ellipse_pair_meets(left, right) -> bool:
    """Boundary contact between an ellipse and another segment.

    Circle/line/arc against an ellipse uses the ellipse implicit
    function. Two ellipses sample one boundary. A sample that lands
    on the other curve, or a sign change between samples, is contact.
    The sample step is fine next to ``_TOL_M``; anything closer than
    the chord sagitta is treated as a touch so a tangent is not nested.
    """
    if left[0] == 'ellipse' and right[0] != 'ellipse':
        return _curve_hits_ellipse(right, left)
    if right[0] == 'ellipse' and left[0] != 'ellipse':
        return _curve_hits_ellipse(left, right)
    if left[0] == 'ellipse' and right[0] == 'ellipse':
        return _sampled_curve_hits_ellipse(
            _ellipse_samples(left, 720), right, left)
    return False


def _curve_hits_ellipse(segment, ellipse) -> bool:
    kind = segment[0]
    if kind == 'line':
        return _line_hits_ellipse(segment, ellipse)
    if kind == 'circle':
        samples = _circle_samples(segment[1:3], segment[3], 720)
        return _sampled_curve_hits_ellipse(samples, ellipse, segment)
    if kind == 'arc':
        samples = _arc_samples(segment, 180)
        return _sampled_curve_hits_ellipse(samples, ellipse, segment)
    return False


def _line_hits_ellipse(segment, ellipse) -> bool:
    cx, cy, semi_a, semi_b, ang = ellipse[1:]
    if semi_a <= 0.0 or semi_b <= 0.0:
        return True
    cos_a, sin_a = math.cos(ang), math.sin(ang)

    def loc(x, y):
        dx, dy = x - cx, y - cy
        return (dx * cos_a + dy * sin_a, -dx * sin_a + dy * cos_a)

    la = loc(segment[1], segment[2])
    lb = loc(segment[3], segment[4])
    if _ellipse_value_on(la, semi_a, semi_b) or _ellipse_value_on(lb, semi_a, semi_b):
        return True
    dx, dy = lb[0] - la[0], lb[1] - la[1]
    quad_a = (dx * dx) / (semi_a * semi_a) + (dy * dy) / (semi_b * semi_b)
    quad_b = 2.0 * (la[0] * dx / (semi_a * semi_a)
                    + la[1] * dy / (semi_b * semi_b))
    quad_c = ((la[0] * la[0]) / (semi_a * semi_a)
              + (la[1] * la[1]) / (semi_b * semi_b) - 1.0)
    if quad_a <= 1e-30:
        if abs(quad_b) <= 1e-30:
            return abs(quad_c) <= 1e-9
        t = -quad_c / quad_b
        return 0.0 <= t <= 1.0
    disc = quad_b * quad_b - 4.0 * quad_a * quad_c
    if disc < -1e-18:
        return False
    if disc < 0.0:
        disc = 0.0
    root = math.sqrt(disc)
    for t in ((-quad_b - root) / (2.0 * quad_a),
              (-quad_b + root) / (2.0 * quad_a)):
        if -1e-9 <= t <= 1.0 + 1e-9:
            return True
    return False


def _ellipse_value_on(local, semi_a, semi_b) -> bool:
    value = (local[0] / semi_a) ** 2 + (local[1] / semi_b) ** 2
    rho = math.sqrt(max(0.0, value))
    return abs(rho - 1.0) * min(semi_a, semi_b) <= _TOL_M


def _implicit_ellipse(ellipse, point) -> float:
    cx, cy, semi_a, semi_b, ang = ellipse[1:]
    dx, dy = point[0] - cx, point[1] - cy
    cos_a, sin_a = math.cos(ang), math.sin(ang)
    local_x = dx * cos_a + dy * sin_a
    local_y = -dx * sin_a + dy * cos_a
    return (local_x / semi_a) ** 2 + (local_y / semi_b) ** 2 - 1.0


def _sampled_curve_hits_ellipse(samples, ellipse, source) -> bool:
    if len(samples) < 2:
        return False
    scale = min(abs(ellipse[3]), abs(ellipse[4]))
    # Chord sagitta of the sampled curve, so a tangent between samples
    # still counts as contact.
    if source[0] == 'circle':
        radius = source[3]
        n = len(samples)
    elif source[0] == 'arc':
        radius = source[3]
        n = len(samples)
    elif source[0] == 'ellipse':
        radius = max(abs(source[3]), abs(source[4]))
        n = len(samples)
    else:
        radius = scale
        n = len(samples)
    sagitta = radius * (math.pi / max(n, 1)) ** 2 / 2.0
    band = max(_TOL_M, sagitta)
    values = [_implicit_ellipse(ellipse, point) for point in samples]

    def on_curve(value):
        rho = math.sqrt(max(0.0, value + 1.0))
        return abs(rho - 1.0) * scale <= band

    if any(on_curve(value) for value in values):
        return True
    for i, value in enumerate(values):
        nxt = values[(i + 1) % len(values)]
        if value * nxt < 0.0:
            return True
    return False


def _circle_samples(center, radius, n):
    return [
        (center[0] + radius * math.cos(2.0 * math.pi * i / n),
         center[1] + radius * math.sin(2.0 * math.pi * i / n))
        for i in range(n)
    ]


def _arc_samples(arc, n):
    _k, cx, cy, radius, start, sweep = arc
    count = max(4, n)
    return [
        (cx + radius * math.cos(start + sweep * i / count),
         cy + radius * math.sin(start + sweep * i / count))
        for i in range(count + 1)
    ]


def _ellipse_samples(ellipse, n):
    _k, cx, cy, semi_a, semi_b, ang = ellipse
    cos_a, sin_a = math.cos(ang), math.sin(ang)
    pts = []
    for i in range(n):
        t = 2.0 * math.pi * i / n
        x = semi_a * math.cos(t)
        y = semi_b * math.sin(t)
        pts.append((cx + x * cos_a - y * sin_a,
                    cy + x * sin_a + y * cos_a))
    return pts


def _path_signed_area(segments) -> float:
    """Signed area via Green's theorem, in square metres."""
    if len(segments) == 1 and segments[0][0] == 'circle':
        _k, _cx, _cy, radius = segments[0]
        return math.pi * radius * radius
    if len(segments) == 1 and segments[0][0] == 'ellipse':
        _k, _cx, _cy, semi_a, semi_b, _ang = segments[0]
        return math.pi * abs(semi_a * semi_b)
    total = 0.0
    for seg in segments:
        kind = seg[0]
        if kind == 'line':
            _k, x0, y0, x1, y1 = seg
            total += x0 * y1 - x1 * y0
        elif kind == 'arc':
            _k, cx, cy, radius, start, sweep = seg
            end = start + sweep
            total += radius * (
                cx * (math.sin(end) - math.sin(start))
                - cy * (math.cos(end) - math.cos(start))
                + radius * sweep
            )
        elif kind == 'circle':
            _k, _cx, _cy, radius = seg
            total += 2.0 * math.pi * radius * radius
        elif kind in ('conic', 'parabola'):
            samples = (_conic_segment_samples(seg) if kind == 'conic'
                       else _parabola_segment_samples(seg))
            for i in range(len(samples) - 1):
                x0, y0 = samples[i]
                x1, y1 = samples[i + 1]
                total += x0 * y1 - x1 * y0
        elif kind == 'style_spline':
            for _k, x0, y0, x1, y1 in _style_spline_as_lines(seg):
                total += x0 * y1 - x1 * y0
    return 0.5 * total


def _conic_segment_samples(seg, n: int = 16) -> list:
    from kenforma.sketch._conic import conic_samples

    _k, x0, y0, x1, y1, ax, ay, rho = seg
    return conic_samples((x0, y0), (ax, ay), (x1, y1), float(rho), n)


def _parabola_segment_samples(seg, n: int = 16) -> list:
    from kenforma.sketch._conic import parabola_parameter, parabola_samples

    _k, x0, y0, x1, y1, fx, fy, vx, vy = seg
    focus, vertex = (fx, fy), (vx, vy)
    u0 = parabola_parameter(focus, vertex, (x0, y0))
    u1 = parabola_parameter(focus, vertex, (x1, y1))
    if u0 is None or u1 is None:
        return [(x0, y0), (x1, y1)]
    return parabola_samples(focus, vertex, u0, u1, n)


def _sampled_segments_meet(left, right) -> bool:
    """Chord-chain intersection for conic / parabola spans."""
    a = _segment_polyline(left)
    b = _segment_polyline(right)
    if len(a) < 2 or len(b) < 2:
        return False
    for i in range(len(a) - 1):
        chord_a = ('line', a[i][0], a[i][1], a[i + 1][0], a[i + 1][1])
        for j in range(len(b) - 1):
            chord_b = ('line', b[j][0], b[j][1], b[j + 1][0], b[j + 1][1])
            if _lines_meet(chord_a, chord_b):
                return True
    return False


def _segment_polyline(seg) -> list:
    kind = seg[0]
    if kind == 'line':
        return [(seg[1], seg[2]), (seg[3], seg[4])]
    if kind == 'conic':
        return _conic_segment_samples(seg)
    if kind == 'parabola':
        return _parabola_segment_samples(seg)
    if kind == 'arc':
        _k, cx, cy, radius, start, sweep = seg
        n = max(8, int(abs(sweep) / (math.pi / 16)))
        return [
            (cx + radius * math.cos(start + sweep * i / n),
             cy + radius * math.sin(start + sweep * i / n))
            for i in range(n + 1)
        ]
    return []
