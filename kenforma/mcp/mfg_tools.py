"""Pure-Python sandboxed MCP manufacturing tools (Sprint 17 Track 3).

Exposes three deterministic, zero-OCC MCP tools to external AI agents:
1. ``kenforma_mold_draft_audit`` — runs ``analyze_draft``, optional
   ``extract_parting_line``, and optional ``compute_tooling_split``
2. ``kenforma_generate_cam_toolpath`` — runs ``facing`` / ``contour`` /
   ``pocket`` CAM generators, ``compute_cycle_time_s``, ``verify_gouge_free``,
   and ``emit_gcode``
3. ``kenforma_closed_loop_dfm_to_cam`` — workspace-jailed end-to-end tool
   enforcing ``WorkspaceJail`` and ``allow_itar=False``: runs pure-Python DFM
   audit on a ``.kenforma`` file and generates a facing + contour CAM readiness
   & ISO G-code preview payload.

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any

MFG_TOOL_NAMES = (
    'kenforma_mold_draft_audit',
    'kenforma_generate_cam_toolpath',
    'kenforma_closed_loop_dfm_to_cam',
)


def mfg_tool_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 3 Sprint 17 manufacturing tools."""
    return [
        {
            'name': 'kenforma_mold_draft_audit',
            'description': (
                'Analyze mold draft angles, detect undercuts, optionally extract '
                'parting line loops, and optionally compute core/cavity tooling split.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'faces': {'type': 'array', 'items': {'type': 'object'}},
                    'edges': {'type': 'array', 'items': {'type': 'object'}},
                    'pull_direction': {'type': 'array', 'items': {'type': 'number'}},
                    'min_draft_deg': {'type': 'number', 'default': 1.0},
                    'split': {'type': 'object'},
                },
                'required': ['faces'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_generate_cam_toolpath',
            'description': (
                'Generate a 2.5D/3-axis CAM toolpath (facing, contour, or pocket), '
                'compute cycle time, verify gouge-free cutting, and emit ISO G-code.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'operation': {'type': 'string', 'enum': ['facing', 'contour', 'pocket']},
                    'geometry': {'type': 'object'},
                    'tool': {'type': 'object'},
                    'params': {'type': 'object'},
                    'program_number': {'type': 'integer', 'default': 1001},
                    'units': {'type': 'string', 'enum': ['mm', 'inch'], 'default': 'mm'},
                },
                'required': ['operation', 'geometry', 'tool', 'params'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_closed_loop_dfm_to_cam',
            'description': (
                'Workspace-jailed end-to-end pure-Python DFM audit + stock facing/contour '
                'CAM readiness & ISO G-code preview (enforces WorkspaceJail & allow_itar=False).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string', 'description': 'Workspace-relative .kenforma path.'},
                    'tool_diameter_mm': {'type': 'number', 'default': 6.0},
                    'stock_allowance_mm': {'type': 'number', 'default': 2.0},
                    'spindle_rpm': {'type': 'number', 'default': 10000.0},
                    'feed_rate_mm_min': {'type': 'number', 'default': 800.0},
                    'min_wall_mm': {'type': 'number', 'default': 1.0},
                    'min_fillet_mm': {'type': 'number', 'default': 0.5},
                    'units': {'type': 'string', 'enum': ['mm', 'inch'], 'default': 'mm'},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
    ]


# ---------------------------------------------------------------------------
# 1. kenforma_mold_draft_audit
# ---------------------------------------------------------------------------


def tool_mold_draft_audit(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.mold import (
        MoldEdge,
        MoldFace,
        analyze_draft,
        compute_tooling_split,
        extract_parting_line,
    )
    from kenforma.units import degree, mm

    raw_faces = args.get('faces')
    if not isinstance(raw_faces, list) or not raw_faces:
        return {'ok': False, 'error_type': 'ValueError', 'error': 'faces must be a non-empty list.'}

    pull = tuple(float(v) for v in (args.get('pull_direction') or (0.0, 0.0, 1.0)))
    min_draft = float(args.get('min_draft_deg', 1.0)) * degree

    mold_faces = [
        MoldFace(
            face_id=str(f['face_id']),
            normals=f['normals'],
            area_mm2=float(f.get('area_mm2', 0.0)),
        )
        for f in raw_faces
    ]
    draft_res = analyze_draft(mold_faces, pull, min_draft_angle=min_draft)

    out: dict[str, Any] = {
        'ok': True,
        'has_undercuts': draft_res.has_undercuts,
        'draft': draft_res.to_dict(),
    }

    raw_edges = args.get('edges')
    if raw_edges:
        mold_edges = [
            MoldEdge(
                edge_id=str(e['edge_id']),
                face_a=str(e['face_a']),
                face_b=str(e['face_b']),
                start=tuple(float(v) for v in e['start_mm']),
                end=tuple(float(v) for v in e['end_mm']),
            )
            for e in raw_edges
        ]
        parting_res = extract_parting_line(mold_faces, mold_edges, pull, min_draft_angle=min_draft)
        out['parting_line'] = parting_res.to_dict()

    split_cfg = args.get('split')
    if isinstance(split_cfg, dict):
        bmin = tuple(float(v) * mm for v in split_cfg['bounds_min_mm'])
        bmax = tuple(float(v) * mm for v in split_cfg['bounds_max_mm'])
        lat_raw = split_cfg.get('lateral_margin_mm')
        split_res = compute_tooling_split(
            bmin,
            bmax,
            float(split_cfg['parting_z_mm']) * mm,
            float(split_cfg['core_margin_mm']) * mm,
            float(split_cfg['cavity_margin_mm']) * mm,
            pull_direction=pull,
            lateral_margin=None if lat_raw is None else float(lat_raw) * mm,
        )
        out['tooling_split'] = split_res.to_dict()

    return out


# ---------------------------------------------------------------------------
# 2. kenforma_generate_cam_toolpath
# ---------------------------------------------------------------------------


def _build_cam_tool_and_params(tool_cfg: dict[str, Any], params_cfg: dict[str, Any]):
    from kenforma.cam import CuttingParams, EndMillTool
    from kenforma.units import mm

    cr = tool_cfg.get('corner_radius_mm')
    tool = EndMillTool(
        tool_type=str(tool_cfg.get('tool_type', 'flat')),
        diameter=float(tool_cfg['diameter_mm']) * mm,
        flute_length=float(tool_cfg.get('flute_length_mm', 20.0)) * mm,
        flutes=int(tool_cfg.get('flutes', 2)),
        corner_radius=None if cr is None else float(cr) * mm,
        tool_number=int(tool_cfg.get('tool_number', 1)),
    )
    params = CuttingParams(
        spindle_rpm=float(params_cfg.get('spindle_rpm', 10000.0)),
        feed_rate_mm_min=float(params_cfg.get('feed_rate_mm_min', 800.0)),
        plunge_rate_mm_min=float(params_cfg.get('plunge_rate_mm_min', 250.0)),
        stepdown=float(params_cfg.get('stepdown_mm', 2.0)) * mm,
        stepover_ratio=float(params_cfg.get('stepover_ratio', 0.5)),
        clearance_z=float(params_cfg.get('clearance_z_mm', 5.0)) * mm,
        stock_to_leave=float(params_cfg.get('stock_to_leave_mm', 0.0)) * mm,
        rapid_rate_mm_min=float(params_cfg.get('rapid_rate_mm_min', 5000.0)),
    )
    return tool, params


def tool_generate_cam_toolpath(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam import (
        compute_cycle_time_s,
        emit_gcode,
        generate_contour_toolpath,
        generate_facing_toolpath,
        generate_pocket_toolpath,
        verify_gouge_free,
    )
    from kenforma.units import mm

    op_kind = str(args['operation']).lower()
    geom = args['geometry']
    tool, params = _build_cam_tool_and_params(args['tool'], args['params'])
    top_z = float(geom.get('top_z_mm', 0.0)) * mm
    target_z = float(geom['target_z_mm']) * mm

    if op_kind == 'facing':
        op = generate_facing_toolpath(
            float(geom['stock_x_mm']) * mm,
            float(geom['stock_y_mm']) * mm,
            top_z,
            target_z,
            tool,
            params,
        )
    elif op_kind == 'contour':
        poly = [(float(pt[0]) * mm, float(pt[1]) * mm) for pt in geom['polygon_xy_mm']]
        op = generate_contour_toolpath(
            poly,
            top_z,
            target_z,
            tool,
            params,
            side=str(geom.get('side', 'outside')),
        )
    elif op_kind == 'pocket':
        rmin = (float(geom['rect_min_xy_mm'][0]) * mm, float(geom['rect_min_xy_mm'][1]) * mm)
        rmax = (float(geom['rect_max_xy_mm'][0]) * mm, float(geom['rect_max_xy_mm'][1]) * mm)
        op = generate_pocket_toolpath(rmin, rmax, top_z, target_z, tool, params)
    else:
        raise ValueError(f'Unsupported CAM operation {op_kind!r}; expected facing, contour, or pocket.')

    cycle_s = compute_cycle_time_s(op)
    gouge_free = verify_gouge_free(op, target_z)
    gcode = emit_gcode(
        op,
        program_number=int(args.get('program_number', 1001)),
        units=str(args.get('units', 'mm')),
    )
    return {
        'ok': True,
        'operation': op_kind,
        'n_moves': len(op.moves),
        'cycle_time_s': round(cycle_s, 4),
        'gouge_free': bool(gouge_free),
        'units': str(args.get('units', 'mm')),
        'gcode_lines': len(gcode.splitlines()),
        'gcode': gcode,
    }


# ---------------------------------------------------------------------------
# 3. kenforma_closed_loop_dfm_to_cam (WorkspaceJail + allow_itar=False)
# ---------------------------------------------------------------------------


def tool_closed_loop_dfm_to_cam(server: Any, args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.cam import (
        CuttingParams,
        EndMillTool,
        compute_cycle_time_s,
        emit_gcode,
        generate_contour_toolpath,
        generate_facing_toolpath,
        verify_gouge_free,
    )
    from kenforma.mcp.parity_tools import tool_dfm_audit
    from kenforma.units import mm

    dfm = tool_dfm_audit(
        server,
        {
            'path': args['path'],
            'min_wall_mm': float(args.get('min_wall_mm', 1.0)),
            'min_fillet_mm': float(args.get('min_fillet_mm', 0.5)),
        },
    )
    if not dfm.get('ok'):
        return dfm

    bbox_sorted = dfm['summary']['bbox_mm']
    # Use part envelope (width x depth x height) + stock allowance for stock facing & perimeter contour
    part_h = max(1.0, float(bbox_sorted[0]))
    part_w = max(5.0, float(bbox_sorted[1]))
    part_l = max(5.0, float(bbox_sorted[2]))
    allowance = max(0.5, float(args.get('stock_allowance_mm', 2.0)))
    stock_x = part_l + 2.0 * allowance
    stock_y = part_w + 2.0 * allowance

    tool_d = float(args.get('tool_diameter_mm', 6.0))
    tool = EndMillTool('flat', tool_d * mm, max(12.0, part_h + 4.0) * mm, flutes=3)
    params = CuttingParams(
        spindle_rpm=float(args.get('spindle_rpm', 10000.0)),
        feed_rate_mm_min=float(args.get('feed_rate_mm_min', 800.0)),
        plunge_rate_mm_min=250.0,
        stepdown=min(2.0, max(0.5, part_h * 0.25)) * mm,
        stepover_ratio=0.5,
        clearance_z=(part_h + allowance + 5.0) * mm,
    )

    face_op = generate_facing_toolpath(
        stock_x * mm, stock_y * mm, (part_h + allowance) * mm, part_h * mm, tool, params
    )
    poly = [
        (allowance * mm, allowance * mm),
        ((allowance + part_l) * mm, allowance * mm),
        ((allowance + part_l) * mm, (allowance + part_w) * mm),
        (allowance * mm, (allowance + part_w) * mm),
    ]
    contour_op = generate_contour_toolpath(
        poly, part_h * mm, 0.0 * mm, tool, params, side='outside'
    )

    units = str(args.get('units', 'mm'))
    gcode = emit_gcode([face_op, contour_op], program_number=2001, units=units)
    total_cycle_s = compute_cycle_time_s(face_op) + compute_cycle_time_s(contour_op)
    gouge_free = verify_gouge_free(face_op, part_h * mm) and verify_gouge_free(contour_op, 0.0 * mm)

    return {
        'ok': True,
        'path': dfm['path'],
        'dfm_passed': bool(dfm['passed']),
        'dfm_n_issues': int(dfm['n_issues']),
        'dfm_issues': dfm['issues'],
        'cam_ready': bool(dfm['passed'] and gouge_free),
        'stock_mm': [round(stock_x, 3), round(stock_y, 3), round(part_h + allowance, 3)],
        'operations': ['facing', 'contour'],
        'total_cycle_time_s': round(total_cycle_s, 4),
        'gouge_free': bool(gouge_free),
        'gcode_lines': len(gcode.splitlines()),
        'gcode_preview': '\n'.join(gcode.splitlines()[:25]),
    }
