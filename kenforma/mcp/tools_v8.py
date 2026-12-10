"""Pure-Python sandboxed MCP v8 engineering & manufacturing tools (Sprint 41 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (44 -> 50 total):
1. ``kenforma_neuber_notch_strain``
2. ``kenforma_torsion_leaf_spring``
3. ``kenforma_forming_die_analysis``
4. ``kenforma_cam_setup_sheet``
5. ``kenforma_pump_system_npsh``
6. ``kenforma_lpbf_process_window``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V8_NAMES = (
    'kenforma_neuber_notch_strain',
    'kenforma_torsion_leaf_spring',
    'kenforma_forming_die_analysis',
    'kenforma_cam_setup_sheet',
    'kenforma_pump_system_npsh',
    'kenforma_lpbf_process_window',
)


def tools_v8_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 41 tools."""
    return [
        {
            'name': 'kenforma_neuber_notch_strain',
            'description': 'Evaluate Ramberg-Osgood elastoplastic stress-strain and/or Neuber/Glinka notch-root plasticity.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'ramberg_osgood': {'type': 'object'},
                    'neuber': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_torsion_leaf_spring',
            'description': 'Design helical torsion springs (Wahl Ki & coil contraction) or semi-elliptic multi-leaf springs.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['torsion', 'leaf']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_forming_die_analysis',
            'description': 'Analyze sheet-metal piercing/blanking press tonnage & die clearance or cylindrical deep-draw LDR.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['punching', 'deep_draw']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_cam_setup_sheet',
            'description': 'Compile a multi-operation CNC setup sheet, deduplicated tool crib, cycle-time & batch cost rollup.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'spec': {'type': 'object'},
                    'operations': {'type': 'array', 'items': {'type': 'object'}},
                    'batch_qty': {'type': 'integer', 'default': 50},
                    'include_markdown': {'type': 'boolean', 'default': True},
                },
                'required': ['spec', 'operations'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_pump_system_npsh',
            'description': 'Solve centrifugal pump/system operating point, optional affinity scaling, power, and NPSH cavitation margin.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'pump': {'type': 'object'},
                    'system': {'type': 'object'},
                    'affinity': {'type': 'object'},
                },
                'required': ['pump', 'system'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_lpbf_process_window',
            'description': 'Evaluate metal LPBF/DMLS volumetric energy density (VED), defect regime, and/or optimal scan speed.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'evaluate': {'type': 'object'},
                    'recommend_speed': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
    ]


def tool_neuber_notch_strain(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.plasticity_neuber import evaluate_ramberg_osgood, solve_neuber_notch

    has_ro = args.get('ramberg_osgood') is not None
    has_nb = args.get('neuber') is not None
    if not has_ro and not has_nb:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide ramberg_osgood and/or neuber.'}
    out: dict[str, Any] = {'ok': True}
    if has_ro:
        r = args['ramberg_osgood']
        out['ramberg_osgood'] = evaluate_ramberg_osgood(
            stress_mpa=float(r['stress_mpa']),
            material=str(r.get('material', 'steel_4140')),
        ).to_dict()
    if has_nb:
        n = args['neuber']
        out['neuber'] = solve_neuber_notch(
            nominal_stress_mpa=float(n['nominal_stress_mpa']),
            kt=float(n['kt']),
            material=str(n.get('material', 'steel_4140')),
            method=str(n.get('method', 'neuber')),
        ).to_dict()
    return out


def tool_torsion_leaf_spring(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.torsion_leaf_springs import design_multi_leaf_spring, design_torsion_spring
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    if mode == 'torsion':
        a1 = None if s.get('arm1_length_mm') is None else float(s['arm1_length_mm']) * mm
        a2 = None if s.get('arm2_length_mm') is None else float(s['arm2_length_mm']) * mm
        res = design_torsion_spring(
            wire_diameter=float(s['wire_diameter_mm']) * mm,
            mean_diameter=float(s['mean_diameter_mm']) * mm,
            active_coils=float(s['active_coils']),
            torque_nm=float(s['torque_nm']),
            elastic_modulus_gpa=float(s.get('elastic_modulus_gpa', 207.0)),
            yield_mpa=float(s.get('yield_mpa', 1200.0)),
            arm1_length=a1,
            arm2_length=a2,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'leaf':
        res = design_multi_leaf_spring(
            span=float(s['span_mm']) * mm,
            leaf_width=float(s['leaf_width_mm']) * mm,
            leaf_thickness=float(s['leaf_thickness_mm']) * mm,
            n_full_leaves=int(s['n_full_leaves']),
            n_graduated_leaves=int(s['n_graduated_leaves']),
            central_load_n=float(s['central_load_n']),
            elastic_modulus_gpa=float(s.get('elastic_modulus_gpa', 207.0)),
            yield_mpa=float(s.get('yield_mpa', 1100.0)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown torsion_leaf_spring mode {mode!r}.'}


def tool_forming_die_analysis(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.sheet_metal.forming_dies import analyze_cylindrical_deep_draw, analyze_punching_operation
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    if mode == 'punching':
        fd = None if s.get('feature_diameter_mm') is None else float(s['feature_diameter_mm']) * mm
        cpct = None if s.get('clearance_pct') is None else float(s['clearance_pct'])
        res = analyze_punching_operation(
            perimeter=float(s['perimeter_mm']) * mm,
            thickness=float(s['thickness_mm']) * mm,
            material=str(s.get('material', 'steel_mild_1018')),
            shear_factor=float(s.get('shear_factor', 0.75)),
            clearance_pct=cpct,
            stripper_factor=float(s.get('stripper_factor', 0.1)),
            operation=str(s.get('operation', 'piercing')),
            feature_diameter=fd,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'deep_draw':
        cr = None if s.get('corner_radius_mm') is None else float(s['corner_radius_mm']) * mm
        res = analyze_cylindrical_deep_draw(
            cup_diameter=float(s['cup_diameter_mm']) * mm,
            cup_height=float(s['cup_height_mm']) * mm,
            thickness=float(s['thickness_mm']) * mm,
            material=str(s.get('material', 'steel_mild_1018')),
            corner_radius=cr,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown forming_die_analysis mode {mode!r}.'}


def tool_cam_setup_sheet(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam.setup_sheet import SetupOperationEntry, SetupSheetSpec, compile_setup_sheet

    sp = args['spec']
    dims = tuple(float(v) for v in sp['stock_dims_mm'])
    spec = SetupSheetSpec(
        part_number=str(sp['part_number']),
        revision=str(sp['revision']),
        stock_dims_mm=dims,
        material=str(sp['material']),
        work_offset=str(sp.get('work_offset', 'G54')),
        machine_rate_usd_per_hr=float(sp.get('machine_rate_usd_per_hr', 95.0)),
        tool_change_time_s=float(sp.get('tool_change_time_s', 8.0)),
        setup_time_min=float(sp.get('setup_time_min', 30.0)),
    )
    ops = [
        SetupOperationEntry(
            op_number=int(op['op_number']),
            name=str(op['name']),
            tool_number=int(op['tool_number']),
            tool_description=str(op['tool_description']),
            spindle_rpm=float(op['spindle_rpm']),
            feed_rate_mm_min=float(op['feed_rate_mm_min']),
            cycle_time_s=float(op['cycle_time_s']),
            coolant=str(op.get('coolant', 'flood')),
            notes=str(op.get('notes', '')),
        )
        for op in args['operations']
    ]
    report = compile_setup_sheet(spec, ops, batch_qty=int(args.get('batch_qty', 50)))
    out: dict[str, Any] = {'ok': True, 'result': report.to_dict()}
    if bool(args.get('include_markdown', True)):
        out['markdown'] = report.to_markdown()
    return out


def tool_pump_system_npsh(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.physics.pump_system_curve import (
        CentrifugalPumpCurve,
        SystemCurveSpec,
        scale_pump_affinity_laws,
        solve_pump_operating_point,
    )

    p = args['pump']
    pump = CentrifugalPumpCurve(
        shutoff_head_m=float(p['shutoff_head_m']),
        head_coeff_k=float(p['head_coeff_k']),
        bep_flow_lpm=float(p['bep_flow_lpm']),
        bep_efficiency=float(p.get('bep_efficiency', 0.78)),
        npshr_at_bep_m=float(p.get('npshr_at_bep_m', 3.0)),
    )
    aff = args.get('affinity')
    if aff is not None:
        pump = scale_pump_affinity_laws(
            pump,
            rpm_ratio=float(aff.get('rpm_ratio', 1.0)),
            impeller_dia_ratio=float(aff.get('impeller_dia_ratio', 1.0)),
        )
    s = args['system']
    system = SystemCurveSpec(
        static_head_m=float(s['static_head_m']),
        friction_coeff_k=float(s['friction_coeff_k']),
        suction_pressure_kpa=float(s.get('suction_pressure_kpa', 101.325)),
        suction_static_head_m=float(s.get('suction_static_head_m', 2.0)),
        suction_loss_m=float(s.get('suction_loss_m', 0.5)),
        vapor_pressure_kpa=float(s.get('vapor_pressure_kpa', 2.34)),
        fluid_density_kg_m3=float(s.get('fluid_density_kg_m3', 998.2)),
    )
    return {'ok': True, 'result': solve_pump_operating_point(pump, system).to_dict()}


def tool_lpbf_process_window(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.additive.lpbf_process_window import evaluate_lpbf_parameters, recommend_lpbf_speed
    from kenforma.units import mm

    has_eval = args.get('evaluate') is not None
    has_rec = args.get('recommend_speed') is not None
    if not has_eval and not has_rec:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide evaluate and/or recommend_speed.'}
    out: dict[str, Any] = {'ok': True}
    if has_eval:
        e = args['evaluate']
        out['evaluate'] = evaluate_lpbf_parameters(
            laser_power_w=float(e['laser_power_w']),
            scan_speed_mm_s=float(e['scan_speed_mm_s']),
            hatch_spacing=float(e['hatch_spacing_mm']) * mm,
            layer_thickness=float(e['layer_thickness_mm']) * mm,
            alloy=str(e.get('alloy', 'ti6al4v')),
        ).to_dict()
    if has_rec:
        r = args['recommend_speed']
        out['recommended_scan_speed_mm_s'] = recommend_lpbf_speed(
            laser_power_w=float(r['laser_power_w']),
            hatch_spacing=float(r['hatch_spacing_mm']) * mm,
            layer_thickness=float(r['layer_thickness_mm']) * mm,
            alloy=str(r.get('alloy', 'ti6al4v')),
        )
    return out


def tools_v8_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for all 6 MCP v8 tools."""
    return {
        'kenforma_neuber_notch_strain': tool_neuber_notch_strain,
        'kenforma_torsion_leaf_spring': tool_torsion_leaf_spring,
        'kenforma_forming_die_analysis': tool_forming_die_analysis,
        'kenforma_cam_setup_sheet': tool_cam_setup_sheet,
        'kenforma_pump_system_npsh': tool_pump_system_npsh,
        'kenforma_lpbf_process_window': tool_lpbf_process_window,
    }
