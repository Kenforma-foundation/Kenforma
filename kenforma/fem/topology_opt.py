"""2D SIMP Topology Optimization Engine (Compliance Minimization).

Pure-Python + NumPy + SciPy sparse implementation (zero OCC/Qt/gmsh imports)
of the Solid Isotropic Material with Penalization (SIMP) compliance
minimization algorithm on a regular Q4 bilinear plane-stress finite-element
grid:

- Exact 8x8 Q4 bilinear plane-stress element stiffness matrix ``KE``
- Vectorized sparse global assembly (``scipy.sparse.csc_matrix`` + ``spsolve``)
- Mesh-independent sensitivity filter (radius ``rmin``)
- Optimality Criteria (OC) bi-section update enforcing exact volume fraction
- XML-valid ``<svg>`` density heatmap renderer and JSON-safe ``.to_dict()``
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np
from scipy.sparse import coo_matrix, csc_matrix
from scipy.sparse.linalg import spsolve

__all__ = [
    'VALID_SUPPORTS',
    'TopologyOptSpec',
    'TopologyOptResult',
    'run_simp_topology_opt',
]

VALID_SUPPORTS = ('mbb_beam', 'cantilever')


def _req_int(val: Any, name: str, minimum: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


def _req_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    return out


@dataclass(frozen=True)
class TopologyOptSpec:
    """Validated specification for a 2D SIMP compliance minimization problem."""

    nx: int = 24
    ny: int = 8
    volfrac: float = 0.4
    penal: float = 3.0
    rmin: float = 1.5
    max_iter: int = 25
    support: str = 'mbb_beam'
    youngs_modulus_mpa: float = 1.0
    poisson_ratio: float = 0.3

    def __post_init__(self) -> None:
        _req_int(self.nx, 'nx', 4)
        _req_int(self.ny, 'ny', 2)
        _req_int(self.max_iter, 'max_iter', 1)
        vf = _req_float(self.volfrac, 'volfrac')
        if not (0.05 <= vf <= 0.95):
            raise ValueError(f'volfrac must lie in [0.05, 0.95], got {vf!r}.')
        p = _req_float(self.penal, 'penal')
        if p < 1.0:
            raise ValueError(f'penal must be >= 1.0, got {p!r}.')
        rm = _req_float(self.rmin, 'rmin')
        if rm < 1.0:
            raise ValueError(f'rmin must be >= 1.0, got {rm!r}.')
        e0 = _req_float(self.youngs_modulus_mpa, 'youngs_modulus_mpa')
        if e0 <= 0.0:
            raise ValueError(f'youngs_modulus_mpa must be > 0, got {e0!r}.')
        nu = _req_float(self.poisson_ratio, 'poisson_ratio')
        if not (0.0 <= nu < 0.5):
            raise ValueError(f'poisson_ratio must lie in [0.0, 0.5), got {nu!r}.')
        if self.support not in VALID_SUPPORTS:
            raise ValueError(
                f'support must be one of {VALID_SUPPORTS}, got {self.support!r}.'
            )


@dataclass(frozen=True)
class TopologyOptResult:
    """Converged 2D SIMP density field, compliance history, and SVG/dict exports."""

    density_grid: np.ndarray
    initial_compliance: float
    final_compliance: float
    compliance_reduction_pct: float
    final_volfrac: float
    iterations: int
    converged: bool
    compliance_history: tuple[float, ...]

    def to_svg(self, cell_px: float = 10.0) -> str:
        """Render the ``(ny, nx)`` density field as an XML-valid grayscale ``<svg>``."""
        cp = _req_float(cell_px, 'cell_px')
        if cp <= 0.0:
            raise ValueError('cell_px must be > 0.')
        ny, nx = self.density_grid.shape
        w = nx * cp
        h = ny * cp
        lines: list[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.1f}" height="{h:.1f}" '
            f'viewBox="0 0 {w:.1f} {h:.1f}">',
            f'  <rect x="0" y="0" width="{w:.1f}" height="{h:.1f}" fill="#ffffff"/>',
        ]
        for row in range(ny):
            for col in range(nx):
                rho = float(np.clip(self.density_grid[row, col], 0.0, 1.0))
                gray = int(round((1.0 - rho) * 255.0))
                if gray >= 254:
                    continue
                fill = f'#{gray:02x}{gray:02x}{gray:02x}'
                lines.append(
                    f'  <rect x="{col * cp:.1f}" y="{row * cp:.1f}" '
                    f'width="{cp:.1f}" height="{cp:.1f}" fill="{fill}"/>'
                )
        lines.append('</svg>')
        return '\n'.join(lines)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable summary dictionary."""
        ny, nx = self.density_grid.shape
        return {
            'ny': int(ny),
            'nx': int(nx),
            'initial_compliance': round(self.initial_compliance, 6),
            'final_compliance': round(self.final_compliance, 6),
            'compliance_reduction_pct': round(self.compliance_reduction_pct, 4),
            'final_volfrac': round(self.final_volfrac, 6),
            'iterations': self.iterations,
            'converged': self.converged,
            'compliance_history': [round(c, 6) for c in self.compliance_history],
            'density_grid': [
                [round(float(v), 4) for v in row] for row in self.density_grid.tolist()
            ],
        }


def _q4_element_stiffness(nu: float) -> np.ndarray:
    """Exact 8x8 unit-modulus bilinear Q4 plane-stress element stiffness matrix."""
    k = np.array(
        [
            0.5 - nu / 6.0,
            0.125 + nu / 8.0,
            -0.25 - nu / 12.0,
            -0.125 + 3.0 * nu / 8.0,
            -0.25 + nu / 12.0,
            -0.125 - nu / 8.0,
            nu / 6.0,
            0.125 - 3.0 * nu / 8.0,
        ],
        dtype=np.float64,
    )
    ke = (
        1.0
        / (1.0 - nu * nu)
        * np.array(
            [
                [k[0], k[1], k[2], k[3], k[4], k[5], k[6], k[7]],
                [k[1], k[0], k[7], k[6], k[5], k[4], k[3], k[2]],
                [k[2], k[7], k[0], k[5], k[6], k[3], k[4], k[1]],
                [k[3], k[6], k[5], k[0], k[7], k[2], k[1], k[4]],
                [k[4], k[5], k[6], k[7], k[0], k[1], k[2], k[3]],
                [k[5], k[4], k[3], k[2], k[1], k[0], k[7], k[6]],
                [k[6], k[3], k[4], k[1], k[2], k[7], k[0], k[5]],
                [k[7], k[2], k[1], k[4], k[3], k[6], k[5], k[0]],
            ],
            dtype=np.float64,
        )
    )
    return ke


def _build_sensitivity_filter(nx: int, ny: int, rmin: float) -> tuple[csc_matrix, np.ndarray]:
    """Build sparse convolution filter matrix ``H`` and row-sum normalizer ``Hs``."""
    n_elem = nx * ny
    rad = int(math.ceil(rmin)) - 1
    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []
    for i1 in range(nx):
        for j1 in range(ny):
            e1 = i1 * ny + j1
            i_lo = max(i1 - rad, 0)
            i_hi = min(i1 + rad + 1, nx)
            j_lo = max(j1 - rad, 0)
            j_hi = min(j1 + rad + 1, ny)
            for i2 in range(i_lo, i_hi):
                for j2 in range(j_lo, j_hi):
                    w = rmin - math.hypot(i1 - i2, j1 - j2)
                    if w > 0.0:
                        rows.append(e1)
                        cols.append(i2 * ny + j2)
                        vals.append(w)
    h_mat = coo_matrix((vals, (rows, cols)), shape=(n_elem, n_elem)).tocsc()
    hs = np.asarray(h_mat.sum(axis=1)).ravel()
    return h_mat, hs


def _oc_update(
    x: np.ndarray,
    dc: np.ndarray,
    volfrac: float,
    move: float = 0.2,
) -> np.ndarray:
    """Optimality Criteria bi-section update enforcing exact volume fraction."""
    l1 = 0.0
    l2 = 1e9
    n_elem = float(x.size)
    x_new = x.copy()
    while (l2 - l1) / (l1 + l2 + 1e-15) > 1e-4:
        lmid = 0.5 * (l2 + l1)
        scale = np.sqrt(np.maximum(0.0, -dc / (lmid + 1e-15)))
        cand = np.maximum(0.0, np.maximum(x - move, np.minimum(1.0, np.minimum(x + move, x * scale))))
        if float(cand.sum()) > volfrac * n_elem:
            l1 = lmid
        else:
            l2 = lmid
        x_new = cand
    return x_new


def run_simp_topology_opt(spec: TopologyOptSpec | None = None) -> TopologyOptResult:
    """Run 2D SIMP compliance minimization on the structured Q4 grid defined by *spec*."""
    cfg = spec if spec is not None else TopologyOptSpec()
    if not isinstance(cfg, TopologyOptSpec):
        raise TypeError(f'spec must be a TopologyOptSpec, got {type(cfg).__name__}.')

    nx, ny = cfg.nx, cfg.ny
    n_elem = nx * ny
    ndof = 2 * (nx + 1) * (ny + 1)
    e0 = float(cfg.youngs_modulus_mpa)
    e_min = 1e-9 * e0
    penal = float(cfg.penal)

    ke = _q4_element_stiffness(cfg.poisson_ratio)

    # Column-major element numbering: elem_idx = elx * ny + ely
    elx_idx, ely_idx = np.meshgrid(np.arange(nx), np.arange(ny), indexing='ij')
    n1 = (ny + 1) * elx_idx.ravel() + ely_idx.ravel()
    n2 = (ny + 1) * (elx_idx.ravel() + 1) + ely_idx.ravel()
    edof_mat = np.column_stack(
        [
            2 * n1 + 0, 2 * n1 + 1,
            2 * n2 + 0, 2 * n2 + 1,
            2 * n2 + 2, 2 * n2 + 3,
            2 * n1 + 2, 2 * n1 + 3,
        ]
    )

    ik = np.kron(edof_mat, np.ones((8, 1), dtype=np.int64)).ravel()
    jk = np.kron(edof_mat, np.ones((1, 8), dtype=np.int64)).ravel()
    ke_flat = ke.ravel()

    # Load vector & fixed DOFs
    f_vec = np.zeros(ndof, dtype=np.float64)
    if cfg.support == 'mbb_beam':
        f_vec[1] = -1.0
        fixed = np.union1d(
            np.arange(0, 2 * (ny + 1), 2, dtype=np.int64),
            np.array([2 * (nx + 1) * (ny + 1) - 1], dtype=np.int64),
        )
    else:  # cantilever: left edge clamped, mid-right downward load
        load_node = nx * (ny + 1) + (ny // 2)
        f_vec[2 * load_node + 1] = -1.0
        fixed = np.arange(0, 2 * (ny + 1), dtype=np.int64)

    all_dofs = np.arange(ndof, dtype=np.int64)
    free = np.setdiff1d(all_dofs, fixed)

    h_mat, hs = _build_sensitivity_filter(nx, ny, cfg.rmin)

    x = np.full(n_elem, cfg.volfrac, dtype=np.float64)
    history: list[float] = []
    converged = False
    iters = 0

    for it in range(1, cfg.max_iter + 1):
        iters = it
        stiff = e_min + (x ** penal) * (e0 - e_min)
        sk = np.outer(stiff, ke_flat).ravel()
        k_glob = csc_matrix((sk, (ik, jk)), shape=(ndof, ndof))

        u = np.zeros(ndof, dtype=np.float64)
        u[free] = spsolve(k_glob[free, :][:, free], f_vec[free])

        ue = u[edof_mat]
        ce = np.sum((ue @ ke) * ue, axis=1)
        compliance = float(np.sum(stiff * ce))
        history.append(compliance)

        dc = -penal * (x ** (penal - 1.0)) * (e0 - e_min) * ce
        dc_filt = (h_mat @ (x * dc)) / (hs * np.maximum(1e-3, x))

        x_new = _oc_update(x, dc_filt, cfg.volfrac)
        change = float(np.max(np.abs(x_new - x)))
        x = x_new
        if change <= 0.01:
            converged = True
            break

    # Final compliance evaluation at final density field if stopped before re-evaluating
    stiff_final = e_min + (x ** penal) * (e0 - e_min)
    sk_final = np.outer(stiff_final, ke_flat).ravel()
    k_final = csc_matrix((sk_final, (ik, jk)), shape=(ndof, ndof))
    u_final = np.zeros(ndof, dtype=np.float64)
    u_final[free] = spsolve(k_final[free, :][:, free], f_vec[free])
    ue_final = u_final[edof_mat]
    ce_final = np.sum((ue_final @ ke) * ue_final, axis=1)
    final_c = float(np.sum(stiff_final * ce_final))
    initial_c = history[0]
    reduction_pct = ((initial_c - final_c) / initial_c) * 100.0 if initial_c > 0.0 else 0.0

    # Reshape column-major element vector (nx, ny) -> (ny, nx) image grid
    grid = x.reshape((nx, ny)).T.copy()

    return TopologyOptResult(
        density_grid=grid,
        initial_compliance=initial_c,
        final_compliance=final_c,
        compliance_reduction_pct=reduction_pct,
        final_volfrac=float(grid.mean()),
        iterations=iters,
        converged=converged,
        compliance_history=tuple(history),
    )
