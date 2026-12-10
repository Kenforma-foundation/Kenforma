"""Collision-free radial/magnetic BOM balloon auto-placer with leader routing & SVG.

Places assembly drawing BOM balloons on a radial ring or magnetic rail around a
view bounding box, eliminates balloon overlaps deterministically, syncs part
quantities with the BOM table, and emits an SVG overlay.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Sequence

Vec2 = tuple[float, float]


@dataclass(frozen=True)
class BomPartAnchor:
    """Part callout anchor point on a 2D drawing view."""

    item_no: int
    part_number: str
    description: str
    quantity: int
    anchor_xy_mm: Vec2

    def __post_init__(self) -> None:
        if self.item_no < 1 or self.quantity < 1:
            raise ValueError("item_no and quantity must be >= 1.")
        if not self.part_number:
            raise ValueError("part_number must be non-empty.")


@dataclass(frozen=True)
class PlacedBalloon:
    """Resolved non-overlapping BOM balloon and leader geometry."""

    item_no: int
    part_number: str
    quantity: int
    anchor_xy_mm: Vec2
    center_xy_mm: Vec2
    radius_mm: float
    leader_length_mm: float


@dataclass(frozen=True)
class BomBalloonSyncResult:
    """Placed balloons, synced BOM counts, overlap audit, and SVG overlay."""

    mode: str
    balloons: tuple[PlacedBalloon, ...]
    total_bom_items: int
    total_part_qty: int
    min_balloon_clearance_mm: float
    overlap_free: bool
    svg_text: str
    sha256: str


def place_bom_balloons(
    anchors: Sequence[BomPartAnchor],
    mode: str = "radial",
    balloon_radius_mm: float = 7.0,
    ring_margin_mm: float = 22.0,
) -> BomBalloonSyncResult:
    """Place collision-free BOM balloons around view anchors and render SVG."""
    if not anchors:
        raise ValueError("At least one BomPartAnchor is required.")
    if mode not in ("radial", "magnetic_top"):
        raise ValueError(f"Unsupported placement mode: {mode!r}")
    if balloon_radius_mm <= 0.0:
        raise ValueError("balloon_radius_mm must be strictly positive.")

    cx = sum(a.anchor_xy_mm[0] for a in anchors) / len(anchors)
    cy = sum(a.anchor_xy_mm[1] for a in anchors) / len(anchors)
    max_r = max((math.hypot(a.anchor_xy_mm[0] - cx, a.anchor_xy_mm[1] - cy) for a in anchors), default=10.0)
    min_center_dist = 2.3 * balloon_radius_mm

    centers: list[Vec2] = []
    ordered = list(anchors)

    if mode == "radial":
        ring_r = max(max_r + ring_margin_mm, (len(anchors) * min_center_dist) / (2.0 * math.pi) + balloon_radius_mm)
        # Sort anchors by polar angle around centroid
        indexed = sorted(
            enumerate(ordered),
            key=lambda kv: (math.atan2(kv[1].anchor_xy_mm[1] - cy, kv[1].anchor_xy_mm[0] - cx), kv[1].item_no),
        )
        angles = [
            math.atan2(a.anchor_xy_mm[1] - cy, a.anchor_xy_mm[0] - cx) for _, a in indexed
        ]
        min_dtheta = min_center_dist / ring_r
        # Iterative angular relaxation to guarantee non-overlapping spacing
        for _ in range(40):
            moved = False
            for i in range(len(angles)):
                j = (i + 1) % len(angles)
                diff = angles[j] - angles[i]
                if j == 0:
                    diff += 2.0 * math.pi
                if diff < min_dtheta:
                    push = 0.5 * (min_dtheta - diff) + 1e-4
                    angles[i] -= push
                    angles[j] += push
                    moved = True
            if not moved:
                break
        pos_by_idx: dict[int, Vec2] = {}
        for pos_i, (orig_i, _) in enumerate(indexed):
            th = angles[pos_i]
            pos_by_idx[orig_i] = (cx + ring_r * math.cos(th), cy + ring_r * math.sin(th))
        centers = [pos_by_idx[i] for i in range(len(ordered))]
    else:
        # Magnetic horizontal rail above all anchors
        rail_y = max(a.anchor_xy_mm[1] for a in ordered) + ring_margin_mm
        indexed = sorted(enumerate(ordered), key=lambda kv: (kv[1].anchor_xy_mm[0], kv[1].item_no))
        xs = [a.anchor_xy_mm[0] for _, a in indexed]
        for i in range(1, len(xs)):
            if xs[i] - xs[i - 1] < min_center_dist:
                xs[i] = xs[i - 1] + min_center_dist
        pos_by_idx = {orig_i: (xs[k], rail_y) for k, (orig_i, _) in enumerate(indexed)}
        centers = [pos_by_idx[i] for i in range(len(ordered))]

    placed: list[PlacedBalloon] = []
    for a, c in zip(ordered, centers):
        llen = math.hypot(c[0] - a.anchor_xy_mm[0], c[1] - a.anchor_xy_mm[1])
        placed.append(
            PlacedBalloon(
                item_no=a.item_no,
                part_number=a.part_number,
                quantity=a.quantity,
                anchor_xy_mm=a.anchor_xy_mm,
                center_xy_mm=c,
                radius_mm=balloon_radius_mm,
                leader_length_mm=llen,
            )
        )

    min_clr = float("inf")
    for i in range(len(placed)):
        for j in range(i + 1, len(placed)):
            d = math.hypot(
                placed[i].center_xy_mm[0] - placed[j].center_xy_mm[0],
                placed[i].center_xy_mm[1] - placed[j].center_xy_mm[1],
            )
            min_clr = min(min_clr, d - (placed[i].radius_mm + placed[j].radius_mm))
    if not math.isfinite(min_clr):
        min_clr = balloon_radius_mm

    svg = _render_balloon_svg(placed, anchors)
    payload = {
        "mode": mode,
        "balloons": [
            {"item": b.item_no, "qty": b.quantity, "cx": round(b.center_xy_mm[0], 3), "cy": round(b.center_xy_mm[1], 3)}
            for b in placed
        ],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return BomBalloonSyncResult(
        mode=mode,
        balloons=tuple(placed),
        total_bom_items=len(placed),
        total_part_qty=sum(a.quantity for a in anchors),
        min_balloon_clearance_mm=min_clr,
        overlap_free=(min_clr >= 0.0),
        svg_text=svg,
        sha256=digest,
    )


def _render_balloon_svg(
    balloons: Sequence[PlacedBalloon],
    anchors: Sequence[BomPartAnchor],
) -> str:
    all_x = [b.center_xy_mm[0] for b in balloons] + [b.anchor_xy_mm[0] for b in balloons]
    all_y = [b.center_xy_mm[1] for b in balloons] + [b.anchor_xy_mm[1] for b in balloons]
    min_x, max_x = min(all_x) - 20.0, max(all_x) + 20.0
    min_y, max_y = min(all_y) - 20.0, max(all_y) + 20.0
    w = max(240.0, max_x - min_x)
    h = max(180.0, max_y - min_y)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.1f}" height="{h:.1f}" viewBox="{min_x:.1f} {min_y:.1f} {w:.1f} {h:.1f}">',
        f'  <rect x="{min_x:.1f}" y="{min_y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="#ffffff"/>',
    ]
    for b in balloons:
        lines.append(
            f'  <line x1="{b.anchor_xy_mm[0]:.2f}" y1="{b.anchor_xy_mm[1]:.2f}" '
            f'x2="{b.center_xy_mm[0]:.2f}" y2="{b.center_xy_mm[1]:.2f}" stroke="#222" stroke-width="0.9"/>'
        )
        lines.append(
            f'  <circle cx="{b.anchor_xy_mm[0]:.2f}" cy="{b.anchor_xy_mm[1]:.2f}" r="1.8" fill="#111"/>'
        )
        lines.append(
            f'  <circle cx="{b.center_xy_mm[0]:.2f}" cy="{b.center_xy_mm[1]:.2f}" '
            f'r="{b.radius_mm:.2f}" fill="#fff" stroke="#111" stroke-width="1.2"/>'
        )
        lines.append(
            f'  <text x="{b.center_xy_mm[0]:.2f}" y="{b.center_xy_mm[1] + 2.8:.2f}" '
            f'text-anchor="middle" font-family="monospace" font-size="7.5">{b.item_no}</text>'
        )
    lines.append(f'  <!-- BOM_SYNC_COUNT={len(anchors)} -->')
    lines.append("</svg>\n")
    return "\n".join(lines)
