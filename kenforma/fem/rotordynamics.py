"""FEM v9: Rotor-Dynamics Campbell Diagram, Whirling Speeds & Unbalance Response.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Implements a 4-DOF gyroscopic
Jeffcott / Euler-Bernoulli-Timoshenko disk-shaft rotor model with:

1. :func:`build_rotor_mgk_matrices` — exact 4x4 real mass ``M``, skew-symmetric
   gyroscopic ``G``, and stiffness ``K`` matrices (plus complex 2x2 equivalents).
2. :func:`compute_campbell_diagram` — forward & backward whirl natural frequency
   sweep over RPM and exact 1X synchronous critical speed intersections.
3. :func:`compute_unbalance_response` — steady-state synchronous unbalance
   amplitude & phase curve across RPM.
4. :func:`analyze_rotordynamics` — complete API 617/610 separation margin audit.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

__all__ = [
    'CampbellDiagramResult',
    'RotorDynamicsResult',
    'RotorMGKMatrices',
    'RotorSpec',
    'UnbalanceResponseResult',
    'analyze_rotordynamics',
    'build_rotor_mgk_matrices',
    'compute_campbell_diagram',
    'compute_unbalance_response',
]


def _req_len_m(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 500.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('m').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0 m, got {mag}.')
    elif mag <= 0.0:
        raise ValueError(f'{name} must be > 0 m, got {mag}.')
    return mag


def _req_pos_float(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if f < 0.0:
            raise ValueError(f'{name} must be >= 0, got {f}.')
    elif f <= 0.0:
        raise ValueError(f'{name} must be > 0, got {f}.')
    return f


@dataclass(frozen=True)
class RotorSpec:
    """Parametric simply-supported disk-shaft rotor specification (Pint lengths)."""

    shaft_length: Any
    shaft_diameter: Any
    disk_outer_diameter: Any
    disk_thickness: Any
    disk_position: Any = None
    elastic_modulus_gpa: float = 207.0
    poisson_ratio: float = 0.30
    density_kg_m3: float = 7850.0
    bearing_stiffness_n_m: float = 1e9
    damping_ratio: float = 0.03
    eccentricity: Any = None
    operating_rpm: float = 3600.0
    include_shear_flexibility: bool = True


@dataclass(frozen=True)
class RotorMGKMatrices:
    """Real 4x4 and complex 2x2 gyroscopic rotor matrices in SI units."""

    m_4x4: np.ndarray
    g_4x4: np.ndarray
    k_4x4: np.ndarray
    m_c: np.ndarray
    g_c: np.ndarray
    k_c: np.ndarray
    disk_mass_kg: float
    shaft_eff_mass_kg: float
    diametral_inertia_kg_m2: float
    polar_inertia_kg_m2: float
    jeffcott_1st_rpm: float


@dataclass(frozen=True)
class CampbellDiagramResult:
    """Forward and backward whirl frequency sweep and 1X critical speeds."""

    rpms: tuple[float, ...]
    synchronous_1x_hz: tuple[float, ...]
    forward_whirl_hz: tuple[tuple[float, float], ...]
    backward_whirl_hz: tuple[tuple[float, float], ...]
    zero_speed_natural_hz: tuple[float, float]
    forward_critical_rpms: tuple[float, ...]
    backward_critical_rpms: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_points': len(self.rpms),
            'rpm_min': round(self.rpms[0], 3),
            'rpm_max': round(self.rpms[-1], 3),
            'zero_speed_natural_hz': [round(v, 4) for v in self.zero_speed_natural_hz],
            'forward_critical_rpms': [round(v, 3) for v in self.forward_critical_rpms],
            'backward_critical_rpms': [round(v, 3) for v in self.backward_critical_rpms],
        }


@dataclass(frozen=True)
class UnbalanceResponseResult:
    """Steady-state synchronous unbalance response amplitude (mm) & phase (deg)."""

    rpms: tuple[float, ...]
    amplitude_mm: tuple[float, ...]
    phase_deg: tuple[float, ...]
    peak_rpm: float
    peak_amplitude_mm: float
    eccentricity_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_points': len(self.rpms),
            'peak_rpm': round(self.peak_rpm, 3),
            'peak_amplitude_mm': round(self.peak_amplitude_mm, 6),
            'eccentricity_mm': round(self.eccentricity_mm, 6),
        }


@dataclass(frozen=True)
class RotorDynamicsResult:
    """Complete rotor-dynamics Campbell, unbalance, and API 617/610 audit."""

    operating_rpm: float
    jeffcott_1st_rpm: float
    campbell: CampbellDiagramResult
    unbalance: UnbalanceResponseResult
    nearest_critical_rpm: float
    separation_margin_pct: float
    api_617_compliant: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'operating_rpm': round(self.operating_rpm, 3),
            'jeffcott_1st_rpm': round(self.jeffcott_1st_rpm, 3),
            'nearest_critical_rpm': round(self.nearest_critical_rpm, 3),
            'separation_margin_pct': round(self.separation_margin_pct, 3),
            'api_617_compliant': self.api_617_compliant,
            'campbell': self.campbell.to_dict(),
            'unbalance': self.unbalance.to_dict(),
        }


def _extract_si(spec: RotorSpec) -> tuple[float, float, float, float, float, float, float, float, float, float, float, float]:
    l_m = _req_len_m(spec.shaft_length, 'shaft_length')
    d_s = _req_len_m(spec.shaft_diameter, 'shaft_diameter')
    d_d = _req_len_m(spec.disk_outer_diameter, 'disk_outer_diameter')
    h_d = _req_len_m(spec.disk_thickness, 'disk_thickness')
    a_m = 0.5 * l_m if spec.disk_position is None else _req_len_m(spec.disk_position, 'disk_position')
    if not (0.0 < a_m < l_m):
        raise ValueError(f'disk_position ({a_m} m) must be strictly inside (0, shaft_length={l_m} m).')
    if d_d <= d_s:
        raise ValueError(f'disk_outer_diameter ({d_d} m) must exceed shaft_diameter ({d_s} m).')
    e_pa = _req_pos_float(spec.elastic_modulus_gpa, 'elastic_modulus_gpa') * 1e9
    nu = _req_pos_float(spec.poisson_ratio, 'poisson_ratio', allow_zero=True)
    if nu >= 0.5:
        raise ValueError(f'poisson_ratio must be in [0, 0.5), got {nu}.')
    rho = _req_pos_float(spec.density_kg_m3, 'density_kg_m3')
    k_b = _req_pos_float(spec.bearing_stiffness_n_m, 'bearing_stiffness_n_m')
    zeta = _req_pos_float(spec.damping_ratio, 'damping_ratio', allow_zero=True)
    if zeta >= 1.0:
        raise ValueError(f'damping_ratio must be in [0, 1), got {zeta}.')
    ecc_m = 25e-6 if spec.eccentricity is None else _req_len_m(spec.eccentricity, 'eccentricity', allow_zero=True)
    op_rpm = _req_pos_float(spec.operating_rpm, 'operating_rpm')
    return l_m, d_s, d_d, h_d, a_m, e_pa, nu, rho, k_b, zeta, ecc_m, op_rpm


def build_rotor_mgk_matrices(spec: RotorSpec) -> RotorMGKMatrices:
    """Construct exact 4x4 real (M, G, K) and 2x2 complex rotor matrices."""
    l_m, d_s, d_d, h_d, a_m, e_pa, nu, rho, k_b, _, _, _ = _extract_si(spec)
    b_m = l_m - a_m
    r_s, r_d = 0.5 * d_s, 0.5 * d_d
    area_s = math.pi * r_s * r_s
    i_s = math.pi * (d_s ** 4) / 64.0
    g_shear = e_pa / (2.0 * (1.0 + nu))
    kappa = 6.0 * (1.0 + nu) / (7.0 + 6.0 * nu)

    f11 = (a_m * a_m * b_m * b_m) / (3.0 * e_pa * i_s * l_m) + (a_m * a_m + b_m * b_m) / (l_m * l_m * k_b)
    if spec.include_shear_flexibility:
        f11 += (a_m * b_m) / (kappa * g_shear * area_s * l_m)
    f12 = (a_m * b_m * (b_m - a_m)) / (3.0 * e_pa * i_s * l_m) + (b_m - a_m) / (l_m * l_m * k_b)
    f22 = (a_m ** 3 + b_m ** 3) / (3.0 * e_pa * i_s * l_m) + 2.0 / (l_m * l_m * k_b)
    k_c = np.linalg.inv(np.array([[f11, f12], [f12, f22]], dtype=float))

    m_disk = rho * math.pi * (r_d * r_d - r_s * r_s) * h_d
    m_shaft_eff = 0.4857 * rho * area_s * l_m
    m_tot = m_disk + m_shaft_eff
    i_p = 0.5 * m_disk * (r_d * r_d + r_s * r_s)
    i_d = 0.25 * m_disk * (r_d * r_d + r_s * r_s) + (m_disk * h_d * h_d) / 12.0

    m_c = np.array([[m_tot, 0.0], [0.0, i_d]], dtype=float)
    g_c = np.array([[0.0, 0.0], [0.0, i_p]], dtype=float)
    z2 = np.zeros((2, 2), dtype=float)
    m_4 = np.block([[m_c, z2], [z2, m_c]])
    k_4 = np.block([[k_c, z2], [z2, k_c]])
    g_4 = np.block([[z2, g_c], [-g_c, z2]])

    jeffcott_rad_s = math.sqrt(float(k_c[0, 0]) / m_tot)
    return RotorMGKMatrices(
        m_4x4=m_4, g_4x4=g_4, k_4x4=k_4, m_c=m_c, g_c=g_c, k_c=k_c,
        disk_mass_kg=m_disk, shaft_eff_mass_kg=m_shaft_eff,
        diametral_inertia_kg_m2=i_d, polar_inertia_kg_m2=i_p,
        jeffcott_1st_rpm=jeffcott_rad_s * 60.0 / (2.0 * math.pi),
    )


def _whirl_freqs_hz(mgk: RotorMGKMatrices, rpm: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """Solve complex 4x4 state-space eigenproblem; returns ((fw1, fw2), (bw1, bw2)) in Hz."""
    omega = rpm * (2.0 * math.pi / 60.0)
    m_inv = np.linalg.inv(mgk.m_c)
    z2 = np.zeros((2, 2), dtype=complex)
    i2 = np.eye(2, dtype=complex)
    a_mat = np.block([[z2, i2], [-m_inv @ mgk.k_c, 1j * omega * (m_inv @ mgk.g_c)]])
    eigs = np.linalg.eigvals(a_mat)
    imags = np.imag(eigs) / (2.0 * math.pi)
    fw = sorted(float(w) for w in imags if w >= 0.0)
    bw = sorted(float(-w) for w in imags if w < 0.0)
    return (fw[0], fw[1]), (bw[0], bw[1])


def _find_1x_crossings(mgk: RotorMGKMatrices, rpms: np.ndarray, branch_idx: int, is_forward: bool) -> list[float]:
    def _residual(rpm_val: float) -> float:
        fw, bw = _whirl_freqs_hz(mgk, rpm_val)
        freq = fw[branch_idx] if is_forward else bw[branch_idx]
        return freq - (rpm_val / 60.0)

    vals = [_residual(float(r)) for r in rpms]
    roots: list[float] = []
    for i in range(len(rpms) - 1):
        v0, v1 = vals[i], vals[i + 1]
        if v0 == 0.0:
            roots.append(float(rpms[i]))
        elif v0 * v1 < 0.0:
            lo, hi = float(rpms[i]), float(rpms[i + 1])
            f_lo = v0
            for _ in range(40):
                mid = 0.5 * (lo + hi)
                f_mid = _residual(mid)
                if f_lo * f_mid <= 0.0:
                    hi = mid
                else:
                    lo, f_lo = mid, f_mid
            roots.append(0.5 * (lo + hi))
    return roots


def compute_campbell_diagram(
    spec: RotorSpec,
    rpm_min: float = 0.0,
    rpm_max: float | None = None,
    n_points: int = 51,
) -> CampbellDiagramResult:
    """Compute forward/backward whirl Campbell diagram and 1X critical speeds."""
    mgk = build_rotor_mgk_matrices(spec)
    r_min = _req_pos_float(rpm_min, 'rpm_min', allow_zero=True)
    r_max = max(3.0 * mgk.jeffcott_1st_rpm, 2.0 * spec.operating_rpm) if rpm_max is None else _req_pos_float(rpm_max, 'rpm_max')
    if r_max <= r_min:
        raise ValueError(f'rpm_max ({r_max}) must exceed rpm_min ({r_min}).')
    if isinstance(n_points, bool) or not isinstance(n_points, int) or n_points < 5:
        raise ValueError(f'n_points must be an integer >= 5, got {n_points!r}.')

    rpm_arr = np.linspace(r_min, r_max, n_points)
    fw_list: list[tuple[float, float]] = []
    bw_list: list[tuple[float, float]] = []
    for r in rpm_arr:
        fw, bw = _whirl_freqs_hz(mgk, float(r))
        fw_list.append(fw)
        bw_list.append(bw)
    z_fw, _ = _whirl_freqs_hz(mgk, 0.0)

    fw_crit: list[float] = []
    bw_crit: list[float] = []
    for idx in (0, 1):
        fw_crit.extend(_find_1x_crossings(mgk, rpm_arr, idx, True))
        bw_crit.extend(_find_1x_crossings(mgk, rpm_arr, idx, False))

    return CampbellDiagramResult(
        rpms=tuple(float(r) for r in rpm_arr),
        synchronous_1x_hz=tuple(float(r) / 60.0 for r in rpm_arr),
        forward_whirl_hz=tuple(fw_list),
        backward_whirl_hz=tuple(bw_list),
        zero_speed_natural_hz=z_fw,
        forward_critical_rpms=tuple(sorted(fw_crit)),
        backward_critical_rpms=tuple(sorted(bw_crit)),
    )


def compute_unbalance_response(
    spec: RotorSpec,
    rpm_values: Sequence[float] | None = None,
) -> UnbalanceResponseResult:
    """Compute steady-state 1X synchronous unbalance amplitude (mm) & phase (deg)."""
    _, _, _, _, _, _, _, _, _, zeta, ecc_m, op_rpm = _extract_si(spec)
    mgk = build_rotor_mgk_matrices(spec)
    if rpm_values is None:
        r_max = max(2.5 * mgk.jeffcott_1st_rpm, 1.8 * op_rpm)
        rpm_arr = np.linspace(max(10.0, 0.02 * r_max), r_max, 121)
    else:
        if len(rpm_values) < 2:
            raise ValueError('rpm_values must contain at least 2 RPM points.')
        rpm_arr = np.array([_req_pos_float(r, 'rpm_values[]', allow_zero=True) for r in rpm_values], dtype=float)

    c_diag = 2.0 * zeta * np.sqrt(np.maximum(np.diag(mgk.k_c) * np.diag(mgk.m_c), 0.0))
    c_c = np.diag(c_diag)
    amps_mm: list[float] = []
    phases_deg: list[float] = []
    for rpm in rpm_arr:
        om = float(rpm) * (2.0 * math.pi / 60.0)
        z_dyn = mgk.k_c - (om * om) * (mgk.m_c - mgk.g_c) + 1j * om * c_c
        f_vec = np.array([mgk.disk_mass_kg * ecc_m * om * om, 0.0], dtype=complex)
        q_hat = np.linalg.solve(z_dyn, f_vec)
        r_hat = complex(q_hat[0])
        amps_mm.append(abs(r_hat) * 1000.0)
        phases_deg.append(math.degrees(math.atan2(r_hat.imag, r_hat.real)))

    peak_idx = int(np.argmax(amps_mm))
    return UnbalanceResponseResult(
        rpms=tuple(float(r) for r in rpm_arr),
        amplitude_mm=tuple(amps_mm),
        phase_deg=tuple(phases_deg),
        peak_rpm=float(rpm_arr[peak_idx]),
        peak_amplitude_mm=float(amps_mm[peak_idx]),
        eccentricity_mm=ecc_m * 1000.0,
    )


def analyze_rotordynamics(
    spec: RotorSpec,
    rpm_max: float | None = None,
    n_points: int = 51,
    min_separation_margin_pct: float = 15.0,
) -> RotorDynamicsResult:
    """Run full Campbell diagram, unbalance response, and API 617/610 separation audit."""
    mgk = build_rotor_mgk_matrices(spec)
    min_sm = _req_pos_float(min_separation_margin_pct, 'min_separation_margin_pct', allow_zero=True)
    campbell = compute_campbell_diagram(spec, rpm_min=0.0, rpm_max=rpm_max, n_points=n_points)
    unbal = compute_unbalance_response(spec)

    def _crit_dist(c_rpm: float) -> float:
        return abs(c_rpm - spec.operating_rpm)

    crits = campbell.forward_critical_rpms or (mgk.jeffcott_1st_rpm,)
    nearest = min(crits, key=_crit_dist)
    margin_pct = 100.0 * abs(nearest - spec.operating_rpm) / spec.operating_rpm
    return RotorDynamicsResult(
        operating_rpm=float(spec.operating_rpm),
        jeffcott_1st_rpm=mgk.jeffcott_1st_rpm,
        campbell=campbell,
        unbalance=unbal,
        nearest_critical_rpm=nearest,
        separation_margin_pct=margin_pct,
        api_617_compliant=margin_pct >= min_sm,
    )
