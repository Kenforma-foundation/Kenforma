"""Tests for OCC Ultra-High-Vacuum (UHV) ConFlat (CF) Flange & Chamber Spool Builder."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.physics.occ_uhv_chamber import (
    TORR_TO_PA,
    UHVChamberSpec,
    analyze_uhv_chamber,
    build_uhv_chamber_spool_occ,
    uhv_spec_from_cf_preset,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_gl_import_probe() -> None:
    """Importing occ_uhv_chamber must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        "import sys; "
        "import kenforma.physics.occ_uhv_chamber as uc; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_vacuum_conductance_pumping_outgassing_and_presets() -> None:
    """Molecular/viscous conductance, S_eff, base pressure & pumpdown match vacuum physics."""
    spec = uhv_spec_from_cf_preset("CF100", spool_length=300.0 * mm, pump_speed_l_s=300.0)
    res = analyze_uhv_chamber(spec)

    assert res.molecular_conductance_l_s > 100.0
    assert res.viscous_conductance_l_s > res.molecular_conductance_l_s
    assert res.effective_pump_speed_l_s == pytest.approx(
        (300.0 * res.molecular_conductance_l_s) / (300.0 + res.molecular_conductance_l_s), rel=1e-12
    )
    assert res.base_pressure_torr == pytest.approx(
        res.outgassing_load_torr_l_s / res.effective_pump_speed_l_s, rel=1e-12
    )
    assert res.base_pressure_pa == pytest.approx(res.base_pressure_torr * TORR_TO_PA, rel=1e-12)
    assert res.vacuum_regime == "UHV"
    assert res.pumpdown_time_s > 0.0

    # Larger CF150 has strictly higher molecular conductance than CF63
    c63 = analyze_uhv_chamber(uhv_spec_from_cf_preset("CF63", spool_length=300.0 * mm))
    c150 = analyze_uhv_chamber(uhv_spec_from_cf_preset("CF150", spool_length=300.0 * mm))
    assert c150.molecular_conductance_l_s > res.molecular_conductance_l_s > c63.molecular_conductance_l_s

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["vacuum_regime"] == "UHV"


def test_pint_inch_mm_parity_and_validation_refusals() -> None:
    """Inch specs match mm identically; invalid geometry raises TypeError/ValueError."""
    r_mm = analyze_uhv_chamber(
        UHVChamberSpec(
            tube_id=101.6 * mm,
            tube_wall=2.54 * mm,
            spool_length=254.0 * mm,
            flange_od=152.4 * mm,
            flange_thickness=19.05 * mm,
            bolt_circle_diameter=132.08 * mm,
            bolt_hole_diameter=7.62 * mm,
            knife_edge_diameter=114.3 * mm,
        )
    )
    r_in = analyze_uhv_chamber(
        UHVChamberSpec(
            tube_id=4.0 * inch,
            tube_wall=0.1 * inch,
            spool_length=10.0 * inch,
            flange_od=6.0 * inch,
            flange_thickness=0.75 * inch,
            bolt_circle_diameter=5.2 * inch,
            bolt_hole_diameter=0.3 * inch,
            knife_edge_diameter=4.5 * inch,
        )
    )
    assert r_in.molecular_conductance_l_s == pytest.approx(r_mm.molecular_conductance_l_s, rel=1e-9)
    assert r_in.analytical_solid_volume_mm3 == pytest.approx(r_mm.analytical_solid_volume_mm3, rel=1e-9)

    with pytest.raises(TypeError, match="Pint length Quantity"):
        analyze_uhv_chamber(UHVChamberSpec(tube_id=100.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Unknown CF preset"):
        uhv_spec_from_cf_preset("CF999")
    with pytest.raises(ValueError, match="knife_edge_diameter"):
        analyze_uhv_chamber(UHVChamberSpec(knife_edge_diameter=140.0 * mm))
    with pytest.raises(ValueError, match="num_bolts"):
        analyze_uhv_chamber(UHVChamberSpec(num_bolts=2))


@pytest.mark.occ
def test_occ_uhv_spool_validity_volume_bbox_and_step(tmp_path: Path) -> None:
    """Revolved CF63 chamber spool with knife-edges and 16 bolt holes is valid & matches volume."""
    spec = uhv_spec_from_cf_preset("CF63", spool_length=240.0 * mm)
    step_file = tmp_path / "uhv_cf63_spool.step"
    res = build_uhv_chamber_spool_occ(spec, step_out=step_file)

    assert res.valid is True
    assert res.total_bolt_holes == 16
    assert res.solid_volume_mm3 == pytest.approx(res.analysis.analytical_solid_volume_mm3, rel=1e-3)

    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert xmax - xmin == pytest.approx(114.0, abs=0.2)
    assert ymax - ymin == pytest.approx(114.0, abs=0.2)
    assert zmin == pytest.approx(-1.5, abs=0.2)
    assert zmax == pytest.approx(241.5, abs=0.2)
    assert step_file.exists() and step_file.stat().st_size > 1000

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["valid"] is True
    assert payload["total_bolt_holes"] == 16
