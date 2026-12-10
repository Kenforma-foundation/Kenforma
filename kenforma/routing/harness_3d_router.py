"""3D electrical wire harness spline routing, bend-radius compliance & nailboard link (Sprint 114 Track 1).

Implements SolidWorks Electrical 3D / NX Routing Electrical parity:
- AWG wire gauge catalog (insulation OD, current capacity, unit mass)
- 3D spline/polyline segment routing with mounting clips and splice junctions
- Bundle OD calculation (hexagonal close-packing factor) & min bend-radius audit
- Wire cut-length table (with service loop & splice allowances)
- Flattened 2D nailboard layout coordinates preserving exact segment lengths

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

# AWG -> (insulation_od_mm, max_current_a, mass_g_per_m)
AWG_WIRE_CATALOG: dict[int, tuple[float, float, float]] = {
    24: (1.15, 3.5, 3.2),
    22: (1.35, 7.0, 4.8),
    20: (1.60, 11.0, 7.1),
    18: (1.95, 16.0, 10.8),
    16: (2.30, 22.0, 16.2),
    14: (2.85, 32.0, 25.0),
    12: (3.45, 41.0, 38.5),
    10: (4.30, 55.0, 60.0),
}


@dataclass(frozen=True)
class HarnessWireSpec:
    """Single electrical wire routed through one or more harness segments."""

    wire_id: str
    awg: int
    from_pin: str
    to_pin: str
    segment_ids: tuple[str, ...]
    color: str = 'RED'
    service_loop_mm: float = 25.0


@dataclass(frozen=True)
class HarnessSegment3D:
    """3D harness bundle segment with waypoints, mounting clips & splice node."""

    segment_id: str
    waypoints_mm: tuple[tuple[float, float, float], ...]
    clip_count: int = 2
    splice_node_id: str | None = None
    min_bend_factor: float = 4.0


@dataclass(frozen=True)
class RoutedSegmentReport:
    """Computed 3D length, bundle OD, minimum local bend radius & compliance."""

    segment_id: str
    length_mm: float
    wire_count: int
    bundle_od_mm: float
    min_actual_bend_radius_mm: float
    min_required_bend_radius_mm: float
    bend_radius_ok: bool
    clip_count: int
    splice_node_id: str | None


@dataclass(frozen=True)
class WireCutRow:
    """Wire cut-length BOM row for manufacturing & nailboard assembly."""

    wire_id: str
    awg: int
    color: str
    from_pin: str
    to_pin: str
    cut_length_mm: float
    mass_g: float


@dataclass(frozen=True)
class NailboardBranch2D:
    """Flattened 2D nailboard branch retaining exact 3D segment arc length."""

    segment_id: str
    start_xy_mm: tuple[float, float]
    end_xy_mm: tuple[float, float]
    length_mm: float
    bundle_od_mm: float


@dataclass(frozen=True)
class Harness3DReport:
    """Complete 3D electrical harness routing & nailboard report."""

    harness_name: str
    total_bundle_length_mm: float
    total_wire_mass_g: float
    total_clips: int
    splice_nodes: tuple[str, ...]
    all_bend_radii_ok: bool
    segments: tuple[RoutedSegmentReport, ...]
    wire_cut_list: tuple[WireCutRow, ...]
    nailboard_branches: tuple[NailboardBranch2D, ...]
    warnings: tuple[str, ...]


def _segment_length_and_min_radius(pts: Sequence[tuple[float, float, float]]) -> tuple[float, float]:
    """Return (polyline/spline arc length mm, minimum circumcircle bend radius mm)."""
    if len(pts) < 2:
        raise ValueError('Harness segment requires at least 2 waypoints')
    total_len = 0.0
    for i in range(len(pts) - 1):
        p0, p1 = pts[i], pts[i + 1]
        seg = math.sqrt((p1[0] - p0[0]) ** 2 + (p1[1] - p0[1]) ** 2 + (p1[2] - p0[2]) ** 2)
        if seg < 1e-6:
            raise ValueError(f'Zero-length waypoint pair at index {i}')
        total_len += seg

    if len(pts) == 2:
        return total_len, float('inf')

    min_r = float('inf')
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        bc = (c[0] - b[0], c[1] - b[1], c[2] - b[2])
        ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
        la = math.sqrt(sum(v * v for v in ab))
        lb = math.sqrt(sum(v * v for v in bc))
        lc = math.sqrt(sum(v * v for v in ac))
        cx = ab[1] * bc[2] - ab[2] * bc[1]
        cy = ab[2] * bc[0] - ab[0] * bc[2]
        cz = ab[0] * bc[1] - ab[1] * bc[0]
        area2 = math.sqrt(cx * cx + cy * cy + cz * cz)
        if area2 > 1e-9:
            r_circ = (la * lb * lc) / (2.0 * area2)
            min_r = min(min_r, r_circ)
    return total_len, min_r


def route_3d_harness(
    harness_name: str,
    segments: Sequence[HarnessSegment3D],
    wires: Sequence[HarnessWireSpec],
) -> Harness3DReport:
    """Route 3D electrical harness, audit bend radii, generate wire cut-list & 2D nailboard."""
    if not segments or not wires:
        raise ValueError('At least one segment and one wire are required')

    seg_map = {s.segment_id: s for s in segments}
    if len(seg_map) != len(segments):
        raise ValueError('Duplicate segment_id in harness')

    wires_in_seg: dict[str, list[HarnessWireSpec]] = {s.segment_id: [] for s in segments}
    for w in wires:
        if w.awg not in AWG_WIRE_CATALOG:
            raise ValueError(f'Unsupported AWG gauge {w.awg}; supported: {sorted(AWG_WIRE_CATALOG)}')
        if not w.segment_ids:
            raise ValueError(f'Wire {w.wire_id!r} has no segment_ids')
        for sid in w.segment_ids:
            if sid not in seg_map:
                raise KeyError(f'Wire {w.wire_id!r} references unknown segment {sid!r}')
            wires_in_seg[sid].append(w)

    seg_reports: list[RoutedSegmentReport] = []
    seg_lengths: dict[str, float] = {}
    warnings: list[str] = []
    splices: set[str] = set()

    for seg in segments:
        length_mm, min_r = _segment_length_and_min_radius(seg.waypoints_mm)
        seg_lengths[seg.segment_id] = length_mm
        w_list = wires_in_seg[seg.segment_id]
        # Hexagonal close-packing bundle diameter: 1.155 * sqrt(sum(d_i^2)) + jacket margin
        sum_d2 = sum(AWG_WIRE_CATALOG[w.awg][0] ** 2 for w in w_list)
        bundle_od = (1.155 * math.sqrt(sum_d2) + 0.8) if sum_d2 > 0.0 else 0.0
        req_r = seg.min_bend_factor * bundle_od
        ok = min_r >= req_r
        if not ok:
            warnings.append(
                f'Segment {seg.segment_id!r} min bend radius {min_r:.1f} mm < required {req_r:.1f} mm'
            )
        if seg.splice_node_id:
            splices.add(seg.splice_node_id)

        seg_reports.append(
            RoutedSegmentReport(
                segment_id=seg.segment_id,
                length_mm=length_mm,
                wire_count=len(w_list),
                bundle_od_mm=bundle_od,
                min_actual_bend_radius_mm=min_r,
                min_required_bend_radius_mm=req_r,
                bend_radius_ok=ok,
                clip_count=seg.clip_count,
                splice_node_id=seg.splice_node_id,
            )
        )

    wire_rows: list[WireCutRow] = []
    for w in wires:
        cut_len = sum(seg_lengths[sid] for sid in w.segment_ids) + 2.0 * w.service_loop_mm
        mass_g = (cut_len * 1e-3) * AWG_WIRE_CATALOG[w.awg][2]
        wire_rows.append(
            WireCutRow(
                wire_id=w.wire_id,
                awg=w.awg,
                color=w.color,
                from_pin=w.from_pin,
                to_pin=w.to_pin,
                cut_length_mm=cut_len,
                mass_g=mass_g,
            )
        )

    # Flatten 3D segments onto a deterministic 2D nailboard tree preserving exact arc lengths
    nailboard: list[NailboardBranch2D] = []
    x_cursor = 0.0
    for idx, sr in enumerate(seg_reports):
        ang_rad = math.radians(0.0 if idx == 0 else (30.0 if idx % 2 == 1 else -30.0))
        x1 = x_cursor + sr.length_mm * math.cos(ang_rad)
        y1 = sr.length_mm * math.sin(ang_rad)
        nailboard.append(
            NailboardBranch2D(
                segment_id=sr.segment_id,
                start_xy_mm=(x_cursor, 0.0),
                end_xy_mm=(x1, y1),
                length_mm=sr.length_mm,
                bundle_od_mm=sr.bundle_od_mm,
            )
        )
        if idx == 0:
            x_cursor = x1

    return Harness3DReport(
        harness_name=harness_name,
        total_bundle_length_mm=sum(s.length_mm for s in seg_reports),
        total_wire_mass_g=sum(w.mass_g for w in wire_rows),
        total_clips=sum(s.clip_count for s in seg_reports),
        splice_nodes=tuple(sorted(splices)),
        all_bend_radii_ok=all(s.bend_radius_ok for s in seg_reports),
        segments=tuple(seg_reports),
        wire_cut_list=tuple(wire_rows),
        nailboard_branches=tuple(nailboard),
        warnings=tuple(warnings),
    )
