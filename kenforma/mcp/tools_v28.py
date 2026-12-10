"""Pure-Python sandboxed MCP v28 tools (Sprint 120 Track 2).

Exposes 6 deterministic, zero-OCC MCP tools (164 -> 170 total):
1. ``kenforma_harness_3d_nailboard``
2. ``kenforma_drawing_section_detail``
3. ``kenforma_step_ap242_assembly``
4. ``kenforma_spatial_hash_clash``
5. ``kenforma_step_stream_browse``
6. ``kenforma_cad_session_replay``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Callable

TOOLS_V28_NAMES = (
    'kenforma_harness_3d_nailboard',
    'kenforma_drawing_section_detail',
    'kenforma_step_ap242_assembly',
    'kenforma_spatial_hash_clash',
    'kenforma_step_stream_browse',
    'kenforma_cad_session_replay',
)


def tools_v28_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 120 tools."""
    return [
        {
            'name': 'kenforma_harness_3d_nailboard',
            'description': (
                'Route a 3D electrical wire harness, audit bundle OD & minimum bend '
                'radii, compute wire cut-lengths, and flatten 2D nailboard branches.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'harness_name': {'type': 'string', 'default': 'MainHarness'},
                    'segments': {'type': 'array', 'items': {'type': 'object'}},
                    'wires': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['segments', 'wires'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_drawing_section_detail',
            'description': (
                'Compose stepped/aligned section views with ANSI/ISO cross-hatching, '
                'detail zoom bubbles, break-out masks, and standalone SVG output.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'label': {'type': 'string', 'default': 'A'},
                    'mode': {'type': 'string', 'enum': ['full', 'stepped', 'aligned'], 'default': 'stepped'},
                    'hatch_pattern': {'type': 'string', 'default': 'ansi31_steel'},
                    'detail_scale': {'type': 'number', 'default': 3.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_step_ap242_assembly',
            'description': (
                'Serialize a hierarchical STEP AP242 assembly with transforms, '
                'colors, materials & semantic PMI and verify SHA-256 round-trip.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'part_number': {'type': 'string', 'default': 'ASM-242'},
                    'name': {'type': 'string', 'default': 'RootAssembly'},
                    'children': {'type': 'array', 'items': {'type': 'object'}},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_spatial_hash_clash',
            'description': (
                'Run O(N) vectorized spatial-hash or sweep-and-prune broadphase '
                'clash detection across 3D assembly AABBs.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'aabb_min': {'type': 'array', 'items': {'type': 'array'}},
                    'aabb_max': {'type': 'array', 'items': {'type': 'array'}},
                    'tolerance_mm': {'type': 'number', 'default': 0.0},
                    'method': {'type': 'string', 'enum': ['spatial_hash', 'sweep_and_prune'], 'default': 'spatial_hash'},
                },
                'required': ['aabb_min', 'aabb_max'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_step_stream_browse',
            'description': (
                'Index a STEP AP214/AP242 stream in O(N) single-pass mode to '
                'extract entity counts, schema, product nodes & NAUO assembly links.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'step_text': {'type': 'string'},
                },
                'required': ['step_text'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_cad_session_replay',
            'description': (
                'Replay an event-sourced multi-agent CAD edit log with Lamport '
                'clocks and verify shuffle-invariant SHA-256 determinism.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'events': {'type': 'array', 'items': {'type': 'object'}},
                    'n_shuffles': {'type': 'integer', 'default': 5},
                },
                'required': ['events'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_harness_3d_nailboard(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.routing.harness_3d_router import (
        HarnessSegment3D,
        HarnessWireSpec,
        route_3d_harness,
    )

    segs = [
        HarnessSegment3D(
            segment_id=str(s['segment_id']),
            waypoints_mm=tuple((float(p[0]), float(p[1]), float(p[2])) for p in s['waypoints_mm']),
            clip_count=int(s.get('clip_count', 2)),
            splice_node_id=s.get('splice_node_id'),
        )
        for s in args['segments']
    ]
    wires = [
        HarnessWireSpec(
            wire_id=str(w['wire_id']),
            awg=int(w['awg']),
            from_pin=str(w['from_pin']),
            to_pin=str(w['to_pin']),
            segment_ids=tuple(str(sid) for sid in w['segment_ids']),
            color=str(w.get('color', 'RED')),
        )
        for w in args['wires']
    ]
    rep = route_3d_harness(str(args.get('harness_name', 'MainHarness')), segs, wires)
    return {
        'ok': True,
        'total_bundle_length_mm': rep.total_bundle_length_mm,
        'total_wire_mass_g': rep.total_wire_mass_g,
        'all_bend_radii_ok': rep.all_bend_radii_ok,
        'n_nailboard_branches': len(rep.nailboard_branches),
        'n_wires': len(rep.wire_cut_list),
    }


def _tool_drawing_section_detail(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.drawing.section_detail_composer import (
        BreakoutMaskSpec,
        DetailBubbleSpec,
        SectionCutSpec,
        compose_section_detail_svg,
    )

    sec = SectionCutSpec(
        label=str(args.get('label', 'A')),
        mode=str(args.get('mode', 'stepped')),
        hatch_pattern=str(args.get('hatch_pattern', 'ansi31_steel')),
    )
    det = DetailBubbleSpec(label='B', scale_factor=float(args.get('detail_scale', 3.0)))
    bo = BreakoutMaskSpec(mask_id='BO_1')
    res = compose_section_detail_svg(sec, details=[det], breakouts=[bo])
    return {
        'ok': True,
        'section_mode': res.section_mode,
        'hatch_pattern': res.hatch_pattern,
        'n_hatch_lines': res.n_hatch_lines,
        'breakout_area_mm2': res.breakout_area_mm2,
        'svg_bytes': len(res.svg_text.encode('utf-8')),
    }


def _tool_step_ap242_assembly(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.export.step_ap242_assembly import (
        Ap242AssemblyNode,
        Ap242PmiCallout,
        format_step_ap242_assembly,
        read_step_ap242_assembly,
    )

    children = tuple(
        Ap242AssemblyNode(
            part_number=str(ch['part_number']),
            name=str(ch['name']),
            material=str(ch.get('material', 'AL-6061-T6')),
            translation_mm=tuple(float(x) for x in ch.get('translation_mm', (0.0, 0.0, 0.0))),  # type: ignore[arg-type]
            pmi_callouts=tuple(
                Ap242PmiCallout(
                    callout_id=str(p['callout_id']),
                    characteristic=str(p['characteristic']),
                    tolerance_mm=float(p['tolerance_mm']),
                )
                for p in ch.get('pmi_callouts', ())
            ),
        )
        for ch in args.get('children', ())
    )
    root = Ap242AssemblyNode(
        part_number=str(args.get('part_number', 'ASM-242')),
        name=str(args.get('name', 'RootAssembly')),
        children=children,
    )
    txt = format_step_ap242_assembly(root)
    doc = read_step_ap242_assembly(txt)
    return {
        'ok': True,
        'schema': doc.schema,
        'total_nodes': doc.total_nodes,
        'total_pmi_callouts': doc.total_pmi_callouts,
        'canonical_sha256': doc.canonical_sha256,
    }


def _tool_spatial_hash_clash(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.assembly.spatial_hash_broadphase import (
        spatial_hash_broadphase,
        sweep_and_prune_broadphase,
    )

    bmin = np.asarray(args['aabb_min'], dtype=float)
    bmax = np.asarray(args['aabb_max'], dtype=float)
    tol = float(args.get('tolerance_mm', 0.0))
    method = str(args.get('method', 'spatial_hash'))
    if method == 'sweep_and_prune':
        res = sweep_and_prune_broadphase(bmin, bmax, tolerance_mm=tol)
    else:
        res = spatial_hash_broadphase(bmin, bmax, tolerance_mm=tol)
    return {
        'ok': True,
        'method': res.method,
        'part_count': res.part_count,
        'n_clash_pairs': len(res.pairs),
        'pairs': [[int(a), int(b)] for a, b in res.pairs],
    }


def _tool_step_stream_browse(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.export.step_stream_index import index_step_stream

    with tempfile.TemporaryDirectory(prefix='kf_step_idx_') as tmpdir:
        p = Path(tmpdir) / 'stream.stp'
        p.write_text(str(args['step_text']), encoding='utf-8')
        idx = index_step_stream(p)
    return {
        'ok': True,
        'schema_name': idx.schema_name,
        'total_entities': idx.total_entities,
        'n_products': len(idx.products),
        'n_assembly_links': len(idx.assembly_links),
        'type_counts': dict(idx.type_counts),
    }


def _tool_cad_session_replay(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.ai.cad_session_replay import (
        CadEditEvent,
        replay_session,
        verify_replay_determinism,
    )

    events = [
        CadEditEvent(
            event_id=str(e['event_id']),
            agent_id=str(e['agent_id']),
            lamport_ts=int(e['lamport_ts']),
            op=str(e['op']),
            target_id=str(e['target_id']),
            payload=dict(e.get('payload', {})),
        )
        for e in args['events']
    ]
    replayed = replay_session(events)
    det = verify_replay_determinism(events, n_shuffles=int(args.get('n_shuffles', 5)))
    return {
        'ok': True,
        'event_count': replayed.event_count,
        'n_features': len(replayed.features),
        'deterministic': det.deterministic,
        'runs_verified': det.runs_verified,
        'state_sha256': replayed.state_sha256,
    }


def tools_v28_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 6 Sprint 120 MCP v28 tools."""
    return {
        'kenforma_harness_3d_nailboard': _tool_harness_3d_nailboard,
        'kenforma_drawing_section_detail': _tool_drawing_section_detail,
        'kenforma_step_ap242_assembly': _tool_step_ap242_assembly,
        'kenforma_spatial_hash_clash': _tool_spatial_hash_clash,
        'kenforma_step_stream_browse': _tool_step_stream_browse,
        'kenforma_cad_session_replay': _tool_cad_session_replay,
    }
