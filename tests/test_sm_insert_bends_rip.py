"""Tests for sheet metal Insert Bends & Corner Rip converter (Sprint 93 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.sheet_metal.insert_bends_rip import (
    InsertBendsRipSpec,
    build_ripped_enclosure_brep,
    convert_shell_to_sheet_metal,
    export_ripped_enclosure_step,
)
from kenforma.units import mm


@pytest.mark.parametrize('rip_type', ['gap', 'overlap', 'mitre'])
def test_insert_bends_rip_conversion(rip_type: str) -> None:
    spec = InsertBendsRipSpec(
        box_width=140.0 * mm,
        box_depth=100.0 * mm,
        wall_height=35.0 * mm,
        thickness=2.0 * mm,
        rip_type=rip_type,
        relief_type='obround',
    )
    res = convert_shell_to_sheet_metal(spec)
    assert res.n_bends == 4
    assert res.n_corner_rips == 4
    assert len(res.rips) == 4
    assert res.flat_width_mm > 190.0
    assert res.flat_depth_mm > 150.0
    assert 60.0 < res.blank_utilization_pct < 95.0
    assert res.estimated_mass_kg > 0.3


def test_insert_bends_rip_validation() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        convert_shell_to_sheet_metal(InsertBendsRipSpec(thickness=2.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='rip_type'):
        convert_shell_to_sheet_metal(InsertBendsRipSpec(rip_type='invalid'))


@pytest.mark.occ
def test_ripped_enclosure_brep_and_step(tmp_path: Path) -> None:
    spec = InsertBendsRipSpec(rip_type='gap', rip_gap=1.5 * mm)
    res = build_ripped_enclosure_brep(spec)
    assert res.is_valid is True
    assert res.n_solids == 1
    assert res.volume_mm3 > 50_000.0
    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert (xmax - xmin) == pytest.approx(140.0, rel=1e-2)
    assert (ymax - ymin) == pytest.approx(100.0, rel=1e-2)
    assert (zmax - zmin) == pytest.approx(35.0, rel=1e-2)

    step_file = export_ripped_enclosure_step(res, tmp_path / 'ripped_tray.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 5_000


def test_insert_bends_rip_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.sheet_metal.insert_bends_rip import InsertBendsRipSpec, convert_shell_to_sheet_metal\n'
        'r = convert_shell_to_sheet_metal(InsertBendsRipSpec())\n'
        'assert r.n_bends == 4\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
