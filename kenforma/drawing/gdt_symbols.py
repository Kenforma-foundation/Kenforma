"""Pure-Python GD&T Feature Control Frames, Surface Finish & Weld Symbols (zero OCC/Qt).

Implements ASME Y14.5 / ISO 1101 engineering drawing callout primitives with strict
Pint length validation, deterministic ``.to_dict()``, and valid standalone XML-escaped
SVG ``<g>`` rendering (``.to_svg(x_mm, y_mm)``).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
import re
from typing import Any, Sequence
from xml.sax.saxutils import escape as _xml_escape

_DATUM_RE = re.compile(r'^[A-Z]{1,2}(?:-[A-Z]{1,2})?$')
_VALID_LAYS = frozenset({'', '=', '⊥', 'X', 'M', 'C', 'R', 'P'})
_VALID_WELD_TYPES = frozenset({'fillet', 'v_groove', 'bevel_groove', 'plug', 'spot'})
_VALID_WELD_SIDES = frozenset({'arrow', 'other', 'both'})


def _req_len_mm(val: Any, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 0.05 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}')
    return mag


def _coord_mm(val: Any, name: str) -> float:
    if hasattr(val, 'to'):
        return _req_len_mm(val, name)
    mag = float(val)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}')
    return mag


class GDTCharacteristic(str, Enum):
    """All 14 ASME Y14.5 / ISO 1101 geometric characteristics."""

    FLATNESS = 'flatness'
    STRAIGHTNESS = 'straightness'
    CIRCULARITY = 'circularity'
    CYLINDRICITY = 'cylindricity'
    PROFILE_LINE = 'profile_line'
    PROFILE_SURFACE = 'profile_surface'
    PERPENDICULARITY = 'perpendicularity'
    ANGULARITY = 'angularity'
    PARALLELISM = 'parallelism'
    POSITION = 'position'
    CONCENTRICITY = 'concentricity'
    SYMMETRY = 'symmetry'
    CIRCULAR_RUNOUT = 'circular_runout'
    TOTAL_RUNOUT = 'total_runout'

    @property
    def glyph(self) -> str:
        return _GDT_GLYPHS[self]

    @property
    def is_pure_form(self) -> bool:
        return self in _PURE_FORM_CHARS


_GDT_GLYPHS: dict[GDTCharacteristic, str] = {
    GDTCharacteristic.FLATNESS: '⏥',
    GDTCharacteristic.STRAIGHTNESS: '⎯',
    GDTCharacteristic.CIRCULARITY: '○',
    GDTCharacteristic.CYLINDRICITY: '⌭',
    GDTCharacteristic.PROFILE_LINE: '⌒',
    GDTCharacteristic.PROFILE_SURFACE: '⌓',
    GDTCharacteristic.PERPENDICULARITY: '⊥',
    GDTCharacteristic.ANGULARITY: '∠',
    GDTCharacteristic.PARALLELISM: '∥',
    GDTCharacteristic.POSITION: '⌖',
    GDTCharacteristic.CONCENTRICITY: '◎',
    GDTCharacteristic.SYMMETRY: '⌯',
    GDTCharacteristic.CIRCULAR_RUNOUT: '↗',
    GDTCharacteristic.TOTAL_RUNOUT: '⌰',
}

_PURE_FORM_CHARS = frozenset({
    GDTCharacteristic.FLATNESS,
    GDTCharacteristic.STRAIGHTNESS,
    GDTCharacteristic.CIRCULARITY,
    GDTCharacteristic.CYLINDRICITY,
})


class MaterialModifier(str, Enum):
    """ASME Y14.5 material condition modifiers."""

    RFS = 'RFS'
    MMC = 'MMC'
    LMC = 'LMC'

    @property
    def glyph(self) -> str:
        if self is MaterialModifier.MMC:
            return 'Ⓜ'
        if self is MaterialModifier.LMC:
            return 'Ⓛ'
        return ''


@dataclass(frozen=True)
class DatumRef:
    """Datum reference compartment (e.g. ``A``, ``B Ⓜ``, ``A-B``)."""

    label: str
    modifier: MaterialModifier = MaterialModifier.RFS

    def __post_init__(self) -> None:
        lbl = str(self.label).strip().upper()
        if not _DATUM_RE.match(lbl):
            raise ValueError(f'Invalid datum label {self.label!r} (expected e.g. "A", "B", "A-B").')
        object.__setattr__(self, 'label', lbl)
        if not isinstance(self.modifier, MaterialModifier):
            object.__setattr__(self, 'modifier', MaterialModifier(str(self.modifier).upper()))

    @property
    def text(self) -> str:
        return f'{self.label}{self.modifier.glyph}'

    def to_dict(self) -> dict[str, Any]:
        return {'label': self.label, 'modifier': self.modifier.value}


class FeatureControlFrame:
    """ASME Y14.5 / ISO 1101 Feature Control Frame (supports composite lower segment)."""

    __slots__ = (
        'characteristic', 'tolerance_mm', 'diameter_zone',
        'modifier', 'datums', 'lower_segment',
    )

    def __init__(
        self,
        characteristic: GDTCharacteristic | str,
        tolerance: Any,
        *,
        diameter_zone: bool = False,
        modifier: MaterialModifier | str = MaterialModifier.RFS,
        datums: Sequence[DatumRef | str] = (),
        lower_segment: FeatureControlFrame | None = None,
    ) -> None:
        char = characteristic if isinstance(characteristic, GDTCharacteristic) else GDTCharacteristic(str(characteristic).lower())
        tol_mm = _req_len_mm(tolerance, 'tolerance')
        if tol_mm <= 0.0:
            raise ValueError(f'tolerance must be > 0 mm, got {tol_mm}')
        mod = modifier if isinstance(modifier, MaterialModifier) else MaterialModifier(str(modifier).upper())

        parsed_datums: list[DatumRef] = []
        for d in datums:
            parsed_datums.append(d if isinstance(d, DatumRef) else DatumRef(str(d)))
        if len(parsed_datums) > 3:
            raise ValueError(f'At most 3 datum references (primary/secondary/tertiary) are allowed, got {len(parsed_datums)}.')
        if char.is_pure_form and parsed_datums:
            raise ValueError(
                f'Pure form tolerance {char.value!r} cannot reference datums '
                f'({", ".join(d.label for d in parsed_datums)}).'
            )
        if lower_segment is not None and not isinstance(lower_segment, FeatureControlFrame):
            raise TypeError(f'lower_segment must be FeatureControlFrame or None, got {type(lower_segment).__name__}.')

        self.characteristic: GDTCharacteristic = char
        self.tolerance_mm: float = tol_mm
        self.diameter_zone: bool = bool(diameter_zone)
        self.modifier: MaterialModifier = mod
        self.datums: tuple[DatumRef, ...] = tuple(parsed_datums)
        self.lower_segment: FeatureControlFrame | None = lower_segment

    @property
    def tolerance_text(self) -> str:
        prefix = 'Ø' if self.diameter_zone else ''
        return f'{prefix}{self.tolerance_mm:.3f}'.rstrip('0').rstrip('.') + self.modifier.glyph

    def _compartments(self) -> list[tuple[str, float]]:
        cells: list[tuple[str, float]] = [
            (self.characteristic.glyph, 8.0),
            (self.tolerance_text, max(14.0, 2.2 * len(self.tolerance_text) + 4.0)),
        ]
        for d in self.datums:
            cells.append((d.text, max(7.0, 2.2 * len(d.text) + 3.0)))
        return cells

    def to_dict(self) -> dict[str, Any]:
        return {
            'characteristic': self.characteristic.value,
            'glyph': self.characteristic.glyph,
            'tolerance_mm': round(self.tolerance_mm, 6),
            'diameter_zone': self.diameter_zone,
            'modifier': self.modifier.value,
            'datums': [d.to_dict() for d in self.datums],
            'lower_segment': None if self.lower_segment is None else self.lower_segment.to_dict(),
        }

    def to_svg(self, x_mm: Any = 0.0, y_mm: Any = 0.0, *, row_height_mm: float = 7.0) -> str:
        ox, oy = _coord_mm(x_mm, 'x_mm'), _coord_mm(y_mm, 'y_mm')
        rows = [self._compartments()]
        if self.lower_segment is not None:
            rows.append(self.lower_segment._compartments())

        parts = [
            f'<g class="kenforma-fcf" transform="translate({ox:.3f},{oy:.3f})" '
            f'font-family="DejaVu Sans, Arial, sans-serif" font-size="3.4">',
        ]
        for r_idx, cells in enumerate(rows):
            ry = r_idx * row_height_mm
            cx = 0.0
            for text, w in cells:
                parts.append(
                    f'  <rect x="{cx:.3f}" y="{ry:.3f}" width="{w:.3f}" height="{row_height_mm:.3f}" '
                    f'fill="#ffffff" stroke="#111111" stroke-width="0.35"/>'
                )
                parts.append(
                    f'  <text x="{cx + 0.5 * w:.3f}" y="{ry + 0.68 * row_height_mm:.3f}" '
                    f'text-anchor="middle">{_xml_escape(text)}</text>'
                )
                cx += w
        parts.append('</g>')
        return '\n'.join(parts)


@dataclass(frozen=True)
class SurfaceFinishSymbol:
    """ASME B46.1 / ISO 1302 surface texture callout symbol."""

    ra_um: float
    rz_um: float | None = None
    lay_direction: str = ''
    machining_required: bool | None = None

    def __post_init__(self) -> None:
        if not math.isfinite(self.ra_um) or self.ra_um <= 0.0:
            raise ValueError(f'ra_um must be finite and > 0, got {self.ra_um!r}')
        if self.rz_um is not None and (not math.isfinite(self.rz_um) or self.rz_um <= 0.0):
            raise ValueError(f'rz_um must be finite and > 0, got {self.rz_um!r}')
        if self.lay_direction not in _VALID_LAYS:
            raise ValueError(f'Unsupported lay_direction {self.lay_direction!r}. Valid: {sorted(_VALID_LAYS)}.')

    def to_dict(self) -> dict[str, Any]:
        return {
            'ra_um': round(self.ra_um, 6),
            'rz_um': None if self.rz_um is None else round(self.rz_um, 6),
            'lay_direction': self.lay_direction,
            'machining_required': self.machining_required,
        }

    def to_svg(self, x_mm: Any = 0.0, y_mm: Any = 0.0) -> str:
        ox, oy = _coord_mm(x_mm, 'x_mm'), _coord_mm(y_mm, 'y_mm')
        parts = [
            f'<g class="kenforma-surface-finish" transform="translate({ox:.3f},{oy:.3f})" '
            f'font-family="DejaVu Sans, Arial, sans-serif" font-size="3.0">',
            '  <polyline points="0.000,4.000 3.000,9.000 8.000,0.000 18.000,0.000" '
            'fill="none" stroke="#111111" stroke-width="0.35"/>',
        ]
        if self.machining_required is True:
            parts.append('  <line x1="0.000" y1="4.000" x2="5.778" y2="4.000" stroke="#111111" stroke-width="0.35"/>')
        elif self.machining_required is False:
            parts.append('  <circle cx="3.000" cy="5.600" r="1.400" fill="none" stroke="#111111" stroke-width="0.35"/>')
        parts.append(f'  <text x="9.000" y="-1.000">Ra {self.ra_um:g}</text>')
        if self.rz_um is not None:
            parts.append(f'  <text x="9.000" y="3.500">Rz {self.rz_um:g}</text>')
        if self.lay_direction:
            parts.append(f'  <text x="5.500" y="8.800">{_xml_escape(self.lay_direction)}</text>')
        parts.append('</g>')
        return '\n'.join(parts)


class WeldSymbol:
    """AWS A2.4 / ISO 2553 engineering drawing weld symbol with strict Pint sizing."""

    __slots__ = (
        'weld_type', 'leg_size_mm', 'length_mm', 'pitch_mm',
        'side', 'all_around', 'field_weld', 'tail_note',
    )

    def __init__(
        self,
        weld_type: str,
        leg_size: Any,
        *,
        length: Any = None,
        pitch: Any = None,
        side: str = 'arrow',
        all_around: bool = False,
        field_weld: bool = False,
        tail_note: str = '',
    ) -> None:
        wtype = str(weld_type).strip().lower()
        if wtype not in _VALID_WELD_TYPES:
            raise ValueError(f'Unsupported weld_type {weld_type!r}. Valid: {sorted(_VALID_WELD_TYPES)}.')
        wside = str(side).strip().lower()
        if wside not in _VALID_WELD_SIDES:
            raise ValueError(f'Unsupported side {side!r}. Valid: {sorted(_VALID_WELD_SIDES)}.')

        leg_mm = _req_len_mm(leg_size, 'leg_size')
        if leg_mm <= 0.0:
            raise ValueError(f'leg_size must be > 0 mm, got {leg_mm}')
        len_mm = _req_len_mm(length, 'length') if length is not None else None
        if len_mm is not None and len_mm <= 0.0:
            raise ValueError(f'length must be > 0 mm, got {len_mm}')
        pit_mm = _req_len_mm(pitch, 'pitch') if pitch is not None else None
        if pit_mm is not None and pit_mm <= 0.0:
            raise ValueError(f'pitch must be > 0 mm, got {pit_mm}')

        self.weld_type: str = wtype
        self.leg_size_mm: float = leg_mm
        self.length_mm: float | None = len_mm
        self.pitch_mm: float | None = pit_mm
        self.side: str = wside
        self.all_around: bool = bool(all_around)
        self.field_weld: bool = bool(field_weld)
        self.tail_note: str = str(tail_note)

    def to_dict(self) -> dict[str, Any]:
        return {
            'weld_type': self.weld_type,
            'leg_size_mm': round(self.leg_size_mm, 6),
            'length_mm': None if self.length_mm is None else round(self.length_mm, 6),
            'pitch_mm': None if self.pitch_mm is None else round(self.pitch_mm, 6),
            'side': self.side,
            'all_around': self.all_around,
            'field_weld': self.field_weld,
            'tail_note': self.tail_note,
        }

    def _glyph_svg(self, below: bool) -> list[str]:
        sgn = 1.0 if below else -1.0
        y0, y1 = 0.0, sgn * 4.5
        if self.weld_type == 'fillet':
            return [f'  <polygon points="12.000,{y0:.3f} 12.000,{y1:.3f} 16.500,{y0:.3f}" fill="none" stroke="#111111" stroke-width="0.35"/>']
        if self.weld_type == 'v_groove':
            return [f'  <polyline points="11.500,{y1:.3f} 14.000,{y0:.3f} 16.500,{y1:.3f}" fill="none" stroke="#111111" stroke-width="0.35"/>']
        if self.weld_type == 'bevel_groove':
            return [f'  <polyline points="12.000,{y1:.3f} 12.000,{y0:.3f} 16.500,{y1:.3f}" fill="none" stroke="#111111" stroke-width="0.35"/>']
        if self.weld_type == 'plug':
            top = min(y0, y1)
            return [f'  <rect x="11.500" y="{top:.3f}" width="5.000" height="4.500" fill="none" stroke="#111111" stroke-width="0.35"/>']
        return [f'  <circle cx="14.000" cy="{0.5 * y1:.3f}" r="2.000" fill="none" stroke="#111111" stroke-width="0.35"/>']

    def to_svg(self, x_mm: Any = 0.0, y_mm: Any = 0.0) -> str:
        ox, oy = _coord_mm(x_mm, 'x_mm'), _coord_mm(y_mm, 'y_mm')
        parts = [
            f'<g class="kenforma-weld-symbol" transform="translate({ox:.3f},{oy:.3f})" '
            f'font-family="DejaVu Sans, Arial, sans-serif" font-size="3.0">',
            '  <line x1="0.000" y1="6.000" x2="6.000" y2="0.000" stroke="#111111" stroke-width="0.35"/>',
            '  <line x1="6.000" y1="0.000" x2="26.000" y2="0.000" stroke="#111111" stroke-width="0.35"/>',
        ]
        if self.all_around:
            parts.append('  <circle cx="6.000" cy="0.000" r="1.500" fill="none" stroke="#111111" stroke-width="0.35"/>')
        if self.field_weld:
            parts.append('  <polyline points="6.000,0.000 6.000,-5.000 9.500,-3.500 6.000,-2.000" fill="#111111" stroke="#111111" stroke-width="0.30"/>')
        if self.side in ('arrow', 'both'):
            parts.extend(self._glyph_svg(below=True))
            parts.append(f'  <text x="10.800" y="4.000" text-anchor="end">{self.leg_size_mm:g}</text>')
        if self.side in ('other', 'both'):
            parts.extend(self._glyph_svg(below=False))
            parts.append(f'  <text x="10.800" y="-1.200" text-anchor="end">{self.leg_size_mm:g}</text>')
        if self.length_mm is not None:
            lp = f'{self.length_mm:g}-{self.pitch_mm:g}' if self.pitch_mm is not None else f'{self.length_mm:g}'
            parts.append(f'  <text x="17.800" y="4.000">{_xml_escape(lp)}</text>')
        if self.tail_note:
            parts.append('  <polyline points="29.000,-3.000 26.000,0.000 29.000,3.000" fill="none" stroke="#111111" stroke-width="0.35"/>')
            parts.append(f'  <text x="30.000" y="1.000">{_xml_escape(self.tail_note)}</text>')
        parts.append('</g>')
        return '\n'.join(parts)
