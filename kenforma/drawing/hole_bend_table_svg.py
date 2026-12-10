"""Datum-origin X/Y hole table and sheet-metal bend table auto-tagger & SVG renderer.

Groups holes by diameter/callout into deterministic A1..An tags relative to a
datum origin, tags sheet-metal bends as B1..Bn with UP/DOWN direction, angle,
and inner radius, and renders clean engineering SVG tables and callout badges.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class HoleFeatureInput:
    """Single hole feature to include in a datum-origin hole table."""

    x_mm: float
    y_mm: float
    diameter_mm: float
    depth_label: str = "THRU"
    tolerance_label: str = "+/-0.10"

    def __post_init__(self) -> None:
        if self.diameter_mm <= 0.0:
            raise ValueError("diameter_mm must be strictly positive.")


@dataclass(frozen=True)
class BendFeatureInput:
    """Single sheet-metal bend to include in a bend table."""

    direction: str
    angle_deg: float
    inner_radius_mm: float
    bend_length_mm: float
    x_mid_mm: float = 0.0
    y_mid_mm: float = 0.0

    def __post_init__(self) -> None:
        if self.direction.upper() not in ("UP", "DOWN"):
            raise ValueError("Bend direction must be 'UP' or 'DOWN'.")
        if not (0.0 < self.angle_deg <= 180.0):
            raise ValueError("angle_deg must be in (0, 180].")
        if self.inner_radius_mm <= 0.0 or self.bend_length_mm <= 0.0:
            raise ValueError("inner_radius_mm and bend_length_mm must be strictly positive.")


@dataclass(frozen=True)
class TaggedHoleRow:
    """Auto-tagged hole table row relative to datum origin."""

    tag: str
    group_letter: str
    x_rel_mm: float
    y_rel_mm: float
    diameter_mm: float
    depth_label: str
    tolerance_label: str


@dataclass(frozen=True)
class TaggedBendRow:
    """Auto-tagged sheet-metal bend table row."""

    tag: str
    direction: str
    angle_deg: float
    inner_radius_mm: float
    bend_length_mm: float


@dataclass(frozen=True)
class HoleBendTableBundle:
    """Tagged hole/bend tables plus standalone engineering SVG output."""

    datum_origin_xy_mm: tuple[float, float]
    hole_rows: tuple[TaggedHoleRow, ...]
    bend_rows: tuple[TaggedBendRow, ...]
    svg_text: str
    sha256: str


def build_hole_and_bend_tables(
    holes: Sequence[HoleFeatureInput],
    bends: Sequence[BendFeatureInput] = (),
    datum_origin_xy_mm: tuple[float, float] = (0.0, 0.0),
    title: str = "HOLE & BEND SCHEDULE",
) -> HoleBendTableBundle:
    """Auto-tag holes (A1..An, B1..Bn by size) & bends (B1..Bn) and render SVG."""
    ox, oy = datum_origin_xy_mm

    # Group holes deterministically by (rounded diameter, depth_label)
    groups: dict[tuple[float, str], list[HoleFeatureInput]] = {}
    for h in holes:
        key = (round(h.diameter_mm, 3), h.depth_label)
        groups.setdefault(key, []).append(h)

    hole_rows: list[TaggedHoleRow] = []
    for g_idx, key in enumerate(sorted(groups.keys())):
        letter = chr(ord("A") + (g_idx % 26))
        members = sorted(groups[key], key=lambda item: (round(item.x_mm - ox, 4), round(item.y_mm - oy, 4)))
        for m_idx, h in enumerate(members, start=1):
            hole_rows.append(
                TaggedHoleRow(
                    tag=f"{letter}{m_idx}",
                    group_letter=letter,
                    x_rel_mm=h.x_mm - ox,
                    y_rel_mm=h.y_mm - oy,
                    diameter_mm=h.diameter_mm,
                    depth_label=h.depth_label,
                    tolerance_label=h.tolerance_label,
                )
            )

    bend_rows: list[TaggedBendRow] = []
    for b_idx, b in enumerate(bends, start=1):
        bend_rows.append(
            TaggedBendRow(
                tag=f"B{b_idx}",
                direction=b.direction.upper(),
                angle_deg=b.angle_deg,
                inner_radius_mm=b.inner_radius_mm,
                bend_length_mm=b.bend_length_mm,
            )
        )

    svg = _render_tables_svg(title, hole_rows, bend_rows, datum_origin_xy_mm)
    payload = {
        "datum": [round(ox, 4), round(oy, 4)],
        "holes": [r.__dict__ for r in hole_rows],
        "bends": [r.__dict__ for r in bend_rows],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return HoleBendTableBundle(
        datum_origin_xy_mm=datum_origin_xy_mm,
        hole_rows=tuple(hole_rows),
        bend_rows=tuple(bend_rows),
        svg_text=svg,
        sha256=digest,
    )


def _render_tables_svg(
    title: str,
    hole_rows: Sequence[TaggedHoleRow],
    bend_rows: Sequence[TaggedBendRow],
    datum_origin: tuple[float, float],
) -> str:
    row_h = 22
    h_height = 56 + max(1, len(hole_rows)) * row_h
    b_height = (56 + max(1, len(bend_rows)) * row_h) if bend_rows else 0
    total_h = 50 + h_height + (24 + b_height if bend_rows else 0)
    width = 620

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{total_h}" viewBox="0 0 {width} {total_h}">',
        '  <rect width="100%" height="100%" fill="#ffffff"/>',
        f'  <text x="16" y="28" font-family="monospace" font-size="14" font-weight="bold">{title} (ORIGIN {datum_origin[0]:.2f}, {datum_origin[1]:.2f})</text>',
    ]

    # Hole Table
    y0 = 44
    lines.append(f'  <g id="hole-table" transform="translate(16,{y0})">')
    lines.append(f'    <rect x="0" y="0" width="588" height="{h_height}" fill="none" stroke="#111" stroke-width="1.2"/>')
    lines.append('    <rect x="0" y="0" width="588" height="24" fill="#eef2f6" stroke="#111" stroke-width="1"/>')
    lines.append('    <text x="8" y="16" font-family="monospace" font-size="11" font-weight="bold">HOLE TABLE (MM)</text>')
    cols = [("TAG", 8), ("X LOC", 75), ("Y LOC", 165), ("DIA", 255), ("DEPTH", 345), ("TOL", 455)]
    for label, cx in cols:
        lines.append(f'    <text x="{cx}" y="42" font-family="monospace" font-size="10" font-weight="bold">{label}</text>')
    lines.append('    <line x1="0" y1="48" x2="588" y2="48" stroke="#111" stroke-width="1"/>')
    for idx, r in enumerate(hole_rows):
        ry = 64 + idx * row_h
        lines.append(
            f'    <text x="8" y="{ry}" font-family="monospace" font-size="10">{r.tag}</text>'
            f'<text x="75" y="{ry}" font-family="monospace" font-size="10">{r.x_rel_mm:.2f}</text>'
            f'<text x="165" y="{ry}" font-family="monospace" font-size="10">{r.y_rel_mm:.2f}</text>'
            f'<text x="255" y="{ry}" font-family="monospace" font-size="10">Ø{r.diameter_mm:.2f}</text>'
            f'<text x="345" y="{ry}" font-family="monospace" font-size="10">{r.depth_label}</text>'
            f'<text x="455" y="{ry}" font-family="monospace" font-size="10">{r.tolerance_label}</text>'
        )
    lines.append("  </g>")

    if bend_rows:
        yb = y0 + h_height + 20
        lines.append(f'  <g id="bend-table" transform="translate(16,{yb})">')
        lines.append(f'    <rect x="0" y="0" width="588" height="{b_height}" fill="none" stroke="#111" stroke-width="1.2"/>')
        lines.append('    <rect x="0" y="0" width="588" height="24" fill="#eef2f6" stroke="#111" stroke-width="1"/>')
        lines.append('    <text x="8" y="16" font-family="monospace" font-size="11" font-weight="bold">BEND TABLE (MM / DEG)</text>')
        bcols = [("TAG", 8), ("DIR", 90), ("ANGLE", 190), ("INNER R", 310), ("LENGTH", 440)]
        for label, cx in bcols:
            lines.append(f'    <text x="{cx}" y="42" font-family="monospace" font-size="10" font-weight="bold">{label}</text>')
        lines.append('    <line x1="0" y1="48" x2="588" y2="48" stroke="#111" stroke-width="1"/>')
        for idx, b in enumerate(bend_rows):
            ry = 64 + idx * row_h
            lines.append(
                f'    <text x="8" y="{ry}" font-family="monospace" font-size="10">{b.tag}</text>'
                f'<text x="90" y="{ry}" font-family="monospace" font-size="10">{b.direction}</text>'
                f'<text x="190" y="{ry}" font-family="monospace" font-size="10">{b.angle_deg:.1f}°</text>'
                f'<text x="310" y="{ry}" font-family="monospace" font-size="10">R{b.inner_radius_mm:.2f}</text>'
                f'<text x="440" y="{ry}" font-family="monospace" font-size="10">{b.bend_length_mm:.2f}</text>'
            )
        lines.append("  </g>")

    lines.append("</svg>\n")
    return "\n".join(lines)
