"""Cross-Discipline Regression Gate v5 (Sprints 46-49).

Pure-Python + NumPy end-to-end invariant suite (zero OCC, PyQt6, or OpenGL
required) exercising all 14 engineering modules shipped across Sprints 46-49.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.units import mm

SPRINT_46_49_MODULES = (
    'kenforma.physics.occ_heat_exchanger',
    'kenforma.fem.creep_relaxation',
    'kenforma.toolbox.brakes_clutches',
    'kenforma.sheet_metal.roll_hydroforming',
    'kenforma.toolbox.occ_pillow_block',
    'kenforma.physics.acoustic_silencer',
    'kenforma.cam.probing_wcs',
    'kenforma.plm.supplier_rfq',
    'kenforma.fem.acoustic_panel',
    'kenforma.tolerance.thermal_stackup',
    'kenforma.additive.graded_lattice_cost',
    'kenforma.assembly.hero_turbocharger',
    'kenforma.physics.heatpipe_coldplate',
    'kenforma.routing.battery_busbar_thermal',
)


def test_all_sprint_46_49_modules_have_zero_occ_qt_gl_import_footprint() -> None:
    """Importing all 14 Sprint 46-49 modules in a fresh process pulls zero OCC/Qt/GL."""
    imports = '\n'.join(f'import {m}' for m in SPRINT_46_49_MODULES)
    code = (
        'import sys\n'
        f'{imports}\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_sprint46_heat_exchanger_creep_brakes_and_roll_hydroforming() -> None:
    """Golden invariants for occ_heat_exchanger, creep_relaxation, brakes_clutches, roll_hydroforming."""
    from kenforma.fem.creep_relaxation import (
        CreepDutyStage,
        analyze_norton_creep,
        analyze_robinson_creep_duty,
        analyze_stress_relaxation,
        predict_larson_miller_rupture,
    )
    from kenforma.physics.occ_heat_exchanger import generate_tube_layout, size_shell_and_tube_hx
    from kenforma.sheet_metal.roll_hydroforming import (
        analyze_tube_hydroforming,
        design_roll_forming_flower,
    )
    from kenforma.toolbox.brakes_clutches import (
        DiscBrakeSpec,
        DrumShoeBrakeSpec,
        PlateClutchSpec,
        analyze_disc_brake,
        analyze_drum_shoe_brake,
        analyze_plate_clutch,
    )

    coords = generate_tube_layout(120.0 * mm, 16.0 * mm, 24.0 * mm, layout='triangular')
    assert len(coords) >= 7
    hx = size_shell_and_tube_hx(
        120.0 * mm, 16.0 * mm, 2.0 * mm, 24.0 * mm, 800.0 * mm, 120.0 * mm,
        hot_mass_flow_kg_s=0.8, hot_t_in_c=85.0, hot_t_out_c=55.0,
        cold_mass_flow_kg_s=1.0, cold_t_in_c=20.0, cold_t_out_c=44.0,
    )
    assert hx.overall_u_w_m2k > 0.0 and hx.lmtd_c > 0.0 and hx.n_tubes == len(coords)

    norton = analyze_norton_creep(350.0, 620.0, alloy='Inconel_718')
    lmp = predict_larson_miller_rupture(350.0, 620.0, alloy='Inconel_718')
    rob = analyze_robinson_creep_duty([CreepDutyStage(350.0, 620.0, 100.0)], alloy='Inconel_718')
    relax = analyze_stress_relaxation(350.0, 620.0, 500.0, alloy='Inconel_718')
    assert norton.creep_strain_rate_per_hr > 0.0 and lmp.rupture_life_hours > 0.0
    assert rob.cumulative_damage >= 0.0 and relax.final_stress_mpa < 350.0

    clutch = analyze_plate_clutch(PlateClutchSpec(120.0 * mm, 70.0 * mm, 0.30, 0.40))
    disc = analyze_disc_brake(DiscBrakeSpec(150.0 * mm, 100.0 * mm, 45.0, 0.35, 1.2), inertia_kg_m2=2.0, initial_rpm=1000.0)
    drum = analyze_drum_shoe_brake(DrumShoeBrakeSpec(150.0 * mm, 110.0 * mm, 40.0 * mm, 200.0 * mm, 10.0, 120.0, 0.32, 1.0))
    assert clutch.torque_capacity_nm > 0.0 and disc.stopping_time_s > 0.0 and drum.self_locking is False

    flower = design_roll_forming_flower(40.0 * mm, 1.5 * mm, 3.0 * mm, 90.0, 250.0 * mm)
    hydro = analyze_tube_hydroforming(60.0 * mm, 2.0 * mm, 400.0 * mm, 8.0 * mm)
    assert flower.n_stations >= 2 and hydro.burst_pressure_mpa > hydro.yield_pressure_mpa > 0.0


def test_sprint47_pillow_block_acoustic_silencer_and_cam_probing() -> None:
    """Golden invariants for occ_pillow_block, acoustic_silencer, probing_wcs."""
    from kenforma.cam.probing_wcs import (
        ProbeConfig,
        emit_bore_boss_probe,
        emit_single_surface_probe,
        solve_wcs_alignment,
    )
    from kenforma.physics.acoustic_silencer import (
        analyze_combined_silencer,
        analyze_expansion_chamber,
        analyze_helmholtz_resonator,
        analyze_quarter_wave_stub,
        size_helmholtz_cavity_volume,
    )
    from kenforma.toolbox.occ_pillow_block import size_pillow_block

    pb = size_pillow_block(52.0 * mm, 22.0 * mm, 50.0 * mm, radial_load_n=3000.0, axial_load_n=500.0, shaft_rpm=900.0)
    assert pb.housing_safety_factor > 1.0 and pb.bolt_safety_factor > 1.0 and pb.passes_design is True

    freqs = [100.0, 250.0, 500.0, 1000.0]
    ch = analyze_expansion_chamber(50.0 * mm, 150.0 * mm, 300.0 * mm, freqs_hz=freqs)
    vol_cm3 = size_helmholtz_cavity_volume(250.0, 20.0 * mm, 40.0 * mm)
    hh = analyze_helmholtz_resonator(50.0 * mm, 20.0 * mm, 40.0 * mm, vol_cm3, freqs_hz=freqs)
    qw = analyze_quarter_wave_stub(50.0 * mm, 25.0 * mm, 170.0 * mm, freqs_hz=freqs)
    comb = analyze_combined_silencer([ch, hh, qw])
    assert ch.peak_tl_db > 0.0 and hh.tuning_freq_hz == pytest.approx(250.0, rel=1e-2) and comb.peak_tl_db > 0.0

    cfg = ProbeConfig(6.0 * mm, 2500.0, 4.0 * mm, 1)
    assert 'G65 P9811' in emit_single_surface_probe('X', 20.0 * mm, 1, cfg).gcode
    assert 'G65 P9814' in emit_bore_boss_probe(25.0 * mm, -10.0 * mm, cfg).gcode
    nom = np.array([[0.0, 0.0, 0.0], [100.0, 0.0, 0.0], [0.0, 80.0, 0.0]])
    ang = math.radians(10.0)
    rz = np.array([[math.cos(ang), -math.sin(ang), 0.0], [math.sin(ang), math.cos(ang), 0.0], [0.0, 0.0, 1.0]])
    wcs = solve_wcs_alignment(nom, (nom @ rz.T) + np.array([5.0, -3.0, 2.0]))
    assert wcs.rms_residual_mm < 1e-11 and wcs.g68_angle_deg == pytest.approx(10.0, abs=1e-9)


def test_sprint48_supplier_rfq_acoustic_panel_thermal_stackup_and_graded_lattice() -> None:
    """Golden invariants for supplier_rfq, acoustic_panel, thermal_stackup, graded_lattice_cost."""
    from kenforma.additive.graded_lattice_cost import (
        PowderBedCostSpec,
        analyze_graded_lattice,
        estimate_powder_bed_cost,
    )
    from kenforma.fem.acoustic_panel import analyze_double_wall_tl, analyze_single_panel_tl
    from kenforma.plm.supplier_rfq import (
        PriceBreakTier,
        SupplierQuote,
        analyze_should_cost_sensitivity,
        evaluate_rfq_quotes,
    )
    from kenforma.tolerance.thermal_stackup import (
        ThermalContributor,
        analyze_cylindrical_thermal_fit,
        analyze_thermal_bolt_preload,
        analyze_thermal_stackup,
    )

    q1 = SupplierQuote('V1', 'Alpha', 'PN-1', (PriceBreakTier(1, 50.0), PriceBreakTier(100, 32.0)), 1000.0, 10.0, 0.04, 150.0, 'approved')
    q2 = SupplierQuote('V2', 'Beta', 'PN-1', (PriceBreakTier(1, 45.0), PriceBreakTier(100, 38.0)), 500.0, 18.0, 0.05, 500.0, 'approved')
    rfq = evaluate_rfq_quotes([q1, q2], order_qty=200, should_cost_usd=35.0, require_avl_approved=True)
    sens = analyze_should_cost_sensitivity(12.0, 15.0, 8.0)
    assert rfq.winner_vendor_id == 'V1' and sens.max_unit_cost_usd > sens.min_unit_cost_usd

    sp = analyze_single_panel_tl(6.0 * mm, material='aluminum_6061')
    dw = analyze_double_wall_tl(12.5 * mm, 12.5 * mm, 50.0 * mm, material_1='gypsum_board', material_2='gypsum_board')
    assert sp.coincidence_freq_hz > 0.0 and dw.stc_rating > 0

    ts = analyze_thermal_stackup([
        ThermalContributor('al', 100.0 * mm, 0.05 * mm, 23.6, sensitivity=1.0),
        ThermalContributor('st', 99.8 * mm, 0.03 * mm, 12.2, sensitivity=-1.0),
    ])
    fit = analyze_cylindrical_thermal_fit(50.0 * mm, 0.02 * mm, 23.6, 49.95 * mm, 0.01 * mm, 12.2)
    bolt = analyze_thermal_bolt_preload(40.0 * mm, 10.0 * mm, 250.0, 18000.0)
    assert ts.min_clearance_corner == 'cold_soak' and fit.diametral_shift_hot_mm > 0.0 and bolt.delta_preload_hot_n > 0.0

    lat = analyze_graded_lattice([(10.0 * mm, 0.45), (20.0 * mm, 0.25), (10.0 * mm, 0.45)], topology='gyroid')
    cost = estimate_powder_bed_cost(
        PowderBedCostSpec(45.0, 5.0, 60.0 * mm, 625.0, 8, 4.43, 0.55, 220.0, 110.0, 0.7, 5.0, 18.0, 1.5, 95.0, 6.0, 4.0, 350.0)
    )
    assert lat.mass_savings_pct > 50.0 and cost.unit_part_cost_usd > 0.0


def test_sprint49_turbocharger_heatpipe_coldplate_and_battery_busbar() -> None:
    """Golden invariants for hero_turbocharger, heatpipe_coldplate, battery_busbar_thermal."""
    from kenforma.assembly.hero_turbocharger import size_turbocharger
    from kenforma.physics.heatpipe_coldplate import analyze_heat_pipe, analyze_liquid_cold_plate
    from kenforma.routing.battery_busbar_thermal import (
        BusbarSpec,
        ThermalBarrierSpec,
        analyze_busbar_short_circuit,
        analyze_busbar_steady_state,
        analyze_thermal_runaway_barrier,
    )

    turbo = size_turbocharger(rpm=95000.0, mass_flow_kg_s=0.22)
    assert turbo.pressure_ratio > 1.0 and turbo.compressor_power_kw > 0.0 and len(turbo.bom) >= 4

    hp = analyze_heat_pipe(8.0 * mm, 0.5 * mm, 0.6 * mm, 50.0 * mm, 100.0 * mm, 50.0 * mm, 0.05 * mm, heat_load_w=40.0)
    cp = analyze_liquid_cold_plate(20, 1.0 * mm, 4.0 * mm, 120.0 * mm, 3.0 * mm, flow_rate_lpm=2.5, heat_load_w=350.0)
    assert hp.q_max_w > 0.0 and cp.junction_temp_c > cp.outlet_temp_c > 25.0

    bus = BusbarSpec('copper_c110', 30.0 * mm, 3.0 * mm, 250.0 * mm)
    ss = analyze_busbar_steady_state(bus, current_a=250.0)
    sc = analyze_busbar_short_circuit(bus, 8000.0, 0.05, 20.0 * mm)
    bar = analyze_thermal_runaway_barrier(ThermalBarrierSpec('aerogel', 2.0 * mm, 8000.0, 0.9), target_delay_s=300.0)
    assert ss.rated_ampacity_a > 0.0 and sc.survived_without_melting is True and bar.time_to_trigger_s > 0.0
    assert json.loads(json.dumps(bar.to_dict()))['barrier_material'] == 'aerogel'
