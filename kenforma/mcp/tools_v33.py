"""Pure-Python sandboxed MCP v33 tools (Sprint 149 Track 1 — 200-Tool Milestone!).

Exposes 6 deterministic, zero-OCC MCP tools (194 -> 200 total):
1. ``kenforma_nurbs_g2_patch_network``
2. ``kenforma_fourbar_linkage_synth``
3. ``kenforma_pipe_spool_isometric``
4. ``kenforma_unit_dimensional_audit``
5. ``kenforma_vdi2230_bolted_joint``
6. ``kenforma_morton_radix_sort``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V33_NAMES = (
    'kenforma_nurbs_g2_patch_network',
    'kenforma_fourbar_linkage_synth',
    'kenforma_pipe_spool_isometric',
    'kenforma_unit_dimensional_audit',
    'kenforma_vdi2230_bolted_joint',
    'kenforma_morton_radix_sort',
)


def tools_v33_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 6 Sprint 149 tools."""
    return [
        {
            'name': 'kenforma_nurbs_g2_patch_network',
            'description': (
                'Build a multi-patch Gordon/Coons G2 NURBS surface network and '
                'audit cross-boundary G0/G1/G2 continuity and total area.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'n_patches_u': {'type': 'integer', 'default': 2},
                    'n_patches_v': {'type': 'integer', 'default': 2},
                    'total_width_mm': {'type': 'number', 'default': 100.0},
                    'total_depth_mm': {'type': 'number', 'default': 80.0},
                    'crown_height_mm': {'type': 'number', 'default': 12.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_fourbar_linkage_synth',
            'description': (
                'Analyze planar 4-bar linkage Grashof class, transmission angles, '
                'rocker sweep, and coupler curve (or Freudenstein 3-point synthesis).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'a_crank_mm': {'type': 'number', 'default': 25.0},
                    'b_coupler_mm': {'type': 'number', 'default': 85.0},
                    'c_rocker_mm': {'type': 'number', 'default': 65.0},
                    'd_ground_mm': {'type': 'number', 'default': 90.0},
                    'n_steps': {'type': 'integer', 'default': 72},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_pipe_spool_isometric',
            'description': (
                'Generate an ASME B31.3 pipe-spool isometric SVG drawing with '
                'weld balloons, cut-length BOM, north arrow, and hydrotest block.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'spool_id': {'type': 'string', 'default': 'SP-101'},
                    'design_pressure_bar': {'type': 'number', 'default': 25.0},
                    'segments': {'type': 'array', 'items': {'type': 'object'}},
                },
                'required': ['segments'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_unit_dimensional_audit',
            'description': (
                'Run static AST dimensional-consistency auditing on .kenforma '
                'Python source to catch bare numeric length/angle arguments.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'source': {'type': 'string'},
                },
                'required': ['source'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_vdi2230_bolted_joint',
            'description': (
                'Evaluate a VDI 2230 bolted flange joint for stiffness ratio phi, '
                'preload loss, and bolt yield / separation / slip / bearing margins.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'clamp_thickness_mm': {'type': 'number', 'default': 20.0},
                    'bolt_count': {'type': 'integer', 'default': 6},
                    'external_axial_load_n': {'type': 'number', 'default': 12000.0},
                    'external_shear_load_n': {'type': 'number', 'default': 4000.0},
                    'bolt_nominal_dia_mm': {'type': 'number', 'default': 10.0},
                },
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_morton_radix_sort',
            'description': (
                'Encode 3D centroids into 30-bit Morton Z-order codes and sort '
                'via vectorized 8-bit LSD radix sort with deterministic indices.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'points': {'type': 'array', 'items': {'type': 'array'}},
                },
                'required': ['points'],
                'additionalProperties': False,
            },
        },
    ]


def _tool_nurbs_g2_patch_network(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.features.nurbs_g2_patch_network import (
        PatchNetworkSpec,
        build_nurbs_g2_patch_network,
    )

    spec = PatchNetworkSpec(
        n_patches_u=int(args.get('n_patches_u', 2)),
        n_patches_v=int(args.get('n_patches_v', 2)),
        total_width_mm=float(args.get('total_width_mm', 100.0)),
        total_depth_mm=float(args.get('total_depth_mm', 80.0)),
        crown_height_mm=float(args.get('crown_height_mm', 12.0)),
    )
    res = build_nurbs_g2_patch_network(spec, build_occ=False)
    return {
        'ok': True,
        'patch_count': res.patch_count,
        'total_area_mm2': round(res.total_area_mm2, 3),
        'max_g0_gap_mm': round(res.max_g0_gap_mm, 8),
        'max_g1_angle_deg': round(res.max_g1_angle_deg, 4),
        'is_g2_compatible': res.is_g2_compatible,
        'sha256': res.sha256,
    }


def _tool_fourbar_linkage_synth(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.assembly.fourbar_linkage_synth import (
        FourBarSpec,
        analyze_fourbar_kinematics,
    )

    spec = FourBarSpec(
        a_crank_mm=float(args.get('a_crank_mm', 25.0)),
        b_coupler_mm=float(args.get('b_coupler_mm', 85.0)),
        c_rocker_mm=float(args.get('c_rocker_mm', 65.0)),
        d_ground_mm=float(args.get('d_ground_mm', 90.0)),
    )
    res = analyze_fourbar_kinematics(spec, n_steps=int(args.get('n_steps', 72)))
    return {
        'ok': True,
        'grashof_class': res.grashof_class.value,
        'is_grashof': res.is_grashof,
        'min_transmission_angle_deg': round(res.min_transmission_angle_deg, 3),
        'max_transmission_angle_deg': round(res.max_transmission_angle_deg, 3),
        'transmission_angle_ok': res.transmission_angle_ok,
        'rocker_sweep_deg': round(res.rocker_sweep_deg, 3),
        'valid_samples': res.valid_samples,
        'sha256': res.sha256,
    }


def _tool_pipe_spool_isometric(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.routing.pipe_spool_isometric import (
        PipeSpoolSegment,
        SpoolDesignSpec,
        generate_pipe_spool_isometric,
    )

    spec = SpoolDesignSpec(
        spool_id=str(args.get('spool_id', 'SP-101')),
        design_pressure_bar=float(args.get('design_pressure_bar', 25.0)),
    )
    segs = [
        PipeSpoolSegment(
            seg_id=str(s['seg_id']),
            start_mm=(float(s['start_mm'][0]), float(s['start_mm'][1]), float(s['start_mm'][2])),
            end_mm=(float(s['end_mm'][0]), float(s['end_mm'][1]), float(s['end_mm'][2])),
            nps=str(s.get('nps', '2"')),
            is_field_weld=bool(s.get('is_field_weld', False)),
        )
        for s in args['segments']
    ]
    res = generate_pipe_spool_isometric(spec, segs)
    return {
        'ok': True,
        'spool_id': res.spool_id,
        'total_pipe_length_mm': round(res.total_pipe_length_mm, 3),
        'hydrotest_pressure_bar': round(res.hydrotest_pressure_bar, 3),
        'n_welds': len(res.weld_balloons),
        'n_bom_items': len(res.cut_bom),
        'svg_bytes': len(res.svg_text.encode('utf-8')),
        'sha256': res.sha256,
    }


def _tool_unit_dimensional_audit(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.part.unit_dimensional_auditor import audit_kenforma_source_units

    rep = audit_kenforma_source_units(str(args['source']))
    return {
        'ok': True,
        'is_clean': rep.is_clean,
        'n_calls_checked': rep.n_calls_checked,
        'n_findings': len(rep.findings),
        'syntax_error': rep.syntax_error,
        'findings': [
            {'line': f.line, 'call_name': f.call_name, 'arg_name': f.arg_name, 'message': f.message}
            for f in rep.findings
        ],
    }


def _tool_vdi2230_bolted_joint(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.fem.coupled_bolted_joint_brep import (
        BoltedJointSpec,
        evaluate_vdi2230_bolted_joint,
    )

    spec = BoltedJointSpec(bolt_nominal_dia_mm=float(args.get('bolt_nominal_dia_mm', 10.0)))
    res = evaluate_vdi2230_bolted_joint(
        clamp_thickness_mm=float(args.get('clamp_thickness_mm', 20.0)),
        bolt_count=int(args.get('bolt_count', 6)),
        external_axial_load_n=float(args.get('external_axial_load_n', 12000.0)),
        external_shear_load_n=float(args.get('external_shear_load_n', 4000.0)),
        spec=spec,
    )
    return {
        'ok': True,
        'bolt_count': res.bolt_count,
        'stiffness_ratio_phi': round(res.stiffness_ratio_phi, 4),
        'bolt_yield_sf': round(res.bolt_yield_sf, 3),
        'separation_sf': round(res.separation_sf, 3),
        'slip_sf': round(res.slip_sf, 3),
        'bearing_sf': round(res.bearing_sf, 3),
        'passed': res.passed,
    }


def _tool_morton_radix_sort(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np
    from kenforma.gpu.morton_radix_sorter import sort_points_morton

    pts = np.asarray(args['points'], dtype=np.float64).reshape((-1, 3))
    res = sort_points_morton(pts)
    return {
        'ok': True,
        'n_points': res.n_points,
        'radix_passes': res.radix_passes,
        'is_monotonic': bool(np.all(np.diff(res.sorted_codes) >= 0)),
        'sorted_indices': [int(i) for i in res.sorted_indices[:16]],
    }


def tools_v33_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return mapping of tool name -> handler for MCP v33 tools."""
    return {
        'kenforma_nurbs_g2_patch_network': _tool_nurbs_g2_patch_network,
        'kenforma_fourbar_linkage_synth': _tool_fourbar_linkage_synth,
        'kenforma_pipe_spool_isometric': _tool_pipe_spool_isometric,
        'kenforma_unit_dimensional_audit': _tool_unit_dimensional_audit,
        'kenforma_vdi2230_bolted_joint': _tool_vdi2230_bolted_joint,
        'kenforma_morton_radix_sort': _tool_morton_radix_sort,
    }
