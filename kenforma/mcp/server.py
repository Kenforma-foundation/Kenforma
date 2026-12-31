"""
kenforma.mcp.server
===================
Zero-external-dependency stdio JSON-RPC 2.0 MCP server for Kenforma.

Security & Governance
---------------------
- Every file argument is resolved through :class:`WorkspaceJail`. Paths
  that escape ``--workspace`` (via ``..``, absolute paths, or symlinks)
  are refused with :class:`WorkspaceJailError`.
- ``kenforma_export`` strictly enforces ``allow_itar=False`` (cannot be
  overridden by tool arguments).
- OpenCASCADE-backed tools (``kenforma_verify_brep``,
  ``kenforma_clash_clearance``, ``kenforma_export``, and
  ``kenforma_semantic_graph`` with ``with_occ=True``) require
  ``--allow-occ`` at server startup.
- Honors #2715: zero embedded LLM providers, API keys, or UI docks.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional, TextIO

from kenforma import __version__ as _KENFORMA_VERSION

MCP_PROTOCOL_VERSION = '2024-11-05'
SERVER_NAME = 'kenforma-mcp'
SERVER_VERSION = _KENFORMA_VERSION

TOOL_NAMES = (
    'kenforma_check',
    'kenforma_semantic_graph',
    'kenforma_query_faces',
    'kenforma_verify_brep',
    'kenforma_clash_clearance',
    'kenforma_drawing_report',
    'kenforma_sandbox_tool',
    'kenforma_patch_source',
    'kenforma_export',
    'kenforma_dfm_report',
    'kenforma_pmi_export',
    'kenforma_pmi_read',
    'kenforma_auto_drawing',
    'kenforma_solve_sketch3d',
    'kenforma_run_motion_study',
    'kenforma_dfm_audit',
    'kenforma_mold_draft_audit',
    'kenforma_generate_cam_toolpath',
    'kenforma_closed_loop_dfm_to_cam',
    'kenforma_tolerance_stackup',
    'kenforma_mass_properties',
    'kenforma_fatigue_and_bolts',
    'kenforma_design_power_transmission',
    'kenforma_beam_and_buckling',
    'kenforma_iso286_fit_and_pressfit',
    'kenforma_pressure_vessel',
    'kenforma_composite_laminate',
    'kenforma_thermal_transfer',
    'kenforma_vibration_and_critical_speed',
    'kenforma_should_cost',
    'kenforma_topology_optimize',
    'kenforma_cam_5axis_indexed',
    'kenforma_cam_turning_lathe',
    'kenforma_exploded_view',
    'kenforma_interference_audit',
    'kenforma_sheet_nesting',
    'kenforma_weld_sizing',
    'kenforma_fracture_lefm',
    'kenforma_hertz_contact',
    'kenforma_orifice_and_prv',
    'kenforma_cam_2d_profile_cut',
    'kenforma_shaft_fatigue_sizing',
    'kenforma_am_build_plate',
    'kenforma_plm_bom_diff',
    'kenforma_neuber_notch_strain',
    'kenforma_torsion_leaf_spring',
    'kenforma_forming_die_analysis',
    'kenforma_cam_setup_sheet',
    'kenforma_pump_system_npsh',
    'kenforma_lpbf_process_window',
    'kenforma_rotordynamics_campbell',
    'kenforma_spline_coupling_sizing',
    'kenforma_swarf_5axis_cam',
    'kenforma_control_valve_cv',
    'kenforma_random_vibration_psd',
    'kenforma_statistical_tolerance_cpk',
    'kenforma_creep_larson_miller',
    'kenforma_brakes_clutches_sizing',
    'kenforma_acoustic_silencer_tl',
    'kenforma_cam_probing_wcs',
    'kenforma_thermal_stackup',
    'kenforma_turbocharger_sizing',
    'kenforma_heat_exchanger_sizing',
    'kenforma_roll_hydroforming',
    'kenforma_pillow_block_sizing',
    'kenforma_supplier_rfq_eval',
    'kenforma_acoustic_panel_tl',
    'kenforma_graded_lattice_cost',
    'kenforma_bevel_gear_pair',
    'kenforma_hydraulic_manifold',
    'kenforma_robot_arm_fk_torque',
    'kenforma_sandwich_panel_analysis',
    'kenforma_ballscrew_linear_sizing',
    'kenforma_trochoidal_hsc_cam',
    'kenforma_finned_heatsink_opt',
    'kenforma_hyperelastic_oring_seal',
    'kenforma_planetary_cycloidal_gear',
    'kenforma_pressure_vessel_asme',
    'kenforma_reliability_weibull_sys',
    'kenforma_linear_stage_sizing',
    'kenforma_airfoil_wing_planform',
    'kenforma_pneumatic_cylinder_iso',
    'kenforma_process_breakeven',
    'kenforma_embodied_carbon_lca',
    'kenforma_shock_response_srs',
    'kenforma_fixture_321_locator',
    'kenforma_worm_gear_pair',
    'kenforma_ibeam_gusset_joint',
    'kenforma_propeller_blade_bem',
    'kenforma_shell_buckling_sp8007',
    'kenforma_bearing_preload_iso281',
    'kenforma_thread_milling_tap',
    'kenforma_gearbox_housing_sizing',
    'kenforma_shrink_fit_spin',
    'kenforma_parallel_gripper_sizing',
    'kenforma_wire_edm_4axis',
    'kenforma_dfa_boothroyd_eval',
    'kenforma_evtol_pod_sizing',
    'kenforma_optical_lens_raytrace',
    'kenforma_hydraulic_servo_bw',
    'kenforma_cfrp_3dp_layup',
    'kenforma_dfmea_fault_tree',
    'kenforma_adhesive_lap_joint',
    'kenforma_cmm_form_error',
    'kenforma_pump_impeller_sizing',
    'kenforma_belleville_stack_sizing',
    'kenforma_turn_mill_caxis',
    'kenforma_optical_baffle_sizing',
    'kenforma_api579_fad_lbb',
    'kenforma_timing_belt_harmonic',
    'kenforma_flexure_stage_sizing',
    'kenforma_copv_netting_vessel',
    'kenforma_parabolic_dish_rf',
    'kenforma_subsea_hull_implosion',
    'kenforma_gage_rr_gum_budget',
    'kenforma_cubesat_6u_sizing',
    'kenforma_api579_lbb_assessment',
    'kenforma_copv_autofrettage_opt',
    'kenforma_pem_fuel_cell_stack',
    'kenforma_grinding_thermal_burn',
    'kenforma_six_sigma_rty_coq',
    'kenforma_cad_preflight_gate',
    'kenforma_bolted_flange_pcc1',
    'kenforma_rotor_campbell_iso1940',
    'kenforma_datum_shift_mmc',
    'kenforma_manifold_surge_cavitation',
    'kenforma_hv_busbar_ampacity',
    'kenforma_fmea_fta_aiag',
    'kenforma_rocket_nozzle_cooling',
    'kenforma_hexapod_ik_statics',
    'kenforma_composite_delamination',
    'kenforma_aeroelastic_flutter',
    'kenforma_cleanroom_hvac_iso14644',
    'kenforma_lifecycle_lca_iso14040',
    'kenforma_sm_unfold_fold_roundtrip',
    'kenforma_sketch_shaded_contours',
    'kenforma_boolean_healing_plan',
    'kenforma_geom_engine_bridge',
    'kenforma_sparse_lm_sketch_solve',
    'kenforma_parallel_hlr_schedule',
    'kenforma_parasolid_xt_bridge',
    'kenforma_route_assembly_bom',
    'kenforma_intersect_cavity_spec',
    'kenforma_gpu_hiz_mdi_cull',
    'kenforma_sparse_se3_mate_solve',
    'kenforma_canonical_engine_registry',
    'kenforma_display_state_material',
    'kenforma_freeze_ghost_audit',
    'kenforma_rapid_sketch_3d_path',
    'kenforma_part_feature_dag',
    'kenforma_aidl_ir_compile',
    'kenforma_sdf_live_preview',
    'kenforma_boundary_surface_coons',
    'kenforma_heightmap_mesh_patch',
    'kenforma_gpu_lod_streaming',
    'kenforma_gpu_bvh_ray_pick',
    'kenforma_block_pcg_solve',
    'kenforma_live_cad_loop_eval',
    'kenforma_nurbs_class_a_eval',
    'kenforma_pid_pipe_autoroute',
    'kenforma_multibody_dynamics_sim',
    'kenforma_param_equations_eval',
    'kenforma_sketch_conflict_explain',
    'kenforma_gpu_meshlet_cull',
    'kenforma_harness_3d_nailboard',
    'kenforma_drawing_section_detail',
    'kenforma_step_ap242_assembly',
    'kenforma_spatial_hash_clash',
    'kenforma_step_stream_browse',
    'kenforma_cad_session_replay',
    'kenforma_subd_to_nurbs',
    'kenforma_gear_train_synthesize',
    'kenforma_datum_scheme_validate',
    'kenforma_mate_graph_analyze',
    'kenforma_digital_thread_ledger',
    'kenforma_pipeline_profile',
    'kenforma_forming_die_plan',
    'kenforma_harness_emc_audit',
    'kenforma_gltf_pbr_export',
    'kenforma_threemf_am_export',
    'kenforma_part_ir_roundtrip',
    'kenforma_design_optimize_loop',
    'kenforma_nurbs_blend_fillet',
    'kenforma_exploded_step_plan',
    'kenforma_flexible_hose_solve',
    'kenforma_usd_scene_export',
    'kenforma_supplier_rfq_package',
    'kenforma_sparse_octree_sdf',
    'kenforma_lofted_transition_dev',
    'kenforma_hole_bend_table_svg',
    'kenforma_dxf_cam_export',
    'kenforma_constraint_graph_decomp',
    'kenforma_delta_state_patch',
    'kenforma_req_to_cad_synthesize',
    'kenforma_nurbs_g2_patch_network',
    'kenforma_fourbar_linkage_synth',
    'kenforma_pipe_spool_isometric',
    'kenforma_unit_dimensional_audit',
    'kenforma_vdi2230_bolted_joint',
    'kenforma_morton_radix_sort',
    'kenforma_progressive_strip_plan',
    'kenforma_bom_balloon_place',
    'kenforma_mesh_repair_pipeline',
    'kenforma_family_table_generate',
    'kenforma_rle_voxel_compress',
    'kenforma_trade_study_run',
    'kenforma_reverse_engineer_hull',
    'kenforma_compare_silhouette_overlay',
    'kenforma_build_subd_crease_hull',
)


class WorkspaceJailError(ValueError):
    """Raised when a requested path escapes the configured workspace root."""


class WorkspaceJail:
    """Resolve paths strictly inside ``root``."""

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root).resolve()

    @property
    def root(self) -> Path:
        return self._root

    def resolve(self, raw_path: str | Path) -> Path:
        if not raw_path or not isinstance(raw_path, (str, Path)):
            raise WorkspaceJailError('Path must be a non-empty string')
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = self._root / candidate
        resolved = candidate.resolve()
        try:
            resolved.relative_to(self._root)
        except ValueError as exc:
            raise WorkspaceJailError(
                f'Path {str(raw_path)!r} escapes workspace {str(self._root)!r}'
            ) from exc
        return resolved


def _tool_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for all 9 deterministic tools."""
    return [
        {
            'name': 'kenforma_check',
            'description': (
                'Validate a .kenforma file: run sketch constraint/DOF checks '
                'and return errors, warnings, and per-sketch status.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string', 'description': 'Workspace-relative .kenforma path.'},
                    'no_solve': {'type': 'boolean', 'default': False},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_semantic_graph',
            'description': (
                'Return the versioned semantic graph (features DAG, sketches '
                'with DOF/conflicts, FaceRegistry lineage, bbox/volume, and '
                'optional B-Rep invariants when with_occ=true and --allow-occ).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string', 'description': 'Workspace-relative .kenforma path.'},
                    'with_occ': {'type': 'boolean', 'default': False},
                    'track_history': {'type': 'boolean', 'default': False},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_query_faces',
            'description': (
                'List FaceRegistry entries for a .kenforma part, optionally '
                'filtered by status (active/removed/interior) or feature name.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string'},
                    'status': {
                        'type': 'string',
                        'enum': ['active', 'removed', 'interior'],
                    },
                    'feature': {'type': 'string'},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_verify_brep',
            'description': (
                'Evaluate a .kenforma part with OpenCASCADE and verify B-Rep '
                'validity, watertightness, free edges, Euler characteristic, '
                'volume, and surface area. Requires --allow-occ.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string'},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_clash_clearance',
            'description': (
                'Run clash/clearance detection on an assembly .kenforma file. '
                'Requires --allow-occ.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string'},
                    'thin': {'type': 'boolean', 'default': True},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_drawing_report',
            'description': (
                'Inspect a .kendraw drawing file: list named faces per '
                'referenced part and run Drawing.rebuild_report() when '
                'available.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string', 'description': 'Workspace-relative .kendraw path.'},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_sandbox_tool',
            'description': (
                'Execute one named tool from kenforma.ai.cad_tool_registry '
                'against a persistent in-memory sandbox Part and return its '
                'GeometryState snapshot. No exec, no live LLM.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'tool': {'type': 'string'},
                    'arguments': {'type': 'object', 'default': {}},
                    'session_id': {'type': 'string', 'default': 'default'},
                    'reset': {'type': 'boolean', 'default': False},
                },
                'required': ['tool'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_patch_source',
            'description': (
                'Atomically replace a target snippet in a workspace .kenforma '
                'file and validate with KenformaRunner. Automatically rolls '
                'back the file on syntax errors, Pint TypeErrors, or check '
                'errors.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string'},
                    'target': {'type': 'string'},
                    'replacement': {'type': 'string'},
                    'check': {'type': 'boolean', 'default': True},
                },
                'required': ['path', 'target', 'replacement'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_export',
            'description': (
                'Export a workspace .kenforma part to STEP, IGES, STL, GLB, '
                'or 3MF inside the workspace. Requires --allow-occ and '
                'strictly enforces allow_itar=False.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string'},
                    'out_path': {'type': 'string'},
                    'format': {
                        'type': 'string',
                        'enum': ['step', 'iges', 'stl', 'glb', '3mf'],
                        'default': 'step',
                    },
                },
                'required': ['path', 'out_path'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_dfm_report',
            'description': (
                'Run automated DFM/CAM manufacturability analysis (draft, '
                'undercuts, wall thickness, sharp internal corners) on a '
                '.kenforma part. Requires --allow-occ.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string'},
                    'pull_direction': {
                        'type': 'array',
                        'items': {'type': 'number'},
                        'minItems': 3,
                        'maxItems': 3,
                        'default': [0.0, 0.0, 1.0],
                    },
                    'min_draft_deg': {'type': 'number', 'default': 1.0},
                    'min_thickness_mm': {'type': 'number', 'default': 1.0},
                    'max_thickness_mm': {'type': ['number', 'null'], 'default': None},
                    'min_internal_radius_mm': {'type': 'number', 'default': 1.0},
                    'samples_per_face': {'type': 'integer', 'default': 5},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_pmi_export',
            'description': (
                'Export a workspace .kenforma part to ISO 10303-21 STEP '
                'AP242DIS with semantic datums and GD&T feature control '
                'frames (+ optional JSON sidecar). Requires --allow-occ and '
                'strictly enforces allow_itar=False.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string'},
                    'out_path': {'type': 'string'},
                    'datums': {'type': 'array', 'items': {'type': 'object'}, 'default': []},
                    'gdt_frames': {'type': 'array', 'items': {'type': 'object'}, 'default': []},
                    'emit_json_sidecar': {'type': 'boolean', 'default': False},
                },
                'required': ['path', 'out_path'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_pmi_read',
            'description': (
                'Read back STEP AP242DIS PMI datums and GD&T feature control '
                'frames from a workspace .step file.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string'},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'kenforma_auto_drawing',
            'description': (
                'Generate a valid multi-view .kendraw starter drawing from a '
                'workspace .kenforma part using its semantic graph bbox and '
                'active named faces. Workspace-jailed.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string'},
                    'out_path': {'type': 'string'},
                    'title': {'type': 'string'},
                    'scale': {'type': 'string', 'default': '1:1'},
                },
                'required': ['path', 'out_path'],
                'additionalProperties': False,
            },
        },
    ]


class KenformaMCPServer:
    """Headless stdio JSON-RPC 2.0 MCP server for Kenforma."""

    def __init__(
        self,
        workspace: str | Path,
        *,
        allow_occ: bool = False,
    ) -> None:
        self.jail = WorkspaceJail(workspace)
        self.allow_occ = bool(allow_occ)
        self._sandbox_sessions: dict[str, Any] = {}
        self._dispatch = {
            'kenforma_check': self._tool_check,
            'kenforma_semantic_graph': self._tool_semantic_graph,
            'kenforma_query_faces': self._tool_query_faces,
            'kenforma_verify_brep': self._tool_verify_brep,
            'kenforma_clash_clearance': self._tool_clash_clearance,
            'kenforma_drawing_report': self._tool_drawing_report,
            'kenforma_sandbox_tool': self._tool_sandbox_tool,
            'kenforma_patch_source': self._tool_patch_source,
            'kenforma_export': self._tool_export,
            'kenforma_dfm_report': self._tool_dfm_report,
            'kenforma_pmi_export': self._tool_pmi_export,
            'kenforma_pmi_read': self._tool_pmi_read,
            'kenforma_auto_drawing': self._tool_auto_drawing,
            'kenforma_solve_sketch3d': self._tool_solve_sketch3d,
            'kenforma_run_motion_study': self._tool_run_motion_study,
            'kenforma_dfm_audit': self._tool_dfm_audit,
            'kenforma_mold_draft_audit': self._tool_mold_draft_audit,
            'kenforma_generate_cam_toolpath': self._tool_generate_cam_toolpath,
            'kenforma_closed_loop_dfm_to_cam': self._tool_closed_loop_dfm_to_cam,
            'kenforma_tolerance_stackup': self._tool_tolerance_stackup,
            'kenforma_mass_properties': self._tool_mass_properties,
            'kenforma_fatigue_and_bolts': self._tool_fatigue_and_bolts,
            'kenforma_design_power_transmission': self._tool_design_power_transmission,
            'kenforma_beam_and_buckling': self._tool_beam_and_buckling,
            'kenforma_iso286_fit_and_pressfit': self._tool_iso286_fit_and_pressfit,
            'kenforma_pressure_vessel': self._tool_pressure_vessel,
            'kenforma_composite_laminate': self._tool_composite_laminate,
            'kenforma_thermal_transfer': self._tool_thermal_transfer,
            'kenforma_vibration_and_critical_speed': self._tool_vibration_and_critical_speed,
            'kenforma_should_cost': self._tool_should_cost,
            'kenforma_topology_optimize': self._tool_topology_optimize,
            'kenforma_cam_5axis_indexed': self._tool_cam_5axis_indexed,
            'kenforma_cam_turning_lathe': self._tool_cam_turning_lathe,
            'kenforma_exploded_view': self._tool_exploded_view,
            'kenforma_interference_audit': self._tool_interference_audit,
            'kenforma_sheet_nesting': self._tool_sheet_nesting,
            'kenforma_weld_sizing': self._tool_weld_sizing,
            'kenforma_fracture_lefm': self._tool_fracture_lefm,
            'kenforma_hertz_contact': self._tool_hertz_contact,
            'kenforma_orifice_and_prv': self._tool_orifice_and_prv,
            'kenforma_cam_2d_profile_cut': self._tool_cam_2d_profile_cut,
            'kenforma_shaft_fatigue_sizing': self._tool_shaft_fatigue_sizing,
            'kenforma_am_build_plate': self._tool_am_build_plate,
            'kenforma_plm_bom_diff': self._tool_plm_bom_diff,
        }
        from kenforma.mcp.tools_v8 import tools_v8_dispatch
        from kenforma.mcp.tools_v9 import tools_v9_dispatch
        from kenforma.mcp.tools_v10 import tools_v10_dispatch
        from kenforma.mcp.tools_v11 import tools_v11_dispatch
        from kenforma.mcp.tools_v12 import tools_v12_dispatch
        from kenforma.mcp.tools_v13 import tools_v13_dispatch
        from kenforma.mcp.tools_v14 import tools_v14_dispatch
        from kenforma.mcp.tools_v15 import tools_v15_dispatch
        from kenforma.mcp.tools_v16 import tools_v16_dispatch
        from kenforma.mcp.tools_v17 import tools_v17_dispatch
        from kenforma.mcp.tools_v18 import tools_v18_dispatch
        from kenforma.mcp.tools_v19 import tools_v19_dispatch
        from kenforma.mcp.tools_v20 import tools_v20_dispatch
        from kenforma.mcp.tools_v21 import tools_v21_dispatch
        from kenforma.mcp.tools_v22 import tools_v22_dispatch
        from kenforma.mcp.tools_v23 import tools_v23_dispatch
        from kenforma.mcp.tools_v24 import tools_v24_dispatch
        from kenforma.mcp.tools_v25 import tools_v25_dispatch
        from kenforma.mcp.tools_v26 import tools_v26_dispatch
        from kenforma.mcp.tools_v27 import tools_v27_dispatch
        from kenforma.mcp.tools_v28 import tools_v28_dispatch
        from kenforma.mcp.tools_v29 import tools_v29_dispatch
        from kenforma.mcp.tools_v30 import tools_v30_dispatch
        from kenforma.mcp.tools_v31 import tools_v31_dispatch
        from kenforma.mcp.tools_v32 import tools_v32_dispatch
        from kenforma.mcp.tools_v33 import tools_v33_dispatch
        from kenforma.mcp.tools_v34 import tools_v34_dispatch
        from kenforma.mcp.tools_v35 import tools_v35_dispatch

        self._dispatch.update(tools_v8_dispatch())
        self._dispatch.update(tools_v9_dispatch())
        self._dispatch.update(tools_v10_dispatch())
        self._dispatch.update(tools_v11_dispatch())
        self._dispatch.update(tools_v12_dispatch())
        self._dispatch.update(tools_v13_dispatch())
        self._dispatch.update(tools_v14_dispatch())
        self._dispatch.update(tools_v15_dispatch())
        self._dispatch.update(tools_v16_dispatch())
        self._dispatch.update(tools_v17_dispatch())
        self._dispatch.update(tools_v18_dispatch())
        self._dispatch.update(tools_v19_dispatch())
        self._dispatch.update(tools_v20_dispatch())
        self._dispatch.update(tools_v21_dispatch())
        self._dispatch.update(tools_v22_dispatch())
        self._dispatch.update(tools_v23_dispatch())
        self._dispatch.update(tools_v24_dispatch())
        self._dispatch.update(tools_v25_dispatch())
        self._dispatch.update(tools_v26_dispatch())
        self._dispatch.update(tools_v27_dispatch())
        self._dispatch.update(tools_v28_dispatch())
        self._dispatch.update(tools_v29_dispatch())
        self._dispatch.update(tools_v30_dispatch())
        self._dispatch.update(tools_v31_dispatch())
        self._dispatch.update(tools_v32_dispatch())
        self._dispatch.update(tools_v33_dispatch())
        self._dispatch.update(tools_v34_dispatch())
        self._dispatch.update(tools_v35_dispatch())
        from kenforma.mcp.diagnostics_tools import handle_diagnose_assembly, handle_diagnose_part
        from kenforma.mcp.optimize_tools import optimize_tool_dispatch
        from kenforma.mcp.visual_inspect_tools import visual_inspect_dispatch

        def _jailed_diagnose(fn):
            def _wrapped(args: dict[str, Any]) -> dict[str, Any]:
                clean = dict(args or {})
                raw_path = clean.get('path')
                if isinstance(raw_path, str) and raw_path.strip():
                    clean['path'] = str(self.jail.resolve(raw_path))
                if fn is handle_diagnose_part and not self.allow_occ:
                    clean['use_occ'] = False
                return {'ok': True, **fn(clean)}
            return _wrapped

        self._dispatch.update(
            visual_inspect_dispatch(
                jail=self.jail,
                run_file=self._run_file,
                allow_occ=self.allow_occ,
            )
        )
        self._dispatch.update({
            'diagnose_part': _jailed_diagnose(handle_diagnose_part),
            'diagnose_assembly': _jailed_diagnose(handle_diagnose_assembly),
            'kenforma_diagnose_part': _jailed_diagnose(handle_diagnose_part),
            'kenforma_diagnose_assembly': _jailed_diagnose(handle_diagnose_assembly),
        })
        self._dispatch.update(
            optimize_tool_dispatch(jail=self.jail, run_file=self._run_file)
        )

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _run_file(self, path: Path, *, no_solve: bool = False):
        from kenforma.runner import KenformaRunner

        runner = KenformaRunner(solve_sketches=not no_solve)
        return runner.run(str(path))

    def _require_occ(self, tool_name: str) -> Optional[dict[str, Any]]:
        if not self.allow_occ:
            return {
                'ok': False,
                'error_type': 'OCCDisabledError',
                'error': (
                    f'{tool_name} requires --allow-occ to be enabled on '
                    'kenforma mcp.'
                ),
            }
        return None

    def _get_sandbox_part(self, session_id: str, *, reset: bool = False):
        if reset or session_id not in self._sandbox_sessions:
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem

            self._sandbox_sessions[session_id] = Part(
                units=UnitSystem('mm', 'degree'),
                name=f'mcp_sandbox_{session_id}',
                material=Material.steel(),
            )
        return self._sandbox_sessions[session_id]

    # ── 9 Deterministic Tools ─────────────────────────────────────────────────

    def _tool_check(self, args: dict[str, Any]) -> dict[str, Any]:
        path = self.jail.resolve(args['path'])
        if not path.is_file():
            return {'ok': False, 'exit_code': 2, 'errors': [f'File not found: {path.name}']}
        no_solve = bool(args.get('no_solve', False))
        result = self._run_file(path, no_solve=no_solve)
        sketch_errors = [
            err
            for sr in result.sketch_results
            for err in (sr.errors or ())
        ]
        sketch_warnings = [
            warn
            for sr in result.sketch_results
            for warn in (sr.warnings or ())
        ]
        all_errors = list(dict.fromkeys(list(result.errors) + sketch_errors))
        all_warnings = list(dict.fromkeys(list(result.warnings) + sketch_warnings))
        hints: list[str] = []
        for err in all_errors:
            low = err.lower()
            if 'requires length quantities' in low or 'expected quantity' in low:
                hints.append(
                    'Attach Pint units (e.g. 10.0 * mm or 45.0 * degree) to all length/angle arguments.'
                )
            elif 'overconstrained' in low:
                hints.append(
                    'Remove redundant or conflicting sketch constraints, or use sk.polyline(...) for fixed profiles.'
                )
            elif "execution error: '" in low and '.' in err:
                hints.append(
                    'Face identifier not found; call kenforma_query_faces to list active named faces on the part.'
                )
        hints = list(dict.fromkeys(hints))
        if not result.success or all_errors:
            exit_code = 2
        elif all_warnings:
            exit_code = 1
        else:
            exit_code = 0
        return {
            'ok': exit_code == 0,
            'exit_code': exit_code,
            'path': str(path.relative_to(self.jail.root)),
            'n_features': result.part.n_features if result.part is not None else 0,
            'errors': all_errors,
            'warnings': all_warnings,
            'hints': hints,
            'sketches': [
                {
                    'name': sr.name,
                    'dof': sr.dof,
                    'n_entities': sr.n_entities,
                    'n_constraints': sr.n_constraints,
                    'solved': sr.solved,
                    'fully_defined': sr.fully_defined,
                    'system_status': str(getattr(sr.system_status, 'value', sr.system_status)),
                    'warnings': list(sr.warnings),
                    'errors': list(sr.errors),
                }
                for sr in result.sketch_results
            ],
        }

    def _tool_semantic_graph(self, args: dict[str, Any]) -> dict[str, Any]:
        path = self.jail.resolve(args['path'])
        with_occ = bool(args.get('with_occ', False))
        track_history = bool(args.get('track_history', False))
        if with_occ:
            blocked = self._require_occ('kenforma_semantic_graph(with_occ=true)')
            if blocked is not None:
                return blocked
        if not path.is_file():
            return {'ok': False, 'error': f'File not found: {path.name}'}
        result = self._run_file(path)
        if not result.success or result.part is None:
            return {
                'ok': False,
                'error': 'File did not build a Part',
                'errors': list(result.errors),
            }
        graph = result.part.to_semantic_graph(
            with_occ=with_occ,
            track_history=track_history,
        )
        return {'ok': True, 'graph': graph}

    def _tool_query_faces(self, args: dict[str, Any]) -> dict[str, Any]:
        path = self.jail.resolve(args['path'])
        if not path.is_file():
            return {'ok': False, 'error': f'File not found: {path.name}'}
        result = self._run_file(path)
        if not result.success or result.part is None:
            return {
                'ok': False,
                'error': 'File did not build a Part',
                'errors': list(result.errors),
            }
        status_filter = args.get('status')
        feature_filter = args.get('feature')
        graph = result.part.to_semantic_graph(with_occ=False)
        faces = graph['faces']
        if status_filter is not None:
            faces = [f for f in faces if f['status'] == status_filter]
        if feature_filter is not None:
            faces = [f for f in faces if f['created_by'] == feature_filter]
        return {
            'ok': True,
            'n_faces': len(faces),
            'faces': faces,
        }

    def _tool_verify_brep(self, args: dict[str, Any]) -> dict[str, Any]:
        blocked = self._require_occ('kenforma_verify_brep')
        if blocked is not None:
            return blocked
        path = self.jail.resolve(args['path'])
        if not path.is_file():
            return {'ok': False, 'error': f'File not found: {path.name}'}
        result = self._run_file(path)
        if not result.success or result.part is None:
            return {
                'ok': False,
                'error': 'File did not build a Part',
                'errors': list(result.errors),
            }
        from kenforma.geometry.semantic_graph import verify_part_brep

        return verify_part_brep(result.part)

    def _tool_clash_clearance(self, args: dict[str, Any]) -> dict[str, Any]:
        blocked = self._require_occ('kenforma_clash_clearance')
        if blocked is not None:
            return blocked
        path = self.jail.resolve(args['path'])
        if not path.is_file():
            return {'ok': False, 'error': f'File not found: {path.name}'}
        result = self._run_file(path)
        assembly = getattr(result, 'assembly', None)
        if not result.success or assembly is None:
            return {
                'ok': False,
                'error': 'File did not build an Assembly',
                'errors': list(result.errors),
            }
        thin = bool(args.get('thin', True))
        try:
            clashes = assembly.clashes(thin=thin)
        except Exception as exc:
            return {
                'ok': False,
                'error_type': type(exc).__name__,
                'error': str(exc),
            }
        rows = []
        for c in clashes:
            if hasattr(c, 'to_dict'):
                rows.append(c.to_dict())
            else:
                rows.append({
                    'instance_a': str(getattr(c, 'instance_a', '')),
                    'instance_b': str(getattr(c, 'instance_b', '')),
                    'volume_mm3': float(getattr(c, 'volume_mm3', 0.0) or 0.0),
                    'detail': str(c),
                })
        return {
            'ok': True,
            'n_clashes': len(rows),
            'clashes': rows,
        }

    def _tool_drawing_report(self, args: dict[str, Any]) -> dict[str, Any]:
        path = self.jail.resolve(args['path'])
        if not path.is_file():
            return {'ok': False, 'error': f'File not found: {path.name}'}
        try:
            from kenforma.drawing._runner import _locate_drawing
            from kenforma.units import execute_kenforma_source

            source = path.read_text(encoding='utf-8')
            ns = execute_kenforma_source(source, filename=str(path))
            drawing = _locate_drawing(ns)
        except Exception as exc:
            return {
                'ok': False,
                'error_type': type(exc).__name__,
                'error': str(exc),
            }
        if drawing is None:
            return {'ok': False, 'error': 'No Drawing object found in .kendraw file'}

        parts_faces: dict[str, list[str]] = {}
        seen: set[int] = set()
        for view in getattr(drawing, 'views', ()) or ():
            part = getattr(view, 'part', None)
            if part is None or id(part) in seen:
                continue
            seen.add(id(part))
            pname = str(getattr(part, 'name', '') or f'part_{len(parts_faces)}')
            parts_faces[pname] = sorted(
                f.identifier for f in part.named_faces()
            )

        report_summary: dict[str, Any] = {'available': False}
        if hasattr(drawing, 'rebuild_report'):
            try:
                rep = drawing.rebuild_report()
                report_summary = {
                    'available': True,
                    'n_dropped': len(getattr(rep, 'dropped', ()) or ()),
                    'n_changed': len(getattr(rep, 'changed', ()) or ()),
                    'n_kept': len(getattr(rep, 'kept', ()) or ()),
                    'ok': len(getattr(rep, 'dropped', ()) or ()) == 0,
                }
            except Exception as exc:
                report_summary = {
                    'available': False,
                    'error': f'{type(exc).__name__}: {exc}',
                }

        return {
            'ok': True,
            'path': str(path.relative_to(self.jail.root)),
            'n_views': len(getattr(drawing, 'views', ()) or ()),
            'named_faces': parts_faces,
            'rebuild_report': report_summary,
        }

    def _tool_sandbox_tool(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.ai import cad_tool_registry, inspect_part

        tool_name = str(args.get('tool') or '')
        if tool_name == 'exec':
            return {
                'ok': False,
                'tool': tool_name,
                'error': 'Tool "exec" is permanently refused in Kenforma.',
            }
        tool_args = dict(args.get('arguments') or {})
        session_id = str(args.get('session_id') or 'default')
        reset = bool(args.get('reset', False))
        part = self._get_sandbox_part(session_id, reset=reset)
        registry = cad_tool_registry()
        try:
            output = registry.execute(part, tool_name, tool_args)
            ok = True
            error = None
        except Exception as exc:
            output = None
            ok = False
            error = f'{type(exc).__name__}: {exc}'
        return {
            'ok': ok,
            'session_id': session_id,
            'tool': tool_name,
            'output': output,
            'error': error,
            'inspect': inspect_part(part).as_dict(),
        }

    def _tool_patch_source(self, args: dict[str, Any]) -> dict[str, Any]:
        path = self.jail.resolve(args['path'])
        if not path.is_file():
            return {'ok': False, 'rolled_back': False, 'error': f'File not found: {path.name}'}
        target = str(args['target'])
        replacement = str(args['replacement'])
        do_check = bool(args.get('check', True))

        original_bytes = path.read_bytes()
        original_text = original_bytes.decode('utf-8')
        if target not in original_text:
            return {
                'ok': False,
                'rolled_back': False,
                'error': 'Target snippet not found in source file.',
            }
        patched_text = original_text.replace(target, replacement, 1)

        # Syntax pre-check before touching disk
        try:
            compile(patched_text, str(path), 'exec')
        except SyntaxError as exc:
            return {
                'ok': False,
                'rolled_back': True,
                'error_type': 'SyntaxError',
                'error': f'SyntaxError at line {exc.lineno}: {exc.msg}',
            }

        path.write_text(patched_text, encoding='utf-8')
        if not do_check:
            return {
                'ok': True,
                'rolled_back': False,
                'path': str(path.relative_to(self.jail.root)),
            }

        try:
            check_res = self._tool_check({'path': str(path)})
        except Exception as exc:
            path.write_bytes(original_bytes)
            return {
                'ok': False,
                'rolled_back': True,
                'error_type': type(exc).__name__,
                'error': str(exc),
            }

        if check_res['exit_code'] == 2:
            path.write_bytes(original_bytes)
            return {
                'ok': False,
                'rolled_back': True,
                'error': 'Patched source failed kenforma_check; restored original file.',
                'check_errors': check_res['errors'],
            }

        return {
            'ok': True,
            'rolled_back': False,
            'path': str(path.relative_to(self.jail.root)),
            'exit_code': check_res['exit_code'],
            'warnings': check_res['warnings'],
            'n_features': check_res['n_features'],
        }

    def _tool_export(self, args: dict[str, Any]) -> dict[str, Any]:
        blocked = self._require_occ('kenforma_export')
        if blocked is not None:
            return blocked
        src_path = self.jail.resolve(args['path'])
        out_path = self.jail.resolve(args['out_path'])
        fmt = str(args.get('format') or 'step').lower()
        if fmt not in ('step', 'iges', 'stl', 'glb', '3mf'):
            return {'ok': False, 'error': f'Unsupported export format: {fmt!r}'}
        if not src_path.is_file():
            return {'ok': False, 'error': f'File not found: {src_path.name}'}

        result = self._run_file(src_path)
        if not result.success or result.part is None:
            return {
                'ok': False,
                'error': 'File did not build a Part',
                'errors': list(result.errors),
            }

        out_path.parent.mkdir(parents=True, exist_ok=True)
        from kenforma.export import export_iges, export_step, export_stl

        # Strictly enforce allow_itar=False on every export path.
        try:
            if fmt == 'step':
                exp = export_step(result.part, out_path, allow_itar=False)
            elif fmt == 'iges':
                exp = export_iges(result.part, out_path, allow_itar=False)
            elif fmt == 'stl':
                exp = export_stl(result.part, out_path, allow_itar=False)
            else:
                from kenforma.export.step import ITARViolationError
                from kenforma.runner import Classification

                cls = getattr(result.part, 'classification', None)
                if cls is None:
                    cls = getattr(result.part, '_classification', None)
                if cls in (Classification.ITAR, Classification.CLASSIFIED):
                    raise ITARViolationError(
                        f"Part '{result.part.name}' is {cls.value}; "
                        f"export refused (allow_itar=False)."
                    )
                if fmt == 'glb':
                    exp = result.part.export_glb(out_path)
                else:
                    exp = result.part.export_3mf(out_path)
        except Exception as exc:
            return {
                'ok': False,
                'format': fmt,
                'error_type': type(exc).__name__,
                'error': str(exc),
            }

        ok = bool(getattr(exp, 'success', out_path.is_file()))
        res: dict[str, Any] = {
            'ok': ok,
            'format': fmt,
            'out_path': str(out_path.relative_to(self.jail.root)),
            'errors': list(getattr(exp, 'errors', ()) or ()),
            'warnings': list(getattr(exp, 'warnings', ()) or ()),
        }
        if out_path.is_file():
            res['bytes'] = int(out_path.stat().st_size)
        if hasattr(exp, 'n_triangles'):
            res['n_triangles'] = int(exp.n_triangles)
        return res

    def _tool_dfm_report(self, args: dict[str, Any]) -> dict[str, Any]:
        blocked = self._require_occ('kenforma_dfm_report')
        if blocked is not None:
            return blocked
        path = self.jail.resolve(args['path'])
        if not path.is_file():
            return {'ok': False, 'error': f'File not found: {path.name}'}
        result = self._run_file(path)
        if not result.success or result.part is None:
            return {
                'ok': False,
                'error': 'File did not build a Part',
                'errors': list(result.errors),
            }
        from kenforma.analysis.dfm import run_dfm_report
        from kenforma.units import degree, mm

        pull = tuple(float(c) for c in (args.get('pull_direction') or (0.0, 0.0, 1.0)))
        min_draft = float(args.get('min_draft_deg', 1.0)) * degree
        min_thick = float(args.get('min_thickness_mm', 1.0)) * mm
        max_raw = args.get('max_thickness_mm')
        max_thick = None if max_raw is None else float(max_raw) * mm
        min_rad = float(args.get('min_internal_radius_mm', 1.0)) * mm
        samples = int(args.get('samples_per_face', 5))
        report = run_dfm_report(
            result.part,
            pull_direction=pull,
            min_draft_angle=min_draft,
            min_thickness=min_thick,
            max_thickness=max_thick,
            min_internal_radius=min_rad,
            samples_per_face=samples,
        )
        return {'ok': True, 'report': report.to_dict()}

    def _tool_pmi_export(self, args: dict[str, Any]) -> dict[str, Any]:
        blocked = self._require_occ('kenforma_pmi_export')
        if blocked is not None:
            return blocked
        src_path = self.jail.resolve(args['path'])
        out_path = self.jail.resolve(args['out_path'])
        if not src_path.is_file():
            return {'ok': False, 'error': f'File not found: {src_path.name}'}
        result = self._run_file(src_path)
        if not result.success or result.part is None:
            return {
                'ok': False,
                'error': 'File did not build a Part',
                'errors': list(result.errors),
            }
        from kenforma.export import DatumFeature, GDTFrame, export_step_ap242_pmi
        from kenforma.units import mm

        datums = [
            DatumFeature(
                d['letter'],
                d['face'],
                description=str(d.get('description') or ''),
            )
            for d in (args.get('datums') or ())
        ]
        frames = [
            GDTFrame(
                f['characteristic'],
                float(f['tolerance_mm']) * mm,
                f['face'],
                modifier=str(f.get('modifier') or 'RFS'),
                datums=f.get('datums') or (),
                diameter_zone=bool(f.get('diameter_zone', False)),
                name=f.get('name'),
                notes=str(f.get('notes') or ''),
            )
            for f in (args.get('gdt_frames') or ())
        ]
        emit_sidecar = bool(args.get('emit_json_sidecar', False))
        # Strictly enforce allow_itar=False
        exp = export_step_ap242_pmi(
            result.part,
            out_path,
            datums=datums,
            gdt_frames=frames,
            emit_json_sidecar=emit_sidecar,
            allow_itar=False,
        )
        sidecar_rel = (
            str(Path(exp.sidecar_path).resolve().relative_to(self.jail.root))
            if exp.sidecar_path
            else None
        )
        return {
            'ok': bool(exp.success),
            'schema': exp.schema,
            'out_path': str(out_path.relative_to(self.jail.root)),
            'sidecar_path': sidecar_rel,
            'n_datums': exp.n_datums,
            'n_gdt_frames': exp.n_gdt_frames,
            'errors': list(exp.errors),
            'warnings': list(exp.warnings),
        }

    def _tool_pmi_read(self, args: dict[str, Any]) -> dict[str, Any]:
        step_path = self.jail.resolve(args['path'])
        if not step_path.is_file():
            return {'ok': False, 'error': f'File not found: {step_path.name}'}
        from kenforma.geometry.step_pmi_read import read_step_pmi

        rt = read_step_pmi(step_path)
        return {
            'ok': True,
            'path': str(step_path.relative_to(self.jail.root)),
            'schema': rt.schema,
            'datums': rt.datums,
            'gdt_frames': rt.gdt_frames,
            'n_xcaf_dimtols': rt.n_xcaf_dimtols,
            'step_tolerance_entities': rt.step_tolerance_entities,
        }

    def _tool_auto_drawing(self, args: dict[str, Any]) -> dict[str, Any]:
        src_path = self.jail.resolve(args['path'])
        out_path = self.jail.resolve(args['out_path'])
        if not src_path.is_file():
            return {'ok': False, 'error': f'File not found: {src_path.name}'}
        result = self._run_file(src_path)
        if not result.success or result.part is None:
            return {
                'ok': False,
                'error': 'File did not build a Part',
                'errors': list(result.errors),
            }
        graph = result.part.to_semantic_graph(with_occ=False)
        part_name = graph['part']['name'] or src_path.stem
        title = str(args.get('title') or f'{part_name} Engineering Drawing')
        scale = str(args.get('scale') or '1:1')
        active_faces = [
            f['identifier']
            for f in graph['faces']
            if f['status'] == 'active'
        ]
        lo = graph['geometry']['bbox_min_si']
        hi = graph['geometry']['bbox_max_si']
        bbox_mm = [
            round((hi[0] - lo[0]) * 1000.0, 3),
            round((hi[1] - lo[1]) * 1000.0, 3),
            round((hi[2] - lo[2]) * 1000.0, 3),
        ]
        src_rel = str(src_path.relative_to(self.jail.root)).replace('\\', '/')
        faces_comment = ', '.join(active_faces[:12]) or '(none)'

        kendraw_source = (
            f'"""Auto-generated multi-view starter drawing for {part_name}."""\n'
            f'# Source part: {src_rel}\n'
            f'# BBox (mm): {bbox_mm[0]} x {bbox_mm[1]} x {bbox_mm[2]}\n'
            f'# Active named faces ({len(active_faces)}): {faces_comment}\n\n'
            'from kenforma.drawing import Drawing, DrawingMetadata, Sheet\n\n'
            'd = Drawing(\n'
            f'    sheet=Sheet.A(scale={scale!r}),\n'
            f'    metadata=DrawingMetadata(title={title!r}),\n'
            ')\n'
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        suffix = out_path.suffix.lower()
        if suffix in ('.svg', '.pdf'):
            from kenforma.drawing import Drawing, DrawingMetadata, Sheet

            drawing = Drawing(
                sheet=Sheet.A(scale=scale),
                metadata=DrawingMetadata(title=title),
            )
            try:
                drawing.export(out_path, backend=suffix.lstrip('.'))
            except ModuleNotFoundError as exc:
                if 'reportlab' in str(exc):
                    return {
                        'ok': False,
                        'error_type': 'MissingDependencyError',
                        'error': (
                            'PDF export requires optional reportlab '
                            '(pip install reportlab); use .svg or .kendraw instead.'
                        ),
                    }
                raise
        else:
            out_path.write_text(kendraw_source, encoding='utf-8')
        return {
            'ok': True,
            'out_path': str(out_path.relative_to(self.jail.root)),
            'part_name': part_name,
            'scale': scale,
            'bbox_mm': bbox_mm,
            'n_active_faces': len(active_faces),
            'active_faces': active_faces,
        }

    def _tool_solve_sketch3d(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.parity_tools import tool_solve_sketch3d

        return tool_solve_sketch3d(args)

    def _tool_run_motion_study(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.parity_tools import tool_run_motion_study

        return tool_run_motion_study(args)

    def _tool_dfm_audit(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.parity_tools import tool_dfm_audit

        return tool_dfm_audit(self, args)

    def _tool_mold_draft_audit(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.mfg_tools import tool_mold_draft_audit

        return tool_mold_draft_audit(args)

    def _tool_generate_cam_toolpath(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.mfg_tools import tool_generate_cam_toolpath

        return tool_generate_cam_toolpath(args)

    def _tool_closed_loop_dfm_to_cam(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.mfg_tools import tool_closed_loop_dfm_to_cam

        return tool_closed_loop_dfm_to_cam(self, args)

    def _tool_tolerance_stackup(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.engineering_tools import tool_tolerance_stackup

        return tool_tolerance_stackup(args)

    def _tool_mass_properties(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.engineering_tools import tool_mass_properties

        return tool_mass_properties(args)

    def _tool_fatigue_and_bolts(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.engineering_tools import tool_fatigue_and_bolts

        return tool_fatigue_and_bolts(args)

    def _tool_design_power_transmission(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.engineering_tools import tool_design_power_transmission

        return tool_design_power_transmission(args)

    def _tool_beam_and_buckling(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.physics_and_mfg_tools import tool_beam_and_buckling

        return tool_beam_and_buckling(args)

    def _tool_iso286_fit_and_pressfit(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.physics_and_mfg_tools import tool_iso286_fit_and_pressfit

        return tool_iso286_fit_and_pressfit(args)

    def _tool_pressure_vessel(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.physics_and_mfg_tools import tool_pressure_vessel

        return tool_pressure_vessel(args)

    def _tool_composite_laminate(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.physics_and_mfg_tools import tool_composite_laminate

        return tool_composite_laminate(args)

    def _tool_thermal_transfer(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.physics_and_mfg_tools import tool_thermal_transfer

        return tool_thermal_transfer(args)

    def _tool_vibration_and_critical_speed(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.physics_and_mfg_tools import tool_vibration_and_critical_speed

        return tool_vibration_and_critical_speed(args)

    def _tool_should_cost(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.physics_and_mfg_tools import tool_should_cost

        return tool_should_cost(args)

    def _tool_topology_optimize(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.advanced_mfg_tools import tool_topology_optimize

        return tool_topology_optimize(args)

    def _tool_cam_5axis_indexed(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.advanced_mfg_tools import tool_cam_5axis_indexed

        return tool_cam_5axis_indexed(args)

    def _tool_cam_turning_lathe(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.advanced_mfg_tools import tool_cam_turning_lathe

        return tool_cam_turning_lathe(args)

    def _tool_exploded_view(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.advanced_mfg_tools import tool_exploded_view

        return tool_exploded_view(args)

    def _tool_interference_audit(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.advanced_mfg_tools import tool_interference_audit

        return tool_interference_audit(args)

    def _tool_sheet_nesting(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.advanced_mfg_tools import tool_sheet_nesting

        return tool_sheet_nesting(args)

    def _tool_weld_sizing(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.advanced_mfg_tools import tool_weld_sizing

        return tool_weld_sizing(args)

    def _tool_fracture_lefm(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.advanced_mfg_tools import tool_fracture_lefm

        return tool_fracture_lefm(args)

    def _tool_hertz_contact(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.extended_eng_tools import tool_hertz_contact

        return tool_hertz_contact(args)

    def _tool_orifice_and_prv(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.extended_eng_tools import tool_orifice_and_prv

        return tool_orifice_and_prv(args)

    def _tool_cam_2d_profile_cut(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.extended_eng_tools import tool_cam_2d_profile_cut

        return tool_cam_2d_profile_cut(args)

    def _tool_shaft_fatigue_sizing(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.extended_eng_tools import tool_shaft_fatigue_sizing

        return tool_shaft_fatigue_sizing(args)

    def _tool_am_build_plate(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.extended_eng_tools import tool_am_build_plate

        return tool_am_build_plate(args)

    def _tool_plm_bom_diff(self, args: dict[str, Any]) -> dict[str, Any]:
        from kenforma.mcp.extended_eng_tools import tool_plm_bom_diff

        return tool_plm_bom_diff(args)

    # ── JSON-RPC 2.0 Protocol Dispatch ────────────────────────────────────────

    def call_tool(self, name: str, arguments: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        handler = self._dispatch.get(name)
        if handler is None:
            return {
                'ok': False,
                'error_type': 'UnknownToolError',
                'error': f'Unknown MCP tool: {name!r}',
            }
        try:
            return handler(dict(arguments or {}))
        except WorkspaceJailError as exc:
            return {
                'ok': False,
                'error_type': 'WorkspaceJailError',
                'error': str(exc),
            }
        except KeyError as exc:
            return {
                'ok': False,
                'error_type': 'InvalidParamsError',
                'error': f'Missing required argument: {exc}',
            }
        except Exception as exc:
            return {
                'ok': False,
                'error_type': type(exc).__name__,
                'error': str(exc),
            }

    def handle_request(self, message: dict[str, Any]) -> Optional[dict[str, Any]]:
        """Process one JSON-RPC 2.0 request dict; return response or None."""
        if not isinstance(message, dict) or message.get('jsonrpc') != '2.0':
            return {
                'jsonrpc': '2.0',
                'id': message.get('id') if isinstance(message, dict) else None,
                'error': {'code': -32600, 'message': 'Invalid JSON-RPC 2.0 Request'},
            }

        req_id = message.get('id')
        method = message.get('method')
        params = message.get('params') or {}

        # Notifications carry no id and expect no reply.
        if req_id is None and isinstance(method, str) and method.startswith('notifications/'):
            return None

        if method == 'initialize':
            return {
                'jsonrpc': '2.0',
                'id': req_id,
                'result': {
                    'protocolVersion': MCP_PROTOCOL_VERSION,
                    'capabilities': {'tools': {}},
                    'serverInfo': {
                        'name': SERVER_NAME,
                        'version': SERVER_VERSION,
                    },
                },
            }

        if method == 'ping':
            return {'jsonrpc': '2.0', 'id': req_id, 'result': {}}

        if method == 'tools/list':
            from kenforma.mcp.advanced_mfg_tools import advanced_mfg_tool_definitions
            from kenforma.mcp.engineering_tools import engineering_tool_definitions
            from kenforma.mcp.extended_eng_tools import extended_eng_tool_definitions
            from kenforma.mcp.mfg_tools import mfg_tool_definitions
            from kenforma.mcp.parity_tools import parity_tool_definitions
            from kenforma.mcp.physics_and_mfg_tools import physics_and_mfg_tool_definitions
            from kenforma.mcp.tools_v8 import tools_v8_definitions
            from kenforma.mcp.tools_v9 import tools_v9_definitions
            from kenforma.mcp.tools_v10 import tools_v10_definitions
            from kenforma.mcp.tools_v11 import tools_v11_definitions
            from kenforma.mcp.tools_v12 import tools_v12_definitions
            from kenforma.mcp.tools_v13 import tools_v13_definitions
            from kenforma.mcp.tools_v14 import tools_v14_definitions
            from kenforma.mcp.tools_v15 import tools_v15_definitions
            from kenforma.mcp.tools_v16 import tools_v16_definitions
            from kenforma.mcp.tools_v17 import tools_v17_definitions
            from kenforma.mcp.tools_v18 import tools_v18_definitions
            from kenforma.mcp.tools_v19 import tools_v19_definitions
            from kenforma.mcp.tools_v20 import tools_v20_definitions
            from kenforma.mcp.tools_v21 import tools_v21_definitions
            from kenforma.mcp.tools_v22 import tools_v22_definitions
            from kenforma.mcp.tools_v23 import tools_v23_definitions
            from kenforma.mcp.tools_v24 import tools_v24_definitions
            from kenforma.mcp.tools_v25 import tools_v25_definitions
            from kenforma.mcp.tools_v26 import tools_v26_definitions
            from kenforma.mcp.tools_v27 import tools_v27_definitions
            from kenforma.mcp.tools_v28 import tools_v28_definitions
            from kenforma.mcp.tools_v29 import tools_v29_definitions
            from kenforma.mcp.tools_v30 import tools_v30_definitions
            from kenforma.mcp.tools_v31 import tools_v31_definitions
            from kenforma.mcp.tools_v32 import tools_v32_definitions
            from kenforma.mcp.tools_v33 import tools_v33_definitions
            from kenforma.mcp.diagnostics_tools import diagnostics_tool_definitions
            from kenforma.mcp.optimize_tools import optimize_tool_definitions
            from kenforma.mcp.tools_v34 import tools_v34_definitions
            from kenforma.mcp.tools_v35 import tools_v35_definitions
            from kenforma.mcp.visual_inspect_tools import visual_inspect_tool_definitions

            core_tools = (
                _tool_definitions()
                + parity_tool_definitions()
                + mfg_tool_definitions()
                + engineering_tool_definitions()
                + physics_and_mfg_tool_definitions()
                + advanced_mfg_tool_definitions()
                + extended_eng_tool_definitions()
                + tools_v8_definitions()
                + tools_v9_definitions()
                + tools_v10_definitions()
                + tools_v11_definitions()
                + tools_v12_definitions()
                + tools_v13_definitions()
                + tools_v14_definitions()
                + tools_v15_definitions()
                + tools_v16_definitions()
                + tools_v17_definitions()
                + tools_v18_definitions()
                + tools_v19_definitions()
                + tools_v20_definitions()
                + tools_v21_definitions()
                + tools_v22_definitions()
                + tools_v23_definitions()
                + tools_v24_definitions()
                + tools_v25_definitions()
                + tools_v26_definitions()
                + tools_v27_definitions()
                + tools_v28_definitions()
                + tools_v29_definitions()
                + tools_v30_definitions()
                + tools_v31_definitions()
                + tools_v32_definitions()
                + tools_v33_definitions()
                + tools_v34_definitions()
                + tools_v35_definitions()
            )
            ai_native_tools = (
                visual_inspect_tool_definitions()
                + diagnostics_tool_definitions()
                + optimize_tool_definitions()
            )
            include_ai = isinstance(params, dict) and bool(params.get('include_ai_native', False))
            return {
                'jsonrpc': '2.0',
                'id': req_id,
                'result': {
                    'tools': core_tools + ai_native_tools if include_ai else core_tools,
                    'ai_native_tools': ai_native_tools,
                },
            }

        if method == 'tools/call':
            if not isinstance(params, dict) or 'name' not in params:
                return {
                    'jsonrpc': '2.0',
                    'id': req_id,
                    'error': {'code': -32602, 'message': 'tools/call requires params.name'},
                }
            tool_name = str(params['name'])
            tool_args = params.get('arguments') or {}
            if not isinstance(tool_args, dict):
                return {
                    'jsonrpc': '2.0',
                    'id': req_id,
                    'error': {'code': -32602, 'message': 'params.arguments must be an object'},
                }
            payload = self.call_tool(tool_name, tool_args)
            return {
                'jsonrpc': '2.0',
                'id': req_id,
                'result': {
                    'content': [
                        {
                            'type': 'text',
                            'text': json.dumps(payload),
                        }
                    ],
                    'isError': not bool(payload.get('ok', False)),
                },
            }

        return {
            'jsonrpc': '2.0',
            'id': req_id,
            'error': {'code': -32601, 'message': f'Method not found: {method!r}'},
        }

    def serve_stdio(
        self,
        stdin: Optional[TextIO] = None,
        stdout: Optional[TextIO] = None,
    ) -> int:
        """Serve newline-delimited JSON-RPC 2.0 over ``stdin`` / ``stdout``."""
        in_stream = sys.stdin if stdin is None else stdin
        out_stream = sys.stdout if stdout is None else stdout
        for raw_line in in_stream:
            line = raw_line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                err_resp = {
                    'jsonrpc': '2.0',
                    'id': None,
                    'error': {'code': -32700, 'message': f'Parse error: {exc}'},
                }
                out_stream.write(json.dumps(err_resp) + '\n')
                out_stream.flush()
                continue
            response = self.handle_request(message)
            if response is not None:
                out_stream.write(json.dumps(response) + '\n')
                out_stream.flush()
        return 0


# ── CLI subcommand plumbing ───────────────────────────────────────────────────

def add_mcp_subparser(subparsers: argparse._SubParsersAction) -> None:
    """Register ``kenforma mcp`` on the main CLI parser."""
    from kenforma.mcp.tool_catalog import CATEGORY_ORDER

    p = subparsers.add_parser(
        'mcp',
        help='Run the headless stdio JSON-RPC 2.0 MCP server for external AI agents',
    )
    p.add_argument(
        '--workspace',
        default='.',
        help='Workspace root directory (all file operations are jailed inside it)',
    )
    p.add_argument(
        '--allow-occ',
        action='store_true',
        help='Enable OpenCASCADE-backed tools (verify_brep, clash_clearance, export)',
    )
    p.add_argument(
        '--list-tools',
        action='store_true',
        help='Print the categorized catalog of all registered MCP tools and exit',
    )
    p.add_argument(
        '--category',
        choices=CATEGORY_ORDER,
        default=None,
        help='Filter --list-tools output to a single tool category',
    )
    p.add_argument(
        '--json',
        action='store_true',
        help='Format --list-tools output as JSON',
    )


def run_mcp_subcommand(args: argparse.Namespace) -> int:
    """Execute ``kenforma mcp`` (or ``--list-tools``)."""
    if getattr(args, 'list_tools', False):
        from kenforma.mcp.tool_catalog import format_tool_catalog

        print(
            format_tool_catalog(
                category=getattr(args, 'category', None),
                as_json=bool(getattr(args, 'json', False)),
            )
        )
        return 0
    server = KenformaMCPServer(
        workspace=args.workspace,
        allow_occ=bool(getattr(args, 'allow_occ', False)),
    )
    return server.serve_stdio()
