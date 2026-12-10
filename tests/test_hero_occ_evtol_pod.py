"""Tests for Hero Assembly v5: OCC eVTOL / Quadcopter Propulsion Pod Package."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.assembly.hero_evtol_pod import (
    GRAVITY_M_S2,
    EvtolPodSpec,
    analyze_evtol_pod,
    build_evtol_propulsion_pod_occ,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_gl_import_probe() -> None:
    """Importing hero_evtol_pod must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        "import sys; "
        "import kenforma.assembly.hero_evtol_pod as ep; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_evtol_momentum_hover_structural_thermal_and_bom() -> None:
    """Hover power, thermal margin, boom bending, hinge pin shear, endurance & 7-part BOM."""
    spec = EvtolPodSpec()
    res = analyze_evtol_pod(spec)

    t_hover = 16.0 * GRAVITY_M_S2 / 4.0
    disk_a = 0.25 * math.pi * (0.76 ** 2)
    exp_p_hover = (t_hover ** 1.5) / (0.72 * math.sqrt(2.0 * 1.225 * disk_a))
    assert res.hover_thrust_per_pod_n == pytest.approx(t_hover, rel=1e-12)
    assert res.hover_shaft_power_w == pytest.approx(exp_p_hover, rel=1e-12)
    assert res.hover_electrical_power_w == pytest.approx(exp_p_hover / (0.88 * 0.96), rel=1e-12)
    assert res.motor_thermal_margin_c > 20.0
    assert res.boom_bending_sf > 5.0
    assert res.boom_tip_deflection_mm > 0.0
    assert res.hinge_pin_sf > 2.0
    assert res.battery_hover_endurance_min > 20.0
    assert res.passes_design is True

    assert len(res.bom) == 7
    assert res.pod_total_mass_kg == pytest.approx(sum(b.extended_mass_kg for b in res.bom))
    assert res.pod_bom_cost_usd == pytest.approx(sum(b.extended_cost_usd for b in res.bom))

    # Larger rotor lowers disk loading & hover power, extending endurance
    big_rotor = analyze_evtol_pod(EvtolPodSpec(rotor_diameter=960.0 * mm))
    assert big_rotor.disk_loading_n_m2 < res.disk_loading_n_m2
    assert big_rotor.hover_shaft_power_w < res.hover_shaft_power_w
    assert big_rotor.battery_hover_endurance_min > res.battery_hover_endurance_min

    payload = json.loads(json.dumps(res.to_dict()))
    assert len(payload["bom"]) == 7
    md = res.to_markdown()
    assert "eVTOL Propulsion Pod Engineering Dossier" in md
    assert "KF-EV-100" in md and "KF-EV-700" in md


def test_pint_inch_mm_parity_and_validation_refusals() -> None:
    """Inch and mm specs produce identical results; invalid inputs raise TypeError/ValueError."""
    r_mm = analyze_evtol_pod(
        EvtolPodSpec(rotor_diameter=762.0 * mm, boom_length=508.0 * mm, boom_od=38.1 * mm, boom_wall=2.54 * mm)
    )
    r_in = analyze_evtol_pod(
        EvtolPodSpec(rotor_diameter=30.0 * inch, boom_length=20.0 * inch, boom_od=1.5 * inch, boom_wall=0.1 * inch)
    )
    assert r_in.hover_shaft_power_w == pytest.approx(r_mm.hover_shaft_power_w, rel=1e-9)
    assert r_in.boom_root_bending_stress_mpa == pytest.approx(r_mm.boom_root_bending_stress_mpa, rel=1e-9)

    with pytest.raises(TypeError, match="Pint length Quantity"):
        analyze_evtol_pod(EvtolPodSpec(rotor_diameter=760.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="boom_od must exceed"):
        analyze_evtol_pod(EvtolPodSpec(boom_od=10.0 * mm, boom_wall=5.0 * mm))
    with pytest.raises(ValueError, match="figure_of_merit"):
        analyze_evtol_pod(EvtolPodSpec(figure_of_merit=1.2))
    with pytest.raises(ValueError, match="num_rotors"):
        analyze_evtol_pod(EvtolPodSpec(num_rotors=0))


@pytest.mark.occ
def test_occ_evtol_pod_compound_validity_volumes_bbox_and_step(tmp_path: Path) -> None:
    """5-solid eVTOL pod compound is valid, matches exact analytical volumes & exports STEP."""
    spec = EvtolPodSpec()
    step_file = tmp_path / "evtol_pod.step"
    res = build_evtol_propulsion_pod_occ(spec, step_out=step_file)

    assert res.valid is True
    assert res.solid_count == 5
    for name, exp_vol in res.sizing.analytical_occ_volumes_mm3.items():
        assert res.part_volumes_mm3[name] == pytest.approx(exp_vol, rel=1e-3)
    assert res.total_volume_mm3 == pytest.approx(
        sum(res.sizing.analytical_occ_volumes_mm3.values()), rel=1e-3
    )

    xmin, _ymin, zmin, xmax, _ymax, zmax = res.bbox_mm
    assert xmin == pytest.approx(-52.0, abs=0.2)
    assert xmax == pytest.approx(420.0 + 48.0, abs=0.2)
    assert zmin == pytest.approx(-18.0 - 42.0, abs=0.2)
    assert zmax == pytest.approx(18.0 + 18.0, abs=0.2)
    assert step_file.exists() and step_file.stat().st_size > 1000

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["valid"] is True
    assert payload["solid_count"] == 5
