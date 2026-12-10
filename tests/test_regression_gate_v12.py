"""Cross-Discipline Regression Gate v12 (Sprints 81-84).

Verifies fresh-subprocess zero-OCC/PyQt6/OpenGL import hygiene, cross-discipline
analytical chains, and OCC B-Rep + STEP export invariants across all 15
Sprint 81-84 engineering modules:
  1. kenforma.features.occ_vapor_chamber
  2. kenforma.features.occ_axial_compressor
  3. kenforma.features.occ_cryo_valve
  4. kenforma.features.occ_harmonic_flexspline
  5. kenforma.fem.bolted_flange_gasket
  6. kenforma.physics.rotordynamics_campbell
  7. kenforma.tolerance.datum_shift_mmc
  8. kenforma.toolbox.hydraulic_manifold
  9. kenforma.cam.five_axis_swarf
 10. kenforma.sheet_metal.tube_hydroforming
 11. kenforma.mold.hot_runner_manifold
 12. kenforma.routing.hv_busbar
 13. kenforma.drawing.weld_symbol_svg
 14. kenforma.plm.fmea_fta
 15. kenforma.physics.acoustics_muffler
"""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from kenforma.units import mm

SPRINT_81_84_MODULES = (
    'kenforma.features.occ_vapor_chamber',
    'kenforma.features.occ_axial_compressor',
    'kenforma.features.occ_cryo_valve',
    'kenforma.features.occ_harmonic_flexspline',
    'kenforma.fem.bolted_flange_gasket',
    'kenforma.physics.rotordynamics_campbell',
    'kenforma.tolerance.datum_shift_mmc',
    'kenforma.toolbox.hydraulic_manifold',
    'kenforma.cam.five_axis_swarf',
    'kenforma.sheet_metal.tube_hydroforming',
    'kenforma.mold.hot_runner_manifold',
    'kenforma.routing.hv_busbar',
    'kenforma.drawing.weld_symbol_svg',
    'kenforma.plm.fmea_fta',
    'kenforma.physics.acoustics_muffler',
)


def test_all_15_modules_zero_occ_qt_opengl_import_hygiene():
    imports = ', '.join(SPRINT_81_84_MODULES)
    code = (
        f'import sys, {imports}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_chain_turbomachinery_swarf_cryo_flange_gdt_weld():
    from kenforma.cam.five_axis_swarf import (
        ImpellerBladeSpec,
        SwarfToolSpec,
        plan_five_axis_swarf,
    )
    from kenforma.drawing.weld_symbol_svg import WeldCalloutSpec, build_weld_map_svg
    from kenforma.features.occ_axial_compressor import (
        AxialCompressorSpec,
        analyze_axial_compressor,
    )
    from kenforma.features.occ_cryo_valve import CryoValveSpec, analyze_cryo_valve
    from kenforma.fem.bolted_flange_gasket import (
        BoltedFlangeGasketSpec,
        analyze_bolted_flange_gasket,
        get_gasket_preset,
    )
    from kenforma.physics.rotordynamics_campbell import (
        RotorCampbellSpec,
        analyze_rotordynamics_campbell,
        compute_iso1940_unbalance,
    )
    from kenforma.tolerance.datum_shift_mmc import (
        DatumFeatureSpec,
        FeatureOfSizeSpec,
        analyze_datum_shift_mmc,
    )

    # 1. Axial compressor blisk -> 5-axis SWARF CAM + Campbell rotordynamics
    comp_spec = AxialCompressorSpec()
    comp = analyze_axial_compressor(comp_spec)
    assert comp.r_tip_mm > comp.r_hub_mm > 0.0
    assert comp.tip_speed_m_s > 0.0

    swarf = plan_five_axis_swarf(
        ImpellerBladeSpec(hub_radius=comp.r_hub_mm * mm, shroud_radius=comp.r_tip_mm * mm),
        SwarfToolSpec(),
    )
    assert swarf.station_count >= 5
    assert swarf.blade_height_mm > 0.0
    assert json.dumps(swarf.to_dict())

    rotor = analyze_rotordynamics_campbell(
        RotorCampbellSpec(
            rotor_mass_kg=12.0,
            shaft_stiffness_n_per_m=4.5e7,
            polar_inertia_ip_kg_m2=0.035,
            transverse_inertia_id_kg_m2=0.022,
            angular_stiffness_n_m_per_rad=6.0e5,
            operating_rpm=12000.0,
        )
    )
    assert rotor.jeffcott_critical_rpm > 0.0
    assert rotor.forward_critical_1x_rpm > rotor.backward_critical_1x_rpm
    e_per, u_per = compute_iso1940_unbalance(12.0, 12000.0, balance_grade_g=2.5)
    assert e_per > 0.0 and u_per > 0.0

    # 2. Cryo valve -> bolted flange gasket + ASME Y14.5 datum shift + AWS weld SVG
    cryo_spec = CryoValveSpec()
    cryo = analyze_cryo_valve(cryo_spec)
    assert cryo.wall_safety_factor > 1.0
    assert cryo.bonnet_heat_leak_w > 0.0

    preset = get_gasket_preset('spiral_wound_ss_graphite')
    flange = analyze_bolted_flange_gasket(
        BoltedFlangeGasketSpec(
            gasket=preset.name,
            gasket_od_mm=160.0,
            gasket_id_mm=120.0,
            bolt_circle_dia_mm=200.0,
            flange_od_mm=240.0,
            flange_thickness_mm=42.0,
            num_bolts=8,
            bolt_nominal_dia_mm=20.0,
            bolt_root_area_mm2=245.0,
            design_pressure_mpa=5.0,
        )
    )
    assert flange.assembly_bolt_load_kn > 0.0
    assert flange.seating_gasket_stress_mpa > 0.0
    assert json.dumps(flange.to_dict())

    gdt = analyze_datum_shift_mmc(
        FeatureOfSizeSpec(
            feature_kind='internal',
            nominal_size_mm=22.0,
            plus_tol_mm=0.25,
            minus_tol_mm=0.05,
            position_tol_mm=0.20,
            material_condition='MMC',
            actual_mating_size_mm=22.10,
        ),
        datum=DatumFeatureSpec(
            datum_letter='A',
            feature_kind='internal',
            nominal_size_mm=120.0,
            plus_tol_mm=0.10,
            minus_tol_mm=0.05,
            datum_boundary_tol_mm=0.05,
            boundary_modifier='MMB',
            actual_mating_size_mm=120.05,
        ),
    )
    assert gdt.bonus_tolerance_mm > 0.0
    assert gdt.datum_shift_mm > 0.0
    assert json.dumps(gdt.to_dict())

    weld = build_weld_map_svg(
        [
            WeldCalloutSpec(
                weld_id='W-01',
                weld_type='fillet',
                leg_size=6.0 * mm,
                weld_length=120.0 * mm,
            ),
            WeldCalloutSpec(
                weld_id='W-02',
                weld_type='v_groove',
                leg_size=8.0 * mm,
                weld_length=90.0 * mm,
            ),
        ],
        title='Cryo Valve Flange Weld Map',
    )
    assert weld.total_callouts == 2
    assert weld.total_weld_length_mm == pytest.approx(210.0)
    root = ET.fromstring(weld.map_svg)
    assert root.tag.endswith('svg')


def test_chain_fluid_forming_molding_hv_busbar_and_acoustics():
    from kenforma.mold.hot_runner_manifold import (
        HotRunnerManifoldSpec,
        analyze_hot_runner_manifold,
    )
    from kenforma.physics.acoustics_muffler import (
        ExpansionChamberSpec,
        HelmholtzResonatorSpec,
        PerforatedTubeSpec,
        analyze_muffler_system,
        helmholtz_resonance_hz,
    )
    from kenforma.routing.hv_busbar import HVBusbarSpec, analyze_hv_busbar
    from kenforma.sheet_metal.tube_hydroforming import (
        TubeHydroformSpec,
        analyze_tube_hydroforming,
    )
    from kenforma.toolbox.hydraulic_manifold import (
        HydraulicManifoldSpec,
        analyze_hydraulic_manifold,
    )

    hyd = analyze_hydraulic_manifold(
        HydraulicManifoldSpec(
            inlet_pressure_mpa=21.0,
            outlet_pressure_mpa=18.5,
            orifice_diameter_mm=4.0,
            gallery_diameter_mm=12.0,
            min_cross_drill_wall_mm=6.0,
            block_yield_mpa=275.0,
        )
    )
    assert hyd.orifice_flow_lpm > 0.0
    assert hyd.cavitation_ok is True
    assert json.dumps(hyd.to_dict())

    hydro = analyze_tube_hydroforming(TubeHydroformSpec())
    assert hydro.burst_max_pressure_mpa > hydro.wrinkling_min_pressure_mpa > 0.0
    assert json.dumps(hydro.to_dict())

    runner = analyze_hot_runner_manifold(HotRunnerManifoldSpec())
    assert runner.total_pressure_drop_mpa > 0.0
    assert runner.total_shot_volume_cm3 > 0.0
    assert json.dumps(runner.to_dict())

    busbar = analyze_hv_busbar(
        HVBusbarSpec(
            bar_width=60.0 * mm,
            bar_thickness=10.0 * mm,
            support_span=500.0 * mm,
            phase_center_spacing=100.0 * mm,
            rms_current_a=800.0,
        )
    )
    assert busbar.cross_section_mm2 == pytest.approx(600.0)
    assert busbar.current_density_a_mm2 > 0.0
    assert json.dumps(busbar.to_dict())

    helmholtz = HelmholtzResonatorSpec(
        main_duct_diameter=50.0 * mm,
        neck_diameter=20.0 * mm,
        neck_length=40.0 * mm,
        cavity_volume_l=1.2,
    )
    f_res = helmholtz_resonance_hz(helmholtz, speed_of_sound_m_s=480.0)
    assert f_res > 0.0
    muffler = analyze_muffler_system(
        [
            ExpansionChamberSpec(50.0 * mm, 140.0 * mm, 260.0 * mm),
            helmholtz,
            PerforatedTubeSpec(50.0 * mm, 130.0 * mm, 200.0 * mm),
        ],
        inlet_diameter=50.0 * mm,
    )
    assert muffler.peak_tl_db > 5.0
    assert muffler.mean_tl_db > 0.0
    assert json.dumps(muffler.to_dict())


def test_chain_harmonic_flexspline_and_fmea_fta_safety_rollup():
    from kenforma.features.occ_harmonic_flexspline import (
        HarmonicFlexsplineSpec,
        analyze_harmonic_flexspline,
    )
    from kenforma.plm.fmea_fta import (
        FMEARowInput,
        FTANode,
        analyze_design_fmea,
        analyze_fault_tree,
    )

    flex = analyze_harmonic_flexspline(HarmonicFlexsplineSpec())
    assert flex.reduction_ratio > 10.0
    assert flex.cup_bending_stress_mpa > 0.0
    assert flex.flex_pitch_diameter_mm > 0.0

    fmea = analyze_design_fmea(
        [
            FMEARowInput(
                item_id='F-01',
                subsystem='HarmonicFlexspline',
                failure_mode='Cup diaphragm fatigue crack',
                effect='Loss of actuator torque',
                cause='Excessive radial wave deflection',
                severity=8,
                occurrence=3,
                detection=4,
            ),
            FMEARowInput(
                item_id='F-02',
                subsystem='CryoFlange',
                failure_mode='Gasket cold-relaxation leak',
                effect='Cryogen boil-off',
                cause='Insufficient bolt seating load',
                severity=9,
                occurrence=2,
                detection=3,
            ),
        ],
        title='S81-S84 Actuator & Cryo FMEA',
    )
    assert fmea.total_items == 2
    assert fmea.max_rpn >= 54
    assert json.dumps(fmea.to_dict())

    tree = FTANode(
        node_id='TOP_ACTUATOR_LOSS',
        kind='OR',
        children=(
            FTANode(node_id='E_FLEX_FATIGUE', kind='BASIC', probability=1.5e-4),
            FTANode(
                node_id='G_DUAL_SEAL_LEAK',
                kind='AND',
                children=(
                    FTANode(node_id='E_PRIMARY_GASKET', kind='BASIC', probability=2.0e-3),
                    FTANode(node_id='E_BACKUP_SEAL', kind='BASIC', probability=3.0e-3),
                ),
            ),
        ),
    )
    fta = analyze_fault_tree(tree)
    assert fta.top_event_probability > 1.5e-4
    assert len(fta.minimal_cut_sets) == 2
    assert 'E_FLEX_FATIGUE' in fta.single_point_failures
    assert json.dumps(fta.to_dict())


@pytest.mark.occ
def test_occ_s81_s84_brep_builders_and_step_export(tmp_path: Path):
    from kenforma.features.occ_axial_compressor import (
        AxialCompressorSpec,
        build_axial_compressor_blisk_brep,
        export_axial_compressor_step,
    )
    from kenforma.features.occ_cryo_valve import (
        CryoValveSpec,
        build_cryo_valve_brep,
        export_cryo_valve_step,
    )
    from kenforma.features.occ_harmonic_flexspline import (
        HarmonicFlexsplineSpec,
        build_harmonic_flexspline_brep,
        export_harmonic_flexspline_step,
    )
    from kenforma.features.occ_vapor_chamber import (
        VaporChamberSpec,
        build_vapor_chamber,
    )

    vc_step = tmp_path / 'vapor_chamber.step'
    vc = build_vapor_chamber(VaporChamberSpec(), step_output=vc_step)
    assert vc.is_valid is True
    assert vc.volume_mm3 > 0.0
    assert 'ISO-10303-21' in vc_step.read_text(encoding='utf-8', errors='ignore')

    comp = build_axial_compressor_blisk_brep(AxialCompressorSpec(n_blades=6))
    assert comp.is_valid is True
    assert comp.volume_mm3 > 0.0
    comp_step = tmp_path / 'axial_compressor.step'
    export_axial_compressor_step(comp, comp_step)
    assert 'ISO-10303-21' in comp_step.read_text(encoding='utf-8', errors='ignore')

    valve = build_cryo_valve_brep(CryoValveSpec())
    assert valve.is_valid is True
    assert valve.volume_mm3 > 0.0
    valve_step = tmp_path / 'cryo_valve.step'
    export_cryo_valve_step(valve, valve_step)
    assert 'ISO-10303-21' in valve_step.read_text(encoding='utf-8', errors='ignore')

    flex = build_harmonic_flexspline_brep(HarmonicFlexsplineSpec(z_flex=40, z_circular=42))
    assert flex.is_valid is True
    assert flex.flex_volume_mm3 > 0.0
    flex_step = tmp_path / 'harmonic_flexspline.step'
    export_harmonic_flexspline_step(flex, flex_step)
    assert 'ISO-10303-21' in flex_step.read_text(encoding='utf-8', errors='ignore')
