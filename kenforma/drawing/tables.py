"""Pure-Python production engineering drawing tables (zero OCC/Qt imports).

Provides :class:`BOMRow`/:class:`BOMTable`, :class:`RevisionEntry`/:class:`RevisionTable`,
and :class:`HoleTableEntry`/:class:`HoleTable` with strict Pint validation,
deterministic ``.to_dict()``, and XML-escaped ``.to_svg(x_mm, y_mm)``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, Iterable, Sequence
from xml.sax.saxutils import escape as _xml_escape

_TAG_RE = re.compile(r'^([A-Za-z]+)(\d+)$')


def _req_qty(val: Any, unit: str, kind: str, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a {kind} Quantity, got {type(val).__name__}.')
    try:
        mag = float(val.to(unit).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a {kind} Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}')
    return mag


def _req_mass_g(val: Any, name: str) -> float:
    mag = _req_qty(val, 'g', 'mass', name)
    if mag < 0.0:
        raise ValueError(f'{name} must be >= 0 g, got {mag}')
    return mag


def _coerce_coord_mm(val: Any, name: str) -> float:
    if hasattr(val, 'to'):
        return _req_qty(val, 'mm', 'length', name)
    mag = float(val)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}')
    return mag


def _tag_sort_key(tag: str) -> tuple[int, str, int, str]:
    m = _TAG_RE.match(tag.strip())
    return (0, m.group(1).upper(), int(m.group(2)), tag) if m else (1, tag.upper(), 0, tag)


def _render_svg_table(
    *,
    css_class: str,
    title: str,
    columns: Sequence[tuple[str, float, str]],
    rows: Sequence[Sequence[str]],
    x_mm: Any = 0.0,
    y_mm: Any = 0.0,
    row_height_mm: float = 6.5,
    header_height_mm: float = 7.5,
    bottom_up: bool = False,
    y_up: bool = False,
) -> str:
    """Render a deterministic, XML-escaped SVG ``<g>`` table at ``(x_mm, y_mm)``."""
    ox, oy = _coerce_coord_mm(x_mm, 'x_mm'), _coerce_coord_mm(y_mm, 'y_mm')
    total_w = sum(w for _, w, _ in columns)
    title_h = header_height_mm if title else 0.0
    total_h = title_h + header_height_mm + len(rows) * row_height_mm

    xform = (
        f'translate({ox:.3f},{oy + total_h:.3f}) scale(1,-1)'
        if y_up else f'translate({ox:.3f},{oy:.3f})'
    )
    parts: list[str] = [
        f'<g class="kenforma-table {_xml_escape(css_class)}" transform="{xform}" '
        f'font-family="DejaVu Sans, Arial, sans-serif" font-size="3.0">',
        f'  <rect x="0.000" y="0.000" width="{total_w:.3f}" height="{total_h:.3f}" '
        f'fill="#ffffff" stroke="#111111" stroke-width="0.40"/>',
    ]

    def _emit_band(y_top: float, h: float, cells: Sequence[str], *, bold: bool = False, fill: str = '') -> None:
        if fill:
            parts.append(
                f'  <rect x="0.000" y="{y_top:.3f}" width="{total_w:.3f}" height="{h:.3f}" '
                f'fill="{fill}" stroke="#111111" stroke-width="0.25"/>'
            )
        else:
            parts.append(
                f'  <line x1="0.000" y1="{y_top:.3f}" x2="{total_w:.3f}" y2="{y_top:.3f}" '
                f'stroke="#111111" stroke-width="0.25"/>'
            )
        cx, text_y, weight = 0.0, y_top + h * 0.65, (' font-weight="bold"' if bold else '')
        for (_, width, align), raw_text in zip(columns, cells):
            if align == 'end':
                tx, anchor = cx + width - 1.5, 'end'
            elif align == 'middle':
                tx, anchor = cx + width * 0.5, 'middle'
            else:
                tx, anchor = cx + 1.5, 'start'
            parts.append(
                f'  <text x="{tx:.3f}" y="{text_y:.3f}" text-anchor="{anchor}"{weight}>'
                f'{_xml_escape(str(raw_text))}</text>'
            )
            cx += width

    def _emit_title(y_top: float) -> None:
        parts.append(
            f'  <rect x="0.000" y="{y_top:.3f}" width="{total_w:.3f}" height="{title_h:.3f}" '
            f'fill="#e9edf2" stroke="#111111" stroke-width="0.30"/>'
        )
        parts.append(
            f'  <text x="{total_w * 0.5:.3f}" y="{y_top + title_h * 0.67:.3f}" '
            f'text-anchor="middle" font-weight="bold">{_xml_escape(title)}</text>'
        )

    headers = [label for label, _, _ in columns]
    if bottom_up:
        y = 0.0
        for r in rows:
            _emit_band(y, row_height_mm, r)
            y += row_height_mm
        _emit_band(y, header_height_mm, headers, bold=True, fill='#f4f6f8')
        grid_y0, grid_y1 = 0.0, y + header_height_mm
        if title:
            _emit_title(grid_y1)
    else:
        y = 0.0
        if title:
            _emit_title(y)
            y += title_h
        grid_y0 = y
        _emit_band(y, header_height_mm, headers, bold=True, fill='#f4f6f8')
        y += header_height_mm
        for r in rows:
            _emit_band(y, row_height_mm, r)
            y += row_height_mm
        grid_y1 = y

    cx = 0.0
    for _, width, _ in columns[:-1]:
        cx += width
        parts.append(f'  <line x1="{cx:.3f}" y1="{grid_y0:.3f}" x2="{cx:.3f}" y2="{grid_y1:.3f}" stroke="#111111" stroke-width="0.25"/>')
    parts.append('</g>')
    return '\n'.join(parts)


@dataclass(frozen=True)
class BOMRow:
    """Single grouped Bill of Materials line item."""
    item_no: int
    part_name: str
    material: str
    quantity: int
    unit_mass_g: float
    part_number: str = ''

    def __post_init__(self) -> None:
        if not isinstance(self.item_no, int) or self.item_no < 1:
            raise ValueError(f'item_no must be an integer >= 1, got {self.item_no!r}')
        if not isinstance(self.quantity, int) or self.quantity < 1:
            raise ValueError(f'quantity must be an integer >= 1, got {self.quantity!r}')
        if not math.isfinite(self.unit_mass_g) or self.unit_mass_g < 0.0:
            raise ValueError(f'unit_mass_g must be finite and >= 0, got {self.unit_mass_g!r}')

    @classmethod
    def from_quantity(cls, item_no: int, part_name: str, material: str, quantity: int, unit_mass: Any, *, part_number: str = '') -> BOMRow:
        return cls(item_no, str(part_name), str(material), quantity, _req_mass_g(unit_mass, 'unit_mass'), str(part_number))

    @property
    def total_mass_g(self) -> float: return self.unit_mass_g * self.quantity
    @property
    def unit_mass_kg(self) -> float: return self.unit_mass_g / 1000.0
    @property
    def total_mass_kg(self) -> float: return self.total_mass_g / 1000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            'item_no': self.item_no, 'part_number': self.part_number, 'part_name': self.part_name,
            'material': self.material, 'quantity': self.quantity,
            'unit_mass_g': round(self.unit_mass_g, 6), 'total_mass_g': round(self.total_mass_g, 6),
        }


@dataclass(frozen=True)
class BOMTable:
    """Production Bill of Materials table with auto-grouping & mass rollup."""
    rows: tuple[BOMRow, ...]
    title: str = 'BILL OF MATERIALS'
    mass_unit: str = 'g'
    pos: tuple[float, float] | None = None

    def __post_init__(self) -> None:
        if self.mass_unit not in ('g', 'kg'):
            raise ValueError(f"mass_unit must be 'g' or 'kg', got {self.mass_unit!r}")
        norm = tuple(
            r if isinstance(r, BOMRow) else BOMRow(
                item_no=int(getattr(r, 'item_no', getattr(r, 'item', 1))),
                part_name=str(getattr(r, 'part_name', getattr(r, 'description', getattr(r, 'name', '')))),
                material=str(getattr(r, 'material', '')),
                quantity=int(getattr(r, 'quantity', 1)),
                unit_mass_g=float(getattr(r, 'unit_mass_g', 0.0)),
                part_number=str(getattr(r, 'part_number', '')),
            )
            for r in self.rows
        )
        object.__setattr__(self, 'rows', norm)

    def uses_default_tolerance(self) -> bool:
        """Tables carry no dimensional tolerance."""
        return False

    def render(self, backend: Any, drawing: Any) -> None:
        """Render this BOM table onto ``backend`` (SVG or fallback primitives)."""
        emit = getattr(backend, 'emit_line', None)
        if not callable(emit):
            return
        y_up = getattr(backend, 'name', '') == 'svg'
        if self.pos is not None:
            x_mm, y_mm = float(self.pos[0]), float(self.pos[1])
        else:
            sheet = getattr(drawing, 'sheet', None)
            total_h = (7.5 if self.title else 0.0) + 7.5 + len(self.rows) * 6.5
            x_mm = max(15.0, float(sheet.width_mm) - 169.0) if sheet is not None else 15.0
            y_mm = max(15.0, float(sheet.height_mm) - 15.0 - total_h) if sheet is not None else 15.0
        emit(self.to_svg(x_mm, y_mm, y_up=y_up))

    @classmethod
    def from_assembly_items(cls, items: Iterable[Any], *, title: str = 'BILL OF MATERIALS', mass_unit: str = 'g') -> BOMTable:
        """Auto-group identical assembly items and assign sequential item numbers ``1..N``."""
        grouped: dict[tuple[str, str, str, float], list[Any]] = {}
        for idx, item in enumerate(items):
            if isinstance(item, dict):
                pname, mat, pnum = str(item['part_name']), str(item.get('material', '')), str(item.get('part_number', ''))
                qty, umass_raw = item.get('quantity', 1), item['unit_mass']
            else:
                pname, mat, pnum = str(getattr(item, 'part_name')), str(getattr(item, 'material', '')), str(getattr(item, 'part_number', ''))
                qty, umass_raw = getattr(item, 'quantity', 1), getattr(item, 'unit_mass')
            if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
                raise TypeError(f'items[{idx}].quantity must be a positive int, got {qty!r}.')
            umass_g = _req_mass_g(umass_raw, f'items[{idx}].unit_mass')
            key = (pname, pnum, mat, round(umass_g, 6))
            if key not in grouped:
                grouped[key] = [pname, pnum, mat, umass_g, qty]
            else:
                grouped[key][4] += qty

        ordered = sorted(grouped.values(), key=lambda rec: (rec[0], rec[1], rec[2], rec[3]))
        rows = tuple(
            BOMRow(i, rec[0], rec[2], rec[4], rec[3], rec[1])
            for i, rec in enumerate(ordered, start=1)
        )
        return cls(rows=rows, title=title, mass_unit=mass_unit)

    @property
    def total_quantity(self) -> int:
        return sum(r.quantity for r in self.rows)

    @property
    def total_mass_g(self) -> float:
        return sum(r.total_mass_g for r in self.rows)

    @property
    def total_mass_kg(self) -> float:
        return self.total_mass_g / 1000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            'title': self.title, 'mass_unit': self.mass_unit, 'total_quantity': self.total_quantity,
            'total_mass_g': round(self.total_mass_g, 6), 'total_mass_kg': round(self.total_mass_kg, 6),
            'rows': [r.to_dict() for r in self.rows],
        }

    def to_svg(self, x_mm: Any = 0.0, y_mm: Any = 0.0, *, y_up: bool = False) -> str:
        scale, fmt = (1e-3, '{:.3f}') if self.mass_unit == 'kg' else (1.0, '{:.1f}')
        cols = (
            ('ITEM', 12.0, 'middle'), ('PART NAME', 46.0, 'start'), ('MATERIAL', 34.0, 'start'),
            ('QTY', 12.0, 'end'), (f'UNIT ({self.mass_unit})', 24.0, 'end'), (f'TOTAL ({self.mass_unit})', 26.0, 'end'),
        )
        body = [
            (str(r.item_no), r.part_name, r.material, str(r.quantity),
             fmt.format(r.unit_mass_g * scale), fmt.format(r.total_mass_g * scale))
            for r in self.rows
        ]
        return _render_svg_table(
            css_class='kenforma-bom-table', title=self.title, columns=cols,
            rows=body, x_mm=x_mm, y_mm=y_mm, y_up=y_up,
        )


@dataclass(frozen=True)
class RevisionEntry:
    """Single engineering drawing revision block entry."""
    rev: str
    description: str
    author: str
    date: str
    approved_by: str = ''
    zone: str = ''

    def __post_init__(self) -> None:
        if not str(self.rev).strip():
            raise ValueError('RevisionEntry.rev must be non-empty.')

    def to_dict(self) -> dict[str, Any]:
        return {
            'rev': self.rev, 'zone': self.zone, 'description': self.description,
            'author': self.author, 'date': self.date, 'approved_by': self.approved_by,
        }


@dataclass(frozen=True)
class RevisionTable:
    """ASME (bottom-up) or ISO (top-down) drawing revision block."""
    entries: tuple[RevisionEntry, ...]
    order: str = 'top_down'
    title: str = 'REVISION HISTORY'

    def __post_init__(self) -> None:
        if self.order not in ('top_down', 'bottom_up'):
            raise ValueError(f"order must be 'top_down' or 'bottom_up', got {self.order!r}")

    def ordered_entries(self) -> tuple[RevisionEntry, ...]:
        return tuple(reversed(self.entries)) if self.order == 'bottom_up' else self.entries

    def to_dict(self) -> dict[str, Any]:
        return {'title': self.title, 'order': self.order, 'entries': [e.to_dict() for e in self.ordered_entries()]}

    def to_svg(self, x_mm: Any = 0.0, y_mm: Any = 0.0) -> str:
        cols = (
            ('REV', 12.0, 'middle'), ('DESCRIPTION', 64.0, 'start'),
            ('AUTHOR', 26.0, 'start'), ('DATE', 24.0, 'middle'), ('APPROVED', 26.0, 'start'),
        )
        body = [(e.rev, e.description, e.author, e.date, e.approved_by) for e in self.ordered_entries()]
        return _render_svg_table(
            css_class='kenforma-revision-table', title=self.title, columns=cols, rows=body,
            x_mm=x_mm, y_mm=y_mm, bottom_up=(self.order == 'bottom_up'),
        )


@dataclass(frozen=True)
class HoleTableEntry:
    """Single datum-referenced hole entry."""
    tag: str
    x_mm: float
    y_mm: float
    diameter_mm: float
    through: bool = True
    depth_mm: float | None = None
    callout: str = ''

    def __post_init__(self) -> None:
        if not str(self.tag).strip():
            raise ValueError('HoleTableEntry.tag must be non-empty.')
        if not math.isfinite(self.diameter_mm) or self.diameter_mm <= 0.0:
            raise ValueError(f'diameter_mm must be > 0, got {self.diameter_mm!r}')
        if not self.through and (self.depth_mm is None or not math.isfinite(self.depth_mm) or self.depth_mm <= 0.0):
            raise ValueError('Blind hole (through=False) requires a positive finite depth_mm.')
        if not self.callout:
            default_callout = (
                f'Ø{self.diameter_mm:.2f} THRU' if self.through else f'Ø{self.diameter_mm:.2f} x {self.depth_mm:.2f} DEEP'
            )
            object.__setattr__(self, 'callout', default_callout)

    @classmethod
    def create(
        cls, tag: str, x: Any, y: Any, diameter: Any, *, depth: Any = None, through: bool = True, callout: str = ''
    ) -> HoleTableEntry:
        """Create a :class:`HoleTableEntry` with strict Pint length validation."""
        x_val = _req_qty(x, 'mm', 'length', 'x')
        y_val = _req_qty(y, 'mm', 'length', 'y')
        d_val = _req_qty(diameter, 'mm', 'length', 'diameter')
        depth_val = _req_qty(depth, 'mm', 'length', 'depth') if depth is not None else None
        return cls(str(tag).strip(), x_val, y_val, d_val, False if depth is not None else bool(through), depth_val, str(callout))

    def to_dict(self) -> dict[str, Any]:
        return {
            'tag': self.tag, 'x_mm': round(self.x_mm, 6), 'y_mm': round(self.y_mm, 6),
            'diameter_mm': round(self.diameter_mm, 6), 'through': self.through,
            'depth_mm': None if self.depth_mm is None else round(self.depth_mm, 6), 'callout': self.callout,
        }


@dataclass(frozen=True)
class HoleTable:
    """Datum-referenced hole table sorted deterministically by hole tag (``A1..An``)."""
    entries: tuple[HoleTableEntry, ...]
    datum_label: str = 'DATUM A'
    title: str = 'HOLE TABLE'

    def __post_init__(self) -> None:
        sorted_entries = tuple(sorted(self.entries, key=lambda e: _tag_sort_key(e.tag)))
        seen: set[str] = set()
        for e in sorted_entries:
            if e.tag in seen:
                raise ValueError(f'Duplicate hole tag {e.tag!r} in HoleTable.')
            seen.add(e.tag)
        object.__setattr__(self, 'entries', sorted_entries)

    @classmethod
    def from_holes(
        cls, holes: Iterable[HoleTableEntry | dict[str, Any]], *, datum_label: str = 'DATUM A', title: str = 'HOLE TABLE'
    ) -> HoleTable:
        parsed: list[HoleTableEntry] = []
        for h in holes:
            if isinstance(h, HoleTableEntry):
                parsed.append(h)
            elif isinstance(h, dict):
                parsed.append(HoleTableEntry.create(
                    tag=h['tag'], x=h['x'], y=h['y'], diameter=h['diameter'],
                    depth=h.get('depth'), through=h.get('through', h.get('depth') is None),
                    callout=h.get('callout', ''),
                ))
            else:
                raise TypeError(f'Expected HoleTableEntry or dict, got {type(h).__name__}.')
        return cls(entries=tuple(parsed), datum_label=datum_label, title=title)

    def to_dict(self) -> dict[str, Any]:
        return {'title': self.title, 'datum_label': self.datum_label, 'entries': [e.to_dict() for e in self.entries]}

    def to_svg(self, x_mm: Any = 0.0, y_mm: Any = 0.0) -> str:
        cols = (('TAG', 14.0, 'middle'), ('X LOC (mm)', 26.0, 'end'), ('Y LOC (mm)', 26.0, 'end'), ('SIZE / CALLOUT', 54.0, 'start'))
        body = [(e.tag, f'{e.x_mm:.2f}', f'{e.y_mm:.2f}', e.callout) for e in self.entries]
        full_title = f'{self.title} ({self.datum_label})' if self.datum_label else self.title
        return _render_svg_table(css_class='kenforma-hole-table', title=full_title, columns=cols, rows=body, x_mm=x_mm, y_mm=y_mm)
