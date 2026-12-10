"""Drawing v4: ISO 1302 Surface-Finish Callouts, Bend-Sequence & Weld-Map Tables.

Pure Python (zero OCC, PyQt6, or OpenGL imports at module load time).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence
from xml.sax.saxutils import escape as _xml_escape

from kenforma.units import mm

ISO_ROUGHNESS_GRADES: dict[str, float] = {
    'N1': 0.025, 'N2': 0.05, 'N3': 0.1, 'N4': 0.2, 'N5': 0.4, 'N6': 0.8,
    'N7': 1.6, 'N8': 3.2, 'N9': 6.3, 'N10': 12.5, 'N11': 25.0, 'N12': 50.0,
}

_VALID_LAY_SYMBOLS = ('=', '⊥', 'X', 'M', 'C', 'R', 'P')
_VALID_REMOVAL_MODES = ('any', 'required', 'prohibited')
_VALID_BEND_DIRECTIONS = ('UP', 'DOWN')
_VALID_WELD_TYPES = ('fillet', 'square_groove', 'v_groove', 'bevel_groove', 'plug')
_VALID_WELD_PROCESSES = ('GMAW', 'GTAW', 'SMAW', 'FCAW', 'SAW', 'LBW')


def _require_length_mm(value: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} must be a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must have length dimensionality, got {value!r}.') from exc
    if not math.isfinite(val_mm):
        raise ValueError(f'{name} must be finite, got {val_mm!r}.')
    if (val_mm < 0.0) if allow_zero else (val_mm <= 0.0):
        raise ValueError(f'{name} out of range: {val_mm} mm.')
    return val_mm


def _require_positive_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f'{name} must be a positive number, got {type(value).__name__}.')
    val = float(value)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val!r}.')
    return val


def _nearest_iso_grade(ra_um: float) -> str:
    best_grade = 'N7'
    best_err = float('inf')
    for grade, ref_ra in ISO_ROUGHNESS_GRADES.items():
        err = abs(math.log10(ra_um) - math.log10(ref_ra))
        if err < best_err:
            best_err = err
            best_grade = grade
    return best_grade


def _render_svg_table(
    group_id: str,
    title: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    col_widths: Sequence[float],
    *,
    x0: float = 0.0,
    y0: float = 0.0,
    row_height: float = 22.0,
) -> str:
    total_w = sum(col_widths)
    total_h = row_height * (len(rows) + 2)
    parts = [
        f'<g id="{_xml_escape(group_id)}" font-family="monospace" font-size="11">',
        f'  <rect x="{x0:.1f}" y="{y0:.1f}" width="{total_w:.1f}" height="{total_h:.1f}" '
        'fill="#ffffff" stroke="#222222" stroke-width="1.2"/>',
        f'  <rect x="{x0:.1f}" y="{y0:.1f}" width="{total_w:.1f}" height="{row_height:.1f}" '
        'fill="#e8edf2" stroke="#222222" stroke-width="1.0"/>',
        f'  <text x="{x0 + 6.0:.1f}" y="{y0 + 15.0:.1f}" font-weight="bold">{_xml_escape(title)}</text>',
    ]
    y_hdr = y0 + row_height
    parts.append(
        f'  <rect x="{x0:.1f}" y="{y_hdr:.1f}" width="{total_w:.1f}" height="{row_height:.1f}" '
        'fill="#f5f7fa" stroke="#222222" stroke-width="0.8"/>'
    )
    cx = x0
    for hdr, cw in zip(headers, col_widths):
        parts.append(
            f'  <text x="{cx + 5.0:.1f}" y="{y_hdr + 15.0:.1f}" font-weight="bold">{_xml_escape(hdr)}</text>'
        )
        cx += cw

    for r_idx, row in enumerate(rows):
        ry = y0 + row_height * (r_idx + 2)
        parts.append(
            f'  <line x1="{x0:.1f}" y1="{ry:.1f}" x2="{x0 + total_w:.1f}" y2="{ry:.1f}" '
            'stroke="#888888" stroke-width="0.6"/>'
        )
        cx = x0
        for cell, cw in zip(row, col_widths):
            parts.append(
                f'  <text x="{cx + 5.0:.1f}" y="{ry + 15.0:.1f}">{_xml_escape(cell)}</text>'
            )
            cx += cw

    cx = x0
    for cw in col_widths[:-1]:
        cx += cw
        parts.append(
            f'  <line x1="{cx:.1f}" y1="{y_hdr:.1f}" x2="{cx:.1f}" y2="{y0 + total_h:.1f}" '
            'stroke="#888888" stroke-width="0.6"/>'
        )
    parts.append('</g>')
    return '\n'.join(parts)


@dataclass(frozen=True)
class SurfaceFinishSpec:
    """ISO 1302 / ASME B46.1 surface-texture specification."""

    ra_um: float | None = None
    iso_grade: str | None = None
    rz_um: float | None = None
    removal_mode: str = 'required'
    lay: str | None = None
    machining_allowance: Any = None
    process_note: str = ''


@dataclass(frozen=True)
class SurfaceFinishResult:
    """Normalized ISO 1302 / ASME B46.1 surface-finish callout & SVG symbol."""

    ra_um: float
    ra_microinch: float
    rz_um: float
    iso_grade: str
    removal_mode: str
    lay: str | None
    machining_allowance_mm: float | None
    process_note: str
    callout_text: str
    svg_group: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_surface_finish(spec: SurfaceFinishSpec) -> SurfaceFinishResult:
    """Validate and convert an ISO 1302 / ASME B46.1 surface-texture callout."""
    if spec.ra_um is None and spec.iso_grade is None:
        raise ValueError('SurfaceFinishSpec requires either ra_um or iso_grade.')
    if spec.iso_grade is not None:
        grade_key = str(spec.iso_grade).strip().upper()
        if grade_key not in ISO_ROUGHNESS_GRADES:
            known = ', '.join(ISO_ROUGHNESS_GRADES)
            raise ValueError(f'Unknown ISO roughness grade {spec.iso_grade!r}. Known: {known}.')
        ra_from_grade = ISO_ROUGHNESS_GRADES[grade_key]
    else:
        grade_key = None
        ra_from_grade = None

    if spec.ra_um is not None:
        ra = _require_positive_float(spec.ra_um, 'ra_um')
        grade = grade_key if grade_key is not None else _nearest_iso_grade(ra)
    else:
        assert ra_from_grade is not None and grade_key is not None
        ra = ra_from_grade
        grade = grade_key

    rz = 4.0 * ra if spec.rz_um is None else _require_positive_float(spec.rz_um, 'rz_um')
    ra_uin = ra / 0.0254

    mode = str(spec.removal_mode).strip().lower()
    if mode not in _VALID_REMOVAL_MODES:
        raise ValueError(f'removal_mode must be one of {_VALID_REMOVAL_MODES}, got {spec.removal_mode!r}.')

    lay_val: str | None = None
    if spec.lay is not None:
        lay_s = str(spec.lay).strip()
        if lay_s not in _VALID_LAY_SYMBOLS:
            raise ValueError(f'lay must be one of {_VALID_LAY_SYMBOLS}, got {spec.lay!r}.')
        lay_val = lay_s

    allow_mm: float | None = None
    if spec.machining_allowance is not None:
        allow_mm = _require_length_mm(spec.machining_allowance, 'machining_allowance', allow_zero=True)

    note = str(spec.process_note).strip()
    tokens = [f'Ra {ra:g} ({grade})', f'Rz {rz:g}']
    if lay_val is not None:
        tokens.append(f'Lay {lay_val}')
    if allow_mm is not None:
        tokens.append(f'Allow {allow_mm:g} mm')
    if note:
        tokens.append(note)
    callout = ' | '.join(tokens)

    # Minimal ISO 1302 checkmark symbol SVG group
    extra_mark = ''
    if mode == 'required':
        extra_mark = '  <line x1="0" y1="10" x2="12" y2="10" stroke="#222222" stroke-width="1.2"/>'
    elif mode == 'prohibited':
        extra_mark = '  <circle cx="6" cy="14" r="3.5" fill="none" stroke="#222222" stroke-width="1.2"/>'
    svg = '\n'.join([
        '<g id="iso1302-surface-finish" font-family="monospace" font-size="10">',
        '  <polyline points="0,10 6,22 18,0 56,0" fill="none" stroke="#222222" stroke-width="1.2"/>',
        *([] if not extra_mark else [extra_mark]),
        f'  <text x="20" y="12">{_xml_escape(callout)}</text>',
        '</g>',
    ])

    return SurfaceFinishResult(
        ra_um=ra, ra_microinch=ra_uin, rz_um=rz, iso_grade=grade,
        removal_mode=mode, lay=lay_val, machining_allowance_mm=allow_mm,
        process_note=note, callout_text=callout, svg_group=svg,
    )


@dataclass(frozen=True)
class BendTableRow:
    """One bend entry in a sheet-metal bend-sequence table."""

    bend_id: str
    direction: str
    angle_deg: float
    inside_radius: Any
    bend_deduction: Any
    k_factor: float = 0.44


@dataclass(frozen=True)
class BendTableReport:
    """Compiled sheet-metal bend-sequence table with SVG and Markdown outputs."""

    title: str
    total_bends: int
    up_bends: int
    down_bends: int
    total_bend_deduction_mm: float
    rows: tuple[dict[str, Any], ...]
    svg_group: str
    markdown: str

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out['rows'] = list(self.rows)
        return out


def compile_bend_table(
    bends: Sequence[BendTableRow],
    *,
    title: str = 'SHEET-METAL BEND SEQUENCE',
) -> BendTableReport:
    """Validate bend sequence and render SVG table + Markdown."""
    if not bends:
        raise ValueError('bends must contain at least one BendTableRow.')
    norm_rows: list[dict[str, Any]] = []
    svg_rows: list[list[str]] = []
    up_cnt = 0
    down_cnt = 0
    total_bd = 0.0

    for row in bends:
        bid = str(row.bend_id).strip()
        if not bid:
            raise ValueError('BendTableRow.bend_id must be non-empty.')
        direction = str(row.direction).strip().upper()
        if direction not in _VALID_BEND_DIRECTIONS:
            raise ValueError(f'direction must be UP or DOWN, got {row.direction!r}.')
        ang = _require_positive_float(row.angle_deg, 'angle_deg')
        if ang > 180.0:
            raise ValueError(f'angle_deg must be <= 180, got {ang}.')
        r_mm = _require_length_mm(row.inside_radius, 'inside_radius')
        bd_mm = _require_length_mm(row.bend_deduction, 'bend_deduction', allow_zero=True)
        kf = _require_positive_float(row.k_factor, 'k_factor')
        if kf >= 1.0:
            raise ValueError(f'k_factor must be in (0, 1), got {kf}.')
        if direction == 'UP':
            up_cnt += 1
        else:
            down_cnt += 1
        total_bd += bd_mm
        norm_rows.append({
            'bend_id': bid, 'direction': direction, 'angle_deg': ang,
            'inside_radius_mm': r_mm, 'bend_deduction_mm': bd_mm, 'k_factor': kf,
        })
        svg_rows.append([bid, direction, f'{ang:.1f}°', f'{r_mm:.2f}', f'{bd_mm:.2f}', f'{kf:.2f}'])

    headers = ('BEND', 'DIR', 'ANGLE', 'R (mm)', 'BD (mm)', 'K')
    widths = (60.0, 55.0, 70.0, 70.0, 75.0, 50.0)
    svg = _render_svg_table('bend-sequence-table', title, headers, svg_rows, widths)

    md_lines = [
        f'## {title}',
        '',
        '| Bend | Dir | Angle (deg) | Inside R (mm) | BD (mm) | K-Factor |',
        '|---|---|---:|---:|---:|---:|',
    ]
    for r in norm_rows:
        md_lines.append(
            f"| {r['bend_id']} | {r['direction']} | {r['angle_deg']:.1f} | "
            f"{r['inside_radius_mm']:.2f} | {r['bend_deduction_mm']:.2f} | {r['k_factor']:.2f} |"
        )

    return BendTableReport(
        title=title, total_bends=len(norm_rows), up_bends=up_cnt,
        down_bends=down_cnt, total_bend_deduction_mm=total_bd,
        rows=tuple(norm_rows), svg_group=svg, markdown='\n'.join(md_lines) + '\n',
    )


@dataclass(frozen=True)
class WeldMapRow:
    """One weld bead entry in a drawing weld-map summary table."""

    weld_id: str
    weld_type: str
    leg_size: Any
    length: Any
    process: str = 'GMAW'
    quantity: int = 1


@dataclass(frozen=True)
class WeldMapReport:
    """Compiled weld-map summary table with total weld length, volume, SVG, and Markdown."""

    title: str
    total_welds: int
    total_weld_length_mm: float
    total_deposited_volume_mm3: float
    total_deposited_volume_cm3: float
    rows: tuple[dict[str, Any], ...]
    svg_group: str
    markdown: str

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out['rows'] = list(self.rows)
        return out


def compile_weld_map(
    welds: Sequence[WeldMapRow],
    *,
    title: str = 'WELD MAP SUMMARY',
) -> WeldMapReport:
    """Validate weld map entries, compute deposited volume, and render SVG + Markdown."""
    if not welds:
        raise ValueError('welds must contain at least one WeldMapRow.')
    norm_rows: list[dict[str, Any]] = []
    svg_rows: list[list[str]] = []
    tot_count = 0
    tot_len_mm = 0.0
    tot_vol_mm3 = 0.0

    for row in welds:
        wid = str(row.weld_id).strip()
        if not wid:
            raise ValueError('WeldMapRow.weld_id must be non-empty.')
        wtype = str(row.weld_type).strip().lower()
        if wtype not in _VALID_WELD_TYPES:
            raise ValueError(f'weld_type must be one of {_VALID_WELD_TYPES}, got {row.weld_type!r}.')
        proc = str(row.process).strip().upper()
        if proc not in _VALID_WELD_PROCESSES:
            raise ValueError(f'process must be one of {_VALID_WELD_PROCESSES}, got {row.process!r}.')
        if isinstance(row.quantity, bool) or not isinstance(row.quantity, int) or row.quantity < 1:
            raise ValueError(f'quantity must be an integer >= 1, got {row.quantity!r}.')
        leg_mm = _require_length_mm(row.leg_size, 'leg_size')
        len_mm = _require_length_mm(row.length, 'length')

        if wtype == 'fillet':
            area_mm2 = 0.5 * leg_mm * leg_mm
        elif wtype == 'plug':
            area_mm2 = 0.25 * math.pi * leg_mm * leg_mm
        else:
            area_mm2 = 0.65 * leg_mm * leg_mm

        row_len = len_mm * row.quantity
        row_vol = area_mm2 * row_len
        tot_count += row.quantity
        tot_len_mm += row_len
        tot_vol_mm3 += row_vol

        norm_rows.append({
            'weld_id': wid, 'weld_type': wtype, 'leg_size_mm': leg_mm,
            'length_mm': len_mm, 'quantity': row.quantity, 'process': proc,
            'total_length_mm': row_len, 'deposited_volume_mm3': row_vol,
        })
        svg_rows.append([wid, wtype, f'{leg_mm:.1f}', f'{len_mm:.1f}', str(row.quantity), proc])

    headers = ('WELD', 'TYPE', 'LEG(mm)', 'LEN(mm)', 'QTY', 'PROC')
    widths = (60.0, 95.0, 65.0, 65.0, 45.0, 60.0)
    svg = _render_svg_table('weld-map-table', title, headers, svg_rows, widths)

    md_lines = [
        f'## {title}',
        '',
        '| Weld | Type | Leg (mm) | Length (mm) | Qty | Process | Vol (mm^3) |',
        '|---|---|---:|---:|---:|---|---:|',
    ]
    for r in norm_rows:
        md_lines.append(
            f"| {r['weld_id']} | {r['weld_type']} | {r['leg_size_mm']:.1f} | "
            f"{r['length_mm']:.1f} | {r['quantity']} | {r['process']} | "
            f"{r['deposited_volume_mm3']:.1f} |"
        )

    return WeldMapReport(
        title=title, total_welds=tot_count, total_weld_length_mm=tot_len_mm,
        total_deposited_volume_mm3=tot_vol_mm3, total_deposited_volume_cm3=tot_vol_mm3 / 1000.0,
        rows=tuple(norm_rows), svg_group=svg, markdown='\n'.join(md_lines) + '\n',
    )
