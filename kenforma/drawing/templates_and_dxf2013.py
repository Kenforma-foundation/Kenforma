"""
kenforma.drawing.templates_and_dxf2013
======================================
Reusable ASME/ISO drawing standards packs, title-block / revision / BOM table
builders, deterministic ``.kendraw`` template generator with per-configuration
view support, and pure-Python DXF R2013 (``AC1027``) native ``DIMENSION``
exporter (zero ``OCC`` or ``ezdxf`` dependencies).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Iterable, Optional

STANDARD_SHEET_SIZES_MM: dict[str, tuple[float, float]] = {
    'A': (279.4, 215.9), 'B': (431.8, 279.4), 'C': (558.8, 431.8),
    'D': (863.6, 558.8), 'E': (1117.6, 863.6),
    'A4': (297.0, 210.0), 'A3': (420.0, 297.0), 'A2': (594.0, 420.0),
    'A1': (841.0, 594.0), 'A0': (1189.0, 841.0),
}

_INSUNITS_MAP = {'unitless': 0, 'inch': 1, 'foot': 2, 'mm': 4, 'cm': 5, 'm': 6}
_UNIT_TO_PINT = {'inch': 'inch', 'foot': 'foot', 'mm': 'millimeter', 'cm': 'centimeter', 'm': 'meter', 'unitless': 'millimeter'}
_UNIT_SCALE_FROM_MM = {'unitless': 1.0, 'mm': 1.0, 'cm': 0.1, 'm': 0.001, 'inch': 1.0 / 25.4, 'foot': 1.0 / 304.8}
_DIM_TYPE_CODE = {'linear': 0, 'aligned': 1, 'angular': 2, 'diametric': 3, 'radial': 4}


def _require_quantity(val: Any, unit: str, arg_name: str, *, positive: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{arg_name} requires a Pint Quantity (convertible to {unit}), got {type(val).__name__}.')
    try:
        mag = float(val.to(unit).magnitude)
    except Exception as exc:
        raise TypeError(f'{arg_name} must be convertible to {unit!r}, got {val!r}.') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{arg_name} must be finite, got {val!r}.')
    if positive and mag <= 0.0:
        raise ValueError(f'{arg_name} must be > 0, got {val!r}.')
    return mag


def _require_point2d_mm(pt: Any, arg_name: str) -> tuple[float, float]:
    if not isinstance(pt, (tuple, list)) or len(pt) != 2:
        raise TypeError(f'{arg_name} must be a 2-tuple of Pint length Quantities.')
    return (
        _require_quantity(pt[0], 'millimeter', f'{arg_name}[0]'),
        _require_quantity(pt[1], 'millimeter', f'{arg_name}[1]'),
    )


# ── Standards Packs & Drawing Templates ──────────────────────────────────────

@dataclass(frozen=True)
class StandardsPack:
    """Drafting standard configuration (ASME Y14.5 or ISO 128)."""

    name: str
    projection: str
    default_unit: str
    default_sheet: str
    text_height_mm: float
    arrow_length_mm: float
    decimal_places: int
    border_margin_mm: float

    def as_dict(self) -> dict[str, Any]:
        return {
            'name': self.name, 'projection': self.projection,
            'default_unit': self.default_unit, 'default_sheet': self.default_sheet,
            'text_height_mm': self.text_height_mm, 'arrow_length_mm': self.arrow_length_mm,
            'decimal_places': self.decimal_places, 'border_margin_mm': self.border_margin_mm,
        }


ASME_Y14_5 = StandardsPack('ASME_Y14_5', 'third_angle', 'inch', 'B', 3.175, 3.175, 3, 12.7)
ISO_128 = StandardsPack('ISO_128', 'first_angle', 'mm', 'A3', 3.5, 3.5, 2, 10.0)
STANDARDS_PACKS: dict[str, StandardsPack] = {'ASME_Y14_5': ASME_Y14_5, 'ISO_128': ISO_128}


def resolve_standards_pack(standard: StandardsPack | str) -> StandardsPack:
    if isinstance(standard, StandardsPack):
        return standard
    if not isinstance(standard, str) or not standard.strip():
        raise TypeError('standard must be a StandardsPack or preset name string.')
    key = standard.strip().upper().replace(' ', '_').replace('-', '_').replace('.', '_')
    if key not in STANDARDS_PACKS:
        raise KeyError(f'Unknown standard {standard!r}; available: {sorted(STANDARDS_PACKS)}.')
    return STANDARDS_PACKS[key]


@dataclass(frozen=True)
class TitleBlockSpec:
    title: str
    part_number: str = 'PN-0001'
    revision: str = 'A'
    author: str = ''
    company: str = ''
    material: str = ''
    finish: str = ''
    scale: str = '1:1'
    sheet_index: int = 1
    sheet_total: int = 1

    def as_dict(self) -> dict[str, Any]:
        return {
            'title': self.title, 'part_number': self.part_number, 'revision': self.revision,
            'author': self.author, 'company': self.company, 'material': self.material,
            'finish': self.finish, 'scale': self.scale,
            'sheet': f'{self.sheet_index} OF {self.sheet_total}',
        }


@dataclass(frozen=True)
class RevisionRow:
    rev: str
    description: str
    author: str = ''
    date: str = ''

    def as_dict(self) -> dict[str, Any]:
        return {'rev': self.rev, 'description': self.description, 'author': self.author, 'date': self.date}


@dataclass(frozen=True)
class BOMRow:
    item: int
    part_number: str
    description: str
    quantity: int = 1
    material: str = ''

    def as_dict(self) -> dict[str, Any]:
        return {
            'item': self.item, 'part_number': self.part_number,
            'description': self.description, 'quantity': self.quantity, 'material': self.material,
        }


@dataclass(frozen=True)
class ViewPlacementSpec:
    name: str
    orientation: str
    x_mm: float
    y_mm: float
    scale: Optional[str] = None
    configuration_name: Optional[str] = None

    def as_dict(self) -> dict[str, Any]:
        return {
            'name': self.name, 'orientation': self.orientation,
            'x_mm': self.x_mm, 'y_mm': self.y_mm,
            'scale': self.scale, 'configuration_name': self.configuration_name,
        }


class DrawingTemplate:
    """Reusable engineering drawing template with standards pack & .kendraw emission."""

    def __init__(
        self,
        *,
        standard: StandardsPack | str = ASME_Y14_5,
        sheet_size: Optional[str] = None,
        title_block: Optional[TitleBlockSpec] = None,
        scale: str = '1:1',
        revisions: Iterable[RevisionRow] = (),
        bom_rows: Iterable[BOMRow] = (),
        views: Iterable[ViewPlacementSpec] = (),
    ) -> None:
        self.standard = resolve_standards_pack(standard)
        size = (sheet_size or self.standard.default_sheet).strip().upper()
        if size not in STANDARD_SHEET_SIZES_MM:
            raise ValueError(f'Unknown sheet_size {size!r}; supported: {sorted(STANDARD_SHEET_SIZES_MM)}.')
        self.sheet_size = size
        self.width_mm, self.height_mm = STANDARD_SHEET_SIZES_MM[size]
        self.scale = str(scale)
        self.title_block = title_block or TitleBlockSpec(title='Untitled Drawing', scale=self.scale)
        self.revisions = tuple(revisions)
        self.bom_rows = tuple(bom_rows)
        self.views = tuple(views)

    @property
    def drawable_box_mm(self) -> tuple[float, float, float, float]:
        m = self.standard.border_margin_mm
        return (m, m, self.width_mm - m, self.height_mm - m)

    def build_title_block_fields(self) -> dict[str, Any]:
        fields = self.title_block.as_dict()
        fields.update({
            'standard': self.standard.name, 'projection': self.standard.projection,
            'units': self.standard.default_unit, 'sheet_size': self.sheet_size,
        })
        return fields

    def build_revision_table(self) -> list[dict[str, Any]]:
        return [r.as_dict() for r in self.revisions]

    def build_bom_table(self) -> list[dict[str, Any]]:
        return [b.as_dict() for b in self.bom_rows]

    def generate_kendraw(self, part_path: str, *, configuration_name: Optional[str] = None) -> str:
        """Emit a deterministic ``.kendraw`` source file for this template."""
        tb = self.title_block
        sheet_expr = (
            f'Sheet.{self.sheet_size}(scale={self.scale!r})'
            if self.sheet_size in ('A', 'B', 'C', 'D', 'E')
            else f'Sheet(name={self.sheet_size!r}, width_mm={self.width_mm}, height_mm={self.height_mm}, scale={self.scale!r})'
        )
        lines = [
            f'# Generated by Kenforma DrawingTemplate ({self.standard.name}, {self.sheet_size})',
            f'# Projection: {self.standard.projection} | Units: {self.standard.default_unit}',
            'from kenforma.drawing import Drawing, DrawingMetadata, OrthographicView, PartRef, Sheet',
            '',
            f'STANDARD = {self.standard.name!r}',
            f'PROJECTION = {self.standard.projection!r}',
            f'SHEET_SIZE = {self.sheet_size!r}',
            f'PART_REF = PartRef({part_path!r})',
        ]
        if configuration_name is not None:
            lines.append(f'DEFAULT_CONFIGURATION = {configuration_name!r}')
        lines.extend([
            '',
            'd = Drawing(',
            f'    sheet={sheet_expr},',
            f'    metadata=DrawingMetadata(title={tb.title!r}, part_number={tb.part_number!r}, '
            f'revision={tb.revision!r}, author={tb.author!r}),',
            ')',
        ])
        if self.revisions:
            lines.append(f'REVISION_TABLE = {self.build_revision_table()!r}')
        if self.bom_rows:
            lines.append(f'BOM_TABLE = {self.build_bom_table()!r}')
        if self.views:
            lines.append('VIEW_SPECS = [')
            for v in self.views:
                cfg = v.configuration_name if v.configuration_name is not None else configuration_name
                spec = {
                    'name': v.name, 'orientation': v.orientation, 'x_mm': v.x_mm, 'y_mm': v.y_mm,
                    'scale': v.scale or self.scale, 'configuration_name': cfg,
                }
                lines.append(f'    {spec!r},')
            lines.append(']')
        lines.append('')
        return '\n'.join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            'standard': self.standard.as_dict(), 'sheet_size': self.sheet_size,
            'width_mm': self.width_mm, 'height_mm': self.height_mm,
            'drawable_box_mm': list(self.drawable_box_mm), 'scale': self.scale,
            'title_block': self.build_title_block_fields(),
            'revisions': self.build_revision_table(),
            'bom': self.build_bom_table(),
            'views': [v.as_dict() for v in self.views],
        }


# ── DXF R2013 (AC1027) Native DIMENSION Exporter ─────────────────────────────

@dataclass(frozen=True)
class DXFDimensionSpec:
    """Native DXF R2013 DIMENSION entity specification with strict Pint units."""

    kind: str
    p1_mm: tuple[float, float]
    p2_mm: tuple[float, float]
    text_pos_mm: tuple[float, float]
    p3_mm: Optional[tuple[float, float]] = None
    angle_deg: float = 0.0
    measured_value: float = 0.0
    override_text: str = ''
    layer: str = 'DIMENSIONS'

    def __init__(
        self,
        kind: str,
        p1: tuple[Any, Any],
        p2: tuple[Any, Any],
        text_pos: tuple[Any, Any],
        *,
        p3: Optional[tuple[Any, Any]] = None,
        angle: Any = None,
        measured: Any = None,
        override_text: str = '',
        layer: str = 'DIMENSIONS',
    ) -> None:
        k = str(kind).strip().lower()
        if k not in _DIM_TYPE_CODE:
            raise ValueError(f'Unknown dimension kind {kind!r}; expected {sorted(_DIM_TYPE_CODE)}.')
        q1 = _require_point2d_mm(p1, 'DXFDimensionSpec.p1')
        q2 = _require_point2d_mm(p2, 'DXFDimensionSpec.p2')
        qt = _require_point2d_mm(text_pos, 'DXFDimensionSpec.text_pos')
        q3 = None if p3 is None else _require_point2d_mm(p3, 'DXFDimensionSpec.p3')
        if k == 'angular' and q3 is None:
            raise ValueError("DXFDimensionSpec(kind='angular') requires p3 (second ray point).")
        rot_deg = 0.0 if angle is None else _require_quantity(angle, 'degree', 'DXFDimensionSpec.angle')
        if measured is not None:
            val = _require_quantity(measured, 'degree' if k == 'angular' else 'millimeter', 'DXFDimensionSpec.measured')
        elif k == 'angular':
            assert q3 is not None
            v1, v2 = (q2[0] - q1[0], q2[1] - q1[1]), (q3[0] - q1[0], q3[1] - q1[1])
            n1, n2 = math.hypot(*v1), math.hypot(*v2)
            if n1 == 0.0 or n2 == 0.0:
                raise ValueError('Angular dimension rays must be non-degenerate.')
            val = math.degrees(math.acos(max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))))
        elif k == 'linear':
            rad = math.radians(rot_deg)
            val = abs((q2[0] - q1[0]) * math.cos(rad) + (q2[1] - q1[1]) * math.sin(rad))
        else:
            val = math.hypot(q2[0] - q1[0], q2[1] - q1[1])
        for attr, v in (
            ('kind', k), ('p1_mm', q1), ('p2_mm', q2), ('text_pos_mm', qt), ('p3_mm', q3),
            ('angle_deg', rot_deg), ('measured_value', val),
            ('override_text', str(override_text)), ('layer', str(layer or 'DIMENSIONS')),
        ):
            object.__setattr__(self, attr, v)

    def as_dict(self) -> dict[str, Any]:
        return {
            'kind': self.kind, 'p1_mm': list(self.p1_mm), 'p2_mm': list(self.p2_mm),
            'text_pos_mm': list(self.text_pos_mm),
            'p3_mm': None if self.p3_mm is None else list(self.p3_mm),
            'angle_deg': self.angle_deg, 'measured_value': round(self.measured_value, 6),
            'override_text': self.override_text, 'layer': self.layer,
        }


def _dxf_pair(code: int, value: Any) -> str:
    return f'{code}\n{value:.6f}' if isinstance(value, float) else f'{code}\n{value}'


def export_dxf2013_dimensions(
    dimensions: Iterable[DXFDimensionSpec],
    *,
    units: str = 'mm',
    output_path: Optional[str | Path] = None,
    style_name: str = 'KENFORMA',
    text_height: Any = None,
) -> str:
    """Export native DXF R2013 (``AC1027``) ``DIMENSION`` entities with ``$INSUNITS``."""
    unit_key = str(units).strip().lower()
    if unit_key not in _INSUNITS_MAP:
        raise ValueError(f'Unknown DXF units {units!r}; expected {sorted(_INSUNITS_MAP)}.')
    scale = _UNIT_SCALE_FROM_MM[unit_key]
    txt_h = 3.5 * scale if text_height is None else _require_quantity(
        text_height, _UNIT_TO_PINT[unit_key], 'text_height', positive=True
    )
    out: list[str] = [
        _dxf_pair(0, 'SECTION'), _dxf_pair(2, 'HEADER'),
        _dxf_pair(9, '$ACADVER'), _dxf_pair(1, 'AC1027'),
        _dxf_pair(9, '$INSUNITS'), _dxf_pair(70, _INSUNITS_MAP[unit_key]),
        _dxf_pair(9, '$DIMTXT'), _dxf_pair(40, txt_h),
        _dxf_pair(0, 'ENDSEC'),
        _dxf_pair(0, 'SECTION'), _dxf_pair(2, 'TABLES'),
        _dxf_pair(0, 'TABLE'), _dxf_pair(2, 'DIMSTYLE'), _dxf_pair(70, 1),
        _dxf_pair(0, 'DIMSTYLE'), _dxf_pair(2, style_name), _dxf_pair(40, 1.0),
        _dxf_pair(140, txt_h), _dxf_pair(0, 'ENDTAB'), _dxf_pair(0, 'ENDSEC'),
        _dxf_pair(0, 'SECTION'), _dxf_pair(2, 'ENTITIES'),
    ]
    for idx, dim in enumerate(dimensions, start=1):
        p1 = (dim.p1_mm[0] * scale, dim.p1_mm[1] * scale)
        p2 = (dim.p2_mm[0] * scale, dim.p2_mm[1] * scale)
        pt = (dim.text_pos_mm[0] * scale, dim.text_pos_mm[1] * scale)
        meas = dim.measured_value if dim.kind == 'angular' else dim.measured_value * scale
        out.extend([
            _dxf_pair(0, 'DIMENSION'), _dxf_pair(5, f'{0x100 + idx:X}'),
            _dxf_pair(100, 'AcDbEntity'), _dxf_pair(8, dim.layer),
            _dxf_pair(100, 'AcDbDimension'),
            _dxf_pair(10, pt[0]), _dxf_pair(20, pt[1]), _dxf_pair(30, 0.0),
            _dxf_pair(11, pt[0]), _dxf_pair(21, pt[1]), _dxf_pair(31, 0.0),
            _dxf_pair(70, 32 | _DIM_TYPE_CODE[dim.kind]), _dxf_pair(71, 5),
            _dxf_pair(42, meas), _dxf_pair(1, dim.override_text), _dxf_pair(3, style_name),
        ])
        if dim.kind in ('linear', 'aligned'):
            out.extend([
                _dxf_pair(100, 'AcDbAlignedDimension'),
                _dxf_pair(13, p1[0]), _dxf_pair(23, p1[1]), _dxf_pair(33, 0.0),
                _dxf_pair(14, p2[0]), _dxf_pair(24, p2[1]), _dxf_pair(34, 0.0),
            ])
            if dim.kind == 'linear':
                out.extend([_dxf_pair(50, dim.angle_deg), _dxf_pair(100, 'AcDbRotatedDimension')])
        elif dim.kind in ('radial', 'diametric'):
            sub = 'AcDbRadialDimension' if dim.kind == 'radial' else 'AcDbDiametricDimension'
            out.extend([_dxf_pair(100, sub), _dxf_pair(15, p2[0]), _dxf_pair(25, p2[1]), _dxf_pair(35, 0.0)])
        elif dim.kind == 'angular':
            assert dim.p3_mm is not None
            p3 = (dim.p3_mm[0] * scale, dim.p3_mm[1] * scale)
            out.extend([
                _dxf_pair(100, 'AcDb3PointAngularDimension'),
                _dxf_pair(13, p2[0]), _dxf_pair(23, p2[1]), _dxf_pair(33, 0.0),
                _dxf_pair(14, p3[0]), _dxf_pair(24, p3[1]), _dxf_pair(34, 0.0),
                _dxf_pair(15, p1[0]), _dxf_pair(25, p1[1]), _dxf_pair(35, 0.0),
            ])
    out.extend([_dxf_pair(0, 'ENDSEC'), _dxf_pair(0, 'EOF'), ''])
    text = '\n'.join(out)
    if output_path is not None:
        Path(output_path).write_text(text, encoding='utf-8')
    return text
