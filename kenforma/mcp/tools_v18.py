"""Pure-Python sandboxed MCP v18 engineering & manufacturing tools (Sprint 75 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (104 -> 110 total):
1. ``kenforma_pump_impeller_sizing``
2. ``kenforma_belleville_stack_sizing``
3. ``kenforma_turn_mill_caxis``
4. ``kenforma_optical_baffle_sizing``
5. ``kenforma_api579_fad_lbb``
6. ``kenforma_timing_belt_harmonic``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V18_NAMES = (
    'kenforma_pump_impeller_sizing',
    'kenforma_belleville_stack_sizing',
    'kenforma_turn_mill_caxis',
    'kenforma_optical_baffle_sizing',
    'kenforma_api579_fad_lbb',
    'kenforma_timing_belt_harmonic',
)


def tools_v18_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 75 tools."""
    return [
        {
            'name': 'kenforma_pump_impeller_sizing',
            'description': 'Size a radial-flow centrifugal pump impeller (Euler head, Wiesner/Stodola slip, NPSHr & power).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'inlet_diameter_mm': {'type': 'number'},
                    'outlet_diameter_mm': {'type': 'number'},
                    'inlet_blade_width_mm': {'type': 'number'},
                    'outlet_blade_width_mm': {'type': 'number'},
                    'hub_diameter_mm': {'type': 'number'},
                    'bore_diameter_mm': {'type': 'number'},
                    'num_blades': {'type': 'integer', 'default': 7},
                    'outlet_blade_angle_deg': {'type': 'number', 'default': 25.0},
                    'rpm': {'type': 'number', 'default': 2900.0},
                    'flow_rate_m3_h': {'type': 'number', 'default': 60.0},
                    'npsha_m': {'type': 'number', 'default': 6.0},
                },
                'required': [
                    'inlet_diameter_mm', 'outlet_diameter_mm', 'inlet_blade_width_mm',
                    'outlet_blade_width_mm', 'hub_diameter_mm', 'bore_diameter_mm',
                ],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_belleville_stack_sizing',
            'description': 'Analyze a DIN 2092 / Almen-Laszlo Belleville disc-spring stack (F(s), hysteresis & stresses).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'preset': {'type': 'string'},
                    'outer_diameter_mm': {'type': 'number'},
                    'inner_diameter_mm': {'type': 'number'},
                    'thickness_mm': {'type': 'number'},
                    'cone_height_mm': {'type': 'number'},
                    'deflection_per_disc_mm': {'type': 'number'},
                    'n_parallel': {'type': 'integer', 'default': 1},
                    'n_series': {'type': 'integer', 'default': 4},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_turn_mill_caxis',
            'description': 'Plan live-tooling C-axis polar polygon (G12.1) or cylindrical wrap (G07.1) turn-mill operations.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['polar', 'cylindrical']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_optical_baffle_sizing',
            'description': 'Size a star-tracker optical baffle (sun exclusion, knife-edge vanes, PST attenuation & mass).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'aperture_diameter_mm': {'type': 'number', 'default': 40.0},
                    'fov_half_angle_deg': {'type': 'number', 'default': 10.0},
                    'sun_exclusion_angle_deg': {'type': 'number', 'default': 35.0},
                    'baffle_length_mm': {'type': 'number', 'default': 140.0},
                    'outer_wall_clearance_mm': {'type': 'number', 'default': 12.0},
                    'surface_reflectivity': {'type': 'number', 'default': 0.015},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_api579_fad_lbb',
            'description': 'Run API 579 Option-1 Failure Assessment Diagram (FAD) or Leak-Before-Break (LBB) check.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['fad', 'lbb']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_timing_belt_harmonic',
            'description': 'Analyze a GT2/HTD synchronous timing-belt drive or strain-wave harmonic-drive reducer.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['timing_belt', 'harmonic_drive']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_pump_impeller_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.occ_pump_impeller import PumpImpellerSpec, analyze_pump_impeller
    from kenforma.units import mm

    spec = PumpImpellerSpec(
        inlet_diameter=float(args['inlet_diameter_mm']) * mm,
        outlet_diameter=float(args['outlet_diameter_mm']) * mm,
        inlet_blade_width=float(args['inlet_blade_width_mm']) * mm,
        outlet_blade_width=float(args['outlet_blade_width_mm']) * mm,
        hub_diameter=float(args['hub_diameter_mm']) * mm,
        bore_diameter=float(args['bore_diameter_mm']) * mm,
        num_blades=int(args.get('num_blades', 7)),
        outlet_blade_angle_deg=float(args.get('outlet_blade_angle_deg', 25.0)),
        rpm=float(args.get('rpm', 2900.0)),
        flow_rate_m3_h=float(args.get('flow_rate_m3_h', 60.0)),
        npsha_m=float(args.get('npsha_m', 6.0)),
    )
    return analyze_pump_impeller(spec).to_dict()


def _tool_belleville_stack_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.occ_belleville_stack import (
        BellevilleStackSpec,
        analyze_belleville_stack,
        get_belleville_stack_preset,
    )
    from kenforma.units import mm

    if args.get('preset'):
        spec = get_belleville_stack_preset(str(args['preset']))
    else:
        spec = BellevilleStackSpec(
            outer_diameter=float(args['outer_diameter_mm']) * mm,
            inner_diameter=float(args['inner_diameter_mm']) * mm,
            thickness=float(args['thickness_mm']) * mm,
            cone_height=float(args['cone_height_mm']) * mm,
            deflection_per_disc=float(args['deflection_per_disc_mm']) * mm,
            n_parallel=int(args.get('n_parallel', 1)),
            n_series=int(args.get('n_series', 4)),
        )
    return analyze_belleville_stack(spec).to_dict()


def _tool_turn_mill_caxis(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam.turn_mill_caxis import (
        CylindricalWrapSpec,
        PolarPolygonSpec,
        plan_cylindrical_wrap_milling,
        plan_polar_polygon_milling,
    )
    from kenforma.units import mm

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'polar':
        spec = PolarPolygonSpec(
            stock_diameter=float(s['stock_diameter_mm']) * mm,
            across_flats=float(s['across_flats_mm']) * mm,
            flat_length=float(s['flat_length_mm']) * mm,
            cutter_diameter=float(s['cutter_diameter_mm']) * mm,
            n_sides=int(s.get('n_sides', 6)),
            flutes=int(s.get('flutes', 4)),
            material=str(s.get('material', 'al_6061_t6')),
        )
        return plan_polar_polygon_milling(spec).to_dict()
    if mode == 'cylindrical':
        wps = tuple((float(p[0]), float(p[1])) for p in s['planar_waypoints_mm'])
        spec = CylindricalWrapSpec(
            cylinder_diameter=float(s['cylinder_diameter_mm']) * mm,
            slot_depth=float(s['slot_depth_mm']) * mm,
            cutter_diameter=float(s['cutter_diameter_mm']) * mm,
            planar_waypoints_mm=wps,
            flutes=int(s.get('flutes', 3)),
            material=str(s.get('material', 'al_6061_t6')),
        )
        return plan_cylindrical_wrap_milling(spec).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'polar' or 'cylindrical'.")


def _tool_optical_baffle_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.occ_optical_baffle import OpticalBaffleSpec, analyze_optical_baffle
    from kenforma.units import mm

    spec = OpticalBaffleSpec(
        aperture_diameter=float(args.get('aperture_diameter_mm', 40.0)) * mm,
        fov_half_angle_deg=float(args.get('fov_half_angle_deg', 10.0)),
        sun_exclusion_angle_deg=float(args.get('sun_exclusion_angle_deg', 35.0)),
        baffle_length=float(args.get('baffle_length_mm', 140.0)) * mm,
        outer_wall_clearance=float(args.get('outer_wall_clearance_mm', 12.0)) * mm,
        surface_reflectivity=float(args.get('surface_reflectivity', 0.015)),
    )
    return analyze_optical_baffle(spec).to_dict()


def _tool_api579_fad_lbb(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.api579_fad import (
        FADAssessmentSpec,
        LBBSpec,
        analyze_api579_fad,
        analyze_leak_before_break,
    )
    from kenforma.units import mm

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'fad':
        cd = float(s['crack_depth_mm']) * mm if s.get('crack_depth_mm') is not None else None
        cr = float(s['cylinder_radius_mm']) * mm if s.get('cylinder_radius_mm') is not None else None
        spec = FADAssessmentSpec(
            crack_type=str(s['crack_type']),
            wall_thickness=float(s['wall_thickness_mm']) * mm,
            crack_half_length=float(s['crack_half_length_mm']) * mm,
            primary_membrane_mpa=float(s['primary_membrane_mpa']),
            yield_strength_mpa=float(s['yield_strength_mpa']),
            uts_mpa=float(s['uts_mpa']),
            fracture_toughness_mpa_sqrt_m=float(s['fracture_toughness_mpa_sqrt_m']),
            crack_depth=cd,
            cylinder_radius=cr,
        )
        return analyze_api579_fad(spec).to_dict()
    if mode == 'lbb':
        spec = LBBSpec(
            cylinder_radius=float(s['cylinder_radius_mm']) * mm,
            wall_thickness=float(s['wall_thickness_mm']) * mm,
            internal_pressure_mpa=float(s['internal_pressure_mpa']),
            yield_strength_mpa=float(s['yield_strength_mpa']),
            uts_mpa=float(s['uts_mpa']),
            fracture_toughness_mpa_sqrt_m=float(s['fracture_toughness_mpa_sqrt_m']),
        )
        return analyze_leak_before_break(spec).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'fad' or 'lbb'.")


def _tool_timing_belt_harmonic(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.timing_belt_harmonic import (
        HarmonicDriveSpec,
        TimingBeltSpec,
        analyze_harmonic_drive,
        analyze_timing_belt_drive,
    )

    mode = str(args['mode'])
    s = dict(args['spec'])
    if mode == 'timing_belt':
        spec = TimingBeltSpec(
            profile=str(s['profile']),
            driver_teeth=int(s['driver_teeth']),
            driven_teeth=int(s['driven_teeth']),
            belt_width_mm=float(s['belt_width_mm']),
            driver_rpm=float(s['driver_rpm']),
            driver_torque_nm=float(s['driver_torque_nm']),
            target_center_distance_mm=float(s['target_center_distance_mm']) if s.get('target_center_distance_mm') is not None else None,
            belt_teeth=int(s['belt_teeth']) if s.get('belt_teeth') is not None else None,
        )
        return analyze_timing_belt_drive(spec).to_dict()
    if mode == 'harmonic_drive':
        spec = HarmonicDriveSpec(
            flexspline_teeth=int(s.get('flexspline_teeth', 200)),
            circular_spline_teeth=int(s.get('circular_spline_teeth', 202)),
            input_rpm=float(s.get('input_rpm', 2000.0)),
            output_torque_nm=float(s.get('output_torque_nm', 25.0)),
        )
        return analyze_harmonic_drive(spec).to_dict()
    raise ValueError(f"Unsupported mode {mode!r}; expected 'timing_belt' or 'harmonic_drive'.")


def tools_v18_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 75 MCP v18 tools."""
    return {
        'kenforma_pump_impeller_sizing': _tool_pump_impeller_sizing,
        'kenforma_belleville_stack_sizing': _tool_belleville_stack_sizing,
        'kenforma_turn_mill_caxis': _tool_turn_mill_caxis,
        'kenforma_optical_baffle_sizing': _tool_optical_baffle_sizing,
        'kenforma_api579_fad_lbb': _tool_api579_fad_lbb,
        'kenforma_timing_belt_harmonic': _tool_timing_belt_harmonic,
    }
