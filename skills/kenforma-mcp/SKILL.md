---
name: kenforma-mcp
description: Connect to and drive Kenforma's 209-tool stdio JSON-RPC 2.0 MCP server (kenforma mcp), run headless CLI subcommands (kenforma export, analyze, diff, reverse-engineer, render), inspect Part.to_semantic_graph(), run deterministic multi-turn agentic CAD loops (live_cad_loop, cad_session_replay), and call sandboxed engineering, manufacturing, B-Rep, and export tools. Use whenever an AI agent needs to invoke Kenforma programmatically over MCP, query faces/DOF/B-Rep invariants, run engineering sizing calculators, or orchestrate automated CAD verification workflows.
---

# Driving Kenforma via MCP (`kenforma mcp`, 209 Tools)

Kenforma ships a zero-external-dependency **stdio JSON-RPC 2.0 MCP server** (`kenforma mcp`) exposing **209 deterministic tools** across CAD verification, B-Rep/PMI export, structural/thermal/fluid physics, CAM/sheet metal/routing, PLM/LCA/ERP, GPU/solver primitives, reverse-engineering/Sub-D/silhouette diff (`v35`), and agentic verification harnesses.

## Starting the MCP Server & Security Boundaries

```bash
# Pure-Python sandboxed mode (166 zero-OCC tools + file checks)
kenforma mcp --workspace /path/to/project

# Enable OpenCASCADE B-Rep/clash/STEP export tools (requires pythonocc-core)
kenforma mcp --workspace /path/to/project --allow-occ
```

Hard security invariants enforced by `KenformaMCPServer`:
- **Workspace jail (`WorkspaceJail`)**: every file path argument is resolved inside `--workspace`. Traversal via `..`, symlinks, or absolute paths outside the root raises `WorkspaceJailError`.
- **Export control (`allow_itar=False`)**: `kenforma_export` strictly enforces `allow_itar=False` and cannot be overridden by tool arguments.
- **OCC gating**: `kenforma_verify_brep`, `kenforma_clash_clearance`, `kenforma_export`, and `kenforma_semantic_graph` with `with_occ=true` require `--allow-occ` at startup.
- **Zero embedded LLM/HTTP calls**: every tool is local, deterministic, and returns structured JSON.

## JSON-RPC 2.0 Wire Protocol

Send newline-delimited JSON-RPC 2.0 requests on `stdin`; read responses on `stdout`.

### 1. Handshake (`initialize`)

```json
{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "cad-agent", "version": "1.0"}}}
```

### 2. Discover All 209 Tools (`tools/list`)

```json
{"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
```

### 3. Invoke a Tool (`tools/call`)

```json
{"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "kenforma_check", "arguments": {"path": "examples/first_hour.kenforma"}}}
```

Tool responses wrap a JSON string inside `result.content[0].text`. Success payloads carry `"ok": true` (and `result.isError` is `false`); failures set `result.isError: true` with `{"ok": false, "error_type": "...", "error": "..."}`.

## In-Process Python & Semantic Graph Access

For unit tests, batch scripts, or direct agent harnesses, invoke `KenformaMCPServer` in-process without spawning a subprocess:

```python
import json
from pathlib import Path
from kenforma.mcp.server import KenformaMCPServer, TOOL_NAMES

assert len(TOOL_NAMES) == 209
server = KenformaMCPServer(Path('.'), allow_occ=False)
resp = server.handle_request({
    'jsonrpc': '2.0',
    'id': 1,
    'method': 'tools/call',
    'params': {
        'name': 'kenforma_beam_and_buckling',
        'arguments': {'length_mm': 500.0, 'load_n': 2000.0, 'width_mm': 25.0, 'height_mm': 40.0},
    },
})
payload = json.loads(resp['result']['content'][0]['text'])
assert payload['ok'] is True
```

To inspect a part's feature DAG, sketch DOF, and `FaceRegistry` lineage directly in Python (the same structured graph returned by `kenforma_semantic_graph`), call `part.to_semantic_graph()`:

```python
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='plate', units=UnitSystem('mm', 'degree'))
graph = part.to_semantic_graph()
```

## Grouped Catalog of All 209 MCP Tools (v1–v35)

Call `tools/list` for full JSON Schema input definitions. The 209 tools span eight domains (including v29–v35 additions for SubD-to-NURBS, implicit TPMS hybrids, forming die tools, gear-train synthesis, harness EMC shielding, datum-scheme validation, glTF PBR / 3MF / USD / DXF-CAM export, NURBS G2 patch networks, direct sync edits, progressive strips, four-bar linkages, pipe spool isometrics, BOM balloon sync, mesh repair, PLMXML, family tables, and Issue #70/#75 `kenforma_reverse_engineer_hull` with `yup_to_zup`/`export_glb`, `kenforma_compare_silhouette_overlay` with `mode="shaded_edges"`/`include_interior_edges`/`tight_crop_reference`, and `kenforma_build_subd_crease_hull` with `SubDCage` `cage_ops` `inset_faces`/`extrude_faces`/`tag_faces` & `face_tags`):

| Domain | Representative MCP Tool Names |
|---|---|
| **Core CAD, B-Rep, PMI & Export (18)** | `kenforma_check`, `kenforma_semantic_graph`, `kenforma_query_faces`, `kenforma_verify_brep`, `kenforma_clash_clearance`, `kenforma_drawing_report`, `kenforma_patch_source`, `kenforma_export`, `kenforma_pmi_export`, `kenforma_pmi_read`, `kenforma_auto_drawing`, `kenforma_cad_preflight_gate`, `kenforma_parasolid_xt_bridge`, `kenforma_step_ap242_assembly`, `kenforma_step_stream_browse`, `kenforma_drawing_section_detail`, `kenforma_parallel_hlr_schedule`, `kenforma_boolean_healing_plan` |
| **Mechanics, FEA & Structures (28)** | `kenforma_beam_and_buckling`, `kenforma_fatigue_and_bolts`, `kenforma_pressure_vessel`, `kenforma_pressure_vessel_asme`, `kenforma_composite_laminate`, `kenforma_composite_delamination`, `kenforma_fracture_lefm`, `kenforma_api579_fad_lbb`, `kenforma_api579_lbb_assessment`, `kenforma_neuber_notch_strain`, `kenforma_creep_larson_miller`, `kenforma_hertz_contact`, `kenforma_shell_buckling_sp8007`, `kenforma_copv_netting_vessel`, `kenforma_copv_autofrettage_opt`, `kenforma_bolted_flange_pcc1`, `kenforma_shrink_fit_spin`, `kenforma_adhesive_lap_joint`, `kenforma_ibeam_gusset_joint`, `kenforma_sandwich_panel_analysis`, `kenforma_subsea_hull_implosion`, `kenforma_hyperelastic_oring_seal` |
| **Dynamics, Vibration, Fluid & Thermal (26)** | `kenforma_thermal_transfer`, `kenforma_thermal_stackup`, `kenforma_finned_heatsink_opt`, `kenforma_heat_exchanger_sizing`, `kenforma_vibration_and_critical_speed`, `kenforma_rotordynamics_campbell`, `kenforma_rotor_campbell_iso1940`, `kenforma_random_vibration_psd`, `kenforma_shock_response_srs`, `kenforma_aeroelastic_flutter`, `kenforma_propeller_blade_bem`, `kenforma_airfoil_wing_planform`, `kenforma_turbocharger_sizing`, `kenforma_rocket_nozzle_cooling`, `kenforma_pump_system_npsh`, `kenforma_orifice_and_prv`, `kenforma_control_valve_cv`, `kenforma_hydraulic_manifold`, `kenforma_manifold_surge_cavitation`, `kenforma_hydraulic_servo_bw`, `kenforma_pem_fuel_cell_stack`, `kenforma_cleanroom_hvac_iso14644`, `kenforma_acoustic_silencer_tl`, `kenforma_acoustic_panel_tl`, `kenforma_optical_lens_raytrace`, `kenforma_optical_baffle_sizing` |
| **Power Transmission, Mechanisms & Kinematics (20)** | `kenforma_design_power_transmission`, `kenforma_shaft_fatigue_sizing`, `kenforma_iso286_fit_and_pressfit`, `kenforma_spline_coupling_sizing`, `kenforma_bevel_gear_pair`, `kenforma_worm_gear_pair`, `kenforma_planetary_cycloidal_gear`, `kenforma_timing_belt_harmonic`, `kenforma_bearing_preload_iso281`, `kenforma_pillow_block_sizing`, `kenforma_brakes_clutches_sizing`, `kenforma_ballscrew_linear_sizing`, `kenforma_linear_stage_sizing`, `kenforma_flexure_stage_sizing`, `kenforma_torsion_leaf_spring`, `kenforma_belleville_stack_sizing`, `kenforma_robot_arm_fk_torque`, `kenforma_hexapod_ik_statics`, `kenforma_multibody_dynamics_sim`, `kenforma_run_motion_study` |
| **Manufacturing, CAM, Sheet Metal & Additive (28)** | `kenforma_dfm_report`, `kenforma_dfm_audit`, `kenforma_mold_draft_audit`, `kenforma_generate_cam_toolpath`, `kenforma_closed_loop_dfm_to_cam`, `kenforma_cam_5axis_indexed`, `kenforma_cam_turning_lathe`, `kenforma_cam_2d_profile_cut`, `kenforma_swarf_5axis_cam`, `kenforma_trochoidal_hsc_cam`, `kenforma_turn_mill_caxis`, `kenforma_thread_milling_tap`, `kenforma_wire_edm_4axis`, `kenforma_grinding_thermal_burn`, `kenforma_cam_setup_sheet`, `kenforma_cam_probing_wcs`, `kenforma_fixture_321_locator`, `kenforma_sheet_nesting`, `kenforma_sm_unfold_fold_roundtrip`, `kenforma_forming_die_analysis`, `kenforma_roll_hydroforming`, `kenforma_weld_sizing`, `kenforma_am_build_plate`, `kenforma_lpbf_process_window`, `kenforma_cfrp_3dp_layup`, `kenforma_graded_lattice_cost`, `kenforma_pneumatic_cylinder_iso`, `kenforma_parallel_gripper_sizing` |
| **Quality, Tolerance, PLM, LCA & Systems (22)** | `kenforma_tolerance_stackup`, `kenforma_statistical_tolerance_cpk`, `kenforma_datum_shift_mmc`, `kenforma_cmm_form_error`, `kenforma_gage_rr_gum_budget`, `kenforma_mass_properties`, `kenforma_should_cost`, `kenforma_process_breakeven`, `kenforma_supplier_rfq_eval`, `kenforma_plm_bom_diff`, `kenforma_reliability_weibull_sys`, `kenforma_dfmea_fault_tree`, `kenforma_fmea_fta_aiag`, `kenforma_dfa_boothroyd_eval`, `kenforma_six_sigma_rty_coq`, `kenforma_embodied_carbon_lca`, `kenforma_lifecycle_lca_iso14040`, `kenforma_evtol_pod_sizing`, `kenforma_cubesat_6u_sizing`, `kenforma_parabolic_dish_rf`, `kenforma_gearbox_housing_sizing`, `kenforma_pump_impeller_sizing` |
| **Surfacing, Routing, GPU, Solvers & Agentic Loops (28)** | `kenforma_boundary_surface_coons`, `kenforma_nurbs_class_a_eval`, `kenforma_heightmap_mesh_patch`, `kenforma_intersect_cavity_spec`, `kenforma_display_state_material`, `kenforma_freeze_ghost_audit`, `kenforma_part_feature_dag`, `kenforma_param_equations_eval`, `kenforma_sketch_shaded_contours`, `kenforma_rapid_sketch_3d_path`, `kenforma_solve_sketch3d`, `kenforma_sparse_lm_sketch_solve`, `kenforma_sparse_se3_mate_solve`, `kenforma_sketch_conflict_explain`, `kenforma_aidl_ir_compile`, `kenforma_block_pcg_solve`, `kenforma_hv_busbar_ampacity`, `kenforma_route_assembly_bom`, `kenforma_harness_3d_nailboard`, `kenforma_pid_pipe_autoroute`, `kenforma_gpu_hiz_mdi_cull`, `kenforma_gpu_lod_streaming`, `kenforma_gpu_bvh_ray_pick`, `kenforma_gpu_meshlet_cull`, `kenforma_sdf_live_preview`, `kenforma_spatial_hash_clash`, `kenforma_geom_engine_bridge`, `kenforma_canonical_engine_registry`, `kenforma_live_cad_loop_eval`, `kenforma_cad_session_replay` |

## Agentic CAD Loops & Deterministic Replay

### Multi-Turn Live CAD-Loop Harness (`kenforma.ai.live_cad_loop`)

Runs a deterministic multi-turn `MCP JSON-RPC -> FeatureDAG/TNP -> DFM/Tolerance/PLM Release Gate` verification loop with a canonical SHA-256 receipt (also callable via `kenforma_live_cad_loop_eval`):

```python
from kenforma.ai.live_cad_loop import CadLoopSpec, run_live_cad_loop

report = run_live_cad_loop('/tmp/cad_loop_ws', CadLoopSpec(part_name='FlightBracket'), run_occ=False)
assert report.all_passed
```

### Multi-Agent Event-Sourced Replay (`kenforma.ai.cad_session_replay`)

Verifies that concurrent multi-agent CAD edits with Lamport clocks converge to the identical SHA-256 state hash regardless of message arrival order (also callable via `kenforma_cad_session_replay`):

```python
from kenforma.ai.cad_session_replay import CadEditEvent, replay_session, verify_replay_determinism

events = [
    CadEditEvent('e1', 'agent_a', 1, 'add_feature', 'Pad', {'kind': 'extrude', 'params': {'depth': 10.0}}),
    CadEditEvent('e2', 'agent_b', 2, 'set_param', 'Pad', {'name': 'depth', 'value': 14.0}),
]
state = replay_session(events)
det = verify_replay_determinism(events, n_shuffles=5)
assert det.deterministic
```

## Headless CLI Subcommands & Live Wired Hot-Paths

In addition to `kenforma mcp`, agents can invoke one-shot CLI commands directly:

```bash
kenforma mcp --list-tools [--category <cat>] [--json]
kenforma export <file.kenforma> --format {step,glb,3mf,usda,dxf,parasolid} --out <path>
kenforma analyze --list-modes [--json]
kenforma analyze <file.kenforma> --mode {dfm,bom,fair,rfq,release-gate,creep,bolted_joint,gear_stress,composite_shell,cnc_cycle,radiation,reliability,contact,fracture,conjugate_ht,weld_distortion,emc} [--use-occ] [--json]
kenforma diff <rev_a.kenforma> <rev_b.kenforma> [--json]
python examples/showcase_pipeline.py
```

Or inspect the 8-domain catalog programmatically via `kenforma.mcp.tool_catalog` (`get_tools_by_category`, `format_tool_catalog`), build the turnkey OCC container (`Dockerfile` + `docker/environment-occ.yml`), or call the first-class `Part.*` convenience & multiphysics methods in Python (`part.export_glb()`, `part.export_3mf()`, `part.export_usda()`, `part.export_parasolid()`, `part.analyze_dfm()`, `part.release_gate()`, `part.analyze(mode, use_occ=False)`, `part.list_analysis_modes()`, `part.unfold_fold()`, `part.combine_bodies()`, `part.extract_cavity()`). All five core kernel monoliths are locked strictly under `< 5,000 LOC` in CI (`-44,170 LOC` / `-67.0%` cumulative; see `docs/releases/v0.4.0.md` and `docs/performance-benchmarks.md`).

## When to Call `kenforma mcp` vs Write `.kenforma` Directly

| Situation | Recommended Path |
|---|---|
| Authoring a new parametric part or assembly from a design brief | Write a `.kenforma` file directly (see `skills/kenforma-author/SKILL.md`), then validate via `kenforma check` or `kenforma_check`. |
| Querying face names, sketch DOF, or B-Rep invariants of an existing part | Call `kenforma_semantic_graph`, `kenforma_query_faces`, or `kenforma_verify_brep` over MCP. |
| Sizing hardware (bolts, gears, vessels, cooling, HVAC, LCA, tolerance) before modeling | Call the relevant MCP sizing tool (or `kenforma_canonical_engine_registry` to discover the canonical engine), then feed the verified dimensions into `.kenforma`. |
| Exporting STEP/STL/PMI or checking clash/preflight in a jailed workspace | Call `kenforma_export` (`allow_itar=False` enforced), `kenforma_clash_clearance`, or `kenforma_cad_preflight_gate`. |
| Coordinating multi-agent edits or automated regression loops | Use `kenforma_live_cad_loop_eval` and `kenforma_cad_session_replay`. |
