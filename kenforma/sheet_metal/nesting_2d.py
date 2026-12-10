"""Pure-Python 2D sheet-metal flat-pattern nesting & material utilization optimizer.

Implements Best-Fit Decreasing Height (BFDH) strip/shelf packing with optional
90-degree rotation, exact kerf + sheet-margin clearance, multi-sheet overflow,
overlap verification, and XML-valid SVG cut-sheet export.
Zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence
from xml.sax.saxutils import escape as _xml_escape

from kenforma.units import mm


def _req_length_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, (bool, int, float)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 100.0 * mm or 4.0 * inch), '
            f'got {type(val).__name__}.'
        )
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0, got {val!r}.')
    else:
        if mag <= 0.0:
            raise ValueError(f'{name} must be > 0, got {val!r}.')
    return mag


class NestPart:
    """Flat-pattern rectangular bounding box to nest on sheet stock."""

    __slots__ = ('part_id', 'width_mm', 'height_mm', 'quantity', 'allow_rotate_90')

    def __init__(
        self,
        part_id: str,
        width: Any,
        height: Any,
        quantity: int = 1,
        allow_rotate_90: bool = True,
    ) -> None:
        if not isinstance(part_id, str) or not part_id.strip():
            raise ValueError('NestPart.part_id must be a non-empty string.')
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            raise ValueError(f'NestPart.quantity must be an int >= 1, got {quantity!r}.')
        self.part_id: str = part_id.strip()
        self.width_mm: float = _req_length_mm(width, f'{self.part_id}.width')
        self.height_mm: float = _req_length_mm(height, f'{self.part_id}.height')
        self.quantity: int = quantity
        self.allow_rotate_90: bool = bool(allow_rotate_90)

    def to_dict(self) -> dict[str, Any]:
        return {
            'part_id': self.part_id,
            'width_mm': round(self.width_mm, 4),
            'height_mm': round(self.height_mm, 4),
            'quantity': self.quantity,
            'allow_rotate_90': self.allow_rotate_90,
        }


class SheetStock:
    """Sheet stock dimensions, laser/plasma kerf, and edge margin."""

    __slots__ = ('width_mm', 'height_mm', 'kerf_mm', 'margin_mm')

    def __init__(
        self,
        width: Any,
        height: Any,
        kerf: Any = 0.2 * mm,
        margin: Any = 5.0 * mm,
    ) -> None:
        w = _req_length_mm(width, 'stock.width')
        h = _req_length_mm(height, 'stock.height')
        k = _req_length_mm(kerf, 'stock.kerf', allow_zero=True)
        m = _req_length_mm(margin, 'stock.margin', allow_zero=True)
        if w - 2.0 * m <= 0.0 or h - 2.0 * m <= 0.0:
            raise ValueError(
                f'SheetStock usable interior must be > 0 after margins '
                f'(width={w}, height={h}, margin={m}).'
            )
        self.width_mm: float = w
        self.height_mm: float = h
        self.kerf_mm: float = k
        self.margin_mm: float = m

    @property
    def usable_width_mm(self) -> float:
        return self.width_mm - 2.0 * self.margin_mm

    @property
    def usable_height_mm(self) -> float:
        return self.height_mm - 2.0 * self.margin_mm

    @property
    def total_area_mm2(self) -> float:
        return self.width_mm * self.height_mm

    def to_dict(self) -> dict[str, Any]:
        return {
            'width_mm': round(self.width_mm, 4),
            'height_mm': round(self.height_mm, 4),
            'kerf_mm': round(self.kerf_mm, 4),
            'margin_mm': round(self.margin_mm, 4),
        }


@dataclass(frozen=True)
class PlacedNestPart:
    """Single placed flat-pattern instance on a sheet."""

    part_id: str
    x_mm: float
    y_mm: float
    width_mm: float
    height_mm: float
    rotated_90: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'part_id': self.part_id,
            'x_mm': round(self.x_mm, 4),
            'y_mm': round(self.y_mm, 4),
            'width_mm': round(self.width_mm, 4),
            'height_mm': round(self.height_mm, 4),
            'rotated_90': self.rotated_90,
        }


@dataclass(frozen=True)
class NestedSheet:
    """All placements and utilization metrics for a single cut sheet."""

    sheet_index: int
    placements: tuple[PlacedNestPart, ...]
    used_area_mm2: float
    utilization_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'sheet_index': self.sheet_index,
            'used_area_mm2': round(self.used_area_mm2, 4),
            'utilization_pct': round(self.utilization_pct, 4),
            'placements': [p.to_dict() for p in self.placements],
        }


@dataclass(frozen=True)
class NestingResult:
    """Complete multi-sheet nesting solution with SVG cut-sheet export."""

    stock: SheetStock
    sheets: tuple[NestedSheet, ...]
    total_sheets: int
    total_parts_placed: int
    overall_utilization_pct: float
    scrap_pct: float
    unplaced_part_ids: tuple[str, ...]

    def to_svg(self, sheet_index: int = 0) -> str:
        if not self.sheets:
            raise ValueError('No nested sheets available to render.')
        if sheet_index < 0 or sheet_index >= len(self.sheets):
            raise IndexError(
                f'sheet_index {sheet_index} out of range for {len(self.sheets)} sheet(s).'
            )
        sheet = self.sheets[sheet_index]
        w = self.stock.width_mm
        h = self.stock.height_mm
        m = self.stock.margin_mm
        title = (
            f'Sheet {sheet.sheet_index + 1}/{self.total_sheets} '
            f'({w:.1f}x{h:.1f} mm, util {sheet.utilization_pct:.1f}%)'
        )
        lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{w:.2f}mm" height="{h:.2f}mm" viewBox="0 0 {w:.2f} {h:.2f}">',
            f'  <title>{_xml_escape(title)}</title>',
            f'  <rect x="0" y="0" width="{w:.2f}" height="{h:.2f}" '
            f'fill="#f8fafc" stroke="#0f172a" stroke-width="0.8"/>',
            f'  <rect x="{m:.2f}" y="{m:.2f}" '
            f'width="{self.stock.usable_width_mm:.2f}" '
            f'height="{self.stock.usable_height_mm:.2f}" '
            f'fill="none" stroke="#94a3b8" stroke-dasharray="3,2" stroke-width="0.4"/>',
        ]
        for p in sheet.placements:
            label = f'{p.part_id} (R)' if p.rotated_90 else p.part_id
            cx = p.x_mm + 0.5 * p.width_mm
            cy = p.y_mm + 0.5 * p.height_mm
            font_sz = max(2.0, min(8.0, 0.28 * min(p.width_mm, p.height_mm)))
            lines.append(
                f'  <rect x="{p.x_mm:.3f}" y="{p.y_mm:.3f}" '
                f'width="{p.width_mm:.3f}" height="{p.height_mm:.3f}" '
                f'fill="#dbeafe" stroke="#1d4ed8" stroke-width="0.5"/>'
            )
            lines.append(
                f'  <text x="{cx:.3f}" y="{cy:.3f}" font-family="sans-serif" '
                f'font-size="{font_sz:.2f}" text-anchor="middle" '
                f'dominant-baseline="middle" fill="#0f172a">{_xml_escape(label)}</text>'
            )
        lines.append('</svg>')
        return '\n'.join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            'stock': self.stock.to_dict(),
            'total_sheets': self.total_sheets,
            'total_parts_placed': self.total_parts_placed,
            'overall_utilization_pct': round(self.overall_utilization_pct, 4),
            'scrap_pct': round(self.scrap_pct, 4),
            'unplaced_part_ids': list(self.unplaced_part_ids),
            'sheets': [s.to_dict() for s in self.sheets],
        }


class _Shelf:
    __slots__ = ('y_mm', 'height_mm', 'x_cursor_mm', 'count')

    def __init__(self, y_mm: float, height_mm: float, x_start_mm: float) -> None:
        self.y_mm = y_mm
        self.height_mm = height_mm
        self.x_cursor_mm = x_start_mm
        self.count = 0


class _OpenSheet:
    __slots__ = ('shelves', 'placements', 'y_cursor_mm')

    def __init__(self, margin_mm: float) -> None:
        self.shelves: list[_Shelf] = []
        self.placements: list[PlacedNestPart] = []
        self.y_cursor_mm = margin_mm


def _orientations_for_item(
    w: float, h: float, allow_rot: bool, usable_w: float, usable_h: float,
) -> list[tuple[float, float, bool]]:
    out: list[tuple[float, float, bool]] = []
    if w <= usable_w + 1e-9 and h <= usable_h + 1e-9:
        out.append((w, h, False))
    if allow_rot and abs(w - h) > 1e-9 and h <= usable_w + 1e-9 and w <= usable_h + 1e-9:
        out.append((h, w, True))
    return out


def verify_no_overlaps(sheet: NestedSheet, stock: SheetStock) -> bool:
    """Return True iff all placements stay within margins and satisfy kerf separation."""
    eps = 1e-6
    m = stock.margin_mm
    k = stock.kerf_mm
    x_hi = stock.width_mm - m
    y_hi = stock.height_mm - m

    placements = sheet.placements
    for p in placements:
        if p.x_mm < m - eps or p.y_mm < m - eps:
            return False
        if p.x_mm + p.width_mm > x_hi + eps or p.y_mm + p.height_mm > y_hi + eps:
            return False

    for i in range(len(placements)):
        a = placements[i]
        for j in range(i + 1, len(placements)):
            b = placements[j]
            sep_x = (a.x_mm + a.width_mm + k <= b.x_mm + eps) or (
                b.x_mm + b.width_mm + k <= a.x_mm + eps
            )
            sep_y = (a.y_mm + a.height_mm + k <= b.y_mm + eps) or (
                b.y_mm + b.height_mm + k <= a.y_mm + eps
            )
            if not (sep_x or sep_y):
                return False
    return True


def nest_flat_patterns(
    parts: Sequence[NestPart],
    stock: SheetStock,
) -> NestingResult:
    """Nest rectangular flat patterns onto sheet stock using BFDH shelf packing."""
    if not isinstance(stock, SheetStock):
        raise TypeError(f'stock must be a SheetStock, got {type(stock).__name__}.')
    if not parts:
        raise ValueError('parts must be non-empty.')

    m = stock.margin_mm
    k = stock.kerf_mm
    x_max = stock.width_mm - m
    y_max = stock.height_mm - m
    usable_w = stock.usable_width_mm
    usable_h = stock.usable_height_mm

    placeable: list[tuple[str, float, float, bool]] = []
    unplaced: list[str] = []

    for part in parts:
        if not isinstance(part, NestPart):
            raise TypeError(f'Expected NestPart, got {type(part).__name__}.')
        orients = _orientations_for_item(
            part.width_mm, part.height_mm, part.allow_rotate_90, usable_w, usable_h,
        )
        if not orients:
            unplaced.extend([part.part_id] * part.quantity)
        else:
            for _ in range(part.quantity):
                placeable.append((part.part_id, part.width_mm, part.height_mm, part.allow_rotate_90))

    # Decreasing height sort (using min-height orientation when rotation is allowed)
    placeable.sort(
        key=lambda item: (
            min(item[1], item[2]) if item[3] else item[2],
            max(item[1], item[2]),
            item[0],
        ),
        reverse=True,
    )

    open_sheets: list[_OpenSheet] = []

    for pid, orig_w, orig_h, allow_rot in placeable:
        orients = _orientations_for_item(orig_w, orig_h, allow_rot, usable_w, usable_h)

        # 1. Best-Fit on any existing shelf across open sheets
        best_fit: tuple[float, int, _Shelf, float, float, bool] | None = None
        for s_idx, sh_state in enumerate(open_sheets):
            for shelf in sh_state.shelves:
                x_pos = shelf.x_cursor_mm + (k if shelf.count > 0 else 0.0)
                for ow, oh, rot in orients:
                    if oh <= shelf.height_mm + 1e-9 and x_pos + ow <= x_max + 1e-9:
                        rem_w = x_max - (x_pos + ow)
                        cand = (rem_w, s_idx, shelf, ow, oh, rot)
                        if best_fit is None or cand[0] < best_fit[0] - 1e-9:
                            best_fit = cand

        if best_fit is not None:
            _, s_idx, shelf, ow, oh, rot = best_fit
            x_pos = shelf.x_cursor_mm + (k if shelf.count > 0 else 0.0)
            open_sheets[s_idx].placements.append(
                PlacedNestPart(pid, x_pos, shelf.y_mm, ow, oh, rot)
            )
            shelf.x_cursor_mm = x_pos + ow
            shelf.count += 1
            continue

        # 2. Open a new shelf on an existing sheet (preferring minimal shelf height)
        orients_by_h = sorted(orients, key=lambda o: (o[1], o[0]))
        placed_new_shelf = False
        for sh_state in open_sheets:
            y_pos = sh_state.y_cursor_mm + (k if sh_state.shelves else 0.0)
            for ow, oh, rot in orients_by_h:
                if y_pos + oh <= y_max + 1e-9 and m + ow <= x_max + 1e-9:
                    shelf = _Shelf(y_pos, oh, m + ow)
                    shelf.count = 1
                    sh_state.shelves.append(shelf)
                    sh_state.y_cursor_mm = y_pos + oh
                    sh_state.placements.append(PlacedNestPart(pid, m, y_pos, ow, oh, rot))
                    placed_new_shelf = True
                    break
            if placed_new_shelf:
                break

        if placed_new_shelf:
            continue

        # 3. Overflow onto a brand-new sheet
        ow, oh, rot = orients_by_h[0]
        new_sh = _OpenSheet(m)
        shelf = _Shelf(m, oh, m + ow)
        shelf.count = 1
        new_sh.shelves.append(shelf)
        new_sh.y_cursor_mm = m + oh
        new_sh.placements.append(PlacedNestPart(pid, m, m, ow, oh, rot))
        open_sheets.append(new_sh)

    sheet_area = stock.total_area_mm2
    nested_sheets: list[NestedSheet] = []
    total_used = 0.0
    total_placed = 0
    for idx, sh_state in enumerate(open_sheets):
        used = sum(p.width_mm * p.height_mm for p in sh_state.placements)
        util = 100.0 * used / sheet_area
        total_used += used
        total_placed += len(sh_state.placements)
        nested_sheets.append(NestedSheet(
            sheet_index=idx,
            placements=tuple(sh_state.placements),
            used_area_mm2=used,
            utilization_pct=util,
        ))

    n_sheets = len(nested_sheets)
    overall_util = (100.0 * total_used / (n_sheets * sheet_area)) if n_sheets > 0 else 0.0
    scrap = max(0.0, 100.0 - overall_util) if n_sheets > 0 else 100.0

    return NestingResult(
        stock=stock,
        sheets=tuple(nested_sheets),
        total_sheets=n_sheets,
        total_parts_placed=total_placed,
        overall_utilization_pct=overall_util,
        scrap_pct=scrap,
        unplaced_part_ids=tuple(unplaced),
    )


__all__ = [
    'NestPart',
    'SheetStock',
    'PlacedNestPart',
    'NestedSheet',
    'NestingResult',
    'verify_no_overlaps',
    'nest_flat_patterns',
]
