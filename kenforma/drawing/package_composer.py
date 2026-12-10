"""End-to-End Engineering Drawing Sheet Composer (ASME/ISO Border, Title Block & Tables).

Pure Python — ZERO OCC, PyQt6, or OpenGL imports.
Composes a complete, deterministic, XML-valid manufacturing drawing ``<svg>``
combining standard sheet borders, zone grid labels (``A..D``, ``1..8``), an
ASME/ISO title block with projection symbol, and auto-positioned
``BOMTable``, ``RevisionTable``, ``HoleTable``, GD&T ``FeatureControlFrame``,
``WeldSymbol``, ``SurfaceFinishSymbol``, and numbered General Notes.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence
from xml.sax.saxutils import escape as _xml_escape

__all__ = [
    'DrawingSheetResult',
    'SHEET_SIZES_MM',
    'TitleBlockMetadata',
    'compose_engineering_sheet_svg',
]

SHEET_SIZES_MM: dict[str, tuple[float, float]] = {
    'A4': (297.0, 210.0),
    'A3': (420.0, 297.0),
    'A2': (594.0, 420.0),
    'A1': (841.0, 594.0),
    'ANSI_A': (279.4, 215.9),
    'ANSI_B': (431.8, 279.4),
    'ANSI_C': (558.8, 431.8),
    'ANSI_D': (863.6, 558.8),
}

_VALID_PROJECTIONS = ('third_angle', 'first_angle')


@dataclass(frozen=True)
class TitleBlockMetadata:
    """ASME Y14.1 / ISO 7200 engineering drawing title block metadata."""

    title: str
    part_number: str
    revision: str = 'A'
    material: str = 'UNSPECIFIED'
    scale: str = '1:1'
    drawn_by: str = ''
    date: str = ''
    units: str = 'MM'
    projection: str = 'third_angle'
    tolerance_note: str = 'UNLESS OTHERWISE SPECIFIED: ±0.1 MM, ±0.5°'

    def __post_init__(self) -> None:
        if not str(self.title).strip():
            raise ValueError('TitleBlockMetadata.title must be non-empty.')
        if not str(self.part_number).strip():
            raise ValueError('TitleBlockMetadata.part_number must be non-empty.')
        if self.projection not in _VALID_PROJECTIONS:
            raise ValueError(
                f"projection must be one of {_VALID_PROJECTIONS}, got {self.projection!r}."
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            'title': self.title,
            'part_number': self.part_number,
            'revision': self.revision,
            'material': self.material,
            'scale': self.scale,
            'drawn_by': self.drawn_by,
            'date': self.date,
            'units': self.units,
            'projection': self.projection,
            'tolerance_note': self.tolerance_note,
        }


@dataclass(frozen=True)
class DrawingSheetResult:
    """Composed engineering drawing sheet SVG and metadata."""

    sheet_size: str
    width_mm: float
    height_mm: float
    svg: str
    element_counts: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            'sheet_size': self.sheet_size,
            'width_mm': self.width_mm,
            'height_mm': self.height_mm,
            'element_counts': dict(self.element_counts),
            'svg_length': len(self.svg),
        }

    def write_svg(self, output_path: str | Path) -> Path:
        """Write the composed SVG string to ``output_path`` (UTF-8)."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.svg, encoding='utf-8')
        return out


def _render_border_and_zones(w: float, h: float, outer_m: float, inner_m: float) -> list[str]:
    """Render sheet border rectangles and ASME/ISO zone labels (A..D, 1..8)."""
    x0, y0 = inner_m, inner_m
    x1, y1 = w - inner_m, h - inner_m
    band = inner_m - outer_m
    parts: list[str] = [
        '<g class="kenforma-sheet-border" font-family="DejaVu Sans, Arial, sans-serif" font-size="3.2">',
        f'  <rect x="0.000" y="0.000" width="{w:.3f}" height="{h:.3f}" fill="#ffffff" stroke="none"/>',
        f'  <rect x="{outer_m:.3f}" y="{outer_m:.3f}" width="{w - 2.0 * outer_m:.3f}" '
        f'height="{h - 2.0 * outer_m:.3f}" fill="none" stroke="#111111" stroke-width="0.35"/>',
        f'  <rect x="{x0:.3f}" y="{y0:.3f}" width="{x1 - x0:.3f}" height="{y1 - y0:.3f}" '
        f'fill="none" stroke="#111111" stroke-width="0.60"/>',
    ]

    # Horizontal zones 1..8 along top & bottom margins
    n_cols = 8
    col_w = (x1 - x0) / n_cols
    for i in range(n_cols):
        cx = x0 + (i + 0.5) * col_w
        label = str(n_cols - i)
        parts.append(
            f'  <text x="{cx:.3f}" y="{outer_m + band * 0.72:.3f}" text-anchor="middle">{label}</text>'
        )
        parts.append(
            f'  <text x="{cx:.3f}" y="{y1 + band * 0.72:.3f}" text-anchor="middle">{label}</text>'
        )
        if i > 0:
            tx = x0 + i * col_w
            parts.append(
                f'  <line x1="{tx:.3f}" y1="{outer_m:.3f}" x2="{tx:.3f}" y2="{y0:.3f}" '
                f'stroke="#111111" stroke-width="0.25"/>'
            )
            parts.append(
                f'  <line x1="{tx:.3f}" y1="{y1:.3f}" x2="{tx:.3f}" y2="{h - outer_m:.3f}" '
                f'stroke="#111111" stroke-width="0.25"/>'
            )

    # Vertical zones A..D along left & right margins (D top -> A bottom per ASME)
    row_labels = ('D', 'C', 'B', 'A')
    row_h = (y1 - y0) / len(row_labels)
    for j, lbl in enumerate(row_labels):
        cy = y0 + (j + 0.5) * row_h + 1.1
        parts.append(
            f'  <text x="{outer_m + band * 0.5:.3f}" y="{cy:.3f}" text-anchor="middle">{lbl}</text>'
        )
        parts.append(
            f'  <text x="{x1 + band * 0.5:.3f}" y="{cy:.3f}" text-anchor="middle">{lbl}</text>'
        )
        if j > 0:
            ty = y0 + j * row_h
            parts.append(
                f'  <line x1="{outer_m:.3f}" y1="{ty:.3f}" x2="{x0:.3f}" y2="{ty:.3f}" '
                f'stroke="#111111" stroke-width="0.25"/>'
            )
            parts.append(
                f'  <line x1="{x1:.3f}" y1="{ty:.3f}" x2="{w - outer_m:.3f}" y2="{ty:.3f}" '
                f'stroke="#111111" stroke-width="0.25"/>'
            )

    parts.append('</g>')
    return parts


def _render_projection_symbol(x: float, y: float, projection: str) -> list[str]:
    """Render ISO/ASME first-angle or third-angle projection symbol inside title block."""
    if projection == 'third_angle':
        cx, tx0, tx1 = x + 6.0, x + 13.0, x + 23.0
        r_left, r_right = 2.0, 3.6
    else:
        cx, tx0, tx1 = x + 19.0, x + 3.0, x + 13.0
        r_left, r_right = 3.6, 2.0
    cy = y + 5.5
    return [
        f'  <circle cx="{cx:.3f}" cy="{cy:.3f}" r="3.6" fill="none" stroke="#111111" stroke-width="0.30"/>',
        f'  <circle cx="{cx:.3f}" cy="{cy:.3f}" r="2.0" fill="none" stroke="#111111" stroke-width="0.30"/>',
        f'  <polygon points="{tx0:.3f},{cy - r_left:.3f} {tx1:.3f},{cy - r_right:.3f} '
        f'{tx1:.3f},{cy + r_right:.3f} {tx0:.3f},{cy + r_left:.3f}" '
        f'fill="none" stroke="#111111" stroke-width="0.30"/>',
    ]


def _render_title_block(x: float, y: float, w: float, h: float, tb: TitleBlockMetadata) -> list[str]:
    """Render ASME/ISO lower-right title block at ``(x, y)`` of size ``(w, h)``."""
    esc = _xml_escape
    parts: list[str] = [
        f'<g class="kenforma-title-block" transform="translate({x:.3f},{y:.3f})" '
        f'font-family="DejaVu Sans, Arial, sans-serif">',
        f'  <rect x="0.000" y="0.000" width="{w:.3f}" height="{h:.3f}" '
        f'fill="#ffffff" stroke="#111111" stroke-width="0.55"/>',
        # Horizontal dividers
        f'  <line x1="0.000" y1="12.000" x2="{w:.3f}" y2="12.000" stroke="#111111" stroke-width="0.30"/>',
        f'  <line x1="0.000" y1="22.000" x2="{w:.3f}" y2="22.000" stroke="#111111" stroke-width="0.30"/>',
        f'  <line x1="0.000" y1="32.000" x2="{w:.3f}" y2="32.000" stroke="#111111" stroke-width="0.30"/>',
        # Vertical dividers
        '  <line x1="104.000" y1="0.000" x2="104.000" y2="32.000" stroke="#111111" stroke-width="0.30"/>',
        '  <line x1="132.000" y1="0.000" x2="132.000" y2="32.000" stroke="#111111" stroke-width="0.30"/>',
        '  <line x1="56.000" y1="12.000" x2="56.000" y2="32.000" stroke="#111111" stroke-width="0.30"/>',
        # Row 1: Title / Part Number / Rev
        '  <text x="2.0" y="3.5" font-size="2.0" fill="#555555">TITLE</text>',
        f'  <text x="2.0" y="9.2" font-size="4.2" font-weight="bold">{esc(tb.title)}</text>',
        '  <text x="106.0" y="3.5" font-size="2.0" fill="#555555">DWG / PART NO.</text>',
        f'  <text x="106.0" y="9.0" font-size="3.2" font-weight="bold">{esc(tb.part_number)}</text>',
        '  <text x="134.0" y="3.5" font-size="2.0" fill="#555555">REV</text>',
        f'  <text x="143.0" y="9.2" font-size="4.0" font-weight="bold" text-anchor="middle">{esc(tb.revision)}</text>',
        # Row 2: Material / Drawn By / Scale / Units
        '  <text x="2.0" y="15.2" font-size="2.0" fill="#555555">MATERIAL</text>',
        f'  <text x="2.0" y="20.0" font-size="3.0">{esc(tb.material)}</text>',
        '  <text x="58.0" y="15.2" font-size="2.0" fill="#555555">DRAWN BY</text>',
        f'  <text x="58.0" y="20.0" font-size="3.0">{esc(tb.drawn_by or "-")}</text>',
        '  <text x="106.0" y="15.2" font-size="2.0" fill="#555555">SCALE</text>',
        f'  <text x="106.0" y="20.0" font-size="3.0">{esc(tb.scale)}</text>',
        '  <text x="134.0" y="15.2" font-size="2.0" fill="#555555">UNITS</text>',
        f'  <text x="134.0" y="20.0" font-size="3.0">{esc(tb.units)}</text>',
        # Row 3: Date / Projection label / Projection symbol
        '  <text x="2.0" y="25.2" font-size="2.0" fill="#555555">DATE</text>',
        f'  <text x="2.0" y="30.0" font-size="3.0">{esc(tb.date or "-")}</text>',
        '  <text x="58.0" y="25.2" font-size="2.0" fill="#555555">PROJECTION</text>',
        f'  <text x="58.0" y="30.0" font-size="2.8">{esc(tb.projection.replace("_", " ").upper())}</text>',
        # Row 4: Tolerance note
        '  <text x="2.0" y="35.0" font-size="2.0" fill="#555555">GENERAL TOLERANCES</text>',
        f'  <text x="2.0" y="39.8" font-size="2.6">{esc(tb.tolerance_note)}</text>',
    ]
    parts.extend(_render_projection_symbol(105.0, 21.5, tb.projection))
    parts.append('</g>')
    return parts


def _estimate_table_height_mm(n_rows: int) -> float:
    return 7.5 + 7.5 + n_rows * 6.5


def compose_engineering_sheet_svg(
    sheet_size: str,
    title_block: TitleBlockMetadata,
    *,
    bom_table: Any = None,
    revision_table: Any = None,
    hole_table: Any = None,
    gdt_frames: Sequence[Any] = (),
    weld_symbols: Sequence[Any] = (),
    surface_symbols: Sequence[Any] = (),
    general_notes: Sequence[str] = (),
) -> DrawingSheetResult:
    """Compose a complete ASME/ISO engineering drawing sheet SVG."""
    key = str(sheet_size).strip().upper()
    if key not in SHEET_SIZES_MM:
        supported = ', '.join(sorted(SHEET_SIZES_MM))
        raise ValueError(f'Unknown sheet_size {sheet_size!r}. Supported: {supported}.')
    if not isinstance(title_block, TitleBlockMetadata):
        raise TypeError(
            f'title_block must be a TitleBlockMetadata instance, got {type(title_block).__name__}.'
        )

    w, h = SHEET_SIZES_MM[key]
    outer_m, inner_m = 6.0, 12.0
    ix0, iy0 = inner_m, inner_m
    ix1, iy1 = w - inner_m, h - inner_m

    tb_w, tb_h = 154.0, 42.0
    tb_x, tb_y = ix1 - tb_w, iy1 - tb_h

    svg_parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.1f}mm" height="{h:.1f}mm" '
        f'viewBox="0 0 {w:.3f} {h:.3f}">',
    ]
    svg_parts.extend(_render_border_and_zones(w, h, outer_m, inner_m))
    svg_parts.extend(_render_title_block(tb_x, tb_y, tb_w, tb_h, title_block))

    # Revision Table (upper-right)
    rev_count = 0
    if revision_table is not None:
        rev_count = len(getattr(revision_table, 'entries', ()))
        svg_parts.append(revision_table.to_svg(ix1 - 152.0, iy0))

    # BOM Table (above title block, right-aligned)
    bom_count = 0
    if bom_table is not None:
        bom_count = len(getattr(bom_table, 'rows', ()))
        bom_h = _estimate_table_height_mm(bom_count)
        svg_parts.append(bom_table.to_svg(ix1 - 154.0, max(iy0 + 2.0, tb_y - bom_h - 2.0)))

    # Hole Table (lower-left)
    hole_count = 0
    if hole_table is not None:
        hole_count = len(getattr(hole_table, 'entries', ()))
        hole_h = _estimate_table_height_mm(hole_count)
        svg_parts.append(hole_table.to_svg(ix0 + 2.0, max(iy0 + 2.0, iy1 - hole_h - 2.0)))

    # Numbered General Notes (upper-left)
    notes_bottom_y = iy0 + 6.0
    if general_notes:
        svg_parts.append(
            f'<g class="kenforma-general-notes" transform="translate({ix0 + 4.0:.3f},{iy0 + 6.0:.3f})" '
            f'font-family="DejaVu Sans, Arial, sans-serif" font-size="3.0">'
        )
        svg_parts.append('  <text x="0.0" y="0.0" font-weight="bold">NOTES:</text>')
        for idx, note in enumerate(general_notes, start=1):
            ny = idx * 4.8
            svg_parts.append(
                f'  <text x="0.0" y="{ny:.3f}">{idx}. {_xml_escape(str(note))}</text>'
            )
        svg_parts.append('</g>')
        notes_bottom_y = iy0 + 10.0 + len(general_notes) * 4.8

    # Callout strip (GD&T, Weld, Surface Finish)
    strip_x = ix0 + 4.0
    strip_y = notes_bottom_y + 4.0
    if gdt_frames or weld_symbols or surface_symbols:
        svg_parts.append('<g class="kenforma-callout-strip">')
        cx = strip_x
        for frame in gdt_frames:
            svg_parts.append(frame.to_svg(cx, strip_y))
            cx += 52.0
        cy = strip_y + (16.0 if gdt_frames else 0.0)
        wx = strip_x
        for weld in weld_symbols:
            svg_parts.append(weld.to_svg(wx, cy))
            wx += 42.0
        for surf in surface_symbols:
            svg_parts.append(surf.to_svg(wx, cy))
            wx += 26.0
        svg_parts.append('</g>')

    svg_parts.append('</svg>')
    svg_str = '\n'.join(svg_parts)

    counts = {
        'bom_rows': bom_count,
        'revision_entries': rev_count,
        'hole_entries': hole_count,
        'gdt_frames': len(gdt_frames),
        'weld_symbols': len(weld_symbols),
        'surface_symbols': len(surface_symbols),
        'general_notes': len(general_notes),
    }
    return DrawingSheetResult(
        sheet_size=key,
        width_mm=w,
        height_mm=h,
        svg=svg_str,
        element_counts=counts,
    )
