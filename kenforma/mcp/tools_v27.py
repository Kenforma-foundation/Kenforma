"""Pure-Python sandboxed MCP v27 tools (Sprint 119 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (158 -> 164 total):
1. ``kenforma_nurbs_class_a_eval``
2. ``kenforma_pid_pipe_autoroute``
3. ``kenforma_multibody_dynamics_sim``
4. ``kenforma_param_equations_eval``
5. ``kenforma_sketch_conflict_explain``
6. ``kenforma_gpu_meshlet_cull``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V27_NAMES = (
    'kenforma_nurbs_class_a_eval',
    'kenforma_pid_pipe_autoroute',
    'kenforma_multibody_dynamics_sim',
    'kenforma_param_equations_eval',
    'kenforma_sketch_conflict_explain',
    'kenforma_gpu_meshlet_cull',
)


def tools_v27_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 119 tools."""
    return [
        {
            'name': 'kenforma_nurbs_class_a_eval',
            'description': (
                'Analyze a Class-A NURBS surface patch (Gaussian/mean curvature, '
                'zebra reflection continuity, curvature comb) or fair a control polygon.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['surface', 'fair_curve'], 'default': 'surface'},
                    'span_u_mm': {'type': 'number', 'default': 50.0},
                    'span_v_mm': {'type': 'number', 'default': 40.0},
                    'crown_mm': {'type': 'number', 'default': 10.0},
                    'n_zebra_stripes': {'type': 'integer', 'default': 12},
                    'ctrl_pts': {'type': 'array', 'items': {'type': 'array'}},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_pid_pipe_autoroute',
            'description': (
                'Auto-route 3D orthogonal/45-deg pipe runs from a P&ID netlist '
                'around AABB obstacles with gravity slope and spool BOM.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'runs': {'type': 'array', 'items': {'type': 'object'}},
                    'obstacles': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['runs'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_multibody_dynamics_sim',
            'description': (
                'Simulate 2D constrained multibody rigid-body dynamics with gravity, '
                'springs/dampers, motor torque & Baumgarte KKT joint stabilization.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'bodies': {'type': 'array', 'items': {'type': 'object'}},
                    'joints': {'type': 'array', 'items': {'type': 'object'}},
                    'springs': {'type': 'array', 'items': {'type': 'object'}},
                    'dt_s': {'type': 'number', 'default': 0.002},
                    'n_steps': {'type': 'integer', 'default': 100},
                },
                'required': ['bodies'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_param_equations_eval',
            'description': (
                'Safely evaluate a parametric equation DAG with unit metadata and '
                'optional configuration design-table overrides.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'equations': {'type': 'array', 'items': {'type': 'object'}},
                    'overrides': {'type': 'object'},
                    'config_name': {'type': 'string', 'default': 'Default'},
                },
                'required': ['equations'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_sketch_conflict_explain',
            'description': (
                'Diagnose over-constrained or conflicting sketch constraint systems '
                'via Jacobian SVD left-nullspace clusters and suggest minimal removals.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'jacobian': {'type': 'array', 'items': {'type': 'array'}},
                    'residuals': {'type': 'array', 'items': {'type': 'number'}},
                    'constraint_ids': {'type': 'array', 'items': {'type': 'string'}},
                },
                'required': ['jacobian', 'residuals', 'constraint_ids'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_gpu_meshlet_cull',
            'description': (
                'Decompose a triangle mesh into 64-triangle GPU meshlets and run '
                'normal-cone backface + SSE LOD cluster culling.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'vertices': {'type': 'array', 'items': {'type': 'array'}},
                    'indices': {'type': 'array', 'items': {'type': 'array'}},
                    'camera_pos': {'type': 'array', 'items': {'type': 'number'}},
                    'max_tris_per_meshlet': {'type': 'integer', 'default': 64},
                },
                'required': ['vertices', 'indices', 'camera_pos'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_nurbs_class_a_eval(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.features.nurbs_class_a import (
        analyze_class_a_surface,
        fair_control_polygon,
    )

    mode = str(args.get('mode', 'surface'))
    if mode == 'fair_curve':
        pts = np.asarray(args['ctrl_pts'], dtype=float)
        _, e0, e1 = fair_control_polygon(pts, iterations=8, alpha=0.25)
        return {
            'ok': True,
            'mode': 'fair_curve',
            'energy_before': e0,
            'energy_after': e1,
            'energy_reduction_pct': 100.0 * (1.0 - e1 / max(e0, 1e-12)),
        }

    su = float(args.get('span_u_mm', 50.0))
    sv = float(args.get('span_v_mm', 40.0))
    crown = float(args.get('crown_mm', 10.0))
    u = np.linspace(-0.5 * su, 0.5 * su, 11)
    v = np.linspace(-0.5 * sv, 0.5 * sv, 11)
    uu, vv = np.meshgrid(u, v, indexing='ij')
    zz = crown * np.cos(uu * 0.04) * np.cos(vv * 0.05)
    grid = np.stack([uu, vv, zz], axis=-1)
    rep = analyze_class_a_surface(grid, n_zebra_stripes=int(args.get('n_zebra_stripes', 12)))
    return {
        'ok': True,
        'mode': 'surface',
        'surface_area_mm2': rep.surface_area_mm2,
        'max_gaussian_k': rep.max_gaussian_k,
        'max_mean_h': rep.max_mean_h,
        'zebra_continuity_score': rep.zebra_continuity_score,
    }


def _tool_pid_pipe_autoroute(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.routing.pid_autorouter import (
        KeepoutBox3D,
        PidPipeRunSpec,
        autoroute_pid_netlist,
    )

    runs = [
        PidPipeRunSpec(
            line_id=str(r['line_id']),
            start_xyz_mm=tuple(float(x) for x in r['start_xyz_mm']),  # type: ignore[arg-type]
            end_xyz_mm=tuple(float(x) for x in r['end_xyz_mm']),  # type: ignore[arg-type]
            pipe_od_mm=float(r.get('pipe_od_mm', 48.3)),
            gravity_slope_pct=float(r.get('gravity_slope_pct', 0.0)),
            grid_step_mm=float(r.get('grid_step_mm', 50.0)),
        )
        for r in args['runs']
    ]
    obs = [
        KeepoutBox3D(
            obstacle_id=str(o['obstacle_id']),
            min_xyz_mm=tuple(float(x) for x in o['min_xyz_mm']),  # type: ignore[arg-type]
            max_xyz_mm=tuple(float(x) for x in o['max_xyz_mm']),  # type: ignore[arg-type]
        )
        for o in args.get('obstacles', ())
    ]
    rep = autoroute_pid_netlist(runs, obs)
    return {
        'ok': True,
        'n_lines': rep.n_lines,
        'total_pipe_length_mm': rep.total_pipe_length_mm,
        'total_elbows': rep.total_elbows,
        'all_clear': rep.all_clear,
    }


def _tool_multibody_dynamics_sim(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.rigid_body_dynamics import (
        DistanceJoint2D,
        RigidBody2D,
        SpringDamper2D,
        simulate_multibody_dynamics,
    )

    bodies = [
        RigidBody2D(
            body_id=str(b['body_id']),
            mass_kg=float(b['mass_kg']),
            pos_xy_m=(float(b['pos_xy_m'][0]), float(b['pos_xy_m'][1])),
            fixed=bool(b.get('fixed', False)),
        )
        for b in args['bodies']
    ]
    joints = [
        DistanceJoint2D(
            joint_id=str(j['joint_id']),
            body_a=int(j['body_a']),
            body_b=int(j.get('body_b', -1)),
            length_m=float(j['length_m']),
            anchor_xy_m=tuple(float(x) for x in j.get('anchor_xy_m', (0.0, 0.0))),  # type: ignore[arg-type]
        )
        for j in args.get('joints', ())
    ]
    springs = [
        SpringDamper2D(
            body_a=int(s['body_a']),
            body_b=int(s.get('body_b', -1)),
            stiffness_n_m=float(s['stiffness_n_m']),
            damping_n_s_m=float(s.get('damping_n_s_m', 0.0)),
            rest_length_m=float(s['rest_length_m']),
        )
        for s in args.get('springs', ())
    ]
    res = simulate_multibody_dynamics(
        bodies,
        springs=springs,
        joints=joints,
        dt_s=float(args.get('dt_s', 0.002)),
        n_steps=int(args.get('n_steps', 100)),
    )
    return {
        'ok': True,
        'n_steps': res.n_steps,
        'max_constraint_error_m': res.max_constraint_error_m,
        'peak_joint_reaction_n': res.peak_joint_reaction_n,
        'final_total_energy_j': res.final_total_energy_j,
    }


def _tool_param_equations_eval(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.part.param_equations_engine import ParamEquation, solve_param_equations

    eqs = [
        ParamEquation(
            name=str(e['name']),
            expression=str(e['expression']),
            unit=str(e.get('unit', 'mm')),
        )
        for e in args['equations']
    ]
    ov = {str(k): float(v) for k, v in (args.get('overrides') or {}).items()}
    res = solve_param_equations(eqs, overrides=ov or None, config_name=str(args.get('config_name', 'Default')))
    return {
        'ok': True,
        'config_name': res.config_name,
        'values': dict(res.values),
        'evaluation_order': list(res.evaluation_order),
    }


def _tool_sketch_conflict_explain(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.solver.conflict_explainer import diagnose_constraint_conflicts

    jac = np.asarray(args['jacobian'], dtype=float)
    res_vec = np.asarray(args['residuals'], dtype=float)
    cids = [str(c) for c in args['constraint_ids']]
    rep = diagnose_constraint_conflicts(jac, res_vec, cids)
    return {
        'ok': True,
        'health': rep.health,
        'jacobian_rank': rep.jacobian_rank,
        'degrees_of_freedom': rep.degrees_of_freedom,
        'n_conflicting_clusters': rep.n_conflicting_clusters,
        'n_redundant_clusters': rep.n_redundant_clusters,
        'recommended_removals': list(rep.recommended_removals),
    }


def _tool_gpu_meshlet_cull(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.gpu.meshlet_cluster_culler import (
        cull_meshlet_clusters,
        decompose_meshlets,
    )

    verts = np.asarray(args['vertices'], dtype=float)
    tris = np.asarray(args['indices'], dtype=int)
    clusters = decompose_meshlets(verts, tris, max_tris_per_meshlet=int(args.get('max_tris_per_meshlet', 64)))
    cam = [float(x) for x in args['camera_pos']]
    res = cull_meshlet_clusters(clusters, cam)
    return {
        'ok': True,
        'total_meshlets': res.total_meshlets,
        'visible_meshlets': len(res.visible_meshlet_ids),
        'visible_triangles': res.visible_triangles,
        'culled_normal_cone': res.culled_normal_cone,
    }


def tools_v27_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 119 MCP v27 tools."""
    return {
        'kenforma_nurbs_class_a_eval': _tool_nurbs_class_a_eval,
        'kenforma_pid_pipe_autoroute': _tool_pid_pipe_autoroute,
        'kenforma_multibody_dynamics_sim': _tool_multibody_dynamics_sim,
        'kenforma_param_equations_eval': _tool_param_equations_eval,
        'kenforma_sketch_conflict_explain': _tool_sketch_conflict_explain,
        'kenforma_gpu_meshlet_cull': _tool_gpu_meshlet_cull,
    }
