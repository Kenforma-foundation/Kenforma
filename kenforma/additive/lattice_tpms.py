"""Additive Manufacturing v2: Architected Lattice & TPMS Metamaterial Engine.

Pure Python + NumPy (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`evaluate_tpms_field` — implicit Triply Periodic Minimal Surface
   (``gyroid``, ``schwarz_p``, ``diamond``) evaluation in ``sheet``
   (``|f| <= t``) or ``solid_network`` (``f <= t``) modes with relative
   density, porosity %, and solid volume (mm^3) under strict Pint validation.
2. :func:`compute_gibson_ashby_properties` — Gibson-Ashby cellular scaling
   for ``bending_dominated`` vs ``stretch_dominated`` lattices returning
   effective modulus, yield strength, density, specific stiffness, and weight
   savings %.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

VALID_TPMS_SURFACES = ('gyroid', 'schwarz_p', 'diamond')
VALID_TPMS_MODES = ('sheet', 'solid_network')
VALID_LATTICE_BEHAVIORS = ('bending_dominated', 'stretch_dominated')


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.')
    try:
        out = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


# ---------------------------------------------------------------------------
# 1. Implicit TPMS Field Evaluator
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TPMSFieldResult:
    """Evaluated TPMS lattice volume, relative density, and porosity metrics."""

    surface_type: str
    mode: str
    cell_size_mm: float
    box_dims_mm: tuple[float, float, float]
    grid_n: int
    wall_threshold: float
    relative_density: float
    porosity_pct: float
    bounding_volume_mm3: float
    solid_volume_mm3: float
    field_min: float
    field_max: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'surface_type': self.surface_type,
            'mode': self.mode,
            'cell_size_mm': round(self.cell_size_mm, 4),
            'box_dims_mm': [round(v, 4) for v in self.box_dims_mm],
            'grid_n': self.grid_n,
            'wall_threshold': round(self.wall_threshold, 6),
            'relative_density': round(self.relative_density, 6),
            'porosity_pct': round(self.porosity_pct, 4),
            'bounding_volume_mm3': round(self.bounding_volume_mm3, 4),
            'solid_volume_mm3': round(self.solid_volume_mm3, 4),
        }


def _tpms_values(surface_type: str, X: np.ndarray, Y: np.ndarray, Z: np.ndarray) -> np.ndarray:
    if surface_type == 'gyroid':
        return np.sin(X) * np.cos(Y) + np.sin(Y) * np.cos(Z) + np.sin(Z) * np.cos(X)
    if surface_type == 'schwarz_p':
        return np.cos(X) + np.cos(Y) + np.cos(Z)
    # diamond (Schwarz-D)
    sx, cx = np.sin(X), np.cos(X)
    sy, cy = np.sin(Y), np.cos(Y)
    sz, cz = np.sin(Z), np.cos(Z)
    return sx * sy * sz + sx * cy * cz + cx * sy * cz + cx * cy * sz


def evaluate_tpms_field(
    surface_type: str,
    cell_size: Any,
    box_dims: Sequence[Any],
    *,
    grid_n: int = 12,
    wall_threshold: float = 0.3,
    mode: str = 'sheet',
) -> TPMSFieldResult:
    """Evaluate a Gyroid, Schwarz-P, or Diamond TPMS field over *box_dims*."""
    st = str(surface_type).lower()
    if st not in VALID_TPMS_SURFACES:
        raise ValueError(f'surface_type must be one of {VALID_TPMS_SURFACES}, got {surface_type!r}.')
    md = str(mode).lower()
    if md not in VALID_TPMS_MODES:
        raise ValueError(f'mode must be one of {VALID_TPMS_MODES}, got {mode!r}.')

    cell_mm = _req_len_mm(cell_size, 'cell_size')
    if isinstance(box_dims, (str, bytes)) or not hasattr(box_dims, '__len__') or len(box_dims) != 3:
        raise TypeError('box_dims must be a 3-tuple of length Quantities.')
    dims = (
        _req_len_mm(box_dims[0], 'box_dims[0]'),
        _req_len_mm(box_dims[1], 'box_dims[1]'),
        _req_len_mm(box_dims[2], 'box_dims[2]'),
    )
    if isinstance(grid_n, bool) or not isinstance(grid_n, int) or grid_n < 2:
        raise ValueError(f'grid_n must be an integer >= 2, got {grid_n!r}.')
    thresh = float(wall_threshold)
    if not math.isfinite(thresh):
        raise ValueError('wall_threshold must be finite.')
    if md == 'sheet' and thresh < 0.0:
        raise ValueError('wall_threshold must be >= 0 for sheet mode.')

    # Cell-centered uniform sampling preserves exact periodic symmetry
    idx = (np.arange(grid_n, dtype=np.float64) + 0.5) / float(grid_n)
    k = (2.0 * math.pi) / cell_mm
    xs = idx * dims[0] * k
    ys = idx * dims[1] * k
    zs = idx * dims[2] * k
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing='ij')

    f = _tpms_values(st, X, Y, Z)
    mask = (np.abs(f) <= thresh) if md == 'sheet' else (f <= thresh)
    rel_density = float(np.mean(mask))
    bbox_vol = dims[0] * dims[1] * dims[2]
    solid_vol = rel_density * bbox_vol

    return TPMSFieldResult(
        surface_type=st,
        mode=md,
        cell_size_mm=cell_mm,
        box_dims_mm=dims,
        grid_n=grid_n,
        wall_threshold=thresh,
        relative_density=rel_density,
        porosity_pct=(1.0 - rel_density) * 100.0,
        bounding_volume_mm3=bbox_vol,
        solid_volume_mm3=solid_vol,
        field_min=float(f.min()),
        field_max=float(f.max()),
    )


# ---------------------------------------------------------------------------
# 2. Gibson-Ashby Cellular Metamaterial Scaling
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GibsonAshbyResult:
    """Effective mechanical & mass-savings properties via Gibson-Ashby scaling."""

    behavior: str
    relative_density: float
    modulus_exponent: float
    strength_exponent: float
    effective_modulus_gpa: float
    effective_yield_mpa: float
    effective_density_g_cm3: float
    specific_stiffness_mpa_per_g_cm3: float
    weight_savings_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'behavior': self.behavior,
            'relative_density': round(self.relative_density, 6),
            'modulus_exponent': self.modulus_exponent,
            'strength_exponent': self.strength_exponent,
            'effective_modulus_gpa': round(self.effective_modulus_gpa, 4),
            'effective_yield_mpa': round(self.effective_yield_mpa, 4),
            'effective_density_g_cm3': round(self.effective_density_g_cm3, 4),
            'specific_stiffness_mpa_per_g_cm3': round(self.specific_stiffness_mpa_per_g_cm3, 3),
            'weight_savings_pct': round(self.weight_savings_pct, 4),
        }


def compute_gibson_ashby_properties(
    relative_density: float,
    solid_modulus_gpa: float,
    solid_yield_mpa: float,
    solid_density_g_cm3: float,
    *,
    behavior: str = 'bending_dominated',
    c1: float = 1.0,
    c2: float = 0.3,
) -> GibsonAshbyResult:
    """Compute effective lattice stiffness, yield strength, and weight savings."""
    beh = str(behavior).lower()
    if beh not in VALID_LATTICE_BEHAVIORS:
        raise ValueError(f'behavior must be one of {VALID_LATTICE_BEHAVIORS}, got {behavior!r}.')
    rd = float(relative_density)
    if not math.isfinite(rd) or not (0.0 < rd <= 1.0):
        raise ValueError(f'relative_density must be in (0, 1], got {relative_density!r}.')
    if solid_modulus_gpa <= 0.0 or solid_yield_mpa <= 0.0 or solid_density_g_cm3 <= 0.0:
        raise ValueError('Solid material properties must be > 0.')
    if c1 <= 0.0 or c2 <= 0.0:
        raise ValueError('Gibson-Ashby coefficients c1 and c2 must be > 0.')

    n_e = 2.0 if beh == 'bending_dominated' else 1.0
    n_s = 1.5 if beh == 'bending_dominated' else 1.0

    e_eff = float(c1) * float(solid_modulus_gpa) * (rd ** n_e)
    sig_eff = float(c2) * float(solid_yield_mpa) * (rd ** n_s)
    rho_eff = float(solid_density_g_cm3) * rd
    spec_stiff = (e_eff * 1000.0) / rho_eff
    wt_save = (1.0 - rd) * 100.0

    return GibsonAshbyResult(
        behavior=beh,
        relative_density=rd,
        modulus_exponent=n_e,
        strength_exponent=n_s,
        effective_modulus_gpa=e_eff,
        effective_yield_mpa=sig_eff,
        effective_density_g_cm3=rho_eff,
        specific_stiffness_mpa_per_g_cm3=spec_stiff,
        weight_savings_pct=wt_save,
    )
