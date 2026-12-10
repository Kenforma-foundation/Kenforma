"""Pure-Python + NumPy Euler-Bernoulli beam bending & column buckling engine (zero OCC/Qt).

Provides:
1. :class:`CrossSectionProperties` and Pint-validated builders
   (:func:`rect_section`, :func:`hollow_rect_section`, :func:`circular_section`,
   :func:`tube_section`, :func:`i_beam_section`).
2. :class:`BeamAnalysisResult` and :func:`analyze_beam` — exact analytical shear,
   bending moment, bending stress, and deflection profiles for cantilever and
   simply-supported beams under point or uniform distributed loads.
3. :class:`ColumnBucklingResult` and :func:`analyze_column_buckling` — Euler long
   and Johnson intermediate parabolic column buckling with standard end conditions.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

_END_K_FACTORS: dict[str, float] = {
    'pinned_pinned': 1.0,
    'fixed_free': 2.0,
    'fixed_pinned': 0.7,
    'fixed_fixed': 0.5,
}


def _req_len_mm(val: Any, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 50.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val!r}')
    return mag


def _req_pos_float(val: Any, name: str) -> float:
    mag = float(val)
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}')
    return mag


@dataclass(frozen=True)
class CrossSectionProperties:
    """Beam/column cross-sectional geometric properties (mm-based)."""

    name: str
    area_mm2: float
    ixx_mm4: float
    iyy_mm4: float
    section_modulus_x_mm3: float
    section_modulus_y_mm3: float
    radius_of_gyration_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'area_mm2': round(self.area_mm2, 6),
            'ixx_mm4': round(self.ixx_mm4, 6),
            'iyy_mm4': round(self.iyy_mm4, 6),
            'section_modulus_x_mm3': round(self.section_modulus_x_mm3, 6),
            'section_modulus_y_mm3': round(self.section_modulus_y_mm3, 6),
            'radius_of_gyration_mm': round(self.radius_of_gyration_mm, 6),
        }


def rect_section(width: Any, height: Any) -> CrossSectionProperties:
    """Solid rectangular cross-section (bending about horizontal x-axis)."""
    b = _req_len_mm(width, 'width')
    h = _req_len_mm(height, 'height')
    area = b * h
    ixx = (b * h**3) / 12.0
    iyy = (h * b**3) / 12.0
    return CrossSectionProperties(
        name=f'rect_{b:g}x{h:g}',
        area_mm2=area,
        ixx_mm4=ixx,
        iyy_mm4=iyy,
        section_modulus_x_mm3=ixx / (0.5 * h),
        section_modulus_y_mm3=iyy / (0.5 * b),
        radius_of_gyration_mm=math.sqrt(min(ixx, iyy) / area),
    )


def hollow_rect_section(width: Any, height: Any, wall: Any) -> CrossSectionProperties:
    """Hollow rectangular box section with uniform wall thickness."""
    b = _req_len_mm(width, 'width')
    h = _req_len_mm(height, 'height')
    t = _req_len_mm(wall, 'wall')
    bi, hi = b - 2.0 * t, h - 2.0 * t
    if bi <= 0.0 or hi <= 0.0:
        raise ValueError(f'wall ({t} mm) is too thick for {b}x{h} mm box section.')
    area = b * h - bi * hi
    ixx = (b * h**3 - bi * hi**3) / 12.0
    iyy = (h * b**3 - hi * bi**3) / 12.0
    return CrossSectionProperties(
        name=f'hollow_rect_{b:g}x{h:g}x{t:g}',
        area_mm2=area,
        ixx_mm4=ixx,
        iyy_mm4=iyy,
        section_modulus_x_mm3=ixx / (0.5 * h),
        section_modulus_y_mm3=iyy / (0.5 * b),
        radius_of_gyration_mm=math.sqrt(min(ixx, iyy) / area),
    )


def circular_section(diameter: Any) -> CrossSectionProperties:
    """Solid circular cross-section."""
    d = _req_len_mm(diameter, 'diameter')
    area = 0.25 * math.pi * d**2
    i_val = (math.pi * d**4) / 64.0
    sx = i_val / (0.5 * d)
    return CrossSectionProperties(
        name=f'circle_d{d:g}',
        area_mm2=area,
        ixx_mm4=i_val,
        iyy_mm4=i_val,
        section_modulus_x_mm3=sx,
        section_modulus_y_mm3=sx,
        radius_of_gyration_mm=math.sqrt(i_val / area),
    )


def tube_section(outer_dia: Any, wall: Any) -> CrossSectionProperties:
    """Hollow circular tube cross-section."""
    do = _req_len_mm(outer_dia, 'outer_dia')
    t = _req_len_mm(wall, 'wall')
    di = do - 2.0 * t
    if di <= 0.0:
        raise ValueError(f'wall ({t} mm) must be < outer_dia / 2 ({0.5 * do} mm).')
    area = 0.25 * math.pi * (do**2 - di**2)
    i_val = (math.pi * (do**4 - di**4)) / 64.0
    sx = i_val / (0.5 * do)
    return CrossSectionProperties(
        name=f'tube_d{do:g}x{t:g}',
        area_mm2=area,
        ixx_mm4=i_val,
        iyy_mm4=i_val,
        section_modulus_x_mm3=sx,
        section_modulus_y_mm3=sx,
        radius_of_gyration_mm=math.sqrt(i_val / area),
    )


def i_beam_section(flange_width: Any, total_height: Any, flange_thick: Any, web_thick: Any) -> CrossSectionProperties:
    """Symmetric wide-flange I-beam section using exact parallel-axis theorem."""
    bf = _req_len_mm(flange_width, 'flange_width')
    h = _req_len_mm(total_height, 'total_height')
    tf = _req_len_mm(flange_thick, 'flange_thick')
    tw = _req_len_mm(web_thick, 'web_thick')
    hw = h - 2.0 * tf
    if hw <= 0.0:
        raise ValueError(f'flange_thick ({tf} mm) * 2 must be < total_height ({h} mm).')
    if tw >= bf:
        raise ValueError(f'web_thick ({tw} mm) must be < flange_width ({bf} mm).')

    area = 2.0 * bf * tf + tw * hw
    y_flange = 0.5 * (h - tf)
    ixx = (tw * hw**3) / 12.0 + 2.0 * ((bf * tf**3) / 12.0 + (bf * tf) * y_flange**2)
    iyy = 2.0 * ((tf * bf**3) / 12.0) + (hw * tw**3) / 12.0
    return CrossSectionProperties(
        name=f'ibeam_{bf:g}x{h:g}',
        area_mm2=area,
        ixx_mm4=ixx,
        iyy_mm4=iyy,
        section_modulus_x_mm3=ixx / (0.5 * h),
        section_modulus_y_mm3=iyy / (0.5 * bf),
        radius_of_gyration_mm=math.sqrt(min(ixx, iyy) / area),
    )


@dataclass(frozen=True)
class BeamAnalysisResult:
    """Euler-Bernoulli beam shear, bending moment, stress, and deflection summary."""

    support_type: str
    load_type: str
    span_mm: float
    load_n: float
    elastic_modulus_gpa: float
    section: CrossSectionProperties
    max_shear_n: float
    max_moment_nm: float
    max_bending_stress_mpa: float
    max_deflection_mm: float
    span_to_deflection_ratio: float
    x_mm: tuple[float, ...]
    shear_n: tuple[float, ...]
    moment_nm: tuple[float, ...]
    deflection_mm: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'support_type': self.support_type,
            'load_type': self.load_type,
            'span_mm': round(self.span_mm, 6),
            'load_n': round(self.load_n, 6),
            'elastic_modulus_gpa': round(self.elastic_modulus_gpa, 6),
            'section': self.section.to_dict(),
            'max_shear_n': round(self.max_shear_n, 6),
            'max_moment_nm': round(self.max_moment_nm, 6),
            'max_bending_stress_mpa': round(self.max_bending_stress_mpa, 6),
            'max_deflection_mm': round(self.max_deflection_mm, 6),
            'span_to_deflection_ratio': round(self.span_to_deflection_ratio, 3),
            'x_mm': [round(v, 6) for v in self.x_mm],
            'shear_n': [round(v, 6) for v in self.shear_n],
            'moment_nm': [round(v, 6) for v in self.moment_nm],
            'deflection_mm': [round(v, 6) for v in self.deflection_mm],
        }


def analyze_beam(
    span: Any,
    section: CrossSectionProperties,
    elastic_modulus_gpa: float,
    load_n: float,
    support_type: str = 'cantilever',
    load_type: str = 'point_end',
    n_stations: int = 21,
) -> BeamAnalysisResult:
    """Compute exact Euler-Bernoulli shear, moment, stress, and deflection."""
    if not isinstance(section, CrossSectionProperties):
        raise TypeError(f'section must be CrossSectionProperties, got {type(section).__name__}.')
    L = _req_len_mm(span, 'span')
    E_mpa = _req_pos_float(elastic_modulus_gpa, 'elastic_modulus_gpa') * 1000.0
    P = _req_pos_float(load_n, 'load_n')
    if not isinstance(n_stations, int) or isinstance(n_stations, bool) or n_stations < 2:
        raise ValueError(f'n_stations must be an integer >= 2, got {n_stations!r}')

    sup = str(support_type).strip().lower()
    lt = str(load_type).strip().lower()
    if sup not in ('cantilever', 'simply_supported'):
        raise ValueError(f"support_type must be 'cantilever' or 'simply_supported', got {support_type!r}")
    if lt not in ('point_end', 'point_center', 'uniform_udl'):
        raise ValueError(f"load_type must be 'point_end', 'point_center', or 'uniform_udl', got {load_type!r}")
    if sup == 'simply_supported' and lt == 'point_end':
        raise ValueError("load_type='point_end' is invalid for 'simply_supported' (load directly on end support).")

    EI = E_mpa * section.ixx_mm4
    x = np.linspace(0.0, L, n_stations, dtype=np.float64)

    if sup == 'cantilever' and lt == 'point_end':
        V = np.full_like(x, P)
        M_nmm = -P * (L - x)
        defl = (P * x**2 * (3.0 * L - x)) / (6.0 * EI)
        max_V, max_M_nmm, max_defl = P, P * L, (P * L**3) / (3.0 * EI)
    elif sup == 'cantilever' and lt == 'point_center':
        a = 0.5 * L
        V = np.where(x <= a, P, 0.0)
        M_nmm = np.where(x <= a, -P * (a - x), 0.0)
        defl = np.where(
            x <= a,
            (P * x**2 * (3.0 * a - x)) / (6.0 * EI),
            (P * a**2 * (3.0 * x - a)) / (6.0 * EI),
        )
        max_V, max_M_nmm, max_defl = P, P * a, (5.0 * P * L**3) / (48.0 * EI)
    elif sup == 'cantilever' and lt == 'uniform_udl':
        w = P / L
        V = w * (L - x)
        M_nmm = -0.5 * w * (L - x) ** 2
        defl = (w * x**2 * (6.0 * L**2 - 4.0 * L * x + x**2)) / (24.0 * EI)
        max_V, max_M_nmm, max_defl = P, 0.5 * P * L, (w * L**4) / (8.0 * EI)
    elif sup == 'simply_supported' and lt == 'point_center':
        half = 0.5 * L
        V = np.where(x < half, 0.5 * P, np.where(x > half, -0.5 * P, 0.0))
        M_nmm = 0.5 * P * np.minimum(x, L - x)
        xs = np.minimum(x, L - x)
        defl = (P * xs * (3.0 * L**2 - 4.0 * xs**2)) / (48.0 * EI)
        max_V, max_M_nmm, max_defl = 0.5 * P, 0.25 * P * L, (P * L**3) / (48.0 * EI)
    else:  # simply_supported + uniform_udl
        w = P / L
        V = w * (0.5 * L - x)
        M_nmm = 0.5 * w * x * (L - x)
        defl = (w * x * (L**3 - 2.0 * L * x**2 + x**3)) / (24.0 * EI)
        max_V, max_M_nmm, max_defl = 0.5 * P, (P * L) / 8.0, (5.0 * w * L**4) / (384.0 * EI)

    max_stress = max_M_nmm / section.section_modulus_x_mm3
    ratio = L / max_defl if max_defl > 0.0 else float('inf')

    return BeamAnalysisResult(
        support_type=sup,
        load_type=lt,
        span_mm=L,
        load_n=P,
        elastic_modulus_gpa=float(elastic_modulus_gpa),
        section=section,
        max_shear_n=float(max_V),
        max_moment_nm=float(max_M_nmm / 1000.0),
        max_bending_stress_mpa=float(max_stress),
        max_deflection_mm=float(max_defl),
        span_to_deflection_ratio=float(ratio),
        x_mm=tuple(float(v) for v in x),
        shear_n=tuple(float(v) for v in V),
        moment_nm=tuple(float(v / 1000.0) for v in M_nmm),
        deflection_mm=tuple(float(v) for v in defl),
    )


@dataclass(frozen=True)
class ColumnBucklingResult:
    """Euler / Johnson column buckling analysis report."""

    end_condition: str
    effective_length_factor_k: float
    length_mm: float
    slenderness_ratio: float
    transition_slenderness_cc: float
    regime: str
    critical_stress_mpa: float
    critical_load_n: float
    axial_load_n: float
    safety_factor: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'end_condition': self.end_condition,
            'effective_length_factor_k': round(self.effective_length_factor_k, 6),
            'length_mm': round(self.length_mm, 6),
            'slenderness_ratio': round(self.slenderness_ratio, 6),
            'transition_slenderness_cc': round(self.transition_slenderness_cc, 6),
            'regime': self.regime,
            'critical_stress_mpa': round(self.critical_stress_mpa, 6),
            'critical_load_n': round(self.critical_load_n, 6),
            'axial_load_n': round(self.axial_load_n, 6),
            'safety_factor': round(self.safety_factor, 6),
        }


def analyze_column_buckling(
    length: Any,
    section: CrossSectionProperties,
    elastic_modulus_gpa: float,
    yield_strength_mpa: float,
    axial_load_n: float,
    end_condition: str = 'pinned_pinned',
) -> ColumnBucklingResult:
    """Analyze column buckling using exact Euler (long) vs Johnson parabolic (intermediate) criteria."""
    if not isinstance(section, CrossSectionProperties):
        raise TypeError(f'section must be CrossSectionProperties, got {type(section).__name__}.')
    L = _req_len_mm(length, 'length')
    E_mpa = _req_pos_float(elastic_modulus_gpa, 'elastic_modulus_gpa') * 1000.0
    sy = _req_pos_float(yield_strength_mpa, 'yield_strength_mpa')
    P = _req_pos_float(axial_load_n, 'axial_load_n')

    ec = str(end_condition).strip().lower()
    if ec not in _END_K_FACTORS:
        raise ValueError(f'Unsupported end_condition {end_condition!r}. Valid: {sorted(_END_K_FACTORS)}.')

    K = _END_K_FACTORS[ec]
    sr = (K * L) / section.radius_of_gyration_mm
    cc = math.sqrt((2.0 * math.pi**2 * E_mpa) / sy)

    if sr >= cc:
        regime = 'euler'
        sigma_cr = (math.pi**2 * E_mpa) / (sr**2)
    else:
        regime = 'johnson'
        sigma_cr = sy * (1.0 - (sy * sr**2) / (4.0 * math.pi**2 * E_mpa))

    p_cr = sigma_cr * section.area_mm2
    return ColumnBucklingResult(
        end_condition=ec,
        effective_length_factor_k=K,
        length_mm=L,
        slenderness_ratio=sr,
        transition_slenderness_cc=cc,
        regime=regime,
        critical_stress_mpa=sigma_cr,
        critical_load_n=p_cr,
        axial_load_n=P,
        safety_factor=p_cr / P,
    )
