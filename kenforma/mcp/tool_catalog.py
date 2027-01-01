"""Categorized catalog of all 209 Kenforma MCP tools.

Provides deterministic domain categorization, filtering, and human/JSON formatting
for ``kenforma mcp --list-tools [--category <cat>] [--json]``.
"""

from __future__ import annotations

import json
from typing import Any

CATEGORY_ORDER: tuple[str, ...] = (
    'cad_core',
    'export_interop',
    'structures_fea',
    'thermal_fluid_dynamics',
    'mechanisms_power',
    'manufacturing_cam',
    'quality_plm_systems',
    'surfacing_routing_gpu_ai',
)

CATEGORY_DESCRIPTIONS: dict[str, str] = {
    'cad_core': 'Core CAD checks, semantic graph, B-Rep verification, drawings, and feature/sketch DAGs',
    'export_interop': 'STEP AP242, Parasolid, glTF/GLB, 3MF, OpenUSD, DXF-CAM, PMI, and PLMXML interop',
    'structures_fea': 'Structural mechanics, FEA, fatigue, fracture, creep, composites, contact, and vessels',
    'thermal_fluid_dynamics': 'Thermal transfer, CFD/fluid systems, vibration, rotordynamics, acoustics, and optics',
    'mechanisms_power': 'Gears, shafts, bearings, power transmission, linkages, robotics, and kinematics',
    'manufacturing_cam': 'DFM, CNC/5-axis/turning/EDM CAM, sheet metal, forming, welding, and additive',
    'quality_plm_systems': 'Tolerance stack-up, GD&T, reliability/FMEA, BOM/cost/RFQ, LCA, and systems sizing',
    'surfacing_routing_gpu_ai': 'Class-A NURBS/SubD surfacing, 3D routing/harness, GPU/BVH/SDF, solvers, and agent loops',
}

_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        'export_interop',
        (
            'export', 'pmi', 'parasolid', 'step_', 'gltf', 'threemf', 'usd_',
            'dxf_', 'plmxml', 'bom_balloon', 'exploded_step',
        ),
    ),
    (
        'cad_core',
        (
            'kenforma_check', 'semantic_graph', 'query_faces', 'verify_brep',
            'clash_clearance', 'drawing_', 'auto_drawing', 'sandbox_tool',
            'patch_source', 'cad_preflight', 'boolean_healing', 'parallel_hlr',
            'part_feature_dag', 'part_ir_', 'display_state', 'freeze_ghost',
            'param_equations', 'datum_scheme', 'mate_graph', 'hole_bend_table',
            'unit_dimensional', 'family_table', 'exploded_view', 'interference_audit',
            'mesh_repair', 'spatial_hash_clash', 'geom_engine_bridge',
            'canonical_engine_registry', 'diagnose_part', 'diagnose_assembly',
            'inspect_part', 'render_annotated_views',
        ),
    ),
    (
        'surfacing_routing_gpu_ai',
        (
            'nurbs', 'subd', 'boundary_surface', 'heightmap', 'intersect_cavity',
            'lofted_transition', 'sketch', 'aidl_ir', 'sparse_lm', 'sparse_se3',
            'block_pcg', 'constraint_graph', 'gpu_', 'sdf_', 'morton_', 'rle_voxel',
            'sparse_octree', 'route_', 'harness_', 'pid_pipe', 'pipe_spool',
            'flexible_hose', 'hv_busbar', 'live_cad_loop', 'cad_session_replay',
            'design_optimize', 'optimize_part', 'run_design_loop', 'delta_state_patch', 'req_to_cad', 'trade_study',
            'digital_thread', 'pipeline_profile', 'silhouette_overlay',
        ),
    ),
    (
        'manufacturing_cam',
        (
            'dfm', 'mold_', 'cam_', 'swarf_', 'trochoidal_', 'turn_mill',
            'thread_milling', 'wire_edm', 'grinding_', 'fixture_', 'sheet_nesting',
            'sm_unfold', 'forming_die', 'roll_hydroforming', 'progressive_strip',
            'weld_', 'am_build', 'lpbf_', 'cfrp_3dp', 'graded_lattice',
            'topology_optimize', 'closed_loop_dfm', 'generate_cam', 'reverse_engineer_hull',
        ),
    ),
    (
        'mechanisms_power',
        (
            'gear', 'power_transmission', 'shaft_', 'iso286', 'spline_',
            'timing_belt', 'bearing_', 'pillow_block', 'brakes_clutches',
            'ballscrew_', 'linear_stage', 'flexure_stage', 'torsion_leaf',
            'belleville_', 'robot_arm', 'hexapod_', 'fourbar_', 'multibody_dynamics',
            'motion_study', 'pneumatic_cylinder', 'parallel_gripper', 'shrink_fit',
        ),
    ),
    (
        'thermal_fluid_dynamics',
        (
            'thermal', 'heatsink', 'heat_exchanger', 'vibration', 'rotordynamics',
            'rotor_campbell', 'shock_response', 'aeroelastic', 'propeller_',
            'airfoil_', 'turbocharger', 'rocket_nozzle', 'pump_', 'orifice_',
            'control_valve', 'hydraulic_', 'manifold_', 'pem_fuel_cell',
            'cleanroom_hvac', 'acoustic_', 'optical_',
        ),
    ),
    (
        'structures_fea',
        (
            'beam_', 'fatigue_', 'pressure_vessel', 'composite_', 'fracture_',
            'api579', 'neuber_', 'creep_', 'hertz_contact', 'shell_buckling',
            'copv_', 'bolted_', 'vdi2230', 'adhesive_lap', 'ibeam_gusset',
            'sandwich_panel', 'subsea_hull', 'hyperelastic_oring',
        ),
    ),
    (
        'quality_plm_systems',
        (
            'tolerance_', 'statistical_tolerance', 'datum_shift', 'cmm_form',
            'gage_rr', 'mass_properties', 'should_cost', 'process_breakeven',
            'supplier_rfq', 'plm_bom', 'reliability_', 'dfmea_', 'fmea_fta',
            'dfa_boothroyd', 'six_sigma', 'embodied_carbon', 'lifecycle_lca',
            'evtol_pod', 'cubesat_', 'parabolic_dish',
        ),
    ),
)


def classify_tool(tool_name: str) -> str:
    """Return the canonical category key for a Kenforma MCP tool name."""
    name = str(tool_name).strip().lower()
    for category, tokens in _CATEGORY_RULES:
        for tok in tokens:
            if tok in name:
                return category
    return 'quality_plm_systems'


def list_tool_categories() -> tuple[str, ...]:
    """Return all canonical MCP tool category keys."""
    return CATEGORY_ORDER


def get_tools_by_category(
    category: str | None = None,
    *,
    tool_names: tuple[str, ...] | list[str] | None = None,
) -> dict[str, list[str]]:
    """Group all registered MCP tool names by category (optionally filtered)."""
    if tool_names is None:
        from kenforma.mcp.server import TOOL_NAMES

        names = list(TOOL_NAMES)
    else:
        names = list(tool_names)

    grouped: dict[str, list[str]] = {cat: [] for cat in CATEGORY_ORDER}
    for name in names:
        grouped[classify_tool(name)].append(name)

    if category is not None:
        key = str(category).strip().lower()
        if key not in grouped:
            valid = ', '.join(CATEGORY_ORDER)
            raise ValueError(f'Unknown MCP tool category {category!r}; valid categories: {valid}')
        return {key: grouped[key]}
    return grouped


def format_tool_catalog(
    category: str | None = None,
    *,
    as_json: bool = False,
    tool_names: tuple[str, ...] | list[str] | None = None,
) -> str:
    """Format the categorized MCP tool catalog as plain text or JSON."""
    grouped = get_tools_by_category(category=category, tool_names=tool_names)
    total = sum(len(v) for v in grouped.values())
    if as_json:
        payload: dict[str, Any] = {
            'total_tools': total,
            'categories': {
                cat: {
                    'count': len(tools),
                    'description': CATEGORY_DESCRIPTIONS[cat],
                    'tools': tools,
                }
                for cat, tools in grouped.items()
            },
        }
        return json.dumps(payload, indent=2, sort_keys=True)

    lines = [f'Kenforma MCP Tool Catalog ({total} tools):']
    for cat, tools in grouped.items():
        lines.append(f'  [{cat}] ({len(tools)}) — {CATEGORY_DESCRIPTIONS[cat]}')
        for t in tools:
            lines.append(f'    - {t}')
    return '\n'.join(lines)
