"""Tests for Issue #70 Feature 1: Master-Hull -> Manufacturable Sheet-Metal Panel Extractor."""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import numpy as np
import pytest

from kenforma.sheet_metal import MasterHull, PanelSpec
from kenforma.units import mm


def _make_grid_mesh(
    x_vals: np.ndarray,
    y_vals: np.ndarray,
    z_fn,
) -> tuple[np.ndarray, np.ndarray]:
    """Build a structured triangle mesh on (x_vals, y_vals) with height z_fn(x, y)."""
    nx, ny = len(x_vals), len(y_vals)
    verts = []
    for x in x_vals:
        for y in y_vals:
            verts.append((float(x), float(y), float(z_fn(float(x), float(y)))))
    faces = []
    for i in range(nx - 1):
        for j in range(ny - 1):
            a = i * ny + j
            b = (i + 1) * ny + j
            c = (i + 1) * ny + (j + 1)
            d = i * ny + (j + 1)
            faces.append((a, b, c))
            faces.append((a, c, d))
    return np.asarray(verts, dtype=np.float64), np.asarray(faces, dtype=np.int32)


def _write_glb(path: Path, verts_m: np.ndarray, faces: np.ndarray) -> Path:
    """Write a minimal valid glTF 2.0 binary (.glb) file for loader testing."""
    v_bytes = verts_m.astype(np.float32).tobytes()
    f_bytes = faces.astype(np.uint32).tobytes()
    bin_buf = v_bytes + f_bytes
    while len(bin_buf) % 4 != 0:
        bin_buf += b'\x00'

    gltf = {
        'asset': {'version': '2.0'},
        'buffers': [{'byteLength': len(bin_buf)}],
        'bufferViews': [
            {'buffer': 0, 'byteOffset': 0, 'byteLength': len(v_bytes)},
            {'buffer': 0, 'byteOffset': len(v_bytes), 'byteLength': len(f_bytes)},
        ],
        'accessors': [
            {'bufferView': 0, 'componentType': 5126, 'count': int(verts_m.shape[0]), 'type': 'VEC3'},
            {'bufferView': 1, 'componentType': 5125, 'count': int(faces.size), 'type': 'SCALAR'},
        ],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}, 'indices': 1}]}],
    }
    json_bytes = json.dumps(gltf).encode('utf-8')
    while len(json_bytes) % 4 != 0:
        json_bytes += b' '

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
    header = struct.pack('<4sII', b'glTF', 2, total_len)
    c0 = struct.pack('<II', len(json_bytes), 0x4E4F534A) + json_bytes
    c1 = struct.pack('<II', len(bin_buf), 0x004E4942) + bin_buf
    path.write_bytes(header + c0 + c1)
    return path


def _write_ascii_stl(path: Path, verts: np.ndarray, faces: np.ndarray) -> Path:
    lines = ['solid hull']
    for tri in faces:
        p0, p1, p2 = verts[tri[0]], verts[tri[1]], verts[tri[2]]
        lines.append('  facet normal 0 0 1')
        lines.append('    outer loop')
        for p in (p0, p1, p2):
            lines.append(f'      vertex {p[0]:.6f} {p[1]:.6f} {p[2]:.6f}')
        lines.append('    endloop')
        lines.append('  endfacet')
    lines.append('endsolid hull')
    path.write_text('\n'.join(lines), encoding='utf-8')
    return path


def _write_binary_stl(path: Path, verts: np.ndarray, faces: np.ndarray) -> Path:
    chunks = [b'\x00' * 80, struct.pack('<I', int(faces.shape[0]))]
    for tri in faces:
        p0, p1, p2 = verts[tri[0]], verts[tri[1]], verts[tri[2]]
        chunks.append(
            struct.pack(
                '<12fH',
                0.0, 0.0, 1.0,
                float(p0[0]), float(p0[1]), float(p0[2]),
                float(p1[0]), float(p1[1]), float(p1[2]),
                float(p2[0]), float(p2[1]), float(p2[2]),
                0,
            )
        )
    path.write_bytes(b''.join(chunks))
    return path


def _write_obj(path: Path, verts: np.ndarray, faces: np.ndarray) -> Path:
    lines = [f'v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}' for v in verts]
    lines.extend(f'f {int(t[0]) + 1} {int(t[1]) + 1} {int(t[2]) + 1}' for t in faces)
    path.write_text('\n'.join(lines), encoding='utf-8')
    return path


def test_mesh_loaders_glb_stl_obj_and_frame_alignment(tmp_path: Path) -> None:
    verts_mm, faces = _make_grid_mesh(
        np.linspace(0.0, 1000.0, 6),
        np.linspace(-300.0, 300.0, 6),
        lambda x, y: 100.0 + 0.05 * x,
    )
    glb_path = _write_glb(tmp_path / 'concept.glb', verts_mm * 0.001, faces)
    stl_ascii = _write_ascii_stl(tmp_path / 'concept_ascii.stl', verts_mm, faces)
    stl_bin = _write_binary_stl(tmp_path / 'concept_bin.stl', verts_mm, faces)
    obj_path = _write_obj(tmp_path / 'concept.obj', verts_mm, faces)

    for p in (glb_path, stl_ascii, stl_bin, obj_path):
        hull = MasterHull.from_mesh(p, target_units='mm')
        assert hull.mesh.n_vertices == verts_mm.shape[0]
        assert hull.mesh.n_faces == faces.shape[0]

    hull = MasterHull.from_mesh(glb_path, target_units='mm')
    hull.align_to_frame(wheelbase_x=[0, 950, 3450], track_y=1060, floor_z=0)
    assert math.isclose(float(hull.mesh.bbox_min[0]), 0.0, abs_tol=1e-3)
    assert math.isclose(float(hull.mesh.bbox_max[0]), 3450.0, abs_tol=1e-3)
    assert math.isclose(float(hull.mesh.bbox_max[1]), 1060.0, abs_tol=1e-3)
    assert math.isclose(float(hull.mesh.bbox_min[1]), -1060.0, abs_tol=1e-3)
    assert math.isclose(float(hull.mesh.bbox_min[2]), 0.0, abs_tol=1e-3)


def test_curvature_segmentation_classifies_planar_slip_roll_and_stamp() -> None:
    # 1. Flat planar panel -> press_brake
    v_flat, f_flat = _make_grid_mesh(
        np.linspace(0.0, 800.0, 10),
        np.linspace(-400.0, 400.0, 10),
        lambda x, y: 200.0 + 0.1 * x,
    )
    flat_curv = MasterHull.from_mesh((v_flat, f_flat)).segment_curvature()
    assert flat_curv.summary_counts['press_brake'] == len(f_flat)

    # 2. Single-axis cylindrical roof (R = 300 mm -> H ~ 1/(2R) = 0.00167, use R = 150 mm -> H ~ 0.0033)
    v_cyl, f_cyl = _make_grid_mesh(
        np.linspace(0.0, 600.0, 14),
        np.linspace(-100.0, 100.0, 14),
        lambda x, y: math.sqrt(max(150.0 ** 2 - y * y, 1.0)),
    )
    cyl_curv = MasterHull.from_mesh((v_cyl, f_cyl)).segment_curvature(eps_k=1e-4, eps_h=1e-3)
    assert cyl_curv.summary_counts['slip_roll'] > 0
    assert cyl_curv.summary_counts['slip_roll'] >= cyl_curv.summary_counts['stamp']

    # 3. Doubly-curved spherical dome (R = 120 mm -> K = 1/R^2 = 6.9e-5) -> stamp
    v_dom, f_dom = _make_grid_mesh(
        np.linspace(-60.0, 60.0, 14),
        np.linspace(-60.0, 60.0, 14),
        lambda x, y: math.sqrt(max(120.0 ** 2 - x * x - y * y, 1.0)),
    )
    dom_curv = MasterHull.from_mesh((v_dom, f_dom)).segment_curvature(eps_k=1e-5, eps_h=1e-3)
    assert dom_curv.summary_counts['stamp'] > 0


def test_split_panels_fit_manufacturable_and_dxf_pack(tmp_path: Path) -> None:
    # Composite vehicle upper hull: flat front hood (x < 900) + slip-rolled roof (900..2100) + domed rear (x > 2100)
    def _vehicle_z(x: float, y: float) -> float:
        if x < 900.0:
            return 800.0 + 0.08 * x
        if x < 2100.0:
            return 872.0 + math.sqrt(max(1200.0 ** 2 - y * y, 1.0)) - 1200.0
        dx = x - 2500.0
        return 872.0 - 0.00025 * (dx * dx + y * y)

    verts, faces = _make_grid_mesh(
        np.linspace(0.0, 3000.0, 31),
        np.linspace(-500.0, 500.0, 15),
        _vehicle_z,
    )
    hull = MasterHull.from_mesh((verts, faces))
    cut_defs = [
        PanelSpec(name='hood', bounds_x=(0.0, 800.0)),
        PanelSpec(name='roof', bounds_x=(1000.0, 2000.0)),
        PanelSpec(name='rear_deck', bounds_x=(2200.0, 3000.0)),
    ]
    panels = hull.split_panels(
        cut_curves=cut_defs,
        shutline_gap=3.0 * mm,
        hem_return=8.0 * mm,
    )
    assert len(panels) == 3
    for p in panels:
        assert p.shutline_gap_mm == 3.0
        assert p.hem_return_mm == 8.0
        assert p.hem_vertices.shape[0] > 0

    report = panels.fit_manufacturable(
        thickness=1.2 * mm,
        max_deviation_mm=1.5,
        allowed_processes=('press_brake', 'slip_roll', 'stamp'),
    )
    assert report.all_within_tolerance is True
    by_name = {m.name: m for m in report.panels}
    assert by_name['hood'].process_class == 'press_brake'
    assert by_name['hood'].rms_dev_mm <= 1.5
    assert by_name['hood'].dxf_ready is True
    assert by_name['roof'].process_class == 'slip_roll'
    assert by_name['roof'].rms_dev_mm <= 1.5
    assert by_name['roof'].dxf_ready is True
    assert by_name['rear_deck'].process_class == 'stamp'
    assert by_name['rear_deck'].rms_dev_mm <= 1.5
    assert by_name['rear_deck'].dxf_ready is False

    dxf_map = panels.export_dxf_pack(tmp_path / 'dxf')
    assert set(dxf_map.keys()) == {'hood', 'roof'}
    for dxf_path in dxf_map.values():
        text = dxf_path.read_text(encoding='utf-8')
        assert 'ENTITIES' in text and 'OUTLINE' in text and 'EOF' in text

    rep_json = panels.write_report_json(tmp_path / 'fit_report.json')
    parsed = json.loads(rep_json.read_text(encoding='utf-8'))
    assert parsed['dxf_ready_count'] == 2


@pytest.mark.occ
def test_master_hull_occ_brep_fit_and_step_export(tmp_path: Path) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    verts, faces = _make_grid_mesh(
        np.linspace(0.0, 1200.0, 13),
        np.linspace(-400.0, 400.0, 11),
        lambda x, y: 500.0 + 0.05 * x if x < 600.0 else 530.0 - 0.0002 * (y * y),
    )
    hull = MasterHull.from_mesh((verts, faces))
    panels = hull.split_panels(
        cut_curves=[
            PanelSpec(name='hood', bounds_x=(0.0, 500.0)),
            PanelSpec(name='roof', bounds_x=(700.0, 1200.0)),
        ],
        shutline_gap=3.0 * mm,
        hem_return=8.0 * mm,
    )
    report = panels.fit_manufacturable(thickness=1.2 * mm, max_deviation_mm=1.5, build_occ=True)
    assert report.all_within_tolerance is True
    step_path = panels.export_step(tmp_path / 'body_manufacturable.step')
    assert step_path.is_file()
    content = step_path.read_text(encoding='utf-8', errors='replace')
    assert 'ISO-10303-21;' in content
    assert len(content) > 500
