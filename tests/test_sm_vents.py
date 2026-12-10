"""Tests for sheet metal vent cutout analyzer & OCC builder (Sprint 94 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.sheet_metal.sm_vents import (
    SheetMetalVentSpec,
    analyze_sheet_metal_vent,
    build_sheet_metal_vent_brep,
    export_sheet_metal_vent_step,
)
from kenforma.units import mm


def test_sheet_metal_vent_open_area_and_pressure_drop() -> None:
    spec = SheetMetalVentSpec(
        plate_width=140.0 * mm,
        plate_height=140.0 * mm,
        thickness=2.0 * mm,
        outer_radius=50.0 * mm,
        fill_in_radius=12.0 * mm,
        n_ribs=2,
        n_spars=6,
        airflow_m3_s=0.04,
    )
    ana = analyze_sheet_metal_vent(spec)
    assert len(ana.rib_radii_mm) == 2
    assert 55.0 < ana.open_area_pct < 85.0
    assert ana.slot_velocity_m_s > ana.face_velocity_m_s > 0.0
    assert ana.pressure_drop_pa > 1.0
    assert ana.removed_mass_kg > 0.05


def test_sheet_metal_vent_validation() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        analyze_sheet_metal_vent(SheetMetalVentSpec(outer_radius=50.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='plate_width'):
        analyze_sheet_metal_vent(SheetMetalVentSpec(plate_width=80.0 * mm, outer_radius=50.0 * mm))


@pytest.mark.occ
def test_sheet_metal_vent_brep_and_step(tmp_path: Path) -> None:
    spec = SheetMetalVentSpec()
    res = build_sheet_metal_vent_brep(spec)
    assert res.is_valid is True
    assert res.n_solids == 1
    assert res.actual_open_area_mm2 == pytest.approx(res.analysis.open_area_mm2, rel=0.05)
    assert res.volume_mm3 > 20_000.0

    step_file = export_sheet_metal_vent_step(res, tmp_path / 'sm_vent.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 10_000


def test_sheet_metal_vent_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.sheet_metal.sm_vents import SheetMetalVentSpec, analyze_sheet_metal_vent\n'
        'a = analyze_sheet_metal_vent(SheetMetalVentSpec())\n'
        'assert a.open_area_pct > 50.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
