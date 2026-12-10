"""ASME B31.3 pipe-spool isometric SVG generator with weld balloons and cut BOM.

Projects 3D pipe-spool runs to a true 30-degree isometric SVG drawing with
numbered shop/field weld balloons, cut-length BOM table, north arrow, and
ASME B31.3 hydrotest certification block.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Sequence

Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class PipeSpoolSegment:
    """Single straight pipe run in a 3D pipe spool."""

    seg_id: str
    start_mm: Vec3
    end_mm: Vec3
    nps: str = '2"'
    schedule: str = "SCH 40S"
    material: str = "ASTM A312 TP316L"
    end_weld_type: str = "BW"
    is_field_weld: bool = False

    def __post_init__(self) -> None:
        if not self.seg_id:
            raise ValueError("seg_id must be non-empty.")
        if self.length_mm() <= 1e-6:
            raise ValueError(f"Segment {self.seg_id} has zero length.")

    def length_mm(self) -> float:
        return math.dist(self.start_mm, self.end_mm)


@dataclass(frozen=True)
class SpoolDesignSpec:
    """ASME B31.3 process & hydrotest design conditions for a pipe spool."""

    spool_id: str
    line_number: str = "L-100-316L-2"
    design_pressure_bar: float = 25.0
    design_temp_c: float = 120.0
    hydrotest_factor: float = 1.5
    fluid_service: str = "PROCESS_WATER"

    def __post_init__(self) -> None:
        if not self.spool_id or self.design_pressure_bar <= 0.0 or self.hydrotest_factor < 1.0:
            raise ValueError("Invalid spool design specification.")


@dataclass(frozen=True)
class WeldBalloonRecord:
    """Numbered weld callout on the pipe-spool isometric."""

    weld_tag: str
    weld_type: str
    is_field: bool
    position_mm: Vec3


@dataclass(frozen=True)
class CutLengthBomItem:
    """Aggregated pipe cut-length BOM entry."""

    item_no: int
    nps: str
    schedule: str
    material: str
    piece_count: int
    total_length_mm: float


@dataclass(frozen=True)
class PipeSpoolIsometricResult:
    """Generated pipe-spool isometric SVG, weld log, cut BOM, and hydrotest data."""

    spool_id: str
    total_pipe_length_mm: float
    hydrotest_pressure_bar: float
    weld_balloons: tuple[WeldBalloonRecord, ...]
    cut_bom: tuple[CutLengthBomItem, ...]
    svg_text: str
    sha256: str


def _iso_project(pt: Vec3) -> tuple[float, float]:
    """True 30-degree isometric projection from 3D (X=East, Y=North, Z=Up) to 2D."""
    c30 = math.cos(math.radians(30.0))
    s30 = 0.5
    ix = (pt[0] - pt[1]) * c30
    iy = -(pt[0] + pt[1]) * s30 - pt[2]
    return ix, iy


def generate_pipe_spool_isometric(
    spec: SpoolDesignSpec,
    segments: Sequence[PipeSpoolSegment],
) -> PipeSpoolIsometricResult:
    """Generate an ASME B31.3 pipe-spool isometric SVG with weld balloons & BOM."""
    if not segments:
        raise ValueError("At least one PipeSpoolSegment is required.")

    # Weld balloons at every segment junction + end flange/weld
    welds: list[WeldBalloonRecord] = []
    for idx, seg in enumerate(segments, start=1):
        tag = f"FW{idx}" if seg.is_field_weld else f"SW{idx}"
        welds.append(
            WeldBalloonRecord(
                weld_tag=tag,
                weld_type=seg.end_weld_type,
                is_field=seg.is_field_weld,
                position_mm=seg.end_mm,
            )
        )

    # Aggregate cut-length BOM by (nps, schedule, material)
    bom_map: dict[tuple[str, str, str], list[float]] = {}
    total_len = 0.0
    for seg in segments:
        ln = seg.length_mm()
        total_len += ln
        bom_map.setdefault((seg.nps, seg.schedule, seg.material), []).append(ln)

    cut_bom: list[CutLengthBomItem] = []
    for item_no, key in enumerate(sorted(bom_map.keys()), start=1):
        lengths = bom_map[key]
        cut_bom.append(
            CutLengthBomItem(
                item_no=item_no,
                nps=key[0],
                schedule=key[1],
                material=key[2],
                piece_count=len(lengths),
                total_length_mm=sum(lengths),
            )
        )

    hydro_bar = spec.design_pressure_bar * spec.hydrotest_factor
    svg = _render_spool_iso_svg(spec, segments, welds, cut_bom, hydro_bar)

    payload = {
        "spool_id": spec.spool_id,
        "total_len": round(total_len, 3),
        "hydro_bar": round(hydro_bar, 3),
        "welds": [w.weld_tag for w in welds],
        "bom": [(b.nps, b.piece_count, round(b.total_length_mm, 2)) for b in cut_bom],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return PipeSpoolIsometricResult(
        spool_id=spec.spool_id,
        total_pipe_length_mm=total_len,
        hydrotest_pressure_bar=hydro_bar,
        weld_balloons=tuple(welds),
        cut_bom=tuple(cut_bom),
        svg_text=svg,
        sha256=digest,
    )


def _render_spool_iso_svg(
    spec: SpoolDesignSpec,
    segments: Sequence[PipeSpoolSegment],
    welds: Sequence[WeldBalloonRecord],
    cut_bom: Sequence[CutLengthBomItem],
    hydro_bar: float,
) -> str:
    # Fit projected isometric geometry into left canvas (40..440 x 60..360)
    proj_pts = [_iso_project(s.start_mm) for s in segments] + [_iso_project(s.end_mm) for s in segments]
    min_x = min(p[0] for p in proj_pts)
    max_x = max(p[0] for p in proj_pts)
    min_y = min(p[1] for p in proj_pts)
    max_y = max(p[1] for p in proj_pts)
    span_x = max(max_x - min_x, 1.0)
    span_y = max(max_y - min_y, 1.0)
    scale = min(360.0 / span_x, 260.0 / span_y)

    def _to_canvas(pt3: Vec3) -> tuple[float, float]:
        ix, iy = _iso_project(pt3)
        return 60.0 + (ix - min_x) * scale, 80.0 + (iy - min_y) * scale

    lines: list[str] = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="760" height="440" viewBox="0 0 760 440">',
        '  <rect width="100%" height="100%" fill="#ffffff" stroke="#111" stroke-width="2"/>',
        f'  <text x="20" y="30" font-family="monospace" font-size="14" font-weight="bold">ISOMETRIC SPOOL: {spec.spool_id} | LINE: {spec.line_number}</text>',
        # North arrow
        '  <g id="north-arrow" transform="translate(690,55)">',
        '    <line x1="0" y1="22" x2="-18" y2="-10" stroke="#111" stroke-width="2"/>',
        '    <polygon points="-18,-10 -10,-6 -15,-1" fill="#111"/>',
        '    <text x="-28" y="-14" font-family="monospace" font-size="11" font-weight="bold">N</text>',
        '  </g>',
    ]

    for seg in segments:
        x1, y1 = _to_canvas(seg.start_mm)
        x2, y2 = _to_canvas(seg.end_mm)
        lines.append(f'  <line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="#0b3d91" stroke-width="3.5"/>')
        mx, my = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
        lines.append(f'  <text x="{mx + 4:.2f}" y="{my - 4:.2f}" font-family="monospace" font-size="9">{seg.seg_id} ({seg.length_mm():.0f}mm)</text>')

    for w in welds:
        wx, wy = _to_canvas(w.position_mm)
        lines.append(f'  <circle cx="{wx:.2f}" cy="{wy:.2f}" r="4" fill="#d9534f"/>')
        lines.append(f'  <circle cx="{wx + 20:.2f}" cy="{wy - 18:.2f}" r="11" fill="#fff" stroke="#111" stroke-width="1"/>')
        lines.append(f'  <text x="{wx + 12:.2f}" y="{wy - 15:.2f}" font-family="monospace" font-size="8">{w.weld_tag}</text>')

    # Cut-length BOM + ASME B31.3 Hydrotest block
    lines.append('  <g id="cut-bom" transform="translate(470,95)">')
    lines.append('    <rect x="0" y="0" width="270" height="175" fill="none" stroke="#111" stroke-width="1"/>')
    lines.append('    <text x="8" y="18" font-family="monospace" font-size="11" font-weight="bold">CUT-LENGTH BOM</text>')
    for idx, b in enumerate(cut_bom):
        ry = 40 + idx * 20
        lines.append(f'    <text x="8" y="{ry}" font-family="monospace" font-size="9">#{b.item_no} {b.nps} {b.schedule} x{b.piece_count} = {b.total_length_mm:.0f}mm</text>')
    lines.append('  </g>')

    lines.append('  <g id="hydrotest-block" transform="translate(470,290)">')
    lines.append('    <rect x="0" y="0" width="270" height="115" fill="#f7f9fc" stroke="#111" stroke-width="1"/>')
    lines.append('    <text x="8" y="18" font-family="monospace" font-size="11" font-weight="bold">ASME B31.3 HYDROTEST</text>')
    lines.append(f'    <text x="8" y="40" font-family="monospace" font-size="10">DESIGN: {spec.design_pressure_bar:.1f} bar @ {spec.design_temp_c:.0f} C</text>')
    lines.append(f'    <text x="8" y="60" font-family="monospace" font-size="10">HYDROTEST: {hydro_bar:.1f} bar ({spec.hydrotest_factor:.2f}x)</text>')
    lines.append(f'    <text x="8" y="80" font-family="monospace" font-size="10">SERVICE: {spec.fluid_service}</text>')
    lines.append(f'    <text x="8" y="100" font-family="monospace" font-size="10">WELDS: {len(welds)} TOTAL</text>')
    lines.append('  </g>')
    lines.append('</svg>\n')
    return "\n".join(lines)
