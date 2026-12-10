"""FEM v4: Composite Laminate Engine (Classical Laminate Theory ABD + Tsai-Wu / Max-Stress).

Pure Python + NumPy (zero OCC, PyQt6, OpenGL, or gmsh imports) providing:
- :class:`OrthotropicPlyMaterial` & :data:`COMPOSITE_PRESETS`
  (``carbon_epoxy_t300``, ``e_glass_epoxy``, ``kevlar_epoxy``)
- :class:`LaminatePly`, :class:`PlyStressResult`, :class:`LaminateResult`, and
  :func:`analyze_laminate`: exact transformed reduced stiffness ``Q_bar(theta)``,
  6x6 **ABD** stiffness matrix, mid-plane strains & curvatures, per-ply
  material-axis stresses ``(sigma1, sigma2, tau12)``, **Tsai-Wu** &
  **Max-Stress** First-Ply Failure indices & Reserve Factors, symmetric /
  balanced laminate flags, effective engineering moduli ``(Ex, Ey, Gxy, nuxy)``,
  and ``.to_dict()``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 0.125 * mm), got {type(val).__name__}.')
    try:
        out = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


@dataclass(frozen=True)
class OrthotropicPlyMaterial:
    """Transversely isotropic / orthotropic composite ply properties (MPa, kg/m^3)."""

    name: str
    e1_mpa: float
    e2_mpa: float
    g12_mpa: float
    nu12: float
    xt_mpa: float
    xc_mpa: float
    yt_mpa: float
    yc_mpa: float
    s12_mpa: float
    density_kg_m3: float

    def __post_init__(self) -> None:
        pos_vals = (
            self.e1_mpa, self.e2_mpa, self.g12_mpa, self.xt_mpa, self.xc_mpa,
            self.yt_mpa, self.yc_mpa, self.s12_mpa, self.density_kg_m3,
        )
        if any((not math.isfinite(v)) or v <= 0.0 for v in pos_vals):
            raise ValueError('All moduli, strengths, and density must be finite and > 0.')
        nu21 = self.nu12 * (self.e2_mpa / self.e1_mpa)
        if not math.isfinite(self.nu12) or (self.nu12 * nu21) >= 1.0:
            raise ValueError(f'Thermodynamically invalid Poisson ratio nu12={self.nu12}.')

    @property
    def nu21(self) -> float:
        return self.nu12 * (self.e2_mpa / self.e1_mpa)

    def reduced_stiffness_q(self) -> np.ndarray:
        """3x3 local reduced stiffness matrix Q (MPa)."""
        denom = 1.0 - self.nu12 * self.nu21
        q11 = self.e1_mpa / denom
        q22 = self.e2_mpa / denom
        q12 = (self.nu12 * self.e2_mpa) / denom
        q66 = self.g12_mpa
        return np.array(
            [[q11, q12, 0.0], [q12, q22, 0.0], [0.0, 0.0, q66]],
            dtype=np.float64,
        )


COMPOSITE_PRESETS: dict[str, OrthotropicPlyMaterial] = {
    'carbon_epoxy_t300': OrthotropicPlyMaterial(
        'carbon_epoxy_t300', 181_000.0, 10_300.0, 7_170.0, 0.28,
        1_500.0, 1_500.0, 40.0, 246.0, 68.0, 1_600.0,
    ),
    'e_glass_epoxy': OrthotropicPlyMaterial(
        'e_glass_epoxy', 38_600.0, 8_270.0, 4_140.0, 0.26,
        1_062.0, 610.0, 31.0, 118.0, 72.0, 1_800.0,
    ),
    'kevlar_epoxy': OrthotropicPlyMaterial(
        'kevlar_epoxy', 76_000.0, 5_500.0, 2_300.0, 0.34,
        1_400.0, 235.0, 12.0, 53.0, 34.0, 1_460.0,
    ),
}


def _stress_transform(angle_deg: float) -> np.ndarray:
    th = math.radians(angle_deg)
    c, s = math.cos(th), math.sin(th)
    c2, s2, sc = c * c, s * s, s * c
    return np.array(
        [
            [c2, s2, 2.0 * sc],
            [s2, c2, -2.0 * sc],
            [-sc, sc, c2 - s2],
        ],
        dtype=np.float64,
    )


def transformed_stiffness_qbar(material: OrthotropicPlyMaterial, angle_deg: float) -> np.ndarray:
    """3x3 transformed reduced stiffness matrix Q_bar(theta) in MPa."""
    t_sig = _stress_transform(angle_deg)
    r_mat = np.diag([1.0, 1.0, 2.0])
    r_inv = np.diag([1.0, 1.0, 0.5])
    t_eps = r_mat @ t_sig @ r_inv
    q_bar = np.linalg.inv(t_sig) @ material.reduced_stiffness_q() @ t_eps
    return 0.5 * (q_bar + q_bar.T)


@dataclass(frozen=True)
class LaminatePly:
    """Single oriented ply in a composite laminate stack (bottom to top)."""

    angle_deg: float
    thickness: Any
    material: OrthotropicPlyMaterial | str = 'carbon_epoxy_t300'

    def __post_init__(self) -> None:
        if not math.isfinite(float(self.angle_deg)):
            raise ValueError(f'angle_deg must be finite, got {self.angle_deg!r}.')
        _req_len_mm(self.thickness, 'LaminatePly.thickness')
        if isinstance(self.material, str):
            if self.material not in COMPOSITE_PRESETS:
                raise ValueError(
                    f'Unknown composite preset {self.material!r}; expected one of {sorted(COMPOSITE_PRESETS)}.'
                )
            object.__setattr__(self, 'material', COMPOSITE_PRESETS[self.material])
        elif not isinstance(self.material, OrthotropicPlyMaterial):
            raise TypeError(f'material must be OrthotropicPlyMaterial or preset str, got {type(self.material).__name__}.')

    @property
    def thickness_mm(self) -> float:
        return _req_len_mm(self.thickness, 'LaminatePly.thickness')


@dataclass(frozen=True)
class PlyStressResult:
    """Material-axis stresses and First-Ply Failure indices for one ply."""

    ply_index: int
    angle_deg: float
    z_mid_mm: float
    thickness_mm: float
    material_name: str
    sigma1_mpa: float
    sigma2_mpa: float
    tau12_mpa: float
    max_stress_fi: float
    max_stress_rf: float
    tsai_wu_fi: float
    tsai_wu_rf: float
    failed_tsai_wu: bool
    failed_max_stress: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'ply_index': self.ply_index,
            'angle_deg': round(self.angle_deg, 4),
            'z_mid_mm': round(self.z_mid_mm, 6),
            'thickness_mm': round(self.thickness_mm, 6),
            'material_name': self.material_name,
            'sigma1_mpa': round(self.sigma1_mpa, 4),
            'sigma2_mpa': round(self.sigma2_mpa, 4),
            'tau12_mpa': round(self.tau12_mpa, 4),
            'max_stress_fi': round(self.max_stress_fi, 6),
            'max_stress_rf': round(self.max_stress_rf, 4) if math.isfinite(self.max_stress_rf) else None,
            'tsai_wu_fi': round(self.tsai_wu_fi, 6),
            'tsai_wu_rf': round(self.tsai_wu_rf, 4) if math.isfinite(self.tsai_wu_rf) else None,
            'failed_tsai_wu': self.failed_tsai_wu,
            'failed_max_stress': self.failed_max_stress,
        }


@dataclass(frozen=True)
class LaminateResult:
    """Classical Laminate Theory ABD stiffness, effective moduli & First-Ply Failure report."""

    n_plies: int
    total_thickness_mm: float
    areal_density_kg_m2: float
    is_symmetric: bool
    is_balanced: bool
    a_matrix: tuple[tuple[float, ...], ...]
    b_matrix: tuple[tuple[float, ...], ...]
    d_matrix: tuple[tuple[float, ...], ...]
    effective_ex_mpa: float
    effective_ey_mpa: float
    effective_gxy_mpa: float
    effective_nuxy: float
    midplane_strain: tuple[float, float, float]
    curvature_per_mm: tuple[float, float, float]
    plies: tuple[PlyStressResult, ...]
    min_tsai_wu_rf: float
    min_max_stress_rf: float
    critical_ply_index: int
    first_ply_failed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_plies': self.n_plies,
            'total_thickness_mm': round(self.total_thickness_mm, 6),
            'areal_density_kg_m2': round(self.areal_density_kg_m2, 6),
            'is_symmetric': self.is_symmetric,
            'is_balanced': self.is_balanced,
            'effective_ex_mpa': round(self.effective_ex_mpa, 3),
            'effective_ey_mpa': round(self.effective_ey_mpa, 3),
            'effective_gxy_mpa': round(self.effective_gxy_mpa, 3),
            'effective_nuxy': round(self.effective_nuxy, 6),
            'min_tsai_wu_rf': round(self.min_tsai_wu_rf, 4) if math.isfinite(self.min_tsai_wu_rf) else None,
            'min_max_stress_rf': round(self.min_max_stress_rf, 4) if math.isfinite(self.min_max_stress_rf) else None,
            'critical_ply_index': self.critical_ply_index,
            'first_ply_failed': self.first_ply_failed,
            'plies': [p.to_dict() for p in self.plies],
        }


def _eval_failure_criteria(
    s1: float, s2: float, t12: float, mat: OrthotropicPlyMaterial
) -> tuple[float, float, float, float]:
    """Return ``(max_stress_fi, max_stress_rf, tsai_wu_fi, tsai_wu_rf)``."""
    r1 = (s1 / mat.xt_mpa) if s1 >= 0.0 else (-s1 / mat.xc_mpa)
    r2 = (s2 / mat.yt_mpa) if s2 >= 0.0 else (-s2 / mat.yc_mpa)
    r6 = abs(t12) / mat.s12_mpa
    ms_fi = max(r1, r2, r6)
    ms_rf = (1.0 / ms_fi) if ms_fi > 1e-15 else math.inf

    f1 = (1.0 / mat.xt_mpa) - (1.0 / mat.xc_mpa)
    f11 = 1.0 / (mat.xt_mpa * mat.xc_mpa)
    f2 = (1.0 / mat.yt_mpa) - (1.0 / mat.yc_mpa)
    f22 = 1.0 / (mat.yt_mpa * mat.yc_mpa)
    f66 = 1.0 / (mat.s12_mpa * mat.s12_mpa)
    f12 = -0.5 * math.sqrt(f11 * f22)

    a_tw = f11 * s1 * s1 + f22 * s2 * s2 + f66 * t12 * t12 + 2.0 * f12 * s1 * s2
    b_tw = f1 * s1 + f2 * s2
    tw_fi = a_tw + b_tw
    if a_tw > 1e-18:
        disc = max(0.0, b_tw * b_tw + 4.0 * a_tw)
        tw_rf = (-b_tw + math.sqrt(disc)) / (2.0 * a_tw)
    elif b_tw > 1e-18:
        tw_rf = 1.0 / b_tw
    else:
        tw_rf = math.inf
    return float(ms_fi), float(ms_rf), float(tw_fi), float(tw_rf)


def analyze_laminate(
    plies: Sequence[LaminatePly],
    *,
    force_n_per_mm: Sequence[float] = (0.0, 0.0, 0.0),
    moment_n_mm_per_mm: Sequence[float] = (0.0, 0.0, 0.0),
) -> LaminateResult:
    """Run Classical Laminate Theory (ABD matrix) & First-Ply Failure analysis."""
    ply_list = list(plies)
    if not ply_list:
        raise ValueError('plies must contain at least one LaminatePly.')
    n_vec = np.asarray(force_n_per_mm, dtype=np.float64).reshape(-1)
    m_vec = np.asarray(moment_n_mm_per_mm, dtype=np.float64).reshape(-1)
    if n_vec.size != 3 or m_vec.size != 3 or not (np.all(np.isfinite(n_vec)) and np.all(np.isfinite(m_vec))):
        raise ValueError('force_n_per_mm and moment_n_mm_per_mm must be finite 3-tuples.')

    thicknesses = [p.thickness_mm for p in ply_list]
    h_tot = float(sum(thicknesses))
    z_coords = [-0.5 * h_tot]
    for tk in thicknesses:
        z_coords.append(z_coords[-1] + tk)

    A = np.zeros((3, 3), dtype=np.float64)
    B = np.zeros((3, 3), dtype=np.float64)
    D = np.zeros((3, 3), dtype=np.float64)
    q_bars: list[np.ndarray] = []
    areal_mass = 0.0

    for k, ply in enumerate(ply_list):
        mat = ply.material
        assert isinstance(mat, OrthotropicPlyMaterial)
        qb = transformed_stiffness_qbar(mat, ply.angle_deg)
        q_bars.append(qb)
        z0, z1 = z_coords[k], z_coords[k + 1]
        A += qb * (z1 - z0)
        B += 0.5 * qb * (z1 * z1 - z0 * z0)
        D += (1.0 / 3.0) * qb * (z1 ** 3 - z0 ** 3)
        areal_mass += mat.density_kg_m3 * (thicknesses[k] * 1e-3)

    abd = np.block([[A, B], [B, D]])
    abd_inv = np.linalg.inv(abd)
    load_vec = np.concatenate([n_vec, m_vec])
    sol = abd_inv @ load_vec
    eps0, kappa = sol[:3], sol[3:]

    # Effective in-plane engineering constants from compliance A* = (ABD)^{-1}[0:3, 0:3]
    a_star = abd_inv[:3, :3]
    ex_eff = 1.0 / (h_tot * a_star[0, 0])
    ey_eff = 1.0 / (h_tot * a_star[1, 1])
    gxy_eff = 1.0 / (h_tot * a_star[2, 2])
    nuxy_eff = -a_star[0, 1] / a_star[0, 0]

    a_scale = max(1.0, float(np.max(np.abs(A))))
    is_sym = bool(np.max(np.abs(B)) <= 1e-6 * a_scale * h_tot)
    is_bal = bool(abs(A[0, 2]) <= 1e-6 * a_scale and abs(A[1, 2]) <= 1e-6 * a_scale)

    ply_results: list[PlyStressResult] = []
    min_tw_rf = math.inf
    min_ms_rf = math.inf
    crit_idx = 0

    for k, ply in enumerate(ply_list):
        mat = ply.material
        assert isinstance(mat, OrthotropicPlyMaterial)
        z0, z1 = z_coords[k], z_coords[k + 1]
        zm = 0.5 * (z0 + z1)
        t_sig = _stress_transform(ply.angle_deg)
        qb = q_bars[k]

        # Evaluate top, mid, and bottom of ply so bending peaks are never missed
        worst: tuple[float, float, float, float, float, float, float] | None = None
        for z_eval in (z0, zm, z1):
            sig_xy = qb @ (eps0 + z_eval * kappa)
            s1, s2, t12 = (float(v) for v in (t_sig @ sig_xy))
            ms_fi, ms_rf, tw_fi, tw_rf = _eval_failure_criteria(s1, s2, t12, mat)
            if worst is None or tw_rf < worst[6] or (math.isinf(tw_rf) and ms_rf < worst[4]):
                worst = (s1, s2, t12, ms_fi, ms_rf, tw_fi, tw_rf)

        assert worst is not None
        s1, s2, t12, ms_fi, ms_rf, tw_fi, tw_rf = worst
        if tw_rf < min_tw_rf:
            min_tw_rf = tw_rf
            crit_idx = k
        min_ms_rf = min(min_ms_rf, ms_rf)

        ply_results.append(
            PlyStressResult(
                ply_index=k,
                angle_deg=float(ply.angle_deg),
                z_mid_mm=zm,
                thickness_mm=thicknesses[k],
                material_name=mat.name,
                sigma1_mpa=s1,
                sigma2_mpa=s2,
                tau12_mpa=t12,
                max_stress_fi=ms_fi,
                max_stress_rf=ms_rf,
                tsai_wu_fi=tw_fi,
                tsai_wu_rf=tw_rf,
                failed_tsai_wu=(tw_rf < 1.0),
                failed_max_stress=(ms_rf < 1.0),
            )
        )

    def _mat_tuple(M: np.ndarray) -> tuple[tuple[float, ...], ...]:
        return tuple(tuple(float(v) for v in row) for row in M)

    return LaminateResult(
        n_plies=len(ply_list),
        total_thickness_mm=h_tot,
        areal_density_kg_m2=areal_mass,
        is_symmetric=is_sym,
        is_balanced=is_bal,
        a_matrix=_mat_tuple(A),
        b_matrix=_mat_tuple(B),
        d_matrix=_mat_tuple(D),
        effective_ex_mpa=float(ex_eff),
        effective_ey_mpa=float(ey_eff),
        effective_gxy_mpa=float(gxy_eff),
        effective_nuxy=float(nuxy_eff),
        midplane_strain=(float(eps0[0]), float(eps0[1]), float(eps0[2])),
        curvature_per_mm=(float(kappa[0]), float(kappa[1]), float(kappa[2])),
        plies=tuple(ply_results),
        min_tsai_wu_rf=min_tw_rf,
        min_max_stress_rf=min_ms_rf,
        critical_ply_index=crit_idx,
        first_ply_failed=(min_tw_rf < 1.0 or min_ms_rf < 1.0),
    )
