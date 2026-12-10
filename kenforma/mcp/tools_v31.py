"""Pure-Python sandboxed MCP v31 tools (Sprint 139 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (182 -> 188 total):
1. ``kenforma_nurbs_blend_fillet``
2. ``kenforma_exploded_step_plan``
3. ``kenforma_flexible_hose_solve``
4. ``kenforma_usd_scene_export``
5. ``kenforma_supplier_rfq_package``
6. ``kenforma_sparse_octree_sdf``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V31_NAMES = (
    'kenforma_nurbs_blend_fillet',
    'kenforma_exploded_step_plan',
    'kenforma_flexible_hose_solve',
    'kenforma_usd_scene_export',
    'kenforma_supplier_rfq_package',
    'kenforma_sparse_octree_sdf',
)


def tools_v31_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 139 tools."""
    return [
        {
            'name': 'kenforma_nurbs_blend_fillet',
            'description': (
                'Build a variable-radius G1/G2/G3 NURBS blend surface between '
                'two trimmed patches and audit continuity & surface area.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'spine_length_mm': {'type': 'number', 'default': 60.0},
                    'dihedral_angle_deg': {'type': 'number', 'default': 90.0},
                    'continuity': {'type': 'string', 'enum': ['G1', 'G2', 'G3'], 'default': 'G2'},
                    'r_start_mm': {'type': 'number', 'default': 4.0},
                    'r_end_mm': {'type': 'number', 'default': 8.0},
                    'law_type': {'type': 'string', 'enum': ['linear', 'cubic_s', 'quadratic'], 'default': 'cubic_s'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_exploded_step_plan',
            'description': (
                'Plan a collision-free disassembly sequence with 3D explode-line '
                'trails and reverse-ordered assembly work instructions.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'parts': {'type': 'array', 'items': {'type': 'object'}},
                    'clearance_margin_mm': {'type': 'number', 'default': 20.0},
                },
                'required': ['parts'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_flexible_hose_solve',
            'description': (
                'Solve a minimum-energy fixed-length flexible hose spline with '
                'gravity sag, end tangents, and minimum bend-radius verification.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'hose_id': {'type': 'string', 'default': 'HOSE-1'},
                    'start_mm': {'type': 'array', 'items': {'type': 'number'}},
                    'end_mm': {'type': 'array', 'items': {'type': 'number'}},
                    'start_tangent': {'type': 'array', 'items': {'type': 'number'}},
                    'end_tangent': {'type': 'array', 'items': {'type': 'number'}},
                    'hose_length_mm': {'type': 'number'},
                    'min_bend_radius_mm': {'type': 'number', 'default': 48.0},
                },
                'required': ['start_mm', 'end_mm', 'hose_length_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_usd_scene_export',
            'description': (
                'Export a hierarchical CAD assembly to OpenUSD (.usda) with PBR '
                'UsdPreviewSurface materials, instancing, and round-trip audit.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'default_prim': {'type': 'string', 'default': 'KenformaAssembly'},
                    'up_axis': {'type': 'string', 'enum': ['Y', 'Z'], 'default': 'Z'},
                    'materials': {'type': 'array', 'items': {'type': 'object'}},
                    'prototypes': {'type': 'array', 'items': {'type': 'object'}},
                    'nodes': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['materials', 'prototypes', 'nodes'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_supplier_rfq_package',
            'description': (
                'Generate a signed Supplier RFQ package with billet sizing, '
                'buy-to-fly ratio, process routing, and quantity cost breaks.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'part_number': {'type': 'string'},
                    'volume_mm3': {'type': 'number'},
                    'surface_area_mm2': {'type': 'number'},
                    'bbox_dims_mm': {'type': 'array', 'items': {'type': 'number'}},
                    'material_name': {'type': 'string', 'default': 'Al-6061-T6'},
                    'quantities': {'type': 'array', 'items': {'type': 'integer'}},
                },
                'required': ['part_number', 'volume_mm3', 'surface_area_mm2', 'bbox_dims_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_sparse_octree_sdf',
            'description': (
                'Build a narrow-band sparse octree SDF grid for a sphere or box '
                'primitive and report memory reduction vs dense 3D voxel grids.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'primitive': {'type': 'string', 'enum': ['sphere', 'box'], 'default': 'sphere'},
                    'radius_mm': {'type': 'number', 'default': 25.0},
                    'max_depth': {'type': 'integer', 'default': 5},
                    'band_voxels': {'type': 'number', 'default': 1.5},
                },
                'additionalProperties': False,
            },
        },
    ]


def _tool_nurbs_blend_fillet(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.features.nurbs_blend_fillet import (
        BlendContinuity,
        TrimmedPatchPairSpec,
        VariableRadiusLaw,
        build_nurbs_blend_fillet,
    )

    law = VariableRadiusLaw(
        r_start_mm=float(args.get('r_start_mm', 4.0)),
        r_end_mm=float(args.get('r_end_mm', 8.0)),
        law_type=str(args.get('law_type', 'cubic_s')),
    )
    spec = TrimmedPatchPairSpec(
        spine_length_mm=float(args.get('spine_length_mm', 60.0)),
        dihedral_angle_deg=float(args.get('dihedral_angle_deg', 90.0)),
        continuity=BlendContinuity(str(args.get('continuity', 'G2'))),
        radius_law=law,
    )
    res = build_nurbs_blend_fillet(spec, build_occ=False)
    return {
        'ok': True,
        'continuity': res.continuity.value,
        'surface_area_mm2': round(res.surface_area_mm2, 3),
        'max_g1_angle_err_deg': round(res.max_g1_angle_err_deg, 6),
        'max_g2_curvature_ratio_err': round(res.max_g2_curvature_ratio_err, 6),
        'sha256': res.sha256,
    }


def _tool_exploded_step_plan(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.exploded_step_planner import (
        ExplodablePartSpec,
        plan_exploded_disassembly,
    )

    parts = [
        ExplodablePartSpec(
            part_id=str(p['part_id']),
            name=str(p.get('name', p['part_id'])),
            aabb_min_mm=(float(p['aabb_min_mm'][0]), float(p['aabb_min_mm'][1]), float(p['aabb_min_mm'][2])),
            aabb_max_mm=(float(p['aabb_max_mm'][0]), float(p['aabb_max_mm'][1]), float(p['aabb_max_mm'][2])),
            is_fastener=bool(p.get('is_fastener', False)),
            is_base=bool(p.get('is_base', False)),
            preferred_axis=p.get('preferred_axis'),
        )
        for p in args['parts']
    ]
    res = plan_exploded_disassembly(parts, clearance_margin_mm=float(args.get('clearance_margin_mm', 20.0)))
    return {
        'ok': True,
        'collision_free': res.collision_free,
        'n_steps': len(res.disassembly_steps),
        'assembly_order': list(res.assembly_order),
        'deadlocked_part_ids': list(res.deadlocked_part_ids),
        'sha256': res.sha256,
    }


def _tool_flexible_hose_solve(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.routing.flexible_hose_catenary import (
        FlexibleHoseSpec,
        solve_flexible_hose,
    )

    s_pt = args['start_mm']
    e_pt = args['end_mm']
    st = args.get('start_tangent', [1.0, 0.0, 0.0])
    et = args.get('end_tangent', [1.0, 0.0, 0.0])
    spec = FlexibleHoseSpec(
        hose_id=str(args.get('hose_id', 'HOSE-1')),
        start_mm=(float(s_pt[0]), float(s_pt[1]), float(s_pt[2])),
        end_mm=(float(e_pt[0]), float(e_pt[1]), float(e_pt[2])),
        start_tangent=(float(st[0]), float(st[1]), float(st[2])),
        end_tangent=(float(et[0]), float(et[1]), float(et[2])),
        hose_length_mm=float(args['hose_length_mm']),
        min_bend_radius_mm=float(args.get('min_bend_radius_mm', 48.0)),
    )
    res = solve_flexible_hose(spec)
    return {
        'ok': True,
        'hose_id': res.hose_id,
        'achieved_length_mm': round(res.achieved_length_mm, 3),
        'length_error_pct': round(res.length_error_pct, 4),
        'max_sag_mm': round(res.max_sag_mm, 3),
        'min_bend_radius_mm': round(res.min_bend_radius_mm, 3),
        'bend_radius_ok': res.bend_radius_ok,
        'sha256': res.sha256,
    }


def _tool_usd_scene_export(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.export.usd_scene_export import (
        UsdMeshPrototype,
        UsdPreviewMaterial,
        UsdXformNode,
        export_usda_scene,
        parse_usda_scene,
    )

    mats = [
        UsdPreviewMaterial(
            name=str(m['name']),
            diffuse_rgb=tuple(float(c) for c in m.get('diffuse_rgb', [0.75, 0.78, 0.82])),
            metallic=float(m.get('metallic', 0.85)),
            roughness=float(m.get('roughness', 0.28)),
        )
        for m in args['materials']
    ]
    protos = [
        UsdMeshPrototype(
            proto_id=str(p['proto_id']),
            points_mm=tuple((float(v[0]), float(v[1]), float(v[2])) for v in p['points_mm']),
            face_vertex_counts=tuple(int(c) for c in p['face_vertex_counts']),
            face_vertex_indices=tuple(int(i) for i in p['face_vertex_indices']),
            material_name=str(p['material_name']),
        )
        for p in args['prototypes']
    ]
    nodes = [
        UsdXformNode(
            name=str(n['name']),
            translation_mm=tuple(float(c) for c in n.get('translation_mm', [0.0, 0.0, 0.0])),
            prototype_id=n.get('prototype_id'),
        )
        for n in args['nodes']
    ]
    res = export_usda_scene(
        nodes,
        protos,
        mats,
        default_prim=str(args.get('default_prim', 'KenformaAssembly')),
        up_axis=str(args.get('up_axis', 'Z')),
    )
    parsed = parse_usda_scene(res.usda_text)
    return {
        'ok': True,
        'usd_version': parsed.version,
        'up_axis': parsed.up_axis,
        'material_count': res.material_count,
        'prototype_count': res.prototype_count,
        'instance_count': parsed.instanceable_count,
        'sha256': res.sha256,
    }


def _tool_supplier_rfq_package(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.coupled_rfq_package_brep import (
        BilletMaterialSpec,
        build_rfq_package_from_metrics,
    )

    bb = args['bbox_dims_mm']
    qtys = tuple(int(q) for q in args.get('quantities', [1, 10, 50, 250]))
    mat = BilletMaterialSpec(name=str(args.get('material_name', 'Al-6061-T6')), density_kg_m3=2700.0, raw_cost_usd_per_kg=9.5)
    pkg = build_rfq_package_from_metrics(
        part_number=str(args['part_number']),
        volume_mm3=float(args['volume_mm3']),
        surface_area_mm2=float(args['surface_area_mm2']),
        bbox_dims_mm=(float(bb[0]), float(bb[1]), float(bb[2])),
        material=mat,
        quantities=qtys,
    )
    return {
        'ok': True,
        'part_number': pkg.part_number,
        'finished_mass_kg': round(pkg.finished_mass_kg, 4),
        'buy_to_fly_ratio': round(pkg.buy_to_fly_ratio, 3),
        'recommended_process': pkg.recommended_process,
        'n_cost_breaks': len(pkg.cost_breaks),
        'unit_price_qty1_usd': round(pkg.cost_breaks[0].unit_total_usd, 2),
        'package_sha256': pkg.package_sha256,
    }


def _tool_sparse_octree_sdf(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np
    from kenforma.gpu.sparse_octree_sdf import build_sparse_octree_sdf

    prim = str(args.get('primitive', 'sphere'))
    r = float(args.get('radius_mm', 25.0))
    depth = int(args.get('max_depth', 5))
    band = float(args.get('band_voxels', 1.5))

    def _sdf(pts: np.ndarray) -> np.ndarray:
        if prim == 'box':
            q = np.abs(pts) - r
            out = np.linalg.norm(np.maximum(q, 0.0), axis=1)
            ins = np.minimum(np.max(q, axis=1), 0.0)
            return out + ins
        return np.linalg.norm(pts, axis=1) - r

    ext = r * 1.4
    octree = build_sparse_octree_sdf(
        _sdf,
        (-ext, -ext, -ext),
        (ext, ext, ext),
        max_depth=depth,
        band_voxels=band,
    )
    return {
        'ok': True,
        'grid_res': octree.grid_res,
        'dense_voxel_count': octree.dense_voxel_count,
        'sparse_leaf_count': int(len(octree.leaf_values)),
        'memory_reduction_ratio': round(octree.memory_reduction_ratio, 2),
    }


def tools_v31_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return mapping of tool name -> handler for MCP v31 tools."""
    return {
        'kenforma_nurbs_blend_fillet': _tool_nurbs_blend_fillet,
        'kenforma_exploded_step_plan': _tool_exploded_step_plan,
        'kenforma_flexible_hose_solve': _tool_flexible_hose_solve,
        'kenforma_usd_scene_export': _tool_usd_scene_export,
        'kenforma_supplier_rfq_package': _tool_supplier_rfq_package,
        'kenforma_sparse_octree_sdf': _tool_sparse_octree_sdf,
    }
