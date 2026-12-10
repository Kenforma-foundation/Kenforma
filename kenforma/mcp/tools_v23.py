"""Pure-Python sandboxed MCP v23 Track A/B/C tools (Sprint 99 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (134 -> 140 total):
1. ``kenforma_sm_unfold_fold_roundtrip``
2. ``kenforma_sketch_shaded_contours``
3. ``kenforma_boolean_healing_plan``
4. ``kenforma_geom_engine_bridge``
5. ``kenforma_sparse_lm_sketch_solve``
6. ``kenforma_parallel_hlr_schedule``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V23_NAMES = (
    'kenforma_sm_unfold_fold_roundtrip',
    'kenforma_sketch_shaded_contours',
    'kenforma_boolean_healing_plan',
    'kenforma_geom_engine_bridge',
    'kenforma_sparse_lm_sketch_solve',
    'kenforma_parallel_hlr_schedule',
)


def tools_v23_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 99 tools."""
    return [
        {
            'name': 'kenforma_sm_unfold_fold_roundtrip',
            'description': (
                'Run sheet-metal Unfold -> flat-state cuts across bend zones -> Fold '
                'round-trip preserving face names and neutral-surface area.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'part_width_mm': {'type': 'number', 'default': 80.0},
                    'base_length_mm': {'type': 'number', 'default': 70.0},
                    'flange_length_mm': {'type': 'number', 'default': 50.0},
                    'thickness_mm': {'type': 'number', 'default': 2.0},
                    'bend_radius_mm': {'type': 'number', 'default': 4.0},
                    'bend_angle_deg': {'type': 'number', 'default': 90.0},
                    'k_factor': {'type': 'number', 'default': 0.44},
                    'flat_cuts': {'type': 'array', 'items': {'type': 'object'}},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_sketch_shaded_contours',
            'description': (
                'Find closed planar sketch contours & islands via DCEL half-edge '
                'graph from 2D line segments, with optional point-in-contour picking.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'segments_mm': {'type': 'array', 'items': {'type': 'array'}},
                    'pick_xy_mm': {'type': 'array', 'items': {'type': 'number'}},
                },
                'required': ['segments_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_boolean_healing_plan',
            'description': (
                'Build a validated OCC Boolean healing configuration (progressive '
                'fuzzy tolerance ladder, UnifySameDomain & tolerance bounds).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'fuzzy_ladder_mm': {'type': 'array', 'items': {'type': 'number'}},
                    'unify_same_domain': {'type': 'boolean', 'default': True},
                    'min_tolerance_mm': {'type': 'number', 'default': 1e-7},
                    'max_tolerance_mm': {'type': 'number', 'default': 0.01},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_geom_engine_bridge',
            'description': (
                'Feed live B-Rep mass/volume/wall-thickness/bolt-circle features into '
                'coupled ISO 14040 LCA, ERP BOM, AS9102 FAIR, and optional flange analysis.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'part_name': {'type': 'string', 'default': 'FlangePlate'},
                    'material': {'type': 'string', 'default': 'aluminum_6061'},
                    'volume_mm3': {'type': 'number'},
                    'surface_area_mm2': {'type': 'number'},
                    'mass_kg': {'type': 'number'},
                    'bbox_size_mm': {'type': 'array', 'items': {'type': 'number'}},
                    'min_wall_thickness_mm': {'type': 'number', 'default': 8.0},
                    'design_pressure_mpa': {'type': 'number', 'default': 4.0},
                    'unit_cost_usd': {'type': 'number', 'default': 125.0},
                },
                'required': ['volume_mm3', 'surface_area_mm2', 'mass_kg'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_sparse_lm_sketch_solve',
            'description': (
                'Solve a 2D geometric constraint system using the CSC sparse-Jacobian '
                'Levenberg-Marquardt solver with automatic NumPy PCG fallback.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'initial_positions': {'type': 'array', 'items': {'type': 'array'}},
                    'constraints': {'type': 'array', 'items': {'type': 'object'}},
                    'max_iterations': {'type': 'integer', 'default': 50},
                    'tol': {'type': 'number', 'default': 1e-7},
                },
                'required': ['initial_positions', 'constraints'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_parallel_hlr_schedule',
            'description': (
                'Project a 3D triangle mesh across multiple orthographic/isometric '
                'views in parallel using the fast draft silhouette/crease HLR scheduler.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'vertices': {'type': 'array', 'items': {'type': 'array'}},
                    'triangles': {'type': 'array', 'items': {'type': 'array'}},
                    'views': {'type': 'array', 'items': {'type': 'object'}},
                    'max_workers': {'type': 'integer', 'default': 2},
                },
                'required': ['vertices', 'triangles'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_sm_unfold_fold_roundtrip(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.sheet_metal.unfold_fold_roundtrip import (
        FlatCutout,
        UnfoldFoldSpec,
        run_unfold_cut_fold_roundtrip,
    )
    from kenforma.units import mm

    spec = UnfoldFoldSpec(
        part_width=float(args.get('part_width_mm', 80.0)) * mm,
        base_length=float(args.get('base_length_mm', 70.0)) * mm,
        flange_length=float(args.get('flange_length_mm', 50.0)) * mm,
        thickness=float(args.get('thickness_mm', 2.0)) * mm,
        bend_radius=float(args.get('bend_radius_mm', 4.0)) * mm,
        bend_angle_deg=float(args.get('bend_angle_deg', 90.0)),
        k_factor=float(args.get('k_factor', 0.44)),
    )
    cuts = [
        FlatCutout(
            cut_id=str(c['cut_id']),
            u_min_mm=float(c['u_min_mm']),
            u_max_mm=float(c['u_max_mm']),
            v_min_mm=float(c['v_min_mm']),
            v_max_mm=float(c['v_max_mm']),
        )
        for c in args.get('flat_cuts', ())
    ]
    res = run_unfold_cut_fold_roundtrip(spec, cuts)
    return {
        'ok': True,
        'flat_length_mm': res.flat_length_mm,
        'flat_width_mm': res.flat_width_mm,
        'bend_allowance_mm': res.bend_allowance_mm,
        'net_flat_area_mm2': res.net_flat_area_mm2,
        'area_conservation_error_mm2': res.area_conservation_error_mm2,
        'n_cuts_crossing_bend': res.n_cuts_crossing_bend,
        'preserved_face_count': len(res.preserved_face_ids),
    }


def _tool_sketch_shaded_contours(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.sketch.shaded_contours import find_shaded_contours, pick_contour_at

    segs = [
        ((float(s[0][0]), float(s[0][1])), (float(s[1][0]), float(s[1][1])))
        for s in args['segments_mm']
    ]
    contours = find_shaded_contours(segs)
    picked_id = None
    if args.get('pick_xy_mm') is not None:
        px, py = args['pick_xy_mm']
        hit = pick_contour_at(contours, float(px), float(py))
        picked_id = hit.contour_id if hit is not None else None
    return {
        'ok': True,
        'n_contours': len(contours),
        'total_area_mm2': sum(c.area_mm2 for c in contours),
        'n_islands': sum(1 for c in contours if c.is_island),
        'picked_contour_id': picked_id,
    }


def _tool_boolean_healing_plan(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.geometry.boolean_healing import BooleanHealConfig

    ladder = tuple(float(x) for x in args.get('fuzzy_ladder_mm', (0.0, 1e-5, 1e-4, 1e-3)))
    cfg = BooleanHealConfig(
        fuzzy_ladder_mm=ladder,
        unify_same_domain=bool(args.get('unify_same_domain', True)),
        min_tolerance_mm=float(args.get('min_tolerance_mm', 1e-7)),
        max_tolerance_mm=float(args.get('max_tolerance_mm', 0.01)),
    )
    return {
        'ok': True,
        'n_fuzzy_steps': len(cfg.fuzzy_ladder_mm),
        'fuzzy_ladder_mm': list(cfg.fuzzy_ladder_mm),
        'unify_same_domain': cfg.unify_same_domain,
        'min_tolerance_mm': cfg.min_tolerance_mm,
        'max_tolerance_mm': cfg.max_tolerance_mm,
    }


def _tool_geom_engine_bridge(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.analysis.geom_engine_bridge import (
        LiveBRepFeatures,
        run_geometry_coupled_analysis,
    )

    bbox = args.get('bbox_size_mm', [100.0, 100.0, 20.0])
    feats = LiveBRepFeatures(
        part_name=str(args.get('part_name', 'FlangePlate')),
        material=str(args.get('material', 'aluminum_6061')),
        is_valid=True,
        volume_mm3=float(args['volume_mm3']),
        surface_area_mm2=float(args['surface_area_mm2']),
        mass_kg=float(args['mass_kg']),
        bbox_size_mm=(float(bbox[0]), float(bbox[1]), float(bbox[2])),
        center_of_mass_mm=(0.0, 0.0, 0.0),
        planar_face_count=6,
        cylindrical_face_count=0,
        bolt_holes=(),
        bolt_circle_diameter_mm=0.0,
        min_wall_thickness_mm=float(args.get('min_wall_thickness_mm', 8.0)),
    )
    bundle = run_geometry_coupled_analysis(
        feats,
        design_pressure_mpa=float(args.get('design_pressure_mpa', 4.0)),
        unit_cost_usd=float(args.get('unit_cost_usd', 125.0)),
    )
    return {
        'ok': True,
        'part_name': bundle.features.part_name,
        'lca_cradle_to_gate_kgco2e': bundle.lca.cradle_to_gate_kgco2e,
        'erp_bom_cost_usd': bundle.erp_bom.total_bom_cost_usd,
        'fair_passed': bundle.fair_passed,
        'fair_total_chars': bundle.fair_total_chars,
    }


def _tool_sparse_lm_sketch_solve(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.solver.sparse_lm_solver import SketchConstraint2D, solve_sparse_sketch_lm

    pos = np.asarray(args['initial_positions'], dtype=float)
    cons = [
        SketchConstraint2D(
            kind=str(c['kind']),
            p1=int(c['p1']),
            p2=int(c.get('p2', -1)),
            p3=int(c.get('p3', -1)),
            value=float(c.get('value', 0.0)),
            value2=float(c.get('value2', 0.0)),
            weight=float(c.get('weight', 1.0)),
        )
        for c in args['constraints']
    ]
    res = solve_sparse_sketch_lm(
        pos,
        cons,
        max_iterations=int(args.get('max_iterations', 50)),
        tol=float(args.get('tol', 1e-7)),
    )
    return {
        'ok': True,
        'converged': res.converged,
        'iterations': res.iterations,
        'residual_norm': res.residual_norm,
        'max_error': res.max_error,
        'num_constraints': res.num_constraints,
        'nnz_jacobian': res.nnz_jacobian,
    }


def _tool_parallel_hlr_schedule(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.drawing.parallel_hlr import (
        ProjectionViewSpec,
        project_mesh_draft_view,
        project_views_parallel,
    )

    verts = np.asarray(args['vertices'], dtype=float)
    tris = np.asarray(args['triangles'], dtype=int)
    raw_views = args.get('views') or [
        {'name': 'Front', 'direction': [0.0, -1.0, 0.0]},
        {'name': 'Top', 'direction': [0.0, 0.0, 1.0]},
        {'name': 'Iso', 'direction': [1.0, -1.0, 1.0]},
    ]
    view_specs = [
        ProjectionViewSpec(
            name=str(v['name']),
            direction=(float(v['direction'][0]), float(v['direction'][1]), float(v['direction'][2])),
        )
        for v in raw_views
    ]

    def _proj(v: ProjectionViewSpec) -> Any:
        return project_mesh_draft_view(verts, tris, v)

    batch = project_views_parallel(
        view_specs,
        _proj,
        max_workers=int(args.get('max_workers', 2)),
    )
    return {
        'ok': True,
        'n_views': len(batch.views),
        'total_edges': batch.total_edges,
        'worker_count': batch.worker_count,
        'view_names': [vw.view_name for vw in batch.views],
    }


def tools_v23_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 99 MCP v23 tools."""
    return {
        'kenforma_sm_unfold_fold_roundtrip': _tool_sm_unfold_fold_roundtrip,
        'kenforma_sketch_shaded_contours': _tool_sketch_shaded_contours,
        'kenforma_boolean_healing_plan': _tool_boolean_healing_plan,
        'kenforma_geom_engine_bridge': _tool_geom_engine_bridge,
        'kenforma_sparse_lm_sketch_solve': _tool_sparse_lm_sketch_solve,
        'kenforma_parallel_hlr_schedule': _tool_parallel_hlr_schedule,
    }
