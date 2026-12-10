"""Tests for injection mold parting-line & OCC core/cavity block split (Sprint 112 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.mold.core_cavity_splitter import (
    CoreCavitySplitSpec,
    analyze_parting_and_shutoffs,
    build_core_cavity_split_brep,
    export_core_cavity_step,
)
from kenforma.units import mm


def test_parting_and_shutoff_analysis() -> None:
    spec = CoreCavitySplitSpec(
        part_length=80.0 * mm,
        part_width=60.0 * mm,
        part_height=28.0 * mm,
        shutoff_length=20.0 * mm,
        shutoff_width=12.0 * mm,
        shrinkage_pct=0.6,
    )
    ana = analyze_parting_and_shutoffs(spec)
    assert ana.scaled_part_length_mm == pytest.approx(80.48)
    assert ana.parting_line_perimeter_mm > 280.0
    assert ana.shutoff_patch_area_mm2 > 240.0
    assert ana.required_clamp_force_kn > 200.0


@pytest.mark.occ
def test_core_cavity_split_occ_and_step(tmp_path: Path) -> None:
    res = build_core_cavity_split_brep(CoreCavitySplitSpec())
    assert res.is_valid is True
    assert res.n_solids == 2
    assert res.part_volume_mm3 > 25_000.0
    assert res.cavity_block_volume_mm3 > 300_000.0
    assert res.core_block_volume_mm3 > 500_000.0

    step_file = export_core_cavity_step(res, tmp_path / 'mold_core_cavity.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 8_000


def test_core_cavity_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mold.core_cavity_splitter import CoreCavitySplitSpec, analyze_parting_and_shutoffs\n'
        'a = analyze_parting_and_shutoffs(CoreCavitySplitSpec())\n'
        'assert a.required_clamp_force_kn > 100.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
