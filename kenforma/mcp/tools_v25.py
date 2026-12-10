"""Pure-Python sandboxed MCP v25 tools (Sprint 109 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (146 -> 152 total):
1. ``kenforma_display_state_material``
2. ``kenforma_freeze_ghost_audit``
3. ``kenforma_rapid_sketch_3d_path``
4. ``kenforma_part_feature_dag``
5. ``kenforma_aidl_ir_compile``
6. ``kenforma_sdf_live_preview``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V25_NAMES = (
    'kenforma_display_state_material',
    'kenforma_freeze_ghost_audit',
    'kenforma_rapid_sketch_3d_path',
    'kenforma_part_feature_dag',
    'kenforma_aidl_ir_compile',
    'kenforma_sdf_live_preview',
)


def tools_v25_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 109 tools."""
    return [
        {
            'name': 'kenforma_display_state_material',
            'description': (
                'Configure a named Display State with body/face RGBA, transparency, '
                'and display-mode overrides, resolving appearances and glTF 2.0 materials.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'state_name': {'type': 'string', 'default': 'Inspection'},
                    'linked_configuration': {'type': 'string'},
                    'body_overrides': {'type': 'object'},
                    'face_overrides': {'type': 'object'},
                    'query_body': {'type': 'string', 'default': 'Housing'},
                    'query_face': {'type': 'string'},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_freeze_ghost_audit',
            'description': (
                'Audit frozen-prefix rebuild plans and missing-reference ghost '
                'geometry, ranking active candidate faces for automatic re-attachment.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'old_faces': {'type': 'array', 'items': {'type': 'object'}},
                    'new_faces': {'type': 'array', 'items': {'type': 'object'}},
                    'downstream_refs': {'type': 'object'},
                },
                'required': ['old_faces', 'new_faces', 'downstream_refs'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_rapid_sketch_3d_path',
            'description': (
                'Run Rapid-Sketch line<->tangent-arc chain + Make Path G1 continuity '
                'check or evaluate 3D Sketch geometric relation residuals.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'mode': {'type': 'string', 'enum': ['rapid_path', 'relation_3d'], 'default': 'rapid_path'},
                    'commands': {'type': 'array', 'items': {'type': 'object'}},
                    'relation_kind': {'type': 'string'},
                    'points': {'type': 'array', 'items': {'type': 'array'}},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_part_feature_dag',
            'description': (
                'Build a Part FeatureDAG, apply rollback/suppression or param '
                'invalidation, and compute the minimal topological rebuild plan.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'features': {'type': 'array', 'items': {'type': 'object'}},
                    'suppress': {'type': 'array', 'items': {'type': 'string'}},
                    'invalidate': {'type': 'string'},
                },
                'required': ['features'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_aidl_ir_compile',
            'description': (
                'Validate, normalize, deduplicate, and compute canonical SHA-256 '
                'digest for a solver-agnostic AIDL IR parametric constraint graph.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'graph_id': {'type': 'string', 'default': 'sketch_ir'},
                    'parameters': {'type': 'array', 'items': {'type': 'object'}},
                    'entities': {'type': 'array', 'items': {'type': 'object'}},
                    'constraints': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['entities'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_sdf_live_preview',
            'description': (
                'Evaluate a CSG/SDF primitive or boolean tree and extract a fast '
                'Surface-Nets isosurface preview mesh with vertex/triangle counts.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'primitive': {'type': 'string', 'enum': ['sphere', 'box', 'cylinder', 'csg_subtract'], 'default': 'csg_subtract'},
                    'radius': {'type': 'number', 'default': 12.0},
                    'half_extent': {'type': 'number', 'default': 10.0},
                    'resolution': {'type': 'integer', 'default': 12},
                },
                'additionalProperties': False,
            },
        },
    ]


def _tool_display_state_material(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.part.display_state_engine import DisplayStateEngine, VisualOverride

    state_name = str(args.get('state_name', 'Inspection'))
    eng = DisplayStateEngine('Default')
    if state_name != 'Default':
        eng.create_state(state_name, linked_configuration=args.get('linked_configuration'))
        eng.activate(state_name)

    for bid, raw in (args.get('body_overrides') or {}).items():
        eng.set_body_override(str(bid), VisualOverride.from_dict(dict(raw)))
    for fid, raw in (args.get('face_overrides') or {}).items():
        eng.set_face_override(str(fid), VisualOverride.from_dict(dict(raw)))

    resolved = eng.resolve_appearance(str(args.get('query_body', 'Housing')), args.get('query_face'))
    mats = eng.export_gltf_materials()
    return {
        'ok': True,
        'active_state': eng.active_name,
        'resolved_rgba': list(resolved.rgba),
        'resolved_display_mode': resolved.display_mode,
        'resolved_transparency': resolved.transparency,
        'gltf_material_count': len(mats),
    }


def _tool_freeze_ghost_audit(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.part.freeze_ghosting import FaceDescriptor, FreezeGhostingManager

    def _to_fd(raw: dict[str, Any]) -> FaceDescriptor:
        c = raw['centroid_mm']
        n = raw['normal']
        return FaceDescriptor(
            face_id=str(raw['face_id']),
            feature_name=str(raw.get('feature_name', 'Feature')),
            surface_type=str(raw.get('surface_type', 'plane')),
            centroid_mm=(float(c[0]), float(c[1]), float(c[2])),
            normal=(float(n[0]), float(n[1]), float(n[2])),
            area_mm2=float(raw.get('area_mm2', 100.0)),
        )

    old_fds = [_to_fd(r) for r in args['old_faces']]
    new_fds = [_to_fd(r) for r in args['new_faces']]
    mgr = FreezeGhostingManager()
    mgr.record_active_faces(old_fds)
    ghosts = mgr.audit_references(dict(args['downstream_refs']), new_fds)
    suggestions: list[dict[str, Any]] = []
    for g in ghosts:
        cands = mgr.suggest_reattachments(g, new_fds, top_k=2)
        suggestions.append({
            'consumer_feature': g.consumer_feature,
            'missing_face_id': g.missing_face_id,
            'best_candidate': cands[0].candidate_face_id if cands else None,
            'best_score': cands[0].score if cands else 0.0,
        })
    return {
        'ok': True,
        'n_ghosts': len(ghosts),
        'suggestions': suggestions,
    }


def _tool_rapid_sketch_3d_path(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.sketch3d.sketch_workflow_parity import (
        RapidSketchSession,
        build_sketch_path,
        evaluate_3d_relation,
    )

    mode = str(args.get('mode', 'rapid_path'))
    if mode == 'rapid_path':
        sess = RapidSketchSession((0.0, 0.0))
        for cmd in args.get('commands') or [
            {'kind': 'line', 'end_xy_mm': [40.0, 0.0]},
            {'kind': 'tangent_arc', 'radius_mm': 10.0, 'sweep_deg': 90.0},
            {'kind': 'line', 'end_xy_mm': [50.0, 30.0]},
        ]:
            if cmd['kind'] == 'line':
                ex, ey = cmd['end_xy_mm']
                sess.add_line_to((float(ex), float(ey)))
            elif cmd['kind'] == 'tangent_arc':
                sess.toggle_tangent_arc()
                sess.add_tangent_arc(float(cmd['radius_mm']), float(cmd['sweep_deg']))
            else:
                raise ValueError(f'Unknown rapid_path command kind {cmd["kind"]!r}')
        path = build_sketch_path(sess.segments)
        return {
            'ok': True,
            'mode': 'rapid_path',
            'n_segments': path.n_segments,
            'total_length_mm': path.total_length_mm,
            'is_g1_continuous': path.is_g1_continuous,
            'max_tangent_jump_deg': path.max_tangent_jump_deg,
        }
    if mode == 'relation_3d':
        pts = [(float(p[0]), float(p[1]), float(p[2])) for p in args['points']]
        res = evaluate_3d_relation(str(args['relation_kind']), pts)
        return {
            'ok': True,
            'mode': 'relation_3d',
            'relation_kind': res.relation_kind,
            'residual_mm': res.residual_mm,
            'satisfied': res.satisfied,
        }
    raise ValueError(f'Unknown mode {mode!r}')


def _tool_part_feature_dag(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.part.feature_dag import FeatureDAG

    dag = FeatureDAG()
    for f in args['features']:
        dag.add_feature(
            str(f['name']),
            str(f.get('kind', 'extrude')),
            parents=tuple(str(p) for p in f.get('parents', ())),
            params=dict(f.get('params', {})),
        )
    for name in args.get('suppress') or ():
        dag.suppress(str(name))
    if args.get('invalidate'):
        for n in dag.topological_rebuild_plan():
            dag.mark_clean(n)
        dag.invalidate(str(args['invalidate']))
    plan = dag.topological_rebuild_plan()
    return {
        'ok': True,
        'n_features': len(args['features']),
        'rebuild_plan': list(plan),
        'n_to_rebuild': len(plan),
    }


def _tool_aidl_ir_compile(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.solver.aidl_ir import (
        AidlConstraint,
        AidlEntity,
        AidlGraph,
        AidlParameter,
        normalize_aidl_graph,
    )

    params = tuple(
        AidlParameter(name=str(p['name']), value=float(p['value']), unit=str(p.get('unit', 'mm')))
        for p in args.get('parameters', ())
    )
    ents = tuple(
        AidlEntity(
            entity_id=str(e['entity_id']),
            kind=str(e['kind']),
            coords=tuple(float(c) for c in e.get('coords', ())),
            refs=tuple(str(r) for r in e.get('refs', ())),
        )
        for e in args['entities']
    )
    cons = tuple(
        AidlConstraint(
            constraint_id=str(c['constraint_id']),
            kind=str(c['kind']),
            entities=tuple(str(e) for e in c['entities']),
            target_param=c.get('target_param'),
            target_value=float(c['target_value']) if c.get('target_value') is not None else None,
        )
        for c in args.get('constraints', ())
    )
    graph = AidlGraph(
        graph_id=str(args.get('graph_id', 'sketch_ir')),
        parameters=params,
        entities=ents,
        constraints=cons,
    )
    norm = normalize_aidl_graph(graph)
    return {
        'ok': True,
        'graph_id': norm.graph.graph_id,
        'n_entities': len(norm.graph.entities),
        'n_constraints': len(norm.graph.constraints),
        'duplicates_removed': norm.duplicates_removed,
        'canonical_sha256': norm.canonical_sha256,
    }


def _tool_sdf_live_preview(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.gpu.sdf_live_preview import (
        SdfBox,
        SdfCylinder,
        SdfSphere,
        SdfSubtract,
        extract_sdf_preview_mesh,
    )

    prim = str(args.get('primitive', 'csg_subtract'))
    r = float(args.get('radius', 12.0))
    he = float(args.get('half_extent', 10.0))
    res_n = int(args.get('resolution', 12))

    if prim == 'sphere':
        node: Any = SdfSphere(center=(0.0, 0.0, 0.0), radius=r)
    elif prim == 'box':
        node = SdfBox(center=(0.0, 0.0, 0.0), half_extents=(he, he, he))
    elif prim == 'cylinder':
        node = SdfCylinder(center=(0.0, 0.0, 0.0), radius=r, half_height=he)
    else:
        node = SdfSubtract(
            a=SdfBox(center=(0.0, 0.0, 0.0), half_extents=(he, he, he)),
            b=SdfSphere(center=(0.0, 0.0, 0.0), radius=0.75 * he),
        )

    bound = max(r, he) * 1.4
    mesh = extract_sdf_preview_mesh(
        node,
        (-bound, -bound, -bound),
        (bound, bound, bound),
        resolution=(res_n, res_n, res_n),
    )
    return {
        'ok': True,
        'primitive': prim,
        'n_vertices': int(mesh.vertices.shape[0]),
        'n_triangles': int(mesh.indices.shape[0]),
        'active_cells': mesh.active_cells,
    }


def tools_v25_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 109 MCP v25 tools."""
    return {
        'kenforma_display_state_material': _tool_display_state_material,
        'kenforma_freeze_ghost_audit': _tool_freeze_ghost_audit,
        'kenforma_rapid_sketch_3d_path': _tool_rapid_sketch_3d_path,
        'kenforma_part_feature_dag': _tool_part_feature_dag,
        'kenforma_aidl_ir_compile': _tool_aidl_ir_compile,
        'kenforma_sdf_live_preview': _tool_sdf_live_preview,
    }
