"""Pure-Python sandboxed MCP v29 tools (Sprint 129 Track 1).

Exposes 6 deterministic, zero-OCC MCP tools (170 -> 176 total):
1. ``kenforma_subd_to_nurbs``
2. ``kenforma_gear_train_synthesize``
3. ``kenforma_datum_scheme_validate``
4. ``kenforma_mate_graph_analyze``
5. ``kenforma_digital_thread_ledger``
6. ``kenforma_pipeline_profile``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V29_NAMES = (
    'kenforma_subd_to_nurbs',
    'kenforma_gear_train_synthesize',
    'kenforma_datum_scheme_validate',
    'kenforma_mate_graph_analyze',
    'kenforma_digital_thread_ledger',
    'kenforma_pipeline_profile',
)


def tools_v29_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 129 tools."""
    return [
        {
            'name': 'kenforma_subd_to_nurbs',
            'description': (
                'Refine a Catmull-Clark SubD box or quad-grid control cage with '
                'optional edge creases and evaluate exact limit points & normals.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'shape': {'type': 'string', 'enum': ['box', 'grid'], 'default': 'box'},
                    'lx_mm': {'type': 'number', 'default': 20.0},
                    'ly_mm': {'type': 'number', 'default': 20.0},
                    'lz_mm': {'type': 'number', 'default': 20.0},
                    'levels': {'type': 'integer', 'default': 2},
                    'crease_sharpness': {'type': 'number', 'default': 0.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_gear_train_synthesize',
            'description': (
                'Synthesize a multi-stage spur, helical, or planetary gear train '
                'meeting target ratio, center distance & AGMA 2101 safety balance.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'target_ratio': {'type': 'number'},
                    'input_torque_nm': {'type': 'number', 'default': 40.0},
                    'input_rpm': {'type': 'number', 'default': 1500.0},
                    'kind': {'type': 'string', 'enum': ['spur', 'helical', 'planetary'], 'default': 'spur'},
                    'max_stages': {'type': 'integer', 'default': 3},
                },
                'required': ['target_ratio'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_datum_scheme_validate',
            'description': (
                'Validate an ASME Y14.5 3-2-1 Datum Reference Frame for 6-DOF '
                'lock completeness, redundancy, and over-constraint.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'primary': {'type': 'object'},
                    'secondary': {'type': 'object'},
                    'tertiary': {'type': 'object'},
                },
                'required': ['primary'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_mate_graph_analyze',
            'description': (
                'Analyze an assembly mate graph for Grubler-Kutzbach mobility, '
                'kinematic loops, redundant mates, and rigid clusters.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'bodies': {'type': 'array', 'items': {'type': 'object'}},
                    'mates': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['bodies', 'mates'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_digital_thread_ledger',
            'description': (
                'Build a Merkle-hashed digital thread ledger linking source, '
                'B-Rep, FEA/DFM verdicts, STEP, SVG, and FAIR/BOM artifacts.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'part_id': {'type': 'string'},
                    'revision': {'type': 'string', 'default': 'A'},
                    'artifacts': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['part_id', 'artifacts'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_pipeline_profile',
            'description': (
                'Profile a list of named deterministic pipeline stages and emit '
                'hierarchical span summaries & Chrome-trace traceEvents JSON.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'stages': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['stages'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_subd_to_nurbs(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.features.subd_to_nurbs import (
        make_box_subd,
        make_quad_grid_subd,
        subd_to_nurbs,
    )

    shape = str(args.get('shape', 'box'))
    lx = float(args.get('lx_mm', 20.0))
    ly = float(args.get('ly_mm', 20.0))
    lz = float(args.get('lz_mm', 20.0))
    levels = int(args.get('levels', 2))
    sharp = float(args.get('crease_sharpness', 0.0))

    if shape == 'grid':
        cage = make_quad_grid_subd(nx=2, ny=2, sx=lx, sy=ly)
    else:
        creased = [(4, 5), (5, 6), (6, 7), (7, 4)] if sharp > 0.0 else ()
        cage = make_box_subd(lx, ly, lz, creased_edges=creased, crease_sharpness=sharp)

    res = subd_to_nurbs(cage, levels=levels, build_occ=False)
    return {
        'ok': True,
        'levels': res.levels,
        'vertex_count': res.vertex_count,
        'quad_count': res.quad_count,
        'bounding_box_mm': [list(res.bounding_box_mm[0]), list(res.bounding_box_mm[1])],
        'sha256': res.sha256,
    }


def _tool_gear_train_synthesize(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.gear_train_synthesizer import (
        GearStageKind,
        synthesize_gear_train,
    )

    kind_map = {
        'spur': GearStageKind.SPUR,
        'helical': GearStageKind.HELICAL,
        'planetary': GearStageKind.PLANETARY,
    }
    res = synthesize_gear_train(
        target_ratio=float(args['target_ratio']),
        input_torque_nm=float(args.get('input_torque_nm', 40.0)),
        input_rpm=float(args.get('input_rpm', 1500.0)),
        kind=kind_map[str(args.get('kind', 'spur'))],
        max_stages=int(args.get('max_stages', 3)),
    )
    return {
        'ok': True,
        'target_ratio': res.target_ratio,
        'achieved_ratio': round(res.achieved_ratio, 6),
        'ratio_error_pct': round(res.ratio_error_pct, 4),
        'n_stages': len(res.stages),
        'overall_efficiency': round(res.overall_efficiency, 5),
        'min_safety_bending': round(res.min_safety_bending, 4),
        'min_safety_contact': round(res.min_safety_contact, 4),
        'total_center_distance_mm': round(res.total_center_distance_mm, 4),
        'estimated_mass_kg': round(res.estimated_mass_kg, 4),
        'sha256': res.sha256,
    }


def _tool_datum_scheme_validate(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.drawing.datum_scheme_validator import (
        DatumFeatureKind,
        DatumFeatureSpec,
        DatumReferenceFrame,
        MaterialCondition,
        validate_datum_scheme,
    )

    def _parse_datum(d: dict[str, Any] | None) -> DatumFeatureSpec | None:
        if d is None:
            return None
        org = d.get('origin_mm', [0.0, 0.0, 0.0])
        nrm = d.get('normal_or_axis', [0.0, 0.0, 1.0])
        return DatumFeatureSpec(
            label=str(d['label']),
            kind=DatumFeatureKind(str(d.get('kind', 'plane'))),
            origin_mm=(float(org[0]), float(org[1]), float(org[2])),
            normal_or_axis=(float(nrm[0]), float(nrm[1]), float(nrm[2])),
            material_condition=MaterialCondition(str(d.get('material_condition', 'RFS'))),
        )

    primary = _parse_datum(args['primary'])
    assert primary is not None
    drf = DatumReferenceFrame(
        primary=primary,
        secondary=_parse_datum(args.get('secondary')),
        tertiary=_parse_datum(args.get('tertiary')),
    )
    res = validate_datum_scheme(drf)
    return {
        'ok': True,
        'drf_code': res.drf_code,
        'total_dof_locked': res.total_dof_locked,
        'remaining_dof_count': res.remaining_dof_count,
        'dof_locked_by_stage': list(res.dof_locked_by_stage),
        'is_fully_constrained': res.is_fully_constrained,
        'is_overconstrained': res.is_overconstrained,
        'issue_codes': [i.code for i in res.issues],
        'sha256': res.sha256,
    }


def _tool_mate_graph_analyze(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.mate_graph_analyzer import (
        AssemblyBodyNode,
        AssemblyMateEdge,
        analyze_mate_graph,
    )

    bodies = [
        AssemblyBodyNode(body_id=str(b['body_id']), grounded=bool(b.get('grounded', False)))
        for b in args['bodies']
    ]
    mates = [
        AssemblyMateEdge(
            mate_id=str(m['mate_id']),
            body_a=str(m['body_a']),
            body_b=str(m['body_b']),
            mate_type=str(m['mate_type']),
            dof_removed=int(m['dof_removed']) if m.get('dof_removed') is not None else None,
        )
        for m in args['mates']
    ]
    rep = analyze_mate_graph(bodies, mates)
    return {
        'ok': True,
        'n_bodies': rep.n_bodies,
        'n_grounded': rep.n_grounded,
        'n_mates': rep.n_mates,
        'grubler_mobility': rep.grubler_mobility,
        'n_kinematic_loops': len(rep.kinematic_loops),
        'n_redundant_mates': len(rep.redundant_mates),
        'n_rigid_clusters': len(rep.rigid_clusters),
        'is_overconstrained': rep.is_overconstrained,
    }


def _tool_digital_thread_ledger(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.plm.coupled_digital_thread import (
        DigitalThreadLedger,
        verify_merkle_proof,
    )

    ledger = DigitalThreadLedger(
        part_id=str(args['part_id']),
        revision=str(args.get('revision', 'A')),
    )
    first_id: str | None = None
    for art in args['artifacts']:
        aid = str(art['artifact_id'])
        if first_id is None:
            first_id = aid
        ledger.record_json(
            stage=str(art['stage']),
            artifact_id=aid,
            payload=art.get('payload', {}),
        )
    rep = ledger.build_report()
    proof_ok = False
    if first_id is not None:
        proof_ok = verify_merkle_proof(ledger.inclusion_proof(first_id))
    return {
        'ok': True,
        'part_id': rep.part_id,
        'revision': rep.revision,
        'merkle_root_hex': rep.merkle_root_hex,
        'artifact_count': rep.artifact_count,
        'chain_complete': rep.chain_complete,
        'missing_stages': list(rep.missing_stages),
        'first_proof_verified': proof_ok,
    }


def _tool_pipeline_profile(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.analysis.pipeline_profiler import PipelineProfiler

    tick_ns = [0]

    def _clock() -> int:
        return tick_ns[0]

    profiler = PipelineProfiler(clock_ns=_clock)
    for st in args['stages']:
        name = str(st['name'])
        cat = str(st.get('category', 'cad'))
        dur_us = float(st.get('duration_us', 100.0))
        with profiler.span(name, cat=cat):
            tick_ns[0] += int(round(max(1.0, dur_us) * 1000.0))

    summaries = profiler.summarize()
    trace = profiler.to_chrome_trace_dict()
    return {
        'ok': True,
        'n_stages': len(summaries),
        'total_us': round(sum(s.total_us for s in summaries), 3),
        'trace_event_count': len(trace.get('traceEvents', [])),
        'stages': [
            {'name': s.name, 'call_count': s.call_count, 'total_us': round(s.total_us, 3)}
            for s in summaries
        ],
    }


def tools_v29_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return mapping of tool name -> handler for MCP v29 tools."""
    return {
        'kenforma_subd_to_nurbs': _tool_subd_to_nurbs,
        'kenforma_gear_train_synthesize': _tool_gear_train_synthesize,
        'kenforma_datum_scheme_validate': _tool_datum_scheme_validate,
        'kenforma_mate_graph_analyze': _tool_mate_graph_analyze,
        'kenforma_digital_thread_ledger': _tool_digital_thread_ledger,
        'kenforma_pipeline_profile': _tool_pipeline_profile,
    }
