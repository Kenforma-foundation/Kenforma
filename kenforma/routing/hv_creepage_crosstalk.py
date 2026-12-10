"""Routing v6: High-Voltage Creepage/Clearance (IEC 60664-1) & Harness EMI Crosstalk.

Pure Python (zero OCC, PyQt6, or OpenGL imports at module load time) providing:
- :class:`HVInsulationResult` & :func:`analyze_iec60664_insulation`:
  IEC 60664-1 impulse withstand clearance with altitude correction
  (2000–5000 m), RMS working-voltage creepage across Pollution Degrees
  PD1–PD3 & Material Groups I/II/IIIa/IIIb (CTI), basic vs. reinforced
  insulation, and optional actual-geometry compliance audit.
- :class:`HarnessCrosstalkResult` & :func:`analyze_harness_crosstalk`:
  Paul transmission-line capacitive & inductive near-end (NEXT) / far-end
  (FEXT) crosstalk coupling (dB & peak induced noise voltage) between parallel
  harness wires over a ground plane vs. spacing, height, and rise time.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

from kenforma.units import mm

_MU_0 = 4.0 * math.pi * 1e-7
_C_LIGHT = 299_792_458.0

# IEC 60664-1 Table F.2 inhomogeneous-field impulse clearance (kV -> mm)
_IMPULSE_CLEARANCE_TABLE: tuple[tuple[float, float], ...] = (
    (0.33, 0.01),
    (0.50, 0.04),
    (0.80, 0.10),
    (1.50, 0.50),
    (2.50, 1.50),
    (4.00, 3.00),
    (6.00, 5.50),
    (8.00, 8.00),
    (12.0, 14.0),
)

# IEC 60664-1 Table A.2 altitude multiplication factors (m -> factor)
_ALTITUDE_FACTOR_TABLE: tuple[tuple[float, float], ...] = (
    (2000.0, 1.00),
    (3000.0, 1.14),
    (4000.0, 1.29),
    (5000.0, 1.48),
)

# IEC 60664-1 Table F.4 base creepage (V_rms -> mm) for PD2 Material Group I
_CREEPAGE_BASE_PD2_GI: tuple[tuple[float, float], ...] = (
    (10.0, 0.04),
    (25.0, 0.06),
    (50.0, 0.60),
    (100.0, 0.71),
    (160.0, 0.80),
    (250.0, 1.25),
    (400.0, 2.00),
    (630.0, 3.20),
    (1000.0, 5.00),
    (1600.0, 8.00),
    (2500.0, 12.5),
    (4000.0, 20.0),
    (6300.0, 32.0),
    (10000.0, 50.0),
)

_MATERIAL_GROUP_MULT: dict[str, float] = {
    'I': 1.00,     # CTI >= 600
    'II': 1.40,    # 400 <= CTI < 600
    'IIIa': 2.00,  # 175 <= CTI < 400
    'IIIb': 2.00,  # 100 <= CTI < 175
}

_POLLUTION_DEGREE_MULT: dict[int, float] = {
    1: 0.40,
    2: 1.00,
    3: 1.60,
}


def _interp_table(table: Sequence[tuple[float, float]], x: float) -> float:
    if x <= table[0][0]:
        return table[0][1]
    if x >= table[-1][0]:
        # Linear extrapolation from last segment
        x0, y0 = table[-2]
        x1, y1 = table[-1]
        return y1 + (y1 - y0) * ((x - x1) / (x1 - x0))
    for (x0, y0), (x1, y1) in zip(table[:-1], table[1:]):
        if x0 <= x <= x1:
            t = (x - x0) / (x1 - x0)
            return y0 + t * (y1 - y0)
    return table[-1][1]


def _require_length_mm(value: Any, name: str) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} must be a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must have length dimensionality, got {value!r}.') from exc
    if not math.isfinite(val_mm) or val_mm <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val_mm!r} mm.')
    return val_mm


def _require_positive_float(value: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f'{name} must be a number, got {type(value).__name__}.')
    val = float(value)
    if not math.isfinite(val):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if val < 0.0:
            raise ValueError(f'{name} must be >= 0, got {val!r}.')
    elif val <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val!r}.')
    return val


@dataclass(frozen=True)
class HVInsulationResult:
    """IEC 60664-1 clearance, creepage, altitude correction, and compliance audit."""

    working_voltage_rms: float
    impulse_voltage_kv: float
    pollution_degree: int
    material_group: str
    altitude_m: float
    insulation_type: str
    altitude_factor: float
    min_clearance_mm: float
    min_creepage_mm: float
    actual_clearance_mm: float | None
    actual_creepage_mm: float | None
    clearance_ok: bool | None
    creepage_ok: bool | None
    compliant: bool | None
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out['warnings'] = list(self.warnings)
        return out


def analyze_iec60664_insulation(
    working_voltage_rms: float,
    impulse_voltage_kv: float,
    *,
    pollution_degree: int = 2,
    material_group: str = 'II',
    altitude_m: float = 2000.0,
    insulation_type: str = 'basic',
    actual_clearance: Any = None,
    actual_creepage: Any = None,
) -> HVInsulationResult:
    """Compute IEC 60664-1 minimum clearance & creepage with altitude derating."""
    v_rms = _require_positive_float(working_voltage_rms, 'working_voltage_rms')
    v_imp = _require_positive_float(impulse_voltage_kv, 'impulse_voltage_kv')
    alt = _require_positive_float(altitude_m, 'altitude_m', allow_zero=True)
    if alt > 5000.0:
        raise ValueError(f'altitude_m ({alt} m) exceeds IEC 60664-1 Table A.2 ceiling (5000 m).')

    if isinstance(pollution_degree, bool) or pollution_degree not in _POLLUTION_DEGREE_MULT:
        raise ValueError(f'pollution_degree must be 1, 2, or 3, got {pollution_degree!r}.')

    mg_raw = str(material_group).strip()
    mg_lookup = {k.lower(): k for k in _MATERIAL_GROUP_MULT}
    if mg_raw.lower() not in mg_lookup:
        raise ValueError(
            f'material_group must be one of {tuple(_MATERIAL_GROUP_MULT)}, got {material_group!r}.'
        )
    mg = mg_lookup[mg_raw.lower()]

    ins = str(insulation_type).strip().lower()
    if ins not in ('basic', 'reinforced'):
        raise ValueError(f"insulation_type must be 'basic' or 'reinforced', got {insulation_type!r}.")
    ins_mult = 2.0 if ins == 'reinforced' else 1.0

    alt_factor = 1.0 if alt <= 2000.0 else _interp_table(_ALTITUDE_FACTOR_TABLE, alt)
    base_clr = _interp_table(_IMPULSE_CLEARANCE_TABLE, v_imp)
    min_clr = base_clr * alt_factor * ins_mult

    base_crp = _interp_table(_CREEPAGE_BASE_PD2_GI, v_rms)
    scaled_crp = base_crp * _POLLUTION_DEGREE_MULT[pollution_degree] * _MATERIAL_GROUP_MULT[mg] * ins_mult
    # IEC 60664-1: creepage distance may never be less than required clearance
    min_crp = max(scaled_crp, min_clr)

    act_clr = _require_length_mm(actual_clearance, 'actual_clearance') if actual_clearance is not None else None
    act_crp = _require_length_mm(actual_creepage, 'actual_creepage') if actual_creepage is not None else None

    clr_ok = (act_clr >= min_clr) if act_clr is not None else None
    crp_ok = (act_crp >= min_crp) if act_crp is not None else None
    if clr_ok is None and crp_ok is None:
        compliant = None
    else:
        compliant = (clr_ok is not False) and (crp_ok is not False)

    warnings_list: list[str] = []
    if clr_ok is False:
        warnings_list.append(
            f'Actual clearance {act_clr:.2f} mm is below IEC 60664-1 minimum {min_clr:.2f} mm.'
        )
    if crp_ok is False:
        warnings_list.append(
            f'Actual creepage {act_crp:.2f} mm is below IEC 60664-1 minimum {min_crp:.2f} mm.'
        )

    return HVInsulationResult(
        working_voltage_rms=v_rms,
        impulse_voltage_kv=v_imp,
        pollution_degree=pollution_degree,
        material_group=mg,
        altitude_m=alt,
        insulation_type=ins,
        altitude_factor=alt_factor,
        min_clearance_mm=min_clr,
        min_creepage_mm=min_crp,
        actual_clearance_mm=act_clr,
        actual_creepage_mm=act_crp,
        clearance_ok=clr_ok,
        creepage_ok=crp_ok,
        compliant=compliant,
        warnings=tuple(warnings_list),
    )


@dataclass(frozen=True)
class HarnessCrosstalkResult:
    """Parallel harness wire-over-ground capacitive & inductive EMI crosstalk."""

    wire_diameter_mm: float
    wire_spacing_mm: float
    height_above_ground_mm: float
    coupled_length_mm: float
    self_inductance_nh_m: float
    mutual_inductance_nh_m: float
    self_capacitance_pf_m: float
    mutual_capacitance_pf_m: float
    inductive_coupling_kl: float
    capacitive_coupling_kc: float
    next_peak_v: float
    fext_peak_v: float
    next_coupling_db: float
    fext_coupling_db: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_harness_crosstalk(
    wire_diameter: Any,
    wire_spacing: Any,
    height_above_ground: Any,
    coupled_length: Any,
    aggressor_voltage_v: float,
    rise_time_ns: float,
    *,
    source_impedance_ohm: float = 50.0,
    load_impedance_ohm: float = 50.0,
    relative_permittivity: float = 2.5,
    shield_attenuation_db: float = 0.0,
) -> HarnessCrosstalkResult:
    """Compute near-end (NEXT) & far-end (FEXT) crosstalk between parallel harness wires."""
    d_m = _require_length_mm(wire_diameter, 'wire_diameter') * 1e-3
    s_m = _require_length_mm(wire_spacing, 'wire_spacing') * 1e-3
    h_m = _require_length_mm(height_above_ground, 'height_above_ground') * 1e-3
    l_m = _require_length_mm(coupled_length, 'coupled_length') * 1e-3

    if s_m <= d_m:
        raise ValueError(f'wire_spacing ({s_m * 1e3:.3f} mm) must exceed wire_diameter ({d_m * 1e3:.3f} mm).')
    if h_m <= 0.5 * d_m:
        raise ValueError(
            f'height_above_ground ({h_m * 1e3:.3f} mm) must exceed wire radius ({0.5 * d_m * 1e3:.3f} mm).'
        )

    v_agg = _require_positive_float(aggressor_voltage_v, 'aggressor_voltage_v')
    tr_s = _require_positive_float(rise_time_ns, 'rise_time_ns') * 1e-9
    z_s = _require_positive_float(source_impedance_ohm, 'source_impedance_ohm')
    z_l = _require_positive_float(load_impedance_ohm, 'load_impedance_ohm')
    eps_r = _require_positive_float(relative_permittivity, 'relative_permittivity')
    shield_db = _require_positive_float(shield_attenuation_db, 'shield_attenuation_db', allow_zero=True)

    # Paul's per-unit-length inductance matrix for twin wires over a ground plane
    l_self = (_MU_0 / (2.0 * math.pi)) * math.log((4.0 * h_m) / d_m)
    l_mut = (_MU_0 / (4.0 * math.pi)) * math.log(1.0 + ((2.0 * h_m) / s_m) ** 2)

    # Capacitance matrix C = (eps_r / c^2) * L^{-1}
    det_l = l_self * l_self - l_mut * l_mut
    scale_c = eps_r / (_C_LIGHT * _C_LIGHT)
    c_self = scale_c * (l_self / det_l)
    c_mut = scale_c * (l_mut / det_l)

    k_l = l_mut / l_self
    k_c = c_mut / c_self

    # Electrically short vs long line saturation
    v_prop = _C_LIGHT / math.sqrt(eps_r)
    tau_prop = l_m / v_prop
    z_parallel = (z_s * z_l) / (z_s + z_l)
    # Inductive + capacitive NEXT and FEXT (Paul Ch. 9)
    # Near-end: inductive and capacitive contributions add; saturates at 2*tau_prop >= t_r
    dv_dt = v_agg / tr_s
    t_eff = min(tr_s, 2.0 * tau_prop)
    slew_scale = t_eff / tr_s  # == 1.0 when electrically long, 2*tau/t_r when short

    v_next_ind = (z_s / (z_s + z_l)) * (l_mut * l_m / (z_s + z_l)) * dv_dt
    v_next_cap = z_parallel * (c_mut * l_m) * dv_dt
    # Cap electrically long saturation at standard saturated NEXT = 0.25*(k_L + k_C)*V_agg
    v_next_sat = 0.25 * (k_l + k_c) * v_agg
    v_next_raw = min(v_next_ind + v_next_cap, v_next_sat) if slew_scale >= 1.0 else min(v_next_ind + v_next_cap, v_next_sat * slew_scale)

    # Far-end: proportional to length / rise_time (inductive - capacitive in homogeneous;
    # in inhomogeneous jacketed harness we use conservative 0.5 * |k_L - 0.85*k_C| * (tau/tr) * V_agg)
    fext_coeff = 0.5 * abs(k_l - 0.85 * k_c) * (tau_prop / tr_s)
    v_fext_raw = min(0.5 * v_agg, fext_coeff * v_agg)

    shield_lin = 10.0 ** (-shield_db / 20.0)
    v_next = v_next_raw * shield_lin
    v_fext = v_fext_raw * shield_lin

    next_db = 20.0 * math.log10(max(v_next / v_agg, 1e-12))
    fext_db = 20.0 * math.log10(max(v_fext / v_agg, 1e-12))

    return HarnessCrosstalkResult(
        wire_diameter_mm=d_m * 1e3,
        wire_spacing_mm=s_m * 1e3,
        height_above_ground_mm=h_m * 1e3,
        coupled_length_mm=l_m * 1e3,
        self_inductance_nh_m=l_self * 1e9,
        mutual_inductance_nh_m=l_mut * 1e9,
        self_capacitance_pf_m=c_self * 1e12,
        mutual_capacitance_pf_m=c_mut * 1e12,
        inductive_coupling_kl=k_l,
        capacitive_coupling_kc=k_c,
        next_peak_v=v_next,
        fext_peak_v=v_fext,
        next_coupling_db=next_db,
        fext_coupling_db=fext_db,
    )
