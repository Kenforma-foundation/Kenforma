"""FEM v21: Composite Bolted-Joint Bearing-Bypass & Multi-Fastener Load Sharing.

Pure Python + NumPy aerospace composite bolted-joint analyzer:
- Huth multi-row fastener flexibility & `[K]{u} = {F}` spring-network load sharing
- Per-row fastener bearing load and plate-1 / plate-2 bypass loads
- Hart-Smith bearing-bypass tension interaction envelope (CMH-17 / MIL-HDBK-17)
- Net-section tension, pin-hole bearing, double-plane shear-out, and fastener shear
- Governing row, plate, failure mode, load-sharing efficiency & margin of safety

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

from kenforma.units import mm


def _length_mm(value: Any, name: str) -> float:
    """Validate a Pint length Quantity and return its magnitude in mm."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_mm) or val_mm <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val_mm}.')
    return val_mm


@dataclass(frozen=True)
class CompositeLaminate:
    """Effective in-plane stiffness and bolted-joint allowables for a laminate."""

    name: str
    e_x_gpa: float
    f_oht_mpa: float
    f_bru_mpa: float
    f_su_mpa: float
    bypass_bearing_coupling: float = 0.30

    def __post_init__(self) -> None:
        for fname in ('e_x_gpa', 'f_oht_mpa', 'f_bru_mpa', 'f_su_mpa'):
            v = getattr(self, fname)
            if not math.isfinite(v) or v <= 0.0:
                raise ValueError(f'{fname} must be finite and > 0.')
        if not math.isfinite(self.bypass_bearing_coupling) or not (0.0 <= self.bypass_bearing_coupling <= 1.0):
            raise ValueError('bypass_bearing_coupling must be in [0, 1].')

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


COMPOSITE_LAMINATES: dict[str, CompositeLaminate] = {
    'cfrp_quasi_iso': CompositeLaminate('CFRP Quasi-Isotropic [0/±45/90]s', 55.0, 380.0, 620.0, 110.0, 0.30),
    'cfrp_0_dominant': CompositeLaminate('CFRP 0-Dominant (50/40/10)', 78.0, 520.0, 580.0, 95.0, 0.35),
    'cfrp_45_dominant': CompositeLaminate('CFRP ±45-Dominant (10/80/10)', 32.0, 240.0, 680.0, 160.0, 0.25),
    'gfrp_quasi_iso': CompositeLaminate('GFRP E-Glass/Epoxy QI', 22.0, 210.0, 360.0, 85.0, 0.28),
    'al_7075_t6_splice': CompositeLaminate('Al 7075-T6 Splice Plate', 71.7, 500.0, 827.0, 331.0, 0.20),
}


def _resolve_laminate(laminate: CompositeLaminate | str) -> CompositeLaminate:
    if isinstance(laminate, CompositeLaminate):
        return laminate
    if isinstance(laminate, str):
        key = laminate.strip().lower()
        if key in COMPOSITE_LAMINATES:
            return COMPOSITE_LAMINATES[key]
        raise ValueError(
            f'Unknown laminate {laminate!r}. Available: {", ".join(sorted(COMPOSITE_LAMINATES))}.'
        )
    raise TypeError(f'laminate must be CompositeLaminate or str, got {type(laminate).__name__}.')


@dataclass(frozen=True)
class CompositeBoltedJointSpec:
    """Multi-row composite bolted lap-joint specification (Pint lengths)."""

    fastener_diameter: Any
    strip_width: Any
    row_pitch: Any
    edge_distance: Any
    plate1_thickness: Any
    plate2_thickness: Any
    n_rows: int = 3
    fasteners_per_row: int = 1
    shear_planes: int = 1
    applied_load_n: float = 15000.0
    safety_factor: float = 1.5
    plate1_laminate: CompositeLaminate | str = 'cfrp_quasi_iso'
    plate2_laminate: CompositeLaminate | str = 'cfrp_quasi_iso'
    fastener_modulus_gpa: float = 110.0
    fastener_f_su_mpa: float = 660.0


@dataclass(frozen=True)
class FastenerRowResult:
    """Load sharing and Hart-Smith bearing-bypass audit for one fastener row."""

    row_index: int
    fastener_load_n: float
    load_share_fraction: float
    plate1_bypass_load_n: float
    plate2_bypass_load_n: float
    plate1_bearing_stress_mpa: float
    plate1_bypass_stress_mpa: float
    plate1_bearing_ratio: float
    plate1_bypass_ratio: float
    plate1_interaction_ratio: float
    plate1_shearout_ratio: float
    plate2_bearing_ratio: float
    plate2_bypass_ratio: float
    plate2_interaction_ratio: float
    plate2_shearout_ratio: float
    fastener_shear_ratio: float
    row_max_utilization: float
    row_governing_mode: str


@dataclass(frozen=True)
class CompositeBoltedJointResult:
    """Complete multi-row composite bolted-joint load-sharing & strength result."""

    plate1_laminate: str
    plate2_laminate: str
    n_rows: int
    fasteners_per_row: int
    design_load_per_column_n: float
    fastener_stiffness_n_mm: float
    w_over_d: float
    e_over_d: float
    load_sharing_efficiency: float
    rows: tuple[FastenerRowResult, ...]
    governing_row: int
    governing_mode: str
    max_utilization: float
    margin_of_safety: float
    is_acceptable: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['rows'] = [asdict(r) for r in self.rows]
        data['warnings'] = list(self.warnings)
        return data


def _huth_fastener_stiffness_n_mm(
    d_mm: float,
    t1_mm: float,
    t2_mm: float,
    e1_mpa: float,
    e2_mpa: float,
    ef_mpa: float,
    n_shear: int,
) -> float:
    """Huth graphite/epoxy bolted-joint fastener shear stiffness (N/mm)."""
    a_exp = 2.0 / 3.0
    b_fac = 4.2
    geom = ((t1_mm + t2_mm) / (2.0 * d_mm)) ** a_exp
    flex = (
        geom
        * (b_fac / float(n_shear))
        * (
            1.0 / (t1_mm * e1_mpa)
            + 1.0 / (float(n_shear) * t2_mm * e2_mpa)
            + 1.0 / (2.0 * t1_mm * ef_mpa)
            + 1.0 / (2.0 * float(n_shear) * t2_mm * ef_mpa)
        )
    )
    return 1.0 / flex


def _solve_spring_network(
    n_rows: int, k_f: float, k_p1: float, k_p2: float, load_n: float
) -> np.ndarray:
    """Solve `[K]{u} = {F}` for fastener loads across `n_rows` rows."""
    if n_rows == 1:
        return np.array([load_n], dtype=float)

    n_dof = 2 * n_rows
    k_mat = np.zeros((n_dof, n_dof), dtype=float)
    f_vec = np.zeros(n_dof, dtype=float)

    # Plate 1 axial springs: nodes 0..n_rows-1
    for i in range(n_rows - 1):
        k_mat[i, i] += k_p1
        k_mat[i + 1, i + 1] += k_p1
        k_mat[i, i + 1] -= k_p1
        k_mat[i + 1, i] -= k_p1

    # Plate 2 axial springs: nodes n_rows..2*n_rows-1
    for i in range(n_rows - 1):
        a, b = n_rows + i, n_rows + i + 1
        k_mat[a, a] += k_p2
        k_mat[b, b] += k_p2
        k_mat[a, b] -= k_p2
        k_mat[b, a] -= k_p2

    # Fastener shear springs connecting Plate 1 node i to Plate 2 node n_rows + i
    for i in range(n_rows):
        b = n_rows + i
        k_mat[i, i] += k_f
        k_mat[b, b] += k_f
        k_mat[i, b] -= k_f
        k_mat[b, i] -= k_f

    # Load enters Plate 1 at node 0; Plate 2 is fixed at node 2*n_rows - 1
    f_vec[0] = load_n
    fixed = n_dof - 1
    free = [idx for idx in range(n_dof) if idx != fixed]
    u = np.zeros(n_dof, dtype=float)
    u[free] = np.linalg.solve(k_mat[np.ix_(free, free)], f_vec[free])
    return k_f * (u[:n_rows] - u[n_rows:])


def analyze_composite_bolted_joint(
    spec: CompositeBoltedJointSpec,
) -> CompositeBoltedJointResult:
    """Solve multi-row fastener load sharing and Hart-Smith bearing-bypass margins."""
    if not isinstance(spec, CompositeBoltedJointSpec):
        raise TypeError(f'spec must be CompositeBoltedJointSpec, got {type(spec).__name__}.')

    lam1 = _resolve_laminate(spec.plate1_laminate)
    lam2 = _resolve_laminate(spec.plate2_laminate)
    d_mm = _length_mm(spec.fastener_diameter, 'fastener_diameter')
    w_mm = _length_mm(spec.strip_width, 'strip_width')
    p_mm = _length_mm(spec.row_pitch, 'row_pitch')
    e_mm = _length_mm(spec.edge_distance, 'edge_distance')
    t1_mm = _length_mm(spec.plate1_thickness, 'plate1_thickness')
    t2_mm = _length_mm(spec.plate2_thickness, 'plate2_thickness')

    if w_mm <= d_mm:
        raise ValueError(f'strip_width ({w_mm:.2f} mm) must exceed fastener_diameter ({d_mm:.2f} mm).')
    if e_mm <= 0.5 * d_mm:
        raise ValueError(f'edge_distance ({e_mm:.2f} mm) must exceed hole radius ({0.5 * d_mm:.2f} mm).')
    if not isinstance(spec.n_rows, int) or isinstance(spec.n_rows, bool) or spec.n_rows < 1:
        raise ValueError(f'n_rows must be an integer >= 1, got {spec.n_rows!r}.')
    if not isinstance(spec.fasteners_per_row, int) or isinstance(spec.fasteners_per_row, bool) or spec.fasteners_per_row < 1:
        raise ValueError(f'fasteners_per_row must be an integer >= 1, got {spec.fasteners_per_row!r}.')
    if spec.shear_planes not in (1, 2):
        raise ValueError(f'shear_planes must be 1 (single-lap) or 2 (double-lap), got {spec.shear_planes!r}.')

    load_n, sf = float(spec.applied_load_n), float(spec.safety_factor)
    ef_mpa = float(spec.fastener_modulus_gpa) * 1000.0
    fsu_bolt = float(spec.fastener_f_su_mpa)
    if not (math.isfinite(load_n) and load_n > 0.0 and math.isfinite(sf) and sf > 0.0):
        raise ValueError('applied_load_n and safety_factor must be finite and > 0.')
    if not (math.isfinite(ef_mpa) and ef_mpa > 0.0 and math.isfinite(fsu_bolt) and fsu_bolt > 0.0):
        raise ValueError('fastener_modulus_gpa and fastener_f_su_mpa must be finite and > 0.')

    p_col = (load_n * sf) / float(spec.fasteners_per_row)
    e1_mpa, e2_mpa = lam1.e_x_gpa * 1000.0, lam2.e_x_gpa * 1000.0
    k_f = _huth_fastener_stiffness_n_mm(d_mm, t1_mm, t2_mm, e1_mpa, e2_mpa, ef_mpa, spec.shear_planes)
    k_p1 = (e1_mpa * w_mm * t1_mm) / p_mm
    k_p2 = (e2_mpa * w_mm * t2_mm) / p_mm

    bolt_loads = _solve_spring_network(spec.n_rows, k_f, k_p1, k_p2, p_col)
    p_bolt_allow = float(spec.shear_planes) * 0.25 * math.pi * (d_mm ** 2) * fsu_bolt
    net_w = w_mm - d_mm
    shear_lig = e_mm - 0.5 * d_mm

    rows: list[FastenerRowResult] = []
    cum_transferred = 0.0
    for idx in range(spec.n_rows):
        pb = float(bolt_loads[idx])
        p_byp1 = max(0.0, p_col - cum_transferred - pb)
        p_byp2 = max(0.0, cum_transferred)
        cum_transferred += pb

        sig_br1 = pb / (d_mm * t1_mm)
        sig_byp1 = p_byp1 / (net_w * t1_mm)
        r_br1 = sig_br1 / lam1.f_bru_mpa
        r_byp1 = sig_byp1 / lam1.f_oht_mpa
        r_int1 = r_byp1 + lam1.bypass_bearing_coupling * r_br1
        r_so1 = pb / (2.0 * shear_lig * t1_mm * lam1.f_su_mpa)

        sig_br2 = pb / (d_mm * t2_mm)
        sig_byp2 = p_byp2 / (net_w * t2_mm)
        r_br2 = sig_br2 / lam2.f_bru_mpa
        r_byp2 = sig_byp2 / lam2.f_oht_mpa
        r_int2 = r_byp2 + lam2.bypass_bearing_coupling * r_br2
        r_so2 = pb / (2.0 * shear_lig * t2_mm * lam2.f_su_mpa)

        r_bolt = pb / p_bolt_allow
        candidates = (
            (r_int1, 'plate1_bearing_bypass'),
            (r_br1, 'plate1_bearing'),
            (r_so1, 'plate1_shear_out'),
            (r_int2, 'plate2_bearing_bypass'),
            (r_br2, 'plate2_bearing'),
            (r_so2, 'plate2_shear_out'),
            (r_bolt, 'fastener_shear'),
        )
        row_util, row_mode = max(candidates)
        rows.append(
            FastenerRowResult(
                idx + 1, pb, pb / p_col, p_byp1, p_byp2, sig_br1, sig_byp1,
                r_br1, r_byp1, r_int1, r_so1, r_br2, r_byp2, r_int2, r_so2,
                r_bolt, row_util, row_mode,
            )
        )

    gov = max((r.row_max_utilization, r.row_index, r.row_governing_mode) for r in rows)
    max_util, gov_row, gov_mode = gov
    ms = (1.0 / max_util) - 1.0 if max_util > 0.0 else float('inf')
    load_eff = float(np.mean(bolt_loads) / np.max(bolt_loads))
    w_over_d, e_over_d = w_mm / d_mm, e_mm / d_mm

    warnings: list[str] = []
    if w_over_d < 4.0:
        warnings.append(f'Narrow composite fastener spacing W/D={w_over_d:.2f} (< 4.0); elevated net-tension risk.')
    if e_over_d < 3.0:
        warnings.append(f'Short composite edge distance e/D={e_over_d:.2f} (< 3.0); shear-out delamination risk.')
    if ms < 0.0:
        warnings.append(f'Negative margin of safety (MS={ms:.3f}) at row {gov_row} ({gov_mode}).')

    return CompositeBoltedJointResult(
        plate1_laminate=lam1.name,
        plate2_laminate=lam2.name,
        n_rows=spec.n_rows,
        fasteners_per_row=spec.fasteners_per_row,
        design_load_per_column_n=p_col,
        fastener_stiffness_n_mm=k_f,
        w_over_d=w_over_d,
        e_over_d=e_over_d,
        load_sharing_efficiency=load_eff,
        rows=tuple(rows),
        governing_row=gov_row,
        governing_mode=gov_mode,
        max_utilization=max_util,
        margin_of_safety=ms,
        is_acceptable=ms >= 0.0,
        warnings=tuple(warnings),
    )
