"""Pure-Python sandboxed MCP v19 engineering & manufacturing tools (Sprint 80 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (110 -> 116 total):
1. ``kenforma_flexure_stage_sizing``
2. ``kenforma_copv_netting_vessel``
3. ``kenforma_parabolic_dish_rf``
4. ``kenforma_subsea_hull_implosion``
5. ``kenforma_gage_rr_gum_budget``
6. ``kenforma_cubesat_6u_sizing``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V19_NAMES = (
    'kenforma_flexure_stage_sizing',
    'kenforma_copv_netting_vessel',
    'kenforma_parabolic_dish_rf',
    'kenforma_subsea_hull_implosion',
    'kenforma_gage_rr_gum_budget',
    'kenforma_cubesat_6u_sizing',
)


def tools_v19_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 80 tools."""
    return [
        {
            'name': 'kenforma_flexure_stage_sizing',
            'description': 'Size a monolithic compliant flexure stage (stiffness, Paros-Weisbord k_theta, fatigue & f_n).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'stage_length_mm': {'type': 'number', 'default': 104.0},
                    'stage_width_mm': {'type': 'number', 'default': 80.0},
                    'stage_thickness_mm': {'type': 'number', 'default': 16.0},
                    'leaf_length_mm': {'type': 'number', 'default': 22.0},
                    'leaf_thickness_mm': {'type': 'number', 'default': 1.0},
                    'target_stroke_mm': {'type': 'number', 'default': 0.20},
                    'payload_mass_kg': {'type': 'number', 'default': 0.15},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_copv_netting_vessel',
            'description': 'Size a composite overwrapped pressure vessel (geodesic wind angle, netting plies, autofrettage & PV/W).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'fiber_preset': {'type': 'string', 'default': 't1000g_carbon'},
                    'inner_radius_mm': {'type': 'number'},
                    'cyl_length_mm': {'type': 'number'},
                    'polar_boss_radius_mm': {'type': 'number'},
                    'meop_mpa': {'type': 'number'},
                    'burst_factor': {'type': 'number', 'default': 2.0},
                    'liner_type': {'type': 'string', 'default': 'type_iii_al6061'},
                },
                'required': ['inner_radius_mm', 'cyl_length_mm', 'polar_boss_radius_mm', 'meop_mpa'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_parabolic_dish_rf',
            'description': 'Analyze a parabolic dish antenna (focal length, aperture gain, Ruze RMS loss, 3 dB beam & wind load).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'dish_diameter_mm': {'type': 'number', 'default': 1200.0},
                    'f_over_d': {'type': 'number', 'default': 0.40},
                    'frequency_ghz': {'type': 'number', 'default': 12.0},
                    'aperture_efficiency': {'type': 'number', 'default': 0.65},
                    'surface_rms_mm': {'type': 'number', 'default': 0.25},
                    'wind_speed_m_s': {'type': 'number', 'default': 30.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_subsea_hull_implosion',
            'description': 'Analyze subsea buoyancy/metacentric stability, pressure-hull implosion depth, or ITTC-57 hull drag.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['buoyancy', 'pressure_hull', 'drag']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_gage_rr_gum_budget',
            'description': 'Run 2-way ANOVA Gage R&R (%GRR, ndc) or ISO GUM Type-A/B measurement uncertainty budget.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['gage_rr', 'gum']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_cubesat_6u_sizing',
            'description': 'Size a 6U CubeSat spacecraft bus (CDS envelope, LEO solar power, battery DoD, thermal, Miles vib & BOM).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'orbit_altitude_km': {'type': 'number', 'default': 550.0},
                    'wing_span_mm': {'type': 'number', 'default': 340.0},
                    'wing_width_mm': {'type': 'number', 'default': 210.0},
                    'payload_avg_power_w': {'type': 'number', 'default': 12.0},
                    'bus_avg_power_w': {'type': 'number', 'default': 8.0},
                    'battery_capacity_wh': {'type': 'number', 'default': 90.0},
                },
                'additionalProperties': False,
            },
        },
    ]


def _tool_flexure_stage_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.occ_flexure_stage import FlexureStageSpec, analyze_flexure_stage
    from kenforma.units import mm

    spec = FlexureStageSpec(
        stage_length=float(args.get('stage_length_mm', 104.0)) * mm,
        stage_width=float(args.get('stage_width_mm', 80.0)) * mm,
        stage_thickness=float(args.get('stage_thickness_mm', 16.0)) * mm,
        leaf_length=float(args.get('leaf_length_mm', 22.0)) * mm,
        leaf_thickness=float(args.get('leaf_thickness_mm', 1.0)) * mm,
        target_stroke=float(args.get('target_stroke_mm', 0.20)) * mm,
        payload_mass_kg=float(args.get('payload_mass_kg', 0.15)),
    )
    return analyze_flexure_stage(spec).to_dict()


def _tool_copv_netting_vessel(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.copv_netting import COPVSpec, analyze_copv_vessel
    from kenforma.units import mm

    spec = COPVSpec(
        fiber_preset=str(args.get('fiber_preset', 't1000g_carbon')),
        inner_radius=float(args['inner_radius_mm']) * mm,
        cyl_length=float(args['cyl_length_mm']) * mm,
        polar_boss_radius=float(args['polar_boss_radius_mm']) * mm,
        meop_mpa=float(args['meop_mpa']),
        burst_factor=float(args.get('burst_factor', 2.0)),
        liner_type=str(args.get('liner_type', 'type_iii_al6061')),
    )
    return analyze_copv_vessel(spec).to_dict()


def _tool_parabolic_dish_rf(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.occ_parabolic_dish import ParabolicDishSpec, analyze_parabolic_dish
    from kenforma.units import mm

    spec = ParabolicDishSpec(
        dish_diameter=float(args.get('dish_diameter_mm', 1200.0)) * mm,
        f_over_d=float(args.get('f_over_d', 0.40)),
        frequency_ghz=float(args.get('frequency_ghz', 12.0)),
        aperture_efficiency=float(args.get('aperture_efficiency', 0.65)),
        surface_rms=float(args.get('surface_rms_mm', 0.25)) * mm,
        wind_speed_m_s=float(args.get('wind_speed_m_s', 30.0)),
    )
    return analyze_parabolic_dish(spec).to_dict()


def _tool_subsea_hull_implosion(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.subsea_hydrodynamics import (
        BuoyancyStabilitySpec,
        PressureHullSpec,
        SubseaDragSpec,
        analyze_pressure_hull_implosion,
        analyze_subsea_buoyancy,
        analyze_subsea_drag,
    )
    from kenforma.units import mm

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'buoyancy':
        return analyze_subsea_buoyancy(
            BuoyancyStabilitySpec(
                displaced_volume_m3=float(s['displaced_volume_m3']),
                dry_mass_kg=float(s['dry_mass_kg']),
                kb_m=float(s['kb_m']),
                kg_m=float(s['kg_m']),
                waterplane_inertia_m4=float(s.get('waterplane_inertia_m4', 0.0)),
            )
        ).to_dict()
    if mode == 'pressure_hull':
        h_len = float(s['hull_length_mm']) * mm if s.get('hull_length_mm') is not None else None
        return analyze_pressure_hull_implosion(
            PressureHullSpec(
                geometry=str(s['geometry']),
                outer_diameter=float(s['outer_diameter_mm']) * mm,
                wall_thickness=float(s['wall_thickness_mm']) * mm,
                material=str(s['material']),
                operating_depth_m=float(s['operating_depth_m']),
                hull_length=h_len,
            )
        ).to_dict()
    if mode == 'drag':
        return analyze_subsea_drag(
            SubseaDragSpec(
                hull_length=float(s['hull_length_mm']) * mm,
                hull_diameter=float(s['hull_diameter_mm']) * mm,
                speed_m_s=float(s['speed_m_s']),
            )
        ).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'buoyancy', 'pressure_hull', or 'drag'.")


def _tool_gage_rr_gum_budget(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.tolerance.gage_rr_gum import (
        GUMComponentSpec,
        analyze_gage_rr_anova,
        analyze_gum_uncertainty,
    )

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'gage_rr':
        tol = float(s['tolerance_width']) if s.get('tolerance_width') is not None else None
        return analyze_gage_rr_anova(s['measurements'], tolerance_width=tol).to_dict()
    if mode == 'gum':
        comps = [
            GUMComponentSpec(
                name=str(c['name']),
                kind=str(c.get('kind', 'type_b')),
                distribution=str(c.get('distribution', 'rectangular')),
                value=float(c['value']) if c.get('value') is not None else None,
                samples=tuple(float(v) for v in c['samples']) if c.get('samples') is not None else None,
                sensitivity_c=float(c.get('sensitivity_c', 1.0)),
            )
            for c in s['components']
        ]
        return analyze_gum_uncertainty(comps).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'gage_rr' or 'gum'.")


def _tool_cubesat_6u_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.hero_cubesat_6u import CubeSat6USpec, analyze_cubesat_6u
    from kenforma.units import mm

    spec = CubeSat6USpec(
        orbit_altitude_km=float(args.get('orbit_altitude_km', 550.0)),
        wing_span=float(args.get('wing_span_mm', 340.0)) * mm,
        wing_width=float(args.get('wing_width_mm', 210.0)) * mm,
        payload_avg_power_w=float(args.get('payload_avg_power_w', 12.0)),
        bus_avg_power_w=float(args.get('bus_avg_power_w', 8.0)),
        battery_capacity_wh=float(args.get('battery_capacity_wh', 90.0)),
    )
    return analyze_cubesat_6u(spec).to_dict()


def tools_v19_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 80 MCP v19 tools."""
    return {
        'kenforma_flexure_stage_sizing': _tool_flexure_stage_sizing,
        'kenforma_copv_netting_vessel': _tool_copv_netting_vessel,
        'kenforma_parabolic_dish_rf': _tool_parabolic_dish_rf,
        'kenforma_subsea_hull_implosion': _tool_subsea_hull_implosion,
        'kenforma_gage_rr_gum_budget': _tool_gage_rr_gum_budget,
        'kenforma_cubesat_6u_sizing': _tool_cubesat_6u_sizing,
    }
