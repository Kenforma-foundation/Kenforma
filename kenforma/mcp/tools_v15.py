"""Pure-Python sandboxed MCP v15 engineering & manufacturing tools (Sprint 65 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (86 -> 92 total):
1. ``kenforma_worm_gear_pair``
2. ``kenforma_ibeam_gusset_joint``
3. ``kenforma_propeller_blade_bem``
4. ``kenforma_shell_buckling_sp8007``
5. ``kenforma_bearing_preload_iso281``
6. ``kenforma_thread_milling_tap``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V15_NAMES = (
    'kenforma_worm_gear_pair',
    'kenforma_ibeam_gusset_joint',
    'kenforma_propeller_blade_bem',
    'kenforma_shell_buckling_sp8007',
    'kenforma_bearing_preload_iso281',
    'kenforma_thread_milling_tap',
)


def tools_v15_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 65 tools."""
    return [
        {
            'name': 'kenforma_worm_gear_pair',
            'description': 'Analyze an AGMA right-angle worm gear pair (lead angle, efficiency, self-locking, wear & thermal).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'axial_module_mm': {'type': 'number'},
                    'worm_starts': {'type': 'integer'},
                    'gear_teeth': {'type': 'integer'},
                    'worm_pitch_diameter_mm': {'type': 'number'},
                    'gear_face_width_mm': {'type': 'number'},
                    'worm_rpm': {'type': 'number', 'default': 1500.0},
                    'input_power_kw': {'type': 'number', 'default': 2.0},
                    'fan_cooled': {'type': 'boolean', 'default': False},
                },
                'required': [
                    'axial_module_mm', 'worm_starts', 'gear_teeth',
                    'worm_pitch_diameter_mm', 'gear_face_width_mm',
                ],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_ibeam_gusset_joint',
            'description': 'Analyze an AISC wide-flange I-beam & bolted gusset-plate joint (Whitmore width, bolt & block shear).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'beam': {'type': 'object'},
                    'gusset': {'type': 'object'},
                    'axial_load_kn': {'type': 'number'},
                    'shear_load_kn': {'type': 'number', 'default': 0.0},
                    'moment_knm': {'type': 'number', 'default': 0.0},
                },
                'required': ['beam', 'gusset', 'axial_load_kn'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_propeller_blade_bem',
            'description': 'Run Blade Element Momentum (BEM) strip analysis on a tapered twisted NACA propeller/turbine blade.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'hub_radius_mm': {'type': 'number', 'default': 40.0},
                    'tip_radius_mm': {'type': 'number', 'default': 250.0},
                    'root_chord_mm': {'type': 'number', 'default': 42.0},
                    'tip_chord_mm': {'type': 'number', 'default': 20.0},
                    'root_pitch_deg': {'type': 'number', 'default': 34.0},
                    'tip_pitch_deg': {'type': 'number', 'default': 14.0},
                    'num_blades': {'type': 'integer', 'default': 3},
                    'naca_code': {'type': 'string', 'default': '4412'},
                    'rpm': {'type': 'number', 'default': 4200.0},
                    'freestream_velocity_m_s': {'type': 'number', 'default': 18.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_shell_buckling_sp8007',
            'description': 'Analyze NASA SP-8007 cylindrical shell buckling or stiffened aerospace skin panel crippling.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['cylinder', 'stiffened_panel']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_bearing_preload_iso281',
            'description': 'Analyze duplex angular-contact bearing preload, ISO 281 modified L10mh life & thermal clearance.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'preset': {'type': 'string', 'default': 'spindle_7014_db_highspeed'},
                    'speed_rpm': {'type': 'number'},
                    'radial_load_kn': {'type': 'number'},
                    'axial_load_kn': {'type': 'number'},
                    'operating_viscosity_cst': {'type': 'number', 'default': 18.0},
                    'contamination_factor_ec': {'type': 'number', 'default': 0.6},
                    'inner_ring_temp_c': {'type': 'number', 'default': 65.0},
                    'outer_ring_temp_c': {'type': 'number', 'default': 55.0},
                },
                'required': ['speed_rpm', 'radial_load_kn', 'axial_load_kn'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_thread_milling_tap',
            'description': 'Plan CNC helical thread milling (G02/G03) or G84 rigid tapping (sync feed, tap drill & torque SF).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['thread_mill', 'rigid_tap']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_worm_gear_pair(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.occ_worm_gear import WormGearSpec, analyze_worm_gear_pair
    from kenforma.units import mm

    spec = WormGearSpec(
        axial_module=float(args['axial_module_mm']) * mm,
        worm_starts=int(args['worm_starts']),
        gear_teeth=int(args['gear_teeth']),
        worm_pitch_diameter=float(args['worm_pitch_diameter_mm']) * mm,
        gear_face_width=float(args['gear_face_width_mm']) * mm,
        worm_rpm=float(args.get('worm_rpm', 1500.0)),
        input_power_kw=float(args.get('input_power_kw', 2.0)),
        fan_cooled=bool(args.get('fan_cooled', False)),
    )
    return analyze_worm_gear_pair(spec).to_dict()


def _tool_ibeam_gusset_joint(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.occ_truss_gusset import (
        GussetJointSpec,
        IBeamSectionSpec,
        analyze_ibeam_gusset_joint,
    )
    from kenforma.units import mm

    b = dict(args['beam'])
    g = dict(args['gusset'])
    beam_spec = IBeamSectionSpec(
        depth=float(b['depth_mm']) * mm,
        flange_width=float(b['flange_width_mm']) * mm,
        flange_thickness=float(b['flange_thickness_mm']) * mm,
        web_thickness=float(b['web_thickness_mm']) * mm,
        member_length=float(b['member_length_mm']) * mm,
        steel_fy_mpa=float(b.get('steel_fy_mpa', 345.0)),
        steel_fu_mpa=float(b.get('steel_fu_mpa', 450.0)),
    )
    gusset_spec = GussetJointSpec(
        plate_length=float(g['plate_length_mm']) * mm,
        plate_height=float(g['plate_height_mm']) * mm,
        plate_thickness=float(g['plate_thickness_mm']) * mm,
        bolt_diameter=float(g['bolt_diameter_mm']) * mm,
        bolt_rows=int(g.get('bolt_rows', 2)),
        bolt_cols=int(g.get('bolt_cols', 3)),
        bolt_pitch_x=float(g.get('bolt_pitch_x_mm', 65.0)) * mm,
        bolt_gage_y=float(g.get('bolt_gage_y_mm', 70.0)) * mm,
        edge_distance_x=float(g.get('edge_distance_x_mm', 45.0)) * mm,
        edge_distance_y=float(g.get('edge_distance_y_mm', 45.0)) * mm,
    )
    return analyze_ibeam_gusset_joint(
        beam_spec,
        gusset_spec,
        axial_load_kn=float(args['axial_load_kn']),
        shear_load_kn=float(args.get('shear_load_kn', 0.0)),
        moment_knm=float(args.get('moment_knm', 0.0)),
    ).to_dict()


def _tool_propeller_blade_bem(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.occ_propeller_blade import PropellerBladeSpec, analyze_propeller_bem
    from kenforma.units import mm

    spec = PropellerBladeSpec(
        hub_radius=float(args.get('hub_radius_mm', 40.0)) * mm,
        tip_radius=float(args.get('tip_radius_mm', 250.0)) * mm,
        root_chord=float(args.get('root_chord_mm', 42.0)) * mm,
        tip_chord=float(args.get('tip_chord_mm', 20.0)) * mm,
        root_pitch_deg=float(args.get('root_pitch_deg', 34.0)),
        tip_pitch_deg=float(args.get('tip_pitch_deg', 14.0)),
        num_blades=int(args.get('num_blades', 3)),
        naca_code=str(args.get('naca_code', '4412')),
        rpm=float(args.get('rpm', 4200.0)),
        freestream_velocity_m_s=float(args.get('freestream_velocity_m_s', 18.0)),
    )
    return analyze_propeller_bem(spec).to_dict()


def _tool_shell_buckling_sp8007(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.shell_buckling import (
        CylinderShellSpec,
        StiffenedPanelSpec,
        analyze_cylindrical_shell_buckling,
        analyze_stiffened_skin_panel,
    )
    from kenforma.units import mm

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'cylinder':
        spec = CylinderShellSpec(
            radius=float(s['radius_mm']) * mm,
            thickness=float(s['thickness_mm']) * mm,
            length=float(s['length_mm']) * mm,
            youngs_modulus_mpa=float(s.get('youngs_modulus_mpa', 71000.0)),
            poissons_ratio=float(s.get('poissons_ratio', 0.33)),
            yield_strength_mpa=float(s.get('yield_strength_mpa', 450.0)),
            axial_load_n=float(s.get('axial_load_n', 0.0)),
            bending_moment_nm=float(s.get('bending_moment_nm', 0.0)),
            torque_nm=float(s.get('torque_nm', 0.0)),
            external_pressure_mpa=float(s.get('external_pressure_mpa', 0.0)),
        )
        return analyze_cylindrical_shell_buckling(spec).to_dict()
    if mode == 'stiffened_panel':
        r_curv = float(s['curvature_radius_mm']) * mm if s.get('curvature_radius_mm') is not None else None
        spec = StiffenedPanelSpec(
            panel_length=float(s['panel_length_mm']) * mm,
            stringer_spacing=float(s['stringer_spacing_mm']) * mm,
            skin_thickness=float(s['skin_thickness_mm']) * mm,
            stringer_flange_width=float(s['stringer_flange_width_mm']) * mm,
            stringer_thickness=float(s['stringer_thickness_mm']) * mm,
            stringer_area_mm2=float(s['stringer_area_mm2']),
            stringer_radius_gyration=float(s['stringer_radius_gyration_mm']) * mm,
            running_load_nx_n_per_mm=float(s['running_load_nx_n_per_mm']),
            curvature_radius=r_curv,
        )
        return analyze_stiffened_skin_panel(spec).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'cylinder' or 'stiffened_panel'.")


def _tool_bearing_preload_iso281(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.bearing_preload_thermal import (
        analyze_bearing_system,
        get_bearing_preload_preset,
    )

    spec = get_bearing_preload_preset(str(args.get('preset', 'spindle_7014_db_highspeed')))
    return analyze_bearing_system(
        spec,
        speed_rpm=float(args['speed_rpm']),
        radial_load_kn=float(args['radial_load_kn']),
        axial_load_kn=float(args['axial_load_kn']),
        operating_viscosity_cst=float(args.get('operating_viscosity_cst', 18.0)),
        contamination_factor_ec=float(args.get('contamination_factor_ec', 0.6)),
        inner_ring_temp_c=float(args.get('inner_ring_temp_c', 65.0)),
        outer_ring_temp_c=float(args.get('outer_ring_temp_c', 55.0)),
    ).to_dict()


def _tool_thread_milling_tap(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam.thread_milling import (
        RigidTapSpec,
        ThreadMillSpec,
        plan_rigid_tapping,
        plan_thread_milling,
    )
    from kenforma.units import mm

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'thread_mill':
        spec = ThreadMillSpec(
            major_diameter=float(s['major_diameter_mm']) * mm,
            pitch=float(s['pitch_mm']) * mm,
            thread_depth=float(s['thread_depth_mm']) * mm,
            cutter_diameter=float(s['cutter_diameter_mm']) * mm,
            flutes=int(s.get('flutes', 3)),
            thread_type=str(s.get('thread_type', 'internal')),
            radial_passes=int(s.get('radial_passes', 2)),
            material=str(s.get('material', 'al_6061_t6')),
        )
        return plan_thread_milling(spec).to_dict()
    if mode == 'rigid_tap':
        spec = RigidTapSpec(
            nominal_diameter=float(s['nominal_diameter_mm']) * mm,
            pitch=float(s['pitch_mm']) * mm,
            thread_depth=float(s['thread_depth_mm']) * mm,
            engagement_percent=float(s.get('engagement_percent', 75.0)),
            tap_type=str(s.get('tap_type', 'cutting')),
            material=str(s.get('material', 'al_6061_t6')),
        )
        return plan_rigid_tapping(spec).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'thread_mill' or 'rigid_tap'.")


def tools_v15_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 65 MCP v15 tools."""
    return {
        'kenforma_worm_gear_pair': _tool_worm_gear_pair,
        'kenforma_ibeam_gusset_joint': _tool_ibeam_gusset_joint,
        'kenforma_propeller_blade_bem': _tool_propeller_blade_bem,
        'kenforma_shell_buckling_sp8007': _tool_shell_buckling_sp8007,
        'kenforma_bearing_preload_iso281': _tool_bearing_preload_iso281,
        'kenforma_thread_milling_tap': _tool_thread_milling_tap,
    }
