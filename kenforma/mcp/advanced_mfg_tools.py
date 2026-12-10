"""Pure-Python sandboxed MCP v6 advanced manufacturing & engineering tools (Sprint 33 Track 1).

Exposes 8 deterministic, zero-OCC MCP tools (30 -> 38 total):
1. ``kenforma_topology_optimize``
2. ``kenforma_cam_5axis_indexed``
3. ``kenforma_cam_turning_lathe``
4. ``kenforma_exploded_view``
5. ``kenforma_interference_audit``
6. ``kenforma_sheet_nesting``
7. ``kenforma_weld_sizing``
8. ``kenforma_fracture_lefm``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any

ADVANCED_MFG_TOOL_NAMES = (
    'kenforma_topology_optimize',
    'kenforma_cam_5axis_indexed',
    'kenforma_cam_turning_lathe',
    'kenforma_exploded_view',
    'kenforma_interference_audit',
    'kenforma_sheet_nesting',
    'kenforma_weld_sizing',
    'kenforma_fracture_lefm',
)


def advanced_mfg_tool_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 8 Sprint 33 tools."""
    vec3 = {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}
    return [
        {
            'name': 'kenforma_topology_optimize',
            'description': 'Run 2D SIMP topology optimization (MBB beam, cantilever, or bridge).',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'nx': {'type': 'integer', 'default': 24},
                    'ny': {'type': 'integer', 'default': 8},
                    'volfrac': {'type': 'number', 'default': 0.4},
                    'penal': {'type': 'number', 'default': 3.0},
                    'rmin': {'type': 'number', 'default': 1.5},
                    'max_iter': {'type': 'integer', 'default': 25},
                    'support': {'type': 'string', 'default': 'mbb_beam'},
                    'youngs_modulus_mpa': {'type': 'number', 'default': 1.0},
                    'poisson_ratio': {'type': 'number', 'default': 0.3},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_cam_5axis_indexed',
            'description': 'Solve 3+2 indexed 5-axis workplane orientation (G68.2) and optional facing G-code.',
            'inputSchema': {
                'type': 'object',
                'properties': {'face_normal': vec3, 'config': {'type': 'object'}, 'facing': {'type': 'object'}},
                'required': ['face_normal'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_cam_turning_lathe',
            'description': 'Generate CNC lathe OD turning rough/finish toolpath or multi-pass threading G-code.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['od_turning', 'threading']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_exploded_view',
            'description': 'Generate deterministic assembly auto-explosion steps and evaluate exploded 4x4 poses.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'instance_bboxes_mm': {'type': 'object'},
                    'primary_axis': vec3,
                    'gap_mm': {'type': 'number', 'default': 20.0},
                    'progress': {'type': 'number', 'default': 1.0},
                    'base_transforms': {'type': 'object'},
                    'steps': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['instance_bboxes_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_interference_audit',
            'description': 'Audit pairwise assembly interferences, contacts, and minimum clearances.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'bboxes_mm': {'type': 'object'},
                    'min_required_clearance_mm': {'type': 'number', 'default': 0.0},
                    'contact_tol_mm': {'type': 'number', 'default': 0.001},
                },
                'required': ['bboxes_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_sheet_nesting',
            'description': 'Pack rectangular sheet-metal flat patterns onto stock with kerf, margin, and 90-deg rotation.',
            'inputSchema': {
                'type': 'object',
                'properties': {'parts': {'type': 'array', 'items': {'type': 'object'}}, 'stock': {'type': 'object'}},
                'required': ['parts', 'stock'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_weld_sizing',
            'description': 'Analyze AWS D1.1 fillet weld throat stress or eccentric 2D weld-group torsion.',
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['fillet', 'eccentric_group']},
                    'spec': {'type': 'object'},
                },
                'required': ['mode', 'spec'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_fracture_lefm',
            'description': 'Compute LEFM Mode-I stress intensity factor K_I and/or Paris-law crack growth life.',
            'inputSchema': {
                'type': 'object',
                'properties': {'sif': {'type': 'object'}, 'paris': {'type': 'object'}},
                'additionalProperties': False,
            },
        },
    ]


def tool_topology_optimize(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.topology_opt import TopologyOptSpec, run_simp_topology_opt

    spec = TopologyOptSpec(
        nx=int(args.get('nx', 24)),
        ny=int(args.get('ny', 8)),
        volfrac=float(args.get('volfrac', 0.4)),
        penal=float(args.get('penal', 3.0)),
        rmin=float(args.get('rmin', 1.5)),
        max_iter=int(args.get('max_iter', 25)),
        support=str(args.get('support', 'mbb_beam')),
        youngs_modulus_mpa=float(args.get('youngs_modulus_mpa', 1.0)),
        poisson_ratio=float(args.get('poisson_ratio', 0.3)),
    )
    return {'ok': True, 'result': run_simp_topology_opt(spec).to_dict()}


def tool_cam_5axis_indexed(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam.indexed_5axis import (
        CuttingParams,
        EndMillTool,
        RotaryHeadConfig,
        generate_3plus2_facing_gcode,
        solve_3plus2_orientation,
    )
    from kenforma.units import mm

    normal = [float(v) for v in args['face_normal']]
    cfg_raw = args.get('config')
    cfg = None
    if cfg_raw is not None:
        cfg = RotaryHeadConfig(
            kinematics=str(cfg_raw.get('kinematics', 'trunnion_AC')),
            tilt_min_deg=float(cfg_raw.get('tilt_min_deg', -120.0)),
            tilt_max_deg=float(cfg_raw.get('tilt_max_deg', 120.0)),
            rotary_min_deg=float(cfg_raw.get('rotary_min_deg', -360.0)),
            rotary_max_deg=float(cfg_raw.get('rotary_max_deg', 360.0)),
        )
    out: dict[str, Any] = {'ok': True, 'workplane': solve_3plus2_orientation(normal, config=cfg).to_dict()}
    facing = args.get('facing')
    if facing is not None:
        t_raw, p_raw = facing['tool'], facing['params']
        tool = EndMillTool(
            tool_type=str(t_raw.get('tool_type', 'flat')),
            diameter=float(t_raw['diameter_mm']) * mm,
            flute_length=float(t_raw.get('flute_length_mm', 25.0)) * mm,
            flutes=int(t_raw.get('flutes', 4)),
            corner_radius=None if t_raw.get('corner_radius_mm') is None else float(t_raw['corner_radius_mm']) * mm,
            tool_number=int(t_raw.get('tool_number', 1)),
        )
        params = CuttingParams(
            spindle_rpm=float(p_raw['spindle_rpm']),
            feed_rate_mm_min=float(p_raw['feed_rate_mm_min']),
            plunge_rate_mm_min=float(p_raw.get('plunge_rate_mm_min', 200.0)),
            stepdown=float(p_raw['stepdown_mm']) * mm,
            stepover_ratio=float(p_raw.get('stepover_ratio', 0.6)),
            clearance_z=float(p_raw.get('clearance_z_mm', 5.0)) * mm,
            stock_to_leave=float(p_raw.get('stock_to_leave_mm', 0.0)) * mm,
            rapid_rate_mm_min=float(p_raw.get('rapid_rate_mm_min', 5000.0)),
        )
        op = generate_3plus2_facing_gcode(
            face_normal=normal,
            stock_x=float(facing['stock_x_mm']) * mm,
            stock_y=float(facing['stock_y_mm']) * mm,
            top_z=float(facing['top_z_mm']) * mm,
            target_z=float(facing['target_z_mm']) * mm,
            tool=tool,
            params=params,
            config=cfg,
            work_offset=str(facing.get('work_offset', 'G54')),
            program_number=int(facing.get('program_number', 5001)),
        )
        facing_dict = op.to_dict()
        facing_dict['gcode'] = op.gcode
        out['facing'] = facing_dict
    return out


def tool_cam_turning_lathe(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam.turning_lathe import (
        LatheCuttingParams,
        LatheTool,
        generate_lathe_threading_gcode,
        generate_od_turning_toolpath,
    )
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    if mode == 'od_turning':
        t_raw, p_raw = s['tool'], s['params']
        tool = LatheTool(
            kind=str(t_raw.get('kind', 'od_rough')),
            nose_radius=float(t_raw.get('nose_radius_mm', 0.8)) * mm,
            tool_number=int(t_raw.get('tool_number', 1)),
        )
        params = LatheCuttingParams(
            spindle_rpm=float(p_raw['spindle_rpm']),
            feed_mm_per_rev=float(p_raw['feed_mm_per_rev']),
            depth_of_cut=float(p_raw['depth_of_cut_mm']) * mm,
            finish_allowance=float(p_raw.get('finish_allowance_mm', 0.25)) * mm,
            clearance_x=float(p_raw.get('clearance_x_mm', 2.0)) * mm,
            clearance_z=float(p_raw.get('clearance_z_mm', 2.0)) * mm,
        )
        res = generate_od_turning_toolpath(
            profile_xz_mm=[(float(pt[0]), float(pt[1])) for pt in s['profile_xz_mm']],
            stock_diameter=float(s['stock_diameter_mm']) * mm,
            tool=tool,
            params=params,
            program_number=int(s.get('program_number', 6001)),
        )
        d = res.to_dict()
        d['gcode'] = res.gcode
        return {'ok': True, 'mode': mode, 'result': d}
    if mode == 'threading':
        res = generate_lathe_threading_gcode(
            major_diameter=float(s['major_diameter_mm']) * mm,
            pitch=float(s['pitch_mm']) * mm,
            thread_length=float(s['thread_length_mm']) * mm,
            z_start=float(s.get('z_start_mm', 0.0)) * mm,
            passes=int(s.get('passes', 6)),
            spindle_rpm=float(s.get('spindle_rpm', 800.0)),
            program_number=int(s.get('program_number', 6002)),
            tool_number=int(s.get('tool_number', 2)),
        )
        d = res.to_dict()
        d['gcode'] = res.gcode
        return {'ok': True, 'mode': mode, 'result': d}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown turning_lathe mode {mode!r}.'}


def tool_exploded_view(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np
    from kenforma.assembly.exploded_view import ExplodeStep, evaluate_exploded_poses, generate_auto_explosion
    from kenforma.units import mm

    raw_bboxes = args['instance_bboxes_mm']
    if not isinstance(raw_bboxes, dict) or not raw_bboxes:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'instance_bboxes_mm must be a non-empty object.'}
    bboxes = {str(k): ([float(v) for v in bb[0]], [float(v) for v in bb[1]]) for k, bb in raw_bboxes.items()}
    raw_steps = args.get('steps')
    if raw_steps is not None:
        steps = tuple(
            ExplodeStep(
                instance_names=tuple(str(n) for n in st['instance_names']),
                direction=tuple(float(c) for c in st['direction']),
                distance=float(st['distance_mm']) * mm,
                order=int(st.get('order', idx)),
            )
            for idx, st in enumerate(raw_steps)
        )
    else:
        axis = tuple(float(c) for c in args.get('primary_axis', (0.0, 0.0, 1.0)))
        steps = generate_auto_explosion(bboxes, primary_axis=axis, gap_mm=float(args.get('gap_mm', 20.0)))

    raw_base = args.get('base_transforms')
    base_tf = (
        {str(k): np.asarray(v, dtype=float) for k, v in raw_base.items()}
        if raw_base is not None
        else {k: np.eye(4, dtype=float) for k in bboxes}
    )
    res = evaluate_exploded_poses(
        base_transforms=base_tf,
        steps=steps,
        progress=float(args.get('progress', 1.0)),
        instance_bboxes_mm=bboxes,
    )
    return {'ok': True, 'steps': [s.to_dict() for s in steps], 'result': res.to_dict()}


def tool_interference_audit(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.interference_audit import audit_assembly_clearances

    raw_bboxes = args['bboxes_mm']
    if not isinstance(raw_bboxes, dict) or len(raw_bboxes) < 2:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'bboxes_mm must contain at least 2 parts.'}
    bboxes = {str(k): ([float(v) for v in bb[0]], [float(v) for v in bb[1]]) for k, bb in raw_bboxes.items()}
    res = audit_assembly_clearances(
        bboxes_mm=bboxes,
        min_required_clearance_mm=float(args.get('min_required_clearance_mm', 0.0)),
        contact_tol_mm=float(args.get('contact_tol_mm', 0.001)),
    )
    return {'ok': True, 'result': res.to_dict()}


def tool_sheet_nesting(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.sheet_metal.nesting_2d import NestPart, SheetStock, nest_flat_patterns
    from kenforma.units import mm

    raw_parts = args.get('parts')
    if not isinstance(raw_parts, list) or not raw_parts:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'parts must be a non-empty list.'}
    parts = [
        NestPart(
            part_id=str(p['part_id']),
            width=float(p['width_mm']) * mm,
            height=float(p['height_mm']) * mm,
            quantity=int(p.get('quantity', 1)),
            allow_rotate_90=bool(p.get('allow_rotate_90', True)),
        )
        for p in raw_parts
    ]
    st = args['stock']
    stock = SheetStock(
        width=float(st['width_mm']) * mm,
        height=float(st['height_mm']) * mm,
        kerf=float(st.get('kerf_mm', 0.2)) * mm,
        margin=float(st.get('margin_mm', 5.0)) * mm,
    )
    return {'ok': True, 'result': nest_flat_patterns(parts, stock).to_dict()}


def tool_weld_sizing(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.toolbox.weld_sizing import WeldSegment2D, analyze_eccentric_weld_group, analyze_fillet_weld
    from kenforma.units import mm

    mode = str(args['mode']).strip().lower()
    s = args['spec']
    if mode == 'fillet':
        res = analyze_fillet_weld(
            leg_size=float(s['leg_size_mm']) * mm,
            weld_length=float(s['weld_length_mm']) * mm,
            shear_load_n=float(s['shear_load_n']),
            axial_load_n=float(s.get('axial_load_n', 0.0)),
            bending_moment_nm=float(s.get('bending_moment_nm', 0.0)),
            electrode=str(s.get('electrode', 'E70XX')),
            double_sided=bool(s.get('double_sided', False)),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    if mode == 'eccentric_group':
        segments = [
            WeldSegment2D(float(g['x1_mm']), float(g['y1_mm']), float(g['x2_mm']), float(g['y2_mm']))
            for g in s['segments']
        ]
        res = analyze_eccentric_weld_group(
            segments=segments,
            leg_size=float(s['leg_size_mm']) * mm,
            load_xy_n=(float(s['load_xy_n'][0]), float(s['load_xy_n'][1])),
            load_point_xy_mm=(float(s['load_point_xy_mm'][0]), float(s['load_point_xy_mm'][1])),
            electrode=str(s.get('electrode', 'E70XX')),
        )
        return {'ok': True, 'mode': mode, 'result': res.to_dict()}
    return {'ok': False, 'error_type': 'ValueError', 'error': f'Unknown weld_sizing mode {mode!r}.'}


def tool_fracture_lefm(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.fracture_mechanics import compute_stress_intensity_factor, integrate_paris_crack_growth
    from kenforma.units import mm

    has_sif, has_paris = args.get('sif') is not None, args.get('paris') is not None
    if not has_sif and not has_paris:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'Provide sif and/or paris.'}
    out: dict[str, Any] = {'ok': True}
    if has_sif:
        s = args['sif']
        out['sif'] = compute_stress_intensity_factor(
            stress_mpa=float(s['stress_mpa']),
            crack_length=float(s['crack_length_mm']) * mm,
            plate_width=float(s['plate_width_mm']) * mm,
            geometry=str(s.get('geometry', 'edge_crack')),
            material=str(s.get('material', 'steel_4340')),
        ).to_dict()
    if has_paris:
        p = args['paris']
        out['paris'] = integrate_paris_crack_growth(
            initial_crack=float(p['initial_crack_mm']) * mm,
            final_crack=float(p['final_crack_mm']) * mm,
            delta_stress_mpa=float(p['delta_stress_mpa']),
            plate_width=float(p['plate_width_mm']) * mm,
            geometry=str(p.get('geometry', 'edge_crack')),
            material=str(p.get('material', 'steel_4340')),
            steps=int(p.get('steps', 200)),
        ).to_dict()
    return out
