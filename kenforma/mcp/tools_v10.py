"""Pure-Python sandboxed MCP v10 engineering & manufacturing tools (Sprint 50 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (56 -> 62 total):
1. ``kenforma_creep_larson_miller``
2. ``kenforma_brakes_clutches_sizing``
3. ``kenforma_acoustic_silencer_tl``
4. ``kenforma_cam_probing_wcs``
5. ``kenforma_thermal_stackup``
6. ``kenforma_turbocharger_sizing``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V10_NAMES = (
    'kenforma_creep_larson_miller',
    'kenforma_brakes_clutches_sizing',
    'kenforma_acoustic_silencer_tl',
    'kenforma_cam_probing_wcs',
    'kenforma_thermal_stackup',
    'kenforma_turbocharger_sizing',
)


def tools_v10_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 50 tools."""
    return [
        {
            'name': 'kenforma_creep_larson_miller',
            'description': 'Predict Larson-Miller creep rupture life, Norton creep rate, and/or bolt stress relaxation.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'larson_miller': {'type': 'object'},
                    'norton': {'type': 'object'},
                    'relaxation': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_brakes_clutches_sizing',
            'description': 'Size automotive/industrial disc brakes, drum shoe brakes, or plate/cone clutches.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['disc_brake', 'drum_brake', 'plate_clutch']},
                    'spec': {'type': 'object'},
                    'options': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_acoustic_silencer_tl',
            'description': 'Compute acoustic transmission loss TL(f) for expansion chambers, Helmholtz resonators, or quarter-wave stubs.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['expansion_chamber', 'helmholtz', 'quarter_wave']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_cam_probing_wcs',
            'description': 'Emit CNC Renishaw-style probing cycles (surface/bore/boss/web/pocket) or solve 3D WCS Kabsch alignment.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['surface', 'bore_boss', 'wcs_align']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_thermal_stackup',
            'description': 'Analyze differential thermal-expansion tolerance stack-up, cylindrical fit shift, or bolt thermal preload.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['chain', 'cylindrical_fit', 'bolt_preload']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_turbocharger_sizing',
            'description': 'Perform centrifugal compressor / turbocharger aerothermal, centrifugal stress, critical-speed & DN sizing.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'impeller_tip_diameter_mm': {'type': 'number', 'default': 64.0},
                    'impeller_hub_diameter_mm': {'type': 'number', 'default': 20.0},
                    'turbine_diameter_mm': {'type': 'number', 'default': 58.0},
                    'shaft_diameter_mm': {'type': 'number', 'default': 10.0},
                    'bearing_span_mm': {'type': 'number', 'default': 55.0},
                    'rpm': {'type': 'number', 'default': 95000.0},
                    'mass_flow_kg_s': {'type': 'number', 'default': 0.22},
                    'impeller_alloy': {'type': 'string', 'default': 'ti6al4v'},
                    'include_markdown': {'type': 'boolean', 'default': False},
                },
                'additionalProperties': False,
            },
        },
    ]


def tool_creep_larson_miller(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.creep_relaxation import (
        analyze_norton_creep,
        analyze_stress_relaxation,
        predict_larson_miller_rupture,
    )

    has_lm = args.get('larson_miller') is not None
    has_no = args.get('norton') is not None
    has_rx = args.get('relaxation') is not None
    if not (has_lm or has_no or has_rx):
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide larson_miller, norton, and/or relaxation.'}
    out: dict[str, Any] = {'ok': True}
    if has_lm:
        lm = args['larson_miller']
        out['larson_miller'] = predict_larson_miller_rupture(
            stress_mpa=float(lm['stress_mpa']),
            temp_c=float(lm['temp_c']),
            alloy=str(lm.get('alloy', 'Inconel_718')),
        ).to_dict()
    if has_no:
        n = args['norton']
        out['norton'] = analyze_norton_creep(
            stress_mpa=float(n['stress_mpa']),
            temp_c=float(n['temp_c']),
            alloy=str(n.get('alloy', 'Inconel_718')),
            critical_strain=float(n.get('critical_strain', 0.01)),
            duration_hours=None if n.get('duration_hours') is None else float(n['duration_hours']),
        ).to_dict()
    if has_rx:
        r = args['relaxation']
        out['relaxation'] = analyze_stress_relaxation(
            initial_stress_mpa=float(r['initial_stress_mpa']),
            temp_c=float(r['temp_c']),
            duration_hours=float(r['duration_hours']),
            alloy=str(r.get('alloy', 'Inconel_718')),
            min_required_stress_mpa=None if r.get('min_required_stress_mpa') is None else float(r['min_required_stress_mpa']),
        ).to_dict()
    return out


def tool_brakes_clutches_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.brakes_clutches import (
        DiscBrakeSpec,
        DrumShoeBrakeSpec,
        PlateClutchSpec,
        analyze_disc_brake,
        analyze_drum_shoe_brake,
        analyze_plate_clutch,
    )
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    opts = args.get('options') or {}
    if mode == 'disc_brake':
        spec = DiscBrakeSpec(
            outer_radius=float(s['outer_radius_mm']) * mm,
            inner_radius=float(s['inner_radius_mm']) * mm,
            pad_angle_deg=float(s['pad_angle_deg']),
            friction_coeff=float(s['friction_coeff']),
            max_pressure_mpa=float(s['max_pressure_mpa']),
            num_pad_pairs=int(s.get('num_pad_pairs', 1)),
            model=str(s.get('model', 'uniform_wear')),
        )
        res = analyze_disc_brake(
            spec, inertia_kg_m2=float(opts.get('inertia_kg_m2', 0.0)), initial_rpm=float(opts.get('initial_rpm', 0.0))
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'drum_brake':
        spec = DrumShoeBrakeSpec(
            drum_radius=float(s['drum_radius_mm']) * mm,
            pivot_radius=float(s['pivot_radius_mm']) * mm,
            shoe_width=float(s['shoe_width_mm']) * mm,
            actuation_arm=float(s['actuation_arm_mm']) * mm,
            theta_1_deg=float(s['theta_1_deg']),
            theta_2_deg=float(s['theta_2_deg']),
            friction_coeff=float(s['friction_coeff']),
            max_pressure_mpa=float(s['max_pressure_mpa']),
        )
        return {'ok': True, 'mode': mode, 'result': analyze_drum_shoe_brake(spec).to_dict()}
    if mode == 'plate_clutch':
        spec = PlateClutchSpec(
            outer_radius=float(s['outer_radius_mm']) * mm,
            inner_radius=float(s['inner_radius_mm']) * mm,
            friction_coeff=float(s['friction_coeff']),
            max_pressure_mpa=float(s['max_pressure_mpa']),
            num_friction_surfaces=int(s.get('num_friction_surfaces', 2)),
            cone_half_angle_deg=float(s.get('cone_half_angle_deg', 90.0)),
            model=str(s.get('model', 'uniform_wear')),
        )
        res = analyze_plate_clutch(
            spec,
            inertia_kg_m2=float(opts.get('inertia_kg_m2', 0.0)),
            delta_omega_rad_s=float(opts.get('delta_omega_rad_s', 0.0)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown brakes_clutches mode {mode!r}.'}


def tool_acoustic_silencer_tl(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.acoustic_silencer import (
        analyze_expansion_chamber,
        analyze_helmholtz_resonator,
        analyze_quarter_wave_stub,
    )
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    freqs = None if s.get('freqs_hz') is None else [float(f) for f in s['freqs_hz']]
    c_sound = float(s.get('speed_of_sound_m_s', 343.0))
    if mode == 'expansion_chamber':
        res = analyze_expansion_chamber(
            duct_diameter=float(s['duct_diameter_mm']) * mm,
            chamber_diameter=float(s['chamber_diameter_mm']) * mm,
            chamber_length=float(s['chamber_length_mm']) * mm,
            freqs_hz=freqs,
            speed_of_sound_m_s=c_sound,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'helmholtz':
        res = analyze_helmholtz_resonator(
            duct_diameter=float(s['duct_diameter_mm']) * mm,
            neck_diameter=float(s['neck_diameter_mm']) * mm,
            neck_length=float(s['neck_length_mm']) * mm,
            cavity_volume_cm3=float(s['cavity_volume_cm3']),
            freqs_hz=freqs,
            flanged=bool(s.get('flanged', True)),
            speed_of_sound_m_s=c_sound,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'quarter_wave':
        res = analyze_quarter_wave_stub(
            duct_diameter=float(s['duct_diameter_mm']) * mm,
            stub_diameter=float(s['stub_diameter_mm']) * mm,
            stub_length=float(s['stub_length_mm']) * mm,
            freqs_hz=freqs,
            speed_of_sound_m_s=c_sound,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown acoustic_silencer mode {mode!r}.'}


def tool_cam_probing_wcs(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam.probing_wcs import emit_bore_boss_probe, emit_single_surface_probe, solve_wcs_alignment
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    if mode == 'surface':
        res = emit_single_surface_probe(
            axis=str(s['axis']),
            nominal_pos=float(s['nominal_pos_mm']) * mm,
            approach_sign=int(s.get('approach_sign', 1)),
            clearance=float(s.get('clearance_mm', 10.0)) * mm,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'bore_boss':
        res = emit_bore_boss_probe(
            nominal_diameter=float(s['nominal_diameter_mm']) * mm,
            z_depth=float(s['z_depth_mm']) * mm,
            is_boss=bool(s.get('is_boss', False)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'wcs_align':
        max_rms = None if s.get('max_allowed_rms_mm') is None else float(s['max_allowed_rms_mm']) * mm
        res = solve_wcs_alignment(
            nominal_points_mm=s['nominal_points_mm'],
            measured_points_mm=s['measured_points_mm'],
            work_offset=str(s.get('work_offset', 'G54')),
            max_allowed_rms=max_rms,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown cam_probing_wcs mode {mode!r}.'}


def tool_thermal_stackup(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.tolerance.thermal_stackup import (
        ThermalContributor,
        analyze_cylindrical_thermal_fit,
        analyze_thermal_bolt_preload,
        analyze_thermal_stackup,
    )
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    t_min, t_ref, t_max = float(s.get('t_min_c', -40.0)), float(s.get('t_ref_c', 20.0)), float(s.get('t_max_c', 120.0))
    if mode == 'chain':
        contribs = [
            ThermalContributor(
                name=str(c['name']),
                nominal=float(c['nominal_mm']) * mm,
                half_tol=float(c['half_tol_mm']) * mm,
                cte_ppm_per_k=float(c['cte_ppm_per_k']),
                sensitivity=float(c.get('sensitivity', 1.0)),
            )
            for c in s['contributors']
        ]
        res = analyze_thermal_stackup(contribs, t_min_c=t_min, t_ref_c=t_ref, t_max_c=t_max)
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'cylindrical_fit':
        res = analyze_cylindrical_thermal_fit(
            housing_bore_nom=float(s['housing_bore_nom_mm']) * mm,
            housing_bore_tol=float(s['housing_bore_tol_mm']) * mm,
            housing_cte_ppm_per_k=float(s['housing_cte_ppm_per_k']),
            shaft_od_nom=float(s['shaft_od_nom_mm']) * mm,
            shaft_od_tol=float(s['shaft_od_tol_mm']) * mm,
            shaft_cte_ppm_per_k=float(s['shaft_cte_ppm_per_k']),
            t_min_c=t_min,
            t_ref_c=t_ref,
            t_max_c=t_max,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'bolt_preload':
        res = analyze_thermal_bolt_preload(
            grip_length=float(s['grip_length_mm']) * mm,
            bolt_diameter=float(s['bolt_diameter_mm']) * mm,
            flange_effective_area_mm2=float(s['flange_effective_area_mm2']),
            initial_preload_n=float(s['initial_preload_n']),
            t_min_c=t_min,
            t_ref_c=t_ref,
            t_max_c=t_max,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown thermal_stackup mode {mode!r}.'}


def tool_turbocharger_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.hero_turbocharger import size_turbocharger
    from kenforma.units import mm

    res = size_turbocharger(
        impeller_tip_diameter=float(args.get('impeller_tip_diameter_mm', 64.0)) * mm,
        impeller_hub_diameter=float(args.get('impeller_hub_diameter_mm', 20.0)) * mm,
        turbine_diameter=float(args.get('turbine_diameter_mm', 58.0)) * mm,
        shaft_diameter=float(args.get('shaft_diameter_mm', 10.0)) * mm,
        bearing_span=float(args.get('bearing_span_mm', 55.0)) * mm,
        rpm=float(args.get('rpm', 95000.0)),
        mass_flow_kg_s=float(args.get('mass_flow_kg_s', 0.22)),
        impeller_alloy=str(args.get('impeller_alloy', 'ti6al4v')),
    )
    out: dict[str, Any] = {'ok': True, 'result': res.to_dict()}
    if bool(args.get('include_markdown', False)):
        out['markdown'] = res.to_markdown()
    return out


def tools_v10_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for all 6 MCP v10 tools."""
    return {
        'kenforma_creep_larson_miller': tool_creep_larson_miller,
        'kenforma_brakes_clutches_sizing': tool_brakes_clutches_sizing,
        'kenforma_acoustic_silencer_tl': tool_acoustic_silencer_tl,
        'kenforma_cam_probing_wcs': tool_cam_probing_wcs,
        'kenforma_thermal_stackup': tool_thermal_stackup,
        'kenforma_turbocharger_sizing': tool_turbocharger_sizing,
    }
