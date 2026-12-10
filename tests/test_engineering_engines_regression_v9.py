"""Cross-Discipline Regression Gate v9 (Sprints 66-69, 15 modules).

Pure-Python + NumPy golden invariants & fresh-subprocess zero-OCC/PyQt6/OpenGL
import hygiene across all 15 Sprint 66-69 engineering engines.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from kenforma.units import meter, mm

SPRINT_66_69_MODULES = (
    'kenforma.toolbox.occ_gearbox_housing',
    'kenforma.fem.shrink_fit_assembly',
    'kenforma.toolbox.hydraulic_cylinder',
    'kenforma.sheet_metal.springback_fld',
    'kenforma.assembly.occ_parallel_gripper',
    'kenforma.physics.two_phase_vapor_chamber',
    'kenforma.cam.wire_edm_4axis',
    'kenforma.fem.composite_bolted_joint',
    'kenforma.plm.dfa_boothroyd',
    'kenforma.tolerance.gear_backlash_budget',
    'kenforma.additive.multilaser_lpbf',
    'kenforma.routing.cleanroom_hvac_fan',
    'kenforma.assembly.hero_evtol_pod',
    'kenforma.physics.battery_pack_sizing',
    'kenforma.export.release_package',
)


def test_sprint_66_69_zero_occ_qt_gl_import_hygiene() -> None:
    """All 15 Sprint 66-69 modules import cleanly without OCC, PyQt6, or OpenGL."""
    imports = '; '.join(f'import {m}' for m in SPRINT_66_69_MODULES)
    code = (
        f'import sys; {imports}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden heavy imports loaded: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_sprint_66_golden_invariants() -> None:
    """Sprint 66: gearbox housing, shrink-fit Lame/spin, NFPA cylinder & stamping FLD/springback."""
    from kenforma.fem.shrink_fit_assembly import ShrinkFitSpec, analyze_shrink_fit_assembly
    from kenforma.sheet_metal.springback_fld import (
        analyze_forming_limit_diagram,
        analyze_springback_compensation,
    )
    from kenforma.toolbox.hydraulic_cylinder import (
        analyze_hydraulic_cylinder,
        get_hydraulic_cylinder_preset,
    )
    from kenforma.toolbox.occ_gearbox_housing import GearboxHousingSpec, analyze_gearbox_housing

    gbx = analyze_gearbox_housing(GearboxHousingSpec(input_power_kw=6.0, gearbox_efficiency=0.95))
    assert gbx.bolt_shear_sf > 2.0
    assert gbx.body_torsional_sf > 2.0
    assert gbx.oil_sump_volume_liters > 0.5

    sf = analyze_shrink_fit_assembly(
        ShrinkFitSpec(
            interface_diameter=50.0 * mm,
            hub_outer_diameter=95.0 * mm,
            hub_length=60.0 * mm,
            diametral_interference=0.06 * mm,
            operating_rpm=3000.0,
            applied_torque_nm=400.0,
        )
    )
    assert sf.static_interface_pressure_mpa > sf.operating_interface_pressure_mpa > 0.0
    assert sf.slip_torque_capacity_nm > 400.0

    cyl = analyze_hydraulic_cylinder(get_hydraulic_cylinder_preset('nfpa_2h_100mm_heavy'))
    assert cyl.net_extend_force_kn > cyl.net_retract_force_kn > 0.0
    assert cyl.rod_buckling_sf > 1.0

    fld = analyze_forming_limit_diagram(1.2 * mm, [(0.15, 0.0), (0.20, -0.08)], material='dqsk_steel')
    assert fld.is_formable is True
    sb = analyze_springback_compensation(1.2 * mm, 6.0 * mm, target_bend_angle_deg=90.0, material='dqsk_steel')
    assert sb.required_die_overbend_angle_deg > 90.0


def test_sprint_67_golden_invariants() -> None:
    """Sprint 67: parallel gripper, vapor chamber, 4-axis wire-EDM & composite bolted joint."""
    from kenforma.assembly.occ_parallel_gripper import ParallelGripperSpec, analyze_parallel_gripper
    from kenforma.cam.wire_edm_4axis import WireEDM4AxisSpec, analyze_wire_edm_4axis
    from kenforma.fem.composite_bolted_joint import (
        CompositeBoltedJointSpec,
        analyze_composite_bolted_joint,
    )
    from kenforma.physics.two_phase_vapor_chamber import (
        VaporChamberSpec,
        analyze_vapor_chamber_spreader,
    )

    grip = analyze_parallel_gripper(ParallelGripperSpec())
    assert grip.passes_design is True
    assert grip.grasp_safety_factor >= 2.0

    vc = analyze_vapor_chamber_spreader(
        VaporChamberSpec(
            spreader_length=120.0 * mm,
            spreader_width=100.0 * mm,
            spreader_thickness=4.0 * mm,
            source_length=25.0 * mm,
            source_width=25.0 * mm,
            heat_load_w=150.0,
        )
    )
    assert vc.vapor_chamber_total_r_k_w < vc.copper_total_r_k_w

    wedm = analyze_wire_edm_4axis(
        WireEDM4AxisSpec(
            material='d2_tool_steel',
            workpiece_height_mm=40.0,
            contour_length_mm=180.0,
            n_skim_passes=2,
            taper_angle_deg=8.0,
        )
    )
    assert wedm.taper.within_uv_travel is True
    assert wedm.taper.within_taper_limit is True
    assert wedm.achieved_ra_um < wedm.passes[0].surface_finish_ra_um

    cbj = analyze_composite_bolted_joint(
        CompositeBoltedJointSpec(
            fastener_diameter=6.35 * mm,
            strip_width=38.0 * mm,
            row_pitch=26.0 * mm,
            edge_distance=19.0 * mm,
            plate1_thickness=4.0 * mm,
            plate2_thickness=4.0 * mm,
            applied_load_n=12000.0,
        )
    )
    assert cbj.margin_of_safety > 0.0
    assert len(cbj.rows) == 3


def test_sprint_68_golden_invariants() -> None:
    """Sprint 68: Boothroyd-Dewhurst DFA, gear backlash budget, multi-laser LPBF & cleanroom HVAC."""
    from kenforma.additive.multilaser_lpbf import MultiLaserLPBFSpec, analyze_multilaser_lpbf
    from kenforma.plm.dfa_boothroyd import DFAPartSpec, analyze_dfa_assembly
    from kenforma.routing.cleanroom_hvac_fan import (
        analyze_fan_affinity_and_acoustics,
        size_cleanroom_hepa_system,
    )
    from kenforma.tolerance.gear_backlash_budget import (
        GearStageBacklashSpec,
        analyze_gear_train_backlash_budget,
    )

    dfa = analyze_dfa_assembly(
        'Actuator',
        [
            DFAPartSpec(part_id='A', name='Base', fastening_method='none', is_base_part=True),
            DFAPartSpec(part_id='B', name='Cover', fastening_method='snap_fit', required_for_assembly_or_service=True),
            DFAPartSpec(part_id='C', name='Screw', qty=4, fastening_method='screw'),
        ],
    )
    assert dfa.theoretical_min_part_count == 2
    assert dfa.eliminable_part_count == 4

    bl = analyze_gear_train_backlash_budget(
        [
            GearStageBacklashSpec(
                name='Stage1',
                module=2.0 * mm,
                z_pinion=20,
                z_gear=60,
                center_distance_tol=0.03 * mm,
                pinion_tooth_thinning=0.02 * mm,
                gear_tooth_thinning=0.02 * mm,
                pinion_runout=0.015 * mm,
                gear_runout=0.02 * mm,
                bearing_radial_clearance=0.01 * mm,
            )
        ]
    )
    assert bl.total_wc_output_arcmin >= bl.total_rss_output_arcmin > 0.0

    lpbf1 = analyze_multilaser_lpbf(MultiLaserLPBFSpec(alloy='ti_6al_4v', part_volume_cm3=80.0, part_height_mm=60.0, n_lasers=1))
    lpbf4 = analyze_multilaser_lpbf(MultiLaserLPBFSpec(alloy='ti_6al_4v', part_volume_cm3=80.0, part_height_mm=60.0, n_lasers=4))
    assert lpbf4.total_build_time_hr < lpbf1.total_build_time_hr

    hvac = size_cleanroom_hepa_system(10.0 * meter, 8.0 * meter, 3.0 * meter, iso_class=7)
    assert hvac.airflow_m3_s > 0.0
    fan = analyze_fan_affinity_and_acoustics(hvac.airflow_m3_s, hvac.total_system_dp_pa, 1200.0, 900.0)
    assert fan.electrical_power_2_w < fan.electrical_power_1_w


def test_sprint_69_golden_invariants(tmp_path: Path) -> None:
    """Sprint 69: Hero eVTOL pod, EV battery pack sizing & SHA-256 release package verifier."""
    from kenforma.assembly.hero_evtol_pod import EvtolPodSpec, analyze_evtol_pod
    from kenforma.export.release_package import (
        ReleasePackageSpec,
        build_release_package,
        verify_release_package,
    )
    from kenforma.physics.battery_pack_sizing import BatteryPackSpec, analyze_battery_pack

    pod = analyze_evtol_pod(EvtolPodSpec())
    assert pod.passes_design is True
    assert len(pod.bom) == 7

    pack = analyze_battery_pack(BatteryPackSpec(cell_preset='cell_21700_nmc', n_series=96, n_parallel=10))
    assert pack.nominal_voltage_v > 300.0
    assert pack.pack_energy_kwh > 10.0

    staging = tmp_path / 'staging'
    staging.mkdir()
    (staging / 'part.kenforma').write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')
    (staging / 'part.step').write_text('ISO-10303-21;\nEND-ISO-10303-21;\n', encoding='utf-8')
    (staging / 'part.pdf').write_bytes(b'%PDF-1.4\n%%EOF\n')
    (staging / 'bom.csv').write_text('part,qty\nKF-1,1\n', encoding='utf-8')
    zip_path = tmp_path / 'rel.zip'

    manifest = build_release_package(
        staging,
        ReleasePackageSpec(package_id='REL-69', part_number='KF-EV-100', revision='A', title='eVTOL Pod'),
        output_zip=zip_path,
    )
    ver = verify_release_package(zip_path)
    assert ver.is_valid is True
    assert len(json.loads(json.dumps(manifest.to_dict()))['artifacts']) == 4
