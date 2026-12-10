"""Pure-Python sandboxed MCP v7 extended engineering & manufacturing tools (Sprint 37 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (38 -> 44 total):
1. ``kenforma_hertz_contact``
2. ``kenforma_orifice_and_prv``
3. ``kenforma_cam_2d_profile_cut``
4. ``kenforma_shaft_fatigue_sizing``
5. ``kenforma_am_build_plate``
6. ``kenforma_plm_bom_diff``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any

EXTENDED_ENG_TOOL_NAMES = (
    'kenforma_hertz_contact',
    'kenforma_orifice_and_prv',
    'kenforma_cam_2d_profile_cut',
    'kenforma_shaft_fatigue_sizing',
    'kenforma_am_build_plate',
    'kenforma_plm_bom_diff',
)


def extended_eng_tool_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 37 tools."""
    return [
        {
            'name': 'kenforma_hertz_contact',
            'description': 'Analyze Hertzian spherical point contact or cylindrical line contact stress & deflection.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['sphere', 'cylinder']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_orifice_and_prv',
            'description': 'Analyze ISO 5167 orifice flow meters or size API 520/526 pressure relief valves.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['orifice', 'prv']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_cam_2d_profile_cut',
            'description': 'Generate kerf-compensated 2D laser, waterjet, or wire-EDM contour toolpath and ISO G-code.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'polygon_xy_mm': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}}},
                    'params': {'type': 'object'},
                    'cut_side': {'type': 'string', 'enum': ['outside', 'inside'], 'default': 'outside'},
                    'program_number': {'type': 'integer', 'default': 7001},
                },
                'required': ['polygon_xy_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_shaft_fatigue_sizing',
            'description': 'Size a rotating transmission shaft under combined bending/torsion using DE-Goodman fatigue & Langer yield.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'loads': {'type': 'object'},
                    'material': {'type': 'string', 'default': 'steel_4140'},
                    'design_safety_factor': {'type': 'number', 'default': 2.0},
                    'candidate_diameter_mm': {'type': ['number', 'null']},
                    'shaft_length_mm': {'type': ['number', 'null']},
                },
                'required': ['loads'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_am_build_plate',
            'description': 'Pack additive-manufacturing parts onto printer build plates and estimate mass, time, and material cost.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'parts': {'type': 'array', 'items': {'type': 'object'}},
                    'printer': {'type': 'object'},
                },
                'required': ['parts', 'printer'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_plm_bom_diff',
            'description': 'Flatten a multi-level BOM with cost/mass rollup and/or compute an ECO structural diff between two BOMs.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'flatten': {'type': 'object'},
                    'diff': {'type': 'object'},
                },
                'additionalProperties': False,
            },
        },
    ]


def tool_hertz_contact(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.hertz_contact import analyze_cylinder_contact, analyze_sphere_contact
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    r2 = None if s.get('radius_2_mm') is None else float(s['radius_2_mm']) * mm
    allow = None if s.get('allowable_contact_mpa') is None else float(s['allowable_contact_mpa'])
    if mode == 'sphere':
        res = analyze_sphere_contact(
            radius_1=float(s['radius_1_mm']) * mm,
            radius_2=r2,
            load_n=float(s['load_n']),
            e1_gpa=float(s.get('e1_gpa', 207.0)),
            nu1=float(s.get('nu1', 0.3)),
            e2_gpa=float(s.get('e2_gpa', 207.0)),
            nu2=float(s.get('nu2', 0.3)),
            allowable_contact_mpa=allow,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'cylinder':
        res = analyze_cylinder_contact(
            radius_1=float(s['radius_1_mm']) * mm,
            radius_2=r2,
            contact_length=float(s['contact_length_mm']) * mm,
            load_n=float(s['load_n']),
            e1_gpa=float(s.get('e1_gpa', 207.0)),
            nu1=float(s.get('nu1', 0.3)),
            e2_gpa=float(s.get('e2_gpa', 207.0)),
            nu2=float(s.get('nu2', 0.3)),
            allowable_contact_mpa=allow,
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown hertz_contact mode {mode!r}.'}


def tool_orifice_and_prv(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.routing.orifice_valves import analyze_orifice_meter, size_pressure_relief_valve
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    if mode == 'orifice':
        res = analyze_orifice_meter(
            pipe_diameter=float(s['pipe_diameter_mm']) * mm,
            orifice_diameter=float(s['orifice_diameter_mm']) * mm,
            pressure_drop_kpa=float(s['pressure_drop_kpa']),
            fluid=str(s.get('fluid', 'water_20c')),
            discharge_coeff=float(s.get('discharge_coeff', 0.61)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'prv':
        res = size_pressure_relief_valve(
            set_pressure_kpa=float(s['set_pressure_kpa']),
            back_pressure_kpa=float(s['back_pressure_kpa']),
            required_flow_lpm=float(s['required_flow_lpm']),
            fluid=str(s.get('fluid', 'water_20c')),
            kd=float(s.get('kd', 0.65)),
            overpressure_pct=float(s.get('overpressure_pct', 10.0)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown orifice_and_prv mode {mode!r}.'}


def tool_cam_2d_profile_cut(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam.profile_2d_cutting import ProfileCutParams, generate_2d_profile_cut
    from kenforma.units import mm

    p_raw = args.get('params') or {}
    params = ProfileCutParams(
        process=str(p_raw.get('process', 'laser')),
        kerf_width=float(p_raw.get('kerf_width_mm', 0.2)) * mm,
        feed_rate_mm_min=float(p_raw.get('feed_rate_mm_min', 1500.0)),
        lead_in_length=float(p_raw.get('lead_in_length_mm', 3.0)) * mm,
        pierce_dwell_s=float(p_raw.get('pierce_dwell_s', 0.3)),
    )
    poly = [(float(pt[0]), float(pt[1])) for pt in args['polygon_xy_mm']]
    res = generate_2d_profile_cut(
        polygon_xy_mm=poly,
        params=params,
        cut_side=str(args.get('cut_side', 'outside')),
        program_number=int(args.get('program_number', 7001)),
    )
    d = res.to_dict()
    d['gcode'] = res.gcode
    return {'ok': True, 'result': d}


def tool_shaft_fatigue_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.shaft_design import ShaftLoadSpec, size_transmission_shaft
    from kenforma.units import mm

    ld = args['loads']
    loads = ShaftLoadSpec(
        bending_moment_amp_nm=float(ld['bending_moment_amp_nm']),
        bending_moment_mean_nm=float(ld.get('bending_moment_mean_nm', 0.0)),
        torque_amp_nm=float(ld.get('torque_amp_nm', 0.0)),
        torque_mean_nm=float(ld.get('torque_mean_nm', 0.0)),
        kf=float(ld.get('kf', 1.0)),
        kfs=float(ld.get('kfs', 1.0)),
    )
    cand = None if args.get('candidate_diameter_mm') is None else float(args['candidate_diameter_mm']) * mm
    slen = None if args.get('shaft_length_mm') is None else float(args['shaft_length_mm']) * mm
    res = size_transmission_shaft(
        loads=loads,
        material=str(args.get('material', 'steel_4140')),
        design_safety_factor=float(args.get('design_safety_factor', 2.0)),
        candidate_diameter=cand,
        shaft_length=slen,
    )
    return {'ok': True, 'result': res.to_dict()}


def tool_am_build_plate(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.additive.build_plate import BuildPlatePart, PrinterBuildVolume, pack_build_plate
    from kenforma.units import mm

    raw_parts = args.get('parts')
    if not isinstance(raw_parts, list) or not raw_parts:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'parts must be a non-empty list.'}
    parts = [
        BuildPlatePart(
            part_id=str(p['part_id']),
            bbox_x=float(p['bbox_x_mm']) * mm,
            bbox_y=float(p['bbox_y_mm']) * mm,
            bbox_z=float(p['bbox_z_mm']) * mm,
            volume_cm3=float(p['volume_cm3']),
            support_volume_cm3=float(p.get('support_volume_cm3', 0.0)),
            quantity=int(p.get('quantity', 1)),
            allow_rotate_90=bool(p.get('allow_rotate_90', True)),
        )
        for p in raw_parts
    ]
    pr = args['printer']
    printer = PrinterBuildVolume(
        x_size=float(pr['x_size_mm']) * mm,
        y_size=float(pr['y_size_mm']) * mm,
        z_height=float(pr['z_height_mm']) * mm,
        part_spacing=float(pr.get('part_spacing_mm', 5.0)) * mm,
        margin=float(pr.get('margin_mm', 5.0)) * mm,
        process=str(pr.get('process', 'fdm_pla')),
        recoat_time_per_layer_s=float(pr.get('recoat_time_per_layer_s', 4.0)),
    )
    return {'ok': True, 'result': pack_build_plate(parts, printer).to_dict()}


def _parse_bom_node(raw: dict[str, Any]):
    from kenforma.plm.bom_diff import BOMNode

    children = tuple(_parse_bom_node(ch) for ch in raw.get('children', ()))
    return BOMNode(
        part_number=str(raw['part_number']),
        revision=str(raw.get('revision', 'A')),
        name=str(raw['name']),
        qty=int(raw.get('qty', 1)),
        unit_cost_usd=float(raw.get('unit_cost_usd', 0.0)),
        unit_mass_kg=float(raw.get('unit_mass_kg', 0.0)),
        material=str(raw.get('material', '')),
        make_or_buy=str(raw.get('make_or_buy', 'make')),
        children=children,
    )


def tool_plm_bom_diff(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.bom_diff import diff_boms, flatten_bom

    has_flat = args.get('flatten') is not None
    has_diff = args.get('diff') is not None
    if not has_flat and not has_diff:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide flatten and/or diff.'}
    out: dict[str, Any] = {'ok': True}
    if has_flat:
        out['flatten'] = flatten_bom(_parse_bom_node(args['flatten'])).to_dict()
    if has_diff:
        d = args['diff']
        out['diff'] = diff_boms(
            _parse_bom_node(d['old_root']),
            _parse_bom_node(d['new_root']),
            eco_id=str(d.get('eco_id', 'ECO-001')),
            description=str(d.get('description', '')),
        ).to_dict()
    return out
