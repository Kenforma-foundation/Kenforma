"""Tests for D1/D2 boundary surface & boundary cut (Sprint 101 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.boundary_cut_surface import (
    BoundaryContinuity,
    BoundarySurfaceSpec,
    build_boundary_cut_brep,
    build_boundary_surface_brep,
    evaluate_coons_boundary_surface,
    export_boundary_step,
)
from kenforma.units import mm


def test_coons_boundary_surface_analysis() -> None:
    spec = BoundarySurfaceSpec(
        span_u=100.0 * mm,
        span_v=80.0 * mm,
        crown_height=16.0 * mm,
        d1_start=BoundaryContinuity('G1', 1.0),
        d2_start=BoundaryContinuity('G2', 1.3),
    )
    ana = evaluate_coons_boundary_surface(spec)
    assert ana.surface_area_mm2 > 8000.0
    assert ana.max_z_mm > 15.0
    assert ana.d2_continuities[0] == 'G2'


def test_boundary_surface_validation() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        evaluate_coons_boundary_surface(BoundarySurfaceSpec(span_u=100.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='continuity'):
        evaluate_coons_boundary_surface(BoundarySurfaceSpec(d1_start=BoundaryContinuity('G9', 1.0)))


@pytest.mark.occ
def test_boundary_surface_and_cut_occ_step(tmp_path: Path) -> None:
    surf_res = build_boundary_surface_brep(BoundarySurfaceSpec())
    assert surf_res.is_valid is True
    assert surf_res.n_faces == 1
    assert surf_res.surface_area_mm2 == pytest.approx(surf_res.analysis.surface_area_mm2, rel=0.05)

    cut_res = build_boundary_cut_brep((80.0, 60.0, 25.0), cut_depth=12.0 * mm)
    assert cut_res.is_valid is True
    assert cut_res.n_solids == 1
    assert cut_res.removed_volume_mm3 > 10_000.0
    assert cut_res.volume_after_mm3 < cut_res.volume_before_mm3

    step_file = export_boundary_step(cut_res.shape, tmp_path / 'boundary_cut.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 5_000


def test_boundary_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.features.boundary_cut_surface import BoundarySurfaceSpec, evaluate_coons_boundary_surface\n'
        'a = evaluate_coons_boundary_surface(BoundarySurfaceSpec())\n'
        'assert a.surface_area_mm2 > 8000.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
