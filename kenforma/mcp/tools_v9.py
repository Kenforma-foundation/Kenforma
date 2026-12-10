"""Pure-Python sandboxed MCP v9 engineering & manufacturing tools (Sprint 45 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (50 -> 56 total):
1. ``kenforma_rotordynamics_campbell``
2. ``kenforma_spline_coupling_sizing``
3. ``kenforma_swarf_5axis_cam``
4. ``kenforma_control_valve_cv``
5. ``kenforma_random_vibration_psd``
6. ``kenforma_statistical_tolerance_cpk``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V9_NAMES = (
    'kenforma_rotordynamics_campbell',
    'kenforma_spline_coupling_sizing',
    'kenforma_swarf_5axis_cam',
    'kenforma_control_valve_cv',
    'kenforma_random_vibration_psd',
    'kenforma_statistical_tolerance_cpk',
)


def tools_v9_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 45 tools."""
    return [
        {
            'name': 'kenforma_rotordynamics_campbell',
            'description': 'Run gyroscopic rotordynamics Campbell diagram, unbalance response & API 617 separation margin.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'spec': {'type': 'object'},
                    'rpm_max': {'type': ['number', 'null']},
                    'n_points': {'type': 'integer', 'default': 51},
                    'min_separation_margin_pct': {'type': 'number', 'default': 15.0},
                },
                'required': ['spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_spline_coupling_sizing',
            'description': 'Analyze ISO 4156/DIN 5480 involute splines, rigid flanged couplings, or flexible elastomeric couplings.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['spline', 'flanged', 'flexible']},
                    'spec': {'type': 'object'},
                    'torque_nm': {'type': 'number'},
                    'options': {'type': 'object'},
                },
                'required': ['mode', 'spec', 'torque_nm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_swarf_5axis_cam',
            'description': 'Generate simultaneous 5-axis swarf flank-milling toolpath with SLERP smoothing and gouge/rotary checks.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'lower_curve_mm': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}}},
                    'upper_curve_mm': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}}},
                    'tool_diameter_mm': {'type': 'number'},
                    'flute_length_mm': {'type': 'number'},
                    'side': {'type': 'string', 'default': 'left'},
                    'kinematics': {'type': 'string', 'default': 'trunnion_AC'},
                    'feed_mm_min': {'type': 'number', 'default': 800.0},
                    'spindle_rpm': {'type': 'number', 'default': 10000.0},
                    'include_gcode': {'type': 'boolean', 'default': True},
                },
                'required': ['lower_curve_mm', 'upper_curve_mm', 'tool_diameter_mm', 'flute_length_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_control_valve_cv',
            'description': 'Size IEC 60534 liquid or compressible-gas control valves (Cv/Kv, choked flow) or isentropic nozzles.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['liquid', 'gas', 'nozzle']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_random_vibration_psd',
            'description': 'Run Miles SDOF random vibration response, PSD g_rms integration, and/or Steinberg 3-band fatigue.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'miles': {'type': 'object'},
                    'psd_profile': {'type': ['string', 'array']},
                    'steinberg_fatigue': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_statistical_tolerance_cpk',
            'description': 'Run statistical tolerance stack-up (RSS/Bender/Monte Carlo Cp/Cpk/DPMO) and/or cost-optimal allocation.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'contributors': {'type': 'array', 'items': {'type': 'object'}},
                    'lsl_mm': {'type': 'number'},
                    'usl_mm': {'type': 'number'},
                    'n_samples': {'type': 'integer', 'default': 10000},
                    'seed': {'type': 'integer', 'default': 42},
                    'optimize_target_half_tol_mm': {'type': ['number', 'null']},
                },
                'required': ['contributors', 'lsl_mm', 'usl_mm'],
                'additionalProperties': False,
            },
        },
    ]


def tool_rotordynamics_campbell(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.rotordynamics import RotorSpec, analyze_rotordynamics
    from kenforma.units import mm

    s = args['spec']
    spec = RotorSpec(
        shaft_length=float(s['shaft_length_mm']) * mm,
        shaft_diameter=float(s['shaft_diameter_mm']) * mm,
        disk_outer_diameter=float(s['disk_outer_diameter_mm']) * mm,
        disk_thickness=float(s['disk_thickness_mm']) * mm,
        disk_position=None if s.get('disk_position_mm') is None else float(s['disk_position_mm']) * mm,
        elastic_modulus_gpa=float(s.get('elastic_modulus_gpa', 207.0)),
        poisson_ratio=float(s.get('poisson_ratio', 0.3)),
        density_kg_m3=float(s.get('density_kg_m3', 7850.0)),
        bearing_stiffness_n_m=float(s.get('bearing_stiffness_n_m', 1.0e9)),
        damping_ratio=float(s.get('damping_ratio', 0.03)),
        eccentricity=None if s.get('eccentricity_mm') is None else float(s['eccentricity_mm']) * mm,
        operating_rpm=float(s.get('operating_rpm', 3600.0)),
        include_shear_flexibility=bool(s.get('include_shear_flexibility', True)),
    )
    rpm_max = None if args.get('rpm_max') is None else float(args['rpm_max'])
    res = analyze_rotordynamics(
        spec,
        rpm_max=rpm_max,
        n_points=int(args.get('n_points', 51)),
        min_separation_margin_pct=float(args.get('min_separation_margin_pct', 15.0)),
    )
    return {'ok': True, 'result': res.to_dict()}


def tool_spline_coupling_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.splines_couplings import (
        FlangedCouplingSpec,
        FlexibleCouplingSpec,
        InvoluteSplineSpec,
        analyze_flanged_coupling,
        analyze_flexible_coupling,
        analyze_involute_spline,
    )
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    torque = float(args['torque_nm'])
    opts = args.get('options') or {}
    if mode == 'spline':
        spec = InvoluteSplineSpec(
            module=float(s['module_mm']) * mm,
            z_teeth=int(s['z_teeth']),
            engagement_length=float(s['engagement_length_mm']) * mm,
            pressure_angle_deg=float(s.get('pressure_angle_deg', 30.0)),
            load_distribution_factor=float(s.get('load_distribution_factor', 1.3)),
        )
        res = analyze_involute_spline(
            spec,
            torque,
            allowable_shear_mpa=float(opts.get('allowable_shear_mpa', 120.0)),
            allowable_bearing_mpa=float(opts.get('allowable_bearing_mpa', 40.0)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'flanged':
        spec = FlangedCouplingSpec(
            shaft_diameter=float(s['shaft_diameter_mm']) * mm,
            bolt_circle_diameter=float(s['bolt_circle_diameter_mm']) * mm,
            bolt_diameter=float(s['bolt_diameter_mm']) * mm,
            num_bolts=int(s['num_bolts']),
            flange_thickness=float(s['flange_thickness_mm']) * mm,
            hub_length=float(s['hub_length_mm']) * mm,
            key_width=float(s['key_width_mm']) * mm,
            key_height=float(s['key_height_mm']) * mm,
        )
        res = analyze_flanged_coupling(spec, torque)
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'flexible':
        spec = FlexibleCouplingSpec(
            nominal_torque_nm=float(s['nominal_torque_nm']),
            max_peak_torque_nm=float(s['max_peak_torque_nm']),
            max_angular_misalignment_deg=float(s['max_angular_misalignment_deg']),
            max_parallel_misalignment=float(s['max_parallel_misalignment_mm']) * mm,
            max_rpm=float(s.get('max_rpm', 3600.0)),
            service_factor=float(s.get('service_factor', 1.5)),
        )
        pm = None if opts.get('parallel_misalignment_mm') is None else float(opts['parallel_misalignment_mm']) * mm
        res = analyze_flexible_coupling(
            spec,
            torque,
            operating_rpm=float(opts.get('operating_rpm', 1800.0)),
            peak_torque_nm=None if opts.get('peak_torque_nm') is None else float(opts['peak_torque_nm']),
            angular_misalignment_deg=float(opts.get('angular_misalignment_deg', 0.0)),
            parallel_misalignment=pm,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown spline_coupling mode {mode!r}.'}


def tool_swarf_5axis_cam(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam.swarf_5axis import generate_5axis_swarf_toolpath
    from kenforma.units import mm

    lower = [[float(c) for c in pt] for pt in args['lower_curve_mm']]
    upper = [[float(c) for c in pt] for pt in args['upper_curve_mm']]
    res = generate_5axis_swarf_toolpath(
        lower_curve_mm=lower,
        upper_curve_mm=upper,
        tool_diameter=float(args['tool_diameter_mm']) * mm,
        flute_length=float(args['flute_length_mm']) * mm,
        side=str(args.get('side', 'left')),
        kinematics=str(args.get('kinematics', 'trunnion_AC')),
        feed_mm_min=float(args.get('feed_mm_min', 800.0)),
        spindle_rpm=float(args.get('spindle_rpm', 10000.0)),
    )
    d = res.to_dict()
    if bool(args.get('include_gcode', True)):
        d['gcode'] = res.gcode
    return {'ok': True, 'result': d}


def tool_control_valve_cv(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.compressible_valve import (
        analyze_isentropic_nozzle,
        size_gas_control_valve,
        size_liquid_control_valve,
    )
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    if mode == 'liquid':
        res = size_liquid_control_valve(
            flow_rate_m3_hr=float(s['flow_rate_m3_hr']),
            p1_kpa=float(s['p1_kpa']),
            p2_kpa=float(s['p2_kpa']),
            pv_kpa=float(s['pv_kpa']),
            pc_kpa=float(s.get('pc_kpa', 22064.0)),
            specific_gravity=float(s.get('specific_gravity', 1.0)),
            fl=float(s.get('fl', 0.85)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'gas':
        res = size_gas_control_valve(
            mass_flow_kg_hr=float(s['mass_flow_kg_hr']),
            p1_kpa=float(s['p1_kpa']),
            p2_kpa=float(s['p2_kpa']),
            t1_k=float(s['t1_k']),
            gas=str(s.get('gas', 'air')),
            xt=float(s.get('xt', 0.72)),
            z_factor=float(s.get('z_factor', 1.0)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'nozzle':
        exit_d = None if s.get('exit_diameter_mm') is None else float(s['exit_diameter_mm']) * mm
        res = analyze_isentropic_nozzle(
            throat_diameter=float(s['throat_diameter_mm']) * mm,
            p0_kpa=float(s['p0_kpa']),
            t0_k=float(s['t0_k']),
            p_back_kpa=float(s['p_back_kpa']),
            exit_diameter=exit_d,
            gas=str(s.get('gas', 'air')),
            discharge_coeff=float(s.get('discharge_coeff', 1.0)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown control_valve mode {mode!r}.'}


def tool_random_vibration_psd(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.random_vibration import (
        analyze_miles_sdof,
        analyze_steinberg_3band_fatigue,
        integrate_psd_grms,
    )

    has_m = args.get('miles') is not None
    has_p = args.get('psd_profile') is not None
    has_f = args.get('steinberg_fatigue') is not None
    if not (has_m or has_p or has_f):
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide miles, psd_profile, and/or steinberg_fatigue.'}
    out: dict[str, Any] = {'ok': True}
    if has_p:
        raw_p = args['psd_profile']
        psd = raw_p if isinstance(raw_p, str) else [(float(pt[0]), float(pt[1])) for pt in raw_p]
        out['psd_profile'] = integrate_psd_grms(psd).to_dict()
    if has_m:
        m = args['miles']
        raw_psd = m['psd_or_w0']
        psd_in = (
            float(raw_psd)
            if isinstance(raw_psd, (int, float))
            else (raw_psd if isinstance(raw_psd, str) else [(float(pt[0]), float(pt[1])) for pt in raw_psd])
        )
        out['miles'] = analyze_miles_sdof(float(m['fn_hz']), float(m['q_factor']), psd_in).to_dict()
    if has_f:
        f = args['steinberg_fatigue']
        out['steinberg_fatigue'] = analyze_steinberg_3band_fatigue(
            fn_hz=float(f['fn_hz']),
            sigma_1_mpa=float(f['sigma_1_mpa']),
            duration_hours=float(f['duration_hours']),
            s_ref_mpa=float(f['s_ref_mpa']),
            n_ref_cycles=float(f.get('n_ref_cycles', 1.0e7)),
            basquin_slope_b=float(f.get('basquin_slope_b', 6.4)),
            allowable_damage=float(f.get('allowable_damage', 1.0)),
        ).to_dict()
    return out


def tool_statistical_tolerance_cpk(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.tolerance.statistical_cpk import (
        ToleranceContributor,
        analyze_statistical_stackup,
        optimize_tolerance_allocation,
    )
    from kenforma.units import mm

    raw_c = args.get('contributors')
    if not isinstance(raw_c, list) or not raw_c:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'contributors must be a non-empty list.'}
    contribs = [
        ToleranceContributor(
            name=str(c['name']),
            nominal=float(c['nominal_mm']) * mm,
            plus_tol=float(c['plus_tol_mm']) * mm,
            minus_tol=None if c.get('minus_tol_mm') is None else float(c['minus_tol_mm']) * mm,
            sensitivity=float(c.get('sensitivity', 1.0)),
            distribution=str(c.get('distribution', 'normal')),
            cp_assumed=float(c.get('cp_assumed', 1.0)),
            mean_shift_sigma=float(c.get('mean_shift_sigma', 0.0)),
            cost_a=float(c.get('cost_a', 0.0)),
            cost_b=float(c.get('cost_b', 1.0)),
            cost_k=float(c.get('cost_k', 1.0)),
        )
        for c in raw_c
    ]
    lsl = float(args['lsl_mm']) * mm
    usl = float(args['usl_mm']) * mm
    res = analyze_statistical_stackup(
        contribs, lsl=lsl, usl=usl, n_samples=int(args.get('n_samples', 10000)), seed=int(args.get('seed', 42))
    )
    out: dict[str, Any] = {'ok': True, 'result': res.to_dict()}
    opt_t = args.get('optimize_target_half_tol_mm')
    if opt_t is not None:
        out['allocation'] = optimize_tolerance_allocation(contribs, float(opt_t) * mm, lsl=lsl, usl=usl).to_dict()
    return out


def tools_v9_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for all 6 MCP v9 tools."""
    return {
        'kenforma_rotordynamics_campbell': tool_rotordynamics_campbell,
        'kenforma_spline_coupling_sizing': tool_spline_coupling_sizing,
        'kenforma_swarf_5axis_cam': tool_swarf_5axis_cam,
        'kenforma_control_valve_cv': tool_control_valve_cv,
        'kenforma_random_vibration_psd': tool_random_vibration_psd,
        'kenforma_statistical_tolerance_cpk': tool_statistical_tolerance_cpk,
    }
