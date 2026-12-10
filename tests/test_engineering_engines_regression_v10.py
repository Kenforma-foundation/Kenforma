"""Cross-Discipline Regression Gate v10 (Sprints 71-74).

Verifies fresh-subprocess zero-OCC/PyQt6/OpenGL import hygiene and golden
analytical / physical invariants across all 15 Sprint 71-74 engineering modules:
  1. kenforma.physics.occ_pump_impeller
  2. kenforma.toolbox.occ_belleville_stack
  3. kenforma.cam.turn_mill_caxis
  4. kenforma.physics.occ_optical_baffle
  5. kenforma.fem.api579_fad
  6. kenforma.toolbox.timing_belt_harmonic
  7. kenforma.sheet_metal.deep_draw_multistage
  8. kenforma.physics.occ_uhv_chamber
  9. kenforma.physics.magnetics_actuator
 10. kenforma.additive.binder_jet_sintering
 11. kenforma.drawing.wire_cutlist_cloud
 12. kenforma.plm.spares_tco
 13. kenforma.fem.impact_energy_absorber
 14. kenforma.tolerance.optical_wavefront
 15. kenforma.routing.hydrogen_piping_vent
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.units import mm

SPRINT_71_74_MODULES = (
    'kenforma.physics.occ_pump_impeller',
    'kenforma.toolbox.occ_belleville_stack',
    'kenforma.cam.turn_mill_caxis',
    'kenforma.physics.occ_optical_baffle',
    'kenforma.fem.api579_fad',
    'kenforma.toolbox.timing_belt_harmonic',
    'kenforma.sheet_metal.deep_draw_multistage',
    'kenforma.physics.occ_uhv_chamber',
    'kenforma.physics.magnetics_actuator',
    'kenforma.additive.binder_jet_sintering',
    'kenforma.drawing.wire_cutlist_cloud',
    'kenforma.plm.spares_tco',
    'kenforma.fem.impact_energy_absorber',
    'kenforma.tolerance.optical_wavefront',
    'kenforma.routing.hydrogen_piping_vent',
)


def test_all_15_modules_zero_occ_qt_opengl_import_hygiene():
    imports = ', '.join(SPRINT_71_74_MODULES)
    code = (
        f'import sys, {imports}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_reg_01_occ_pump_impeller_euler_head_and_npsh():
    from kenforma.physics.occ_pump_impeller import PumpImpellerSpec, analyze_pump_impeller

    res = analyze_pump_impeller(
        PumpImpellerSpec(
            inlet_diameter=70.0 * mm, outlet_diameter=180.0 * mm,
            inlet_blade_width=24.0 * mm, outlet_blade_width=14.0 * mm,
            hub_diameter=36.0 * mm, bore_diameter=20.0 * mm,
            num_blades=7, rpm=2900.0, flow_rate_m3_h=60.0, npsha_m=8.0,
        )
    )
    assert res.euler_head_ideal_m > res.euler_head_slip_m > res.actual_head_m > 0.0
    assert 0.5 < res.slip_factor_wiesner < 1.0
    assert res.shaft_power_kw > res.hydraulic_power_kw > 0.0
    assert res.cavitation_ok is True
    assert json.dumps(res.to_dict())


def test_reg_02_occ_belleville_stack_din2092():
    from kenforma.toolbox.occ_belleville_stack import analyze_belleville_stack, get_belleville_stack_preset

    res = analyze_belleville_stack(get_belleville_stack_preset('din2093_b50_2p3s'))
    assert res.n_total_discs == 6
    assert res.stack_loading_force_n > res.stack_nominal_force_n > res.stack_unloading_force_n > 0.0
    assert res.sigma_om_mpa < 0.0
    assert res.stack_free_height_mm == pytest.approx(3.0 * (1.4 + 4.0), rel=1e-9)
    assert json.dumps(res.to_dict())


def test_reg_03_cam_turn_mill_caxis_polar_and_cylindrical():
    from kenforma.cam.turn_mill_caxis import (
        CylindricalWrapSpec,
        PolarPolygonSpec,
        plan_cylindrical_wrap_milling,
        plan_polar_polygon_milling,
    )

    pol = plan_polar_polygon_milling(
        PolarPolygonSpec(stock_diameter=40.0 * mm, across_flats=30.0 * mm, flat_length=15.0 * mm, cutter_diameter=10.0 * mm, n_sides=6)
    )
    assert pol.n_sides == 6
    assert any('G12.1' in ln for ln in pol.gcode_lines)

    cyl = plan_cylindrical_wrap_milling(
        CylindricalWrapSpec(
            cylinder_diameter=50.0 * mm, cutter_diameter=6.0 * mm, slot_depth=3.0 * mm,
            planar_waypoints_mm=[(0.0, 0.0), (20.0, 25.0 * math.pi / 2.0)],
        )
    )
    assert cyl.total_c_sweep_deg == pytest.approx(90.0, rel=1e-3)
    assert any('G07.1' in ln for ln in cyl.gcode_lines)
    assert json.dumps(pol.to_dict())
    assert json.dumps(cyl.to_dict())


def test_reg_04_occ_optical_baffle_stray_light():
    from kenforma.physics.occ_optical_baffle import OpticalBaffleSpec, analyze_optical_baffle

    res = analyze_optical_baffle(OpticalBaffleSpec())
    assert res.blocks_direct_sun is True
    assert res.vane_count >= 2
    assert res.pst_estimate < 1e-3
    assert res.total_volume_mm3 > 0.0
    assert json.dumps(res.to_dict())


def test_reg_05_fem_api579_fad_and_lbb():
    from kenforma.fem.api579_fad import (
        FADAssessmentSpec,
        LBBSpec,
        analyze_api579_fad,
        analyze_leak_before_break,
        api579_option1_kr_limit,
    )

    assert api579_option1_kr_limit(0.0) == pytest.approx(1.0, rel=1e-9)
    assert api579_option1_kr_limit(0.5) > api579_option1_kr_limit(1.0)
    fad = analyze_api579_fad(
        FADAssessmentSpec(
            crack_type='through_wall', wall_thickness=12.0 * mm, crack_half_length=10.0 * mm,
            primary_membrane_mpa=140.0, yield_strength_mpa=350.0, uts_mpa=520.0,
            fracture_toughness_mpa_sqrt_m=90.0, cylinder_radius=200.0 * mm,
        )
    )
    assert fad.is_acceptable is True
    assert fad.reserve_factor > 1.0

    lbb = analyze_leak_before_break(
        LBBSpec(
            cylinder_radius=200.0 * mm, wall_thickness=12.0 * mm, internal_pressure_mpa=8.0,
            yield_strength_mpa=350.0, uts_mpa=520.0, fracture_toughness_mpa_sqrt_m=120.0,
        )
    )
    assert lbb.critical_crack_length_2c_mm > lbb.detectable_crack_length_2c_mm
    assert json.dumps(fad.to_dict())
    assert json.dumps(lbb.to_dict())


def test_reg_06_toolbox_timing_belt_and_harmonic_drive():
    from kenforma.toolbox.timing_belt_harmonic import (
        HarmonicDriveSpec,
        TimingBeltSpec,
        analyze_harmonic_drive,
        analyze_timing_belt_drive,
    )

    belt = analyze_timing_belt_drive(
        TimingBeltSpec('HTD_5M', 24, 48, 25.0, 1500.0, 8.0, target_center_distance_mm=180.0)
    )
    assert belt.tim_adequate is True
    assert belt.passes_design is True
    assert belt.span_natural_freq_hz > 0.0

    hd = analyze_harmonic_drive(HarmonicDriveSpec(flexspline_teeth=200, circular_spline_teeth=202, output_torque_nm=20.0))
    assert hd.gear_ratio == pytest.approx(100.0, rel=1e-9)
    assert hd.passes_design is True
    assert json.dumps(belt.to_dict())
    assert json.dumps(hd.to_dict())


def test_reg_07_sheet_metal_deep_draw_multistage():
    from kenforma.sheet_metal.deep_draw_multistage import DeepDrawSpec, plan_multistage_deep_draw

    res = plan_multistage_deep_draw(
        DeepDrawSpec(cup_diameter=40.0 * mm, cup_height=80.0 * mm, blank_thickness=1.2 * mm, material='dqsk_steel')
    )
    assert res.num_stages >= 2
    assert res.blank_diameter_mm > res.final_cup_diameter_mm
    assert res.is_feasible is True
    assert json.dumps(res.to_dict())


def test_reg_08_occ_uhv_chamber_conductance_and_base_pressure():
    from kenforma.physics.occ_uhv_chamber import analyze_uhv_chamber, uhv_spec_from_cf_preset

    res = analyze_uhv_chamber(uhv_spec_from_cf_preset('CF100', spool_length=300.0 * mm, pump_speed_l_s=300.0))
    assert 0.0 < res.effective_pump_speed_l_s < 300.0
    assert res.base_pressure_torr < 1e-8
    assert res.analytical_solid_volume_mm3 > 0.0
    assert json.dumps(res.to_dict())


def test_reg_09_physics_magnetics_halbach_solenoid_vcm():
    from kenforma.physics.magnetics_actuator import (
        HalbachArraySpec,
        SolenoidSpec,
        VoiceCoilSpec,
        analyze_halbach_array,
        analyze_solenoid_actuator,
        analyze_voice_coil_motor,
    )

    hb = analyze_halbach_array(
        HalbachArraySpec('linear', 'ndfeb_n52', 8, wavelength=40.0 * mm, magnet_thickness=10.0 * mm, air_gap=2.0 * mm)
    )
    assert 0.2 < hb.peak_gap_flux_t < 1.5
    sol = analyze_solenoid_actuator(
        SolenoidSpec(num_turns=400, current_a=2.0, coil_resistance_ohm=4.0, plunger_diameter=20.0 * mm, air_gap=1.5 * mm)
    )
    assert sol.pull_force_n > 0.0
    vcm = analyze_voice_coil_motor(
        VoiceCoilSpec(air_gap_flux_t=0.6, coil_mean_diameter=30.0 * mm, num_turns_in_gap=80, wire_diameter=0.5 * mm, current_a=1.5)
    )
    assert vcm.lorentz_force_n == pytest.approx(vcm.force_constant_kf_n_per_a * 1.5, rel=1e-6)
    assert json.dumps(hb.to_dict())


def test_reg_10_additive_binder_jet_sintering():
    from kenforma.additive.binder_jet_sintering import BinderJetSinterSpec, analyze_binder_jet_sintering

    res = analyze_binder_jet_sintering(BinderJetSinterSpec('ss_316l', (40.0, 30.0, 20.0), 15.0))
    vol_ratio = (1.0 - res.shrinkage_x) * (1.0 - res.shrinkage_y) * (1.0 - res.shrinkage_z)
    assert vol_ratio == pytest.approx(res.green_rel_density / res.sintered_rel_density, rel=1e-9)
    assert res.prescale_z > res.prescale_x > 1.0
    assert json.dumps(res.to_dict())


def test_reg_11_drawing_wire_cutlist_and_revision_cloud_svg():
    from kenforma.drawing.wire_cutlist_cloud import (
        RevisionCloudSpec,
        WireConnectionInput,
        compile_wire_cutlist,
        render_revision_cloud_svg,
    )

    cl = compile_wire_cutlist([
        WireConnectionInput('W1', 'J1-1', 'J2-1', 450.0 * mm, awg=18, color='RED'),
        WireConnectionInput('W2', 'J1-2', 'J2-2', 450.0 * mm, awg=18, color='BLK'),
    ])
    assert cl.total_wires == 2
    assert ET.fromstring(cl.svg) is not None

    cloud = render_revision_cloud_svg(RevisionCloudSpec(10.0 * mm, 10.0 * mm, 60.0 * mm, 30.0 * mm, rev_label='C'))
    assert ET.fromstring(cloud.svg) is not None
    assert json.dumps(cl.to_dict())


def test_reg_12_plm_spares_poisson_and_tco():
    from kenforma.plm.spares_tco import SparePartSpec, TCOSpec, analyze_fleet_spares_and_tco, poisson_cdf

    assert poisson_cdf(0, 2.0) == pytest.approx(math.exp(-2.0), rel=1e-9)
    rep = analyze_fleet_spares_and_tco(
        TCOSpec('CNC Cell', fleet_size=8, horizon_years=10),
        [SparePartSpec('SP-1', 'Spindle Cartridge', mtbf_hours=15000.0, unit_cost_usd=2500.0)],
    )
    assert rep.spares[0].achieved_fill_rate >= 0.95
    assert 0.0 < rep.npv_tco_usd < rep.undiscounted_tco_usd
    assert json.dumps(rep.to_dict())


def test_reg_13_fem_impact_energy_absorber():
    from kenforma.fem.impact_energy_absorber import (
        ImpactAbsorberSpec,
        analyze_impact_absorber,
        optimize_cushion_pad,
    )

    opt = optimize_cushion_pad('al_honeycomb_5052', payload_mass_kg=15.0, drop_height=1000.0 * mm, max_allowed_g=35.0)
    side = math.sqrt(opt.optimal_area_mm2)
    res = analyze_impact_absorber(
        ImpactAbsorberSpec(
            'al_honeycomb_5052', 15.0, 1000.0 * mm, side * mm, side * mm, (opt.min_thickness_mm * 1.1) * mm,
            max_allowed_g=35.0,
        )
    )
    assert res.bottomed_out is False
    assert res.passes_design is True
    assert json.dumps(res.to_dict())


def test_reg_14_tolerance_optical_wavefront_zernike_strehl():
    from kenforma.tolerance.optical_wavefront import analyze_optical_wavefront, generate_zernike_surface_map

    pts = generate_zernike_surface_map(50.0, {'tip_x': 50.0, 'defocus': 30.0, 'primary_spherical': 10.0}, grid_n=17)
    res = analyze_optical_wavefront(pts, aperture_radius_mm=50.0, wavelength_nm=632.8)
    assert res.zernike_coeffs_nm['primary_spherical'] == pytest.approx(10.0, abs=1e-7)
    assert res.is_diffraction_limited is True
    assert res.strehl_pttd_removed >= 0.80
    assert json.dumps(res.to_dict())


def test_reg_15_routing_hydrogen_piping_and_relief_vent():
    from kenforma.routing.hydrogen_piping_vent import (
        abel_noble_h2_state,
        analyze_hydrogen_piping,
        size_hydrogen_relief_vent,
    )

    st = abel_noble_h2_state(70.0, 20.0)
    assert st.compressibility_z > 1.3
    pipe = analyze_hydrogen_piping(25.4 * mm, 70.0, material='ss_316l', liner_material='hdpe', liner_thickness=2.0 * mm)
    assert pipe.min_required_wall_mm > 0.0
    assert pipe.permeation_rate_ncc_hr > 0.0
    vent = size_hydrogen_relief_vent(70.0, 4.0 * mm)
    assert vent.is_choked is True
    assert vent.recommended_safety_clearance_m > 0.0
    assert json.dumps(pipe.to_dict())
    assert json.dumps(vent.to_dict())
