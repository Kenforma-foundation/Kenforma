"""Pure-Python sandboxed MCP v24 Track A/B/C tools (Sprint 100 Track 2).

Exposes 6 deterministic, zero-OCC MCP tools (140 -> 146 total):
1. ``kenforma_parasolid_xt_bridge``
2. ``kenforma_route_assembly_bom``
3. ``kenforma_intersect_cavity_spec``
4. ``kenforma_gpu_hiz_mdi_cull``
5. ``kenforma_sparse_se3_mate_solve``
6. ``kenforma_canonical_engine_registry``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

import math
from typing import Any, Callable

TOOLS_V24_NAMES = (
    'kenforma_parasolid_xt_bridge',
    'kenforma_route_assembly_bom',
    'kenforma_intersect_cavity_spec',
    'kenforma_gpu_hiz_mdi_cull',
    'kenforma_sparse_se3_mate_solve',
    'kenforma_canonical_engine_registry',
)


def tools_v24_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 100 tools."""
    return [
        {
            'name': 'kenforma_parasolid_xt_bridge',
            'description': (
                'Serialize analytic B-Rep bodies (BOX/CYLINDER/SPHERE/CONE) to '
                'Parasolid .x_t ASCII transmit format and verify round-trip parse.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'bodies': {'type': 'array', 'items': {'type': 'object'}},
                    'schema_version': {'type': 'string', 'default': 'SCH_3500137_35000'},
                },
                'required': ['bodies'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_route_assembly_bom',
            'description': (
                'Build a multi-branch piping route sub-assembly with automatic '
                'elbows/tees, spool splitting, route BOM, and clash detection.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'assembly_name': {'type': 'string', 'default': 'ProcessHeader'},
                    'branches': {'type': 'array', 'items': {'type': 'object'}},
                    'max_spool_length_mm': {'type': 'number', 'default': 3000.0},
                    'min_clearance_mm': {'type': 'number', 'default': 10.0},
                },
                'required': ['branches'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_intersect_cavity_spec',
            'description': (
                'Compute internal fluid cavity volume, enclosure volume, wetted '
                'surface area, and fill fraction for a hollowed box or cylinder shell.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'enclosure_kind': {'type': 'string', 'enum': ['box', 'cylinder'], 'default': 'box'},
                    'outer_dims_mm': {'type': 'array', 'items': {'type': 'number'}},
                    'wall_thickness_mm': {'type': 'number', 'default': 4.0},
                },
                'required': ['outer_dims_mm'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_gpu_hiz_mdi_cull',
            'description': (
                'Run vectorized frustum + optional Hi-Z occlusion culling and '
                'Multi-Draw Indirect (MDI) command-buffer compaction on instances.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'centers': {'type': 'array', 'items': {'type': 'array'}},
                    'radii': {'type': 'array', 'items': {'type': 'number'}},
                    'mesh_ids': {'type': 'array', 'items': {'type': 'integer'}},
                    'view_proj': {'type': 'array', 'items': {'type': 'array'}},
                },
                'required': ['centers', 'radii', 'mesh_ids'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_sparse_se3_mate_solve',
            'description': (
                'Solve a 3D rigid-body assembly mate graph via block-sparse '
                'Lie-algebra SE(3) Gauss-Newton with active-set limit projection.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'initial_translations': {'type': 'array', 'items': {'type': 'array'}},
                    'mates': {'type': 'array', 'items': {'type': 'object'}},
                    'max_iterations': {'type': 'integer', 'default': 40},
                    'tol': {'type': 'number', 'default': 1e-6},
                },
                'required': ['initial_translations', 'mates'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_canonical_engine_registry',
            'description': (
                'Query the canonical engineering engine registry: list authoritative '
                'engines by discipline or resolve any canonical name / legacy alias.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'action': {'type': 'string', 'enum': ['list', 'resolve'], 'default': 'list'},
                    'discipline': {'type': 'string'},
                    'name_or_alias': {'type': 'string'},
                },
                'additionalProperties': False,
            },
        },
    ]


def _tool_parasolid_xt_bridge(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.export.parasolid_bridge import (
        ParasolidBody,
        format_parasolid_xt,
        parse_parasolid_xt,
    )

    bodies = [
        ParasolidBody(
            name=str(b['name']),
            primitive=str(b['primitive']),
            params_mm=tuple(float(x) for x in b['params_mm']),
            origin_mm=tuple(float(x) for x in b.get('origin_mm', (0.0, 0.0, 0.0))),  # type: ignore[arg-type]
            axis=tuple(float(x) for x in b.get('axis', (0.0, 0.0, 1.0))),  # type: ignore[arg-type]
        )
        for b in args['bodies']
    ]
    xt_text = format_parasolid_xt(bodies, schema_version=str(args.get('schema_version', 'SCH_3500137_35000')))
    parsed = parse_parasolid_xt(xt_text)
    return {
        'ok': True,
        'schema_version': parsed.schema_version,
        'units': parsed.units,
        'n_bodies': len(parsed.bodies),
        'total_volume_mm3': parsed.total_volume_mm3,
        'xt_line_count': len(xt_text.splitlines()),
    }


def _tool_route_assembly_bom(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.routing.route_assembly import RouteBranchSpec, build_route_assembly

    branches = [
        RouteBranchSpec(
            branch_id=str(br['branch_id']),
            waypoints_mm=tuple(
                (float(p[0]), float(p[1]), float(p[2])) for p in br['waypoints_mm']
            ),
            od_mm=float(br.get('od_mm', 60.3)),
            wall_mm=float(br.get('wall_mm', 3.91)),
            bend_radius_mm=float(br.get('bend_radius_mm', 90.0)),
            material=str(br.get('material', 'ss_316l')),
        )
        for br in args['branches']
    ]
    res = build_route_assembly(
        str(args.get('assembly_name', 'ProcessHeader')),
        branches,
        max_spool_length_mm=float(args.get('max_spool_length_mm', 3000.0)),
        min_clearance_mm=float(args.get('min_clearance_mm', 10.0)),
    )
    return {
        'ok': True,
        'assembly_name': res.assembly_name,
        'branch_count': res.branch_count,
        'total_pipe_length_mm': res.total_pipe_length_mm,
        'total_mass_kg': res.total_mass_kg,
        'n_fittings': len(res.fittings),
        'n_spools': len(res.spools),
        'bom_rows': len(res.bom),
        'clash_free': res.clash_free,
    }


def _tool_intersect_cavity_spec(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.features.intersect_cavity import FluidCavityResult

    kind = str(args.get('enclosure_kind', 'box'))
    dims = [float(x) for x in args['outer_dims_mm']]
    t = float(args.get('wall_thickness_mm', 4.0))
    if t <= 0.0:
        raise ValueError('wall_thickness_mm must be positive')

    if kind == 'box':
        if len(dims) != 3 or any(d <= 2.0 * t for d in dims):
            raise ValueError('box outer_dims_mm requires [lx, ly, lz] each > 2 * wall_thickness_mm')
        lx, ly, lz = dims
        ix, iy, iz = lx - 2.0 * t, ly - 2.0 * t, lz - 2.0 * t
        v_out = lx * ly * lz
        v_cav = ix * iy * iz
        wetted = 2.0 * (ix * iy + iy * iz + iz * ix)
    elif kind == 'cylinder':
        if len(dims) != 2 or dims[0] <= t or dims[1] <= 2.0 * t:
            raise ValueError('cylinder outer_dims_mm requires [radius, height] > wall thickness')
        r_o, h_o = dims
        r_i, h_i = r_o - t, h_o - 2.0 * t
        v_out = math.pi * r_o * r_o * h_o
        v_cav = math.pi * r_i * r_i * h_i
        wetted = 2.0 * math.pi * r_i * h_i + 2.0 * math.pi * r_i * r_i
    else:
        raise ValueError(f'Unknown enclosure_kind {kind!r}')

    res = FluidCavityResult(
        shape=None,
        is_valid=True,
        cavity_volume_mm3=v_cav,
        enclosure_volume_mm3=v_out - v_cav,
        wetted_surface_area_mm2=wetted,
        fill_fraction=v_cav / v_out,
    )
    return {
        'ok': True,
        'enclosure_kind': kind,
        'cavity_volume_mm3': res.cavity_volume_mm3,
        'enclosure_volume_mm3': res.enclosure_volume_mm3,
        'wetted_surface_area_mm2': res.wetted_surface_area_mm2,
        'fill_fraction': res.fill_fraction,
    }


def _tool_gpu_hiz_mdi_cull(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.gpu.hiz_mdi_culler import MeshDrawTemplate, cull_and_compact_instances

    centers = np.asarray(args['centers'], dtype=float)
    radii = np.asarray(args['radii'], dtype=float)
    mesh_ids = np.asarray(args['mesh_ids'], dtype=int)
    vp = np.asarray(args['view_proj'], dtype=float) if 'view_proj' in args else np.eye(4, dtype=float)
    templates = {int(m): MeshDrawTemplate(mesh_id=int(m), index_count=36) for m in set(mesh_ids.tolist())}
    res = cull_and_compact_instances(centers, radii, mesh_ids, templates, vp)
    return {
        'ok': True,
        'total_instances': res.total_instances,
        'frustum_survivors': res.frustum_survivors,
        'culled_frustum': res.culled_frustum,
        'n_mdi_commands': len(res.mdi_commands),
    }


def _tool_sparse_se3_mate_solve(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.assembly.sparse_se3_solver import (
        MateConstraintSE3,
        SE3Pose,
        solve_sparse_se3_mates,
    )

    poses = [
        SE3Pose(rotation=np.eye(3, dtype=float), translation=np.asarray(t, dtype=float))
        for t in args['initial_translations']
    ]
    mates = [
        MateConstraintSE3(
            kind=str(m['kind']),
            body1=int(m['body1']),
            body2=int(m.get('body2', -1)),
            p1=tuple(float(x) for x in m.get('p1', (0.0, 0.0, 0.0))),  # type: ignore[arg-type]
            p2=tuple(float(x) for x in m.get('p2', (0.0, 0.0, 0.0))),  # type: ignore[arg-type]
            axis1=tuple(float(x) for x in m.get('axis1', (0.0, 0.0, 1.0))),  # type: ignore[arg-type]
            axis2=tuple(float(x) for x in m.get('axis2', (0.0, 0.0, 1.0))),  # type: ignore[arg-type]
            value=float(m.get('value', 0.0)),
            min_limit=float(m.get('min_limit', -1e9)),
            max_limit=float(m.get('max_limit', 1e9)),
            weight=float(m.get('weight', 1.0)),
        )
        for m in args['mates']
    ]
    res = solve_sparse_se3_mates(
        poses,
        mates,
        max_iterations=int(args.get('max_iterations', 40)),
        tol=float(args.get('tol', 1e-6)),
    )
    return {
        'ok': True,
        'converged': res.converged,
        'iterations': res.iterations,
        'residual_norm': res.residual_norm,
        'max_error': res.max_error,
        'num_equations': res.num_equations,
    }


def _tool_canonical_engine_registry(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.analysis.canonical_registry import (
        list_canonical_engines,
        resolve_engine,
    )

    action = str(args.get('action', 'list'))
    if action == 'list':
        disc = args.get('discipline')
        entries = list_canonical_engines(discipline=str(disc) if disc is not None else None)
        return {
            'ok': True,
            'action': 'list',
            'count': len(entries),
            'canonical_names': [e.canonical_name for e in entries],
        }
    if action == 'resolve':
        entry = resolve_engine(str(args['name_or_alias']))
        return {
            'ok': True,
            'action': 'resolve',
            'canonical_name': entry.canonical_name,
            'discipline': entry.discipline,
            'module_path': entry.module_path,
            'entrypoint': entry.entrypoint,
            'aliases': list(entry.aliases),
        }
    raise ValueError(f'Unknown action {action!r}; expected list or resolve')


def tools_v24_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 100 MCP v24 tools."""
    return {
        'kenforma_parasolid_xt_bridge': _tool_parasolid_xt_bridge,
        'kenforma_route_assembly_bom': _tool_route_assembly_bom,
        'kenforma_intersect_cavity_spec': _tool_intersect_cavity_spec,
        'kenforma_gpu_hiz_mdi_cull': _tool_gpu_hiz_mdi_cull,
        'kenforma_sparse_se3_mate_solve': _tool_sparse_se3_mate_solve,
        'kenforma_canonical_engine_registry': _tool_canonical_engine_registry,
    }
