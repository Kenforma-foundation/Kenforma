# Closed-Loop AI Engineering Workflow & CyberCar Subsystem Benchmark

Kenforma is designed so an AI agent or optimization loop can edit parametric CAD
source directly, evaluate mass/volume/clearance constraints in parallel, solve
nested vehicle assemblies with `sparse_se3`, screen clashes with C++20/OpenMP
AABB broadphase, and emit manufacturing STEP files and 2D drawings in a single
headless pipeline.

## End-to-End Closed-Loop Pipeline

```text
Part.param (parameterized .kenforma)
    │
    ▼
run_design_loop (Python API or MCP tool `run_design_loop`, --workers N)
    ├─ Parallel candidate builds via KenformaRunner(params=...)
    ├─ Sketch & feature diagnostics
    ├─ Assembly `sparse_se3` mate solve
    └─ C++20/OpenMP AABB clash broadphase (`libkenforma_native`)
    │
    ▼
Optimal Candidate Verification & Manufacturing Handoff
    ├─ Visual inspection: `kenforma render` / MCP `inspect_part` (multi-view PNGs)
    ├─ Solid export:      `kenforma export --format step` (`--export-step`)
    └─ 2D drafting:       `kenforma draw <sheet>.kendraw --backend svg|pdf|dxf`
```

## 1. Declaring Sweepable Parameters (`Part.param`)

Any `.kenforma` part exposes sweepable design variables via `part.param(...)`.
The bundled showcase part
[`docs/examples/ai_design_loop_suspension_bracket.kenforma`](examples/ai_design_loop_suspension_bracket.kenforma)
declares three dimensional parameters with pint units and bounds:

- `flange_thickness` (`6.0 * mm`, bounds `3.0..12.0 mm`)
- `rib_height` (`18.0 * mm`, bounds `10.0..35.0 mm`)
- `hole_spacing` (`50.0 * mm`, bounds `35.0..70.0 mm`)

## 2. Running the Benchmark & Optimization CLI

Build the optional C++20/OpenMP native libraries once (zero CMake required):

```bash
python3 scripts/build_native.py --targets all
```

### Mode A: Closed-Loop Part Optimization (`--mode part`)

Run parallel closed-loop mass minimization with STEP export and multi-view PNG
rendering of the optimal candidate via
[`scripts/run_cybercar_ai_loop_benchmark.py`](../scripts/run_cybercar_ai_loop_benchmark.py):

```bash
python3 scripts/run_cybercar_ai_loop_benchmark.py \
  --mode part \
  --source docs/examples/ai_design_loop_suspension_bracket.kenforma \
  --method coordinate \
  --workers 4 \
  --max-evals 16 \
  --export-step out/bracket_opt.step \
  --render-png out/bracket_pngs \
  --out-json out/part_bench.json
```

### Mode B: Full-Vehicle Assembly Benchmark (`--mode assembly`)

Run full nested assembly loading, `sparse_se3` mate solving, and C++20/OpenMP
AABB clash broadphase timing on any assembly `.kenforma` file (such as the
CyberCar 6x4 master assembly):

```bash
python3 scripts/run_cybercar_ai_loop_benchmark.py \
  --mode assembly \
  --source <path/to/cybercar_master_assembly.kenforma> \
  --out-json out/cybercar_asm_bench.json
```

### MCP Tool Integration (`kenforma mcp`)

An AI agent connected over stdio JSON-RPC 2.0 (`kenforma mcp --workspace <dir>`)
drives the exact same loop without shell access:

1. Call `run_design_loop` with `path`, `objective`, `param_bounds`, `method`,
   `max_evals`, and `workers`.
2. Call `inspect_part` on the winning `--param` override to render annotated
   multi-view PNGs (`iso`, `front`, `top`, `right`) and inspect bounding boxes
   and B-rep validity.
3. Export production geometry via `kenforma export <part>.kenforma --param ... --format step --out <out>.step`
   and engineering drawings via `kenforma draw <sheet>.kendraw --backend pdf`.

## 3. Live Measured Results (Linux x86_64 Laptop, OCCT 8.0.1.2)

### Suspension Bracket Closed-Loop Optimization (`--mode part --workers 4`)

| Metric | Measured Value |
|---|---|
| Source | `docs/examples/ai_design_loop_suspension_bracket.kenforma` |
| Method / Budget | `coordinate`, `16` evaluations, `4` worker threads |
| Baseline Mass (eval 0) | `0.2102 kg` (`77,838.8 mm³`) |
| Optimal Mass (eval 13) | `0.1297 kg` (`48,035.6 mm³`, **-38.3% mass**) |
| Optimal Parameters | `flange_thickness=5.125 mm`, `rib_height=12.0 mm`, `hole_spacing=52.5 mm` |
| Loop Wall Time | `1,347.8 ms` (`~84.2 ms/eval` effective) |
| Clashes / Diagnostics | `0` clashes, `0` errors, `feasible=true` |
| STEP Export (`--export-step`) | `ok=true` (`840` STEP entities written) |
| Headless Multi-View PNGs (`--render-png`) | `ok=true`, `used_occ=true`, `4` views (`iso`, `front`, `top`, `right`), bbox `82.5 × 34.0 × 17.1 mm` |

### CyberCar 6x4 Full-Vehicle Master Assembly (`--mode assembly`)

Measured on `CyberCar_6x4_FullVehicle` (`6` nested subassemblies, `468` active
leaf part instances, `468` world AABB boxes, `6` top-level `mate_fixed`
constraints):

| Stage | NumPy Fallback (Cold Cache) | C++20/OpenMP (`libkenforma_native`, Warm Cache) |
|---|---:|---:|
| Assembly Load (`load_ms`) | `2,229.9 ms` | `1,433.4 ms` |
| `sparse_se3` Mate Solve (`solve_ms`) | `5.75 ms` (`converged=true`) | `3.27 ms` (`converged=true`) |
| AABB Clash Broadphase (`clash_ms`) | `8.18 ms` (`8,790` strict-interior pairs) | **`1.78 ms`** (`9,492` closed-interval pairs, **4.6× faster**) |
| End-to-End Total (`total_ms`) | `2,402.0 ms` | **`1,746.0 ms`** |

Both runs completed with `ok=true` and `0` errors.
