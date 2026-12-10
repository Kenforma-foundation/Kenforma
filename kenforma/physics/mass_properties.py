"""
kenforma.physics.mass_properties
================================
Exact signed-tetrahedron mesh mass properties, principal inertia tensor,
analytical primitive helpers, and rigid SE(3) Parallel-Axis-Theorem
assembly CoG / inertia rollup.

Pure Python + NumPy — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np
import pint

from kenforma.units import mm


def _require_length_mm(
    val,
    name: str,
    *,
    allow_zero: bool = True,
    allow_negative: bool = False,
) -> float:
    if not isinstance(val, pint.Quantity):
        raise TypeError(
            f'{name} requires a Pint length Quantity (e.g. 10.0 * mm), '
            f'got {type(val).__name__}.'
        )
    try:
        mag = float(val.to(mm).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(f'{name} requires a length Quantity, got {val.dimensionality}.') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if not allow_negative and mag < 0.0:
        raise ValueError(f'{name} must be >= 0, got {val!r}.')
    if not allow_zero and mag <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val!r}.')
    return mag


def _require_density(density_kg_m3: float) -> float:
    d = float(density_kg_m3)
    if not math.isfinite(d) or d <= 0.0:
        raise ValueError(f'density_kg_m3 must be finite and > 0, got {density_kg_m3!r}.')
    return d


def _center_mm(center) -> tuple[float, float, float]:
    if center is None:
        return (0.0, 0.0, 0.0)
    if isinstance(center, (str, bytes)) or not hasattr(center, '__iter__'):
        raise TypeError('center must be a 3-tuple of Pint length Quantities.')
    elems = list(center)
    if len(elems) != 3:
        raise ValueError(f'center must have 3 coordinates, got {len(elems)}.')
    return (
        _require_length_mm(elems[0], 'center[0]', allow_negative=True),
        _require_length_mm(elems[1], 'center[1]', allow_negative=True),
        _require_length_mm(elems[2], 'center[2]', allow_negative=True),
    )


def _principal_decomposition(
    inertia_cog: np.ndarray,
) -> tuple[tuple[float, float, float], tuple[tuple[float, float, float], ...]]:
    sym = 0.5 * (inertia_cog + inertia_cog.T)
    eigvals, eigvecs = np.linalg.eigh(sym)
    # Enforce right-handed orthonormal frame (det == +1)
    if float(np.linalg.det(eigvecs)) < 0.0:
        eigvecs[:, 2] *= -1.0
    moments = tuple(float(max(0.0, v)) for v in eigvals)
    axes = tuple(tuple(float(eigvecs[r, c]) for c in range(3)) for r in range(3))
    return moments, axes


def _mat3_to_tuples(m: np.ndarray) -> tuple[tuple[float, float, float], ...]:
    return tuple(tuple(float(m[r, c]) for c in range(3)) for r in range(3))


@dataclass(frozen=True)
class MassProperties:
    """Rigid-body mass properties in mm / kg / kg·mm²."""

    volume_mm3: float
    surface_area_mm2: float
    mass_kg: float
    cog_mm: tuple[float, float, float]
    inertia_origin_kg_mm2: tuple[tuple[float, float, float], ...]
    inertia_cog_kg_mm2: tuple[tuple[float, float, float], ...]
    principal_moments_kg_mm2: tuple[float, float, float]
    principal_axes: tuple[tuple[float, float, float], ...]

    def to_dict(self) -> dict:
        return {
            'volume_mm3': self.volume_mm3,
            'surface_area_mm2': self.surface_area_mm2,
            'mass_kg': self.mass_kg,
            'cog_mm': list(self.cog_mm),
            'inertia_origin_kg_mm2': [list(row) for row in self.inertia_origin_kg_mm2],
            'inertia_cog_kg_mm2': [list(row) for row in self.inertia_cog_kg_mm2],
            'principal_moments_kg_mm2': list(self.principal_moments_kg_mm2),
            'principal_axes': [list(row) for row in self.principal_axes],
        }


def _build_mass_props(
    volume_mm3: float,
    surface_area_mm2: float,
    mass_kg: float,
    cog: np.ndarray,
    inertia_cog: np.ndarray,
) -> MassProperties:
    sym_cog = 0.5 * (inertia_cog + inertia_cog.T)
    shift = float(np.dot(cog, cog)) * np.eye(3) - np.outer(cog, cog)
    inertia_orig = sym_cog + mass_kg * shift
    moments, axes = _principal_decomposition(sym_cog)
    return MassProperties(
        volume_mm3=float(volume_mm3),
        surface_area_mm2=float(surface_area_mm2),
        mass_kg=float(mass_kg),
        cog_mm=(float(cog[0]), float(cog[1]), float(cog[2])),
        inertia_origin_kg_mm2=_mat3_to_tuples(inertia_orig),
        inertia_cog_kg_mm2=_mat3_to_tuples(sym_cog),
        principal_moments_kg_mm2=moments,
        principal_axes=axes,
    )


def _verify_closed_mesh(triangles: np.ndarray, n_verts: int) -> None:
    if triangles.ndim != 2 or triangles.shape[1] != 3 or triangles.shape[0] < 4:
        raise ValueError('Mesh must have shape (F, 3) with at least 4 triangles.')
    if int(triangles.min()) < 0 or int(triangles.max()) >= n_verts:
        raise ValueError('Triangle vertex indices out of range.')

    edge_counts: dict[tuple[int, int], int] = {}
    for tri in triangles:
        i0, i1, i2 = int(tri[0]), int(tri[1]), int(tri[2])
        if i0 == i1 or i1 == i2 or i2 == i0:
            raise ValueError('Mesh contains a degenerate triangle with repeated vertices.')
        for u, v in ((i0, i1), (i1, i2), (i2, i0)):
            key = (u, v) if u < v else (v, u)
            edge_counts[key] = edge_counts.get(key, 0) + 1
    if any(cnt % 2 != 0 for cnt in edge_counts.values()):
        raise ValueError('Mesh is not closed (open boundary edges detected).')


def compute_mesh_mass_properties(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    triangles: Sequence[Sequence[int]] | np.ndarray,
    density_kg_m3: float,
) -> MassProperties:
    """Compute exact mass properties of a closed triangle mesh in millimetres.

    Uses the exact signed-tetrahedron divergence theorem for volume, CoG,
    and second-moment covariance matrix about the origin, then shifts to
    the center of gravity via the Parallel Axis Theorem.
    """
    rho_kg_m3 = _require_density(density_kg_m3)
    verts = np.asarray(vertices, dtype=float)
    tris = np.asarray(triangles, dtype=int)
    if verts.ndim != 2 or verts.shape[1] != 3 or verts.shape[0] < 4:
        raise ValueError('vertices must have shape (V, 3) with V >= 4.')
    if not np.all(np.isfinite(verts)):
        raise ValueError('vertices must contain only finite coordinates.')
    _verify_closed_mesh(tris, verts.shape[0])

    a = verts[tris[:, 0]]
    b = verts[tris[:, 1]]
    c = verts[tris[:, 2]]

    cross_bc = np.cross(b, c)
    v_t = np.einsum('ij,ij->i', a, cross_bc) / 6.0  # signed tetrahedron volumes (mm^3)
    vol_mm3 = float(np.sum(v_t))
    if vol_mm3 <= 1e-12:
        raise ValueError(
            f'Mesh has non-positive volume ({vol_mm3:.6g} mm^3); '
            'check outward CCW winding or degenerate geometry.'
        )

    area_vec = np.cross(b - a, c - a)
    surf_area_mm2 = float(0.5 * np.sum(np.linalg.norm(area_vec, axis=1)))

    # Centroid = sum(v_t * (a + b + c) / 4) / V
    cog = np.sum(v_t[:, None] * (a + b + c), axis=0) / (4.0 * vol_mm3)

    # Exact unit-density covariance matrix about origin:
    # C_O = sum (v_t / 20) * (2*(aa^T + bb^T + cc^T) + ab^T + ba^T + bc^T + cb^T + ca^T + ac^T)
    aa = np.einsum('i,ij,ik->jk', v_t, a, a)
    bb = np.einsum('i,ij,ik->jk', v_t, b, b)
    cc = np.einsum('i,ij,ik->jk', v_t, c, c)
    ab = np.einsum('i,ij,ik->jk', v_t, a, b)
    bc = np.einsum('i,ij,ik->jk', v_t, b, c)
    ca = np.einsum('i,ij,ik->jk', v_t, c, a)
    cov_orig = (2.0 * (aa + bb + cc) + ab + ab.T + bc + bc.T + ca + ca.T) / 20.0

    rho_kg_mm3 = rho_kg_m3 * 1e-9
    mass_kg = rho_kg_mm3 * vol_mm3
    cov_mass = rho_kg_mm3 * cov_orig
    inertia_orig = float(np.trace(cov_mass)) * np.eye(3) - cov_mass

    shift = float(np.dot(cog, cog)) * np.eye(3) - np.outer(cog, cog)
    inertia_cog = 0.5 * ((inertia_orig - mass_kg * shift) + (inertia_orig - mass_kg * shift).T)
    moments, axes = _principal_decomposition(inertia_cog)

    return MassProperties(
        volume_mm3=vol_mm3,
        surface_area_mm2=surf_area_mm2,
        mass_kg=mass_kg,
        cog_mm=(float(cog[0]), float(cog[1]), float(cog[2])),
        inertia_origin_kg_mm2=_mat3_to_tuples(inertia_orig),
        inertia_cog_kg_mm2=_mat3_to_tuples(inertia_cog),
        principal_moments_kg_mm2=moments,
        principal_axes=axes,
    )


@dataclass(frozen=True)
class ComponentPlacement:
    """Rigid SE(3) placement of a component's ``MassProperties`` in an assembly."""

    name: str
    mass_props: MassProperties
    translation_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_matrix: Optional[Sequence[Sequence[float]]] = None

    def __post_init__(self) -> None:
        if len(self.translation_mm) != 3 or not all(
            math.isfinite(float(v)) for v in self.translation_mm
        ):
            raise ValueError('ComponentPlacement.translation_mm must have 3 finite floats.')
        if self.rotation_matrix is not None:
            r = np.asarray(self.rotation_matrix, dtype=float)
            if r.shape != (3, 3) or not np.all(np.isfinite(r)):
                raise ValueError('ComponentPlacement.rotation_matrix must be a finite 3x3 matrix.')
            if not np.allclose(r.T @ r, np.eye(3), atol=1e-5) or abs(float(np.linalg.det(r)) - 1.0) > 1e-4:
                raise ValueError('ComponentPlacement.rotation_matrix must be a proper SO(3) rotation.')


def combine_assembly_mass_properties(
    components: Sequence[ComponentPlacement],
) -> MassProperties:
    """Roll up multi-body assembly mass, CoG, and inertia via SE(3) + Steiner's theorem."""
    comp_list = list(components)
    if not comp_list:
        raise ValueError('combine_assembly_mass_properties requires at least one component.')

    total_vol = 0.0
    total_area = 0.0
    total_mass = 0.0
    weighted_cog = np.zeros(3, dtype=float)
    placed: list[tuple[float, np.ndarray, np.ndarray]] = []

    for comp in comp_list:
        mp = comp.mass_props
        r_mat = np.eye(3) if comp.rotation_matrix is None else np.asarray(comp.rotation_matrix, dtype=float)
        t_vec = np.asarray(comp.translation_mm, dtype=float)
        local_cog = np.asarray(mp.cog_mm, dtype=float)
        world_cog = r_mat @ local_cog + t_vec
        local_i = np.asarray(mp.inertia_cog_kg_mm2, dtype=float)
        world_i_cog = r_mat @ local_i @ r_mat.T

        total_vol += mp.volume_mm3
        total_area += mp.surface_area_mm2
        total_mass += mp.mass_kg
        weighted_cog += mp.mass_kg * world_cog
        placed.append((mp.mass_kg, world_cog, world_i_cog))

    if total_mass <= 0.0:
        raise ValueError('Combined assembly mass must be > 0.')

    asm_cog = weighted_cog / total_mass
    asm_i_cog = np.zeros((3, 3), dtype=float)
    for m_k, c_k, i_k in placed:
        d = c_k - asm_cog
        asm_i_cog += i_k + m_k * (float(np.dot(d, d)) * np.eye(3) - np.outer(d, d))

    return _build_mass_props(total_vol, total_area, total_mass, asm_cog, asm_i_cog)


def box_mass_properties(
    dx: pint.Quantity,
    dy: pint.Quantity,
    dz: pint.Quantity,
    density_kg_m3: float,
    *,
    center=None,
) -> MassProperties:
    """Analytical mass properties of an axis-aligned rectangular box."""
    lx = _require_length_mm(dx, 'box_mass_properties.dx', allow_zero=False)
    ly = _require_length_mm(dy, 'box_mass_properties.dy', allow_zero=False)
    lz = _require_length_mm(dz, 'box_mass_properties.dz', allow_zero=False)
    rho = _require_density(density_kg_m3)
    cog = np.asarray(_center_mm(center), dtype=float)

    vol = lx * ly * lz
    area = 2.0 * (lx * ly + ly * lz + lz * lx)
    mass = rho * 1e-9 * vol
    ixx = (mass / 12.0) * (ly * ly + lz * lz)
    iyy = (mass / 12.0) * (lx * lx + lz * lz)
    izz = (mass / 12.0) * (lx * lx + ly * ly)
    return _build_mass_props(vol, area, mass, cog, np.diag([ixx, iyy, izz]))


def cylinder_mass_properties(
    radius: pint.Quantity,
    height: pint.Quantity,
    density_kg_m3: float,
    *,
    axis: str = 'z',
    center=None,
) -> MassProperties:
    """Analytical mass properties of a solid circular cylinder along ``x``/``y``/``z``."""
    r = _require_length_mm(radius, 'cylinder_mass_properties.radius', allow_zero=False)
    h = _require_length_mm(height, 'cylinder_mass_properties.height', allow_zero=False)
    rho = _require_density(density_kg_m3)
    ax = str(axis).lower()
    if ax not in ('x', 'y', 'z'):
        raise ValueError(f"cylinder_mass_properties.axis must be 'x', 'y', or 'z', got {axis!r}.")
    cog = np.asarray(_center_mm(center), dtype=float)

    vol = math.pi * r * r * h
    area = 2.0 * math.pi * r * (r + h)
    mass = rho * 1e-9 * vol
    i_axial = 0.5 * mass * r * r
    i_trans = (mass / 12.0) * (3.0 * r * r + h * h)
    if ax == 'x':
        diag = [i_axial, i_trans, i_trans]
    elif ax == 'y':
        diag = [i_trans, i_axial, i_trans]
    else:
        diag = [i_trans, i_trans, i_axial]
    return _build_mass_props(vol, area, mass, cog, np.diag(diag))
