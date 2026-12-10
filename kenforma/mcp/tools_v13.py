"""Pure-Python sandboxed MCP v13 engineering & manufacturing tools (Sprint 60 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (74 -> 80 total):
1. ``kenforma_finned_heatsink_opt``
2. ``kenforma_hyperelastic_oring_seal``
3. ``kenforma_planetary_cycloidal_gear``
4. ``kenforma_pressure_vessel_asme``
5. ``kenforma_reliability_weibull_sys``
6. ``kenforma_linear_stage_sizing``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V13_NAMES = (
    'kenforma_finned_heatsink_opt',
    'kenforma_hyperelastic_oring_seal',
    'kenforma_planetary_cycloidal_gear',
    'kenforma_pressure_vessel_asme',
    'kenforma_reliability_weibull_sys',
    'kenforma_linear_stage_sizing',
)


def tools_v13_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 60 tools."""
    return [
        {
            'name': 'kenforma_finned_heatsink_opt',
            'description': 'Analyze or optimize a finned heatsink (natural/forced convection, fin efficiency, R_th & T_j).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'base_length_mm': {'type': 'number'},
                    'base_width_mm': {'type': 'number'},
                    'base_thickness_mm': {'type': 'number'},
                    'fin_height_mm': {'type': 'number'},
                    'fin_thickness_mm': {'type': 'number'},
                    'heat_load_w': {'type': 'number'},
                    'fin_count': {'type': 'integer'},
                    'optimize': {'type': 'boolean', 'default': False},
                    'mode': {'type': 'string', 'default': 'natural'},
                    'air_velocity_m_s': {'type': 'number', 'default': 2.0},
                    'ambient_temp_c': {'type': 'number', 'default': 25.0},
                    'material': {'type': 'string', 'default': 'al_6063_t5'},
                },
                'required': [
                    'base_length_mm', 'base_width_mm', 'base_thickness_mm',
                    'fin_height_mm', 'fin_thickness_mm', 'heat_load_w',
                ],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_hyperelastic_oring_seal',
            'description': 'Analyze a hyperelastic O-ring gland (Shore A -> Mooney-Rivlin, squeeze, fill, contact & extrusion).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'cord_diameter_mm': {'type': 'number'},
                    'gland_depth_mm': {'type': 'number'},
                    'gland_width_mm': {'type': 'number'},
                    'oring_mean_diameter_mm': {'type': 'number'},
                    'extrusion_gap_mm': {'type': 'number'},
                    'shore_a': {'type': 'number', 'default': 70.0},
                    'sealed_pressure_mpa': {'type': 'number', 'default': 10.0},
                    'service_type': {'type': 'string', 'default': 'static'},
                    'delta_temp_c': {'type': 'number', 'default': 50.0},
                    'volume_swell_pct': {'type': 'number', 'default': 5.0},
                },
                'required': [
                    'cord_diameter_mm', 'gland_depth_mm', 'gland_width_mm',
                    'oring_mean_diameter_mm', 'extrusion_gap_mm',
                ],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_planetary_cycloidal_gear',
            'description': 'Analyze a planetary gearset (Willis ratio, planet clearance, efficiency) or cycloidal drive.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['planetary', 'cycloidal']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_pressure_vessel_asme',
            'description': 'Size an ASME Sec. VIII Div. 1 pressure vessel shell, head, MAWP & UG-37 nozzle reinforcement.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'shell_id_mm': {'type': 'number'},
                    'shell_thickness_mm': {'type': 'number'},
                    'head_thickness_mm': {'type': 'number'},
                    'nozzle_id_mm': {'type': 'number'},
                    'nozzle_thickness_mm': {'type': 'number'},
                    'nozzle_projection_mm': {'type': 'number'},
                    'design_pressure_mpa': {'type': 'number'},
                    'allowable_stress_mpa': {'type': 'number', 'default': 138.0},
                    'weld_efficiency': {'type': 'number', 'default': 1.0},
                    'head_type': {'type': 'string', 'default': 'hemispherical'},
                    'corrosion_allowance_mm': {'type': 'number', 'default': 0.0},
                },
                'required': [
                    'shell_id_mm', 'shell_thickness_mm', 'head_thickness_mm',
                    'nozzle_id_mm', 'nozzle_thickness_mm', 'nozzle_projection_mm',
                    'design_pressure_mpa',
                ],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_reliability_weibull_sys',
            'description': 'Evaluate Weibull life (B10/B50/MTTF), Arrhenius acceleration, or MIL-HDBK-217 series/parallel/k-of-n.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['weibull', 'arrhenius', 'system']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_linear_stage_sizing',
            'description': 'Size a ball-screw linear actuator stage (thrust, torque, buckling, whirling, L10 life & 6-part BOM).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'stroke_mm': {'type': 'number'},
                    'screw_diameter_mm': {'type': 'number'},
                    'screw_lead_mm': {'type': 'number'},
                    'carriage_length_mm': {'type': 'number'},
                    'base_width_mm': {'type': 'number'},
                    'base_thickness_mm': {'type': 'number'},
                    'payload_mass_kg': {'type': 'number', 'default': 25.0},
                    'carriage_mass_kg': {'type': 'number', 'default': 2.5},
                    'max_velocity_m_s': {'type': 'number', 'default': 0.25},
                    'max_accel_m_s2': {'type': 'number', 'default': 2.0},
                    'external_thrust_n': {'type': 'number', 'default': 0.0},
                    'end_fixity': {'type': 'string', 'default': 'fixed_simple'},
                },
                'required': [
                    'stroke_mm', 'screw_diameter_mm', 'screw_lead_mm',
                    'carriage_length_mm', 'base_width_mm', 'base_thickness_mm',
                ],
                'additionalProperties': False,
            },
        },
    ]


def _tool_finned_heatsink_opt(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.occ_finned_heatsink import analyze_finned_heatsink, optimize_fin_count
    from kenforma.units import mm

    if bool(args.get('optimize', False)) or args.get('fin_count') is None:
        return optimize_fin_count(
            base_length=float(args['base_length_mm']) * mm,
            base_width=float(args['base_width_mm']) * mm,
            base_thickness=float(args['base_thickness_mm']) * mm,
            fin_height=float(args['fin_height_mm']) * mm,
            fin_thickness=float(args['fin_thickness_mm']) * mm,
            heat_load_w=float(args['heat_load_w']),
            mode=str(args.get('mode', 'natural')),
            air_velocity_m_s=float(args.get('air_velocity_m_s', 2.0)),
            material=str(args.get('material', 'al_6063_t5')),
        ).to_dict()
    return analyze_finned_heatsink(
        base_length=float(args['base_length_mm']) * mm,
        base_width=float(args['base_width_mm']) * mm,
        base_thickness=float(args['base_thickness_mm']) * mm,
        fin_height=float(args['fin_height_mm']) * mm,
        fin_thickness=float(args['fin_thickness_mm']) * mm,
        fin_count=int(args['fin_count']),
        heat_load_w=float(args['heat_load_w']),
        mode=str(args.get('mode', 'natural')),
        air_velocity_m_s=float(args.get('air_velocity_m_s', 2.0)),
        ambient_temp_c=float(args.get('ambient_temp_c', 25.0)),
        material=str(args.get('material', 'al_6063_t5')),
    ).to_dict()


def _tool_hyperelastic_oring_seal(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.hyperelastic_seal import ORingGlandSpec, analyze_oring_gland
    from kenforma.units import mm

    spec = ORingGlandSpec(
        cord_diameter=float(args['cord_diameter_mm']) * mm,
        gland_depth=float(args['gland_depth_mm']) * mm,
        gland_width=float(args['gland_width_mm']) * mm,
        oring_mean_diameter=float(args['oring_mean_diameter_mm']) * mm,
        extrusion_gap=float(args['extrusion_gap_mm']) * mm,
        shore_a=float(args.get('shore_a', 70.0)),
        sealed_pressure_mpa=float(args.get('sealed_pressure_mpa', 10.0)),
        service_type=str(args.get('service_type', 'static')),
        delta_temp_c=float(args.get('delta_temp_c', 50.0)),
        volume_swell_pct=float(args.get('volume_swell_pct', 5.0)),
    )
    return analyze_oring_gland(spec).to_dict()


def _tool_planetary_cycloidal_gear(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.planetary_cycloidal import (
        CycloidalDriveSpec,
        PlanetaryGearsetSpec,
        analyze_cycloidal_drive,
        analyze_planetary_gearset,
    )
    from kenforma.units import mm

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'planetary':
        spec = PlanetaryGearsetSpec(
            module=float(s['module_mm']) * mm,
            z_sun=int(s['z_sun']),
            z_planet=int(s['z_planet']),
            num_planets=int(s['num_planets']),
            input_torque_nm=float(s['input_torque_nm']),
            mode=str(s.get('mode', 'ring_fixed')),
            sun_planet_mesh_eff=float(s.get('sun_planet_mesh_eff', 0.985)),
            planet_ring_mesh_eff=float(s.get('planet_ring_mesh_eff', 0.99)),
            load_sharing_factor_k_gamma=float(s.get('load_sharing_factor_k_gamma', 1.15)),
        )
        return analyze_planetary_gearset(spec).to_dict()
    if mode == 'cycloidal':
        spec = CycloidalDriveSpec(
            num_ring_pins=int(s['num_ring_pins']),
            num_cycloid_lobes=int(s['num_cycloid_lobes']),
            pin_circle_radius=float(s['pin_circle_radius_mm']) * mm,
            pin_radius=float(s['pin_radius_mm']) * mm,
            eccentricity=float(s['eccentricity_mm']) * mm,
            disc_width=float(s['disc_width_mm']) * mm,
            output_torque_nm=float(s['output_torque_nm']),
            num_discs=int(s.get('num_discs', 2)),
        )
        return analyze_cycloidal_drive(spec).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'planetary' or 'cycloidal'.")


def _tool_pressure_vessel_asme(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.occ_pressure_vessel import size_asme_pressure_vessel
    from kenforma.units import mm

    return size_asme_pressure_vessel(
        shell_id=float(args['shell_id_mm']) * mm,
        shell_thickness=float(args['shell_thickness_mm']) * mm,
        head_thickness=float(args['head_thickness_mm']) * mm,
        nozzle_id=float(args['nozzle_id_mm']) * mm,
        nozzle_thickness=float(args['nozzle_thickness_mm']) * mm,
        nozzle_projection=float(args['nozzle_projection_mm']) * mm,
        design_pressure_mpa=float(args['design_pressure_mpa']),
        allowable_stress_mpa=float(args.get('allowable_stress_mpa', 138.0)),
        weld_efficiency=float(args.get('weld_efficiency', 1.0)),
        head_type=str(args.get('head_type', 'hemispherical')),
        corrosion_allowance=float(args.get('corrosion_allowance_mm', 0.0)) * mm,
    ).to_dict()


def _tool_reliability_weibull_sys(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.reliability_weibull import (
        ComponentReliabilitySpec,
        analyze_weibull_life,
        compute_arrhenius_acceleration,
        evaluate_system_reliability,
    )

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'weibull':
        return analyze_weibull_life(
            beta=float(s['beta']),
            eta_hours=float(s['eta_hours']),
            mission_hours=float(s['mission_hours']),
        ).to_dict()
    if mode == 'arrhenius':
        return compute_arrhenius_acceleration(
            activation_energy_ev=float(s['activation_energy_ev']),
            t_use_c=float(s['t_use_c']),
            t_test_c=float(s['t_test_c']),
            test_hours=float(s['test_hours']) if s.get('test_hours') is not None else None,
            base_fit=float(s['base_fit']) if s.get('base_fit') is not None else None,
        ).to_dict()
    if mode == 'system':
        comps = [
            ComponentReliabilitySpec(
                name=str(c['name']),
                qty=int(c.get('qty', 1)),
                failure_rate_fit=float(c['failure_rate_fit']) if c.get('failure_rate_fit') is not None else None,
                beta=float(c['beta']) if c.get('beta') is not None else None,
                eta_hours=float(c['eta_hours']) if c.get('eta_hours') is not None else None,
                environment_factor=float(c.get('environment_factor', 1.0)),
                quality_factor=float(c.get('quality_factor', 1.0)),
                temperature_factor=float(c.get('temperature_factor', 1.0)),
            )
            for c in s['components']
        ]
        k_req = int(s['k_required']) if s.get('k_required') is not None else None
        return evaluate_system_reliability(
            comps,
            mission_hours=float(s['mission_hours']),
            topology=str(s.get('topology', 'series')),
            k_required=k_req,
        ).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'weibull', 'arrhenius', or 'system'.")


def _tool_linear_stage_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.hero_linear_stage import LinearStageSpec, analyze_linear_stage
    from kenforma.units import mm

    spec = LinearStageSpec(
        stroke=float(args['stroke_mm']) * mm,
        screw_diameter=float(args['screw_diameter_mm']) * mm,
        screw_lead=float(args['screw_lead_mm']) * mm,
        carriage_length=float(args['carriage_length_mm']) * mm,
        base_width=float(args['base_width_mm']) * mm,
        base_thickness=float(args['base_thickness_mm']) * mm,
        payload_mass_kg=float(args.get('payload_mass_kg', 25.0)),
        carriage_mass_kg=float(args.get('carriage_mass_kg', 2.5)),
        max_velocity_m_s=float(args.get('max_velocity_m_s', 0.25)),
        max_accel_m_s2=float(args.get('max_accel_m_s2', 2.0)),
        external_thrust_n=float(args.get('external_thrust_n', 0.0)),
        end_fixity=str(args.get('end_fixity', 'fixed_simple')),
    )
    return analyze_linear_stage(spec).to_dict()


def tools_v13_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 60 MCP v13 tools."""
    return {
        'kenforma_finned_heatsink_opt': _tool_finned_heatsink_opt,
        'kenforma_hyperelastic_oring_seal': _tool_hyperelastic_oring_seal,
        'kenforma_planetary_cycloidal_gear': _tool_planetary_cycloidal_gear,
        'kenforma_pressure_vessel_asme': _tool_pressure_vessel_asme,
        'kenforma_reliability_weibull_sys': _tool_reliability_weibull_sys,
        'kenforma_linear_stage_sizing': _tool_linear_stage_sizing,
    }
