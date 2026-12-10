"""Tests for FEM v25 piezoelectric stack actuator & cantilever bimorph harvester."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.piezo_actuator import (
    PIEZO_MATERIALS,
    PiezoBimorphSpec,
    PiezoStackSpec,
    analyze_piezo_bimorph,
    analyze_piezo_stack,
)
from kenforma.units import inch, mm


def test_multilayer_piezo_stack_stroke_blocked_force_and_heating() -> None:
    base = analyze_piezo_stack(
        PiezoStackSpec(
            layer_thickness=0.1 * mm,
            cross_section_width=10.0 * mm,
            cross_section_depth=10.0 * mm,
            n_layers=100,
            drive_voltage_v=150.0,
            drive_freq_hz=200.0,
            material='pzt_5h',
        )
    )
    # Free stroke: 100 * 593e-12 * 150 = 8.895 um
    assert base.free_stroke_um == pytest.approx(8.895, rel=1e-6)
    assert base.blocked_force_n == pytest.approx(base.axial_stiffness_n_um * base.free_stroke_um, rel=1e-9)
    assert base.is_field_safe

    # At impedance match k_ext == k_a, loaded stroke is exactly half of free stroke
    matched = analyze_piezo_stack(
        PiezoStackSpec(
            layer_thickness=0.1 * mm,
            cross_section_width=10.0 * mm,
            cross_section_depth=10.0 * mm,
            n_layers=100,
            drive_voltage_v=150.0,
            external_load_stiffness_n_m=base.axial_stiffness_n_um * 1e6,
            material='pzt_5h',
        )
    )
    assert matched.loaded_stroke_um == pytest.approx(0.5 * base.free_stroke_um, rel=1e-9)

    # Hard PZT-4 has much lower dielectric self-heating than soft PZT-5H
    hard = analyze_piezo_stack(
        PiezoStackSpec(0.1 * mm, 10.0 * mm, 10.0 * mm, n_layers=100, drive_voltage_v=150.0, drive_freq_hz=200.0, material='pzt_4')
    )
    assert hard.self_heating_power_w < base.self_heating_power_w

    # Over-voltage triggers electric-field breakdown warning
    over_v = analyze_piezo_stack(
        PiezoStackSpec(0.1 * mm, 10.0 * mm, 10.0 * mm, n_layers=100, drive_voltage_v=300.0, material='pzt_5h')
    )
    assert not over_v.is_field_safe
    assert any('Electric field' in w for w in over_v.warnings)


def test_cantilever_bimorph_deflection_and_energy_harvesting() -> None:
    par = analyze_piezo_bimorph(
        PiezoBimorphSpec(
            length=40.0 * mm,
            width=12.0 * mm,
            piezo_layer_thickness=0.25 * mm,
            substrate_thickness=0.15 * mm,
            tip_mass_kg=0.008,
            drive_voltage_v=50.0,
            base_accel_g=1.0,
            wiring='parallel',
            material='pzt_5h',
        )
    )
    ser = analyze_piezo_bimorph(
        PiezoBimorphSpec(
            length=40.0 * mm,
            width=12.0 * mm,
            piezo_layer_thickness=0.25 * mm,
            substrate_thickness=0.15 * mm,
            tip_mass_kg=0.008,
            drive_voltage_v=50.0,
            base_accel_g=1.0,
            wiring='series',
            material='pzt_5h',
        )
    )
    # Parallel gives 2x tip deflection and 4x capacitance vs series at same drive voltage
    assert par.actuator_tip_deflection_um == pytest.approx(2.0 * ser.actuator_tip_deflection_um, rel=1e-9)
    assert par.capacitance_nf == pytest.approx(4.0 * ser.capacitance_nf, rel=1e-9)
    assert par.harvested_power_mw > 0.0

    # Doubling base acceleration quadruples harvested power (P ~ a_g^2)
    par_2g = analyze_piezo_bimorph(
        PiezoBimorphSpec(
            40.0 * mm, 12.0 * mm, 0.25 * mm, 0.15 * mm, tip_mass_kg=0.008, base_accel_g=2.0, wiring='parallel'
        )
    )
    assert par_2g.harvested_power_mw == pytest.approx(4.0 * par.harvested_power_mw, rel=1e-9)

    # Severely mismatched load resistance yields lower power + warning
    bad_r = analyze_piezo_bimorph(
        PiezoBimorphSpec(
            40.0 * mm, 12.0 * mm, 0.25 * mm, 0.15 * mm, tip_mass_kg=0.008, load_resistance_ohm=1e8
        )
    )
    assert bad_r.harvested_power_mw < par.harvested_power_mw
    assert any('off optimal match' in w for w in bad_r.warnings)


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    s_mm = analyze_piezo_stack(PiezoStackSpec(0.254 * mm, 12.7 * mm, 12.7 * mm, n_layers=50))
    s_in = analyze_piezo_stack(PiezoStackSpec(0.01 * inch, 0.5 * inch, 0.5 * inch, n_layers=50))
    assert s_mm.blocked_force_n == pytest.approx(s_in.blocked_force_n, rel=1e-9)

    b_mm = analyze_piezo_bimorph(PiezoBimorphSpec(50.8 * mm, 12.7 * mm, 0.254 * mm, 0.127 * mm))
    b_in = analyze_piezo_bimorph(PiezoBimorphSpec(2.0 * inch, 0.5 * inch, 0.01 * inch, 0.005 * inch))
    assert b_mm.resonant_freq_hz == pytest.approx(b_in.resonant_freq_hz, rel=1e-9)
    assert b_mm.harvested_power_mw == pytest.approx(b_in.harvested_power_mw, rel=1e-9)

    for obj in (s_mm, b_mm):
        payload = json.loads(json.dumps(obj.to_dict()))
        assert isinstance(payload['warnings'], list)
    assert len(PIEZO_MATERIALS) >= 4

    with pytest.raises(TypeError):
        analyze_piezo_stack(PiezoStackSpec(0.1, 10.0 * mm, 10.0 * mm))
    with pytest.raises(ValueError):
        analyze_piezo_stack(PiezoStackSpec(0.1 * mm, 10.0 * mm, 10.0 * mm, material='quartz_fake'))
    with pytest.raises(ValueError):
        analyze_piezo_bimorph(PiezoBimorphSpec(40.0 * mm, 10.0 * mm, 0.2 * mm, 0.1 * mm, wiring='delta'))


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.fem.piezo_actuator\n'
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
