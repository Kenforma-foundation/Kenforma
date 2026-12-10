"""Tolerance v9: Precision Kinematic Mount (Maxwell/Kelvin) Hertz Stiffness & Repeatability.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Implements Slocum's exact
6-contact kinematic coupling mechanics for:

1. **Maxwell (3-Vee, 120 deg symmetric)** — 3 balls in radial V-grooves with
   exact thermal-center invariance.
2. **Kelvin (Cone / V-Groove / Flat)** — 3-2-1 point contact coupling pinned at
   the trihedral cone.

Computes exact 6x6 contact wrench equilibrium, lift-off stability margin,
Hertzian ball-on-groove contact stress & tangent normal stiffness, 6x6 Cartesian
coupling stiffness matrix, friction-induced sub-micron repeatability bound, and
thermal-center invariance with strict Pint length validation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'KinematicMountResult',
    'KinematicMountSpec',
    'analyze_kinematic_mount',
]

_VALID_MOUNT_TYPES = ('maxwell', 'kelvin')


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.')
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


@dataclass(frozen=True)
class KinematicMountSpec:
    """Maxwell (3-Vee) or Kelvin (Cone/Groove/Flat) kinematic coupling specification."""

    ball_diameter: Any
    coupling_radius: Any
    mount_type: str = 'maxwell'
    groove_radius: Any = None
    vee_half_angle_deg: float = 45.0
    preload_n: float = 150.0
    external_fx_n: float = 0.0
    external_fy_n: float = 0.0
    external_fz_n: float = 0.0
    external_mx_nm: float = 0.0
    external_my_nm: float = 0.0
    external_mz_nm: float = 0.0
    e_ball_gpa: float = 207.0
    nu_ball: float = 0.30
    e_groove_gpa: float = 207.0
    nu_groove: float = 0.30
    friction_coeff: float = 0.15
    allowable_hertz_mpa: float = 1500.0
    delta_temp_c: float = 20.0
    cte_diff_ppm_k: float = 10.0


@dataclass(frozen=True)
class KinematicMountResult:
    """Kinematic coupling contact forces, Hertz stress, stiffness & repeatability."""

    mount_type: str
    ball_diameter_mm: float
    coupling_radius_mm: float
    contact_forces_n: tuple[float, ...]
    min_contact_force_n: float
    max_contact_force_n: float
    no_liftoff: bool
    liftoff_stability_margin: float
    max_hertz_stress_mpa: float
    hertz_safety_factor: float
    max_contact_deflection_um: float
    axial_stiffness_n_um: float
    lateral_stiffness_x_n_um: float
    lateral_stiffness_y_n_um: float
    repeatability_bound_um: float
    thermal_center_invariant: bool
    thermal_centroid_shift_um: float
    wrench_condition_number: float
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['contact_forces_n'] = [round(v, 4) for v in self.contact_forces_n]
        return payload


def _build_contact_wrench_matrix(mount_type: str, r_c_m: float, vee_angle_rad: float) -> np.ndarray:
    """Assemble 6x6 unit-wrench matrix ``W`` (columns = ``[n_i; r_i x n_i]`` in SI)."""
    st, ct = math.sin(vee_angle_rad), math.cos(vee_angle_rad)
    angles = (0.0, 2.0 * math.pi / 3.0, 4.0 * math.pi / 3.0)
    pts = [np.array([r_c_m * math.cos(a), r_c_m * math.sin(a), 0.0], dtype=float) for a in angles]
    cols: list[np.ndarray] = []

    if mount_type == 'maxwell':
        for a, r_vec in zip(angles, pts):
            t_hat = np.array([-math.sin(a), math.cos(a), 0.0], dtype=float)
            for sgn in (1.0, -1.0):
                n_vec = sgn * st * t_hat + ct * np.array([0.0, 0.0, 1.0])
                cols.append(np.concatenate([n_vec, np.cross(r_vec, n_vec)]))
    else:
        # Ball 0: trihedral cone (3 contacts 120 deg apart around ball)
        r0 = pts[0]
        for k in range(3):
            az = k * (2.0 * math.pi / 3.0)
            n_vec = np.array([st * math.cos(az), st * math.sin(az), ct], dtype=float)
            cols.append(np.concatenate([n_vec, np.cross(r0, n_vec)]))
        # Ball 1: V-groove oriented along vector from Ball 1 to Ball 0
        r1 = pts[1]
        dir_10 = r0 - r1
        dir_10 = dir_10 / np.linalg.norm(dir_10)
        perp_10 = np.array([-dir_10[1], dir_10[0], 0.0], dtype=float)
        for sgn in (1.0, -1.0):
            n_vec = sgn * st * perp_10 + ct * np.array([0.0, 0.0, 1.0])
            cols.append(np.concatenate([n_vec, np.cross(r1, n_vec)]))
        # Ball 2: flat pad (1 vertical contact)
        r2 = pts[2]
        n_flat = np.array([0.0, 0.0, 1.0], dtype=float)
        cols.append(np.concatenate([n_flat, np.cross(r2, n_flat)]))

    return np.column_stack(cols)


def analyze_kinematic_mount(spec: KinematicMountSpec) -> KinematicMountResult:
    """Analyze Maxwell or Kelvin kinematic mount equilibrium, Hertz stiffness & repeatability."""
    mtype = str(spec.mount_type).strip().lower()
    if mtype not in _VALID_MOUNT_TYPES:
        raise ValueError(f'mount_type must be one of {_VALID_MOUNT_TYPES}, got {spec.mount_type!r}.')

    d_b_mm = _req_len_mm(spec.ball_diameter, 'ball_diameter')
    r_c_mm = _req_len_mm(spec.coupling_radius, 'coupling_radius')
    r_b_mm = 0.5 * d_b_mm
    if r_c_mm <= d_b_mm:
        raise ValueError(f'coupling_radius ({r_c_mm} mm) must exceed ball_diameter ({d_b_mm} mm).')

    if spec.groove_radius is None:
        r_eff_mm = r_b_mm
    else:
        r_g_mm = _req_len_mm(spec.groove_radius, 'groove_radius')
        if r_g_mm <= r_b_mm:
            raise ValueError(f'groove_radius ({r_g_mm} mm) must be > ball_radius ({r_b_mm} mm).')
        r_eff_mm = math.sqrt(r_b_mm * (r_b_mm * r_g_mm / (r_g_mm - r_b_mm)))

    vee_deg = _req_float(spec.vee_half_angle_deg, 'vee_half_angle_deg', min_val=15.0)
    if vee_deg > 75.0:
        raise ValueError(f'vee_half_angle_deg must be in [15, 75], got {vee_deg}.')
    preload = _req_float(spec.preload_n, 'preload_n', min_val=0.0, strict_min=True)
    e1 = _req_float(spec.e_ball_gpa, 'e_ball_gpa', min_val=0.0, strict_min=True) * 1e3
    e2 = _req_float(spec.e_groove_gpa, 'e_groove_gpa', min_val=0.0, strict_min=True) * 1e3
    nu1 = _req_float(spec.nu_ball, 'nu_ball', min_val=0.0)
    nu2 = _req_float(spec.nu_groove, 'nu_groove', min_val=0.0)
    if nu1 >= 0.5 or nu2 >= 0.5:
        raise ValueError('Poisson ratios must be in [0, 0.5).')
    mu = _req_float(spec.friction_coeff, 'friction_coeff', min_val=0.0)
    p_allow = _req_float(spec.allowable_hertz_mpa, 'allowable_hertz_mpa', min_val=0.0, strict_min=True)

    vee_rad = math.radians(vee_deg)
    w_mat = _build_contact_wrench_matrix(mtype, r_c_mm * 1e-3, vee_rad)
    cond_w = float(np.linalg.cond(w_mat))
    rhs = np.array([
        -_req_float(spec.external_fx_n, 'external_fx_n'),
        -_req_float(spec.external_fy_n, 'external_fy_n'),
        preload - _req_float(spec.external_fz_n, 'external_fz_n'),
        -_req_float(spec.external_mx_nm, 'external_mx_nm'),
        -_req_float(spec.external_my_nm, 'external_my_nm'),
        -_req_float(spec.external_mz_nm, 'external_mz_nm'),
    ], dtype=float)
    forces = np.linalg.solve(w_mat, rhs)
    f_min = float(np.min(forces))
    f_max = float(np.max(forces))
    no_liftoff = f_min > 0.0

    # Baseline nominal contact force under pure preload for stability margin
    f_nom = np.linalg.solve(w_mat, np.array([0.0, 0.0, preload, 0.0, 0.0, 0.0], dtype=float))
    liftoff_margin = f_min / max(float(np.min(f_nom)), 1e-12)

    e_star_mpa = 1.0 / ((1.0 - nu1 * nu1) / e1 + (1.0 - nu2 * nu2) / e2)
    kn_n_m = np.zeros(6, dtype=float)
    p0_list: list[float] = []
    disp_um_list: list[float] = []
    for idx, f_raw in enumerate(forces):
        f_val = float(f_raw)
        if f_val > 0.0:
            a_mm = ((3.0 * f_val * r_eff_mm) / (4.0 * e_star_mpa)) ** (1.0 / 3.0)
            p0_mpa = (3.0 * f_val) / (2.0 * math.pi * a_mm * a_mm)
            delta_mm = (a_mm * a_mm) / r_eff_mm
            k_n_mm = 1.5 * f_val / delta_mm
            kn_n_m[idx] = k_n_mm * 1000.0
            p0_list.append(float(p0_mpa))
            disp_um_list.append(float(delta_mm * 1000.0))
        else:
            p0_list.append(0.0)
            disp_um_list.append(0.0)

    k_6x6 = w_mat @ np.diag(kn_n_m) @ w_mat.T
    max_p0 = max(p0_list)
    hertz_sf = p_allow / max_p0 if max_p0 > 0.0 else float('inf')
    max_disp_um = max(disp_um_list)
    rep_bound_um = (2.0 / 3.0) * mu * max_disp_um

    dt_c = _req_float(spec.delta_temp_c, 'delta_temp_c')
    cte_diff = _req_float(spec.cte_diff_ppm_k, 'cte_diff_ppm_k')
    if mtype == 'maxwell':
        thermal_inv = True
        thermal_shift_um = 0.0
    else:
        thermal_inv = False
        thermal_shift_um = abs(r_c_mm * (cte_diff * 1e-6) * dt_c) * 1000.0

    return KinematicMountResult(
        mount_type=mtype, ball_diameter_mm=d_b_mm, coupling_radius_mm=r_c_mm,
        contact_forces_n=tuple(float(v) for v in forces),
        min_contact_force_n=f_min, max_contact_force_n=f_max,
        no_liftoff=no_liftoff, liftoff_stability_margin=liftoff_margin,
        max_hertz_stress_mpa=max_p0, hertz_safety_factor=hertz_sf,
        max_contact_deflection_um=max_disp_um,
        axial_stiffness_n_um=float(k_6x6[2, 2]) * 1e-6,
        lateral_stiffness_x_n_um=float(k_6x6[0, 0]) * 1e-6,
        lateral_stiffness_y_n_um=float(k_6x6[1, 1]) * 1e-6,
        repeatability_bound_um=rep_bound_um,
        thermal_center_invariant=thermal_inv,
        thermal_centroid_shift_um=thermal_shift_um,
        wrench_condition_number=cond_w,
        passes_design=(no_liftoff and hertz_sf >= 1.0),
    )
