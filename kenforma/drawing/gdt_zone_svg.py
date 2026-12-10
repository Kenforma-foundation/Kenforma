"""Drawing Automation v3: ASME Y14.5 Virtual-Condition / Datum-Shift & SVG Overlay.

Pure-Python module (zero OCC, PyQt6, or OpenGL imports) providing:
1. :class:`FeatureOfSizeSpec` & :func:`evaluate_fos_compliance` — ASME Y14.5-2018
   Virtual Condition (``VC``), Resultant Condition (``RC``), ``MMC``/``LMC``/``RFS``
   bonus tolerance, ``MMB``/``LMB``/``RMB`` datum shift, and positional/profile
   tolerance-zone compliance audit with strict Pint length validation.
2. :func:`render_gdt_tolerance_zones_svg` — XML-valid SVG
   ``<g id="gdt-tolerance-zones">`` overlay renderer showing nominal hole/pin
   patterns, circular tolerance zones, VC/RC boundaries, and bonus-expanded zones.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
import math
from typing import Any, Sequence

from pint import Quantity

from kenforma.units import mm

__all__ = [
    'FeatureOfSizeSpec',
    'FOSComplianceResult',
    'HolePatternPoint',
    'PatternPointAudit',
    'PatternZoneAuditResult',
    'evaluate_fos_compliance',
    'render_gdt_tolerance_zones_svg',
]

VALID_FEATURE_TYPES = ('hole', 'pin')
VALID_MAT_MODIFIERS = ('MMC', 'LMC', 'RFS')
VALID_DATUM_MODIFIERS = ('MMB', 'LMB', 'RMB')


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False, allow_neg: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite, got {out!r}.')
    if not allow_neg and (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be {bound}, got {out!r}.')
    return out


def _req_pos_num(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


@dataclass(frozen=True)
class FeatureOfSizeSpec:
    """ASME Y14.5 Feature-of-Size specification with optional FOS datum reference."""

    name: str
    feature_type: str
    nominal_size: Any
    plus_tol: Any
    geom_tol: Any
    minus_tol: Any = None
    material_modifier: str = 'MMC'
    datum_size: Any = None
    datum_plus_tol: Any = None
    datum_minus_tol: Any = None
    datum_feature_type: str = 'hole'
    datum_modifier: str = 'RMB'
    datum_geom_tol: Any = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('name must be a non-empty string.')
        if self.feature_type not in VALID_FEATURE_TYPES:
            raise ValueError(f'feature_type must be one of {VALID_FEATURE_TYPES}, got {self.feature_type!r}.')
        nom = _req_len_mm(self.nominal_size, 'nominal_size')
        pt = _req_len_mm(self.plus_tol, 'plus_tol', allow_zero=True)
        mt = pt if self.minus_tol is None else _req_len_mm(self.minus_tol, 'minus_tol', allow_zero=True)
        if nom - mt <= 0.0:
            raise ValueError('Lower size limit must remain strictly positive.')
        _req_len_mm(self.geom_tol, 'geom_tol', allow_zero=True)
        if self.material_modifier not in VALID_MAT_MODIFIERS:
            raise ValueError(f'material_modifier must be one of {VALID_MAT_MODIFIERS}, got {self.material_modifier!r}.')
        if self.datum_feature_type not in VALID_FEATURE_TYPES:
            raise ValueError(f'datum_feature_type must be one of {VALID_FEATURE_TYPES}, got {self.datum_feature_type!r}.')
        if self.datum_modifier not in VALID_DATUM_MODIFIERS:
            raise ValueError(f'datum_modifier must be one of {VALID_DATUM_MODIFIERS}, got {self.datum_modifier!r}.')
        if self.datum_size is not None:
            d_nom = _req_len_mm(self.datum_size, 'datum_size')
            d_pt = 0.0 if self.datum_plus_tol is None else _req_len_mm(self.datum_plus_tol, 'datum_plus_tol', allow_zero=True)
            d_mt = d_pt if self.datum_minus_tol is None else _req_len_mm(self.datum_minus_tol, 'datum_minus_tol', allow_zero=True)
            if d_nom - d_mt <= 0.0:
                raise ValueError('Datum lower size limit must remain strictly positive.')
            if self.datum_geom_tol is not None:
                _req_len_mm(self.datum_geom_tol, 'datum_geom_tol', allow_zero=True)

    @property
    def nominal_size_mm(self) -> float:
        return _req_len_mm(self.nominal_size, 'nominal_size')

    @property
    def upper_limit_mm(self) -> float:
        return self.nominal_size_mm + _req_len_mm(self.plus_tol, 'plus_tol', allow_zero=True)

    @property
    def lower_limit_mm(self) -> float:
        mt = self.plus_tol if self.minus_tol is None else self.minus_tol
        return self.nominal_size_mm - _req_len_mm(mt, 'minus_tol', allow_zero=True)

    @property
    def geom_tol_mm(self) -> float:
        return _req_len_mm(self.geom_tol, 'geom_tol', allow_zero=True)

    @property
    def mmc_mm(self) -> float:
        return self.lower_limit_mm if self.feature_type == 'hole' else self.upper_limit_mm

    @property
    def lmc_mm(self) -> float:
        return self.upper_limit_mm if self.feature_type == 'hole' else self.lower_limit_mm

    @property
    def max_bonus_tol_mm(self) -> float:
        if self.material_modifier == 'RFS':
            return 0.0
        return abs(self.lmc_mm - self.mmc_mm)

    @property
    def virtual_condition_mm(self) -> float:
        t = self.geom_tol_mm
        if self.feature_type == 'hole':
            return (self.lmc_mm + t) if self.material_modifier == 'LMC' else (self.mmc_mm - t)
        return (self.lmc_mm - t) if self.material_modifier == 'LMC' else (self.mmc_mm + t)

    @property
    def resultant_condition_mm(self) -> float:
        t_tot = self.geom_tol_mm + self.max_bonus_tol_mm
        if self.feature_type == 'hole':
            return (self.mmc_mm - t_tot) if self.material_modifier == 'LMC' else (self.lmc_mm + t_tot)
        return (self.mmc_mm + t_tot) if self.material_modifier == 'LMC' else (self.lmc_mm - t_tot)

    def datum_shift_mm(self, datum_actual_size: Any = None) -> float:
        """Compute available MMB/LMB datum shift from datum departure."""
        if self.datum_modifier == 'RMB' or self.datum_size is None or datum_actual_size is None:
            return 0.0
        d_nom = _req_len_mm(self.datum_size, 'datum_size')
        d_pt = 0.0 if self.datum_plus_tol is None else _req_len_mm(self.datum_plus_tol, 'datum_plus_tol', allow_zero=True)
        d_mt = d_pt if self.datum_minus_tol is None else _req_len_mm(self.datum_minus_tol, 'datum_minus_tol', allow_zero=True)
        d_gt = 0.0 if self.datum_geom_tol is None else _req_len_mm(self.datum_geom_tol, 'datum_geom_tol', allow_zero=True)
        d_act = _req_len_mm(datum_actual_size, 'datum_actual_size')
        d_upper = d_nom + d_pt
        d_lower = d_nom - d_mt
        if self.datum_feature_type == 'hole':
            mmb = d_lower - d_gt
            lmb = d_upper + d_gt
            return max(0.0, (d_act - mmb) if self.datum_modifier == 'MMB' else (lmb - d_act))
        mmb = d_upper + d_gt
        lmb = d_lower - d_gt
        return max(0.0, (mmb - d_act) if self.datum_modifier == 'MMB' else (d_act - lmb))


@dataclass(frozen=True)
class FOSComplianceResult:
    """ASME Y14.5 virtual/resultant condition, bonus, datum shift, and compliance report."""

    feature_name: str
    feature_type: str
    material_modifier: str
    mmc_mm: float
    lmc_mm: float
    virtual_condition_mm: float
    resultant_condition_mm: float
    actual_size_mm: float
    actual_position_error_mm: float
    base_geom_tol_mm: float
    actual_bonus_mm: float
    datum_shift_mm: float
    allowable_zone_mm: float
    margin_mm: float
    size_ok: bool
    zone_ok: bool
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in self.__dict__.items()}


def evaluate_fos_compliance(
    spec: FeatureOfSizeSpec,
    actual_size: Any,
    actual_position_error: Any,
    *,
    datum_actual_size: Any = None,
) -> FOSComplianceResult:
    """Audit a measured Feature of Size against ASME Y14.5 size & positional zone."""
    if not isinstance(spec, FeatureOfSizeSpec):
        raise TypeError(f'spec must be FeatureOfSizeSpec, got {type(spec).__name__}.')
    act_sz = _req_len_mm(actual_size, 'actual_size')
    act_err = _req_len_mm(actual_position_error, 'actual_position_error', allow_zero=True)

    size_ok = (spec.lower_limit_mm - 1e-12) <= act_sz <= (spec.upper_limit_mm + 1e-12)
    if spec.material_modifier == 'MMC':
        bonus = max(0.0, (act_sz - spec.mmc_mm) if spec.feature_type == 'hole' else (spec.mmc_mm - act_sz))
    elif spec.material_modifier == 'LMC':
        bonus = max(0.0, (spec.lmc_mm - act_sz) if spec.feature_type == 'hole' else (act_sz - spec.lmc_mm))
    else:
        bonus = 0.0

    shift = spec.datum_shift_mm(datum_actual_size)
    allowable = spec.geom_tol_mm + bonus + shift
    margin = allowable - act_err
    zone_ok = margin >= -1e-12
    return FOSComplianceResult(
        feature_name=spec.name, feature_type=spec.feature_type,
        material_modifier=spec.material_modifier, mmc_mm=spec.mmc_mm, lmc_mm=spec.lmc_mm,
        virtual_condition_mm=spec.virtual_condition_mm,
        resultant_condition_mm=spec.resultant_condition_mm,
        actual_size_mm=act_sz, actual_position_error_mm=act_err,
        base_geom_tol_mm=spec.geom_tol_mm, actual_bonus_mm=bonus,
        datum_shift_mm=shift, allowable_zone_mm=allowable,
        margin_mm=margin, size_ok=size_ok, zone_ok=zone_ok,
        passed=bool(size_ok and zone_ok),
    )


@dataclass(frozen=True)
class HolePatternPoint:
    """One nominal + measured feature in a 2D hole or pin pattern."""

    label: str
    nominal_x: Any
    nominal_y: Any
    actual_size: Any
    measured_dx: Any = 0.0 * mm
    measured_dy: Any = 0.0 * mm


@dataclass(frozen=True)
class PatternPointAudit:
    """Per-feature pattern compliance result and coordinates."""

    label: str
    nominal_x_mm: float
    nominal_y_mm: float
    measured_dx_mm: float
    measured_dy_mm: float
    compliance: FOSComplianceResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'label': self.label,
            'nominal_x_mm': round(self.nominal_x_mm, 6),
            'nominal_y_mm': round(self.nominal_y_mm, 6),
            'measured_dx_mm': round(self.measured_dx_mm, 6),
            'measured_dy_mm': round(self.measured_dy_mm, 6),
            'compliance': self.compliance.to_dict(),
        }


@dataclass(frozen=True)
class PatternZoneAuditResult:
    """Pattern GD&T compliance summary and XML-valid SVG tolerance-zone overlay."""

    feature_name: str
    point_count: int
    passed_count: int
    all_passed: bool
    min_margin_mm: float
    zone_exaggeration: float
    points: tuple[PatternPointAudit, ...]
    svg_group: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'feature_name': self.feature_name,
            'point_count': self.point_count,
            'passed_count': self.passed_count,
            'all_passed': self.all_passed,
            'min_margin_mm': round(self.min_margin_mm, 6),
            'zone_exaggeration': round(self.zone_exaggeration, 4),
            'points': [p.to_dict() for p in self.points],
            'svg_group': self.svg_group,
        }


def render_gdt_tolerance_zones_svg(
    spec: FeatureOfSizeSpec,
    pattern_points: Sequence[HolePatternPoint],
    *,
    datum_actual_size: Any = None,
    zone_exaggeration: float = 10.0,
) -> PatternZoneAuditResult:
    """Audit a feature pattern and render an XML-valid ``<g id="gdt-tolerance-zones">`` SVG."""
    if not isinstance(spec, FeatureOfSizeSpec):
        raise TypeError(f'spec must be FeatureOfSizeSpec, got {type(spec).__name__}.')
    pts = list(pattern_points)
    if not pts or not all(isinstance(p, HolePatternPoint) for p in pts):
        raise ValueError('pattern_points must be a non-empty sequence of HolePatternPoint.')
    exag = _req_pos_num(zone_exaggeration, 'zone_exaggeration')

    audits: list[PatternPointAudit] = []
    lines: list[str] = [
        f'<g id="gdt-tolerance-zones" data-feature="{escape(spec.name)}" data-exaggeration="{exag:.2f}">'
    ]
    r_nom = 0.5 * spec.nominal_size_mm
    r_vc = max(0.05, 0.5 * spec.virtual_condition_mm)
    r_rc = max(0.05, 0.5 * spec.resultant_condition_mm)

    for p in pts:
        nx = _req_len_mm(p.nominal_x, 'nominal_x', allow_zero=True, allow_neg=True)
        ny = _req_len_mm(p.nominal_y, 'nominal_y', allow_zero=True, allow_neg=True)
        dx = _req_len_mm(p.measured_dx, 'measured_dx', allow_zero=True, allow_neg=True)
        dy = _req_len_mm(p.measured_dy, 'measured_dy', allow_zero=True, allow_neg=True)
        pos_err_mm = 2.0 * math.hypot(dx, dy)
        comp = evaluate_fos_compliance(
            spec, p.actual_size, pos_err_mm * mm, datum_actual_size=datum_actual_size
        )
        audits.append(PatternPointAudit(p.label, nx, ny, dx, dy, comp))

        r_base_zone = 0.5 * comp.base_geom_tol_mm * exag
        r_allow_zone = 0.5 * comp.allowable_zone_mm * exag
        mx = nx + dx * exag
        my = ny + dy * exag
        dot_color = '#1a7f37' if comp.passed else '#cf222e'
        lbl = escape(p.label)

        lines.append(f'  <g class="gdt-feature" data-label="{lbl}" data-passed="{str(comp.passed).lower()}">')
        lines.append(f'    <circle class="nominal-feature" cx="{nx:.3f}" cy="{ny:.3f}" r="{r_nom:.3f}" fill="none" stroke="#1f2328" stroke-width="0.35"/>')
        lines.append(f'    <circle class="vc-boundary" cx="{nx:.3f}" cy="{ny:.3f}" r="{r_vc:.3f}" fill="none" stroke="#8250df" stroke-width="0.25" stroke-dasharray="1.5,1.0"/>')
        lines.append(f'    <circle class="rc-boundary" cx="{nx:.3f}" cy="{ny:.3f}" r="{r_rc:.3f}" fill="none" stroke="#0969da" stroke-width="0.25" stroke-dasharray="0.8,0.8"/>')
        lines.append(f'    <circle class="base-tol-zone" cx="{nx:.3f}" cy="{ny:.3f}" r="{r_base_zone:.3f}" fill="none" stroke="#d29922" stroke-width="0.30"/>')
        lines.append(f'    <circle class="bonus-tol-zone" cx="{nx:.3f}" cy="{ny:.3f}" r="{r_allow_zone:.3f}" fill="none" stroke="#1a7f37" stroke-width="0.30" stroke-dasharray="1.0,0.6"/>')
        lines.append(f'    <circle class="measured-center" cx="{mx:.3f}" cy="{my:.3f}" r="0.45" fill="{dot_color}"/>')
        lines.append(f'    <text x="{nx + r_nom + 1.0:.3f}" y="{ny - 1.0:.3f}" font-size="3.0">{lbl}</text>')
        lines.append('  </g>')

    lines.append('</g>')
    passed_cnt = sum(1 for a in audits if a.compliance.passed)
    return PatternZoneAuditResult(
        feature_name=spec.name, point_count=len(audits), passed_count=passed_cnt,
        all_passed=(passed_cnt == len(audits)),
        min_margin_mm=min(a.compliance.margin_mm for a in audits),
        zone_exaggeration=exag, points=tuple(audits), svg_group='\n'.join(lines),
    )
