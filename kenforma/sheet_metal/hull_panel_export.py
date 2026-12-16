"""OCC B-Rep surface fitting, STEP export, and ASCII R12 DXF flat-pattern export for hull panels."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any, Sequence

import numpy as np

_MATERIAL_PRESETS: dict[str, tuple[list[float], float, float]] = {
    'press_brake': ([0.22, 0.24, 0.28, 1.0], 0.75, 0.35),
    'slip_roll': ([0.34, 0.38, 0.44, 1.0], 0.80, 0.28),
    'stamp': ([0.52, 0.42, 0.30, 1.0], 0.65, 0.32),
    'glass_lens': ([0.08, 0.12, 0.16, 0.55], 0.05, 0.08),
    'obsidian_armor': ([0.11, 0.12, 0.14, 1.0], 0.82, 0.30),
    'copper_brass': ([0.72, 0.45, 0.20, 1.0], 0.90, 0.22),
}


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
        bend_lines = list(getattr(panel, 'bend_lines_2d', ()))
        bend_count = int(getattr(panel, 'bend_count', 0))
        if bend_count >= 1 and not bend_lines:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            x_min, x_max = min(xs), max(xs)
            y_min, y_max = min(ys), max(ys)
            if (x_max - x_min) >= (y_max - y_min):
                y_mid = 0.5 * (y_min + y_max)
                bend_lines = [((x_min, y_mid), (x_max, y_mid))]
            else:
                x_mid = 0.5 * (x_min + x_max)
                bend_lines = [((x_mid, y_min), (x_mid, y_max))]
        for idx_b, ((bx1, by1), (bx2, by2)) in enumerate(bend_lines, start=1):
            lines.extend([
                '0', 'LINE', '8', 'BEND',
                '10', f'{bx1:.4f}', '20', f'{by1:.4f}', '30', '0.0',
                '11', f'{bx2:.4f}', '21', f'{by2:.4f}', '31', '0.0',
                '0', 'TEXT', '8', 'BEND',
                '10', f'{0.5 * (bx1 + bx2):.4f}', '20', f'{0.5 * (by1 + by2):.4f}', '30', '0.0',
                '40', '8.0', '1', f'{str(getattr(panel, "process_class", "bend")).upper()} LINE {idx_b}',
            ])
        lines.extend(['0', 'ENDSEC', '0', 'EOF', ''])
        out_file = dest_dir / f'{panel.name}.dxf'
        out_file.write_text('\n'.join(lines), encoding='utf-8')
        written[panel.name] = out_file
    return written


def export_panels_glb(panels: Sequence[Any], out_path: str | Path) -> Path:
    """Export all panels as a glTF 2.0 binary ``.glb`` preserving per-panel names & material tags."""
    bin_chunks: list[bytes] = []
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    mat_index_by_tag: dict[str, int] = {}
    meshes: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []
    byte_offset = 0

    def _get_material_idx(tag: str) -> int:
        if tag in mat_index_by_tag:
            return mat_index_by_tag[tag]
        rgba, metallic, roughness = _MATERIAL_PRESETS.get(
            tag, ([0.45, 0.48, 0.52, 1.0], 0.6, 0.4)
        )
        mat_obj: dict[str, Any] = {
            'name': tag,
            'pbrMetallicRoughness': {
                'baseColorFactor': rgba,
                'metallicFactor': metallic,
                'roughnessFactor': roughness,
            },
            'doubleSided': True,
        }
        if rgba[3] < 0.99:
            mat_obj['alphaMode'] = 'BLEND'
        idx = len(materials)
        materials.append(mat_obj)
        mat_index_by_tag[tag] = idx
        return idx

    for panel in panels:
        verts_mm = np.asarray(panel.vertices, dtype=np.float64)
        faces = np.asarray(panel.faces, dtype=np.uint32)
        if verts_mm.size == 0 or faces.size == 0:
            continue
        # glTF 2.0 coordinates are in meters
        verts_m = (verts_mm * 0.001).astype(np.float32)
        v_bytes = verts_m.tobytes()
        while len(v_bytes) % 4 != 0:
            v_bytes += b'\x00'
        pos_bv = len(buffer_views)
        buffer_views.append({'buffer': 0, 'byteOffset': byte_offset, 'byteLength': len(v_bytes), 'target': 34962})
        bin_chunks.append(v_bytes)
        byte_offset += len(v_bytes)

        pos_acc = len(accessors)
        accessors.append({
            'bufferView': pos_bv,
            'componentType': 5126,
            'count': int(verts_m.shape[0]),
            'type': 'VEC3',
            'min': [float(x) for x in np.min(verts_m, axis=0)],
            'max': [float(x) for x in np.max(verts_m, axis=0)],
        })

        idx_bytes = faces.reshape(-1).tobytes()
        while len(idx_bytes) % 4 != 0:
            idx_bytes += b'\x00'
        idx_bv = len(buffer_views)
        buffer_views.append({'buffer': 0, 'byteOffset': byte_offset, 'byteLength': len(idx_bytes), 'target': 34963})
        bin_chunks.append(idx_bytes)
        byte_offset += len(idx_bytes)

        idx_acc = len(accessors)
        accessors.append({
            'bufferView': idx_bv,
            'componentType': 5125,
            'count': int(faces.size),
            'type': 'SCALAR',
        })

        tag = str(getattr(panel, 'material_tag', '') or getattr(panel, 'process_class', 'default'))
        mat_idx = _get_material_idx(tag)
        mesh_idx = len(meshes)
        meshes.append({
            'name': str(panel.name),
            'primitives': [{'attributes': {'POSITION': pos_acc}, 'indices': idx_acc, 'material': mat_idx}],
        })
        nodes.append({
            'name': str(panel.name),
            'mesh': mesh_idx,
            'extras': {
                'material_tag': tag,
                'process_class': str(getattr(panel, 'process_class', 'press_brake')),
            },
        })

    if not nodes:
        raise ValueError('No non-empty panels to export to GLB')

    bin_buf = b''.join(bin_chunks)
    gltf = {
        'asset': {'version': '2.0', 'generator': 'Kenforma MasterHull'},
        'scene': 0,
        'scenes': [{'name': 'MasterHullPanels', 'nodes': list(range(len(nodes)))}],
        'nodes': nodes,
        'meshes': meshes,
        'materials': materials,
        'accessors': accessors,
        'bufferViews': buffer_views,
        'buffers': [{'byteLength': len(bin_buf)}],
    }
    json_bytes = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    while len(json_bytes) % 4 != 0:
        json_bytes += b' '

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
    header = struct.pack('<4sII', b'glTF', 2, total_len)
    c0 = struct.pack('<II', len(json_bytes), 0x4E4F534A) + json_bytes
    c1 = struct.pack('<II', len(bin_buf), 0x004E4942) + bin_buf

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(header + c0 + c1)
    return dest
