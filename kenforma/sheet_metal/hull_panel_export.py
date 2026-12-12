"""OCC B-Rep surface fitting, STEP export, and ASCII R12 DXF flat-pattern export for hull panels."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import numpy as np


def _fit_poly_coefs(uv: np.ndarray, w: np.ndarray) -> tuple[float, float, np.ndarray]:
    """Fit a bicubic polynomial surface w(u, v) in normalized PCA coordinates."""
    u, v = uv[:, 0], uv[:, 1]
    su = max(float(np.std(u)), 1e-6)
    sv = max(float(np.std(v)), 1e-6)
    un, vn = u / su, v / sv
    basis = np.column_stack([
        np.ones_like(un), un, vn,
        un * un, un * vn, vn * vn,
        un ** 3, (un ** 2) * vn, un * (vn ** 2), vn ** 3,
    ])
    coef, _, _, _ = np.linalg.lstsq(basis, w, rcond=None)
    return su, sv, coef


def build_occ_panel_solid(panel: Any, thickness_mm: float) -> Any:
    """Lazily fit an OCC B-Rep surface (planar / ruled / B-spline) and thicken by thickness_mm."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSplineSurface
    from OCC.Core.gp import gp_Pnt, gp_Vec
    from OCC.Core.TColgp import TColgp_Array2OfPnt

    verts = panel.vertices
    centroid = np.mean(verts, axis=0)
    _, _, vt = np.linalg.svd(verts - centroid, full_matrices=False)
    u_axis, v_axis, n_axis = vt[0], vt[1], vt[2]
    proj_u = (verts - centroid) @ u_axis
    proj_v = (verts - centroid) @ v_axis
    proj_w = (verts - centroid) @ n_axis

    nu, nv = 6, 6
    u_grid = np.linspace(float(np.min(proj_u)), float(np.max(proj_u)), nu)
    v_grid = np.linspace(float(np.min(proj_v)), float(np.max(proj_v)), nv)

    if panel.process_class == 'press_brake':
        w_grid = np.zeros((nu, nv), dtype=np.float64)
    elif panel.process_class == 'slip_roll':
        deg = min(2, max(1, len(proj_v) - 1))
        w_1d = np.polyval(np.polyfit(proj_v, proj_w, deg=deg), v_grid)
        w_grid = np.tile(w_1d[None, :], (nu, 1))
    else:
        su, sv, coef = _fit_poly_coefs(np.column_stack([proj_u, proj_v]), proj_w)
        w_grid = np.zeros((nu, nv), dtype=np.float64)
        for i, ug in enumerate(u_grid):
            for j, vg in enumerate(v_grid):
                un, vn = ug / su, vg / sv
                w_grid[i, j] = float(
                    coef[0] + coef[1] * un + coef[2] * vn
                    + coef[3] * un * un + coef[4] * un * vn + coef[5] * vn * vn
                    + coef[6] * un ** 3 + coef[7] * un * un * vn
                    + coef[8] * un * vn * vn + coef[9] * vn ** 3
                )

    arr = TColgp_Array2OfPnt(1, nu, 1, nv)
    for i in range(nu):
        for j in range(nv):
            pt = centroid + u_grid[i] * u_axis + v_grid[j] * v_axis + w_grid[i, j] * n_axis
            arr.SetValue(i + 1, j + 1, gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2])))

    surf = GeomAPI_PointsToBSplineSurface(arr, 2, 3).Surface()
    face = BRepBuilderAPI_MakeFace(surf, 1e-4).Face()
    thick_vec = gp_Vec(
        float(-n_axis[0] * thickness_mm),
        float(-n_axis[1] * thickness_mm),
        float(-n_axis[2] * thickness_mm),
    )
    return BRepPrimAPI_MakePrism(face, thick_vec).Shape()


def export_panels_step(panels: Sequence[Any], out_path: str | Path) -> Path:
    """Build OCC B-Rep solids for all panels and write a combined STEP file."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    comp = TopoDS_Compound()
    builder.MakeCompound(comp)
    for panel in panels:
        shape = (
            panel.occ_shape
            if panel.occ_shape is not None
            else build_occ_panel_solid(panel, panel.thickness_mm)
        )
        panel.occ_shape = shape
        builder.Add(comp, shape)

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(comp, STEPControl_AsIs)
    status = writer.Write(str(dest))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'STEP export failed for {dest} (status={status})')
    return dest


def export_panels_dxf_pack(panels: Sequence[Any], out_dir: str | Path) -> dict[str, Path]:
    """Write ASCII R12 DXF flat patterns for all developable (press_brake & slip_roll) panels."""
    dest_dir = Path(out_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for panel in panels:
        if not panel.dxf_ready or len(panel.flat_outline_2d) < 3:
            continue
        pts = panel.flat_outline_2d
        lines = ['0', 'SECTION', '2', 'HEADER', '0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES']
        n = len(pts)
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            lines.extend([
                '0', 'LINE', '8', 'OUTLINE',
                '10', f'{x1:.4f}', '20', f'{y1:.4f}', '30', '0.0',
                '11', f'{x2:.4f}', '21', f'{y2:.4f}', '31', '0.0',
            ])
        for (bx1, by1), (bx2, by2) in panel.bend_lines_2d:
            lines.extend([
                '0', 'LINE', '8', 'BEND_LINES',
                '10', f'{bx1:.4f}', '20', f'{by1:.4f}', '30', '0.0',
                '11', f'{bx2:.4f}', '21', f'{by2:.4f}', '31', '0.0',
            ])
        lines.extend(['0', 'ENDSEC', '0', 'EOF', ''])
        out_file = dest_dir / f'{panel.name}.dxf'
        out_file.write_text('\n'.join(lines), encoding='utf-8')
        written[panel.name] = out_file
    return written
