"""Pure-Python sandboxed MCP v26 tools (Sprint 110 Track 2).

Exposes 6 deterministic, zero-OCC MCP tools (152 -> 158 total):
1. ``kenforma_boundary_surface_coons``
2. ``kenforma_heightmap_mesh_patch``
3. ``kenforma_gpu_lod_streaming``
4. ``kenforma_gpu_bvh_ray_pick``
5. ``kenforma_block_pcg_solve``
6. ``kenforma_live_cad_loop_eval``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

import tempfile
from typing import Any, Callable

TOOLS_V26_NAMES = (
    'kenforma_boundary_surface_coons',
    'kenforma_heightmap_mesh_patch',
    'kenforma_gpu_lod_streaming',
    'kenforma_gpu_bvh_ray_pick',
    'kenforma_block_pcg_solve',
    'kenforma_live_cad_loop_eval',
)


def tools_v26_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 110 tools."""
    return [
        {
            'name': 'kenforma_boundary_surface_coons',
            'description': (
                'Evaluate a D1/D2 open boundary surface with G0/G1/G2 continuity '
                'weights, returning surface area, crown bounds & max mean curvature.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'span_u_mm': {'type': 'number', 'default': 100.0},
                    'span_v_mm': {'type': 'number', 'default': 80.0},
                    'crown_height_mm': {'type': 'number', 'default': 16.0},
                    'd1_continuity': {'type': 'string', 'enum': ['G0', 'G1', 'G2'], 'default': 'G1'},
                    'd2_continuity': {'type': 'string', 'enum': ['G0', 'G1', 'G2'], 'default': 'G2'},
                    'tangent_weight': {'type': 'number', 'default': 1.1},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_heightmap_mesh_patch',
            'description': (
                'Generate a 3D heightmap surface texture (knurl/dimple/ribbed) or '
                'fit a least-squares quadric/planar patch to a 3D mesh point cloud.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['heightmap', 'patch_fit'], 'default': 'heightmap'},
                    'pattern': {'type': 'string', 'enum': ['knurl', 'dimple', 'ribbed'], 'default': 'knurl'},
                    'amplitude_mm': {'type': 'number', 'default': 0.6},
                    'points_xyz': {'type': 'array', 'items': {'type': 'array'}},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_gpu_lod_streaming',
            'description': (
                'Compute screen-space-error (SSE) LOD tier selection for 3D bounding '
                'spheres and plan chunked GPU LRU residency uploads.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'centers': {'type': 'array', 'items': {'type': 'array'}},
                    'radii': {'type': 'array', 'items': {'type': 'number'}},
                    'camera_pos': {'type': 'array', 'items': {'type': 'number'}},
                    'viewport_height_px': {'type': 'integer', 'default': 1080},
                    'max_sse_px': {'type': 'number', 'default': 2.0},
                },
                'required': ['centers', 'radii', 'camera_pos'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_gpu_bvh_ray_pick',
            'description': (
                'Build a flat two-level BVH over instance AABBs and perform '
                'ray-cast picking returning closest hit instance & ray parameters.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'aabb_min': {'type': 'array', 'items': {'type': 'array'}},
                    'aabb_max': {'type': 'array', 'items': {'type': 'array'}},
                    'ray_origin': {'type': 'array', 'items': {'type': 'number'}},
                    'ray_dir': {'type': 'array', 'items': {'type': 'number'}},
                },
                'required': ['aabb_min', 'aabb_max', 'ray_origin', 'ray_dir'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_block_pcg_solve',
            'description': (
                'Solve a sparse symmetric positive-definite linear system using '
                'Block-Jacobi or IC(0) preconditioned Conjugate Gradient (PCG).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'n': {'type': 'integer'},
                    'rows': {'type': 'array', 'items': {'type': 'integer'}},
                    'cols': {'type': 'array', 'items': {'type': 'integer'}},
                    'vals': {'type': 'array', 'items': {'type': 'number'}},
                    'rhs': {'type': 'array', 'items': {'type': 'number'}},
                    'preconditioner': {'type': 'string', 'enum': ['block_jacobi', 'ic0'], 'default': 'block_jacobi'},
                    'block_size': {'type': 'integer', 'default': 3},
                },
                'required': ['n', 'rows', 'cols', 'vals', 'rhs'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_live_cad_loop_eval',
            'description': (
                'Execute the deterministic multi-turn live CAD-loop agent harness '
                '(MCP -> FeatureDAG/TNP -> DFM/Tolerance/PLM Release Gate -> SHA-256).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'part_name': {'type': 'string', 'default': 'FlightBracket'},
                    'width_mm': {'type': 'number', 'default': 60.0},
                    'depth_mm': {'type': 'number', 'default': 40.0},
                    'height_mm': {'type': 'number', 'default': 12.0},
                    'updated_height_mm': {'type': 'number', 'default': 15.0},
                    'material': {'type': 'string', 'default': 'aluminum_6061'},
                },
                'additionalProperties': False,
            },
        },
    ]


def _tool_boundary_surface_coons(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.features.boundary_cut_surface import (
        BoundaryContinuity,
        BoundarySurfaceSpec,
        evaluate_coons_boundary_surface,
    )
    from kenforma.units import mm

    w = float(args.get('tangent_weight', 1.1))
    d1 = BoundaryContinuity(str(args.get('d1_continuity', 'G1')), w)
    d2 = BoundaryContinuity(str(args.get('d2_continuity', 'G2')), w)
    spec = BoundarySurfaceSpec(
        span_u=float(args.get('span_u_mm', 100.0)) * mm,
        span_v=float(args.get('span_v_mm', 80.0)) * mm,
        crown_height=float(args.get('crown_height_mm', 16.0)) * mm,
        d1_start=d1,
        d1_end=d1,
        d2_start=d2,
        d2_end=d2,
    )
    ana = evaluate_coons_boundary_surface(spec)
    return {
        'ok': True,
        'surface_area_mm2': ana.surface_area_mm2,
        'max_z_mm': ana.max_z_mm,
        'min_z_mm': ana.min_z_mm,
        'max_mean_curvature_inv_mm': ana.max_mean_curvature_inv_mm,
        'd1_continuities': list(ana.d1_continuities),
        'd2_continuities': list(ana.d2_continuities),
    }


def _tool_heightmap_mesh_patch(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.features.featureworks_meshbrep import (
        HeightmapTextureSpec,
        fit_mesh_patch_to_surface,
        generate_heightmap_texture,
    )

    mode = str(args.get('mode', 'heightmap'))
    if mode == 'heightmap':
        res = generate_heightmap_texture(
            HeightmapTextureSpec(
                pattern=str(args.get('pattern', 'knurl')),
                amplitude_mm=float(args.get('amplitude_mm', 0.6)),
            )
        )
        return {
            'ok': True,
            'mode': 'heightmap',
            'pattern': res.pattern,
            'peak_to_valley_mm': res.peak_to_valley_mm,
            'rms_height_mm': res.rms_height_mm,
            'added_volume_mm3': res.added_volume_mm3,
        }
    if mode == 'patch_fit':
        pts = np.asarray(args['points_xyz'], dtype=float)
        fit = fit_mesh_patch_to_surface(pts, build_occ_face=False)
        return {
            'ok': True,
            'mode': 'patch_fit',
            'n_points': fit.n_points,
            'classified_surface': fit.classified_surface,
            'rms_error_mm': fit.rms_error_mm,
            'max_error_mm': fit.max_error_mm,
        }
    raise ValueError(f'Unknown mode {mode!r}')


def _tool_gpu_lod_streaming(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.gpu.lod_streaming_manager import select_lod_levels_sse

    centers = np.asarray(args['centers'], dtype=float)
    radii = np.asarray(args['radii'], dtype=float)
    cam = [float(x) for x in args['camera_pos']]
    res = select_lod_levels_sse(
        centers,
        radii,
        cam,
        viewport_height_px=int(args.get('viewport_height_px', 1080)),
        max_sse_px=float(args.get('max_sse_px', 2.0)),
    )
    return {
        'ok': True,
        'total_instances': res.total_instances,
        'lod_levels': [int(x) for x in res.lod_levels.tolist()],
        'tier_counts': {str(k): int(v) for k, v in res.tier_counts.items()},
    }


def _tool_gpu_bvh_ray_pick(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.gpu.gpu_pick_bvh import build_flat_bvh, ray_pick_bvh

    bmin = np.asarray(args['aabb_min'], dtype=float)
    bmax = np.asarray(args['aabb_max'], dtype=float)
    tlas = build_flat_bvh(bmin, bmax)
    hit = ray_pick_bvh(
        tlas,
        [float(x) for x in args['ray_origin']],
        [float(x) for x in args['ray_dir']],
    )
    return {
        'ok': True,
        'hit': hit is not None,
        'instance_id': hit.instance_id if hit is not None else -1,
        't_enter': hit.t_enter if hit is not None else -1.0,
        't_exit': hit.t_exit if hit is not None else -1.0,
    }


def _tool_block_pcg_solve(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.solver.block_preconditioner import SparseSymmetricMatrix, solve_pcg

    mat = SparseSymmetricMatrix(
        int(args['n']),
        [int(r) for r in args['rows']],
        [int(c) for c in args['cols']],
        [float(v) for v in args['vals']],
    )
    rhs = np.asarray(args['rhs'], dtype=float)
    res = solve_pcg(
        mat,
        rhs,
        preconditioner=str(args.get('preconditioner', 'block_jacobi')),
        block_size=int(args.get('block_size', 3)),
    )
    return {
        'ok': True,
        'converged': res.converged,
        'iterations': res.iterations,
        'residual_norm': res.residual_norm,
        'relative_residual': res.relative_residual,
        'preconditioner': res.preconditioner,
        'dof': res.dof,
    }


def _tool_live_cad_loop_eval(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.ai.live_cad_loop import CadLoopSpec, run_live_cad_loop

    spec = CadLoopSpec(
        part_name=str(args.get('part_name', 'FlightBracket')),
        width_mm=float(args.get('width_mm', 60.0)),
        depth_mm=float(args.get('depth_mm', 40.0)),
        height_mm=float(args.get('height_mm', 12.0)),
        updated_height_mm=float(args.get('updated_height_mm', 15.0)),
        material=str(args.get('material', 'aluminum_6061')),
    )
    with tempfile.TemporaryDirectory(prefix='kf_mcp_cad_loop_') as tmpdir:
        rep = run_live_cad_loop(tmpdir, spec, run_occ=False)
    return {
        'ok': True,
        'part_name': rep.part_name,
        'n_turns': len(rep.turns),
        'all_passed': rep.all_passed,
        'canonical_sha256': rep.canonical_sha256,
    }


def tools_v26_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 110 MCP v26 tools."""
    return {
        'kenforma_boundary_surface_coons': _tool_boundary_surface_coons,
        'kenforma_heightmap_mesh_patch': _tool_heightmap_mesh_patch,
        'kenforma_gpu_lod_streaming': _tool_gpu_lod_streaming,
        'kenforma_gpu_bvh_ray_pick': _tool_gpu_bvh_ray_pick,
        'kenforma_block_pcg_solve': _tool_block_pcg_solve,
        'kenforma_live_cad_loop_eval': _tool_live_cad_loop_eval,
    }
