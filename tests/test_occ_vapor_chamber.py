"""Tests for OCC B-Rep vapor-chamber and finned cold-plate heat spreader."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.features.occ_vapor_chamber import (
    VAPOR_CHAMBER_PRESETS,
    VaporChamberSpec,
    build_vapor_chamber,
)
from kenforma.units import mm


def test_vapor_chamber_spec_validation_and_import_hygiene() -> None:
    for name, preset in VAPOR_CHAMBER_PRESETS.items():
        dims = preset.validate()
        assert dims["lx"] > 0.0, name
        assert dims["wy"] > 0.0, name

    with pytest.raises(TypeError):
        VaporChamberSpec(length_x=120.0).validate()  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        VaporChamberSpec(base_thickness=4.0 * mm, cavity_height=4.0 * mm).validate()

    code = (
        "import sys; import kenforma.features.occ_vapor_chamber as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert 'gpu_cold_plate' in m.VAPOR_CHAMBER_PRESETS"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_build_vapor_chamber_valid_and_step_export(tmp_path) -> None:
    step_file = tmp_path / "vapor_chamber.step"
    res = build_vapor_chamber(VAPOR_CHAMBER_PRESETS["gpu_cold_plate"], step_output=step_file)

    assert res.is_valid is True
    assert res.volume_mm3 > 10_000.0
    assert res.surface_area_mm2 > 20_000.0
    assert res.fin_count == 12
    assert res.pillar_count == 6
    assert res.standoff_count == 4
    assert res.mass_g > 100.0
    assert res.cavity_volume_mm3 > 10_000.0
    assert step_file.exists() and step_file.stat().st_size > 2_000

    xmin, ymin, zmin, xmax, ymax, zmax = res.bounding_box_mm
    assert (xmax - xmin) == pytest.approx(120.0, abs=0.5)
    assert (ymax - ymin) == pytest.approx(80.0, abs=0.5)
    assert (zmax - zmin) == pytest.approx(32.0, abs=0.5)

    payload = json.dumps(res.to_dict())
    assert '"is_valid": true' in payload


@pytest.mark.occ
def test_vapor_chamber_compact_preset_lighter_than_gpu() -> None:
    gpu = build_vapor_chamber(VAPOR_CHAMBER_PRESETS["gpu_cold_plate"])
    soc = build_vapor_chamber(VAPOR_CHAMBER_PRESETS["compact_soc"])
    assert gpu.is_valid and soc.is_valid
    assert soc.mass_g < gpu.mass_g
    assert soc.fin_surface_area_mm2 < gpu.fin_surface_area_mm2
