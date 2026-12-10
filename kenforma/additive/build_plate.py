"""Multi-Part 3D Additive Manufacturing Build-Plate Packing & Batch Costing.

Pure-Python (zero OCC/Qt imports) batch build-plate planner:

- Validates Z-height build-envelope compliance (flagging tall parts in
  ``z_height_exceeded_ids``).
- Packs XY part footprints onto one or more build plates via
  :func:`kenforma.sheet_metal.nesting_2d.nest_flat_patterns` (BFDH with
  optional 90-degree rotation, part spacing, and plate margins).
- Computes per-plate max Z layer count, shared recoating-time overhead,
  volumetric deposition time, part/support mass, and material cost using
  :data:`kenforma.additive.build_prep.AM_PROCESS_PRESETS`.
- Renders XML-valid build-plate layout ``<svg>`` drawings and JSON ``.to_dict()``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence
from xml.sax.saxutils import escape as _xml_escape

from pint import Quantity

from kenforma.additive.build_prep import AM_PROCESS_PRESETS, AMProcessProfile
from kenforma.sheet_metal.nesting_2d import (
    NestPart,
    PlacedNestPart,
    SheetStock,
    nest_flat_patterns,
)
from kenforma.units import mm

__all__ = [
    'BuildPlatePart',
    'PrinterBuildVolume',
    'PackedBuildPlate',
    'BuildPlateBatchResult',
    'pack_build_plate',
]


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(
            f'{name} must be a length Quantity (e.g. 200.0 * mm), got {type(val).__name__}.'
        )
    if not val.check('[length]'):
        raise TypeError(
            f'{name} must have [length] dimensionality, got {val.dimensionality}.'
        )
    mag = float(val.to('mm').magnitude)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {mag!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0 mm, got {mag!r}.')
    else:
        if mag <= 0.0:
            raise ValueError(f'{name} must be > 0 mm, got {mag!r}.')
    return mag


def _req_float(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if out < 0.0:
            raise ValueError(f'{name} must be >= 0, got {out!r}.')
    else:
        if out <= 0.0:
            raise ValueError(f'{name} must be > 0, got {out!r}.')
    return out


def _resolve_process(process: str | AMProcessProfile) -> AMProcessProfile:
    if isinstance(process, AMProcessProfile):
        return process
    if not isinstance(process, str):
        raise TypeError(
            f'process must be an AM preset name or AMProcessProfile, got {type(process).__name__}.'
        )
    key = process.strip().lower()
    if key not in AM_PROCESS_PRESETS:
        raise ValueError(
            f'Unknown AM process {process!r}. Available: {sorted(AM_PROCESS_PRESETS)}.'
        )
    return AM_PROCESS_PRESETS[key]


@dataclass(frozen=True)
class BuildPlatePart:
    """Single 3D part specification for batch build-plate packing."""

    part_id: str
    bbox_x: Any
    bbox_y: Any
    bbox_z: Any
    volume_cm3: float
    support_volume_cm3: float = 0.0
    quantity: int = 1
    allow_rotate_90: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.part_id, str) or not self.part_id.strip():
            raise ValueError('part_id must be a non-empty string.')
        _req_len_mm(self.bbox_x, 'bbox_x')
        _req_len_mm(self.bbox_y, 'bbox_y')
        _req_len_mm(self.bbox_z, 'bbox_z')
        _req_float(self.volume_cm3, 'volume_cm3', allow_zero=False)
        _req_float(self.support_volume_cm3, 'support_volume_cm3', allow_zero=True)
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int) or self.quantity < 1:
            raise ValueError(f'quantity must be an integer >= 1, got {self.quantity!r}.')

    @property
    def bbox_x_mm(self) -> float:
        return _req_len_mm(self.bbox_x, 'bbox_x')

    @property
    def bbox_y_mm(self) -> float:
        return _req_len_mm(self.bbox_y, 'bbox_y')

    @property
    def bbox_z_mm(self) -> float:
        return _req_len_mm(self.bbox_z, 'bbox_z')


@dataclass(frozen=True)
class PrinterBuildVolume:
    """3D printer build envelope, spacing rules, and AM process parameters."""

    x_size: Any
    y_size: Any
    z_height: Any
    part_spacing: Any = 5.0 * mm
    margin: Any = 5.0 * mm
    process: str | AMProcessProfile = 'fdm_pla'
    recoat_time_per_layer_s: float = 4.0

    def __post_init__(self) -> None:
        x_mm = _req_len_mm(self.x_size, 'x_size')
        y_mm = _req_len_mm(self.y_size, 'y_size')
        _req_len_mm(self.z_height, 'z_height')
        _req_len_mm(self.part_spacing, 'part_spacing', allow_zero=True)
        m_mm = _req_len_mm(self.margin, 'margin', allow_zero=True)
        if 2.0 * m_mm >= min(x_mm, y_mm):
            raise ValueError('2 * margin must be strictly smaller than printer x_size and y_size.')
        _resolve_process(self.process)
        _req_float(self.recoat_time_per_layer_s, 'recoat_time_per_layer_s', allow_zero=True)

    @property
    def x_size_mm(self) -> float:
        return _req_len_mm(self.x_size, 'x_size')

    @property
    def y_size_mm(self) -> float:
        return _req_len_mm(self.y_size, 'y_size')

    @property
    def z_height_mm(self) -> float:
        return _req_len_mm(self.z_height, 'z_height')

    @property
    def margin_mm(self) -> float:
        return _req_len_mm(self.margin, 'margin', allow_zero=True)


@dataclass(frozen=True)
class PackedBuildPlate:
    """One packed printer build plate with placement geometry and print estimates."""

    plate_index: int
    placements: tuple[PlacedNestPart, ...]
    utilization_pct: float
    max_z_mm: float
    layer_count: int
    part_mass_g: float
    support_mass_g: float
    build_time_hr: float
    material_cost_usd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'plate_index': self.plate_index,
            'part_count': len(self.placements),
            'utilization_pct': round(self.utilization_pct, 4),
            'max_z_mm': round(self.max_z_mm, 4),
            'layer_count': self.layer_count,
            'part_mass_g': round(self.part_mass_g, 4),
            'support_mass_g': round(self.support_mass_g, 4),
            'build_time_hr': round(self.build_time_hr, 4),
            'material_cost_usd': round(self.material_cost_usd, 4),
            'placements': [p.to_dict() for p in self.placements],
        }


@dataclass(frozen=True)
class BuildPlateBatchResult:
    """Complete multi-plate AM batch packing, time, mass, and cost report."""

    total_plates: int
    total_parts_placed: int
    unplaced_part_ids: tuple[str, ...]
    z_height_exceeded_ids: tuple[str, ...]
    plate_utilization_pct: float
    total_part_mass_g: float
    total_support_mass_g: float
    total_build_time_hr: float
    total_material_cost_usd: float
    plates: tuple[PackedBuildPlate, ...]
    plate_x_mm: float
    plate_y_mm: float
    margin_mm: float

    def to_svg(self, plate_index: int = 0) -> str:
        """Render an XML-valid 2D build-plate layout ``<svg>`` for ``plate_index``."""
        if not self.plates or not (0 <= plate_index < len(self.plates)):
            raise IndexError(f'plate_index {plate_index} out of range (0..{len(self.plates) - 1}).')
        plate = self.plates[plate_index]
        w, h, m = self.plate_x_mm, self.plate_y_mm, self.margin_mm
        lines: list[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.1f}mm" height="{h:.1f}mm" '
            f'viewBox="0 0 {w:.2f} {h:.2f}">',
            f'  <rect x="0" y="0" width="{w:.2f}" height="{h:.2f}" fill="#f8fafc" stroke="#1e293b" stroke-width="1.0"/>',
            f'  <rect x="{m:.2f}" y="{m:.2f}" width="{w - 2 * m:.2f}" height="{h - 2 * m:.2f}" '
            f'fill="none" stroke="#94a3b8" stroke-dasharray="3,2" stroke-width="0.5"/>',
        ]
        for pl in plate.placements:
            label = _xml_escape(pl.part_id)
            cx = pl.x_mm + 0.5 * pl.width_mm
            cy = pl.y_mm + 0.5 * pl.height_mm
            lines.append(
                f'  <rect x="{pl.x_mm:.2f}" y="{pl.y_mm:.2f}" width="{pl.width_mm:.2f}" '
                f'height="{pl.height_mm:.2f}" fill="#bae6fd" stroke="#0369a1" stroke-width="0.6"/>'
            )
            lines.append(
                f'  <text x="{cx:.2f}" y="{cy:.2f}" text-anchor="middle" '
                f'dominant-baseline="middle" font-family="sans-serif" font-size="4.5" '
                f'fill="#0f172a">{label}</text>'
            )
        lines.append('</svg>')
        return '\n'.join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            'total_plates': self.total_plates,
            'total_parts_placed': self.total_parts_placed,
            'unplaced_part_ids': list(self.unplaced_part_ids),
            'z_height_exceeded_ids': list(self.z_height_exceeded_ids),
            'plate_utilization_pct': round(self.plate_utilization_pct, 4),
            'total_part_mass_g': round(self.total_part_mass_g, 4),
            'total_support_mass_g': round(self.total_support_mass_g, 4),
            'total_build_time_hr': round(self.total_build_time_hr, 4),
            'total_material_cost_usd': round(self.total_material_cost_usd, 4),
            'plates': [p.to_dict() for p in self.plates],
        }


def pack_build_plate(
    parts: Sequence[BuildPlatePart],
    printer: PrinterBuildVolume,
) -> BuildPlateBatchResult:
    """Pack 3D parts onto printer build plates and compute batch print time and cost."""
    if not isinstance(printer, PrinterBuildVolume):
        raise TypeError(f'printer must be a PrinterBuildVolume, got {type(printer).__name__}.')
    if not parts:
        raise ValueError('parts must contain at least one BuildPlatePart.')

    profile = _resolve_process(printer.process)
    z_limit = printer.z_height_mm

    part_lookup: dict[str, BuildPlatePart] = {}
    nest_parts: list[NestPart] = []
    z_exceeded: list[str] = []

    for part in parts:
        if not isinstance(part, BuildPlatePart):
            raise TypeError(f'parts entries must be BuildPlatePart, got {type(part).__name__}.')
        if part.part_id in part_lookup:
            raise ValueError(f'Duplicate part_id {part.part_id!r} in parts list.')
        part_lookup[part.part_id] = part
        if part.bbox_z_mm > z_limit + 1e-9:
            z_exceeded.append(part.part_id)
            continue
        nest_parts.append(
            NestPart(
                part_id=part.part_id,
                width=part.bbox_x,
                height=part.bbox_y,
                quantity=part.quantity,
                allow_rotate_90=part.allow_rotate_90,
            )
        )

    packed_plates: list[PackedBuildPlate] = []
    unplaced_xy: tuple[str, ...] = ()
    util_pct = 0.0

    if nest_parts:
        stock = SheetStock(
            width=printer.x_size,
            height=printer.y_size,
            kerf=printer.part_spacing,
            margin=printer.margin,
        )
        nesting = nest_flat_patterns(nest_parts, stock)
        unplaced_xy = tuple(nesting.unplaced_part_ids)
        util_pct = float(nesting.overall_utilization_pct)

        for sheet in nesting.sheets:
            max_z = max(part_lookup[pl.part_id].bbox_z_mm for pl in sheet.placements)
            layers = max(1, int(math.ceil(max_z / profile.layer_height_mm)))
            p_vol = sum(part_lookup[pl.part_id].volume_cm3 for pl in sheet.placements)
            s_vol = sum(part_lookup[pl.part_id].support_volume_cm3 for pl in sheet.placements)

            p_mass = p_vol * profile.density_g_cm3
            s_mass = s_vol * profile.density_g_cm3 * profile.support_density_ratio
            recoat_hr = (layers * printer.recoat_time_per_layer_s) / 3600.0
            deposition_hr = (
                p_vol + s_vol * profile.support_density_ratio
            ) / profile.volumetric_rate_cm3_hr
            b_time_hr = recoat_hr + deposition_hr
            cost_usd = ((p_mass + s_mass) / 1000.0) * profile.cost_usd_per_kg

            packed_plates.append(
                PackedBuildPlate(
                    plate_index=sheet.sheet_index,
                    placements=tuple(sheet.placements),
                    utilization_pct=float(sheet.utilization_pct),
                    max_z_mm=max_z,
                    layer_count=layers,
                    part_mass_g=p_mass,
                    support_mass_g=s_mass,
                    build_time_hr=b_time_hr,
                    material_cost_usd=cost_usd,
                )
            )

    return BuildPlateBatchResult(
        total_plates=len(packed_plates),
        total_parts_placed=sum(len(p.placements) for p in packed_plates),
        unplaced_part_ids=unplaced_xy,
        z_height_exceeded_ids=tuple(z_exceeded),
        plate_utilization_pct=util_pct,
        total_part_mass_g=sum(p.part_mass_g for p in packed_plates),
        total_support_mass_g=sum(p.support_mass_g for p in packed_plates),
        total_build_time_hr=sum(p.build_time_hr for p in packed_plates),
        total_material_cost_usd=sum(p.material_cost_usd for p in packed_plates),
        plates=tuple(packed_plates),
        plate_x_mm=printer.x_size_mm,
        plate_y_mm=printer.y_size_mm,
        margin_mm=printer.margin_mm,
    )
