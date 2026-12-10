"""Drawing: AWS A2.4 / ISO 2553 Weld-Symbol & Weld-Map SVG Generator.

Pure Python welding annotation & schedule engine (zero OCC, PyQt6, or OpenGL):
- Supports AWS A2.4 and ISO 2553 (dashed identification line) conventions
- Weld types: fillet, v_groove, bevel_groove, square_groove, plug_slot
- Arrow-side, other-side, and both-sides symbol placement, all-around circle,
  field-weld flag, contour finish (flat/convex/concave), and tail process note
- Generates XML-valid per-callout `<g id="weld-symbol-...">`, full `<svg id="weld-map">`,
  Markdown weld-length / filler-volume schedule, and `.to_dict()`
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence
from xml.sax.saxutils import escape as _xml_escape

from kenforma.units import mm

_VALID_WELD_TYPES = frozenset({'fillet', 'v_groove', 'bevel_groove', 'square_groove', 'plug_slot'})
_VALID_SIDES = frozenset({'arrow', 'other', 'both'})
_VALID_CONTOURS = frozenset({'none', 'flat', 'convex', 'concave'})
_VALID_STANDARDS = frozenset({'AWS_A24', 'ISO_2553'})


def _length_mm(value: Any, name: str, *, allow_zero: bool = False, allow_negative: bool = False) -> float:
    """Validate a Pint length Quantity and return its magnitude in mm."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_mm):
        raise ValueError(f'{name} must be finite, got {val_mm}.')
    if not allow_negative:
        if allow_zero and val_mm < 0.0:
            raise ValueError(f'{name} must be >= 0 mm, got {val_mm:.4f} mm.')
        if not allow_zero and val_mm <= 0.0:
            raise ValueError(f'{name} must be > 0 mm, got {val_mm:.4f} mm.')
    return val_mm


@dataclass(frozen=True)
class WeldCalloutSpec:
    """Single AWS A2.4 / ISO 2553 weld callout specification (Pint lengths)."""

    weld_id: str
    weld_type: str
    leg_size: Any
    weld_length: Any
    side: str = 'arrow'
    pitch: Any = None
    segment_count: int = 1
    all_around: bool = False
    field_weld: bool = False
    contour: str = 'none'
    process: str = 'GMAW'
    x: Any = 50.0 * mm
    y: Any = 50.0 * mm
    note: str = ''


@dataclass(frozen=True)
class WeldScheduleRow:
    """Evaluated weld schedule row with effective throat, length & filler volume."""

    weld_id: str
    weld_type: str
    side: str
    leg_size_mm: float
    effective_throat_mm: float
    segment_length_mm: float
    pitch_mm: float | None
    total_weld_length_mm: float
    filler_volume_cm3: float
    filler_mass_g: float
    all_around: bool
    field_weld: bool
    process: str
    symbol_svg: str


@dataclass(frozen=True)
class WeldMapResult:
    """Complete AWS A2.4 / ISO 2553 weld-map SVG & weld-length schedule."""

    title: str
    standard: str
    total_callouts: int
    total_weld_length_mm: float
    total_filler_volume_cm3: float
    total_filler_mass_g: float
    rows: tuple[WeldScheduleRow, ...]
    map_svg: str
    markdown: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['rows'] = [asdict(r) for r in self.rows]
        return data


def _glyph_svg(weld_type: str, cx: float, cy: float, above: bool) -> list[str]:
    """Render one weld-type glyph above (other side) or below (arrow side) ref line."""
    s = -1.0 if above else 1.0
    h = 10.0 * s
    if weld_type == 'fillet':
        pts = f'{cx - 5.0:.1f},{cy:.1f} {cx - 5.0:.1f},{cy + h:.1f} {cx + 6.0:.1f},{cy:.1f}'
        return [f'    <polygon points="{pts}" fill="none" stroke="#111111" stroke-width="1.2"/>']
    if weld_type == 'v_groove':
        return [
            f'    <line x1="{cx:.1f}" y1="{cy:.1f}" x2="{cx - 6.0:.1f}" y2="{cy + h:.1f}" stroke="#111111" stroke-width="1.2"/>',
            f'    <line x1="{cx:.1f}" y1="{cy:.1f}" x2="{cx + 6.0:.1f}" y2="{cy + h:.1f}" stroke="#111111" stroke-width="1.2"/>',
        ]
    if weld_type == 'bevel_groove':
        return [
            f'    <line x1="{cx - 3.0:.1f}" y1="{cy:.1f}" x2="{cx - 3.0:.1f}" y2="{cy + h:.1f}" stroke="#111111" stroke-width="1.2"/>',
            f'    <line x1="{cx - 3.0:.1f}" y1="{cy:.1f}" x2="{cx + 6.0:.1f}" y2="{cy + h:.1f}" stroke="#111111" stroke-width="1.2"/>',
        ]
    if weld_type == 'square_groove':
        return [
            f'    <line x1="{cx - 3.0:.1f}" y1="{cy:.1f}" x2="{cx - 3.0:.1f}" y2="{cy + h:.1f}" stroke="#111111" stroke-width="1.2"/>',
            f'    <line x1="{cx + 3.0:.1f}" y1="{cy:.1f}" x2="{cx + 3.0:.1f}" y2="{cy + h:.1f}" stroke="#111111" stroke-width="1.2"/>',
        ]
    # plug_slot
    y_top = cy + h if above else cy
    return [
        f'    <rect x="{cx - 6.0:.1f}" y="{y_top:.1f}" width="12.0" height="{abs(h):.1f}" fill="none" stroke="#111111" stroke-width="1.2"/>'
    ]


def _render_single_symbol_svg(
    wid: str,
    weld_type: str,
    side: str,
    size_mm: float,
    seg_len_mm: float,
    pitch_mm: float | None,
    all_around: bool,
    field_weld: bool,
    contour: str,
    process: str,
    standard: str,
    ax: float,
    ay: float,
) -> str:
    rx, ry = ax + 24.0, ay - 22.0
    ref_len = 66.0
    cx = rx + 30.0
    parts = [
        f'  <g id="weld-symbol-{_xml_escape(wid)}" data-standard="{standard}" data-type="{weld_type}">',
        f'    <line x1="{ax:.1f}" y1="{ay:.1f}" x2="{rx:.1f}" y2="{ry:.1f}" stroke="#111111" stroke-width="1.1"/>',
        f'    <line x1="{rx:.1f}" y1="{ry:.1f}" x2="{rx + ref_len:.1f}" y2="{ry:.1f}" stroke="#111111" stroke-width="1.2"/>',
    ]
    if standard == 'ISO_2553':
        parts.append(
            f'    <line x1="{rx:.1f}" y1="{ry + 3.0:.1f}" x2="{rx + ref_len:.1f}" y2="{ry + 3.0:.1f}" '
            f'stroke="#111111" stroke-width="0.8" stroke-dasharray="3,2"/>'
        )
    if all_around:
        parts.append(f'    <circle cx="{rx:.1f}" cy="{ry:.1f}" r="4.0" fill="none" stroke="#111111" stroke-width="1.0"/>')
    if field_weld:
        parts.append(f'    <line x1="{rx:.1f}" y1="{ry:.1f}" x2="{rx:.1f}" y2="{ry - 12.0:.1f}" stroke="#111111" stroke-width="1.0"/>')
        parts.append(
            f'    <polygon points="{rx:.1f},{ry - 12.0:.1f} {rx + 8.0:.1f},{ry - 9.0:.1f} {rx:.1f},{ry - 6.0:.1f}" fill="#111111"/>'
        )

    if side in ('arrow', 'both'):
        parts.extend(_glyph_svg(weld_type, cx, ry, above=False))
    if side in ('other', 'both'):
        parts.extend(_glyph_svg(weld_type, cx, ry, above=True))

    if contour != 'none':
        cy_c = ry - 13.0 if side == 'other' else ry + 13.0
        parts.append(
            f'    <text x="{cx:.1f}" y="{cy_c:.1f}" text-anchor="middle" font-family="monospace" font-size="7">'
            f'{_xml_escape(contour[0].upper())}</text>'
        )

    size_txt = f'{size_mm:.1f}'
    len_txt = f'{seg_len_mm:.0f}-{pitch_mm:.0f}' if pitch_mm is not None else f'{seg_len_mm:.0f}'
    y_txt = ry + 11.0 if side != 'other' else ry - 3.0
    parts.append(
        f'    <text x="{cx - 10.0:.1f}" y="{y_txt:.1f}" text-anchor="end" font-family="monospace" font-size="8.5">{size_txt}</text>'
    )
    parts.append(
        f'    <text x="{cx + 10.0:.1f}" y="{y_txt:.1f}" text-anchor="start" font-family="monospace" font-size="8.5">{len_txt}</text>'
    )
    if process:
        tx = rx + ref_len
        parts.append(f'    <line x1="{tx:.1f}" y1="{ry:.1f}" x2="{tx + 8.0:.1f}" y2="{ry - 6.0:.1f}" stroke="#111111" stroke-width="1.0"/>')
        parts.append(f'    <line x1="{tx:.1f}" y1="{ry:.1f}" x2="{tx + 8.0:.1f}" y2="{ry + 6.0:.1f}" stroke="#111111" stroke-width="1.0"/>')
        parts.append(
            f'    <text x="{tx + 10.0:.1f}" y="{ry + 3.0:.1f}" font-family="monospace" font-size="8">{_xml_escape(process)}</text>'
        )
    parts.append('  </g>')
    return '\n'.join(parts)


def build_weld_map_svg(
    callouts: Sequence[WeldCalloutSpec],
    *,
    standard: str = 'AWS_A24',
    title: str = 'WELD SYMBOL MAP & LENGTH SCHEDULE',
    filler_density_g_cm3: float = 7.85,
) -> WeldMapResult:
    """Build AWS A2.4 or ISO 2553 weld-symbol SVG map & weld-length schedule."""
    if not callouts:
        raise ValueError('callouts must be a non-empty sequence.')
    std = standard.strip().upper()
    if std not in _VALID_STANDARDS:
        raise ValueError(f'standard must be AWS_A24 or ISO_2553, got {standard!r}.')
    rho_g_cm3 = float(filler_density_g_cm3)
    if not math.isfinite(rho_g_cm3) or rho_g_cm3 <= 0.0:
        raise ValueError('filler_density_g_cm3 must be finite and > 0.')

    seen_ids: set[str] = set()
    parsed: list[tuple[str, WeldScheduleRow]] = []
    max_x, max_y = 240.0, 140.0

    for idx, c in enumerate(callouts):
        if not isinstance(c, WeldCalloutSpec):
            raise TypeError(f'callouts[{idx}] must be WeldCalloutSpec, got {type(c).__name__}.')
        wid = c.weld_id.strip()
        if not wid or wid in seen_ids:
            raise ValueError(f'Weld callout id {wid!r} is empty or duplicated.')
        seen_ids.add(wid)

        wtype = c.weld_type.strip().lower()
        side = c.side.strip().lower()
        contour = c.contour.strip().lower()
        if wtype not in _VALID_WELD_TYPES:
            raise ValueError(f'Unknown weld_type {c.weld_type!r}. Use {sorted(_VALID_WELD_TYPES)}.')
        if side not in _VALID_SIDES:
            raise ValueError(f'Unknown side {c.side!r}. Use {sorted(_VALID_SIDES)}.')
        if contour not in _VALID_CONTOURS:
            raise ValueError(f'Unknown contour {c.contour!r}. Use {sorted(_VALID_CONTOURS)}.')
        if not isinstance(c.segment_count, int) or isinstance(c.segment_count, bool) or c.segment_count < 1:
            raise ValueError(f'segment_count must be an int >= 1, got {c.segment_count!r}.')

        leg_mm = _length_mm(c.leg_size, f'callouts[{idx}].leg_size')
        seg_mm = _length_mm(c.weld_length, f'callouts[{idx}].weld_length')
        pitch_mm = None if c.pitch is None else _length_mm(c.pitch, f'callouts[{idx}].pitch')
        if pitch_mm is not None and pitch_mm < seg_mm:
            raise ValueError(f'pitch ({pitch_mm:.1f} mm) must be >= weld_length ({seg_mm:.1f} mm).')
        ax = _length_mm(c.x, f'callouts[{idx}].x', allow_zero=True, allow_negative=True)
        ay = _length_mm(c.y, f'callouts[{idx}].y', allow_zero=True, allow_negative=True)
        max_x, max_y = max(max_x, ax + 140.0), max(max_y, ay + 60.0)

        side_mult = 2.0 if side == 'both' else 1.0
        tot_len_mm = seg_mm * float(c.segment_count) * side_mult
        throat_mm = (0.70710678 * leg_mm) if wtype == 'fillet' else leg_mm
        # Cross-sectional weld metal area (mm^2) -> volume in cm^3
        area_mm2 = (0.5 * (leg_mm ** 2)) if wtype == 'fillet' else (0.75 * (leg_mm ** 2))
        vol_cm3 = (area_mm2 * tot_len_mm) / 1000.0
        mass_g = vol_cm3 * rho_g_cm3

        sym_svg = _render_single_symbol_svg(
            wid, wtype, side, leg_mm, seg_mm, pitch_mm, c.all_around, c.field_weld,
            contour, c.process.strip(), std, ax, ay,
        )
        row = WeldScheduleRow(
            wid, wtype, side, leg_mm, throat_mm, seg_mm, pitch_mm, tot_len_mm,
            vol_cm3, mass_g, c.all_around, c.field_weld, c.process.strip(), sym_svg,
        )
        parsed.append((wid, row))

    ordered = tuple(item[1] for item in sorted(parsed))
    tot_len = sum(r.total_weld_length_mm for r in ordered)
    tot_vol = sum(r.filler_volume_cm3 for r in ordered)
    tot_mass = sum(r.filler_mass_g for r in ordered)

    svg_parts = [
        f'<svg id="weld-map" data-standard="{std}" width="{max_x:.0f}" height="{max_y:.0f}" '
        f'viewBox="0 0 {max_x:.0f} {max_y:.0f}" xmlns="http://www.w3.org/2000/svg">',
        f'  <text x="10" y="18" font-family="monospace" font-size="11" font-weight="bold">{_xml_escape(title)} ({std})</text>',
    ]
    svg_parts.extend(r.symbol_svg for r in ordered)
    svg_parts.append('</svg>')

    md_lines = [
        f'### {title} ({std})',
        '| ID | Type | Side | Size (mm) | Throat (mm) | Total Length (mm) | Filler (g) | Process |',
        '| --- | --- | --- | ---: | ---: | ---: | ---: | --- |',
    ]
    for r in ordered:
        md_lines.append(
            f'| {r.weld_id} | {r.weld_type} | {r.side} | {r.leg_size_mm:.1f} | '
            f'{r.effective_throat_mm:.2f} | {r.total_weld_length_mm:.1f} | {r.filler_mass_g:.1f} | {r.process} |'
        )
    md_lines.append(
        f'\n**Totals:** Length = `{tot_len:.1f} mm` | Filler Volume = `{tot_vol:.2f} cm^3` | Mass = `{tot_mass:.1f} g`'
    )

    return WeldMapResult(
        title=title,
        standard=std,
        total_callouts=len(ordered),
        total_weld_length_mm=tot_len,
        total_filler_volume_cm3=tot_vol,
        total_filler_mass_g=tot_mass,
        rows=ordered,
        map_svg='\n'.join(svg_parts),
        markdown='\n'.join(md_lines),
    )
