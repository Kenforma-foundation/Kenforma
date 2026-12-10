"""Pure-Python sandboxed MCP v30 tools (Sprint 130 Track 2).

Exposes 6 deterministic, zero-OCC MCP tools (176 -> 182 total):
1. ``kenforma_forming_die_plan``
2. ``kenforma_harness_emc_audit``
3. ``kenforma_gltf_pbr_export``
4. ``kenforma_threemf_am_export``
5. ``kenforma_part_ir_roundtrip``
6. ``kenforma_design_optimize_loop``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V30_NAMES = (
    'kenforma_forming_die_plan',
    'kenforma_harness_emc_audit',
    'kenforma_gltf_pbr_export',
    'kenforma_threemf_am_export',
    'kenforma_part_ir_roundtrip',
    'kenforma_design_optimize_loop',
)


def tools_v30_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 130 tools."""
    return [
        {
            'name': 'kenforma_forming_die_plan',
            'description': (
                'Evaluate sheet-metal forming die tools (louvers, lances, embosses, '
                'dimples, bridge lances) for springback, DFM rules, tonnage & punch tables.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'thickness_mm': {'type': 'number', 'default': 1.5},
                    'blank_size_mm': {'type': 'array', 'items': {'type': 'number'}},
                    'tools': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['tools'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_harness_emc_audit',
            'description': (
                'Audit 3D cable harness routes for EMC separation, differential '
                'crosstalk with shield/twist attenuation, bend radii & backshell clearance.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'routes': {'type': 'array', 'items': {'type': 'object'}},
                    'backshells': {'type': 'array', 'items': {'type': 'object'}},
                    'crosstalk_limit_db': {'type': 'number', 'default': -40.0},
                },
                'required': ['routes'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_gltf_pbr_export',
            'description': (
                'Export a hierarchical assembly with PBR materials, instanced nodes, '
                'and explode animations to binary GLB 2.0 and verify round-trip.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'scene_name': {'type': 'string', 'default': 'KenformaAssembly'},
                    'nodes': {'type': 'array', 'items': {'type': 'object'}},
                    'meshes': {'type': 'array', 'items': {'type': 'object'}},
                    'materials': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['nodes', 'meshes', 'materials'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_threemf_am_export',
            'description': (
                'Export meshes and beam-lattice structures to a deterministic 3MF '
                'Core + Production + Beam-Lattice ZIP/XML archive and verify round-trip.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'unit': {'type': 'string', 'default': 'millimeter'},
                    'mesh_objects': {'type': 'array', 'items': {'type': 'object'}},
                    'beam_lattices': {'type': 'array', 'items': {'type': 'object'}},
                    'build_items': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['build_items'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_part_ir_roundtrip',
            'description': (
                'Serialize a canonical Part IR document with features, configs & '
                'display states, verify SHA-256 round-trip, and compute IR diff.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'part_name': {'type': 'string', 'default': 'Bracket'},
                    'material_name': {'type': 'string', 'default': 'Al-6061-T6'},
                    'features': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['features'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_design_optimize_loop',
            'description': (
                'Run deterministic closed-loop parametric mass optimization subject '
                'to yield, buckling, fatigue & DFM constraints with Merkle certificate.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'part_id': {'type': 'string', 'default': 'OPT-BRACKET-130'},
                    'method': {'type': 'string', 'enum': ['coordinate_search', 'nelder_mead'], 'default': 'coordinate_search'},
                    'length_mm': {'type': 'number', 'default': 200.0},
                    'tip_load_n': {'type': 'number', 'default': 1500.0},
                    'max_iterations': {'type': 'integer', 'default': 60},
                },
                'additionalProperties': False,
            },
        },
    ]


def _tool_forming_die_plan(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.sheet_metal.forming_die_tools import (
        FormingToolKind,
        FormingToolSpec,
        SheetMaterialSpec,
        evaluate_forming_die_plan,
    )

    mat = SheetMaterialSpec(thickness_mm=float(args.get('thickness_mm', 1.5)))
    blank_raw = args.get('blank_size_mm', [200.0, 150.0])
    blank = (float(blank_raw[0]), float(blank_raw[1]))
    tools = [
        FormingToolSpec(
            tool_id=str(t['tool_id']),
            kind=FormingToolKind(str(t['kind'])),
            center_xy_mm=(float(t['center_xy_mm'][0]), float(t['center_xy_mm'][1])),
            length_mm=float(t['length_mm']),
            width_mm=float(t['width_mm']),
            height_mm=float(t['height_mm']),
            orientation_deg=float(t.get('orientation_deg', 0.0)),
            die_radius_mm=float(t.get('die_radius_mm', 3.0)),
            wall_angle_deg=float(t.get('wall_angle_deg', 60.0)),
        )
        for t in args['tools']
    ]
    plan = evaluate_forming_die_plan(tools, mat, blank_size_mm=blank)
    return {
        'ok': True,
        'n_tools': len(plan.rows),
        'total_tonnage_kn': round(plan.total_tonnage_kn, 3),
        'dfm_passed': plan.dfm_passed,
        'violation_codes': [v.code for v in plan.violations],
        'sha256': plan.sha256,
    }


def _tool_harness_emc_audit(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.routing.harness_emc_shielding import (
        BackshellSpec,
        HarnessWireRoute,
        ShieldType,
        SignalClass,
        analyze_harness_emc,
    )

    routes = [
        HarnessWireRoute(
            wire_id=str(r['wire_id']),
            signal_class=SignalClass(str(r['signal_class'])),
            points_mm=tuple((float(p[0]), float(p[1]), float(p[2])) for p in r['points_mm']),
            outer_diam_mm=float(r.get('outer_diam_mm', 4.0)),
            shield_type=ShieldType(str(r.get('shield_type', 'unshielded'))),
            twist_turns_per_m=float(r.get('twist_turns_per_m', 0.0)),
            current_a=float(r.get('current_a', 1.0)),
            freq_mhz=float(r.get('freq_mhz', 1.0)),
        )
        for r in args['routes']
    ]
    backshells = [
        BackshellSpec(
            connector_id=str(b['connector_id']),
            wire_id=str(b['wire_id']),
            position_mm=(float(b['position_mm'][0]), float(b['position_mm'][1]), float(b['position_mm'][2])),
            exit_axis=(float(b.get('exit_axis', [1, 0, 0])[0]), float(b.get('exit_axis', [1, 0, 0])[1]), float(b.get('exit_axis', [1, 0, 0])[2])),
            keepout_radius_mm=float(b.get('keepout_radius_mm', 12.0)),
        )
        for b in args.get('backshells', [])
    ]
    rep = analyze_harness_emc(
        routes,
        backshells=backshells,
        crosstalk_limit_db=float(args.get('crosstalk_limit_db', -40.0)),
    )
    return {
        'ok': True,
        'wire_count': rep.wire_count,
        'n_crosstalk_pairs': len(rep.crosstalk_pairs),
        'worst_crosstalk_db': round(rep.worst_crosstalk_db, 3),
        'emc_passed': rep.emc_passed,
        'violation_codes': [v.code for v in rep.violations],
        'sha256': rep.sha256,
    }


def _tool_gltf_pbr_export(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.export.gltf_pbr_assembly import (
        AssemblyNodeSpec,
        MeshPrimitiveSpec,
        PBRMaterialSpec,
        export_gltf_pbr_assembly,
        parse_glb_container,
    )

    mats = [
        PBRMaterialSpec(
            name=str(m['name']),
            base_color_rgba=tuple(float(c) for c in m.get('base_color_rgba', [0.8, 0.8, 0.8, 1.0])),
            metallic_factor=float(m.get('metallic_factor', 0.85)),
            roughness_factor=float(m.get('roughness_factor', 0.3)),
        )
        for m in args['materials']
    ]
    meshes = [
        MeshPrimitiveSpec(
            mesh_id=str(m['mesh_id']),
            vertices=tuple((float(v[0]), float(v[1]), float(v[2])) for v in m['vertices']),
            indices=tuple(int(i) for i in m['indices']),
            material_name=str(m['material_name']),
        )
        for m in args['meshes']
    ]
    nodes = [
        AssemblyNodeSpec(
            node_id=str(n['node_id']),
            mesh_id=n.get('mesh_id'),
            translation=tuple(float(c) for c in n.get('translation', [0.0, 0.0, 0.0])),
            children=tuple(str(c) for c in n.get('children', [])),
            explode_vector=tuple(float(c) for c in n.get('explode_vector', [0.0, 0.0, 0.0])),
        )
        for n in args['nodes']
    ]
    res = export_gltf_pbr_assembly(nodes, meshes, mats, scene_name=str(args.get('scene_name', 'KenformaAssembly')))
    doc, _ = parse_glb_container(res.glb_bytes)
    return {
        'ok': True,
        'node_count': res.node_count,
        'mesh_count': res.mesh_count,
        'material_count': res.material_count,
        'animation_count': res.animation_count,
        'glb_byte_length': len(res.glb_bytes),
        'gltf_version': doc['asset']['version'],
        'sha256': res.sha256,
    }


def _tool_threemf_am_export(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.export.threemf_am_export import (
        BeamLatticeObject,
        ThreeMFBuildItem,
        ThreeMFMeshObject,
        export_3mf_archive,
        parse_3mf_archive,
    )

    meshes = [
        ThreeMFMeshObject(
            object_id=int(m['object_id']),
            name=str(m['name']),
            vertices=tuple((float(v[0]), float(v[1]), float(v[2])) for v in m['vertices']),
            triangles=tuple((int(t[0]), int(t[1]), int(t[2])) for t in m['triangles']),
        )
        for m in args.get('mesh_objects', [])
    ]
    lattices = [
        BeamLatticeObject(
            object_id=int(b['object_id']),
            name=str(b['name']),
            nodes=tuple((float(v[0]), float(v[1]), float(v[2])) for v in b['nodes']),
            beams=tuple((int(s[0]), int(s[1]), float(s[2]), float(s[3])) for s in b['beams']),
        )
        for b in args.get('beam_lattices', [])
    ]
    items = [
        ThreeMFBuildItem(object_id=int(it['object_id']), part_number=str(it.get('part_number', '')))
        for it in args['build_items']
    ]
    res = export_3mf_archive(
        meshes, items, beam_lattices=lattices, unit=str(args.get('unit', 'millimeter'))
    )
    parsed = parse_3mf_archive(res.archive_bytes)
    return {
        'ok': True,
        'object_count': res.object_count,
        'total_triangles': parsed.total_triangles,
        'total_beams': parsed.total_beams,
        'has_beam_lattice': parsed.has_beam_lattice,
        'n_production_uuids': len(parsed.production_uuids),
        'sha256': res.sha256,
    }


def _tool_part_ir_roundtrip(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.part.part_ir_serializer import (
        IrFeatureRecord,
        PartIrDocument,
        compute_ir_sha256,
        diff_part_ir,
        dumps_part_ir,
        loads_part_ir,
    )

    feats = tuple(
        IrFeatureRecord(
            name=str(f['name']),
            kind=str(f['kind']),
            order_index=idx,
            suppressed=bool(f.get('suppressed', False)),
            params=dict(f.get('params', {})),
        )
        for idx, f in enumerate(args['features'])
    )
    payload = {
        'schema_version': '2.0',
        'part_name': str(args.get('part_name', 'Bracket')),
        'unit_length': 'mm',
        'unit_angle': 'degree',
        'material_name': str(args.get('material_name', 'Al-6061-T6')),
        'classification': 'UNCONTROLLED',
        'features': [
            {'name': f.name, 'kind': f.kind, 'order_index': f.order_index, 'suppressed': f.suppressed, 'params': f.params}
            for f in feats
        ],
        'configurations': [],
        'display_states': [],
    }
    doc = PartIrDocument(
        schema_version='2.0',
        part_name=payload['part_name'],
        unit_length='mm',
        unit_angle='degree',
        material_name=payload['material_name'],
        classification='UNCONTROLLED',
        features=feats,
        configurations=(),
        display_states=(),
        sha256=compute_ir_sha256(payload),
    )
    rt = loads_part_ir(dumps_part_ir(doc), verify_hash=True)
    diff = diff_part_ir(doc, rt)
    return {
        'ok': True,
        'part_name': rt.part_name,
        'n_features': len(rt.features),
        'sha256': rt.sha256,
        'roundtrip_identical': bool(diff.get('identical', False)),
    }


def _tool_design_optimize_loop(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.ai.design_optimizer_loop import (
        DesignOptimizationSpec,
        run_design_optimization_loop,
    )

    spec = DesignOptimizationSpec(
        part_id=str(args.get('part_id', 'OPT-BRACKET-130')),
        length_mm=float(args.get('length_mm', 200.0)),
        tip_load_n=float(args.get('tip_load_n', 1500.0)),
        max_iterations=int(args.get('max_iterations', 60)),
    )
    rep = run_design_optimization_loop(spec, method=str(args.get('method', 'coordinate_search')))
    return {
        'ok': True,
        'part_id': rep.part_id,
        'method': rep.method,
        'initial_mass_kg': round(rep.initial.mass_kg, 4),
        'optimal_mass_kg': round(rep.optimal.mass_kg, 4),
        'mass_reduction_pct': round(rep.mass_reduction_pct, 2),
        'feasible': rep.optimal.feasible,
        'merkle_proof_verified': rep.merkle_proof_verified,
        'merkle_root_hex': rep.digital_thread.merkle_root_hex,
    }


def tools_v30_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return mapping of tool name -> handler for MCP v30 tools."""
    return {
        'kenforma_forming_die_plan': _tool_forming_die_plan,
        'kenforma_harness_emc_audit': _tool_harness_emc_audit,
        'kenforma_gltf_pbr_export': _tool_gltf_pbr_export,
        'kenforma_threemf_am_export': _tool_threemf_am_export,
        'kenforma_part_ir_roundtrip': _tool_part_ir_roundtrip,
        'kenforma_design_optimize_loop': _tool_design_optimize_loop,
    }
