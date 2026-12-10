"""Pure-Python sandboxed MCP v14 engineering & manufacturing tools (Sprint 61 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (80 -> 86 total):
1. ``kenforma_airfoil_wing_planform``
2. ``kenforma_pneumatic_cylinder_iso``
3. ``kenforma_process_breakeven``
4. ``kenforma_embodied_carbon_lca``
5. ``kenforma_shock_response_srs``
6. ``kenforma_fixture_321_locator``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V14_NAMES = (
    'kenforma_airfoil_wing_planform',
    'kenforma_pneumatic_cylinder_iso',
    'kenforma_process_breakeven',
    'kenforma_embodied_carbon_lca',
    'kenforma_shock_response_srs',
    'kenforma_fixture_321_locator',
)


def tools_v14_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 61 tools."""
    return [
        {
            'name': 'kenforma_airfoil_wing_planform',
            'description': 'Size a NACA 4-digit tapered wing planform (MAC, AR, CL/CD, L/D, lift/drag & root bending moment).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'semi_span_mm': {'type': 'number', 'default': 600.0},
                    'root_chord_mm': {'type': 'number', 'default': 220.0},
                    'tip_chord_mm': {'type': 'number', 'default': 120.0},
                    'naca_code': {'type': 'string', 'default': '2412'},
                    'twist_deg': {'type': 'number', 'default': -2.0},
                    'airspeed_m_s': {'type': 'number', 'default': 45.0},
                    'alpha_deg': {'type': 'number', 'default': 4.0},
                    'air_density_kg_m3': {'type': 'number', 'default': 1.225},
                    'oswald_e': {'type': 'number', 'default': 0.82},
                    'cd0': {'type': 'number', 'default': 0.015},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_pneumatic_cylinder_iso',
            'description': 'Analyze an ISO 6358 pneumatic valve or pneumatic cylinder (forces, cushioning, fill time & SCFM).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['cylinder', 'valve'], 'default': 'cylinder'},
                    'spec': {'type': 'object'},
                },
                'required': ['spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_process_breakeven',
            'description': 'Compare AM vs CNC/molding/casting unit cost curves and pairwise breakeven quantities.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'part_volume_cm3': {'type': 'number'},
                    'bounding_box_max_dim_mm': {'type': 'number'},
                    'min_wall_thickness_mm': {'type': 'number'},
                    'target_qty': {'type': 'integer'},
                    'material_family': {'type': 'string', 'default': 'polymer'},
                    'max_lead_time_days': {'type': 'number'},
                    'complexity_factor': {'type': 'number', 'default': 1.0},
                },
                'required': ['part_volume_cm3', 'bounding_box_max_dim_mm', 'min_wall_thickness_mm', 'target_qty'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_embodied_carbon_lca',
            'description': 'Compute BOM cradle-to-gate embodied carbon (CO2e kg), hotspot part & Material Circularity Indicator.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'assembly_name': {'type': 'string'},
                    'revision': {'type': 'string', 'default': 'A'},
                    'parts': {'type': 'array', 'items': {'type': 'object'}},
                    'grid_co2e_kg_per_kwh': {'type': 'number', 'default': 0.4},
                },
                'required': ['assembly_name', 'parts'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_shock_response_srs',
            'description': 'Compute classical shock SRS, shock isolator mount sizing, or SRS isolation attenuation curve.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['classical_srs', 'isolator', 'srs_isolation']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_fixture_321_locator',
            'description': 'Analyze 3-2-1 kinematic fixture pose sensitivity (condition number, WC/RSS feature error & Pareto).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['locators', 'round_diamond_pin'], 'default': 'round_diamond_pin'},
                    'spec': {'type': 'object'},
                },
                'required': ['spec'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_airfoil_wing_planform(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.occ_airfoil_wing import size_wing_planform
    from kenforma.units import mm

    return size_wing_planform(
        semi_span=float(args.get('semi_span_mm', 600.0)) * mm,
        root_chord=float(args.get('root_chord_mm', 220.0)) * mm,
        tip_chord=float(args.get('tip_chord_mm', 120.0)) * mm,
        naca_code=str(args.get('naca_code', '2412')),
        twist_deg=float(args.get('twist_deg', -2.0)),
        airspeed_m_s=float(args.get('airspeed_m_s', 45.0)),
        alpha_deg=float(args.get('alpha_deg', 4.0)),
        air_density_kg_m3=float(args.get('air_density_kg_m3', 1.225)),
        oswald_e=float(args.get('oswald_e', 0.82)),
        cd0=float(args.get('cd0', 0.015)),
    ).to_dict()


def _tool_pneumatic_cylinder_iso(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.pneumatic_actuator import (
        PneumaticCylinderSpec,
        analyze_iso6358_valve_flow,
        analyze_pneumatic_cylinder,
    )
    from kenforma.units import mm

    mode = str(args.get('mode', 'cylinder'))
    s = dict(args['spec'])
    if mode == 'valve':
        return analyze_iso6358_valve_flow(
            sonic_conductance_c_dm3_s_bar=float(s['sonic_conductance_c_dm3_s_bar']),
            critical_pressure_ratio_b=float(s['critical_pressure_ratio_b']),
            p1_abs_kpa=float(s['p1_abs_kpa']),
            p2_abs_kpa=float(s['p2_abs_kpa']),
            temp_c=float(s.get('temp_c', 20.0)),
        ).to_dict()
    if mode == 'cylinder':
        cush = float(s['cushion_length_mm']) * mm if s.get('cushion_length_mm') is not None else None
        spec = PneumaticCylinderSpec(
            bore_diameter=float(s['bore_diameter_mm']) * mm,
            rod_diameter=float(s['rod_diameter_mm']) * mm,
            stroke=float(s['stroke_mm']) * mm,
            supply_gauge_kpa=float(s.get('supply_gauge_kpa', 600.0)),
            back_pressure_gauge_kpa=float(s.get('back_pressure_gauge_kpa', 0.0)),
            seal_friction_fraction=float(s.get('seal_friction_fraction', 0.1)),
            moving_mass_kg=float(s.get('moving_mass_kg', 5.0)),
            target_velocity_m_s=float(s.get('target_velocity_m_s', 0.5)),
            cushion_length=cush,
            cycles_per_min=float(s.get('cycles_per_min', 20.0)),
            valve_sonic_conductance_c=float(s.get('valve_sonic_conductance_c', 2.5)),
            valve_b_ratio=float(s.get('valve_b_ratio', 0.3)),
            temp_c=float(s.get('temp_c', 20.0)),
        )
        return analyze_pneumatic_cylinder(spec).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'cylinder' or 'valve'.")


def _tool_process_breakeven(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.additive.process_breakeven import (
        PartManufacturingSpec,
        evaluate_manufacturing_processes,
    )
    from kenforma.units import mm

    max_lt = float(args['max_lead_time_days']) if args.get('max_lead_time_days') is not None else None
    spec = PartManufacturingSpec(
        part_volume_cm3=float(args['part_volume_cm3']),
        bounding_box_max_dim=float(args['bounding_box_max_dim_mm']) * mm,
        min_wall_thickness=float(args['min_wall_thickness_mm']) * mm,
        material_family=str(args.get('material_family', 'polymer')),
        max_lead_time_days=max_lt,
        complexity_factor=float(args.get('complexity_factor', 1.0)),
    )
    return evaluate_manufacturing_processes(spec, target_qty=int(args['target_qty'])).to_dict()


def _tool_embodied_carbon_lca(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.embodied_carbon_lca import LCAPartSpec, evaluate_bom_carbon_lca

    parts = [
        LCAPartSpec(
            part_number=str(p['part_number']),
            name=str(p['name']),
            material=str(p['material']),
            process=str(p['process']),
            finished_mass_kg=float(p['finished_mass_kg']),
            qty=int(p.get('qty', 1)),
            buy_to_fly_ratio=float(p.get('buy_to_fly_ratio', 1.0)),
            freight_mode=str(p.get('freight_mode', 'truck')),
            freight_distance_km=float(p.get('freight_distance_km', 500.0)),
            recycled_content_frac=float(p['recycled_content_frac']) if p.get('recycled_content_frac') is not None else None,
            eol_recycling_frac=float(p['eol_recycling_frac']) if p.get('eol_recycling_frac') is not None else None,
        )
        for p in args['parts']
    ]
    return evaluate_bom_carbon_lca(
        assembly_name=str(args['assembly_name']),
        revision=str(args.get('revision', 'A')),
        parts=parts,
        grid_co2e_kg_per_kwh=float(args.get('grid_co2e_kg_per_kwh', 0.4)),
    ).to_dict()


def _tool_shock_response_srs(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.shock_isolation import (
        ShockIsolatorSpec,
        compute_classical_shock_srs,
        evaluate_srs_isolation_curve,
        size_shock_isolator_mount,
    )
    from kenforma.units import mm

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'classical_srs':
        freqs = [float(f) for f in s['freqs_hz']] if s.get('freqs_hz') is not None else None
        return compute_classical_shock_srs(
            pulse_shape=str(s.get('pulse_shape', 'half_sine')),
            peak_accel_g=float(s['peak_accel_g']),
            duration_ms=float(s['duration_ms']),
            freqs_hz=freqs,
            damping_ratio=float(s.get('damping_ratio', 0.05)),
        ).to_dict()
    if mode == 'isolator':
        spec = ShockIsolatorSpec(
            payload_mass_kg=float(s['payload_mass_kg']),
            n_isolators=int(s['n_isolators']),
            isolator_stiffness_n_mm=float(s['isolator_stiffness_n_mm']),
            damping_ratio=float(s['damping_ratio']),
            shock_peak_g=float(s['shock_peak_g']),
            shock_duration_ms=float(s['shock_duration_ms']),
            max_allowable_g=float(s['max_allowable_g']),
            available_sway_space=float(s['available_sway_space_mm']) * mm,
            pulse_shape=str(s.get('pulse_shape', 'half_sine')),
        )
        return size_shock_isolator_mount(spec).to_dict()
    if mode == 'srs_isolation':
        pts = [(float(p[0]), float(p[1])) for p in s['input_srs_points']]
        return evaluate_srs_isolation_curve(
            isolator_fn_hz=float(s['isolator_fn_hz']),
            damping_ratio=float(s['damping_ratio']),
            input_srs_points=pts,
        ).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'classical_srs', 'isolator', or 'srs_isolation'.")


def _tool_fixture_321_locator(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.tolerance.fixture_locator_321 import (
        FeatureTargetSpec,
        FixtureLocatorSpec,
        analyze_fixture_321,
        build_round_diamond_pin_fixture,
    )
    from kenforma.units import mm

    mode = str(args.get('mode', 'round_diamond_pin'))
    s = dict(args['spec'])
    targets = tuple(
        FeatureTargetSpec(
            name=str(t['name']),
            position_mm=(float(t['position_mm'][0]), float(t['position_mm'][1]), float(t['position_mm'][2])),
        )
        for t in s.get('targets', ())
    )
    if mode == 'round_diamond_pin':
        pads = [(float(p[0]), float(p[1])) for p in s['pad_xy_mm']]
        return build_round_diamond_pin_fixture(
            pad_xy_mm=pads,
            pad_tolerance=float(s['pad_tolerance_mm']) * mm,
            round_pin_xy_mm=(float(s['round_pin_xy_mm'][0]), float(s['round_pin_xy_mm'][1])),
            round_pin_diametral_clearance=float(s['round_pin_diametral_clearance_mm']) * mm,
            diamond_pin_xy_mm=(float(s['diamond_pin_xy_mm'][0]), float(s['diamond_pin_xy_mm'][1])),
            diamond_pin_diametral_clearance=float(s['diamond_pin_diametral_clearance_mm']) * mm,
            targets=targets,
        ).to_dict()
    if mode == 'locators':
        locs = [
            FixtureLocatorSpec(
                name=str(loc['name']),
                position_mm=(float(loc['position_mm'][0]), float(loc['position_mm'][1]), float(loc['position_mm'][2])),
                normal=(float(loc['normal'][0]), float(loc['normal'][1]), float(loc['normal'][2])),
                tolerance=float(loc['tolerance_mm']) * mm,
                datum_tier=str(loc.get('datum_tier', 'primary')),
            )
            for loc in s['locators']
        ]
        return analyze_fixture_321(locs, targets=targets).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'round_diamond_pin' or 'locators'.")


def tools_v14_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 61 MCP v14 tools."""
    return {
        'kenforma_airfoil_wing_planform': _tool_airfoil_wing_planform,
        'kenforma_pneumatic_cylinder_iso': _tool_pneumatic_cylinder_iso,
        'kenforma_process_breakeven': _tool_process_breakeven,
        'kenforma_embodied_carbon_lca': _tool_embodied_carbon_lca,
        'kenforma_shock_response_srs': _tool_shock_response_srs,
        'kenforma_fixture_321_locator': _tool_fixture_321_locator,
    }
