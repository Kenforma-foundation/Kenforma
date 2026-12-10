"""Sheet Metal v4: Punching/Blanking Force, Stripper Force & Die-Clearance Calculator.

Pure Python (zero OCC, PyQt6, or OpenGL imports at module load time) providing:
- :class:`SheetMetalDieMaterial` & :data:`SHEET_METAL_DIE_MATERIALS`
- :class:`PunchingForceResult` & :func:`analyze_punching_operation`:
  cutting/blanking force ``F = L * t * tau_s`` (kN & metric tons), recommended
  per-side die clearance, piercing vs. blanking punch/die sizing, stripper
  force, and total press tonnage.
- :class:`DeepDrawResult` & :func:`analyze_cylindrical_deep_draw`:
  surface-area-conserving blank diameter ``D_blank = sqrt(d^2 + 4*d*h)`` (with
  optional corner-radius torus-fillet correction), Limiting Drawing Ratio
  (``LDR = D_blank / d``), redraw-stage warning (``LDR > 2.0``), Siebel/ASM
  drawing force, and blankholder force.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from kenforma.units import mm

_KN_PER_METRIC_TON = 9.80665
_VALID_OPERATIONS = ('piercing', 'blanking')


@dataclass(frozen=True)
class SheetMetalDieMaterial:
    """Material parameters for sheet-metal shearing and deep drawing."""

    name: str
    uts_mpa: float
    default_clearance_pct: float
    blankholder_pressure_mpa: float = 2.0


SHEET_METAL_DIE_MATERIALS: dict[str, SheetMetalDieMaterial] = {
    'steel_mild_1018': SheetMetalDieMaterial(
        name='steel_mild_1018',
        uts_mpa=440.0,
        default_clearance_pct=6.0,
        blankholder_pressure_mpa=2.5,
    ),
    'aluminum_6061_t6': SheetMetalDieMaterial(
        name='aluminum_6061_t6',
        uts_mpa=310.0,
        default_clearance_pct=5.0,
        blankholder_pressure_mpa=1.4,
    ),
    'aluminum_5052_h32': SheetMetalDieMaterial(
        name='aluminum_5052_h32',
        uts_mpa=228.0,
        default_clearance_pct=4.5,
        blankholder_pressure_mpa=1.2,
    ),
    'stainless_304': SheetMetalDieMaterial(
        name='stainless_304',
        uts_mpa=580.0,
        default_clearance_pct=8.0,
        blankholder_pressure_mpa=3.5,
    ),
    'copper_c110': SheetMetalDieMaterial(
        name='copper_c110',
        uts_mpa=220.0,
        default_clearance_pct=5.0,
        blankholder_pressure_mpa=1.5,
    ),
    'brass_c260': SheetMetalDieMaterial(
        name='brass_c260',
        uts_mpa=330.0,
        default_clearance_pct=5.5,
        blankholder_pressure_mpa=1.8,
    ),
}


def _require_length_mm(value: Any, name: str, *, allow_zero: bool = False) -> float:
    """Validate a Pint length Quantity and convert it to millimetres."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{name} must be a Pint length Quantity (e.g. 2.0 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(
            f'{name} must have length dimensionality, got {value!r}.'
        ) from exc
    if not math.isfinite(val_mm):
        raise ValueError(f'{name} must be finite, got {val_mm!r}.')
    if allow_zero:
        if val_mm < 0.0:
            raise ValueError(f'{name} must be >= 0, got {val_mm} mm.')
    elif val_mm <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val_mm} mm.')
    return val_mm


def _resolve_material(material: str | SheetMetalDieMaterial) -> SheetMetalDieMaterial:
    if isinstance(material, SheetMetalDieMaterial):
        if not math.isfinite(material.uts_mpa) or material.uts_mpa <= 0.0:
            raise ValueError('material.uts_mpa must be positive and finite.')
        if not math.isfinite(material.default_clearance_pct) or material.default_clearance_pct <= 0.0:
            raise ValueError('material.default_clearance_pct must be positive and finite.')
        if not math.isfinite(material.blankholder_pressure_mpa) or material.blankholder_pressure_mpa <= 0.0:
            raise ValueError('material.blankholder_pressure_mpa must be positive and finite.')
        return material
    key = str(material).strip().lower()
    if key not in SHEET_METAL_DIE_MATERIALS:
        known = ', '.join(sorted(SHEET_METAL_DIE_MATERIALS))
        raise ValueError(f'Unknown sheet-metal material {material!r}. Known: {known}.')
    return SHEET_METAL_DIE_MATERIALS[key]


@dataclass(frozen=True)
class PunchingForceResult:
    """Result of a punching/piercing or blanking die calculation."""

    material: str
    operation: str
    perimeter_mm: float
    thickness_mm: float
    uts_mpa: float
    shear_strength_mpa: float
    clearance_pct: float
    per_side_clearance_mm: float
    total_clearance_mm: float
    punch_delta_mm: float
    die_delta_mm: float
    punch_size_mm: float | None
    die_size_mm: float | None
    cutting_force_kn: float
    cutting_force_tonnes: float
    stripper_force_kn: float
    total_press_force_kn: float
    total_press_tonnes: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'operation': self.operation,
            'perimeter_mm': self.perimeter_mm,
            'thickness_mm': self.thickness_mm,
            'uts_mpa': self.uts_mpa,
            'shear_strength_mpa': self.shear_strength_mpa,
            'clearance_pct': self.clearance_pct,
            'per_side_clearance_mm': self.per_side_clearance_mm,
            'total_clearance_mm': self.total_clearance_mm,
            'punch_delta_mm': self.punch_delta_mm,
            'die_delta_mm': self.die_delta_mm,
            'punch_size_mm': self.punch_size_mm,
            'die_size_mm': self.die_size_mm,
            'cutting_force_kn': self.cutting_force_kn,
            'cutting_force_tonnes': self.cutting_force_tonnes,
            'stripper_force_kn': self.stripper_force_kn,
            'total_press_force_kn': self.total_press_force_kn,
            'total_press_tonnes': self.total_press_tonnes,
        }


def analyze_punching_operation(
    perimeter: Any,
    thickness: Any,
    material: str | SheetMetalDieMaterial = 'steel_mild_1018',
    shear_factor: float = 0.75,
    clearance_pct: float | None = None,
    stripper_factor: float = 0.10,
    operation: str = 'piercing',
    feature_diameter: Any = None,
) -> PunchingForceResult:
    """Compute punching/blanking force, stripper force, and die clearance.

    For ``operation='piercing'`` (hole controls nominal size), the punch is
    made to nominal size (``punch_delta_mm = 0``) and the die opening is
    enlarged by ``2 * c`` (``die_delta_mm = +2 * c``).
    For ``operation='blanking'`` (slug controls nominal size), the die opening
    is made to nominal size (``die_delta_mm = 0``) and the punch is reduced by
    ``2 * c`` (``punch_delta_mm = -2 * c``).
    """
    perim_mm = _require_length_mm(perimeter, 'perimeter')
    thick_mm = _require_length_mm(thickness, 'thickness')
    mat = _resolve_material(material)

    op = str(operation).strip().lower()
    if op not in _VALID_OPERATIONS:
        raise ValueError(
            f'operation must be one of {_VALID_OPERATIONS}, got {operation!r}.'
        )
    if not math.isfinite(shear_factor) or not (0.0 < shear_factor <= 1.0):
        raise ValueError(f'shear_factor must be in (0, 1], got {shear_factor!r}.')
    if not math.isfinite(stripper_factor) or stripper_factor < 0.0:
        raise ValueError(f'stripper_factor must be >= 0, got {stripper_factor!r}.')

    clr_pct = mat.default_clearance_pct if clearance_pct is None else float(clearance_pct)
    if not math.isfinite(clr_pct) or not (0.0 < clr_pct <= 50.0):
        raise ValueError(f'clearance_pct must be in (0, 50], got {clr_pct!r}.')

    per_side_mm = thick_mm * (clr_pct / 100.0)
    total_clr_mm = 2.0 * per_side_mm

    if op == 'piercing':
        punch_delta_mm = 0.0
        die_delta_mm = total_clr_mm
    else:
        punch_delta_mm = -total_clr_mm
        die_delta_mm = 0.0

    punch_size_mm: float | None = None
    die_size_mm: float | None = None
    if feature_diameter is not None:
        nom_mm = _require_length_mm(feature_diameter, 'feature_diameter')
        punch_size_mm = nom_mm + punch_delta_mm
        die_size_mm = nom_mm + die_delta_mm
        if punch_size_mm <= 0.0:
            raise ValueError(
                f'feature_diameter ({nom_mm:.3f} mm) is too small for '
                f'blanking total clearance ({total_clr_mm:.3f} mm).'
            )

    tau_s = mat.uts_mpa * float(shear_factor)
    # L [mm] * t [mm] * tau_s [N/mm^2] = N -> / 1000.0 = kN
    f_cut_kn = (perim_mm * thick_mm * tau_s) / 1000.0
    f_cut_tonnes = f_cut_kn / _KN_PER_METRIC_TON
    f_strip_kn = f_cut_kn * float(stripper_factor)
    f_total_kn = f_cut_kn + f_strip_kn
    f_total_tonnes = f_total_kn / _KN_PER_METRIC_TON

    return PunchingForceResult(
        material=mat.name,
        operation=op,
        perimeter_mm=perim_mm,
        thickness_mm=thick_mm,
        uts_mpa=mat.uts_mpa,
        shear_strength_mpa=tau_s,
        clearance_pct=clr_pct,
        per_side_clearance_mm=per_side_mm,
        total_clearance_mm=total_clr_mm,
        punch_delta_mm=punch_delta_mm,
        die_delta_mm=die_delta_mm,
        punch_size_mm=punch_size_mm,
        die_size_mm=die_size_mm,
        cutting_force_kn=f_cut_kn,
        cutting_force_tonnes=f_cut_tonnes,
        stripper_force_kn=f_strip_kn,
        total_press_force_kn=f_total_kn,
        total_press_tonnes=f_total_tonnes,
    )


@dataclass(frozen=True)
class DeepDrawResult:
    """Result of a cylindrical deep-drawing blank and tonnage analysis."""

    material: str
    cup_diameter_mm: float
    cup_height_mm: float
    thickness_mm: float
    corner_radius_mm: float
    blank_diameter_mm: float
    limiting_drawing_ratio: float
    needs_redraw: bool
    redraw_warning: str | None
    drawing_force_kn: float
    blankholder_force_kn: float
    total_press_force_kn: float
    total_press_tonnes: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'cup_diameter_mm': self.cup_diameter_mm,
            'cup_height_mm': self.cup_height_mm,
            'thickness_mm': self.thickness_mm,
            'corner_radius_mm': self.corner_radius_mm,
            'blank_diameter_mm': self.blank_diameter_mm,
            'limiting_drawing_ratio': self.limiting_drawing_ratio,
            'needs_redraw': self.needs_redraw,
            'redraw_warning': self.redraw_warning,
            'drawing_force_kn': self.drawing_force_kn,
            'blankholder_force_kn': self.blankholder_force_kn,
            'total_press_force_kn': self.total_press_force_kn,
            'total_press_tonnes': self.total_press_tonnes,
        }


def analyze_cylindrical_deep_draw(
    cup_diameter: Any,
    cup_height: Any,
    thickness: Any,
    material: str | SheetMetalDieMaterial = 'steel_mild_1018',
    corner_radius: Any = None,
) -> DeepDrawResult:
    """Analyze cylindrical deep-drawing blank diameter, LDR, and press forces.

    Conserves surface area:
    - Sharp corner (``corner_radius is None`` or ``0``):
      ``D_blank = sqrt(d^2 + 4 * d * h)``
    - With bottom corner fillet ``r > 0`` (exact flat base + quarter-torus
      fillet + straight wall surface area):
      ``D_blank = sqrt((d - 2*r)^2 + 4*d*(h - r) + 2*pi*r*(d - 2*r) + 8*r^2)``
    """
    d_mm = _require_length_mm(cup_diameter, 'cup_diameter')
    h_mm = _require_length_mm(cup_height, 'cup_height')
    t_mm = _require_length_mm(thickness, 'thickness')
    mat = _resolve_material(material)

    r_mm = 0.0
    if corner_radius is not None:
        r_mm = _require_length_mm(corner_radius, 'corner_radius', allow_zero=True)
        if r_mm > 0.5 * d_mm:
            raise ValueError(
                f'corner_radius ({r_mm} mm) cannot exceed cup_diameter / 2 ({0.5 * d_mm} mm).'
            )
        if r_mm > h_mm:
            raise ValueError(
                f'corner_radius ({r_mm} mm) cannot exceed cup_height ({h_mm} mm).'
            )

    if r_mm == 0.0:
        d_blank_sq = d_mm * d_mm + 4.0 * d_mm * h_mm
    else:
        d_flat = d_mm - 2.0 * r_mm
        d_blank_sq = (
            d_flat * d_flat
            + 4.0 * d_mm * (h_mm - r_mm)
            + 2.0 * math.pi * r_mm * d_flat
            + 8.0 * r_mm * r_mm
        )
    d_blank_mm = math.sqrt(d_blank_sq)
    ldr = d_blank_mm / d_mm
    needs_redraw = ldr > 2.0
    redraw_warning = (
        f'LDR {ldr:.3f} exceeds single-draw limit 2.0; multi-stage redraw required.'
        if needs_redraw else None
    )

    # Siebel / ASM cylindrical cup drawing force: F_d = pi * d * t * UTS * (D/d - 0.7)
    f_draw_kn = max(0.0, math.pi * d_mm * t_mm * mat.uts_mpa * (ldr - 0.7) / 1000.0)

    # Blankholder force: F_bh = p_bh * (pi / 4) * (D_blank^2 - (d + 2*t)^2)
    outer_die_d = d_mm + 2.0 * t_mm
    bh_area_mm2 = max(0.0, 0.25 * math.pi * (d_blank_mm * d_blank_mm - outer_die_d * outer_die_d))
    f_bh_kn = (mat.blankholder_pressure_mpa * bh_area_mm2) / 1000.0

    f_total_kn = f_draw_kn + f_bh_kn
    f_total_tonnes = f_total_kn / _KN_PER_METRIC_TON

    return DeepDrawResult(
        material=mat.name,
        cup_diameter_mm=d_mm,
        cup_height_mm=h_mm,
        thickness_mm=t_mm,
        corner_radius_mm=r_mm,
        blank_diameter_mm=d_blank_mm,
        limiting_drawing_ratio=ldr,
        needs_redraw=needs_redraw,
        redraw_warning=redraw_warning,
        drawing_force_kn=f_draw_kn,
        blankholder_force_kn=f_bh_kn,
        total_press_force_kn=f_total_kn,
        total_press_tonnes=f_total_tonnes,
    )
