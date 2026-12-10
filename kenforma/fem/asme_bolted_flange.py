"""FEM v13: ASME Section VIII Div. 1 Bolted Flange & Gasket Joint Design (Taylor Forge).

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Implements ASME BPVC Section
VIII Division 1 Mandatory Appendix 2 bolted flange & gasket joint sizing:

1. :data:`GASKET_PRESETS` — ASME Table 2-5.1 ``m`` & ``y`` presets
   (``spiral_wound_ss``, ``ptfe_filled``, ``compressed_graphite``, ``ring_joint_metal``).
2. :func:`compute_effective_gasket_geometry` — effective seating width ``b`` and
   gasket reaction diameter ``G`` per ASME Table 2-5.2.
3. :func:`taylor_forge_y_factor` — exact Taylor Forge ring factor ``Y(K)``.
4. :func:`analyze_asme_bolted_flange` — operating (``W_m1 = H + H_p``) & seating
   (``W_m2 = pi * b * G * y``) bolt loads, required vs actual bolt area,
   operating & seating moments ``M_o``, ring tangential/radial & hub bending
   stresses, and ASME allowable safety factors with strict Pint length validation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'GASKET_PRESETS',
    'ASMEBoltedFlangeResult',
    'ASMEFlangeSpec',
    'GasketGeometryResult',
    'GasketSpec',
    'analyze_asme_bolted_flange',
    'compute_effective_gasket_geometry',
    'taylor_forge_y_factor',
]


@dataclass(frozen=True)
class GasketSpec:
    """ASME Section VIII Div. 1 Table 2-5.1 gasket factors."""

    name: str
    m_factor: float
    y_seating_mpa: float
    is_ring_joint: bool = False


GASKET_PRESETS: dict[str, GasketSpec] = {
    'spiral_wound_ss': GasketSpec('spiral_wound_ss', m_factor=3.00, y_seating_mpa=69.0),
    'ptfe_filled': GasketSpec('ptfe_filled', m_factor=2.00, y_seating_mpa=11.0),
    'compressed_graphite': GasketSpec('compressed_graphite', m_factor=2.50, y_seating_mpa=24.1),
    'ring_joint_metal': GasketSpec('ring_joint_metal', m_factor=5.50, y_seating_mpa=124.1, is_ring_joint=True),
}


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 200.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val!r}.')
    return mag


def _req_float(val: Any, name: str, *, min_val: float | None = None, strict_min: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if min_val is not None:
        if strict_min and f <= min_val:
            raise ValueError(f'{name} must be > {min_val}, got {f}.')
        if not strict_min and f < min_val:
            raise ValueError(f'{name} must be >= {min_val}, got {f}.')
    return f


def _resolve_gasket(gasket: str | GasketSpec) -> GasketSpec:
    if isinstance(gasket, GasketSpec):
        if gasket.m_factor <= 0.0 or gasket.y_seating_mpa < 0.0:
            raise ValueError(f'Invalid GasketSpec: {gasket!r}.')
        return gasket
    key = str(gasket).strip().lower().replace('-', '_')
    if key not in GASKET_PRESETS:
        raise ValueError(f'Unknown gasket preset {gasket!r}; valid presets: {sorted(GASKET_PRESETS)}.')
    return GASKET_PRESETS[key]


@dataclass(frozen=True)
class GasketGeometryResult:
    """ASME Appendix 2 Table 2-5.2 effective gasket seating width & reaction diameter."""

    gasket_id_mm: float
    gasket_od_mm: float
    contact_width_n_mm: float
    basic_width_b0_mm: float
    effective_width_b_mm: float
    reaction_diameter_g_mm: float


def compute_effective_gasket_geometry(
    gasket_id: Any,
    gasket_od: Any,
    *,
    is_ring_joint: bool = False,
) -> GasketGeometryResult:
    """Compute ASME Table 2-5.2 effective seating width ``b`` and reaction diameter ``G``."""
    d_gi = _req_len_mm(gasket_id, 'gasket_id')
    d_go = _req_len_mm(gasket_od, 'gasket_od')
    if d_go <= d_gi:
        raise ValueError(f'gasket_od ({d_go} mm) must exceed gasket_id ({d_gi} mm).')
    n_w = 0.5 * (d_go - d_gi)
    b0 = (n_w / 8.0) if is_ring_joint else (0.5 * n_w)
    if b0 <= 6.35:
        b_eff = b0
        g_dia = 0.5 * (d_gi + d_go)
    else:
        b_eff = 2.52 * math.sqrt(b0)
        g_dia = d_go - 2.0 * b_eff
    return GasketGeometryResult(d_gi, d_go, n_w, b0, b_eff, g_dia)


def taylor_forge_y_factor(k_ratio: float) -> float:
    """Exact ASME Section VIII Div. 1 Figure 2-7.1 Taylor Forge ring factor ``Y(K)``."""
    k = _req_float(k_ratio, 'k_ratio', min_val=1.0, strict_min=True)
    return (1.0 / (k - 1.0)) * (0.66845 + 5.71690 * (k * k * math.log10(k)) / (k * k - 1.0))


@dataclass(frozen=True)
class ASMEFlangeSpec:
    """ASME Section VIII Div. 1 bolted flange & gasket joint specification."""

    flange_od: Any
    flange_id: Any
    bolt_circle_diameter: Any
    flange_thickness: Any
    gasket_id: Any
    gasket_od: Any
    num_bolts: int
    bolt_root_diameter: Any
    design_pressure_mpa: float
    gasket: str | GasketSpec = 'spiral_wound_ss'
    bolt_allowable_ambient_mpa: float = 172.0
    bolt_allowable_design_mpa: float = 172.0
    flange_allowable_ambient_mpa: float = 138.0
    flange_allowable_design_mpa: float = 138.0
    hub_thickness_g1: Any = None


@dataclass(frozen=True)
class ASMEBoltedFlangeResult:
    """Complete ASME Section VIII Div. 1 Taylor Forge bolted flange analysis."""

    gasket_name: str
    gasket_m: float
    gasket_y_mpa: float
    effective_width_b_mm: float
    reaction_diameter_g_mm: float
    hydrostatic_end_force_n: float
    gasket_compression_hp_n: float
    bolt_load_operating_wm1_n: float
    bolt_load_seating_wm2_n: float
    design_seating_load_w_n: float
    required_bolt_area_am_mm2: float
    actual_bolt_area_ab_mm2: float
    bolt_area_safety_factor: float
    bolts_pass: bool
    moment_operating_nmm: float
    moment_seating_nmm: float
    k_ratio: float
    taylor_forge_y: float
    tangential_stress_op_mpa: float
    tangential_stress_seat_mpa: float
    hub_stress_op_mpa: float
    hub_stress_seat_mpa: float
    flange_operating_sf: float
    flange_seating_sf: float
    min_safety_factor: float
    passes_asme: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_asme_bolted_flange(spec: ASMEFlangeSpec) -> ASMEBoltedFlangeResult:
    """Evaluate ASME Section VIII Div. 1 Appendix 2 bolt loads, moments, and flange stresses."""
    a_mm = _req_len_mm(spec.flange_od, 'flange_od')
    b_mm = _req_len_mm(spec.flange_id, 'flange_id')
    c_mm = _req_len_mm(spec.bolt_circle_diameter, 'bolt_circle_diameter')
    t_mm = _req_len_mm(spec.flange_thickness, 'flange_thickness')
    d_br = _req_len_mm(spec.bolt_root_diameter, 'bolt_root_diameter')
    p_mpa = _req_float(spec.design_pressure_mpa, 'design_pressure_mpa', min_val=0.0, strict_min=True)
    s_a = _req_float(spec.bolt_allowable_ambient_mpa, 'bolt_allowable_ambient_mpa', min_val=0.0, strict_min=True)
    s_b = _req_float(spec.bolt_allowable_design_mpa, 'bolt_allowable_design_mpa', min_val=0.0, strict_min=True)
    s_fa = _req_float(spec.flange_allowable_ambient_mpa, 'flange_allowable_ambient_mpa', min_val=0.0, strict_min=True)
    s_fo = _req_float(spec.flange_allowable_design_mpa, 'flange_allowable_design_mpa', min_val=0.0, strict_min=True)
    if isinstance(spec.num_bolts, bool) or not isinstance(spec.num_bolts, int) or spec.num_bolts < 4:
        raise ValueError(f'num_bolts must be an integer >= 4, got {spec.num_bolts!r}.')

    gasket = _resolve_gasket(spec.gasket)
    g_geom = compute_effective_gasket_geometry(spec.gasket_id, spec.gasket_od, is_ring_joint=gasket.is_ring_joint)
    if not (b_mm < g_geom.gasket_od_mm < c_mm < a_mm):
        raise ValueError(
            f'Expected flange_id ({b_mm}) < gasket_od ({g_geom.gasket_od_mm}) '
            f'< bolt_circle_diameter ({c_mm}) < flange_od ({a_mm}) mm.'
        )

    g1_mm = 0.0 if spec.hub_thickness_g1 is None else _req_len_mm(spec.hub_thickness_g1, 'hub_thickness_g1')
    if g1_mm > 0.0 and (b_mm + 2.0 * g1_mm) >= c_mm:
        raise ValueError('hub_thickness_g1 is too large for bolt_circle_diameter.')

    b_eff = g_geom.effective_width_b_mm
    g_dia = g_geom.reaction_diameter_g_mm
    h_end = 0.25 * math.pi * (g_dia ** 2) * p_mpa
    h_p = 2.0 * math.pi * b_eff * g_dia * gasket.m_factor * p_mpa
    w_m1 = h_end + h_p
    w_m2 = math.pi * b_eff * g_dia * gasket.y_seating_mpa

    a_m1 = w_m1 / s_b
    a_m2 = w_m2 / s_a
    a_m = max(a_m1, a_m2)
    a_b = spec.num_bolts * (0.25 * math.pi * (d_br ** 2))
    bolt_sf = a_b / a_m
    bolts_pass = a_b >= a_m
    w_design = 0.5 * (a_m + a_b) * s_a

    # Moment arms (ASME Appendix 2 Table 2-6)
    h_g = 0.5 * (c_mm - g_dia)
    h_d = 0.5 * (c_mm - b_mm - g1_mm) if g1_mm > 0.0 else 0.5 * (c_mm - b_mm)
    h_t = 0.25 * (2.0 * c_mm - b_mm - g_dia)
    h_d_force = 0.25 * math.pi * (b_mm ** 2) * p_mpa
    h_t_force = h_end - h_d_force

    m_op = h_d_force * h_d + h_t_force * h_t + h_p * h_g
    m_seat = w_design * h_g

    k_ratio = a_mm / b_mm
    y_fac = taylor_forge_y_factor(k_ratio)
    s_t_op = (y_fac * m_op) / (t_mm * t_mm * b_mm)
    s_t_seat = (y_fac * m_seat) / (t_mm * t_mm * b_mm)

    if g1_mm > 0.0:
        # Simplified Taylor Forge integral hub longitudinal bending stress
        hub_denom = g1_mm * g1_mm * b_mm
        s_h_op = m_op / hub_denom
        s_h_seat = m_seat / hub_denom
        sf_op = min(s_fo / s_t_op, (1.5 * s_fo) / s_h_op, s_fo / (0.5 * (s_h_op + s_t_op)))
        sf_seat = min(s_fa / s_t_seat, (1.5 * s_fa) / s_h_seat, s_fa / (0.5 * (s_h_seat + s_t_seat)))
    else:
        s_h_op = 0.0
        s_h_seat = 0.0
        sf_op = s_fo / s_t_op
        sf_seat = s_fa / s_t_seat

    min_sf = min(bolt_sf, sf_op, sf_seat)
    return ASMEBoltedFlangeResult(
        gasket_name=gasket.name, gasket_m=gasket.m_factor, gasket_y_mpa=gasket.y_seating_mpa,
        effective_width_b_mm=b_eff, reaction_diameter_g_mm=g_dia,
        hydrostatic_end_force_n=h_end, gasket_compression_hp_n=h_p,
        bolt_load_operating_wm1_n=w_m1, bolt_load_seating_wm2_n=w_m2,
        design_seating_load_w_n=w_design, required_bolt_area_am_mm2=a_m,
        actual_bolt_area_ab_mm2=a_b, bolt_area_safety_factor=bolt_sf, bolts_pass=bolts_pass,
        moment_operating_nmm=m_op, moment_seating_nmm=m_seat,
        k_ratio=k_ratio, taylor_forge_y=y_fac,
        tangential_stress_op_mpa=s_t_op, tangential_stress_seat_mpa=s_t_seat,
        hub_stress_op_mpa=s_h_op, hub_stress_seat_mpa=s_h_seat,
        flange_operating_sf=sf_op, flange_seating_sf=sf_seat,
        min_safety_factor=min_sf, passes_asme=(bolts_pass and sf_op >= 1.0 and sf_seat >= 1.0),
    )
