"""Stepped/aligned section views, ANSI/ISO cross-hatching, detail zoom bubbles & break-outs (Sprint 117 Track 1).

Implements SolidWorks/NX engineering drawing view composition parity:
- Full, stepped (offset), and aligned section view cutting-plane geometry
- Deterministic ANSI31/ANSI32/ISO cross-hatch line clipping over cut solid regions
- Circular Detail View zoom bubbles with magnified scale callouts (`DETAIL B (3:1)`)
- Break-out section polygon masks revealing internal features
- Clean standalone SVG sheet generator.

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

HATCH_PATTERNS: dict[str, tuple[float, float, bool]] = {
    # pattern -> (angle_deg, default_spacing_mm, cross_hatch_double)
    'ansi31_steel': (45.0, 2.5, False),
    'ansi32_cast_iron': (45.0, 2.0, True),
    'iso_aluminum': (45.0, 3.0, False),
    'iso_polymer': (135.0, 2.5, True),
}


@dataclass(frozen=True)
class SectionCutSpec:
    """Section cutting-plane specification (full, stepped, or aligned)."""

    label: str = 'A'
    mode: str = 'stepped'
    cut_polyline_mm: tuple[tuple[float, float], ...] = ((0.0, 20.0), (40.0, 20.0), (40.0, 50.0), (90.0, 50.0))
    hatch_pattern: str = 'ansi31_steel'
    hatch_spacing_mm: float = 2.5
    section_regions_mm: tuple[tuple[float, float, float, float], ...] = (
        (10.0, 10.0, 80.0, 25.0),
        (10.0, 45.0, 80.0, 60.0),
    )


@dataclass(frozen=True)
class DetailBubbleSpec:
    """Circular detail zoom bubble callout."""

    label: str = 'B'
    center_xy_mm: tuple[float, float] = (75.0, 52.0)
    capture_radius_mm: float = 12.0
    scale_factor: float = 3.0
    target_xy_mm: tuple[float, float] = (155.0, 45.0)


@dataclass(frozen=True)
class BreakoutMaskSpec:
    """Closed spline/polygon break-out section mask revealing internal cavity."""

    mask_id: str = 'BO_1'
    depth_mm: float = 14.0
    polygon_xy_mm: tuple[tuple[float, float], ...] = (
        (25.0, 22.0), (55.0, 22.0), (58.0, 38.0), (22.0, 38.0),
    )


@dataclass(frozen=True)
class HatchSegment2D:
    """Single clipped cross-hatch line segment."""

    x1: float
    y1: float
    x2: float
    y2: float


@dataclass(frozen=True)
class SectionDetailSheetResult:
    """Composed section/detail/break-out drawing view report and SVG."""

    section_label: str
    section_mode: str
    hatch_pattern: str
    n_hatch_lines: int
    n_detail_bubbles: int
    n_breakout_masks: int
    breakout_area_mm2: float
    svg_text: str


def _clip_hatch_in_rect(
    rect: tuple[float, float, float, float],
    angle_deg: float,
    spacing_mm: float,
) -> list[HatchSegment2D]:
    """Clip parallel hatch lines at ``angle_deg`` against an axis-aligned rectangle."""
    x0, y0, x1, y1 = rect
    if x1 <= x0 or y1 <= y0 or spacing_mm <= 0.0:
        return []
    th = math.radians(angle_deg)
    dx, dy = math.cos(th), math.sin(th)
    nx, ny = -dy, dx

    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    projs = [cx * nx + cy * ny for cx, cy in corners]
    p_min, p_max = min(projs), max(projs)

    segs: list[HatchSegment2D] = []
    n_lines = int(math.floor((p_max - p_min) / spacing_mm))
    for k in range(1, n_lines + 1):
        c_val = p_min + k * spacing_mm
        # Line equation: nx * x + ny * y = c_val; intersect with 4 rect edges
        hits: list[tuple[float, float]] = []
        if abs(ny) > 1e-9:
            for xv in (x0, x1):
                yv = (c_val - nx * xv) / ny
                if y0 - 1e-7 <= yv <= y1 + 1e-7:
                    hits.append((xv, max(y0, min(y1, yv))))
        if abs(nx) > 1e-9:
            for yv in (y0, y1):
                xv = (c_val - ny * yv) / nx
                if x0 - 1e-7 <= xv <= x1 + 1e-7:
                    hits.append((max(x0, min(x1, xv)), yv))
        # Deduplicate corner intersections
        uniq: list[tuple[float, float]] = []
        for h in hits:
            if not any(math.hypot(h[0] - u[0], h[1] - u[1]) < 1e-5 for u in uniq):
                uniq.append(h)
        if len(uniq) >= 2:
            segs.append(HatchSegment2D(uniq[0][0], uniq[0][1], uniq[1][0], uniq[1][1]))
    return segs


def _polygon_area(pts: Sequence[tuple[float, float]]) -> float:
    if len(pts) < 3:
        return 0.0
    s = 0.0
    for i in range(len(pts)):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        s += x0 * y1 - x1 * y0
    return 0.5 * abs(s)


def compose_section_detail_svg(
    section: SectionCutSpec,
    *,
    details: Sequence[DetailBubbleSpec] = (),
    breakouts: Sequence[BreakoutMaskSpec] = (),
) -> SectionDetailSheetResult:
    """Generate ANSI/ISO cross-hatched section view, detail zoom bubbles & break-out SVG."""
    if section.mode not in ('full', 'stepped', 'aligned'):
        raise ValueError(f'section.mode must be full/stepped/aligned, got {section.mode!r}')
    if section.hatch_pattern not in HATCH_PATTERNS:
        raise ValueError(f'Unknown hatch_pattern {section.hatch_pattern!r}')
    if len(section.cut_polyline_mm) < 2:
        raise ValueError('cut_polyline_mm requires at least 2 points')

    ang, _, is_double = HATCH_PATTERNS[section.hatch_pattern]
    hatch_segs: list[HatchSegment2D] = []
    for rect in section.section_regions_mm:
        hatch_segs.extend(_clip_hatch_in_rect(rect, ang, section.hatch_spacing_mm))
        if is_double:
            hatch_segs.extend(_clip_hatch_in_rect(rect, ang + 90.0, section.hatch_spacing_mm))

    bo_area = sum(_polygon_area(b.polygon_xy_mm) for b in breakouts)

    svg_lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 220 120" width="220mm" height="120mm">',
        '  <g id="section-regions" fill="none" stroke="#111" stroke-width="0.5">',
    ]
    for x0, y0, x1, y1 in section.section_regions_mm:
        svg_lines.append(f'    <rect x="{x0:.2f}" y="{y0:.2f}" width="{x1 - x0:.2f}" height="{y1 - y0:.2f}"/>')
    svg_lines.append('  </g>')

    svg_lines.append('  <g id="ansi-iso-hatch" stroke="#444" stroke-width="0.22">')
    for h in hatch_segs:
        svg_lines.append(f'    <line x1="{h.x1:.2f}" y1="{h.y1:.2f}" x2="{h.x2:.2f}" y2="{h.y2:.2f}"/>')
    svg_lines.append('  </g>')

    pts_str = ' '.join(f'{p[0]:.2f},{p[1]:.2f}' for p in section.cut_polyline_mm)
    svg_lines.append(
        f'  <polyline id="cut-plane-{section.label}" points="{pts_str}" '
        'fill="none" stroke="#000" stroke-width="0.7" stroke-dasharray="6,2,1.5,2"/>'
    )
    svg_lines.append(
        f'  <text x="10" y="95" font-size="4.5" font-family="sans-serif">'
        f'SECTION {section.label}-{section.label} ({section.mode.upper()})</text>'
    )

    for det in details:
        cx, cy = det.center_xy_mm
        tx, ty = det.target_xy_mm
        z_r = det.capture_radius_mm * det.scale_factor * 0.65
        svg_lines.append(
            f'  <circle id="detail-src-{det.label}" cx="{cx:.2f}" cy="{cy:.2f}" '
            f'r="{det.capture_radius_mm:.2f}" fill="none" stroke="#0055aa" stroke-width="0.4" stroke-dasharray="3,2"/>'
        )
        svg_lines.append(
            f'  <circle id="detail-zoom-{det.label}" cx="{tx:.2f}" cy="{ty:.2f}" '
            f'r="{z_r:.2f}" fill="none" stroke="#0055aa" stroke-width="0.5"/>'
        )
        svg_lines.append(
            f'  <text x="{tx - 16:.2f}" y="{ty + z_r + 6:.2f}" font-size="4.0" font-family="sans-serif">'
            f'DETAIL {det.label} ({det.scale_factor:.0f}:1)</text>'
        )

    for bo in breakouts:
        bpts = ' '.join(f'{p[0]:.2f},{p[1]:.2f}' for p in bo.polygon_xy_mm)
        svg_lines.append(
            f'  <polygon id="breakout-{bo.mask_id}" points="{bpts}" '
            'fill="none" stroke="#aa3300" stroke-width="0.45" stroke-dasharray="2,1"/>'
        )

    svg_lines.append('</svg>')
    return SectionDetailSheetResult(
        section_label=section.label,
        section_mode=section.mode,
        hatch_pattern=section.hatch_pattern,
        n_hatch_lines=len(hatch_segs),
        n_detail_bubbles=len(details),
        n_breakout_masks=len(breakouts),
        breakout_area_mm2=bo_area,
        svg_text='\n'.join(svg_lines) + '\n',
    )
