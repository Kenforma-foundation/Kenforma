"""Graph, drawing, consistency, and contradiction checks.

Every issue is reported. Nothing is silently resolved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from kenforma.pid.deps import require_networkx
from kenforma.pid.geom import (
    CLEARANCE,
    boxes_overlap,
    measured_label_box,
    point_in_box,
    segment_hits_box,
    symbol_box,
)
from kenforma.pid.model import (
    ALLOWED_CITATION_LABELS,
    RELIEF_TYPES,
    TAP_TYPES,
    TERMINAL_TYPES,
    VALVE_TYPES,
    VENT_TYPES,
    Connection,
    PidProject,
    iter_named_note_tags,
)

UNIT_TOKEN = re.compile(
    r'\b(in|inch|gal|psi|lb|atm|pn|mm|cm|m|l|kpa|bar|deg|°[fc]|f|c)\b',
    re.I,
)


@dataclass(frozen=True)
class CheckIssue:
    code: str
    message: str
    refs: tuple[str, ...] = ()

    def line(self) -> str:
        extra = f" [{', '.join(self.refs)}]" if self.refs else ''
        return f'{self.code}: {self.message}{extra}'


@dataclass
class CheckReport:
    issues: list[CheckIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues

    def add(self, code: str, message: str, *refs: str) -> None:
        self.issues.append(CheckIssue(code, message, refs))

    def lines(self) -> list[str]:
        return [item.line() for item in self.issues]


def process_graph(project: PidProject):
    nx = require_networkx()
    graph = nx.Graph()
    for tag in project.live_tags():
        graph.add_node(tag.tag, type=tag.type)
    for edge in project.process_connections():
        if edge.from_ref.tag in graph and edge.to_ref.tag in graph:
            graph.add_edge(
                edge.from_ref.tag,
                edge.to_ref.tag,
                line_number=edge.line_number,
                off_sheet=edge.off_sheet,
            )
    return graph


def check_tag_convention(project: PidProject, report: CheckReport) -> None:
    compiled = project.convention.compiled()
    for tag in project.live_tags():
        match = compiled.match(tag.tag)
        if match is None:
            report.add(
                'tag_convention',
                f'{tag.tag} does not match the written tag convention {project.convention.pattern}',
                tag.tag,
            )
            continue
        groups = match.groupdict()
        prefix = groups.get('prefix') or tag.prefix
        if project.convention.prefixes and prefix not in project.convention.prefixes:
            report.add(
                'tag_convention',
                f'{tag.tag}: prefix {prefix!r} is not in the written convention',
                tag.tag,
            )
        number = groups.get('number') or tag.number
        if project.convention.loop_digits and len(number) != project.convention.loop_digits:
            report.add(
                'tag_convention',
                f'{tag.tag}: loop number {number!r} is not '
                f'{project.convention.loop_digits} digits',
                tag.tag,
            )


def check_graph(project: PidProject, report: CheckReport) -> None:
    nx = require_networkx()
    graph = process_graph(project)
    live = {tag.tag: tag for tag in project.live_tags()}
    retired_names = {item.tag for item in project.retired}
    retired_names.update(tag.tag for tag in project.tags.values() if tag.status == 'RETIRED')

    for edge in project.connections:
        for name in (edge.from_ref.tag, edge.to_ref.tag):
            if name in retired_names:
                report.add(
                    'retired_connection',
                    f'live connection {edge.line_number or edge.from_ref.key()} '
                    f'touches retired tag {name}',
                    name,
                    edge.line_number,
                )
            elif name not in project.tags:
                report.add(
                    'unknown_tag',
                    f'connection names tag {name} which is not in the register',
                    name,
                )

    for node, degree in graph.degree():
        tag = live.get(node)
        if tag is None:
            continue
        if degree == 0 and tag.type not in TERMINAL_TYPES | TAP_TYPES:
            report.add('dead_end', f'{node} has no process connections', node)
            continue
        if degree != 1:
            continue
        if tag.type in TERMINAL_TYPES | TAP_TYPES | RELIEF_TYPES | VENT_TYPES:
            continue
        report.add(
            'dead_end',
            f'{node} is a dead-ended process line (one connection, not a terminal)',
            node,
        )

    vents = {tag.tag for tag in live.values() if tag.type in VENT_TYPES}
    for tag in live.values():
        if tag.type not in RELIEF_TYPES:
            continue
        if tag.tag not in graph:
            report.add(
                'relief_not_to_vent',
                f'{tag.tag} is a relief/vent path with no process connections',
                tag.tag,
            )
            continue
        reachable = False
        for vent in vents:
            if vent in graph and (
                tag.tag == vent
                or nx.has_path(graph, tag.tag, vent)
            ):
                reachable = True
                break
        if not reachable:
            report.add(
                'relief_not_to_vent',
                f'{tag.tag} relief/vent path does not end at a vent',
                tag.tag,
            )

    known = set(project.tags)
    for interlock in project.interlocks:
        for name in (*interlock.causes, *interlock.effects):
            if name not in known:
                report.add(
                    'missing_interlock_member',
                    f'interlock {interlock.id} names {name} which is not in the register',
                    interlock.id,
                    name,
                )

    retired_pairs = {(item.prefix, item.number) for item in project.retired if item.prefix and item.number}
    retired_pairs.update(
        (tag.prefix, tag.number)
        for tag in project.tags.values()
        if tag.status == 'RETIRED' and tag.prefix and tag.number
    )
    for tag in live.values():
        if (tag.prefix, tag.number) in retired_pairs:
            report.add(
                'retired_number_reuse',
                f'{tag.tag} reuses retired prefix {tag.prefix} number {tag.number}',
                tag.tag,
            )


def _boxes_overlap(a, b, gap: float = 0.0) -> bool:
    """Axis-aligned overlap. Prefer kenforma.pid.geom.boxes_overlap for drawing checks."""
    return not (
        a.x + a.w + gap <= b.x
        or b.x + b.w + gap <= a.x
        or a.y + a.h + gap <= b.y
        or b.y + b.h + gap <= a.y
    )


def _orientation(ax, ay, bx, by, cx, cy) -> int:
    value = (by - ay) * (cx - bx) - (bx - ax) * (cy - by)
    if abs(value) < 1e-9:
        return 0
    return 1 if value > 0 else 2


def _collinear_overlap(s1, s2) -> bool:
    ax, ay, bx, by = s1.a.x, s1.a.y, s1.b.x, s1.b.y
    cx, cy, dx, dy = s2.a.x, s2.a.y, s2.b.x, s2.b.y
    if _orientation(ax, ay, bx, by, cx, cy) != 0:
        return False
    if _orientation(ax, ay, bx, by, dx, dy) != 0:
        return False
    # Shared endpoint only is a junction, not an overlap.
    shared = 0
    for px, py in ((ax, ay), (bx, by)):
        for qx, qy in ((cx, cy), (dx, dy)):
            if abs(px - qx) < 1e-6 and abs(py - qy) < 1e-6:
                shared += 1
    if shared:
        return False
    if abs(ay - by) < 1e-6 and abs(cy - dy) < 1e-6 and abs(ay - cy) < 1e-6:
        a1, a2 = sorted((ax, bx))
        b1, b2 = sorted((cx, dx))
        return min(a2, b2) - max(a1, b1) > 1e-6
    if abs(ax - bx) < 1e-6 and abs(cx - dx) < 1e-6 and abs(ax - cx) < 1e-6:
        a1, a2 = sorted((ay, by))
        b1, b2 = sorted((cy, dy))
        return min(a2, b2) - max(a1, b1) > 1e-6
    return False


def _crossing_has_hop(s1, s2) -> bool:
    from kenforma.pid.layout import _crossing_point
    cross = _crossing_point(s1, s2)
    hops = list(getattr(s1, 'hops', ())) + list(getattr(s2, 'hops', ()))
    if cross is None:
        return bool(hops)
    for hop in hops:
        if (hop.x - cross.x) ** 2 + (hop.y - cross.y) ** 2 <= 20.0 ** 2:
            return True
    return False


def check_drawing(layout, project: PidProject, report: CheckReport) -> None:
    drawn = {symbol.tag for symbol in layout.symbols}
    for name in iter_named_note_tags(project):
        tag = project.tag(name)
        if tag is not None and not tag.live:
            continue
        if name not in drawn:
            report.add(
                'note_tag_not_drawn',
                f'note names tag {name} which is not drawn on the sheet',
                name,
            )

    text_boxes = [measured_label_box(label) for label in layout.labels]
    sym_boxes = [symbol_box(symbol) for symbol in layout.symbols]

    for label in layout.labels:
        if '...' in label.text:
            report.add(
                'truncated_label',
                f'label is truncated rather than wrapped: {label.text!r}',
                label.text,
            )

    for i, left in enumerate(text_boxes):
        for right in text_boxes[i + 1:]:
            if boxes_overlap(left, right, CLEARANCE):
                report.add(
                    'overlap',
                    f'text/text overlap or touch: {left.name!r} and {right.name!r}',
                    left.name,
                    right.name,
                )

    for text_box in text_boxes:
        for sym in sym_boxes:
            if boxes_overlap(text_box, sym, CLEARANCE):
                report.add(
                    'overlap',
                    f'text/symbol overlap or touch: {text_box.name!r} and {sym.name}',
                    text_box.name,
                    sym.name,
                )

    for i, left in enumerate(sym_boxes):
        for right in sym_boxes[i + 1:]:
            if boxes_overlap(left, right, CLEARANCE):
                report.add(
                    'overlap',
                    f'symbol/symbol overlap or touch: {left.name} and {right.name}',
                    left.name,
                    right.name,
                )

    for seg in layout.segments:
        for text_box in text_boxes:
            if segment_hits_box(seg, text_box, CLEARANCE):
                report.add(
                    'overlap',
                    f'text/line overlap or touch: {text_box.name!r} and {seg.line_id}',
                    text_box.name,
                    seg.line_id,
                )
        for sym, symbol in zip(sym_boxes, layout.symbols):
            attached = (
                point_in_box(seg.a.x, seg.a.y, sym, pad=3.0)
                or point_in_box(seg.b.x, seg.b.y, sym, pad=3.0)
            )
            if attached:
                continue
            if segment_hits_box(seg, sym, CLEARANCE):
                report.add(
                    'overlap',
                    f'symbol/line overlap or touch: {symbol.tag} and {seg.line_id}',
                    symbol.tag,
                    seg.line_id,
                )

    segments = [seg for seg in layout.segments if getattr(seg, 'kind', 'process') != 'signal']
    for i, left in enumerate(segments):
        for right in segments[i + 1:]:
            if left.line_id == right.line_id:
                continue
            if _collinear_overlap(left, right):
                report.add(
                    'touching_lines',
                    f'process lines touch: {left.line_id} and {right.line_id}',
                    left.line_id,
                    right.line_id,
                )
                continue
            from kenforma.pid.layout import _crossing_point
            if _crossing_point(left, right) is not None and not _crossing_has_hop(left, right):
                report.add(
                    'missing_hop',
                    f'crossing of {left.line_id} and {right.line_id} has no line hop',
                    left.line_id,
                    right.line_id,
                )

    flagged = set(layout.off_sheet_flags)
    off_sheet_lines = {
        edge.line_number for edge in project.connections if edge.off_sheet and edge.line_number
    }
    for line_id in flagged:
        if line_id not in off_sheet_lines and line_id not in {
            edge.from_ref.tag for edge in project.connections if edge.off_sheet
        }:
            # Flag stored as line number or as the off-sheet tag.
            live_off = {
                edge.from_ref.tag for edge in project.connections if edge.off_sheet
            } | {
                edge.to_ref.tag for edge in project.connections if edge.off_sheet
            }
            if line_id not in live_off:
                report.add(
                    'off_sheet_flag',
                    f'off-sheet flag on {line_id} but that line does not leave the sheet',
                    line_id,
                )
    for edge in project.connections:
        if edge.off_sheet:
            names = {edge.line_number, edge.from_ref.tag, edge.to_ref.tag}
            if flagged.isdisjoint(names):
                report.add(
                    'off_sheet_flag',
                    f'off-sheet line {edge.line_number} has no off-sheet flag',
                    edge.line_number,
                )

    vent_symbols = {symbol.tag for symbol in layout.symbols if symbol.is_vent}
    for tag in project.live_tags():
        if tag.type in VENT_TYPES and tag.tag not in vent_symbols:
            report.add(
                'missing_vent_symbol',
                f'vent {tag.tag} is not drawn with a vent symbol',
                tag.tag,
            )
        if tag.type in RELIEF_TYPES:
            # Outlet neighbour should be a vent with a vent symbol.
            outlets = [
                edge.to_ref.tag
                for edge in project.process_connections()
                if edge.from_ref.tag == tag.tag
            ]
            if not outlets:
                continue
            if not any(name in vent_symbols for name in outlets):
                report.add(
                    'missing_vent_symbol',
                    f'relief {tag.tag} outlet has no vent symbol',
                    tag.tag,
                )


def _has_units_or_label(text: str) -> bool:
    stripped = (text or '').strip()
    if not stripped:
        return False
    upper = stripped.upper()
    if any(label in upper for label in ALLOWED_CITATION_LABELS):
        return True
    return UNIT_TOKEN.search(stripped) is not None


def _citation_ok(text: str) -> bool:
    stripped = (text or '').strip()
    return bool(stripped)


def check_consistency(project: PidProject, layout, report: CheckReport) -> None:
    drawn = {symbol.tag for symbol in layout.symbols} if layout is not None else set()
    for tag in project.live_tags():
        if not _citation_ok(tag.citation):
            report.add('missing_citation', f'{tag.tag} has an empty citation', tag.tag)
        if not _has_units_or_label(tag.size) and tag.type not in {'off_sheet'}:
            report.add('missing_units', f'{tag.tag} size has no units and is not labelled TBD/ASSUMED/ENGINEERING ESTIMATE', tag.tag)
        if not _has_units_or_label(tag.rating) and tag.type not in {'off_sheet', 'vent'}:
            report.add(
                'missing_units',
                f'{tag.tag} rating has no units and is not labelled TBD/ASSUMED/ENGINEERING ESTIMATE',
                tag.tag,
            )
        if layout is not None and tag.tag not in drawn and tag.type != 'signal':
            report.add(
                'lists_sheet_mismatch',
                f'{tag.tag} is live in the register but not drawn on the sheet',
                tag.tag,
            )
    for edge in project.connections:
        if not _citation_ok(edge.citation):
            report.add(
                'missing_citation',
                f'connection {edge.line_number or edge.from_ref.key()} has an empty citation',
                edge.line_number,
            )
        if edge.process and not _has_units_or_label(edge.size):
            report.add(
                'missing_units',
                f'line {edge.line_number} size has no units and is not labelled TBD/ASSUMED/ENGINEERING ESTIMATE',
                edge.line_number,
            )
    if layout is not None:
        live_names = {tag.tag for tag in project.live_tags()}
        for name in drawn:
            if name not in live_names:
                report.add(
                    'lists_sheet_mismatch',
                    f'{name} is drawn on the sheet but is not a live tag',
                    name,
                )


def check_contradictions(project: PidProject, report: CheckReport) -> None:
    """Report disagreements between sources. Never pick a winner."""
    lines: dict[str, list[Connection]] = {}
    for edge in project.process_connections():
        if not edge.line_number:
            continue
        lines.setdefault(edge.line_number, []).append(edge)
    for number, group in lines.items():
        services = {edge.service for edge in group if edge.service.strip()}
        sizes = {edge.size for edge in group if edge.size.strip()}
        ratings = {edge.rating for edge in group if edge.rating.strip()}
        if len(services) > 1:
            report.add(
                'contradiction',
                f'line {number} has contradicting services: {sorted(services)}',
                number,
            )
        if len(sizes) > 1:
            report.add(
                'contradiction',
                f'line {number} has contradicting sizes: {sorted(sizes)}',
                number,
            )
        if len(ratings) > 1:
            report.add(
                'contradiction',
                f'line {number} has contradicting ratings: {sorted(ratings)}',
                number,
            )

    retired_from_list = {item.tag for item in project.retired}
    retired_from_register = {
        tag.tag for tag in project.tags.values() if tag.status == 'RETIRED'
    }
    only_list = retired_from_list - retired_from_register
    only_register = retired_from_register - retired_from_list
    for name in sorted(only_list):
        report.add(
            'contradiction',
            f'{name} is on the RETIRED TAGS list but the register does not mark it RETIRED',
            name,
        )
    for name in sorted(only_register):
        report.add(
            'contradiction',
            f'{name} is RETIRED in the register but missing from the RETIRED TAGS list',
            name,
        )

    for edge in project.process_connections():
        for name in (edge.from_ref.tag, edge.to_ref.tag):
            tag = project.tag(name)
            if tag is None or not tag.live or not tag.service.strip() or not edge.service.strip():
                continue
            if tag.type in TAP_TYPES | VALVE_TYPES | RELIEF_TYPES:
                # Valves and instruments inherit the line service; a mismatch is a contradiction.
                if tag.service.strip() != edge.service.strip():
                    report.add(
                        'contradiction',
                        f'{name} service {tag.service!r} disagrees with line '
                        f'{edge.line_number} service {edge.service!r}',
                        name,
                        edge.line_number,
                    )


def run_checks(project: PidProject, layout=None) -> CheckReport:
    report = CheckReport()
    check_tag_convention(project, report)
    check_graph(project, report)
    check_contradictions(project, report)
    if layout is not None:
        check_drawing(layout, project, report)
        check_consistency(project, layout, report)
    else:
        check_consistency(project, None, report)
    return report
