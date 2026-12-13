---
name: kenforma-engineering
description: Guide AI agents through Kenforma v0.2.0's geometry-coupled engineering, manufacturing, PLM, and export suite. Use this whenever a user wants to run engineering analysis on Kenforma B-Rep solids (DFM, structural FEA, modal/PSD vibration, thermal networks, internal CFD, CAM feature recognition, tolerance stack-up, SE(3) clash kinematics, auto drawing sheets, casting DFM, AM build orientation, sheet-metal nesting/costing, PLM ECO impact, or release gates), discover the 29 canonical engineering engines, generate ERP BOM / AS9102 FAIR / PDR-CDR-PRR design review / STEP AP242 / Parasolid .x_t exports, or build and analyze Hero Assemblies v2-v9. Do not use for authoring basic .kenforma part geometry (use kenforma-author) or debugging sketch/solver failures (use kenforma-debug).
---

# Kenforma v0.2.0 Geometry-Coupled Engineering, PLM & Export Suite

Kenforma v0.2.0 pairs parametric CAD with a **geometry-coupled engineering stack**: every analysis, manufacturing, PLM, and export module is importable in pure Python (zero OpenCASCADE, PyQt6, or OpenGL required at import time), while live B-Rep-coupled entrypoints extract exact mass properties, face normals, cylindrical holes, wall thicknesses, and clearances directly from OpenCASCADE (`TopoDS_Shape`) solids.

## When this skill applies

Trigger on requests to:
- Discover or call any of the **29 canonical engineering engines** (`kenforma.analysis.canonical_registry`).
- Extract live B-Rep features from a built solid and run **geometry-coupled DFM, FEA, modal, thermal, internal flow, CAM, tolerance, clash, auto-drawing, casting, AM, sheet-metal, ECO, or release-gate** workflows.
- Export **ERP indented BOMs**, **AS9102 Rev C FAIR dossiers**, **PDR/CDR/PRR design review packs**, **STEP AP242 assemblies with PMI**, or **Parasolid `.x_t`** files.
- Instantiate or analyze **Hero Assemblies v2–v9** (planetary gearbox, turbocharger, linear stage, eVTOL pod, 6U CubeSat, liquid rocket engine, humanoid robot actuator, geared turbofan).

Do **not** trigger for writing a `.kenforma` part from scratch (`kenforma-author`) or diagnosing overconstrained sketches / failed booleans (`kenforma-debug`).

## Units & Runtime Conventions

- **`.kenforma` part files** require explicit Pint `Quantity` dimensions (`40.0 * mm`, `30.0 * degree`).
- **Engineering spec dataclasses** (`StructuralLoadSpec`, `ThermalBRepBoundarySpec`, `ReleaseGatePolicy`, etc.) take explicit SI / millimeter floats with unit-suffixed field names (`*_mm`, `*_mpa`, `*_n`, `*_nm`, `*_kg`, `*_deg`, `*_w`, `*_c`).
- **Import vs. execution:** Every `from kenforma... import ...` below succeeds without OpenCASCADE. Functions taking a live OCC `shape` (`TopoDS_Shape`) require `pythonocc-core=8.0.1.2` from `conda-forge` at call time.

---

## 1. Canonical Engineering Registry (29 Domains)

Use `kenforma.analysis.canonical_registry` to discover, resolve by alias, and dynamically load any of the 29 canonical engineering engines without memorizing module paths:

```python
from kenforma.analysis.canonical_registry import list_canonical_engines, resolve_engine, load_engine_callable

# List all 29 engines, or filter by discipline ('physics', 'fem', 'cam', 'export', ...)
all_engines = list_canonical_engines()
fem_engines = list_canonical_engines(discipline='fem')

# Resolve by canonical name or alias ('campbell', 'fair', 'swarf', 'busbar', ...)
entry = resolve_engine('rotordynamics')
fn = load_engine_callable('rotordynamics')
print(entry.canonical_name, entry.module_path, entry.entrypoint, fn)
```

### Complete 29-Domain Catalog

| # | Discipline | Canonical Name | Module & Entrypoint |
|---|---|---|---|
| 1 | `physics` | `rotordynamics_campbell` | `kenforma.physics.rotordynamics_campbell.analyze_rotordynamics_campbell` |
| 2 | `physics` | `acoustics_muffler` | `kenforma.physics.acoustics_muffler.analyze_muffler_system` |
| 3 | `physics` | `rocket_nozzle_cooling` | `kenforma.physics.rocket_nozzle_cooling.analyze_rocket_nozzle_cooling` |
| 4 | `physics` | `aeroelastic_flutter` | `kenforma.physics.aeroelastic_flutter.analyze_aeroelastic_flutter` |
| 5 | `fem` | `bolted_flange_gasket` | `kenforma.fem.bolted_flange_gasket.analyze_bolted_flange_gasket` |
| 6 | `fem` | `composite_delamination` | `kenforma.fem.composite_delamination.analyze_composite_delamination` |
| 7 | `cam` | `five_axis_swarf` | `kenforma.cam.five_axis_swarf.plan_five_axis_swarf` |
| 8 | `cam` | `wire_edm_process` | `kenforma.cam.wire_edm_process.plan_wire_edm_process` |
| 9 | `additive` | `ebm_thermal` | `kenforma.additive.ebm_thermal.analyze_ebm_thermal` |
| 10 | `mold` | `compression_molding` | `kenforma.mold.compression_molding.analyze_compression_molding` |
| 11 | `routing` | `hv_busbar` | `kenforma.routing.hv_busbar.analyze_hv_busbar` |
| 12 | `routing` | `cleanroom_hvac` | `kenforma.routing.cleanroom_hvac.evaluate_cleanroom_hvac` |
| 13 | `tolerance` | `datum_shift_mmc` | `kenforma.tolerance.datum_shift_mmc.analyze_datum_shift_mmc` |
| 14 | `toolbox` | `hydraulic_manifold` | `kenforma.toolbox.hydraulic_manifold.analyze_hydraulic_manifold` |
| 15 | `toolbox` | `cam_follower` | `kenforma.toolbox.cam_follower.analyze_cam_follower` |
| 16 | `assembly` | `hexapod_kinematics` | `kenforma.assembly.hexapod_kinematics.solve_hexapod_ik` |
| 17 | `assembly` | `sparse_se3_solver` | `kenforma.assembly.sparse_se3_solver.solve_sparse_se3_mates` |
| 18 | `solver` | `sparse_lm_solver` | `kenforma.solver.sparse_lm_solver.solve_sparse_sketch_lm` |
| 19 | `plm` | `lifecycle_lca` | `kenforma.plm.lifecycle_lca.evaluate_lifecycle_lca` |
| 20 | `plm` | `fmea_fta` | `kenforma.plm.fmea_fta.analyze_design_fmea` |
| 21 | `drawing` | `gdt_frame_svg` | `kenforma.drawing.gdt_frame_svg.render_fcf_svg` |
| 22 | `drawing` | `weld_symbol_svg` | `kenforma.drawing.weld_symbol_svg.build_weld_map_svg` |
| 23 | `drawing` | `parallel_hlr` | `kenforma.drawing.parallel_hlr.project_views_parallel` |
| 24 | `export` | `erp_bom_exporter` | `kenforma.export.erp_bom_exporter.rollup_erp_bom` |
| 25 | `export` | `as9102_fair_export` | `kenforma.export.as9102_fair_export.evaluate_fair_package` |
| 26 | `export` | `design_review_pack` | `kenforma.export.design_review_pack.build_design_review_pack` |
| 27 | `gpu` | `hiz_mdi_culler` | `kenforma.gpu.hiz_mdi_culler.cull_and_compact_instances` |
| 28 | `geometry` | `incremental_tess_cache` | `kenforma.geometry.incremental_tess_cache.compute_face_content_hash` |
| 29 | `analysis` | `perf_suite_v2` | `kenforma.analysis.perf_suite_v2.run_perf_suite_v2` |

---

## 2. Geometry-Coupled Bridge (`geom_engine_bridge`)

`kenforma.analysis.geom_engine_bridge` extracts a `LiveBRepFeatures` snapshot directly from an OCC `TopoDS_Shape` (volume, mass, bounding box, cylindrical hole diameters/depths, wall thickness, BRepCheck status) and runs a unified multi-discipline analysis bundle (`GeometryCoupledBundle`):

```python
from kenforma.analysis.geom_engine_bridge import extract_live_brep_features, run_geometry_coupled_analysis

# `occ_shape` is any TopoDS_Shape built by Kenforma or pythonocc-core
features = extract_live_brep_features(
    occ_shape,
    part_name='FlangePlate',
    material='aluminum_6061',
)
bundle = run_geometry_coupled_analysis(
    features,
    design_pressure_mpa=4.0,
    unit_cost_usd=125.0,
)
```

---

## 3. Live B-Rep-Coupled Workflows (14 Modules)

Each workflow below consumes a live OCC `TopoDS_Shape` directly (and also exposes pure-Python sub-solvers for unit-testing or parametric sweeps without OCC).

### 3.1 DFM Advisor (`kenforma.analysis.coupled_dfm_advisor`)

Checks minimum wall thickness, internal corner radii, draft angles along a pull direction, and hole L/D aspect ratios directly on a B-Rep solid:

```python
from kenforma.analysis.coupled_dfm_advisor import DFMProcessRules, inspect_brep_dfm

rules = DFMProcessRules(
    process='cnc_3axis',
    min_wall_mm=1.5,
    min_internal_radius_mm=1.5,
    min_draft_deg=0.0,
    max_hole_ld_ratio=6.0,
    pull_direction=(0.0, 0.0, 1.0),
)
dfm_report = inspect_brep_dfm(occ_shape, part_name='Housing', rules=rules)
```

### 3.2 Structural FEA (`kenforma.fem.coupled_structural_brep`)

Extracts cross-section inertia, slender length, and fillet stress concentration (`compute_fillet_kt`) from a B-Rep solid and evaluates combined bending, axial buckling, torsion, and von Mises safety factor:

```python
from kenforma.fem.coupled_structural_brep import StructuralLoadSpec, analyze_brep_structural

loads = StructuralLoadSpec(
    material='aluminum_6061',
    tip_bending_force_n=1200.0,
    axial_compressive_force_n=2000.0,
    applied_torque_nm=45.0,
    buckling_k_factor=2.0,
    min_required_sf=1.5,
)
struct_res = analyze_brep_structural(occ_shape, loads=loads)
```

### 3.3 Modal & PSD Vibration (`kenforma.fem.coupled_modal_brep`)

Extracts 3D mass and principal inertia tensors from a B-Rep solid, computes 6-DOF mount natural frequencies, Miles' equation 3-sigma Grms response, and frequency separation margin:

```python
from kenforma.fem.coupled_modal_brep import ModalMountSpec, analyze_brep_modal

mount = ModalMountSpec(
    density_kg_m3=2700.0,
    modulus_e_mpa=68900.0,
    mount_kx_n_per_m=1_500_000.0,
    mount_ky_n_per_m=1_500_000.0,
    mount_kz_n_per_m=2_400_000.0,
    excitation_freq_hz=120.0,
    min_separation_pct=20.0,
)
modal_res = analyze_brep_modal(occ_shape, spec=mount)
```

### 3.4 Thermal Network (`kenforma.fem.coupled_thermal_brep`)

Extracts volume, wetted convective area, and conduction path length from a B-Rep solid and solves steady-state peak temperature, thermal resistance, and transient ramp:

```python
from kenforma.fem.coupled_thermal_brep import ThermalBRepBoundarySpec, analyze_brep_thermal

thermal_spec = ThermalBRepBoundarySpec(
    material='aluminum_6061',
    heat_load_w=45.0,
    ambient_temp_c=25.0,
    convection_h_w_m2k=35.0,
    max_allowable_temp_c=105.0,
    transient_duration_s=300.0,
)
thermal_res = analyze_brep_thermal(occ_shape, spec=thermal_spec)
```

### 3.5 Internal Fluid Flow (`kenforma.physics.coupled_internal_flow_brep`)

Extracts hydraulic diameter, wetted perimeter, and passage length from a fluid-cavity B-Rep solid and computes Reynolds number, Darcy-Weisbach pressure drop, and cavitation margin:

```python
from kenforma.physics.coupled_internal_flow_brep import InternalFlowSpec, analyze_brep_internal_flow

flow_spec = InternalFlowSpec(
    fluid_name='water_25c',
    inlet_pressure_pa=350_000.0,
    volumetric_flow_lpm=18.0,
    surface_roughness_um=3.2,
    bend_loss_k=0.35,
)
flow_res = analyze_brep_internal_flow(fluid_cavity_shape, spec=flow_spec)
```

### 3.6 CAM Feature Recognition (`kenforma.cam.coupled_cam_recognizer`)

Recognizes machined pockets, bosses, planar faces, and cylindrical holes from a B-Rep solid and plans tool setups, stock envelope, and cycle time:

```python
from kenforma.cam.coupled_cam_recognizer import recognize_brep_cam_features

cam_plan = recognize_brep_cam_features(
    occ_shape,
    part_name='MachinedHousing',
    stock_allowance_mm=2.0,
    mrr_cm3_per_min=18.0,
)
```

### 3.7 Tolerance Stack-Up (`kenforma.tolerance.coupled_brep_stackup`)

Measures planar spans along an axis directly from two B-Rep solids and runs worst-case, RSS, and Monte Carlo Cpk clearance analysis:

```python
from kenforma.tolerance.coupled_brep_stackup import analyze_two_body_axial_clearance, run_brep_tolerance_stackup, StackupContributor

stack_res = analyze_two_body_axial_clearance(
    housing_shape,
    insert_shape,
    axis=(0.0, 0.0, 1.0),
    housing_tol_mm=0.05,
    insert_tol_mm=0.05,
    spec_min_mm=0.2,
    spec_max_mm=1.8,
)
```

### 3.8 SE(3) Clash & Kinematics Sweep (`kenforma.assembly.coupled_clash_kinematics`)

Generates an SE(3) linear/rotary trajectory and sweeps a moving B-Rep body against a static B-Rep body to report minimum clearance and exact clash volumes at every pose:

```python
from kenforma.assembly.coupled_clash_kinematics import generate_linear_rotary_trajectory, sweep_assembly_clash_kinematics

traj = generate_linear_rotary_trajectory(
    n_steps=11,
    duration_s=1.0,
    start_xyz_mm=(0.0, 0.0, 0.0),
    end_xyz_mm=(50.0, 0.0, 0.0),
    start_rz_deg=0.0,
    end_rz_deg=45.0,
)
clash_res = sweep_assembly_clash_kinematics(moving_shape, static_shape, traj, trajectory_name='StrokeSweep')
```

### 3.9 Auto Drawing Sheet (`kenforma.drawing.coupled_auto_sheet`)

Computes orthographic bounding boxes, picks a standard ISO/ASME scale, and writes a titled multi-view SVG engineering sheet directly from an OCC B-Rep:

```python
from kenforma.drawing.coupled_auto_sheet import AutoSheetSpec, compose_auto_drawing_sheet

sheet_spec = AutoSheetSpec(
    part_number='KF-1001',
    title='MOUNTING BRACKET',
    revision='A',
    material='AL 6061-T6',
    sheet_width_mm=297.0,
    sheet_height_mm=210.0,
)
sheet_res = compose_auto_drawing_sheet(occ_shape, spec=sheet_spec, out_svg_path='out/bracket_auto.svg')
```

### 3.10 Casting DFM (`kenforma.mold.coupled_casting_dfm_brep`)

Computes Chvorinov solidification modulus, draft angles, undercut faces, and riser sizing directly on a cast B-Rep solid:

```python
from kenforma.mold.coupled_casting_dfm_brep import CastingDFMSpec, analyze_brep_casting_dfm

cast_spec = CastingDFMSpec(
    alloy='aluminum_a356',
    pull_direction=(0.0, 0.0, 1.0),
    riser_modulus_factor=1.2,
)
cast_res = analyze_brep_casting_dfm(occ_shape, spec=cast_spec)
```

### 3.11 Additive Manufacturing Build Orientation (`kenforma.additive.coupled_am_orient_brep`)

Extracts face patches from a B-Rep solid and optimizes build orientation to minimize overhang support area and Z build height:

```python
from kenforma.additive.coupled_am_orient_brep import AMOrientationSpec, optimize_brep_am_orientation

am_spec = AMOrientationSpec(
    critical_overhang_deg=45.0,
    layer_thickness_mm=0.04,
    support_cost_weight=1.0,
    height_cost_weight=0.35,
)
am_res = optimize_brep_am_orientation(occ_shape, spec=am_spec)
```

### 3.12 Sheet-Metal Nesting & Laser Costing (`kenforma.sheet_metal.coupled_nest_cost_brep`)

Extracts flat blank footprints from OCC sheet-metal bodies, packs them onto stock sheets with kerf/margin rules, and estimates sheet utilization and laser-cutting cost:

```python
from kenforma.sheet_metal.coupled_nest_cost_brep import SheetNestCostSpec, extract_blank_from_occ_sheet_body, nest_and_cost_blanks

blank = extract_blank_from_occ_sheet_body(sheet_shape, part_id='SM-101', quantity=12)
nest_spec = SheetNestCostSpec(
    sheet_width_mm=1220.0,
    sheet_height_mm=2440.0,
    part_gap_kerf_mm=3.0,
    sheet_cost_usd=85.0,
)
nest_res = nest_and_cost_blanks([blank], spec=nest_spec)
```

### 3.13 PLM ECO Revision Impact (`kenforma.plm.coupled_eco_impact`)

Compares Revision A and Revision B B-Rep solids to quantify mass delta, bounding-box shift, face-count delta, and ECO severity classification:

```python
from kenforma.plm.coupled_eco_impact import compare_brep_revisions_eco

eco_dossier = compare_brep_revisions_eco(
    shape_rev_a,
    shape_rev_b,
    eco_id='ECO-2026-042',
    part_number='KF-PN-100',
    density_kg_m3=2700.0,
)
```

### 3.14 PLM Live B-Rep Release Gate (`kenforma.plm.coupled_release_gate`)

Runs a single-call PDR/CDR/PRR sign-off gate directly on a live B-Rep solid (BRepCheck validity, min wall, mass ceiling, embodied CO2, unit cost, and FAIR pass):

```python
from kenforma.plm.coupled_release_gate import ReleaseGatePolicy, run_live_brep_release_gate

policy = ReleaseGatePolicy(
    stage='CDR',
    min_wall_mm=1.5,
    max_mass_kg=10.0,
    max_embodied_co2_kg=150.0,
    max_unit_cost_usd=500.0,
)
gate_report = run_live_brep_release_gate(
    occ_shape,
    part_name='FlightBracket',
    material='aluminum_6061',
    revision='B',
    unit_cost_usd=125.0,
    policy=policy,
)
```

---

## 4. Export Suite v11–v13 (ERP, FAIR, Design Review, STEP AP242, Parasolid)

All five export modules run in pure Python (no OCC needed except `parasolid_xt_to_occ_shape`).

### 4.1 Indented ERP BOM Exporter (`kenforma.export.erp_bom_exporter`)

```python
from kenforma.export.erp_bom_exporter import BOMNode, rollup_erp_bom, export_erp_bom_package

root_bom = BOMNode(
    part_number='ASM-1000',
    description='Actuator Assembly',
    revision='B',
    unit_cost_usd=45.0,
    lead_time_days=5,
    children=(
        BOMNode('PRT-1001', 'Housing', quantity=1, unit_cost_usd=120.0, lead_time_days=14, unit_mass_kg=0.85),
        BOMNode('HW-M6-20', 'M6x20 SHCS', quantity=8, make_or_buy='BUY', unit_cost_usd=0.35, lead_time_days=3, unit_mass_kg=0.008),
    ),
)
summary = rollup_erp_bom(root_bom)
pkg = export_erp_bom_package(root_bom, out_dir='out/bom', stem='actuator_bom')
```

### 4.2 AS9102 Rev C FAIR & CoC Dossier (`kenforma.export.as9102_fair_export`)

Evaluates Forms 1/2/3 characteristic tolerances, computes pass/fail status, writes JSON/HTML/Markdown dossiers, and signs the JSON with a verifiable SHA-256 seal:

```python
from kenforma.export.as9102_fair_export import As9102FairPackage, As9102Form1, As9102Form2Item, As9102Form3Char, CertificateOfConformance, evaluate_fair_package, write_fair_dossier, verify_fair_seal
```

Call `evaluate_fair_package(pkg)` for the `FairEvaluationResult`, `write_fair_dossier(pkg, 'out/fair', stem='as9102_fair')` to write the files, and `verify_fair_seal(json_text)` to verify tamper-evidence.

### 4.3 PDR / CDR / PRR Design Review Pack (`kenforma.export.design_review_pack`)

Aggregates BOM, FAIR, FMEA, and Lifecycle LCA into a single gated sign-off dossier with SHA-256 seal verification:

```python
from kenforma.export.design_review_pack import DesignReviewMetadata, DesignReviewThresholds, build_design_review_pack, write_design_review_dossier, verify_design_review_seal

meta = DesignReviewMetadata(
    review_id='CDR-2026-001',
    program_name='Kenforma-Actuator',
    stage='CDR',
    assembly_part_number='ASM-1000',
    assembly_revision='B',
    lead_engineer='Lead Engineer',
    quality_approver='QA Lead',
    date_iso='2026-12-09',
)
pack = build_design_review_pack(meta, bom=summary, thresholds=DesignReviewThresholds())
written = write_design_review_dossier(pack, 'out/review', stem='cdr_pack')
```

### 4.4 STEP AP242 Assembly + PMI (`kenforma.export.step_ap242_assembly`)

Formats, writes, and round-trip parses ISO 10303-21 STEP AP242 multi-node assembly trees with embedded PMI callouts and canonical SHA-256 hashing:

```python
from kenforma.export.step_ap242_assembly import Ap242AssemblyNode, Ap242PmiCallout, format_step_ap242_assembly, write_step_ap242_assembly, read_step_ap242_assembly
```

### 4.5 Parasolid `.x_t` Bridge (`kenforma.export.parasolid_bridge`)

Writes and parses Parasolid transmit (`.x_t`) documents and converts them to live OCC shapes. **Note:** `ParasolidBody.primitive` must be uppercase (`'BOX'`, `'CYLINDER'`, `'CONE'`, or `'SPHERE'`):

```python
from kenforma.export.parasolid_bridge import ParasolidBody, format_parasolid_xt, parse_parasolid_xt, parasolid_xt_to_occ_shape

bodies = [
    ParasolidBody(name='BaseBlock', primitive='BOX', params_mm=(80.0, 60.0, 20.0)),
    ParasolidBody(name='BossPin', primitive='CYLINDER', params_mm=(12.0, 35.0), origin_mm=(40.0, 30.0, 20.0)),
]
xt_text = format_parasolid_xt(bodies)
doc = parse_parasolid_xt(xt_text)
# With pythonocc-core installed:
# occ_compound, is_valid, volume_mm3 = parasolid_xt_to_occ_shape(doc)
```

---

## 5. Hero Assemblies v2–v9 Reference Catalog

Every Hero Assembly provides a pure-Python engineering sizing/analysis function (zero OCC at import) paired with a live multi-solid OCC B-Rep builder:

| Version | Assembly | Module | Sizing / Analysis | OCC B-Rep Builder |
|---|---|---|---|---|
| **v2** | Planetary Gearbox | `kenforma.toolbox.planetary_gearbox_occ` & `kenforma.toolbox.gearbox_package` | `generate_planetary_gearbox_package` | `build_planetary_gearbox_assembly` |
| **v3** | Centrifugal Turbocharger | `kenforma.assembly.hero_turbocharger` | `size_turbocharger` | `build_turbocharger_rotor_occ` |
| **v4** | Ball-Screw Linear Stage | `kenforma.assembly.hero_linear_stage` | `analyze_linear_stage` | `build_linear_stage_occ` |
| **v5** | eVTOL Propulsion Pod | `kenforma.assembly.hero_evtol_pod` | `analyze_evtol_pod` | `build_evtol_propulsion_pod_occ` |
| **v6** | 6U CubeSat Spacecraft Bus | `kenforma.assembly.hero_cubesat_6u` | `analyze_cubesat_6u` | `build_cubesat_6u_occ` |
| **v7** | Liquid Rocket Thrust Chamber | `kenforma.features.occ_hero_rocket_engine` | `analyze_hero_rocket_engine` | `build_hero_rocket_engine_brep` |
| **v8** | Humanoid Robot Joint Actuator | `kenforma.features.occ_hero_robot_actuator` | `analyze_robot_actuator` | `build_hero_robot_actuator_brep` |
| **v9** | Geared Turbofan Core & Nacelle | `kenforma.features.occ_hero_turbofan` | `analyze_hero_turbofan` | `build_hero_turbofan_brep` |

Example (pure-Python sizing + optional OCC B-Rep build for Hero v8 and v9):

```python
from kenforma.features.occ_hero_robot_actuator import RobotActuatorSpec, analyze_robot_actuator, build_hero_robot_actuator_brep
from kenforma.features.occ_hero_turbofan import HeroTurbofanSpec, analyze_hero_turbofan, build_hero_turbofan_brep

actuator_metrics = analyze_robot_actuator(RobotActuatorSpec())
turbofan_metrics = analyze_hero_turbofan(HeroTurbofanSpec())
```

---

## 6. Minimal Runnable `.kenforma` Part for Coupled Engineering

Use a clean parametric `.kenforma` part like this as input to `KenformaRunner().run(...)` and `StepExporter` before feeding the resulting OCC shape into any coupled workflow above:

```python
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

WIDTH = 80.0 * mm
DEPTH = 50.0 * mm
THICK = 12.0 * mm
HOLE_DIA = 10.0 * mm

part = Part(
    name='engineering_bracket',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def base_profile(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (WIDTH, 0.0 * mm), (WIDTH, DEPTH), (0.0 * mm, DEPTH)],
        name='base_outline',
    )
    return sk

part.extrude(base_profile, depth=THICK, name='Base')

@part.sketch(part.plane_from_face('Base.top'))
def mount_hole(sk):
    c = sk.point(WIDTH / 2, DEPTH / 2)
    sk.circle(c, HOLE_DIA / 2, name='center_bore')
    return sk

part.cut_extrude(mount_hole, depth=THICK, name='CenterBore')
part.fillet(part.named_face('Base.top'), radius=2.0 * mm, name='TopFillet')
```

---

## 7. Headless CLI, First-Class `Part.*` API & Live Wired Hot-Paths

### Headless Engineering CLI (`kenforma/runner.py`)

```bash
# Multi-format export (step, glb, 3mf, usda, dxf, parasolid)
kenforma export examples/first_hour.kenforma --format glb --out out/first_hour.glb

# Engineering & coupled multiphysics analysis (17 modes: 5 core + 12 multiphysics)
kenforma analyze --list-modes --json
kenforma analyze examples/first_hour.kenforma --mode cnc_cycle [--use-occ] --json
# --mode: dfm | bom | fair | rfq | release-gate | creep | bolted_joint | gear_stress
#         composite_shell | cnc_cycle | radiation | reliability | contact | fracture
#         conjugate_ht | weld_distortion | emc

# Structural Part IR revision diff
kenforma diff rev_a.kenforma rev_b.kenforma --json

# Mesh-to-sheet-metal panel reverse engineering & headless multi-view silhouette / shaded-edge diff
kenforma reverse-engineer hull.stl --split cuts.json --out out/panels --thickness 1.2 --shutline-gap 3.0 --hem-return 8.0 --max-dev 1.5 --yup-to-zup --export-glb --json
kenforma render part.kenforma --views front_34,side,rear_34 --overlay ref.png --mode shaded_edges --include-interior-edges --out out/diff.png --metrics-json out/metrics.json
```

### First-Class `Part.*` Convenience & Multiphysics Methods (`kenforma/part/_part_convenience_api.py`, `_part_multiphysics_api.py`)

Any `Part` instance exposes direct convenience and multiphysics methods without manual boilerplate:

- **Export:** `part.export_glb(...)`, `part.export_3mf(...)`, `part.export_usda(...)`, `part.export_parasolid(...)`
- **Analysis, Release & 12 Multiphysics Modes:** `part.analyze_dfm(process='cnc_3axis', use_occ=False)`, `part.release_gate(stage='CDR', revision='A', use_occ=False)`, `part.list_analysis_modes()`, and `part.analyze(mode, use_occ=False, **kwargs)` for all 12 coupled multiphysics/CAM engines (`creep`, `bolted_joint`, `gear_stress`, `composite_shell`, `cnc_cycle`, `radiation`, `reliability`, `contact`, `fracture`, `conjugate_ht`, `weld_distortion`, `emc`).
- **Sheet Metal, Multibody, Sub-D & Reverse-Engineering:** `part.unfold_fold(...)`, `part.combine_bodies(op, main_body, tool_bodies, new_name=...)`, `part.extract_cavity(...)`, `SubDCage` (`inset_faces`/`extrude_faces`/`tag_faces`) + `part.subd_hull(cage=..., symmetry_plane='XZ', to_brep=True)`, `part.compare_silhouette(ref_image, camera='front_34', mode='shaded_edges', include_interior_edges=True, tight_crop_reference=True)`, and `MasterHull.from_mesh(..., yup_to_zup=True)` with exact plane-sliced `split_panels(...)` + `panels.export_glb()` (`kenforma.sheet_metal.from_hull`).

### Live Wired Hot-Path Architecture (`< 5,000 LOC` CI-Ratcheted Monolith Ceiling, `-44,170 LOC` / `-67.0%`)

- **B-Rep Evaluator & STEP Export (`kenforma/export/_step/evaluator.py`, `4,683 LOC`):** prefix-checkpoint partial rebuild (`PrefixCheckpointStore`), parallel STEP export, boolean healing (`boolean_healing_engine`), on-disk `PersistentBRepDiskCache`, per-face `IncrementalTessCache`, and content-addressed STEP output caching.
- **Drawings (`kenforma/drawing/document.py` & `occ_attrs.py`, `4,329 LOC`):** `parallel_hlr` + `hlr_visibility_cache`, `tnp_binding_v2`, `dim_associativity_engine`, and `view_clip_engine`.
- **Solvers & Assemblies (`kenforma/solver/solver.py`, `aidl.py` `4,221 LOC`, `kenforma/assembly/__init__.py`):** `sparse_lm_solver` + `cluster_memo_cache`, typed `aidl_ir` bridge, `sparse_se3_solver` in `Assembly.solve_mates()`, and `spatial_hash_broadphase` in `Assembly.find_clashes()`.
- **GPU Compute & Part Kernel (`kenforma/gpu/first_paint_lod.py` `4,343 LOC`, `kenforma/part/__init__.py` `4,139 LOC`):** GPU/CUDA compute kernels (`_cuda_compute_kernels.py`), `hiz_mdi_culler`, `incremental_bvh_refit`, and `quantized_mesh_pack`.
- **Turnkey DX & Release Docs:** `Dockerfile` + `docker/environment-occ.yml`, `examples/showcase_pipeline.py`, `kenforma mcp --list-tools [--category <cat>]`, `docs/releases/v0.4.0.md`, and `docs/performance-benchmarks.md`.

---

## 8. Common Pitfalls

1. **OCC-gated calls vs. pure-Python imports:** All 29 canonical engines and all 14 `coupled_*` modules import without OpenCASCADE. Only functions taking a live `TopoDS_Shape` (or `build_*_occ` / `build_*_brep` / `parasolid_xt_to_occ_shape`) require `pythonocc-core=8.0.1.2`.
2. **`ParasolidBody` primitive casing:** Always pass uppercase `'BOX'`, `'CYLINDER'`, `'CONE'`, or `'SPHERE'`; lowercase names fail validation.
3. **Tamper-evident seals:** `write_fair_dossier` and `write_design_review_dossier` embed a canonical SHA-256 seal in the JSON output; never hand-edit the JSON after sealing without regenerating it, or `verify_fair_seal` / `verify_design_review_seal` will return `False`.
4. **Pint quantities vs. dataclass floats:** Use Pint `Quantity` (`12.0 * mm`) inside `.kenforma` files and `Part`/`Sketch` calls; use plain unit-suffixed floats (`min_wall_mm=1.5`) in engineering spec dataclasses.
