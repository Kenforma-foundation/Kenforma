"""Pure-Python sandboxed MCP v32 tools (Sprint 140 Track 2).

Exposes 6 deterministic, zero-OCC MCP tools (188 -> 194 total):
1. ``kenforma_lofted_transition_dev``
2. ``kenforma_hole_bend_table_svg``
3. ``kenforma_dxf_cam_export``
4. ``kenforma_constraint_graph_decomp``
5. ``kenforma_delta_state_patch``
6. ``kenforma_req_to_cad_synthesize``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V32_NAMES = (
    'kenforma_lofted_transition_dev',
    'kenforma_hole_bend_table_svg',
    'kenforma_dxf_cam_export',
    'kenforma_constraint_graph_decomp',
    'kenforma_delta_state_patch',
    'kenforma_req_to_cad_synthesize',
)


def tools_v32_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 140 tools."""
    return [
        {
            'name': 'kenforma_lofted_transition_dev',
            'description': (
                'Develop 2D flat-pattern triangulation and press-brake bend lines '
                'for square-to-round or eccentric-oblong sheet-metal transitions.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'base_width_mm': {'type': 'number', 'default': 120.0},
                    'base_depth_mm': {'type': 'number', 'default': 100.0},
                    'top_diameter_mm': {'type': 'number', 'default': 60.0},
                    'top_oblong_straight_mm': {'type': 'number', 'default': 0.0},
                    'height_mm': {'type': 'number', 'default': 90.0},
                    'segments_per_quadrant': {'type': 'integer', 'default': 4},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_hole_bend_table_svg',
            'description': (
                'Auto-tag datum-origin X/Y hole tables (A1..An) and sheet-metal '
                'bend tables (B1..Bn) and render standalone engineering SVG.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'datum_origin_xy_mm': {'type': 'array', 'items': {'type': 'number'}},
                    'holes': {'type': 'array', 'items': {'type': 'object'}},
                    'bends': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['holes'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_dxf_cam_export',
            'description': (
                'Export a production laser/waterjet DXF R2013 flat pattern with '
                'separated CAM layers (CUT_OUTER/CUT_INNER/BEND_UP/BEND_DOWN/ETCH_TEXT).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'outer_points_mm': {'type': 'array', 'items': {'type': 'array'}},
                    'inner_circles': {'type': 'array', 'items': {'type': 'object'}},
                    'bend_lines': {'type': 'array', 'items': {'type': 'object'}},
                    'etch_notes': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['outer_points_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_constraint_graph_decomp',
            'description': (
                'Run Owen/Hoffmann triangle decomposition and rigid-cluster '
                'sequential solver planning on a 2D sketch constraint graph.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'entities': {'type': 'array', 'items': {'type': 'object'}},
                    'constraints': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['entities', 'constraints'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_delta_state_patch',
            'description': (
                'Compute a minimal structural Part IR delta patch, verify forward '
                'application and exact inverse undo with SHA-256 integrity.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'old_state': {'type': 'object'},
                    'new_state': {'type': 'object'},
                },
                'required': ['old_state', 'new_state'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_req_to_cad_synthesize',
            'description': (
                'Synthesize a verified parametric .kenforma part from engineering '
                'requirements (load, span, material, safety factor) with DFM & RFQ.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'part_name': {'type': 'string', 'default': 'SynthBracket'},
                    'load_n': {'type': 'number', 'default': 2000.0},
                    'span_mm': {'type': 'number', 'default': 100.0},
                    'material_key': {'type': 'string', 'default': 'aluminum_6061'},
                    'min_safety_factor': {'type': 'number', 'default': 2.0},
                },
                'additionalProperties': False,
            },
        },
    ]


def _tool_lofted_transition_dev(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.sheet_metal.lofted_transition_dev import (
        LoftedTransitionSpec,
        develop_lofted_transition,
    )

    spec = LoftedTransitionSpec(
        base_width_mm=float(args.get('base_width_mm', 120.0)),
        base_depth_mm=float(args.get('base_depth_mm', 100.0)),
        top_diameter_mm=float(args.get('top_diameter_mm', 60.0)),
        top_oblong_straight_mm=float(args.get('top_oblong_straight_mm', 0.0)),
        height_mm=float(args.get('height_mm', 90.0)),
        segments_per_quadrant=int(args.get('segments_per_quadrant', 4)),
    )
    dev = develop_lofted_transition(spec)
    return {
        'ok': True,
        'total_bend_count': dev.total_bend_count,
        'flat_area_mm2': round(dev.flat_area_mm2, 3),
        'area_conservation_err_pct': round(dev.area_conservation_err_pct, 6),
        'blank_bbox_mm': [round(dev.blank_bbox_mm[0], 3), round(dev.blank_bbox_mm[1], 3)],
        'sha256': dev.sha256,
    }


def _tool_hole_bend_table_svg(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.drawing.hole_bend_table_svg import (
        BendFeatureInput,
        HoleFeatureInput,
        build_hole_and_bend_tables,
    )

    orig = args.get('datum_origin_xy_mm', [0.0, 0.0])
    holes = [
        HoleFeatureInput(
            x_mm=float(h['x_mm']),
            y_mm=float(h['y_mm']),
            diameter_mm=float(h['diameter_mm']),
            depth_label=str(h.get('depth_label', 'THRU')),
        )
        for h in args['holes']
    ]
    bends = [
        BendFeatureInput(
            direction=str(b['direction']),
            angle_deg=float(b['angle_deg']),
            inner_radius_mm=float(b['inner_radius_mm']),
            bend_length_mm=float(b['bend_length_mm']),
        )
        for b in args.get('bends', [])
    ]
    bundle = build_hole_and_bend_tables(holes, bends, datum_origin_xy_mm=(float(orig[0]), float(orig[1])))
    return {
        'ok': True,
        'n_holes': len(bundle.hole_rows),
        'n_bends': len(bundle.bend_rows),
        'hole_tags': [r.tag for r in bundle.hole_rows],
        'bend_tags': [b.tag for b in bundle.bend_rows],
        'svg_bytes': len(bundle.svg_text.encode('utf-8')),
        'sha256': bundle.sha256,
    }


def _tool_dxf_cam_export(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.export.dxf_cam_layers import (
        CamBendLine,
        CamCircleCutout,
        CamEtchNote,
        CamPolylineLoop,
        audit_dxf_cam_layers,
        export_dxf_cam_flat_pattern,
    )

    outer = CamPolylineLoop(tuple((float(p[0]), float(p[1])) for p in args['outer_points_mm']))
    circles = [
        CamCircleCutout((float(c['x_mm']), float(c['y_mm'])), float(c['diameter_mm']))
        for c in args.get('inner_circles', [])
    ]
    bends = [
        CamBendLine(
            (float(b['x1_mm']), float(b['y1_mm'])),
            (float(b['x2_mm']), float(b['y2_mm'])),
            direction=str(b.get('direction', 'UP')),
        )
        for b in args.get('bend_lines', [])
    ]
    notes = [
        CamEtchNote(str(n['text']), (float(n['x_mm']), float(n['y_mm'])))
        for n in args.get('etch_notes', [])
    ]
    res = export_dxf_cam_flat_pattern(outer, (), circles, bends, notes)
    audit = audit_dxf_cam_layers(res.dxf_text)
    return {
        'ok': True,
        'acad_version': audit.acad_version,
        'insunits': audit.insunits,
        'has_required_layers': audit.has_required_layers,
        'pierce_count': res.pierce_count,
        'total_cut_length_mm': round(res.total_cut_length_mm, 3),
        'entity_counts_by_layer': audit.entity_counts_by_layer,
        'sha256': res.sha256,
    }


def _tool_constraint_graph_decomp(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.sketch.constraint_graph_decomp import (
        SketchConstraintEdge,
        SketchEntityNode,
        decompose_constraint_graph,
    )

    entities = [
        SketchEntityNode(
            entity_id=str(e['entity_id']),
            kind=str(e.get('kind', 'point')),
            dof=int(e.get('dof', 2)),
            grounded=bool(e.get('grounded', False)),
        )
        for e in args['entities']
    ]
    constraints = [
        SketchConstraintEdge(
            constraint_id=str(c['constraint_id']),
            entity_a=str(c['entity_a']),
            entity_b=str(c['entity_b']) if c.get('entity_b') is not None else None,
            dof_removed=int(c.get('dof_removed', 1)),
            kind=str(c.get('kind', 'distance')),
        )
        for c in args['constraints']
    ]
    rep = decompose_constraint_graph(entities, constraints)
    return {
        'ok': True,
        'n_entities': rep.n_entities,
        'n_constraints': rep.n_constraints,
        'estimated_remaining_dof': rep.estimated_remaining_dof,
        'n_final_clusters': len(rep.final_clusters),
        'n_plan_steps': len(rep.plan_steps),
        'fully_decomposed': rep.fully_decomposed,
    }


def _tool_delta_state_patch(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.part.delta_state_patcher import (
        apply_ir_patch,
        compute_ir_delta,
        hash_ir_state,
        invert_ir_patch,
    )

    old_s = dict(args['old_state'])
    new_s = dict(args['new_state'])
    patch = compute_ir_delta(old_s, new_s)
    applied = apply_ir_patch(old_s, patch, verify_hash=True)
    reverted = apply_ir_patch(applied, invert_ir_patch(patch), verify_hash=True)
    return {
        'ok': True,
        'n_ops': len(patch.ops),
        'before_sha256': patch.before_sha256,
        'after_sha256': patch.after_sha256,
        'forward_match': hash_ir_state(applied) == hash_ir_state(new_s),
        'undo_exact': hash_ir_state(reverted) == hash_ir_state(old_s),
    }


def _tool_req_to_cad_synthesize(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.ai.req_to_cad_synthesizer import synthesize_requirement_to_cad

    res = synthesize_requirement_to_cad(args)
    return {
        'ok': True,
        'part_name': res.requirement.part_name,
        'runner_success': res.runner_success,
        'feature_count': res.feature_count,
        'safety_factor': round(res.dimensions.safety_factor, 3),
        'estimated_mass_kg': round(res.dimensions.estimated_mass_kg, 4),
        'all_gates_passed': res.all_gates_passed,
        'source_sha256': res.source_sha256,
    }


def tools_v32_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return mapping of tool name -> handler for MCP v32 tools."""
    return {
        'kenforma_lofted_transition_dev': _tool_lofted_transition_dev,
        'kenforma_hole_bend_table_svg': _tool_hole_bend_table_svg,
        'kenforma_dxf_cam_export': _tool_dxf_cam_export,
        'kenforma_constraint_graph_decomp': _tool_constraint_graph_decomp,
        'kenforma_delta_state_patch': _tool_delta_state_patch,
        'kenforma_req_to_cad_synthesize': _tool_req_to_cad_synthesize,
    }
