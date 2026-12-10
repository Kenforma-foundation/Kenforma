"""Tests for Export v8: Multi-CAD Neutral-Format Preflight Quality Gate."""

from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from kenforma.export.cad_preflight_gate import (
    preflight_dxf_file,
    preflight_obj_file,
    preflight_step_file,
    preflight_stl_file,
    preflight_triangle_mesh,
    run_cad_preflight,
    run_preflight_gate_batch,
)


def _cube_triangles(size: float = 10.0) -> np.ndarray:
    """12 outward-oriented triangles for [0, size]^3 cube."""
    s = size
    v = [
        (0, 0, 0), (s, 0, 0), (s, s, 0), (0, s, 0),
        (0, 0, s), (s, 0, s), (s, s, s), (0, s, s),
    ]
    faces = [
        (0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7),
        (0, 1, 5), (0, 5, 4), (2, 3, 7), (2, 7, 6),
        (0, 4, 7), (0, 7, 3), (1, 2, 6), (1, 6, 5),
    ]
    return np.array([[v[a], v[b], v[c]] for a, b, c in faces], dtype=float)


def _write_binary_stl(path: Path, tris: np.ndarray) -> None:
    buf = bytearray(80)
    buf.extend(struct.pack('<I', len(tris)))
    for tri in tris:
        v0, v1, v2 = tri
        n = np.cross(v1 - v0, v2 - v0)
        norm = float(np.linalg.norm(n))
        n = n / norm if norm > 0 else np.zeros(3)
        buf.extend(struct.pack('<12fH', *n, *v0, *v1, *v2, 0))
    path.write_bytes(bytes(buf))


def _write_ascii_stl(path: Path, tris: np.ndarray) -> None:
    lines = ['solid cube']
    for v0, v1, v2 in tris:
        lines.append('  facet normal 0 0 1')
        lines.append('    outer loop')
        for vx, vy, vz in (v0, v1, v2):
            lines.append(f'      vertex {vx} {vy} {vz}')
        lines.append('    endloop')
        lines.append('  endfacet')
    lines.append('endsolid cube')
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def test_stl_binary_ascii_watertight_and_failure_modes(tmp_path: Path):
    tris = _cube_triangles(10.0)
    bin_stl = tmp_path / 'cube_bin.stl'
    asc_stl = tmp_path / 'cube_asc.stl'
    _write_binary_stl(bin_stl, tris)
    _write_ascii_stl(asc_stl, tris)

    r_bin = preflight_stl_file(bin_stl)
    r_asc = preflight_stl_file(asc_stl)
    assert r_bin.passed is True and r_bin.format_name == 'stl_binary'
    assert r_asc.passed is True and r_asc.format_name == 'stl_ascii'
    assert r_bin.metrics['is_watertight'] is True
    assert r_bin.metrics['signed_volume'] == pytest.approx(1000.0, rel=1e-6)
    assert r_bin.metrics['surface_area'] == pytest.approx(600.0, rel=1e-6)

    # Open mesh (remove 2 triangles = 1 face -> 4 open boundary edges)
    open_stl = tmp_path / 'open.stl'
    _write_binary_stl(open_stl, tris[:-2])
    r_open = preflight_stl_file(open_stl)
    assert r_open.passed is False
    assert r_open.metrics['open_boundary_edges'] == 4

    # Inverted normals -> negative signed volume
    inv_stl = tmp_path / 'inverted.stl'
    _write_binary_stl(inv_stl, tris[:, [0, 2, 1], :])
    r_inv = preflight_stl_file(inv_stl)
    assert r_inv.passed is False
    assert r_inv.metrics['signed_volume'] == pytest.approx(-1000.0, rel=1e-6)

    # Degenerate triangle
    degen_tris = np.concatenate([tris, np.array([[[0, 0, 0], [5, 0, 0], [10, 0, 0]]], dtype=float)], axis=0)
    m_deg = preflight_triangle_mesh(degen_tris)
    assert m_deg.degenerate_triangles == 1


def test_obj_dxf_step_and_batch_gate(tmp_path: Path):
    obj_path = tmp_path / 'box.obj'
    obj_path.write_text(
        'v 0 0 0\nv 10 0 0\nv 10 10 0\nv 0 10 0\n'
        'v 0 0 10\nv 10 0 10\nv 10 10 10\nv 0 10 10\n'
        'f 1 4 3 2\nf 5 6 7 8\nf 1 2 6 5\nf 3 4 8 7\nf 1 5 8 4\nf 2 3 7 6\n',
        encoding='utf-8',
    )
    r_obj = preflight_obj_file(obj_path)
    assert r_obj.passed is True
    assert r_obj.metrics['n_triangles'] == 12
    assert r_obj.metrics['signed_volume'] == pytest.approx(1000.0, rel=1e-6)

    dxf_path = tmp_path / 'part.dxf'
    dxf_path.write_text(
        '0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1027\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n'
        '0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n0\n0\nCIRCLE\n8\n0\n0\nENDSEC\n0\nEOF\n',
        encoding='utf-8',
    )
    r_dxf = preflight_dxf_file(dxf_path)
    assert r_dxf.passed is True
    assert r_dxf.metrics['n_entities'] == 2
    assert r_dxf.metrics['insunits'] == 4

    step_path = tmp_path / 'part.step'
    step_path.write_text(
        "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('AP242_MANAGED_MODEL_BASED_3D_ENGINEERING'));\nENDSEC;\n"
        "DATA;\n#1=CARTESIAN_POINT('',(0.,0.,0.));\n#2=MANIFOLD_SOLID_BREP('Body',#3);\nENDSEC;\nEND-ISO-10303-21;\n",
        encoding='utf-8',
    )
    r_step = preflight_step_file(step_path)
    assert r_step.passed is True
    assert r_step.metrics['n_solids'] == 1

    batch = run_preflight_gate_batch([obj_path, dxf_path, step_path])
    assert batch.all_passed is True
    assert batch.n_files == 3
    assert '| `part.step` | step |' in batch.to_markdown()
    assert json.dumps(batch.to_dict())

    # Broken STEP with duplicate ID
    bad_step = tmp_path / 'bad.stp'
    bad_step.write_text("ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n#1=A();\n#1=B();\nENDSEC;\n", encoding='utf-8')
    r_bad = run_cad_preflight(bad_step)
    assert r_bad.passed is False
    assert r_bad.metrics['duplicate_ids'] == 1


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.export.cad_preflight_gate; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
