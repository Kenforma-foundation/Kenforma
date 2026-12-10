"""Pure-Python sandboxed MCP v16 engineering & manufacturing tools (Sprint 70 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (92 -> 98 total):
1. ``kenforma_gearbox_housing_sizing``
2. ``kenforma_shrink_fit_spin``
3. ``kenforma_parallel_gripper_sizing``
4. ``kenforma_wire_edm_4axis``
5. ``kenforma_dfa_boothroyd_eval``
6. ``kenforma_evtol_pod_sizing``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V16_NAMES = (
    'kenforma_gearbox_housing_sizing',
    'kenforma_shrink_fit_spin',
    'kenforma_parallel_gripper_sizing',
    'kenforma_wire_edm_4axis',
    'kenforma_dfa_boothroyd_eval',
    'kenforma_evtol_pod_sizing',
)


def tools_v16_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 70 tools."""
    return [
        {
            'name': 'kenforma_gearbox_housing_sizing',
            'description': 'Size a planetary gearbox housing & bolt-circle flange (bolt shear, torsion, sump & thermal).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'body_od_mm': {'type': 'number', 'default': 140.0},
                    'body_id_mm': {'type': 'number', 'default': 116.0},
                    'body_length_mm': {'type': 'number', 'default': 120.0},
                    'flange_od_mm': {'type': 'number', 'default': 190.0},
                    'flange_thickness_mm': {'type': 'number', 'default': 16.0},
                    'bolt_circle_diameter_mm': {'type': 'number', 'default': 165.0},
                    'bolt_hole_diameter_mm': {'type': 'number', 'default': 11.0},
                    'num_bolts': {'type': 'integer', 'default': 8},
                    'bearing_bore_id_mm': {'type': 'number', 'default': 72.0},
                    'reaction_torque_nm': {'type': 'number', 'default': 450.0},
                    'input_power_kw': {'type': 'number', 'default': 12.0},
                    'gearbox_efficiency': {'type': 'number', 'default': 0.94},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_shrink_fit_spin',
            'description': 'Analyze shrink-fit hub/shaft Lame stresses, centrifugal spin loosening, slip torque & assembly dT.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'interface_diameter_mm': {'type': 'number'},
                    'hub_outer_diameter_mm': {'type': 'number'},
                    'hub_length_mm': {'type': 'number'},
                    'diametral_interference_mm': {'type': 'number'},
                    'shaft_bore_diameter_mm': {'type': 'number'},
                    'shaft_material': {'type': 'string', 'default': 'steel_4140'},
                    'hub_material': {'type': 'string', 'default': 'steel_4140'},
                    'friction_coeff': {'type': 'number', 'default': 0.15},
                    'operating_rpm': {'type': 'number', 'default': 0.0},
                    'applied_torque_nm': {'type': 'number', 'default': 0.0},
                },
                'required': [
                    'interface_diameter_mm', 'hub_outer_diameter_mm',
                    'hub_length_mm', 'diametral_interference_mm',
                ],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_parallel_gripper_sizing',
            'description': 'Size a parallel-jaw robotic gripper (pinch force, grasp SF, finger bending/deflection & stroke).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'actuator_mode': {'type': 'string', 'enum': ['pneumatic', 'servo'], 'default': 'pneumatic'},
                    'pneumatic_bore_mm': {'type': 'number', 'default': 32.0},
                    'supply_pressure_kpa': {'type': 'number', 'default': 600.0},
                    'servo_force_n': {'type': 'number', 'default': 180.0},
                    'payload_mass_kg': {'type': 'number', 'default': 2.0},
                    'vertical_accel_m_s2': {'type': 'number', 'default': 5.0},
                    'lateral_accel_m_s2': {'type': 'number', 'default': 4.0},
                    'friction_coeff': {'type': 'number', 'default': 0.25},
                    'finger_length_mm': {'type': 'number', 'default': 65.0},
                    'finger_thickness_mm': {'type': 'number', 'default': 12.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_wire_edm_4axis',
            'description': 'Analyze 4-axis Wire-EDM UV taper kinematics, multi-skim Ra finish, cycle time & wire cost.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'material': {'type': 'string', 'default': 'd2_tool_steel'},
                    'workpiece_height_mm': {'type': 'number'},
                    'contour_length_mm': {'type': 'number'},
                    'wire_diameter_mm': {'type': 'number', 'default': 0.25},
                    'n_skim_passes': {'type': 'integer', 'default': 2},
                    'taper_angle_deg': {'type': 'number', 'default': 0.0},
                    'target_ra_um': {'type': 'number', 'default': 0.8},
                },
                'required': ['workpiece_height_mm', 'contour_length_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_dfa_boothroyd_eval',
            'description': 'Score Boothroyd-Dewhurst Design-for-Assembly efficiency (E_ma), N_min, labor cost & consolidation.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'assembly_name': {'type': 'string'},
                    'parts': {'type': 'array', 'items': {'type': 'object'}},
                    'labor_rate_usd_hr': {'type': 'number', 'default': 45.0},
                },
                'required': ['assembly_name', 'parts'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_evtol_pod_sizing',
            'description': 'Size an eVTOL propulsion pod (momentum hover power, thermal margin, boom bending, endurance & BOM).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'rotor_diameter_mm': {'type': 'number', 'default': 760.0},
                    'boom_length_mm': {'type': 'number', 'default': 420.0},
                    'boom_od_mm': {'type': 'number', 'default': 34.0},
                    'boom_wall_mm': {'type': 'number', 'default': 2.5},
                    'num_rotors': {'type': 'integer', 'default': 4},
                    'vehicle_mtow_kg': {'type': 'number', 'default': 16.0},
                    'battery_energy_wh': {'type': 'number', 'default': 1100.0},
                },
                'additionalProperties': False,
            },
        },
    ]


def _tool_gearbox_housing_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.occ_gearbox_housing import GearboxHousingSpec, analyze_gearbox_housing
    from kenforma.units import mm

    spec = GearboxHousingSpec(
        body_od=float(args.get('body_od_mm', 140.0)) * mm,
        body_id=float(args.get('body_id_mm', 116.0)) * mm,
        body_length=float(args.get('body_length_mm', 120.0)) * mm,
        flange_od=float(args.get('flange_od_mm', 190.0)) * mm,
        flange_thickness=float(args.get('flange_thickness_mm', 16.0)) * mm,
        bolt_circle_diameter=float(args.get('bolt_circle_diameter_mm', 165.0)) * mm,
        bolt_hole_diameter=float(args.get('bolt_hole_diameter_mm', 11.0)) * mm,
        num_bolts=int(args.get('num_bolts', 8)),
        bearing_bore_id=float(args.get('bearing_bore_id_mm', 72.0)) * mm,
        reaction_torque_nm=float(args.get('reaction_torque_nm', 450.0)),
        input_power_kw=float(args.get('input_power_kw', 12.0)),
        gearbox_efficiency=float(args.get('gearbox_efficiency', 0.94)),
    )
    return analyze_gearbox_housing(spec).to_dict()


def _tool_shrink_fit_spin(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.shrink_fit_assembly import ShrinkFitSpec, analyze_shrink_fit_assembly
    from kenforma.units import mm

    bore = float(args['shaft_bore_diameter_mm']) * mm if args.get('shaft_bore_diameter_mm') is not None else None
    spec = ShrinkFitSpec(
        interface_diameter=float(args['interface_diameter_mm']) * mm,
        hub_outer_diameter=float(args['hub_outer_diameter_mm']) * mm,
        hub_length=float(args['hub_length_mm']) * mm,
        diametral_interference=float(args['diametral_interference_mm']) * mm,
        shaft_bore_diameter=bore,
        shaft_material=str(args.get('shaft_material', 'steel_4140')),
        hub_material=str(args.get('hub_material', 'steel_4140')),
        friction_coeff=float(args.get('friction_coeff', 0.15)),
        operating_rpm=float(args.get('operating_rpm', 0.0)),
        applied_torque_nm=float(args.get('applied_torque_nm', 0.0)),
    )
    return analyze_shrink_fit_assembly(spec).to_dict()


def _tool_parallel_gripper_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.occ_parallel_gripper import ParallelGripperSpec, analyze_parallel_gripper
    from kenforma.units import mm

    spec = ParallelGripperSpec(
        actuator_mode=str(args.get('actuator_mode', 'pneumatic')),
        pneumatic_bore=float(args.get('pneumatic_bore_mm', 32.0)) * mm,
        supply_pressure_kpa=float(args.get('supply_pressure_kpa', 600.0)),
        servo_force_n=float(args.get('servo_force_n', 180.0)),
        payload_mass_kg=float(args.get('payload_mass_kg', 2.0)),
        vertical_accel_m_s2=float(args.get('vertical_accel_m_s2', 5.0)),
        lateral_accel_m_s2=float(args.get('lateral_accel_m_s2', 4.0)),
        friction_coeff=float(args.get('friction_coeff', 0.25)),
        finger_length=float(args.get('finger_length_mm', 65.0)) * mm,
        finger_thickness=float(args.get('finger_thickness_mm', 12.0)) * mm,
    )
    return analyze_parallel_gripper(spec).to_dict()


def _tool_wire_edm_4axis(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam.wire_edm_4axis import WireEDM4AxisSpec, analyze_wire_edm_4axis

    spec = WireEDM4AxisSpec(
        material=str(args.get('material', 'd2_tool_steel')),
        workpiece_height_mm=float(args['workpiece_height_mm']),
        contour_length_mm=float(args['contour_length_mm']),
        wire_diameter_mm=float(args.get('wire_diameter_mm', 0.25)),
        n_skim_passes=int(args.get('n_skim_passes', 2)),
        taper_angle_deg=float(args.get('taper_angle_deg', 0.0)),
        target_ra_um=float(args.get('target_ra_um', 0.8)),
    )
    return analyze_wire_edm_4axis(spec).to_dict()


def _tool_dfa_boothroyd_eval(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.dfa_boothroyd import DFAPartSpec, analyze_dfa_assembly

    parts = [
        DFAPartSpec(
            part_id=str(p['part_id']),
            name=str(p['name']),
            qty=int(p.get('qty', 1)),
            alpha_deg=float(p.get('alpha_deg', 180.0)),
            beta_deg=float(p.get('beta_deg', 180.0)),
            max_dim_mm=float(p.get('max_dim_mm', 50.0)),
            thickness_mm=float(p.get('thickness_mm', 5.0)),
            mass_g=float(p.get('mass_g', 50.0)),
            tangles_or_nests=bool(p.get('tangles_or_nests', False)),
            fragile_or_slippery=bool(p.get('fragile_or_slippery', False)),
            two_hands_required=bool(p.get('two_hands_required', False)),
            self_locating=bool(p.get('self_locating', True)),
            restricted_access=bool(p.get('restricted_access', False)),
            fastening_method=str(p.get('fastening_method', 'screw')),
            is_base_part=bool(p.get('is_base_part', False)),
            has_relative_motion=bool(p.get('has_relative_motion', False)),
            requires_distinct_material=bool(p.get('requires_distinct_material', False)),
            required_for_assembly_or_service=bool(p.get('required_for_assembly_or_service', False)),
        )
        for p in args['parts']
    ]
    return analyze_dfa_assembly(
        assembly_name=str(args['assembly_name']),
        parts=parts,
        labor_rate_usd_hr=float(args.get('labor_rate_usd_hr', 45.0)),
    ).to_dict()


def _tool_evtol_pod_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.hero_evtol_pod import EvtolPodSpec, analyze_evtol_pod
    from kenforma.units import mm

    spec = EvtolPodSpec(
        rotor_diameter=float(args.get('rotor_diameter_mm', 760.0)) * mm,
        boom_length=float(args.get('boom_length_mm', 420.0)) * mm,
        boom_od=float(args.get('boom_od_mm', 34.0)) * mm,
        boom_wall=float(args.get('boom_wall_mm', 2.5)) * mm,
        num_rotors=int(args.get('num_rotors', 4)),
        vehicle_mtow_kg=float(args.get('vehicle_mtow_kg', 16.0)),
        battery_energy_wh=float(args.get('battery_energy_wh', 1100.0)),
    )
    return analyze_evtol_pod(spec).to_dict()


def tools_v16_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 70 MCP v16 tools."""
    return {
        'kenforma_gearbox_housing_sizing': _tool_gearbox_housing_sizing,
        'kenforma_shrink_fit_spin': _tool_shrink_fit_spin,
        'kenforma_parallel_gripper_sizing': _tool_parallel_gripper_sizing,
        'kenforma_wire_edm_4axis': _tool_wire_edm_4axis,
        'kenforma_dfa_boothroyd_eval': _tool_dfa_boothroyd_eval,
        'kenforma_evtol_pod_sizing': _tool_evtol_pod_sizing,
    }
