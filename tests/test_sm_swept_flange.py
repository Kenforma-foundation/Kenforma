"""Tests for sheet metal swept flange (Sprint 91 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.sheet_metal.swept_flange import (
    SweptFlangeSpec,
    build_swept_flange_brep,
    compute_swept_flange_flat_pattern,
    export_swept_flange_step,
)
from kenforma.units import mm


def test_swept_flange_flat_pattern_open_and_closed() -> None:
    open_spec = SweptFlangeSpec(closed_loop=False)
    flat_open = compute_swept_flange_flat_pattern(open_spec)
    assert flat_open.n_segments == 3
    assert flat_open.total_path_length_mm == pytest.approx(320.0)
    assert flat_open.bend_allowance_mm > 5.0
    assert flat_open.bend_deduction_mm > 2.0
    assert flat_open.flat_profile_width_mm == pytest.approx(45.0 - flat_open.bend_deduction_mm)
    assert flat_open.segments[0].mitre_cut_angle_deg == pytest.approx(45.0)
    assert flat_open.estimated_mass_kg > 0.1

    closed_spec = SweptFlangeSpec(closed_loop=True)
    flat_closed = compute_swept_flange_flat_pattern(closed_spec)
    assert flat_closed.n_segments == 4
    assert flat_closed.total_path_length_mm == pytest.approx(400.0)
    assert flat_closed.flat_blank_area_mm2 > flat_open.flat_blank_area_mm2


def test_swept_flange_validation() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        compute_swept_flange_flat_pattern(SweptFlangeSpec(thickness=2.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='closed_loop'):
        compute_swept_flange_flat_pattern(SweptFlangeSpec(path_points_mm=((0.0, 0.0), (50.0, 0.0)), closed_loop=True))


@pytest.mark.occ
def test_swept_flange_brep_and_step(tmp_path: Path) -> None:
    spec = SweptFlangeSpec(
        path_points_mm=((0.0, 0.0), (120.0, 0.0), (120.0, 80.0)),
        closed_loop=False,
        base_width=25.0 * mm,
        flange_height=20.0 * mm,
        thickness=2.0 * mm,
    )
    res = build_swept_flange_brep(spec)
    assert res.is_valid is True
    assert res.n_solids == 1
    assert res.volume_mm3 > 10_000.0
    assert res.mass_kg > 0.08

    step_file = export_swept_flange_step(res, tmp_path / 'swept_flange.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 5_000


def test_swept_flange_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.sheet_metal.swept_flange import SweptFlangeSpec, compute_swept_flange_flat_pattern\n'
        'f = compute_swept_flange_flat_pattern(SweptFlangeSpec())\n'
        'assert f.total_path_length_mm == 320.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
