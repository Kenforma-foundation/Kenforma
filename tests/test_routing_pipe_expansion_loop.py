"""Tests for Routing v8 ASME B31.3 thermal expansion loops (U/L/Z)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.routing.pipe_expansion_loop import (
    B313_PIPE_MATERIALS,
    PipeExpansionLoopSpec,
    analyze_pipe_expansion_loop,
    compare_loop_configurations,
)
from kenforma.units import inch, meter, mm


def test_asme_b313_thermal_growth_allowable_and_autosizing() -> None:
    spec = PipeExpansionLoopSpec(
        run_length=40.0 * meter,
        outer_diameter=168.3 * mm,
        wall_thickness=7.11 * mm,
        install_temp_c=20.0,
        operating_temp_c=220.0,
        loop_type='U',
        material='a106_b',
        thermal_cycles=7000,
    )
    res = analyze_pipe_expansion_loop(spec)
    # dL = 11.7e-6 * 40000 * 200 = 93.6 mm
    assert res.thermal_growth_mm == pytest.approx(93.6, rel=1e-9)
    # S_A = 1.0 * (1.25 * 137.9 + 0.25 * 137.9) = 206.85 MPa
    assert res.allowable_stress_range_mpa == pytest.approx(206.85, rel=1e-9)
    assert res.cycle_reduction_factor_f == pytest.approx(1.0)
    assert res.elbow_flexibility_k >= 1.0
    assert res.elbow_sif_inplane >= 1.0
    # Auto-sized leg meets S_E == S_A exactly
    assert res.stress_ratio == pytest.approx(1.0, rel=1e-9)
    assert res.is_acceptable

    # High-cycle service (100,000 cycles) reduces f < 1.0 and increases min leg length
    spec_hc = PipeExpansionLoopSpec(
        run_length=40.0 * meter,
        outer_diameter=168.3 * mm,
        wall_thickness=7.11 * mm,
        install_temp_c=20.0,
        operating_temp_c=220.0,
        loop_type='U',
        material='a106_b',
        thermal_cycles=100000,
    )
    res_hc = analyze_pipe_expansion_loop(spec_hc)
    assert res_hc.cycle_reduction_factor_f < 1.0
    assert res_hc.min_required_leg_length_m > res.min_required_leg_length_m


def test_l_z_u_loop_ordering_and_overstress_warning() -> None:
    rows = compare_loop_configurations(
        run_length=30.0 * meter,
        outer_diameter=114.3 * mm,
        wall_thickness=6.02 * mm,
        install_temp_c=20.0,
        operating_temp_c=200.0,
        leg_length=3.5 * meter,
        material='a312_316l',
    )
    by_type = {r['loop_type']: r for r in rows}
    # At identical leg length: U-loop has half the stress & anchor force of L-bend
    assert by_type['U']['expansion_stress_mpa'] < by_type['Z']['expansion_stress_mpa'] < by_type['L']['expansion_stress_mpa']
    assert by_type['U']['relative_anchor_force'] == pytest.approx(0.5, rel=1e-9)

    # Short undersized leg triggers failure & warning
    short = analyze_pipe_expansion_loop(
        PipeExpansionLoopSpec(
            run_length=50.0 * meter,
            outer_diameter=168.3 * mm,
            wall_thickness=7.11 * mm,
            install_temp_c=20.0,
            operating_temp_c=250.0,
            loop_type='L',
            leg_length=1.0 * meter,
            material='a312_304',
        )
    )
    assert not short.is_acceptable
    assert short.stress_ratio > 1.0
    assert any('exceeds ASME B31.3 S_A' in w for w in short.warnings)


def test_pint_unit_parity_json_and_refusals() -> None:
    r_si = analyze_pipe_expansion_loop(
        PipeExpansionLoopSpec(25.4 * meter, 101.6 * mm, 6.35 * mm, leg_length=2.54 * meter)
    )
    r_imp = analyze_pipe_expansion_loop(
        PipeExpansionLoopSpec(1000.0 * inch, 4.0 * inch, 0.25 * inch, leg_length=100.0 * inch)
    )
    assert r_si.thermal_growth_mm == pytest.approx(r_imp.thermal_growth_mm, rel=1e-9)
    assert r_si.expansion_stress_mpa == pytest.approx(r_imp.expansion_stress_mpa, rel=1e-9)
    assert r_si.anchor_reaction_force_n == pytest.approx(r_imp.anchor_reaction_force_n, rel=1e-9)

    payload = json.loads(json.dumps(r_si.to_dict()))
    assert isinstance(payload['warnings'], list)
    assert len(B313_PIPE_MATERIALS) >= 6

    with pytest.raises(TypeError):
        analyze_pipe_expansion_loop(PipeExpansionLoopSpec(30.0, 100.0 * mm, 6.0 * mm))
    with pytest.raises(ValueError):
        analyze_pipe_expansion_loop(
            PipeExpansionLoopSpec(30.0 * meter, 100.0 * mm, 60.0 * mm)
        )
    with pytest.raises(ValueError):
        analyze_pipe_expansion_loop(
            PipeExpansionLoopSpec(30.0 * meter, 100.0 * mm, 6.0 * mm, install_temp_c=50.0, operating_temp_c=50.0)
        )
    with pytest.raises(ValueError):
        analyze_pipe_expansion_loop(
            PipeExpansionLoopSpec(30.0 * meter, 100.0 * mm, 6.0 * mm, loop_type='W')
        )


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.routing.pipe_expansion_loop\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
