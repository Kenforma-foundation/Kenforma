"""Pure-Python + NumPy electrical harness 2D flattening & nailboard drawing generator.

Flattens a connected 3D electrical harness (:class:`HarnessSegment` + :class:`HarnessWire`
from ``kenforma.routing.harness``) into an exact-true-length 2D manufacturing nailboard
layout with symmetric non-overlapping branch fanning and XML-valid SVG export.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
import math
from typing import Any, Sequence
from xml.sax.saxutils import escape as _xml_escape

import numpy as np

from kenforma.routing.harness import (
    HarnessSegment,
    HarnessWire,
    WireCutItem,
    analyze_harness,
)


@dataclass(frozen=True)
class NailboardBranch:
    """Flattened 2D nailboard representation of one 3D harness segment."""

    segment_id: str
    start_xy_mm: tuple[float, float]
    end_xy_mm: tuple[float, float]
    true_length_mm: float
    bundle_od_mm: float
    wire_ids: tuple[str, ...]
    angle_deg: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            'segment_id': self.segment_id,
            'start_xy_mm': [round(self.start_xy_mm[0], 6), round(self.start_xy_mm[1], 6)],
            'end_xy_mm': [round(self.end_xy_mm[0], 6), round(self.end_xy_mm[1], 6)],
            'true_length_mm': round(self.true_length_mm, 6),
            'bundle_od_mm': round(self.bundle_od_mm, 6),
            'wire_ids': list(self.wire_ids),
            'angle_deg': round(self.angle_deg, 6),
        }


@dataclass(frozen=True)
class NailboardLayout:
    """Complete 2D manufacturing nailboard layout & SVG generator."""

    branches: tuple[NailboardBranch, ...]
    width_mm: float
    height_mm: float
    total_harness_length_mm: float
    cut_list: tuple[WireCutItem, ...]
    margin_mm: float = 20.0
    title: str = 'ELECTRICAL HARNESS NAILBOARD (1:1 TRUE LENGTH)'

    def to_dict(self) -> dict[str, Any]:
        return {
            'title': self.title,
            'width_mm': round(self.width_mm, 6),
            'height_mm': round(self.height_mm, 6),
            'margin_mm': round(self.margin_mm, 6),
            'total_harness_length_mm': round(self.total_harness_length_mm, 6),
            'branches': [b.to_dict() for b in self.branches],
            'cut_list': [w.to_dict() for w in self.cut_list],
        }

    def to_svg(self) -> str:
        """Render an XML-valid 2D manufacturing nailboard ``<svg>`` with cut-list legend."""
        legend_h = 14.0 + 6.0 * max(1, len(self.cut_list))
        svg_w = max(self.width_mm, 140.0)
        svg_h = self.height_mm + legend_h + 10.0

        parts: list[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w:.2f}mm" height="{svg_h:.2f}mm" '
            f'viewBox="0 0 {svg_w:.3f} {svg_h:.3f}" font-family="DejaVu Sans, Arial, sans-serif">',
            f'  <rect x="0.000" y="0.000" width="{svg_w:.3f}" height="{svg_h:.3f}" '
            'fill="#ffffff" stroke="#111111" stroke-width="0.60"/>',
            f'  <text x="{self.margin_mm:.3f}" y="10.000" font-size="4.5" font-weight="bold">'
            f'{_xml_escape(self.title)}</text>',
            '  <g class="nailboard-branches">',
        ]

        # Count endpoint degree to highlight connector breakout terminals (degree == 1)
        deg: dict[tuple[int, int], int] = defaultdict(int)
        pt_map: dict[tuple[int, int], tuple[float, float]] = {}
        for b in self.branches:
            for pt in (b.start_xy_mm, b.end_xy_mm):
                key = (int(round(pt[0] * 100.0)), int(round(pt[1] * 100.0)))
                deg[key] += 1
                pt_map[key] = pt

        for b in self.branches:
            x0, y0 = b.start_xy_mm
            x1, y1 = b.end_xy_mm
            stroke_w = max(1.2, min(6.0, b.bundle_od_mm * 0.45)) if b.bundle_od_mm > 0.0 else 1.2
            mx, my = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
            label = f'{b.segment_id} ({b.true_length_mm:.1f} mm)'
            parts.append(
                f'    <line x1="{x0:.3f}" y1="{y0:.3f}" x2="{x1:.3f}" y2="{y1:.3f}" '
                f'stroke="#1f4e79" stroke-width="{stroke_w:.2f}" stroke-linecap="round"/>'
            )
            parts.append(
                f'    <text x="{mx:.3f}" y="{my - 3.0:.3f}" font-size="3.2" '
                f'text-anchor="middle" fill="#111111">{_xml_escape(label)}</text>'
            )

        for key, count in sorted(deg.items()):
            px, py = pt_map[key]
            fill = '#d9534f' if count == 1 else '#222222'
            rad = 2.6 if count == 1 else 1.8
            parts.append(
                f'    <circle cx="{px:.3f}" cy="{py:.3f}" r="{rad:.2f}" '
                f'fill="{fill}" stroke="#111111" stroke-width="0.35"/>'
            )
        parts.append('  </g>')

        # Cut-list legend box
        ly = self.height_mm + 2.0
        parts.append('  <g class="nailboard-cut-list">')
        parts.append(
            f'    <rect x="{self.margin_mm:.3f}" y="{ly:.3f}" '
            f'width="{svg_w - 2.0 * self.margin_mm:.3f}" height="{legend_h:.3f}" '
            'fill="#f8f9fa" stroke="#333333" stroke-width="0.35"/>'
        )
        parts.append(
            f'    <text x="{self.margin_mm + 3.0:.3f}" y="{ly + 6.0:.3f}" font-size="3.4" '
            'font-weight="bold">WIRE CUT-LIST BOM</text>'
        )
        cy = ly + 12.0
        for item in self.cut_list:
            row_txt = (
                f'{item.wire_id} | {item.signal_name} | AWG {item.awg} | {item.color} | '
                f'Cut: {item.cut_length_mm:.1f} mm'
            )
            parts.append(
                f'    <text x="{self.margin_mm + 3.0:.3f}" y="{cy:.3f}" font-size="3.0">'
                f'{_xml_escape(row_txt)}</text>'
            )
            cy += 6.0
        parts.append('  </g>')
        parts.append('</svg>')
        return '\n'.join(parts)


def _quantize_3d(pt: np.ndarray, tol_mm: float = 1e-2) -> tuple[int, int, int]:
    return (
        int(round(float(pt[0]) / tol_mm)),
        int(round(float(pt[1]) / tol_mm)),
        int(round(float(pt[2]) / tol_mm)),
    )


@dataclass(frozen=True)
class _WorkSeg:
    segment_id: str
    parent_id: str
    start_pt: np.ndarray
    end_pt: np.ndarray
    path_length_mm: float
    bundle_od_mm: float
    wire_ids: tuple[str, ...]


def _polyline_split_candidates(
    pts: list[np.ndarray],
    other_endpoints: list[np.ndarray],
    tol_mm: float,
) -> tuple[list[float], list[tuple[float, np.ndarray]]]:
    """Return cumulative arc lengths and sorted unique interior split ``(s, pt)`` pairs."""
    cum_s: list[float] = [0.0]
    for i in range(len(pts) - 1):
        cum_s.append(cum_s[-1] + float(np.linalg.norm(pts[i + 1] - pts[i])))
    total_len = cum_s[-1]
    raw_splits: list[tuple[float, np.ndarray]] = []

    for ep in other_endpoints:
        for i in range(len(pts) - 1):
            p0, p1 = pts[i], pts[i + 1]
            edge = p1 - p0
            seg_len = float(np.linalg.norm(edge))
            if seg_len <= 1e-12:
                continue
            t = float(np.dot(ep - p0, edge)) / (seg_len * seg_len)
            if t < -tol_mm / seg_len or t > 1.0 + tol_mm / seg_len:
                continue
            t_clamped = max(0.0, min(1.0, t))
            proj = p0 + t_clamped * edge
            if float(np.linalg.norm(ep - proj)) <= tol_mm:
                s_val = cum_s[i] + t_clamped * seg_len
                if tol_mm < s_val < total_len - tol_mm:
                    raw_splits.append((s_val, ep.copy()))
                    break

    raw_splits.sort(key=lambda pair: pair[0])
    dedup: list[tuple[float, np.ndarray]] = []
    for s_val, pt in raw_splits:
        if not dedup or abs(s_val - dedup[-1][0]) > tol_mm:
            dedup.append((s_val, pt))
    return cum_s, dedup


def _split_segments_at_tsplices(
    segments: Sequence[HarnessSegment],
    audit_by_id: dict[str, Any],
    tol_mm: float,
) -> list[_WorkSeg]:
    """Auto-split trunk segments at mid-segment T-splice junctions."""
    all_endpoints: list[tuple[str, np.ndarray]] = []
    for seg in segments:
        all_endpoints.append((seg.segment_id, np.asarray(seg.waypoints_mm[0], dtype=np.float64)))
        all_endpoints.append((seg.segment_id, np.asarray(seg.waypoints_mm[-1], dtype=np.float64)))

    work: list[_WorkSeg] = []
    for seg in segments:
        sa = audit_by_id[seg.segment_id]
        pts = [np.asarray(p, dtype=np.float64) for p in seg.waypoints_mm]
        others = [ep for sid, ep in all_endpoints if sid != seg.segment_id]
        cum_s, splits = _polyline_split_candidates(pts, others, tol_mm)
        total_len = cum_s[-1]

        if not splits:
            work.append(
                _WorkSeg(
                    segment_id=seg.segment_id,
                    parent_id=seg.segment_id,
                    start_pt=pts[0],
                    end_pt=pts[-1],
                    path_length_mm=sa.path_length_mm,
                    bundle_od_mm=sa.bundle_outer_diameter_mm,
                    wire_ids=sa.wire_ids,
                )
            )
            continue

        scale = sa.path_length_mm / total_len if total_len > 1e-12 else 1.0
        knots: list[tuple[float, np.ndarray]] = [(0.0, pts[0])] + splits + [(total_len, pts[-1])]
        for idx in range(len(knots) - 1):
            s0, p0 = knots[idx]
            s1, p1 = knots[idx + 1]
            work.append(
                _WorkSeg(
                    segment_id=f'{seg.segment_id}_S{idx + 1}',
                    parent_id=seg.segment_id,
                    start_pt=p0,
                    end_pt=p1,
                    path_length_mm=(s1 - s0) * scale,
                    bundle_od_mm=sa.bundle_outer_diameter_mm,
                    wire_ids=sa.wire_ids,
                )
            )
    return work


def flatten_harness_to_nailboard(
    segments: Sequence[HarnessSegment],
    wires: Sequence[HarnessWire],
    branch_fan_angle_deg: float = 35.0,
    margin_mm: float = 20.0,
    *,
    tol_mm: float = 1e-2,
) -> NailboardLayout:
    """Flatten a connected 3D harness into an exact-true-length 2D nailboard layout."""
    if not segments:
        raise ValueError('segments must be non-empty.')
    fan_deg = float(branch_fan_angle_deg)
    if not math.isfinite(fan_deg) or not (0.0 < fan_deg < 180.0):
        raise ValueError(f'branch_fan_angle_deg must be in (0, 180), got {branch_fan_angle_deg!r}')
    margin = float(margin_mm)
    if not math.isfinite(margin) or margin < 0.0:
        raise ValueError(f'margin_mm must be finite and >= 0, got {margin_mm!r}')

    audit = analyze_harness(segments, wires)
    audit_by_id = {sa.segment_id: sa for sa in audit.segments}
    work_segs = _split_segments_at_tsplices(segments, audit_by_id, tol_mm)
    work_by_id = {ws.segment_id: ws for ws in work_segs}

    # Build 3D node adjacency graph from (possibly T-splice-split) segment endpoints
    seg_endpoints: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {}
    node_adj: dict[tuple[int, int, int], list[str]] = defaultdict(list)
    for ws in work_segs:
        k0 = _quantize_3d(ws.start_pt, tol_mm)
        k1 = _quantize_3d(ws.end_pt, tol_mm)
        if k0 == k1:
            raise ValueError(f'Segment {ws.segment_id!r} has coincident start and end waypoints.')
        seg_endpoints[ws.segment_id] = (k0, k1)
        node_adj[k0].append(ws.segment_id)
        node_adj[k1].append(ws.segment_id)

    # BFS spanning tree starting at work_segs[0] (trunk along +X)
    root_seg = work_segs[0]
    root_k0, root_k1 = seg_endpoints[root_seg.segment_id]
    root_len = root_seg.path_length_mm

    visited_segs: set[str] = {root_seg.segment_id}
    raw_branches: list[tuple[str, tuple[float, float], tuple[float, float], float]] = [
        (root_seg.segment_id, (0.0, 0.0), (root_len, 0.0), 0.0),
    ]
    # Queue holds (3d_node_key, 2d_xy, incoming_heading_rad, incoming_parent_id)
    queue: deque[tuple[tuple[int, int, int], tuple[float, float], float, str]] = deque([
        (root_k1, (root_len, 0.0), 0.0, root_seg.parent_id),
        (root_k0, (0.0, 0.0), math.pi, root_seg.parent_id),
    ])

    while queue:
        node_key, origin_xy, heading_rad, in_parent = queue.popleft()
        children = [sid for sid in node_adj[node_key] if sid not in visited_segs]
        if not children:
            continue
        cont = [sid for sid in children if work_by_id[sid].parent_id == in_parent]
        sides = [sid for sid in children if work_by_id[sid].parent_id != in_parent]
        if cont and sides:
            ordered_offsets: list[tuple[str, float]] = [(sid, 0.0) for sid in cont]
            for s_idx, sid in enumerate(sides):
                sign = 1.0 if s_idx % 2 == 0 else -1.0
                tier = (s_idx // 2) + 1
                ordered_offsets.append((sid, sign * tier * fan_deg))
        else:
            k_cnt = len(children)
            ordered_offsets = [
                (sid, (idx - 0.5 * (k_cnt - 1)) * fan_deg if k_cnt > 1 else 0.0)
                for idx, sid in enumerate(children)
            ]

        for sid, offset_deg in ordered_offsets:
            visited_segs.add(sid)
            child_angle = heading_rad + math.radians(offset_deg)
            seg_len = work_by_id[sid].path_length_mm
            end_xy = (
                origin_xy[0] + seg_len * math.cos(child_angle),
                origin_xy[1] + seg_len * math.sin(child_angle),
            )
            raw_branches.append((sid, origin_xy, end_xy, math.degrees(child_angle)))
            k0, k1 = seg_endpoints[sid]
            next_node = k1 if k0 == node_key else k0
            queue.append((next_node, end_xy, child_angle, work_by_id[sid].parent_id))

    if len(visited_segs) != len(work_segs):
        missing = sorted({ws.parent_id for ws in work_segs if ws.segment_id not in visited_segs})
        raise ValueError(
            f'Harness segment graph is disconnected; unreachable segment(s): {", ".join(missing)}.'
        )

    # Shift coordinates so bounding box starts at (margin, margin + title_pad)
    xs = [pt[0] for _, p0, p1, _ in raw_branches for pt in (p0, p1)]
    ys = [pt[1] for _, p0, p1, _ in raw_branches for pt in (p0, p1)]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    dx = margin - min_x
    dy = margin + 12.0 - min_y

    branches: list[NailboardBranch] = []
    for sid, p0, p1, ang_deg in raw_branches:
        ws = work_by_id[sid]
        branches.append(
            NailboardBranch(
                segment_id=sid,
                start_xy_mm=(p0[0] + dx, p0[1] + dy),
                end_xy_mm=(p1[0] + dx, p1[1] + dy),
                true_length_mm=ws.path_length_mm,
                bundle_od_mm=ws.bundle_od_mm,
                wire_ids=ws.wire_ids,
                angle_deg=ang_deg,
            )
        )

    width_mm = (max_x - min_x) + 2.0 * margin
    height_mm = (max_y - min_y) + 2.0 * margin + 12.0
    total_len = sum(b.true_length_mm for b in branches)

    return NailboardLayout(
        branches=tuple(branches),
        width_mm=width_mm,
        height_mm=height_mm,
        total_harness_length_mm=total_len,
        cut_list=audit.cut_list,
        margin_mm=margin,
    )
