"""Pure-Python sandboxed MCP v34 tools (Sprint 150 Track 2 — 206 Tools!).

Exposes 6 deterministic, zero-OCC MCP tools (200 -> 206 total):
1. ``kenforma_progressive_strip_plan``
2. ``kenforma_bom_balloon_place``
3. ``kenforma_mesh_repair_pipeline``
4. ``kenforma_family_table_generate``
5. ``kenforma_rle_voxel_compress``
6. ``kenforma_trade_study_run``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V34_NAMES = (
    'kenforma_progressive_strip_plan',
    'kenforma_bom_balloon_place',
    'kenforma_mesh_repair_pipeline',
    'kenforma_family_table_generate',
    'kenforma_rle_voxel_compress',
    'kenforma_trade_study_run',
)


def tools_v34_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 150 tools."""
    return [
        {
            'name': 'kenforma_progressive_strip_plan',
            'description': (
                'Plan a multi-station progressive stamping die strip layout, '
                'computing tonnage, material utilization, and center-of-pressure balance.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'thickness_mm': {'type': 'number', 'default': 1.2},
                    'strip_width_mm': {'type': 'number', 'default': 80.0},
                    'pitch_mm': {'type': 'number', 'default': 45.0},
                    'part_flat_area_mm2': {'type': 'number', 'default': 2400.0},
                    'ops': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['ops'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_bom_balloon_place',
            'description': (
                'Auto-place collision-free radial or magnetic BOM balloons with '
                'leader routing, quantity sync, and SVG overlay generation.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['radial', 'magnetic_top'], 'default': 'radial'},
                    'balloon_radius_mm': {'type': 'number', 'default': 7.0},
                    'anchors': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['anchors'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_mesh_repair_pipeline',
            'description': (
                'Repair a triangle mesh via spatial vertex welding, degenerate '
                'removal, hole filling, and BFS winding unification.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'vertices': {'type': 'array', 'items': {'type': 'array'}},
                    'triangles': {'type': 'array', 'items': {'type': 'array'}},
                    'weld_tol_mm': {'type': 'number', 'default': 1e-4},
                    'fill_holes': {'type': 'boolean', 'default': True},
                },
                'required': ['vertices', 'triangles'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_family_table_generate',
            'description': (
                'Expand a parametric part-family table into catalog members with '
                'rule-driven part numbers, volumes, masses, and envelopes.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'base_part_number': {'type': 'string', 'default': 'KF-FAM'},
                    'geometry_kind': {'type': 'string', 'enum': ['box', 'cylinder', 'hollow_tube'], 'default': 'box'},
                    'density_kg_m3': {'type': 'number', 'default': 2700.0},
                    'rows': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['rows'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_rle_voxel_compress',
            'description': (
                'Compress a 3D sparse sphere/box voxel SDF grid via RLE+varint '
                'and verify lossless quantized round-trip compression ratio.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'grid_size': {'type': 'integer', 'default': 24},
                    'quant_step': {'type': 'number', 'default': 0.05},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_trade_study_run',
            'description': (
                'Run a deterministic multi-material / multi-topology engineering '
                'trade study ranking mass, cost, safety factor, and LCA carbon.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'study_name': {'type': 'string', 'default': 'BracketTrade'},
                    'applied_load_n': {'type': 'number', 'default': 2500.0},
                    'span_mm': {'type': 'number', 'default': 120.0},
                    'width_mm': {'type': 'number', 'default': 40.0},
                    'thickness_mm': {'type': 'number', 'default': 12.0},
                    'min_safety_factor': {'type': 'number', 'default': 1.5},
                },
                'additionalProperties': False,
            },
        },
    ]


def _tool_progressive_strip_plan(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.sheet_metal.progressive_strip_planner import (
        DieStationOp,
        StationOpKind,
        StripCoilSpec,
        plan_progressive_strip,
    )

    coil = StripCoilSpec(
        thickness_mm=float(args.get('thickness_mm', 1.2)),
        strip_width_mm=float(args.get('strip_width_mm', 80.0)),
        pitch_mm=float(args.get('pitch_mm', 45.0)),
        part_flat_area_mm2=float(args.get('part_flat_area_mm2', 2400.0)),
    )
    ops = [
        DieStationOp(
            op_id=str(o['op_id']),
            station_index=int(o['station_index']),
            kind=StationOpKind(str(o['kind'])),
            local_xy_mm=(float(o.get('local_xy_mm', [0, 0])[0]), float(o.get('local_xy_mm', [0, 0])[1])),
            cut_perimeter_mm=float(o.get('cut_perimeter_mm', 0.0)),
            bend_length_mm=float(o.get('bend_length_mm', 0.0)),
        )
        for o in args['ops']
    ]
    plan = plan_progressive_strip(coil, ops)
    return {
        'ok': True,
        'n_stations': plan.n_stations,
        'material_utilization_pct': round(plan.material_utilization_pct, 2),
        'total_tonnage_kn': round(plan.total_tonnage_kn, 3),
        'cop_balanced': plan.cop_balanced,
        'has_pilot_station': plan.has_pilot_station,
        'sha256': plan.sha256,
    }


def _tool_bom_balloon_place(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.drawing.bom_balloon_sync import (
        BomPartAnchor,
        place_bom_balloons,
    )

    anchors = [
        BomPartAnchor(
            item_no=int(a['item_no']),
            part_number=str(a['part_number']),
            description=str(a.get('description', a['part_number'])),
            quantity=int(a.get('quantity', 1)),
            anchor_xy_mm=(float(a['anchor_xy_mm'][0]), float(a['anchor_xy_mm'][1])),
        )
        for a in args['anchors']
    ]
    res = place_bom_balloons(
        anchors,
        mode=str(args.get('mode', 'radial')),
        balloon_radius_mm=float(args.get('balloon_radius_mm', 7.0)),
    )
    return {
        'ok': True,
        'mode': res.mode,
        'total_bom_items': res.total_bom_items,
        'total_part_qty': res.total_part_qty,
        'overlap_free': res.overlap_free,
        'svg_bytes': len(res.svg_text.encode('utf-8')),
        'sha256': res.sha256,
    }


def _tool_mesh_repair_pipeline(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.export.mesh_repair_pipeline import repair_triangle_mesh

    verts = [(float(v[0]), float(v[1]), float(v[2])) for v in args['vertices']]
    tris = [(int(t[0]), int(t[1]), int(t[2])) for t in args['triangles']]
    rep = repair_triangle_mesh(
        verts,
        tris,
        weld_tol_mm=float(args.get('weld_tol_mm', 1e-4)),
        fill_holes=bool(args.get('fill_holes', True)),
    )
    return {
        'ok': True,
        'welded_vertex_count': rep.welded_vertex_count,
        'removed_degenerate_count': rep.removed_degenerate_count,
        'holes_filled': rep.holes_filled,
        'is_watertight': rep.is_watertight,
        'signed_volume_mm3': round(rep.signed_volume_mm3, 4),
        'sha256': rep.sha256,
    }


def _tool_family_table_generate(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.part.family_table_generator import (
        FamilyTemplateSpec,
        generate_family_catalog,
    )

    tmpl = FamilyTemplateSpec(
        base_part_number=str(args.get('base_part_number', 'KF-FAM')),
        geometry_kind=str(args.get('geometry_kind', 'box')),
        density_kg_m3=float(args.get('density_kg_m3', 2700.0)),
    )
    cat = generate_family_catalog(tmpl, args['rows'])
    return {
        'ok': True,
        'n_members': len(cat.members),
        'part_numbers': [m.part_number for m in cat.members],
        'min_mass_kg': round(cat.min_mass_kg, 5),
        'max_mass_kg': round(cat.max_mass_kg, 5),
        'sha256': cat.sha256,
    }


def _tool_rle_voxel_compress(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np
    from kenforma.gpu.rle_voxel_codec import (
        decode_voxel_grid_rle,
        encode_voxel_grid_rle,
    )

    n = max(8, min(64, int(args.get('grid_size', 24))))
    qstep = float(args.get('quant_step', 0.05))
    lin = np.linspace(-1.0, 1.0, n)
    X, Y, Z = np.meshgrid(lin, lin, lin, indexing='ij')
    dist = np.sqrt(X * X + Y * Y + Z * Z) - 0.6
    # Clip far field to narrow band so RLE achieves high compression
    grid = np.clip(dist, -0.2, 0.2).astype(np.float32)
    pkt = encode_voxel_grid_rle(grid, quant_step=qstep)
    dec = decode_voxel_grid_rle(pkt.payload)
    max_err = float(np.max(np.abs(dec - grid)))
    return {
        'ok': True,
        'shape': list(pkt.shape),
        'raw_bytes': pkt.raw_bytes,
        'compressed_bytes': pkt.compressed_bytes,
        'compression_ratio': round(pkt.compression_ratio, 2),
        'max_quant_error': round(max_err, 5),
    }


def _tool_trade_study_run(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.ai.trade_study_runner import (
        TradeStudyRequirements,
        run_trade_study,
    )

    req = TradeStudyRequirements(
        study_name=str(args.get('study_name', 'BracketTrade')),
        applied_load_n=float(args.get('applied_load_n', 2500.0)),
        span_mm=float(args.get('span_mm', 120.0)),
        width_mm=float(args.get('width_mm', 40.0)),
        thickness_mm=float(args.get('thickness_mm', 12.0)),
        min_safety_factor=float(args.get('min_safety_factor', 1.5)),
    )
    rep = run_trade_study(req)
    rec = rep.recommended
    return {
        'ok': True,
        'study_name': rep.study_name,
        'n_options': len(rep.options),
        'n_pareto_front': len(rep.pareto_front),
        'recommended_id': rec.option_id if rec is not None else None,
        'recommended_material': rec.material if rec is not None else None,
        'recommended_mass_kg': round(rec.mass_kg, 4) if rec is not None else None,
    }


def tools_v34_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return mapping of tool name -> handler for MCP v34 tools."""
    return {
        'kenforma_progressive_strip_plan': _tool_progressive_strip_plan,
        'kenforma_bom_balloon_place': _tool_bom_balloon_place,
        'kenforma_mesh_repair_pipeline': _tool_mesh_repair_pipeline,
        'kenforma_family_table_generate': _tool_family_table_generate,
        'kenforma_rle_voxel_compress': _tool_rle_voxel_compress,
        'kenforma_trade_study_run': _tool_trade_study_run,
    }
