"""First-pass orthogonal layout: Graphviz when available, else deterministic."""

from __future__ import annotations

import subprocess
from collections import defaultdict
from dataclasses import dataclass, field

from kenforma.pid.deps import GRAPHVIZ_SKIP, graphviz_dot, require_networkx
from kenforma.pid.geom import (
    CLEARANCE,
    boxes_overlap,
    font_for,
    measured_label_box,
    segment_hits_box,
    string_width,
    symbol_box,
    text_height,
    wrap_text,
)
from kenforma.pid.model import (
    INSTRUMENT_TYPES,
    RELIEF_TYPES,
    VENT_TYPES,
    PidProject,
    Tag,
)

GRAPHVIZ_FOOTER = 'Graphviz not on PATH'

SYMBOL_SIZE = {
    'tank': (72.0, 96.0),
    'vessel': (72.0, 96.0),
    'pump': (48.0, 48.0),
    'heat_exchanger': (88.0, 56.0),
    'exchanger': (88.0, 56.0),
    'isolation_valve': (40.0, 28.0),
    'valve': (40.0, 28.0),
    'check_valve': (40.0, 28.0),
    'control_valve': (40.0, 36.0),
    'relief': (40.0, 40.0),
    'flow_element': (44.0, 32.0),
    'vent': (32.0, 44.0),
    'off_sheet': (48.0, 28.0),
}
DEFAULT_SYMBOL = (36.0, 36.0)
INSTRUMENT_SIZE = (34.0, 34.0)

SPACING_X = 148.0
SPACING_Y = 120.0
ORIGIN_X = 90.0
ORIGIN_Y = 320.0
CANVAS_W = 1224.0
CANVAS_H = 792.0
LABEL_W = 88.0
LABEL_H = 14.0
HOP_RADIUS = 7.0
MIN_STRAIGHT = 24.0
INSTRUMENT_DX = 110.0
INSTRUMENT_DY = 92.0
NOTES_BAND_TOP = 118.0
SIZE_LABEL_MAX_W = 150.0
NOTE_MAX_W = 1100.0


@dataclass(frozen=True)
class Point:
    x: float
    y: float


@dataclass
class LabelBox:
    text: str
    x: float
    y: float
    w: float
    h: float
    kind: str = 'tag'
    font_name: str | None = None
    font_size: float | None = None
    align: str | None = None


@dataclass
class Symbol:
    tag: str
    kind: str
    x: float
    y: float
    w: float
    h: float
    is_vent: bool = False
    is_off_sheet: bool = False


@dataclass
class Segment:
    a: Point
    b: Point
    line_id: str
    kind: str = 'process'
    hops: tuple[Point, ...] = ()


@dataclass
class Layout:
    symbols: list[Symbol]
    segments: list[Segment]
    labels: list[LabelBox]
    off_sheet_flags: list[str]
    engine: str
    notes: list[str] = field(default_factory=list)
    engine_note: str = ''
    width: float = CANVAS_W
    height: float = CANVAS_H


def symbol_size(tag: Tag) -> tuple[float, float]:
    if tag.type in INSTRUMENT_TYPES:
        return INSTRUMENT_SIZE
    return SYMBOL_SIZE.get(tag.type, DEFAULT_SYMBOL)


PROCESS_ROW_TYPES = frozenset({
    'tank', 'vessel', 'pump', 'heat_exchanger', 'exchanger',
    'isolation_valve', 'valve', 'check_valve', 'control_valve',
    'flow_element', 'off_sheet',
})
UPPER_TYPES = INSTRUMENT_TYPES | VENT_TYPES | RELIEF_TYPES
RETURN_Y_OFFSET = 110.0
BRANCH_Y_OFFSET = 165.0
VENT_Y_OFFSET = 262.0
VENT_X_OFFSET = 82.0


def _port_point(symbol: Symbol, port: str) -> Point:
    cx = symbol.x + symbol.w / 2.0
    cy = symbol.y + symbol.h / 2.0
    name = port.lower()
    if symbol.is_vent or symbol.kind == 'vent':
        if name in {'inlet', 'in', 'bottom'}:
            return Point(cx, symbol.y)
        if name in {'outlet', 'out', 'top'}:
            return Point(cx, symbol.y + symbol.h)
    if name in {'makeup'}:
        return Point(symbol.x, cy)
    if name in {'return', 'bottom', 'drain'}:
        return Point(cx, symbol.y)
    if name in {'inlet', 'in', 'suction'}:
        return Point(symbol.x, cy)
    if name in {'outlet', 'out', 'discharge'}:
        return Point(symbol.x + symbol.w, cy)
    if name in {'tap', 'vent', 'signal', 'top', 'outlet_vent'}:
        return Point(cx, symbol.y + symbol.h)
    if name.endswith('inlet') or name.endswith('_in'):
        return Point(symbol.x, cy)
    if name.endswith('outlet') or name.endswith('_out'):
        return Point(symbol.x + symbol.w, cy)
    return Point(cx, cy)


def _route(a: Point, b: Point, src: Symbol, dst: Symbol, from_port: str, to_port: str) -> list[Point]:
    """Orthogonal route. Reverse-flow drops below; branches jog above the source."""
    if abs(a.x - b.x) < 1e-6 and abs(a.y - b.y) < 1e-6:
        return [a, b]
    going_back = b.x < a.x - 24.0 and dst.kind in {'tank', 'vessel'}
    going_up = b.y > a.y + 20.0
    going_down = b.y < a.y - 20.0
    if going_back or from_port.lower() == 'return' or to_port.lower() == 'return':
        y_low = min(a.y, b.y, ORIGIN_Y) - RETURN_Y_OFFSET
        return [a, Point(a.x, y_low), Point(b.x, y_low), b]
    if going_up and dst.kind in UPPER_TYPES:
        # Unique jog height per destination so two branches off one body
        # do not share a collinear run (touching_lines).
        offset = (sum(ord(ch) for ch in dst.tag) % 6) * 7.0
        leave_y = max(a.y, src.y + src.h) + 16.0 + offset
        if abs(a.x - b.x) < 1e-6:
            return [a, b]
        return [a, Point(a.x, leave_y), Point(b.x, leave_y), b]
    if going_down and src.kind in UPPER_TYPES:
        return [a, Point(b.x, a.y), b]
    if abs(a.y - b.y) < 1e-6 or abs(a.x - b.x) < 1e-6:
        return [a, b]
    mid_x = a.x + (b.x - a.x) * 0.5
    if abs(mid_x - a.x) < MIN_STRAIGHT:
        mid_x = a.x + (MIN_STRAIGHT if b.x >= a.x else -MIN_STRAIGHT)
    return [a, Point(mid_x, a.y), Point(mid_x, b.y), b]


def _segments_from_points(points: list[Point], line_id: str, kind: str) -> list[Segment]:
    out: list[Segment] = []
    for left, right in zip(points, points[1:]):
        if abs(left.x - right.x) < 1e-9 and abs(left.y - right.y) < 1e-9:
            continue
        out.append(Segment(a=left, b=right, line_id=line_id, kind=kind))
    return out


def _crossing_point(s1: Segment, s2: Segment) -> Point | None:
    x1, y1, x2, y2 = s1.a.x, s1.a.y, s1.b.x, s1.b.y
    x3, y3, x4, y4 = s2.a.x, s2.a.y, s2.b.x, s2.b.y
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-9:
        return None
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
    u = ((x1 - x3) * (y1 - y2) - (y1 - y3) * (x1 - x2)) / den
    if t <= 0.05 or t >= 0.95 or u <= 0.05 or u >= 0.95:
        return None
    return Point(x1 + t * (x2 - x1), y1 + t * (y2 - y1))


def _add_hops(segments: list[Segment]) -> list[Segment]:
    hops_for: dict[int, list[Point]] = {}
    for i, left in enumerate(segments):
        if left.kind == 'signal':
            continue
        for j, right in enumerate(segments):
            if j <= i or right.kind == 'signal' or left.line_id == right.line_id:
                continue
            cross = _crossing_point(left, right)
            if cross is None:
                continue
            # Hop the later (typically branch) segment.
            hops_for.setdefault(j, []).append(cross)
            hops_for.setdefault(i, []).append(cross)
    out: list[Segment] = []
    for index, seg in enumerate(segments):
        hops = tuple(hops_for.get(index, ()))
        out.append(Segment(a=seg.a, b=seg.b, line_id=seg.line_id, kind=seg.kind, hops=hops))
    return out


def _make_label(text: str, x: float, y: float, kind: str, align: str) -> LabelBox:
    font, size = font_for(kind)
    width = string_width(text, font, size)
    height = text_height(font, size)
    if align == 'center':
        return LabelBox(text, x - width / 2.0, y, width, height, kind, font, size, 'center')
    if align == 'right':
        return LabelBox(text, x - width, y, width, height, kind, font, size, 'right')
    return LabelBox(text, x, y, width, height, kind, font, size, 'left')


def _label_hits(
    box: LabelBox,
    labels: list[LabelBox],
    symbols: list[Symbol],
    segments: list[Segment],
) -> bool:
    measured = measured_label_box(box)
    if measured.x < 22 or measured.y < 20 or measured.x2 > CANVAS_W - 22 or measured.y2 > CANVAS_H - 22:
        return True
    for other in labels:
        if boxes_overlap(measured, measured_label_box(other), CLEARANCE):
            return True
    for symbol in symbols:
        if boxes_overlap(measured, symbol_box(symbol), CLEARANCE):
            return True
    for seg in segments:
        if segment_hits_box(seg, measured, CLEARANCE):
            return True
    return False


def _nudge_label(
    seed: LabelBox,
    labels: list[LabelBox],
    symbols: list[Symbol],
    segments: list[Segment],
) -> LabelBox:
    if not _label_hits(seed, labels, symbols, segments):
        return seed
    for dy in range(0, 160, 6):
        for dx in (0, 8, -8, 16, -16, 24, -24, 36, -36, 48, -48, 64, -64, 80, -80):
            signs = ((1, 1), (1, -1)) if dy else ((1, 1),)
            for sign in signs:
                cand = LabelBox(
                    seed.text,
                    seed.x + dx * sign[0],
                    seed.y + dy * sign[1],
                    seed.w,
                    seed.h,
                    seed.kind,
                    seed.font_name,
                    seed.font_size,
                    seed.align,
                )
                if cand.y < NOTES_BAND_TOP and seed.kind not in {'note', 'note_header', 'footer'}:
                    continue
                if not _label_hits(cand, labels, symbols, segments):
                    return cand
    return seed


def _place_labels(symbols: list[Symbol], segments: list[Segment], project: PidProject) -> list[LabelBox]:
    labels: list[LabelBox] = []
    for symbol in symbols:
        tag = project.tag(symbol.tag)
        cx = symbol.x + symbol.w / 2.0
        cy = symbol.y + symbol.h / 2.0
        font, size = font_for('tag')
        height = text_height(font, size)
        if symbol.is_vent:
            seed = _make_label(
                symbol.tag,
                symbol.x + symbol.w + CLEARANCE + 6.0,
                cy - height / 2.0,
                'tag',
                'left',
            )
        else:
            seed = _make_label(
                symbol.tag,
                cx,
                symbol.y - height - CLEARANCE - 3.0,
                'tag',
                'center',
            )
        box = _nudge_label(seed, labels, symbols, segments)
        labels.append(box)
        if tag is not None and tag.size and tag.type in {'tank', 'vessel', 'pump'}:
            font, size = font_for('size')
            line_h = text_height(font, size)
            wrapped = wrap_text(tag.size, SIZE_LABEL_MAX_W, font, size)
            cursor_y = box.y - line_h - 3.0
            for line in wrapped:
                size_box = _nudge_label(
                    _make_label(line, cx, cursor_y, 'size', 'center'),
                    labels,
                    symbols,
                    segments,
                )
                labels.append(size_box)
                cursor_y = size_box.y - line_h - 3.0
    seen_lines: set[str] = set()
    longest: dict[str, Segment] = {}
    for seg in segments:
        if seg.kind == 'signal' or not seg.line_id:
            continue
        length = abs(seg.a.x - seg.b.x) + abs(seg.a.y - seg.b.y)
        prev = longest.get(seg.line_id)
        prev_len = 0.0 if prev is None else abs(prev.a.x - prev.b.x) + abs(prev.a.y - prev.b.y)
        if length >= 56.0 and length >= prev_len:
            longest[seg.line_id] = seg
    for line_id, seg in longest.items():
        if line_id in seen_lines:
            continue
        seen_lines.add(line_id)
        font, size = font_for('line')
        width = string_width(line_id, font, size)
        height = text_height(font, size)
        mx = 0.5 * (seg.a.x + seg.b.x)
        my = 0.5 * (seg.a.y + seg.b.y)
        horizontal = abs(seg.a.y - seg.b.y) < 1e-6
        if horizontal:
            seed = _make_label(
                line_id,
                mx,
                my + CLEARANCE + 5.0,
                'line',
                'center',
            )
        else:
            seed = _make_label(
                line_id,
                mx + CLEARANCE + 6.0 + width / 2.0,
                my - height / 2.0,
                'line',
                'center',
            )
        labels.append(_nudge_label(seed, labels, symbols, segments))
    return labels


def _place_annotations(
    project: PidProject,
    engine: str,
    n_symbols: int,
    notes: list[str],
    symbols: list[Symbol],
    segments: list[Segment],
    labels: list[LabelBox],
    engine_note: str = '',
) -> list[LabelBox]:
    extra: list[LabelBox] = []
    title = _make_label(project.title, 36.0, CANVAS_H - 54.0, 'title', 'left')
    extra.append(title)
    subtitle = (
        f'Sheet {project.sheet}  ·  {project.pass_id}  ·  '
        'units: imperial first (SI in parentheses)'
    )
    extra.append(_make_label(subtitle, 36.0, CANVAS_H - 70.0, 'subtitle', 'left'))
    banner = _make_label('GENERATED — do not hand-edit', CANVAS_W - 36.0, CANVAS_H - 54.0, 'banner', 'right')
    extra.append(banner)

    engine_text = f'{engine} ({GRAPHVIZ_FOOTER})' if engine_note else engine
    footer_text = f'Layout: {engine_text}  ·  {n_symbols} tags  ·  {project.pass_id}'
    footer = _make_label(footer_text, 36.0, 24.0, 'footer', 'left')
    extra.append(footer)

    items: list[tuple[str, str]] = [('Notes', 'note_header')]
    note_font, note_size = font_for('note')
    for index, text in enumerate(notes):
        wrapped = wrap_text(f'{index + 1}. {text}', NOTE_MAX_W, note_font, note_size)
        for line in wrapped:
            items.append((line, 'note'))
    cursor = footer.y + footer.h + CLEARANCE + 8.0
    placed_notes: list[LabelBox] = []
    for text, kind in reversed(items):
        font, size = font_for(kind)
        height = text_height(font, size)
        placed_notes.append(_make_label(text, 36.0, cursor, kind, 'left'))
        cursor += height + CLEARANCE + 2.0
    extra.extend(placed_notes)
    # Annotations sit in a reserved band; they still participate in overlap checks.
    _ = (symbols, segments, labels)
    return extra


def _fallback_positions(project: PidProject) -> dict[str, Point]:
    nx = require_networkx()
    graph = nx.Graph()
    live = list(project.live_tags())
    for tag in live:
        graph.add_node(tag.tag)
    for edge in project.process_connections():
        if project.tag(edge.from_ref.tag) and project.tag(edge.to_ref.tag):
            if project.tag(edge.from_ref.tag).live and project.tag(edge.to_ref.tag).live:
                graph.add_edge(edge.from_ref.tag, edge.to_ref.tag)
    seeds = [
        tag.tag for tag in live
        if tag.type in {'off_sheet', 'tank', 'vessel'}
    ]
    if not seeds and live:
        seeds = [live[0].tag]
    dist: dict[str, int] = {}
    for seed in seeds:
        if seed not in graph:
            continue
        for node, value in nx.single_source_shortest_path_length(graph, seed).items():
            dist[node] = min(value, dist.get(node, value))
    for tag in live:
        dist.setdefault(tag.tag, 0)
    layers: dict[int, list[str]] = {}
    for name, depth in dist.items():
        layers.setdefault(depth, []).append(name)
    positions: dict[str, Point] = {}
    for depth in sorted(layers):
        names = sorted(layers[depth])
        # Instruments, vents, reliefs sit above the process run.
        process_row = []
        upper_row = []
        for name in names:
            tag = project.tag(name)
            if tag is None:
                process_row.append(name)
                continue
            if tag.type in PROCESS_ROW_TYPES:
                process_row.append(name)
            elif tag.type in INSTRUMENT_TYPES | VENT_TYPES | RELIEF_TYPES:
                upper_row.append(name)
            else:
                process_row.append(name)
        for index, name in enumerate(process_row):
            positions[name] = Point(ORIGIN_X + depth * SPACING_X, ORIGIN_Y + index * 20.0)
        for index, name in enumerate(upper_row):
            parent_x = ORIGIN_X + depth * SPACING_X
            col = index % 2
            row = index // 2
            positions[name] = Point(
                parent_x + (col - 0.5) * INSTRUMENT_DX,
                ORIGIN_Y + BRANCH_Y_OFFSET + row * INSTRUMENT_DY,
            )
    return positions


def _parse_plain(text: str) -> dict[str, Point]:
    positions: dict[str, Point] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 4 or parts[0] != 'node':
            continue
        name = parts[1].strip('"')
        try:
            x = float(parts[2])
            y = float(parts[3])
        except ValueError:
            continue
        positions[name] = Point(x, y)
    return positions


def _graphviz_positions(project: PidProject) -> dict[str, Point] | None:
    dot = graphviz_dot()
    if dot is None:
        return None
    lines = [
        'graph pid {',
        '  graph [rankdir=LR, splines=ortho, nodesep=0.8, ranksep=1.2];',
        '  node [shape=box, width=1.1, height=0.6, fontsize=10];',
    ]
    for tag in project.live_tags():
        safe = tag.tag.replace('"', '')
        lines.append(f'  "{safe}" [label="{safe}"];')
    for edge in project.process_connections():
        if _is_return_edge(edge):
            continue
        a = project.tag(edge.from_ref.tag)
        b = project.tag(edge.to_ref.tag)
        if a is None or b is None or not a.live or not b.live:
            continue
        lines.append(f'  "{a.tag}" -- "{b.tag}";')
    lines.append('}')
    try:
        completed = subprocess.run(
            [dot, '-Tplain'],
            input='\n'.join(lines),
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0 or not completed.stdout.strip():
        return None
    raw = _parse_plain(completed.stdout)
    if not raw:
        return None
    xs = [p.x for p in raw.values()]
    ys = [p.y for p in raw.values()]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    scaled: dict[str, Point] = {}
    for name, point in raw.items():
        x = ORIGIN_X + (point.x - min_x) / span_x * (len(raw) * 70.0)
        y = ORIGIN_Y + (point.y - min_y) / span_y * 180.0
        scaled[name] = Point(x, y)
    # Enforce a minimum horizontal gap so labels do not sit on each other.
    ordered = sorted(scaled.items(), key=lambda item: item[1].x)
    last_x = None
    for name, point in ordered:
        x = point.x
        if last_x is not None and x - last_x < 90.0:
            x = last_x + 90.0
        scaled[name] = Point(x, point.y)
        last_x = x
    return scaled


def _is_return_edge(edge) -> bool:
    return edge.to_ref.port.lower() == 'return' or edge.from_ref.port.lower() == 'return'


def _process_sequence(project: PidProject) -> list[str]:
    """Left-to-right process order, ignoring loop-closing return edges."""
    nx = require_networkx()
    graph = nx.DiGraph()
    names: list[str] = []
    for tag in project.live_tags():
        if tag.type in PROCESS_ROW_TYPES:
            graph.add_node(tag.tag)
            names.append(tag.tag)
    for edge in project.process_connections():
        if _is_return_edge(edge):
            continue
        if edge.from_ref.tag in graph and edge.to_ref.tag in graph:
            graph.add_edge(edge.from_ref.tag, edge.to_ref.tag)
    seeds = [name for name in names if project.tag(name).type == 'off_sheet']
    if not seeds:
        seeds = [name for name in names if project.tag(name).type in {'tank', 'vessel'}]
    if not seeds and names:
        seeds = [names[0]]
    order: list[str] = []
    seen: set[str] = set()
    for seed in seeds:
        if seed not in graph:
            continue
        for node in nx.bfs_tree(graph, seed):
            if node not in seen:
                seen.add(node)
                order.append(node)
    for name in names:
        if name not in seen:
            order.append(name)
    return order


def _connected_anchor(project: PidProject, name: str, snapped: dict[str, Point]) -> float:
    for edge in project.connections:
        other = None
        if edge.to_ref.tag == name and edge.from_ref.tag in snapped:
            other = edge.from_ref.tag
        elif edge.from_ref.tag == name and edge.to_ref.tag in snapped:
            other = edge.to_ref.tag
        if other is not None:
            return snapped[other].x
    return ORIGIN_X


def _process_anchor_name(project: PidProject, name: str, process_names: set[str], depth: int = 0) -> str | None:
    if name in process_names:
        return name
    if depth > 8:
        return None
    for edge in project.connections:
        other = None
        if edge.to_ref.tag == name:
            other = edge.from_ref.tag
        elif edge.from_ref.tag == name:
            other = edge.to_ref.tag
        if other is None or other == name:
            continue
        if other in process_names:
            return other
        found = _process_anchor_name(project, other, process_names, depth + 1)
        if found:
            return found
    return None


def _snap_rows(project: PidProject, positions: dict[str, Point]) -> dict[str, Point]:
    """Keep the process run on one row; instruments/relief/vent above it."""
    process = []
    instruments = []
    reliefs = []
    vents = []
    for tag in project.live_tags():
        point = positions.get(tag.tag, Point(ORIGIN_X, ORIGIN_Y))
        if tag.type in VENT_TYPES:
            vents.append((tag.tag, point))
        elif tag.type in RELIEF_TYPES:
            reliefs.append((tag.tag, point))
        elif tag.type in PROCESS_ROW_TYPES:
            process.append((tag.tag, point))
        elif tag.type in INSTRUMENT_TYPES:
            instruments.append((tag.tag, point))
        else:
            process.append((tag.tag, point))
    sequence = _process_sequence(project)
    rank = {name: index for index, name in enumerate(sequence)}
    process.sort(key=lambda item: rank.get(item[0], 10_000))
    snapped: dict[str, Point] = {}
    x = ORIGIN_X
    for name, _point in process:
        snapped[name] = Point(x, ORIGIN_Y)
        x += SPACING_X
    process_names = {name for name, _point in process}

    occupied: list[Point] = []
    min_dx = 84.0
    min_dy = 82.0

    def _take(preferred_x: float, preferred_y: float) -> Point:
        for row in range(0, 8):
            y = preferred_y + row * INSTRUMENT_DY
            if y > CANVAS_H - 120:
                continue
            for dx in (0.0, 90.0, -90.0, 180.0, -180.0, 270.0, -270.0, 45.0, -45.0):
                x = preferred_x + dx
                if x < 50.0 or x > CANVAS_W - 50.0:
                    continue
                if all(abs(x - other.x) >= min_dx or abs(y - other.y) >= min_dy for other in occupied):
                    point = Point(x, y)
                    occupied.append(point)
                    return point
        point = Point(preferred_x, preferred_y)
        occupied.append(point)
        return point

    for name, _point in sorted(reliefs, key=lambda item: item[0]):
        parent_x = _connected_anchor(project, name, snapped)
        snapped[name] = _take(parent_x, ORIGIN_Y + BRANCH_Y_OFFSET)

    groups: dict[str, list[str]] = defaultdict(list)
    ungrouped: list[str] = []
    for name, _point in instruments:
        anchor = _process_anchor_name(project, name, process_names) or ''
        if anchor and anchor in snapped:
            groups[anchor].append(name)
        else:
            ungrouped.append(name)
    for anchor, names in groups.items():
        names.sort()
        ax = snapped[anchor].x
        for index, name in enumerate(names):
            row = index // 2
            col = index % 2
            preferred_x = ax + (col - 0.5) * INSTRUMENT_DX if len(names) > 1 else ax
            snapped[name] = _take(preferred_x, ORIGIN_Y + BRANCH_Y_OFFSET + row * INSTRUMENT_DY)
    for index, name in enumerate(sorted(ungrouped)):
        snapped[name] = _take(
            ORIGIN_X + index * INSTRUMENT_DX,
            ORIGIN_Y + BRANCH_Y_OFFSET + 2 * INSTRUMENT_DY,
        )

    for name, _point in vents:
        parent_x = _connected_anchor(project, name, snapped)
        snapped[name] = _take(parent_x + VENT_X_OFFSET, ORIGIN_Y + VENT_Y_OFFSET)
    return snapped


def build_layout(project: PidProject, prefer_graphviz: bool = True) -> Layout:
    engine = 'fallback'
    positions = None
    if prefer_graphviz:
        positions = _graphviz_positions(project)
        if positions is not None:
            engine = 'graphviz'
    if positions is None:
        positions = _fallback_positions(project)
    positions = _snap_rows(project, positions)
    symbols: list[Symbol] = []
    by_tag: dict[str, Symbol] = {}
    for tag in project.live_tags():
        width, height = symbol_size(tag)
        point = positions.get(tag.tag, Point(ORIGIN_X, ORIGIN_Y))
        symbol = Symbol(
            tag=tag.tag,
            kind=tag.type,
            x=point.x - width / 2.0,
            y=point.y - height / 2.0,
            w=width,
            h=height,
            is_vent=tag.type in VENT_TYPES,
            is_off_sheet=tag.type == 'off_sheet',
        )
        symbols.append(symbol)
        by_tag[tag.tag] = symbol
    segments: list[Segment] = []
    off_sheet_flags: list[str] = []
    for edge in project.connections:
        src = by_tag.get(edge.from_ref.tag)
        dst = by_tag.get(edge.to_ref.tag)
        if src is None or dst is None:
            continue
        start = _port_point(src, edge.from_ref.port)
        end = _port_point(dst, edge.to_ref.port)
        points = _route(start, end, src, dst, edge.from_ref.port, edge.to_ref.port)
        line_id = edge.line_number or f'{edge.from_ref.tag}-{edge.to_ref.tag}'
        kind = 'signal' if edge.kind == 'signal' else 'process'
        segments.extend(_segments_from_points(points, line_id, kind))
        if edge.off_sheet:
            off_sheet_flags.append(edge.line_number or src.tag)
            off_sheet_flags.append(src.tag if src.is_off_sheet else dst.tag)
    segments = _add_hops(segments)
    labels = _place_labels(symbols, segments, project)
    notes = [note.text for note in project.notes]
    engine_note = ''
    if engine == 'fallback' and prefer_graphviz and graphviz_dot() is None:
        engine_note = GRAPHVIZ_SKIP
    labels.extend(_place_annotations(
        project, engine, len(symbols), notes, symbols, segments, labels,
        engine_note,
    ))
    return Layout(
        symbols=symbols,
        segments=segments,
        labels=labels,
        off_sheet_flags=sorted({flag for flag in off_sheet_flags if flag}),
        engine=engine,
        notes=notes,
        engine_note=engine_note,
    )
