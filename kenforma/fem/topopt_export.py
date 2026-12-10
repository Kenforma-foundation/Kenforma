"""Generative Design to Additive Manufacturing Export Bridge.

Pure-Python + NumPy (zero OCC/Qt/gmsh imports) bridge converting a 2D SIMP
:class:`kenforma.fem.topology_opt.TopologyOptResult` density grid into a
watertight, outward-oriented 3D manifold triangle mesh (omitting internal
shared faces between adjacent solid cells), exporting binary STL and OPC/ZIP
``.3mf`` files, and computing print mass/time/cost via
:func:`kenforma.additive.build_prep.estimate_am_build`.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any

import numpy as np

from kenforma.additive.build_prep import BuildEstimateResult, estimate_am_build
from kenforma.additive.export_3mf_stl import export_3mf, export_binary_stl
from kenforma.physics.mass_properties import compute_mesh_mass_properties

__all__ = [
    'TopOptMeshExportResult',
    'extrude_topopt_to_mesh',
    'export_topopt_for_am',
]


def _req_positive(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a positive number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


def _extract_density_grid(topopt_result: Any) -> np.ndarray:
    raw = getattr(topopt_result, 'density_grid', topopt_result)
    arr = np.asarray(raw, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[0] < 1 or arr.shape[1] < 1:
        raise ValueError(f'density_grid must be a non-empty 2D array, got shape {arr.shape}.')
    if not np.isfinite(arr).all():
        raise ValueError('density_grid must contain only finite values.')
    return arr


@dataclass(frozen=True)
class TopOptMeshExportResult:
    """Watertight 3D mesh metrics, STL/3MF paths, and AM build estimate."""

    solid_cell_count: int
    vertex_count: int
    triangle_count: int
    volume_mm3: float
    surface_area_mm2: float
    stl_path: str
    threemf_path: str
    build_estimate: BuildEstimateResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'solid_cell_count': self.solid_cell_count,
            'vertex_count': self.vertex_count,
            'triangle_count': self.triangle_count,
            'volume_mm3': round(self.volume_mm3, 6),
            'surface_area_mm2': round(self.surface_area_mm2, 6),
            'stl_path': self.stl_path,
            'threemf_path': self.threemf_path,
            'build_estimate': self.build_estimate.to_dict(),
        }


def extrude_topopt_to_mesh(
    topopt_result: Any,
    cell_size_mm: float = 2.0,
    extrusion_depth_mm: float = 10.0,
    density_threshold: float = 0.5,
) -> tuple[np.ndarray, np.ndarray]:
    """Extrude a 2D SIMP density grid into a watertight, outward-oriented 3D mesh.

    Emits ONLY exterior boundary quads (2 triangles per exposed face),
    skipping internal shared faces between adjacent solid cells so the
    resulting triangle mesh is strictly closed, 2-manifold (away from
    checkerboard vertex pinches), and preserves exact analytical volume
    ``N_solid * cell_size_mm**2 * extrusion_depth_mm``.
    """
    cell = _req_positive(cell_size_mm, 'cell_size_mm')
    depth = _req_positive(extrusion_depth_mm, 'extrusion_depth_mm')
    if isinstance(density_threshold, bool) or not isinstance(density_threshold, (int, float)):
        raise TypeError(
            f'density_threshold must be a number in (0, 1], got {type(density_threshold).__name__}.'
        )
    thresh = float(density_threshold)
    if not math.isfinite(thresh) or not (0.0 < thresh <= 1.0):
        raise ValueError(f'density_threshold must lie in (0, 1], got {density_threshold!r}.')

    grid = _extract_density_grid(topopt_result)
    solid = grid >= thresh
    if not bool(solid.any()):
        raise ValueError(
            f'No solid cells meet density_threshold={thresh} (max density={float(grid.max()):.4f}).'
        )

    ny, nx = solid.shape
    vert_map: dict[tuple[int, int, int], int] = {}
    verts_list: list[tuple[float, float, float]] = []
    tris_list: list[tuple[int, int, int]] = []

    def _vid(ix: int, iy: int, iz: int) -> int:
        key = (ix, iy, iz)
        existing = vert_map.get(key)
        if existing is not None:
            return existing
        idx = len(verts_list)
        vert_map[key] = idx
        verts_list.append((ix * cell, iy * cell, iz * depth))
        return idx

    def _add_quad(a: int, b: int, c: int, d: int) -> None:
        tris_list.append((a, b, c))
        tris_list.append((a, c, d))

    for row in range(ny):
        iy = ny - 1 - row
        for col in range(nx):
            if not solid[row, col]:
                continue
            b00 = _vid(col, iy, 0)
            b10 = _vid(col + 1, iy, 0)
            b11 = _vid(col + 1, iy + 1, 0)
            b01 = _vid(col, iy + 1, 0)
            t00 = _vid(col, iy, 1)
            t10 = _vid(col + 1, iy, 1)
            t11 = _vid(col + 1, iy + 1, 1)
            t01 = _vid(col, iy + 1, 1)

            # Top (+Z) and bottom (-Z) exterior faces
            _add_quad(t00, t10, t11, t01)
            _add_quad(b00, b01, b11, b10)

            # Right (+X) exterior face
            if col == nx - 1 or not solid[row, col + 1]:
                _add_quad(b10, b11, t11, t10)
            # Left (-X) exterior face
            if col == 0 or not solid[row, col - 1]:
                _add_quad(b00, t00, t01, b01)
            # North (+Y, row - 1) exterior face
            if row == 0 or not solid[row - 1, col]:
                _add_quad(b01, t01, t11, b11)
            # South (-Y, row + 1) exterior face
            if row == ny - 1 or not solid[row + 1, col]:
                _add_quad(b00, b10, t10, t00)

    return (
        np.asarray(verts_list, dtype=np.float64),
        np.asarray(tris_list, dtype=np.int64),
    )


def export_topopt_for_am(
    topopt_result: Any,
    out_dir: str | Path,
    stem: str = 'topopt_part',
    cell_size_mm: float = 2.0,
    extrusion_depth_mm: float = 10.0,
    density_threshold: float = 0.5,
    am_process: str = 'fdm_pla',
) -> TopOptMeshExportResult:
    """Extrude a SIMP result to a watertight mesh, write STL + 3MF, and estimate AM build."""
    if not isinstance(stem, str) or not stem.strip():
        raise ValueError('stem must be a non-empty string.')

    grid = _extract_density_grid(topopt_result)
    verts, tris = extrude_topopt_to_mesh(
        grid,
        cell_size_mm=cell_size_mm,
        extrusion_depth_mm=extrusion_depth_mm,
        density_threshold=density_threshold,
    )
    solid_cells = int(np.sum(grid >= float(density_threshold)))

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    stl_file = out_path / f'{stem}.stl'
    threemf_file = out_path / f'{stem}.3mf'

    export_binary_stl(verts, tris, stl_file)
    export_3mf(verts, tris, threemf_file, part_name=stem)

    mp = compute_mesh_mass_properties(verts, tris, density_kg_m3=1000.0)
    build_est = estimate_am_build(verts, tris, process=am_process)

    return TopOptMeshExportResult(
        solid_cell_count=solid_cells,
        vertex_count=int(verts.shape[0]),
        triangle_count=int(tris.shape[0]),
        volume_mm3=float(mp.volume_mm3),
        surface_area_mm2=float(mp.surface_area_mm2),
        stl_path=str(stl_file),
        threemf_path=str(threemf_file),
        build_estimate=build_est,
    )
