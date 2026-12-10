"""Tests for OCC B-Rep planetary gearbox carrier cage builder."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.features.occ_planetary_carrier import (
    PLANETARY_CARRIER_PRESETS,
    PlanetaryCarrierSpec,
    build_planetary_carrier,
)


def test_planetary_carrier_validation_and_import_hygiene() -> None:
    for name, preset in PLANETARY_CARRIER_PRESETS.items():
        dims = preset.validate()
        assert dims["od"] > dims["pcd"], name

    with pytest.raises(TypeError):
        PlanetaryCarrierSpec(carrier_outer_diameter=110.0).validate()  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        PlanetaryCarrierSpec(planet_count=7).validate()

    code = (
        "import sys; import kenforma.features.occ_planetary_carrier as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert 'ev_reduction_3planet' in m.PLANETARY_CARRIER_PRESETS"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_build_planetary_carrier_valid_and_step_export(tmp_path) -> None:
    step_file = tmp_path / "planetary_carrier.step"
    res = build_planetary_carrier(
        PLANETARY_CARRIER_PRESETS["ev_reduction_3planet"], step_output=step_file
    )

    assert res.is_valid is True
    assert res.volume_mm3 > 50_000.0
    assert res.surface_area_mm2 > 20_000.0
    assert res.planet_count == 3
    assert res.bridge_count == 3
    assert res.spline_count == 8
    assert res.mass_g > 400.0
    assert res.total_axial_length_mm > 75.0
    assert step_file.exists() and step_file.stat().st_size > 3_000

    payload = json.dumps(res.to_dict())
    assert '"is_valid": true' in payload


@pytest.mark.occ
def test_compact_carrier_lighter_than_ev_carrier() -> None:
    ev = build_planetary_carrier(PLANETARY_CARRIER_PRESETS["ev_reduction_3planet"])
    rob = build_planetary_carrier(PLANETARY_CARRIER_PRESETS["robotics_compact_3planet"])
    assert ev.is_valid and rob.is_valid
    assert rob.mass_g < ev.mass_g
