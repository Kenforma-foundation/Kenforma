"""Tests for Issue #75 Feature 3: Exact plane/curve triangle slicing, yup_to_zup, and panels.export_glb()."""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import numpy as np
import pytest

from kenforma.sheet_metal import MasterHull, PanelSpec
from kenforma.sheet_metal.hull_mesh_slicer import clip_mesh_by_plane, clip_mesh_by_polygon_2d
from kenforma.units import mm


def _make_grid_mesh(x_vals: np.ndarray, y_vals: np.ndarray, z_fn) -> tuple[np.ndarray, np.ndarray]:
    nx, ny = len(x_vals), len(y_vals)
    verts = [(float(x), float(y), float(z_fn(float(x), float(y)))) for x in x_vals for y in y_vals]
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


def _write_glb_yup(path: Path, verts_m: np.ndarray, faces: np.ndarray) -> Path:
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


def _read_glb_json(path: Path) -> dict:
    raw = path.read_bytes()
    assert raw[:4] == b'glTF'
    chunk_len, chunk_type = struct.unpack_from('<II', raw, 12)
    assert chunk_type == 0x4E4F534A
    return json.loads(raw[20 : 20 + chunk_len].decode('utf-8'))


def test_yup_to_zup_glb_rotation(tmp_path: Path) -> None:
    # A glTF Y-up triangle: (X=1m, Y=2m height, Z=3m depth) -> Z-up (1000, -3000, 2000) mm
    verts_m = np.array([[1.0, 2.0, 3.0], [2.0, 2.0, 3.0], [1.0, 3.0, 4.0]], dtype=np.float64)
    faces = np.array([[0, 1, 2]], dtype=np.int32)
    glb_path = _write_glb_yup(tmp_path / 'yup_vehicle.glb', verts_m, faces)

    hull = MasterHull.from_mesh(glb_path, target_units='mm', yup_to_zup=True)
    expected = np.array([[1000.0, -3000.0, 2000.0], [2000.0, -3000.0, 2000.0], [1000.0, -4000.0, 3000.0]])
    np.testing.assert_allclose(hull.mesh.vertices, expected, atol=1e-3)


def test_diagonal_plane_slice_produces_exact_straight_edges_zero_sawtooth() -> None:
    verts, faces = _make_grid_mesh(
        np.linspace(0.0, 1000.0, 6),
        np.linspace(-500.0, 500.0, 6),
        lambda x, y: 100.0 + 0.05 * x,
    )
    # 45-degree diagonal cut plane: (x - 500) + y <= 0  <=> normal = (-1, -1, 0) / sqrt(2)
    origin = np.array([500.0, 0.0, 0.0])
    normal = np.array([-1.0, -1.0, 0.0]) / math.sqrt(2.0)

    cv, cf = clip_mesh_by_plane(verts, faces, origin, normal)
    assert cf.shape[0] > 0
    # Every vertex must lie in the kept half-space (dist >= -1e-6)
    dists = (cv - origin) @ normal
    assert float(np.min(dists)) >= -1e-6

    # Vertices created along the diagonal cut must lie within < 1e-6 mm of the cut plane
    on_cut = np.abs(dists) < 1e-3
    assert int(np.sum(on_cut)) >= 5
    assert float(np.max(np.abs(dists[on_cut]))) < 1e-6


def test_exact_slicing_prevents_compound_border_bleed_and_exports_glb(tmp_path: Path) -> None:
    # Flat hood for x <= 1000, steeply curved roof/windshield for x > 1000 (joined on a coarse 100mm grid)
    def _hull_z(x: float, y: float) -> float:
        if x <= 1000.0:
            return 800.0 + 0.05 * x
        dx = x - 1000.0
        return 850.0 + 0.0008 * dx * dx - 0.0005 * y * y

    verts, faces = _make_grid_mesh(
        np.linspace(0.0, 2000.0, 21),
        np.linspace(-500.0, 500.0, 11),
        _hull_z,
    )
    hull = MasterHull.from_mesh((verts, faces))
    panels = hull.split_panels(
        cut_curves=[
            PanelSpec(
                name='stealth_hood',
                bounds_x=(0.0, 1000.0),
                material_tag='obsidian_armor',
            ),
            PanelSpec(
                name='windshield_dome',
                bounds_x=(1000.0, 2000.0),
                material_tag='glass_lens',
            ),
        ],
        shutline_gap=3.0 * mm,
        hem_return=8.0 * mm,
    )
    assert len(panels) == 2

    report = panels.fit_manufacturable(
        thickness=1.2 * mm,
        max_deviation_mm=1.5,
        allowed_processes=('press_brake', 'slip_roll', 'stamp'),
    )
    by_name = {m.name: m for m in report.panels}
    # Because exact slicing split cleanly at x = 998.5 mm, stealth_hood has zero bleed from x > 1000
    assert by_name['stealth_hood'].process_class == 'press_brake'
    assert by_name['stealth_hood'].rms_dev_mm < 1e-4
    assert by_name['windshield_dome'].process_class == 'stamp'

    glb_out = panels.export_glb(tmp_path / 'cybercar_panels.glb')
    assert glb_out.is_file()
    gltf = _read_glb_json(glb_out)
    node_names = [n['name'] for n in gltf['nodes']]
    mat_names = [m['name'] for m in gltf['materials']]
    assert node_names == ['stealth_hood', 'windshield_dome']
    assert 'obsidian_armor' in mat_names
    assert 'glass_lens' in mat_names

    # Verify exported GLB reloads cleanly via MasterHull.from_mesh
    reloaded = MasterHull.from_mesh(glb_out, target_units='mm')
    assert reloaded.mesh.n_faces > 0


def test_convex_and_concave_polygon_2d_exact_slicing() -> None:
    verts, faces = _make_grid_mesh(
        np.linspace(0.0, 1000.0, 11),
        np.linspace(0.0, 1000.0, 11),
        lambda x, y: 250.0,
    )
    diamond = [(500.0, 100.0), (900.0, 500.0), (500.0, 900.0), (100.0, 500.0)]
    cv, cf = clip_mesh_by_polygon_2d(verts, faces, diamond, projection_plane='XY')
    assert cf.shape[0] > 0
    # Every vertex must lie inside the diamond |x - 500| + |y - 500| <= 400 + 1e-5
    l1 = np.abs(cv[:, 0] - 500.0) + np.abs(cv[:, 1] - 500.0)
    assert float(np.max(l1)) <= 400.0 + 1e-5


@pytest.mark.occ
def test_diagonally_sliced_panels_occ_step_export(tmp_path: Path) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    verts, faces = _make_grid_mesh(
        np.linspace(0.0, 1000.0, 11),
        np.linspace(-400.0, 400.0, 9),
        lambda x, y: 500.0 + 0.05 * x,
    )
    hull = MasterHull.from_mesh((verts, faces))
    panels = hull.split_panels(
        cut_curves=[
            PanelSpec(
                name='front_left_armor',
                cut_planes=(((500.0, 0.0, 0.0), (-1.0, -1.0, 0.0)),),
                material_tag='obsidian_armor',
            ),
        ],
        shutline_gap=0.0 * mm,
        hem_return=8.0 * mm,
    )
    report = panels.fit_manufacturable(thickness=1.5 * mm, max_deviation_mm=1.5, build_occ=True)
    assert report.all_within_tolerance is True
    step_path = panels.export_step(tmp_path / 'diag_armor.step')
    assert step_path.is_file()
    assert 'ISO-10303-21;' in step_path.read_text(encoding='utf-8', errors='replace')
