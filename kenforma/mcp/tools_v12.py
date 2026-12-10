"""Pure-Python sandboxed MCP v12 engineering & manufacturing tools (Sprint 55 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (68 -> 74 total):
1. ``kenforma_bevel_gear_pair``
2. ``kenforma_hydraulic_manifold``
3. ``kenforma_robot_arm_fk_torque``
4. ``kenforma_sandwich_panel_analysis``
5. ``kenforma_ballscrew_linear_sizing``
6. ``kenforma_trochoidal_hsc_cam``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V12_NAMES = (
    'kenforma_bevel_gear_pair',
    'kenforma_hydraulic_manifold',
    'kenforma_robot_arm_fk_torque',
    'kenforma_sandwich_panel_analysis',
    'kenforma_ballscrew_linear_sizing',
    'kenforma_trochoidal_hsc_cam',
)


def tools_v12_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 55 tools."""
    return [
        {
            'name': 'kenforma_bevel_gear_pair',
            'description': 'Analyze a straight or spiral bevel gear pair (pitch cones, forces, AGMA stresses, mounting).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'outer_module_mm': {'type': 'number'},
                    'z_pinion': {'type': 'integer'},
                    'z_gear': {'type': 'integer'},
                    'face_width_mm': {'type': 'number'},
                    'pressure_angle_deg': {'type': 'number', 'default': 20.0},
                    'spiral_angle_deg': {'type': 'number', 'default': 0.0},
                    'shaft_angle_deg': {'type': 'number', 'default': 90.0},
                    'pinion_torque_nm': {'type': 'number', 'default': 50.0},
                    'pinion_rpm': {'type': 'number', 'default': 1200.0},
                    'hand': {'type': 'string', 'default': 'right'},
                    'driving_direction': {'type': 'string', 'default': 'ccw'},
                },
                'required': ['outer_module_mm', 'z_pinion', 'z_gear', 'face_width_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_hydraulic_manifold',
            'description': 'Analyze a hydraulic manifold block (gallery Darcy dP, 3D breakout wall clearance & Lame rating).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'length_x_mm': {'type': 'number'},
                    'width_y_mm': {'type': 'number'},
                    'height_z_mm': {'type': 'number'},
                    'bores': {'type': 'array', 'items': {'type': 'object'}},
                    'working_pressure_mpa': {'type': 'number', 'default': 21.0},
                    'flow_rate_lpm': {'type': 'number', 'default': 40.0},
                    'fluid_density_kg_m3': {'type': 'number', 'default': 870.0},
                    'fluid_kinematic_visc_cst': {'type': 'number', 'default': 32.0},
                    'material_yield_mpa': {'type': 'number', 'default': 275.0},
                    'min_wall_allowance_mm': {'type': 'number', 'default': 3.0},
                },
                'required': ['length_x_mm', 'width_y_mm', 'height_z_mm', 'bores'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_robot_arm_fk_torque',
            'description': 'Compute 6-DOF DH robot arm forward kinematics, manipulability, static joint torques & optional DLS IK.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'joint_angles_deg': {'type': 'array', 'items': {'type': 'number'}},
                    'payload_wrench_n_nm': {'type': 'array', 'items': {'type': 'number'}},
                    'target_pos_mm': {'type': 'array', 'items': {'type': 'number'}},
                    'gravity_m_s2': {'type': 'number', 'default': 9.80665},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_sandwich_panel_analysis',
            'description': 'Analyze composite sandwich panel bending/shear deflection, face wrinkling, crimping & dimpling.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'span_length_mm': {'type': 'number'},
                    'panel_width_mm': {'type': 'number'},
                    'face_thickness_mm': {'type': 'number'},
                    'core_thickness_mm': {'type': 'number'},
                    'total_load_n': {'type': 'number'},
                    'core': {'type': 'string', 'default': 'nomex_honeycomb'},
                    'face_modulus_gpa': {'type': 'number', 'default': 65.0},
                    'face_poisson': {'type': 'number', 'default': 0.3},
                    'face_strength_mpa': {'type': 'number', 'default': 450.0},
                    'face_density_kg_m3': {'type': 'number', 'default': 1550.0},
                    'load_case': {'type': 'string', 'default': '3pt_bending'},
                },
                'required': [
                    'span_length_mm', 'panel_width_mm', 'face_thickness_mm',
                    'core_thickness_mm', 'total_load_n',
                ],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_ballscrew_linear_sizing',
            'description': 'Size an ISO 3408 ball-screw/lead-screw (buckling, critical speed, L10, torque) or linear guide.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['ball_screw', 'linear_guide']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_trochoidal_hsc_cam',
            'description': 'Optimize HSC radial chip thinning & tool deflection or generate trochoidal slot G-code.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['chip_thinning', 'slot_toolpath']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_bevel_gear_pair(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.occ_bevel_gear import BevelGearPairSpec, analyze_bevel_gear_pair
    from kenforma.units import mm

    spec = BevelGearPairSpec(
        outer_module=float(args['outer_module_mm']) * mm,
        z_pinion=int(args['z_pinion']),
        z_gear=int(args['z_gear']),
        face_width=float(args['face_width_mm']) * mm,
        pressure_angle_deg=float(args.get('pressure_angle_deg', 20.0)),
        spiral_angle_deg=float(args.get('spiral_angle_deg', 0.0)),
        shaft_angle_deg=float(args.get('shaft_angle_deg', 90.0)),
        pinion_torque_nm=float(args.get('pinion_torque_nm', 50.0)),
        pinion_rpm=float(args.get('pinion_rpm', 1200.0)),
        hand=str(args.get('hand', 'right')),
        driving_direction=str(args.get('driving_direction', 'ccw')),
    )
    return analyze_bevel_gear_pair(spec).to_dict()


def _tool_hydraulic_manifold(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.occ_hydraulic_manifold import (
        ManifoldBlockSpec,
        ManifoldBoreSpec,
        analyze_hydraulic_manifold,
    )
    from kenforma.units import mm

    bores = tuple(
        ManifoldBoreSpec(
            name=str(b['name']),
            start_mm=tuple(float(v) for v in b['start_mm']),
            end_mm=tuple(float(v) for v in b['end_mm']),
            diameter=float(b['diameter_mm']) * mm,
            gallery_group=str(b.get('gallery_group', 'P')),
        )
        for b in args['bores']
    )
    spec = ManifoldBlockSpec(
        length_x=float(args['length_x_mm']) * mm,
        width_y=float(args['width_y_mm']) * mm,
        height_z=float(args['height_z_mm']) * mm,
        bores=bores,
        working_pressure_mpa=float(args.get('working_pressure_mpa', 21.0)),
        flow_rate_lpm=float(args.get('flow_rate_lpm', 40.0)),
        fluid_density_kg_m3=float(args.get('fluid_density_kg_m3', 870.0)),
        fluid_kinematic_visc_cst=float(args.get('fluid_kinematic_visc_cst', 32.0)),
        material_yield_mpa=float(args.get('material_yield_mpa', 275.0)),
        min_wall_allowance=float(args.get('min_wall_allowance_mm', 3.0)) * mm,
    )
    return analyze_hydraulic_manifold(spec).to_dict()


def _tool_robot_arm_fk_torque(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.occ_robot_arm import (
        compute_static_joint_torques,
        default_6dof_industrial_arm,
        forward_kinematics,
        solve_inverse_kinematics_dls,
    )

    links = default_6dof_industrial_arm()
    angles = tuple(float(v) for v in args.get('joint_angles_deg', (0.0, 35.0, -45.0, 0.0, 30.0, 0.0)))
    wrench = tuple(float(v) for v in args.get('payload_wrench_n_nm', (0.0, 0.0, -50.0, 0.0, 0.0, 0.0)))
    grav = float(args.get('gravity_m_s2', 9.80665))

    fk = forward_kinematics(links, angles)
    torques = compute_static_joint_torques(links, angles, payload_wrench_n_nm=wrench, gravity_m_s2=grav)
    ik_dict: dict[str, Any] | None = None
    if args.get('target_pos_mm') is not None:
        target = tuple(float(v) for v in args['target_pos_mm'])
        ik_dict = solve_inverse_kinematics_dls(links, target, initial_angles_deg=angles).to_dict()
    return {'fk': fk.to_dict(), 'torques': torques.to_dict(), 'ik': ik_dict}


def _tool_sandwich_panel_analysis(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.sandwich_panel import SandwichPanelSpec, analyze_sandwich_panel
    from kenforma.units import mm

    spec = SandwichPanelSpec(
        span_length=float(args['span_length_mm']) * mm,
        panel_width=float(args['panel_width_mm']) * mm,
        face_thickness=float(args['face_thickness_mm']) * mm,
        core_thickness=float(args['core_thickness_mm']) * mm,
        total_load_n=float(args['total_load_n']),
        core=str(args.get('core', 'nomex_honeycomb')),
        face_modulus_gpa=float(args.get('face_modulus_gpa', 65.0)),
        face_poisson=float(args.get('face_poisson', 0.3)),
        face_strength_mpa=float(args.get('face_strength_mpa', 450.0)),
        face_density_kg_m3=float(args.get('face_density_kg_m3', 1550.0)),
        load_case=str(args.get('load_case', '3pt_bending')),
    )
    return analyze_sandwich_panel(spec).to_dict()


def _tool_ballscrew_linear_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.ballscrew_linear import (
        BallScrewSpec,
        LinearGuideSpec,
        analyze_ball_screw,
        analyze_linear_guide,
    )
    from kenforma.units import mm

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'ball_screw':
        spec = BallScrewSpec(
            nominal_diameter=float(s['nominal_diameter_mm']) * mm,
            root_diameter=float(s['root_diameter_mm']) * mm,
            lead=float(s['lead_mm']) * mm,
            unsupported_length=float(s['unsupported_length_mm']) * mm,
            dynamic_load_rating_ca_n=float(s['dynamic_load_rating_ca_n']),
            end_support=str(s.get('end_support', 'fixed_supported')),
            efficiency=float(s.get('efficiency', 0.9)),
            preload_torque_nm=float(s.get('preload_torque_nm', 0.0)),
            elastic_modulus_gpa=float(s.get('elastic_modulus_gpa', 207.0)),
            density_kg_m3=float(s.get('density_kg_m3', 7850.0)),
        )
        return analyze_ball_screw(
            spec,
            axial_load_n=float(s['axial_load_n']),
            operating_rpm=float(s['operating_rpm']),
            is_acme_lead_screw=bool(s.get('is_acme_lead_screw', False)),
            acme_friction_coeff=float(s.get('acme_friction_coeff', 0.15)),
        ).to_dict()
    if mode == 'linear_guide':
        spec = LinearGuideSpec(
            dynamic_load_rating_c_n=float(s['dynamic_load_rating_c_n']),
            static_load_rating_c0_n=float(s['static_load_rating_c0_n']),
            rolling_element=str(s.get('rolling_element', 'ball')),
            reference_life_km=float(s.get('reference_life_km', 50.0)),
            load_factor_fw=float(s.get('load_factor_fw', 1.2)),
            min_static_sf=float(s.get('min_static_sf', 2.0)),
        )
        m_arm = float(s['moment_arm_mm']) * mm if s.get('moment_arm_mm') is not None else None
        return analyze_linear_guide(
            spec,
            radial_load_n=float(s['radial_load_n']),
            lateral_load_n=float(s.get('lateral_load_n', 0.0)),
            moment_load_nm=float(s.get('moment_load_nm', 0.0)),
            moment_arm=m_arm,
            travel_speed_m_s=float(s.get('travel_speed_m_s', 0.5)),
        ).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'ball_screw' or 'linear_guide'.")


def _tool_trochoidal_hsc_cam(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam.trochoidal_hsc import (
        generate_trochoidal_slot_toolpath,
        optimize_radial_chip_thinning,
    )
    from kenforma.units import mm

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'chip_thinning':
        return optimize_radial_chip_thinning(
            tool_diameter=float(s['tool_diameter_mm']) * mm,
            radial_doc=float(s['radial_doc_mm']) * mm,
            axial_doc=float(s['axial_doc_mm']) * mm,
            tool_stickout=float(s['tool_stickout_mm']) * mm,
            flutes=int(s['flutes']),
            nominal_chipload_mm=float(s['nominal_chipload_mm']) if s.get('nominal_chipload_mm') is not None else None,
            surface_speed_m_min=float(s['surface_speed_m_min']) if s.get('surface_speed_m_min') is not None else None,
            material=str(s.get('material', 'steel_4140')),
            tool_e_gpa=float(s.get('tool_e_gpa', 600.0)),
            spindle_efficiency=float(s.get('spindle_efficiency', 0.85)),
            max_deflection_mm=float(s.get('max_deflection_mm', 0.025)),
        ).to_dict()
    if mode == 'slot_toolpath':
        return generate_trochoidal_slot_toolpath(
            slot_length=float(s['slot_length_mm']) * mm,
            slot_width=float(s['slot_width_mm']) * mm,
            slot_depth=float(s['slot_depth_mm']) * mm,
            tool_diameter=float(s['tool_diameter_mm']) * mm,
            stepover=float(s['stepover_mm']) * mm,
            axial_doc=float(s['axial_doc_mm']) * mm,
            feed_mm_min=float(s.get('feed_mm_min', 1800.0)),
            spindle_rpm=float(s.get('spindle_rpm', 12000.0)),
            climb=bool(s.get('climb', True)),
            link_lift_mm=float(s.get('link_lift_mm', 0.5)),
            safe_z_mm=float(s.get('safe_z_mm', 10.0)),
        ).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'chip_thinning' or 'slot_toolpath'.")


def tools_v12_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 55 MCP v12 tools."""
    return {
        'kenforma_bevel_gear_pair': _tool_bevel_gear_pair,
        'kenforma_hydraulic_manifold': _tool_hydraulic_manifold,
        'kenforma_robot_arm_fk_torque': _tool_robot_arm_fk_torque,
        'kenforma_sandwich_panel_analysis': _tool_sandwich_panel_analysis,
        'kenforma_ballscrew_linear_sizing': _tool_ballscrew_linear_sizing,
        'kenforma_trochoidal_hsc_cam': _tool_trochoidal_hsc_cam,
    }
