"""Drawing automation: BOM balloon auto-layout, title-block rev-sync & ASME Y14.5 FCF validator.

Pure-Python module with zero OCC, PyQt6, or OpenGL imports:
1. Collision-free perimeter BOM balloon auto-layout with leader crossing
   minimization and XML-valid SVG ``<g>`` overlay renderer.
2. Title-block vs. revision-table synchronization validator (stale rev,
   missing approver/date, duplicate rev, mismatched ECO ID).
3. ASME Y14.5 Feature Control Frame (FCF) parser & validator covering all 14
   geometric characteristics, MMC/LMC/RFS modifiers, and datum rules.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Sequence
from xml.sax.saxutils import escape

FORM_CHARS = frozenset({'straightness', 'flatness', 'circularity', 'cylindricity'})
PROFILE_CHARS = frozenset({'profile_line', 'profile_surface'})
ORIENTATION_CHARS = frozenset({'angularity', 'perpendicularity', 'parallelism'})
LOCATION_CHARS = frozenset({'position', 'concentricity', 'symmetry'})
RUNOUT_CHARS = frozenset({'circular_runout', 'total_runout'})
ALL_GDT_CHARACTERISTICS = FORM_CHARS | PROFILE_CHARS | ORIENTATION_CHARS | LOCATION_CHARS | RUNOUT_CHARS
DATUM_REQUIRED_CHARS = ORIENTATION_CHARS | LOCATION_CHARS | RUNOUT_CHARS
NO_MODIFIER_CHARS = frozenset({'circular_runout', 'total_runout', 'concentricity', 'symmetry'})
FORBIDDEN_DATUM_LETTERS = frozenset({'I', 'O', 'Q'})

_MODIFIER_MAP = {'': 'RFS', 'RFS': 'RFS', 'M': 'MMC', 'MMC': 'MMC', 'L': 'LMC', 'LMC': 'LMC'}
_ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_DATUM_TOKEN_RE = re.compile(r'^([A-Z]{1,2})(?:\s+(M|L|MMC|LMC|RFS))?$')


@dataclass(frozen=True)
class BalloonAnchor:
    item_number: int
    anchor_x_mm: float
    anchor_y_mm: float
    label: str = ''


@dataclass(frozen=True)
class PlacedBalloon:
    item_number: int
    label: str
    anchor_xy_mm: tuple[float, float]
    center_xy_mm: tuple[float, float]
    radius_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'item_number': self.item_number,
            'label': self.label,
            'anchor_xy_mm': [round(self.anchor_xy_mm[0], 4), round(self.anchor_xy_mm[1], 4)],
            'center_xy_mm': [round(self.center_xy_mm[0], 4), round(self.center_xy_mm[1], 4)],
            'radius_mm': round(self.radius_mm, 4),
        }


@dataclass(frozen=True)
class BalloonLayoutResult:
    balloons: tuple[PlacedBalloon, ...]
    crossing_count: int
    min_clearance_mm: float
    svg_group: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'balloons': [b.to_dict() for b in self.balloons],
            'crossing_count': self.crossing_count,
            'min_clearance_mm': round(self.min_clearance_mm, 4),
            'has_svg': bool(self.svg_group),
        }


def _ccw(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _segments_cross(
    p1: tuple[float, float], p2: tuple[float, float], q1: tuple[float, float], q2: tuple[float, float]
) -> bool:
    d1 = _ccw(q1[0], q1[1], q2[0], q2[1], p1[0], p1[1])
    d2 = _ccw(q1[0], q1[1], q2[0], q2[1], p2[0], p2[1])
    d3 = _ccw(p1[0], p1[1], p2[0], p2[1], q1[0], q1[1])
    d4 = _ccw(p1[0], p1[1], p2[0], p2[1], q2[0], q2[1])
    return ((d1 > 1e-9 and d2 < -1e-9) or (d1 < -1e-9 and d2 > 1e-9)) and (
        (d3 > 1e-9 and d4 < -1e-9) or (d3 < -1e-9 and d4 > 1e-9)
    )


def _count_crossings(anchors: list[tuple[float, float]], centers: list[tuple[float, float]]) -> int:
    n = len(anchors)
    return sum(
        1
        for i in range(n)
        for j in range(i + 1, n)
        if _segments_cross(anchors[i], centers[i], anchors[j], centers[j])
    )


def _perimeter_xy(s: float, xmin: float, ymin: float, w: float, h: float) -> tuple[float, float]:
    u = s % (2.0 * (w + h))
    if u < w:
        return (xmin + u, ymin)
    u -= w
    if u < h:
        return (xmin + w, ymin + u)
    u -= h
    if u < w:
        return (xmin + w - u, ymin + h)
    return (xmin, ymin + h - (u - w))


def _project_to_perimeter_s(
    ax: float, ay: float, cx: float, cy: float, xmin: float, ymin: float, w: float, h: float
) -> float:
    dx, dy = ax - cx, ay - cy
    if abs(dx) <= 1e-12 and abs(dy) <= 1e-12:
        dx, dy = 1.0, 0.0
    t_vals = []
    if abs(dx) > 1e-12:
        tx = ((xmin + w) - cx) / dx if dx > 0 else (xmin - cx) / dx
        if tx > 0:
            t_vals.append(tx)
    if abs(dy) > 1e-12:
        ty = ((ymin + h) - cy) / dy if dy > 0 else (ymin - cy) / dy
        if ty > 0:
            t_vals.append(ty)
    t = min(t_vals) if t_vals else 1.0
    px, py = cx + t * dx, cy + t * dy
    if abs(py - ymin) <= 1e-6:
        return max(0.0, min(w, px - xmin))
    if abs(px - (xmin + w)) <= 1e-6:
        return w + max(0.0, min(h, py - ymin))
    if abs(py - (ymin + h)) <= 1e-6:
        return w + h + max(0.0, min(w, (xmin + w) - px))
    return 2.0 * w + h + max(0.0, min(h, (ymin + h) - py))


def _anchor_s_key(item: tuple[float, BalloonAnchor]) -> float:
    return item[0]


def layout_bom_balloons(
    anchors: Sequence[BalloonAnchor],
    view_bbox_mm: tuple[float, float, float, float],
    balloon_radius_mm: float = 5.0,
    standoff_mm: float = 14.0,
    min_gap_mm: float = 3.0,
) -> BalloonLayoutResult:
    """Compute collision-free perimeter BOM balloon placement and SVG overlay."""
    if not anchors:
        raise ValueError('anchors must be a non-empty sequence.')
    xmin, ymin, xmax, ymax = (float(v) for v in view_bbox_mm)
    if xmax <= xmin or ymax <= ymin:
        raise ValueError('view_bbox_mm must satisfy xmax > xmin and ymax > ymin.')
    r, standoff, gap = float(balloon_radius_mm), float(standoff_mm), float(min_gap_mm)
    if r <= 0.0 or standoff <= 0.0 or gap < 0.0:
        raise ValueError('balloon_radius_mm and standoff_mm must be > 0, min_gap_mm >= 0.')

    cx, cy = 0.5 * (xmin + xmax), 0.5 * (ymin + ymax)
    ex_xmin, ex_ymin = xmin - standoff, ymin - standoff
    ex_w, ex_h = (xmax - xmin) + 2.0 * standoff, (ymax - ymin) + 2.0 * standoff
    perim = 2.0 * (ex_w + ex_h)
    # sqrt(2) factor guarantees Euclidean clearance >= gap even across 90-degree corners
    min_step = math.sqrt(2.0) * (2.0 * r + gap)
    if len(anchors) * min_step > perim:
        scale = (len(anchors) * min_step) / perim + 0.05
        extra = 0.5 * (scale - 1.0) * max(ex_w, ex_h)
        ex_xmin -= extra
        ex_ymin -= extra
        ex_w += 2.0 * extra
        ex_h += 2.0 * extra
        perim = 2.0 * (ex_w + ex_h)

    projected = sorted(
        [(_project_to_perimeter_s(a.anchor_x_mm, a.anchor_y_mm, cx, cy, ex_xmin, ex_ymin, ex_w, ex_h), a) for a in anchors],
        key=_anchor_s_key,
    )
    s_vals = [p[0] for p in projected]
    ordered = [p[1] for p in projected]
    n = len(s_vals)
    for _ in range(32):
        moved = False
        for i in range(n):
            j = (i + 1) % n
            diff = (s_vals[j] - s_vals[i]) % perim
            if diff < min_step - 1e-6:
                push = 0.5 * (min_step - diff)
                s_vals[i] = (s_vals[i] - push) % perim
                s_vals[j] = (s_vals[j] + push) % perim
                moved = True
        if not moved:
            break

    anchor_pts = [(a.anchor_x_mm, a.anchor_y_mm) for a in ordered]
    centers = [_perimeter_xy(s, ex_xmin, ex_ymin, ex_w, ex_h) for s in s_vals]
    for _ in range(n * 2):
        improved = False
        for i in range(n):
            for j in range(i + 1, n):
                if _segments_cross(anchor_pts[i], centers[i], anchor_pts[j], centers[j]):
                    centers[i], centers[j] = centers[j], centers[i]
                    improved = True
        if not improved:
            break

    crossings = _count_crossings(anchor_pts, centers)
    min_clr = standoff if n == 1 else min(
        math.hypot(centers[i][0] - centers[j][0], centers[i][1] - centers[j][1]) - 2.0 * r
        for i in range(n)
        for j in range(i + 1, n)
    )
    placed = tuple(
        PlacedBalloon(a.item_number, a.label or str(a.item_number), (a.anchor_x_mm, a.anchor_y_mm), centers[idx], r)
        for idx, a in enumerate(ordered)
    )
    svg = ['<g id="bom-balloons" stroke="#111" stroke-width="0.35" fill="none">']
    for b in placed:
        ax, ay = b.anchor_xy_mm
        bx, by = b.center_xy_mm
        vlen = math.hypot(ax - bx, ay - by)
        lx, ly = (bx + ((ax - bx) / vlen) * b.radius_mm, by + ((ay - by) / vlen) * b.radius_mm) if vlen > 1e-6 else (bx, by)
        svg.append(f'  <line x1="{ax:.3f}" y1="{ay:.3f}" x2="{lx:.3f}" y2="{ly:.3f}" />')
        svg.append(f'  <circle cx="{ax:.3f}" cy="{ay:.3f}" r="0.8" fill="#111" />')
        svg.append(f'  <circle cx="{bx:.3f}" cy="{by:.3f}" r="{b.radius_mm:.3f}" fill="#fff" />')
        svg.append(
            f'  <text x="{bx:.3f}" y="{by + 1.2:.3f}" text-anchor="middle" '
            f'font-size="3.5" fill="#111" stroke="none">{escape(b.label)}</text>'
        )
    svg.append('</g>')
    return BalloonLayoutResult(placed, crossings, min_clr, '\n'.join(svg))


@dataclass(frozen=True)
class RevisionRow:
    revision: str
    date_iso: str
    eco_id: str
    approver: str
    description: str = ''


@dataclass(frozen=True)
class TitleBlockMeta:
    part_number: str
    revision: str
    eco_id: str = ''
    approver: str = ''
    date_iso: str = ''


@dataclass(frozen=True)
class TitleBlockSyncReport:
    valid: bool
    latest_table_revision: str | None
    issues: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {'valid': self.valid, 'latest_table_revision': self.latest_table_revision, 'issues': list(self.issues)}


def validate_title_block_rev_sync(
    title_block: TitleBlockMeta,
    rev_rows: Sequence[RevisionRow],
) -> TitleBlockSyncReport:
    """Validate that a drawing title block is synchronized with its revision table."""
    issues: list[str] = []
    if not str(title_block.part_number).strip():
        issues.append('Title block part_number is blank.')
    if not str(title_block.revision).strip():
        issues.append('Title block revision is blank.')
    if not rev_rows:
        issues.append('Revision table is empty.')
        return TitleBlockSyncReport(False, None, tuple(issues))

    seen: set[str] = set()
    for idx, row in enumerate(rev_rows, 1):
        rev = str(row.revision).strip().upper()
        if not rev:
            issues.append(f'Revision row {idx} has blank revision.')
        elif rev in seen:
            issues.append(f'Duplicate revision {rev!r} in revision table.')
        else:
            seen.add(rev)
        if not str(row.approver).strip():
            issues.append(f'Revision row {rev or idx} is missing approver.')
        if not _ISO_DATE_RE.match(str(row.date_iso).strip()):
            issues.append(f'Revision row {rev or idx} has invalid ISO date {row.date_iso!r}.')
        if not str(row.eco_id).strip():
            issues.append(f'Revision row {rev or idx} is missing ECO ID.')

    latest = rev_rows[-1]
    latest_rev = str(latest.revision).strip().upper()
    tb_rev = str(title_block.revision).strip().upper()
    if tb_rev != latest_rev:
        issues.append(f'Stale title-block revision {tb_rev!r} (latest revision table entry is {latest_rev!r}).')
    if title_block.eco_id and str(title_block.eco_id).strip() != str(latest.eco_id).strip():
        issues.append(f'Mismatched ECO ID: title block {title_block.eco_id!r} vs revision table {latest.eco_id!r}.')
    if title_block.approver and str(title_block.approver).strip() != str(latest.approver).strip():
        issues.append(f'Mismatched approver: title block {title_block.approver!r} vs revision table {latest.approver!r}.')
    if title_block.date_iso and str(title_block.date_iso).strip() != str(latest.date_iso).strip():
        issues.append(f'Mismatched date: title block {title_block.date_iso!r} vs revision table {latest.date_iso!r}.')
    return TitleBlockSyncReport(len(issues) == 0, latest_rev, tuple(issues))


@dataclass(frozen=True)
class ParsedFCF:
    characteristic: str
    category: str
    tolerance_mm: float
    diameter_zone: bool
    material_modifier: str
    datums: tuple[tuple[str, str], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'characteristic': self.characteristic,
            'category': self.category,
            'tolerance_mm': round(self.tolerance_mm, 6),
            'diameter_zone': self.diameter_zone,
            'material_modifier': self.material_modifier,
            'datums': [[d, m] for d, m in self.datums],
        }


@dataclass(frozen=True)
class FCFValidationResult:
    valid: bool
    parsed: ParsedFCF | None
    errors: tuple[str, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'valid': self.valid,
            'parsed': None if self.parsed is None else self.parsed.to_dict(),
            'errors': list(self.errors),
            'warnings': list(self.warnings),
        }


def _char_category(ch: str) -> str:
    for cat, group in (('form', FORM_CHARS), ('profile', PROFILE_CHARS), ('orientation', ORIENTATION_CHARS), ('location', LOCATION_CHARS)):
        if ch in group:
            return cat
    return 'runout'


def parse_and_validate_fcf(fcf_spec: str | dict[str, Any]) -> FCFValidationResult:
    """Parse and validate an ASME Y14.5 Feature Control Frame string or dict."""
    errors: list[str] = []
    warnings: list[str] = []
    if isinstance(fcf_spec, str):
        parts = [p.strip() for p in fcf_spec.split('|') if p.strip()]
        if len(parts) < 2:
            return FCFValidationResult(False, None, ('FCF string must have at least characteristic | tolerance.',), ())
        char_raw = parts[0].lower().replace(' ', '_')
        tol_toks = parts[1].split()
        diam = tol_toks[0].startswith(('⌀', 'Ø', 'DIA'))
        try:
            tol_mm = float(tol_toks[0].lstrip('⌀Ø').replace('DIA', ''))
        except ValueError:
            return FCFValidationResult(False, None, (f'Invalid tolerance value {parts[1]!r}.',), ())
        mod_raw = tol_toks[1].upper() if len(tol_toks) > 1 else ''
        raw_datums = parts[2:]
    elif isinstance(fcf_spec, dict):
        char_raw = str(fcf_spec.get('characteristic', '')).strip().lower().replace(' ', '_')
        try:
            tol_mm = float(fcf_spec['tolerance_mm'])
        except (KeyError, TypeError, ValueError):
            return FCFValidationResult(False, None, ('FCF dict requires numeric tolerance_mm.',), ())
        diam = bool(fcf_spec.get('diameter_zone', False))
        mod_raw = str(fcf_spec.get('material_modifier', '')).strip().upper()
        raw_datums = [str(d).strip() for d in fcf_spec.get('datums', ())]
    else:
        return FCFValidationResult(False, None, ('fcf_spec must be a string or dict.',), ())

    if char_raw not in ALL_GDT_CHARACTERISTICS:
        errors.append(f'Unknown GD&T characteristic {char_raw!r}.')
    if not math.isfinite(tol_mm) or tol_mm <= 0.0:
        errors.append(f'Tolerance must be finite and > 0, got {tol_mm!r}.')
    mod_norm = _MODIFIER_MAP.get(mod_raw, 'RFS')
    if mod_raw not in _MODIFIER_MAP:
        errors.append(f'Invalid material modifier {mod_raw!r}; expected MMC, LMC, or RFS.')

    parsed_datums: list[tuple[str, str]] = []
    seen_datums: set[str] = set()
    if len(raw_datums) > 3:
        errors.append(f'At most 3 datum references allowed (primary/secondary/tertiary), got {len(raw_datums)}.')
    for tok in raw_datums[:3]:
        m = _DATUM_TOKEN_RE.match(tok.upper())
        if not m:
            errors.append(f'Invalid datum reference {tok!r}.')
            continue
        letter, dmod = m.group(1), _MODIFIER_MAP.get(m.group(2) or '', 'RFS')
        if any(ch in FORBIDDEN_DATUM_LETTERS for ch in letter):
            errors.append(f'Datum letter {letter!r} uses ASME Y14.5 forbidden character (I, O, or Q).')
        if letter in seen_datums:
            errors.append(f'Duplicate datum reference {letter!r}.')
        seen_datums.add(letter)
        parsed_datums.append((letter, dmod))

    if char_raw in FORM_CHARS and parsed_datums:
        errors.append(f'Form tolerance {char_raw!r} cannot reference datums.')
    if char_raw in DATUM_REQUIRED_CHARS and not parsed_datums:
        errors.append(f'Characteristic {char_raw!r} requires at least a primary datum reference.')
    if char_raw in NO_MODIFIER_CHARS and mod_norm in ('MMC', 'LMC'):
        errors.append(f'Characteristic {char_raw!r} cannot use {mod_norm} material condition modifier.')
    if char_raw == 'flatness' and mod_norm in ('MMC', 'LMC'):
        warnings.append('MMC/LMC on flatness applies only to derived median plane (feature of size).')

    cat = _char_category(char_raw) if char_raw in ALL_GDT_CHARACTERISTICS else 'unknown'
    parsed = ParsedFCF(char_raw, cat, tol_mm, diam, mod_norm, tuple(parsed_datums))
    return FCFValidationResult(len(errors) == 0, parsed, tuple(errors), tuple(warnings))
