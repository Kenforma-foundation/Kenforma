# Kenforma

**GPU-native text-driven parametric CAD.** Describe geometry in Python, render directly from signed distance fields on the GPU, never touch a mesh, share parts via git.

```python
from kenforma.units import UnitSystem, inch
from kenforma.part  import Part, Material
import math

units = UnitSystem('inch', 'degree')
part  = Part(name='nozzle', units=units, material=Material.inconel())

# Parametric parabolic nozzle profile — every length is an explicit Quantity
R_THROAT, R_EXIT, L_DIV = 1.0 * inch, math.sqrt(8) * inch, 8.0 * inch
profile = [(R_THROAT + (R_EXIT - R_THROAT) * (i / 32) ** 2, L_DIV * i / 32)
           for i in range(33)]

@part.sketch(part.XZ_plane)
def nozzle_profile(sk):
    sk.polyline(profile, name='wall')
    return sk

NozzleBody = part.revolve(nozzle_profile, axis=part.axis.Z, name='Nozzle')
```

Hit `F5` and the GPU sphere-traces it directly. No mesh tessellation, no STL export, no rebuild step.

---

## What makes Kenforma different

- **SDF-first.** All geometry is signed distance fields evaluated per-pixel on the GPU. Single parts up to entire aircraft assemblies use the same renderer.
- **Differentiable.** Constraints solved via JAX autodiff through symbolic Sympy residuals. The solver knows exact gradients, not finite differences.
- **Equation-driven.** Involute gears, parametric airfoils, parabolic nozzles, and Archimedean volutes work natively. Things that require add-ins or scripting in GUI CAD are 5 lines of Python here.
- **Explicit units.** Every dimensional value is a pint `Quantity` — `6.0 * inch`, not `6.0`. A bare float is a type error, not a silent unit assumption.
- **Drawings from the same source.** The feature tree becomes an OpenCASCADE solid, hidden-line projection, and a Y14.5-dimensioned drawing in SVG or PDF — authored as a `.kendraw` file pinned to the part by hash.
- **AI-native.** Ships a zero-external-dependency **209-tool `kenforma mcp` JSON-RPC 2.0 server** (`kenforma mcp --workspace <dir> [--allow-occ]`, `allow_itar=False` enforced), `Part.to_semantic_graph()` for structured DAG/DOF/face-lineage inspection, and **4 CI-verified AI agent skills** in `skills/` (`kenforma-author`, `kenforma-debug`, `kenforma-mcp`, `kenforma-engineering`) plus `AGENTS.md`.
- **GPU-accelerated solver.** JAX with CUDA backend; constraint solving runs on the same GPU as rendering.
- **BVH-accelerated assemblies.** Bounding volume hierarchy in the shader scales rendering to thousands of parts.
- **ITAR-aware.** Files are tagged at the top, the runner reads the classification, and STEP export refuses controlled parts unless explicitly overridden.
- **Pull-based collaboration.** Assembly owners pull parts from team git repos via `kenforma pull` with commit/file-hash pinning and geometry hashes (`--status`, `--update`, `--record-geometry`), keeping parts and drawings as plain text in git with no central PLM database.

---

## `v0.5.5` Highlights & AI Agent Skills

See **[docs/releases/v0.5.5.md](docs/releases/v0.5.5.md)** (plus [docs/releases/v0.5.4.md](docs/releases/v0.5.4.md), [v0.5.3.md](docs/releases/v0.5.3.md), [v0.5.2.md](docs/releases/v0.5.2.md), [v0.5.1.md](docs/releases/v0.5.1.md), [v0.5.0.md](docs/releases/v0.5.0.md), [v0.4.0.md](docs/releases/v0.4.0.md), and [v0.3.0.md](docs/releases/v0.3.0.md)) for release notes and **[docs/performance-benchmarks.md](docs/performance-benchmarks.md)** for real measured end-to-end benchmarks.

- **Large-Assembly Scale & Instanced Export (`v0.5.5`):** Unique-part content-hash deduplication powers **22.6 ms / 21.0 KB** instanced glTF 2.0 GLB export and **265.1 ms** deduplicated STEP export on 120-part nested assemblies, **`14.1×`** faster broadphase clash detection (`77.5 ms → 5.5 ms`), and **`4.60 ms`** `sparse_se3` mate solving on the 184-part CyberCar full vehicle.
- **Live GPU-Native Compute & Sub-2s Cold-Path B-Rep (`v0.5.4`):** Steady-state `@jax.jit` CUDA kernels deliver **`16×–336×`** live speedups on `NVIDIA RTX PRO 2000 Blackwell` (`cuda:0`) across viewport culling/quantization, `177.1×` 1,024-body AABB clearance (`0.354 ms`), `199.8×` `128³` SDF isosurface extraction (`0.235 ms`), and `0.837 ms` sparse PCG FEM solves — paired with Cold-Path B-Rep Phase 4 cutting the 352-feature `castle_dice_tower.kenforma` build from **`35.7 s → 1.30 s` uncached (`27.5×`) / `1.95 s` full cold cached (`18.3×`) / `3.42 ms` warm**.

- **96.9% SolidWorks / NX feature parity** (`253/261` shipped, `102/102` must-have rows) backed by a **100% plugin-driven `Part` kernel** (`90/90` feature methods) and **100/100** passing tasks on the deterministic Autonomous Engineering Benchmark (`kenforma.ai.bench_v20`).
- **Deep CAD & Surfacing:** Sheet metal (`swept_flange`, `cross_break`, `insert_bends_rip`, `sm_vents`, `multibody_sheet_metal`, `band_parameters`, `unfold_fold_roundtrip`), 3D routing (`library_wizard`, `connection_points`, `route_assembly`, `harness_3d_router`, `pid_autorouter`), multi-body combine & intersect cavity, Class-A NURBS & unified surface controls, mold core/cavity splitting, 3D structural weldments, display states, freeze-bar ghosting, and 3D sketching.
- **14 Live B-Rep-Coupled CAE / CAM / PLM Workflows + 12 Multiphysics `Part.analyze()` / CLI Modes:** Structural FEA, modal vibration, thermal resistance, internal CFD, DFM advisor, CAM feature recognition, tolerance stack-up, SE(3) clash kinematics, casting/AM orientation, sheet nesting, auto-drawing SVG sheets, ECO change-impact, GO/NO-GO PLM release gates, plus `creep`, `bolted_joint`, `gear_stress`, `composite_shell`, `cnc_cycle`, `radiation`, `reliability`, `contact`, `fracture`, `conjugate_ht`, `weld_distortion`, and `emc`.
- **Production Interop & Export (v11–v13):** Hierarchical STEP AP242 assemblies with semantic PMI & SHA-256 verification, Parasolid `.x_t` ASCII bridge, glTF 2.0/GLB PBR, 3MF AM packages, OpenUSD `.usda` scenes, DXF CAM layers, ERP/MRP indented BOM, AS9102 FAIR, and PDR/CDR/PRR Design-Review sign-off packs.
- **Headless Engineering CLI (`kenforma export`, `kenforma analyze`, `kenforma diff`, `kenforma mcp`):**
  - `kenforma export <file.kenforma> --format {step,glb,3mf,usda,dxf,parasolid} --out <path>`
  - `kenforma analyze <file.kenforma> --mode {dfm,bom,fair,rfq,release-gate,creep,bolted_joint,gear_stress,composite_shell,cnc_cycle,radiation,reliability,contact,fracture,conjugate_ht,weld_distortion,emc} [--use-occ] [--json]` (or `kenforma analyze --list-modes [--json]`)
  - `kenforma diff <rev_a.kenforma> <rev_b.kenforma> [--json]`
  - `kenforma mcp --list-tools [--category <cat>] [--json]` (209 tools categorized across 8 domains via `kenforma/mcp/tool_catalog.py`)
  - `kenforma reverse-engineer <hull.glb|stl|obj> --split <cuts.json> --out <dir> [--thickness 1.2] [--shutline-gap 3.0] [--hem-return 8.0] [--max-dev 1.5] [--yup-to-zup] [--export-glb] [--json]` (`MasterHull` exact plane-sliced panel extraction, `yup_to_zup`, OCC fitting, STEP, `panels.export_glb()`, & CNC DXF pack)
  - `kenforma render <part.kenforma> --views front_34,side,rear_34 [--overlay <ref.png|jpg>] [--mode silhouette|shaded_edges] [--include-interior-edges] [--no-tight-crop] [--out <diff.png>] [--metrics-json <metrics.json>]` (sub-second headless multi-view silhouette & shaded interior-edge diff with `tight_crop_reference=True`; also `Part.compare_silhouette(...)` and `SubDCage` / `Part.subd_hull(cage=...)`)
- **Turnkey Docker/OCC Quickstart & End-to-End Showcase:** Build with `docker build -t kenforma .` (using `Dockerfile` + `docker/environment-occ.yml` with `conda-forge` `pythonocc-core=8.0.1.2`), or run `python examples/showcase_pipeline.py` for an end-to-end `Part` build → GLB/3MF/USDA export → DFM / CNC cycle / release-gate demo.
- **First-Class `Part.*` Convenience & Multiphysics API (`kenforma/part/_part_convenience_api.py`, `_part_multiphysics_api.py`):** Direct methods on `Part` for `export_glb`, `export_3mf`, `export_usda`, `export_parasolid`, `analyze_dfm` (plain + live OCC), `release_gate` (plain + live OCC), `analyze(mode, ...)` / `list_analysis_modes()`, `unfold_fold`, `combine_bodies`, and `extract_cavity`.
- **Live Wired Hot-Path Architecture & `< 5,000 LOC` Monolith Ceiling (`-44,170 LOC` / `-67.0%` Burn-Down, CI-Ratcheted):**
  - **B-Rep Evaluator & STEP Export (`kenforma/export/_step/evaluator.py`, `4,683 LOC`):** prefix-checkpoint partial rebuild (`PrefixCheckpointStore`), parallel STEP export, boolean healing (`boolean_healing_engine`), on-disk `PersistentBRepDiskCache`, per-face `IncrementalTessCache`, and content-addressed STEP output caching.
  - **Drawings (`kenforma/drawing/document.py` & `kenforma/drawing/binding/occ_attrs.py`, `4,329 LOC`):** multi-view `parallel_hlr` + `hlr_visibility_cache`, `tnp_binding_v2`, `dim_associativity_engine`, and `view_clip_engine`.
  - **Constraint & Assembly Solvers (`kenforma/solver/solver.py`, `kenforma/solver/aidl.py` `4,221 LOC`, `kenforma/assembly/__init__.py`):** `sparse_lm_solver` + `cluster_memo_cache`, typed `aidl_ir` bridge, `sparse_se3_solver` in `Assembly.solve_mates()`, and `spatial_hash_broadphase` in `Assembly.find_clashes()`.

---

## Hero Showcase & 5-Minute Quickstart

Go from clone to validated parametric CAD, live 3D export, engineering analysis, and AI-agent MCP tooling in under 5 minutes:

```bash
git clone https://github.com/Kenforma-foundation/kenforma.git && cd kenforma
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e .

# 1. Check, run, and tour the starter part
kenforma check examples/first_hour.kenforma
kenforma run examples/first_hour.kenforma
kenforma tour

# 2. Export 3D mesh, run engineering release-gate, diff revisions, and render views
kenforma export examples/filleted_block.kenforma --format glb --out out/block.glb
kenforma analyze examples/filleted_block.kenforma --mode release-gate --json
kenforma diff examples/filleted_block.kenforma examples/open_box.kenforma --json
kenforma render examples/filleted_block.kenforma --views front_34 --out out/block.png

# 3. Inspect or launch the 209-tool headless MCP server
kenforma mcp --list-tools
```

### Shipped Hero Engineering Models

| Model | Path | What it demonstrates |
|---|---|---|
| First-Hour Guided Part + Sheet | `examples/first_hour.kenforma`, `docs/first-hour/first_hour.kendraw` | Sketch-on-face, boolean union, shop-sheet drawing |
| 352-Feature Castle Dice Tower | `examples/castle_dice_tower.kenforma` | Dense B-Rep benchmark (`1.30 s` uncached / `1.95 s` cached / `3.42 ms` warm) |
| Centrifugal Turbopump Impeller | `examples/turbopump_impeller.kenforma` | Parametric bladed rotor & hub geometry |
| Cryogenic LOX/RP-1 Turbopump | `kenforma/features/occ_hero_cryo_turbopump.py` | Live-OCC multi-feature turbopump impeller + volute |
| Shrouded ROV Marine Thruster | `kenforma/features/occ_hero_rov_thruster.py` | Live-OCC Kort nozzle, stator vanes & hub assembly |
| Regenerative Rocket Chamber | `kenforma/features/occ_hero_rocket_engine.py` | Live-OCC contoured bell nozzle & cooling manifold |
| 6U CubeSat Structural Bus | `kenforma/assembly/hero_cubesat_6u.py` | Multi-part aerospace bus assembly & mates |
| End-to-End Pipeline Showcase | `examples/showcase_pipeline.py` | Part → GLB/3MF/USDA → DFM, CNC cycle & release-gate |
  - **GPU Compute & Part Kernel (`kenforma/gpu/first_paint_lod.py` `4,343 LOC`, `kenforma/part/__init__.py` `4,139 LOC`):** GPU/CUDA compute kernels (`_cuda_compute_kernels.py`), `hiz_mdi_culler`, `incremental_bvh_refit`, and `quantized_mesh_pack` wired into `FirstPaintGpuPipeline`.

### 60-Second Docker/OCC Quickstart & Hero Showcase

Run the full OpenCASCADE (`pythonocc-core=8.0.1.2`) stack in one command — no local conda setup required:

```bash
docker build -t kenforma .
docker run --rm -v "$PWD/out:/workspace/out" kenforma \
  python examples/showcase_pipeline.py --out /workspace/out
```

End-to-end production workflows verified on `main` (measured timings in **[docs/performance-benchmarks.md](docs/performance-benchmarks.md)**):

1. **Freeform Sub-D Styling → Plane-Sliced Sheet-Metal Panels → CNC DXFs:** Author a `SubDCage` Catmull-Clark crease hull with semantic face tags (`Part.subd_hull(cage=...)`), export post-boolean multi-material GLB & XCAF-tagged STEP, slice into manufacturable `press_brake`/`slip_roll` panels with `kenforma reverse-engineer`, and emit shop-ready DXF packs with explicit `OUTLINE` and `BEND` layers.
2. **Cast & CNC Housing Shop Drawing + Coupled CAE/CAM Gate:** Run `kenforma draw` for hidden-line Y14.5 SVG/PDF sheets and `kenforma analyze --mode {dfm,cnc_cycle,bolted_joint,fracture,release-gate} --use-occ --json` directly on live B-Rep solids.
3. **64-Part Exploded Assembly, Sparse SE(3) Mates & Indented BOM:** Solve closed-loop mechanisms with `Assembly.solve_mates(backend="sparse_se3")` (`plane_distance`, `coaxial`, `angle`, `limit_angle`, `gear`), inspect assemblies with `kenforma analyze <asm>.kenforma --mode bom` & `kenforma diff`, and render exploded views with `Drawing.add_bom_table(...)`.

### AI Agent Skills (`skills/*/SKILL.md`)

All four skills are continuously verified by `tests/test_skill_docs.py` against the live Python API:

| Skill | Purpose |
|---|---|
| [`skills/kenforma-author/SKILL.md`](skills/kenforma-author/SKILL.md) | Authoring `.kenforma` parts, assemblies, sheet metal, routing, surfacing, `Part.*` convenience API, and drawings |
| [`skills/kenforma-debug/SKILL.md`](skills/kenforma-debug/SKILL.md) | Diagnosing sketch conflicts, silent SDF failures, B-Rep healing, TNP lineage, and STEP import repair |
| [`skills/kenforma-mcp/SKILL.md`](skills/kenforma-mcp/SKILL.md) | Driving the 209-tool `kenforma mcp` JSON-RPC 2.0 server, CLI subcommands, `Part.to_semantic_graph()`, and live CAD loops |
| [`skills/kenforma-engineering/SKILL.md`](skills/kenforma-engineering/SKILL.md) | Running the 29-domain canonical engineering registry, 14 live B-Rep-coupled workflows, `Part.*` / CLI analysis, and Export v11–v13 |

---

## Status

See **[docs/STATUS.md](docs/STATUS.md)** — the single current-state document:
per-subsystem shipped/deferred status, test and example counts measured with
the command and date used, known bugs, and what could not be verified without
OpenCASCADE, CUDA, or a display.

[ROADMAP.md](ROADMAP.md) is what's next, grouped by the seats in
[docs/team-plan.md](docs/team-plan.md). [docs/decisions.md](docs/decisions.md)
is the dated decision log.

---

## Quick start

Linux (a **venv is required** — system pip is externally managed):

```bash
sudo apt install -y python3.12 python3.12-venv python3-pip git
git clone https://github.com/Kenforma-foundation/kenforma.git
cd kenforma
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[ui]"
python -m kenforma.ui
```

Open `examples/first_hour.kenforma` and hit `F5`. That is the first-hour
path: sketch on `Pad.top` → union → shop-sheet □. Writeup:
**[docs/first-hour.md](docs/first-hour.md)**. In the app: **Help → Hour
path**. CLI: `kenforma tour`.

Windows is the same venv from PowerShell (`py -3.12 -m venv .venv`).
Notes in **[INSTALL.md](INSTALL.md)**.

Kernel only, no GUI:

```bash
pip install -e .
kenforma check examples/first_hour.kenforma
```

Prerequisites, platform notes, GPU setup, STEP export via conda, keyboard
shortcuts and troubleshooting are all in **[INSTALL.md](INSTALL.md)**.

---

## Examples

69 parts and assemblies ship in `examples/` (including the
`micro_turbojet/` folder), and all 69 build (`tests/test_examples_sweep.py`).

| File | Demonstrates |
|------|-------------|
| `first_hour.kenforma` | Hour path: sketch on `Pad.top`, Union, shop-sheet □ |
| `drilled_block.kenforma` | Through-hole via `part.difference`: an Ø8 mm cylinder subtracted from a 40 × 40 × 24 mm block |
| `bracket.kenforma` | Basic extrude + cut, 4-hole linear pattern |
| `angle_bracket.kenforma` | Two brackets joined at 90° — L-frame assembly |
| `mount_plate.kenforma` | 2×2 bolt pattern with constraints |
| `bolt_stack.kenforma` | 6-instance assembly, BVH rendering |
| `engine_mount.kenforma` | Bracket bolted to a mount plate — assembly with mates |
| `rocker_arm.kenforma` | 3-body linkage, 12 simultaneous mates |
| `gearbox_flange.kenforma` | 10-bolt BCD, key slot, DOF=0 solve |
| `spur_gear.kenforma` | AGMA involute spur gear (toggle HIGH_DETAIL) |
| `pipe_reducer.kenforma` | ASME B36.10M `pipe_size()` lookup, sweep frustum |
| `volute_casing.kenforma` | Archimedean spiral polyline |
| `coffee_mug.kenforma` | `cut_revolve` + extrude + cut_extrude — handle, hollow body, finger hole |
| `castle_dice_tower.kenforma` | Dense single-part dice tower — 177 geometry-changing features, independent masonry joints. Notes in [`docs/castle-dice-tower-2026-09-22/README.md`](docs/castle-dice-tower-2026-09-22/README.md) |
| `b165_flange.kenforma` | ASME B16.5 NPS 4 Class 150 raised-face slip-on |
| `b165_rtj_flange.kenforma` | ASME B16.5 NPS 4 Class 300 ring-type-joint flange |
| `tapped_flange.kenforma` | Four M6×1.0 tapped holes around a bore |
| `sae_manifold.kenforma` | Three SAE J1926-1 straight-thread ports in a block |
| `open_box.kenforma` | Tray: shell with a top opening + named-edge fillets |
| `bolt.kenforma` | 3/8-16 UNC hex-head bolt, parametric |
| `m8_hex_bolt.kenforma` | M8×1.25 hex-head bolt, 30 mm long |
| `oring_endcap.kenforma` | AS568-214 face-seal o-ring groove |
| `oring_housing.kenforma` | Internal AS568-214 radial groove |
| `oring_piston.kenforma` | Two AS568-214 male radial grooves |
| `transparency_demo.kenforma` | `PartInstance.set_transparency()` — see-through casing |
| `transparency_shell.kenforma` | Hollow casing, the outer half of the demo |
| `transparency_inner.kenforma` | Impeller-like part that sits inside the casing |
| `nozzle.kenforma` | Parabolic de Laval nozzle (revolve, ITAR-tag demo) |
| `turbopump_impeller.kenforma` | Mixed-flow impeller, 6-vane circular pattern |
| `turbine_vane.kenforma` | 18-vane disk with ellipse SDF profiles |
| `starfighter.kenforma` | Four-wing assembly — 13 instances, 28 mates, solved in ~10 ms |
| `starfighter_fuselage.kenforma` | Revolved hull, canopy, cockpit recess, four wing-root pads |
| `starfighter_wing.kenforma` | S-foil wing panel, placed four times by the assembly |
| `starfighter_engine.kenforma` | Revolved nacelle with a bored intake duct |
| `starfighter_cannon.kenforma` | Stepped, revolved barrel with a bored muzzle |
| `micro_turbojet/micro_turbojet.kenforma` | Micro-turbojet assembly — 21 parts, 30 instances, 69 mates. File → Open and F5. Notes in [`docs/micro-turbojet-2026-09-25/README.md`](docs/micro-turbojet-2026-09-25/README.md); file list in [`examples/micro_turbojet/README.md`](examples/micro_turbojet/README.md) |
| `micro_turbojet/micro_turbojet_compressor.kenforma` | Twelve axial-flow two-guide lofted NACA compressor blades (hub / tip, LE/TE rails) |
| `micro_turbojet/micro_turbojet_diffuser.kenforma` | Twelve radial vaned two-guide lofted NACA diffuser vanes (hub / tip, LE/TE rails) |
| `micro_turbojet/micro_turbojet_ngv.kenforma` | Eight two-guide lofted NACA NGV vanes (hub / tip, LE/TE rails) |
| `micro_turbojet/micro_turbojet_turbine.kenforma` | Eight two-guide lofted NACA turbine blades (hub / tip, LE/TE rails) |
| `micro_turbojet/micro_turbojet_*.kenforma` | The other seventeen parts (shaft, casing, liners, intake, exhaust, fasteners, …) |

Drawings for `bracket`, `bracket_gdt` and `coffee_mug` live in `drawings/*.kendraw`.
Render one with `kenforma draw drawings/bracket.kendraw` — this needs `pythonocc-core`.

The three ITAR-tagged examples (`nozzle`, `turbine_vane`, `turbopump_impeller`)
carry demo tags to exercise the classification workflow; none contains
controlled data, and all three are tracked in the repo.

---

## Architecture

```
kenforma/
├── bvh.py              # BVH builder + GLSL emitter
├── pipe.py             # ASME B36.10M pipe sizes
├── flange.py           # ASME B16.5 flanges; rtj.py, oring.py, thread.py, sae_port.py
├── build_order.py      # Feature dependency ordering
├── polygon_validation.py
├── units/              # UnitSystem, strict explicit-Quantity API
├── color/              # Material colors, Oklch space
├── sketch/             # Point, Line, Arc, Circle, Ellipse, Polyline, Curve
├── solver/             # Variational + JAX autodiff constraint solver
├── part/               # Part, Material, FeatureNode, standards features
├── geometry/           # NamedFace, NamedEdge, FaceRegistry, tag propagation
├── assembly/           # Assembly, mate solver, warm-start
├── export/             # step.py — OCC B-rep construction, ITAR guard
├── drawing/            # .kendraw → SVG / PDF
│   ├── view/           #   HLR orthographic, section, detail
│   ├── annotation/     #   Y14.5 dimensions and tolerances
│   ├── backend/        #   SVG and PDF renderers
│   ├── layout/         #   Auto-layout, Y14.1 title block
│   ├── binding/        #   NamedFace ↔ OCC face matching
│   └── autodim/        #   Deterministic rules (LLM polish removed 2026-09-26)
├── gpu/                # CuPy SDF evaluator, JAX solver backend, raymarcher
├── runner.py           # Load .kenforma → Part or Assembly; the `kenforma` CLI
└── ui/
    ├── gl/             # GLSL SDF compiler + PBR + BVH
    └── mainwindow.py   # Qt6 app
```

The pipeline:

```
.kenforma file
    ↓ Python execution (explicit unit Quantities, no AST rewriting)
Part / Assembly object
    ↓ Constraint solve (JAX autodiff)
    ↓ Feature tree → GLSL emission
    ↓ BVH build (assemblies > 4 parts)
GLSL fragment shader
    ↓ Sphere-tracing per pixel on GPU
    ↓ Cook-Torrance PBR shading
Rendered frame
```

And, for manufacturing output, the same feature tree takes a second path:

```
Part
    ↓ OCC B-rep construction (kenforma/export/_step/evaluator.py)
    ↓ STEP file, or HLRBRep_Algo hidden-line projection
    ↓ Views + Y14.5 annotations (kenforma/drawing/)
SVG or PDF drawing
```

---

## License

Foundation-locked split (2026-09-20). See [LICENSE](LICENSE).

- **AGPL-3.0** — geometry kernel, SDF renderer, drawings engine
  ([`LICENSE.kernel`](LICENSE.kernel))
- **Apache-2.0** — format spec, parser, CLI, conformance suite, desktop
  application ([`LICENSE.desktop`](LICENSE.desktop))

Contributions use a Developer Certificate of Origin
([`DCO.txt`](DCO.txt), sign-off with `git commit -s`). How to contribute:
[CONTRIBUTING.md](CONTRIBUTING.md).

Third-party content: sample mechanical drawings are listed in
[`docs/drawing-references/measurements.yaml`](docs/drawing-references/measurements.yaml),
fetched into `.cache/drawing-references/`, and are not committed. That
manifest and the opt-in fetch stay permanently under Decision 2 (DIY,
locked 2026-09-20). CC BY-SA
sheets (3.0 or 4.0) are under `cc-by-sa/` in that layout. The three Launch
chassis drawings are GPL-3 and are under `gpl-3/`. Logos on those sheets
are trademarks and are reference use only.

For project state: [docs/STATUS.md](docs/STATUS.md) and
[docs/team-plan.md](docs/team-plan.md). The superseded session handoffs
were removed from the working tree; private history still holds them.
`docs/archive/` keeps [DESIGN-2026-04.md](docs/archive/DESIGN-2026-04.md).
