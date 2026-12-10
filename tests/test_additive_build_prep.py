"""Tests for Sprint 20 Track 2: Additive Manufacturing Build-Prep Engine.

Covers:
- Box & elevated overhang/inverted-cone mesh overhang analysis
- Exact Z-plane layer slicing segment count on box
- SLS zero-support vs FDM/DMLS support volume, build time & cost scaling
- Strict Pint ``TypeError`` refusals & validation
- Fresh-subprocess zero-OCC and zero-PyQt6 import probe.
"""

from __future__ import annotations

import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.additive import (
    AM_PROCESS_PRESETS,
    analyze_overhangs,
    estimate_am_build,
    slice_mesh_layers,
)
from kenforma.units import mm


def _make_box_mesh(
    dx: float, dy: float, dz: float, z0: float = 0.0
) -> tuple[np.ndarray, np.ndarray]:
    verts = np.array([
        [0.0, 0.0, z0],
        [dx, 0.0, z0],
        [dx, dy, z0],
        [0.0, dy, z0],
        [0.0, 0.0, z0 + dz],
        [dx, 0.0, z0 + dz],
        [dx, dy, z0 + dz],
        [0.0, dy, z0 + dz],
    ], dtype=float)
    tris = np.array([
        [0, 2, 1], [0, 3, 2],  # -Z
        [4, 5, 6], [4, 6, 7],  # +Z
        [0, 1, 5], [0, 5, 4],  # -Y
        [2, 3, 7], [2, 7, 6],  # +Y
        [0, 4, 7], [0, 7, 3],  # -X
        [1, 2, 6], [1, 6, 5],  # +X
    ], dtype=int)
    return verts, tris


def _make_inverted_frustum_with_base(r_bot: float = 5.0, r_top: float = 20.0, h: float = 10.0, n: int = 32):
    """Flared inverted frustum whose underside overhangs at ~56.3 deg (> 45 deg)."""
    angles = np.linspace(0.0, 2.0 * math.pi, n, endpoint=False)
    verts = [[0.0, 0.0, 0.0], [0.0, 0.0, h]]
    for a in angles:
        verts.append([r_bot * math.cos(a), r_bot * math.sin(a), 0.0])
    for a in angles:
        verts.append([r_top * math.cos(a), r_top * math.sin(a), h])
    tris = []
    for i in range(n):
        nxt = (i + 1) % n
        b0, b1 = 2 + i, 2 + nxt
        t0, t1 = 2 + n + i, 2 + n + nxt
        tris.append([0, b1, b0])
        tris.append([1, t0, t1])
        tris.append([b0, b1, t1])
        tris.append([b0, t1, t0])
    return np.asarray(verts, dtype=float), np.asarray(tris, dtype=int)


class TestAdditiveBuildPrep:
    """Overhangs, Z-plane layer slicing, and AM build cost/time tests."""

    def test_box_on_bed_has_zero_overhangs_and_exact_slice_segments(self):
        verts, tris = _make_box_mesh(20.0, 10.0, 10.0, z0=0.0)
        ov = analyze_overhangs(verts, tris, max_overhang_deg=45.0)
        assert len(ov.overhang_triangle_indices) == 0
        assert math.isclose(ov.overhang_area_mm2, 0.0, abs_tol=1e-9)
        assert math.isclose(ov.support_volume_mm3, 0.0, abs_tol=1e-9)

        # Slice 10 mm tall box at 1.0 mm layer height -> 10 layers, 4 side walls * 2 tris = 8?
        # Each vertical face has 2 triangles; a horizontal plane crosses 1 diagonal + 1 vertical edge
        # per face (or 4 sides -> 4..8 segments depending on diagonal crossing). Specifically for a
        # 2-tri-per-face box, each of the 4 vertical faces has 2 triangles both crossed by z_plane!
        sl = slice_mesh_layers(verts, tris, 1.0 * mm)
        assert sl.layer_count == 10
        assert math.isclose(sl.total_height_mm, 10.0, abs_tol=1e-9)
        assert all(len(layer.segments) == 8 for layer in sl.layers)
        assert sl.total_segments == 80
        assert sl.to_dict()['layer_count'] == 10

    def test_inverted_frustum_overhang_and_sls_vs_fdm_dmls_cost(self):
        verts, tris = _make_inverted_frustum_with_base(r_bot=5.0, r_top=20.0, h=10.0, n=32)
        ov = analyze_overhangs(verts, tris, max_overhang_deg=45.0)
        assert len(ov.overhang_triangle_indices) > 0
        assert ov.overhang_area_mm2 > 100.0
        assert ov.support_volume_mm3 > 500.0

        est_sls = estimate_am_build(verts, tris, process='sls_pa12', infill_ratio=1.0)
        est_fdm = estimate_am_build(verts, tris, process='fdm_pla', infill_ratio=0.25)
        est_dmls = estimate_am_build(verts, tris, process='dmls_ti64', infill_ratio=1.0)

        # SLS is powder-bed self-supporting -> zero support mass
        assert est_sls.support_volume_mm3 == 0.0
        assert est_sls.support_mass_g == 0.0
        # FDM & DMLS require supports
        assert est_fdm.support_mass_g > 0.0
        assert est_dmls.support_mass_g > 0.0
        # Ti-6Al-4V DMLS is denser, slower, and more expensive than PLA FDM
        assert est_dmls.part_mass_g > est_fdm.part_mass_g
        assert est_dmls.build_time_hr > est_fdm.build_time_hr
        assert est_dmls.material_cost_usd > est_fdm.material_cost_usd
        assert est_dmls.to_dict()['process_name'] == 'dmls_ti64'

    def test_presets_and_pint_refusals(self):
        assert set(AM_PROCESS_PRESETS.keys()) == {'fdm_pla', 'sla_resin', 'sls_pa12', 'dmls_ti64'}
        verts, tris = _make_box_mesh(10.0, 10.0, 10.0)
        with pytest.raises(TypeError):
            slice_mesh_layers(verts, tris, 0.2)
        with pytest.raises(ValueError):
            slice_mesh_layers(verts, tris, -0.2 * mm)
        with pytest.raises(KeyError):
            estimate_am_build(verts, tris, process='unknown_printer')
        with pytest.raises(ValueError):
            estimate_am_build(verts, tris, infill_ratio=1.5)


def test_fresh_subprocess_zero_occ_and_zero_qt_import_probe():
    code = (
        'import sys\n'
        'import kenforma.additive\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.") '
        'or m == "PyQt6" or m.startswith("PyQt6.")]\n'
        'assert not bad, f"Unexpected OCC/PyQt6 imports: {bad}"\n'
        'print("ZERO_OCC_QT_OK")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert 'ZERO_OCC_QT_OK' in proc.stdout
