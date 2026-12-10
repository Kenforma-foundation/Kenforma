# Kenforma FEM seat

Phase 1: linear-static lifting-eye under hoist load.
Phase 2: the same process rectangular expansion loop taught
twice — Path A thin-wall / 2D shell, Path B 3D solid with
heat + thermal stress.
Stack is locked: **MOOSE on libMesh; Exodus → VisIt**.
See `docs/fem-moose-libmesh-2026-09-19.md`. CalculiX and
deal.II are not the product path.

| File | Role |
|---|---|
| `docs/fem-lifting-eye-linear-static-2026-09-20.md` | Phase-1 study contract |
| `lifting_eye/lifting_eye_linear_static.i` | MOOSE linear-elastic input |
| `examples/lifting_eye.kenforma` | CAD host — bolted pad eye; `mount_face` / `bolt_*` / `hoist_bore` |
| `lifting_eye/mesh/lifting_eye.msh` | Hex mesh consumed from the example (Gmsh 2.2) |
| `lifting_eye/mesh/generate_lifting_eye_mesh.py` | Reads the example; writes that mesh |
| `lifting_eye/mesh/README.md` | Alias map: `mount_face` / `bolt_*` / `hoist_bore` |
| `docs/fem-pipe-expansion-loop-phase2-2026-09-20.md` | Phase-2 study contract — Path A shell vs Path B 3D |
| `examples/pipe_expansion_loop.kenforma` | CAD host (#1397) — `anchor_inlet` / `anchor_outlet` / `inner_bore` / `outer_od` |
| `pipe_expansion_loop/path_a_shell_linear_static.i` | Path A — mid-surface shell, pressure only |
| `pipe_expansion_loop/path_b_solid_thermal.i` | Path B — 3D wall, heat + pressure + thermal stress |
| `pipe_expansion_loop/mesh/pipe_expansion_loop_shell.msh` | Path A mid-surface quads |
| `pipe_expansion_loop/mesh/pipe_expansion_loop_solid.msh` | Path B annular hex wall |
| `pipe_expansion_loop/mesh/generate_pipe_expansion_loop_meshes.py` | Reads the example; writes both meshes |
| `kenforma.fem.StudyMesh` | OCC 8 / gmsh study mesh; FileMeshGenerator `.msh` |
| `tests/test_fem_lifting_eye_smoke.py` | Phase-1 CI without MOOSE |
| `tests/test_fem_pipe_expansion_loop_smoke.py` | Phase-2 CI without MOOSE |
| `scripts/visit_exodus_smoke.py` | Headless Exodus → VisIt → PNG |
| `tests/test_visit_exodus_smoke.py` | VisIt smoke; skips if no `visit` / no `.e` |
| `docs/fem-visit-smoke-2026-09-20.md` | Headless loop + laptop generate commands |

STATUS / ROADMAP stay with Planner.

---

## Laptop proof (aduggleby)

Conda env `moose` is at `$HOME/miniconda3/envs/moose`
(from the 2026-09-19 spike). Activate with nounset-safe conda
(the env's `activate_zzz_moose-build.sh` references unset
`CONDA_BUILD`):

```bash
eval "$(conda shell.bash hook)"
export CONDA_BUILD="${CONDA_BUILD-}"
set +u
conda activate moose
set -u
```

INL conda `moose` package was unavailable (HTTP 502 on
`conda.software.inl.gov`). There is no `moose-opt` on PATH
in that env. Use the module binaries below, built
`METHOD=opt` from `$MOOSE_DIR`. `MOOSE_DIR` is the MOOSE
checkout; it defaults to `$HOME/projects/moose`.

VisIt is the viewer. Field presence is enough with
`ncdump` / netCDF4 when the GUI is not installed:

```bash
ncdump -v name_nod_var,name_elem_var path_to_exodus.e
```

On aduggleby the Lead is installing conda env `visit`.
Activate that env so `visit` / `visit-cli` is on PATH,
then the headless smoke (no human, PNG on disk):

```bash
conda activate visit
python scripts/visit_exodus_smoke.py \
  --exodus fem/pipe_expansion_loop/path_a_shell_linear_static.e \
  --var vonmises_stress \
  --out-png /tmp/path_a_vonmises.png
```

See `docs/fem-visit-smoke-2026-09-20.md`. Interactive:

```bash
visit -o lifting_eye_linear_static.e
visit -o path_a_shell_linear_static.e
visit -o path_b_solid_thermal.e
```

Do not commit `*.e`. `fem/**/*.e` is gitignored.

### Phase 1 — lifting eye (`solid_mechanics-opt`)

```bash
cd fem/lifting_eye
"${MOOSE_DIR:-$HOME/projects/moose}/modules/solid_mechanics/solid_mechanics-opt" \
  -i lifting_eye_linear_static.i
```

That writes `lifting_eye_linear_static.e` next to the deck.
Confirmed fields: `disp_x`, `disp_y`, `disp_z`,
`vonmises_stress` (plus `stress_xx/yy/zz`).

Mesh path in the input is `mesh/lifting_eye.msh`, resolved
from the input file. `cd fem/lifting_eye` keeps the Exodus
product next to the deck.

### Phase 2 Path A — shell (`solid_mechanics-opt`)

Same binary as the lifting eye. Shell kernels and
`ADDistributedLoadShell` live in SolidMechanicsApp.

```bash
cd fem/pipe_expansion_loop
"${MOOSE_DIR:-$HOME/projects/moose}/modules/solid_mechanics/solid_mechanics-opt" \
  -i path_a_shell_linear_static.i
```

Writes `path_a_shell_linear_static.e`. Expected fields:
`disp_x`, `disp_y`, `disp_z`, `vonmises_stress`. No `T`.

### Phase 2 Path B — 3D thermal solid (`combined-opt`)

`solid_mechanics-opt` cannot run Path B: `HeatConduction`,
`HeatConductionMaterial`, and `ConvectiveHeatFluxBC` are
HeatTransferApp objects. CombinedApp links both modules.

If `${MOOSE_DIR:-$HOME/projects/moose}/modules/combined/combined-opt`
is missing, build it once in the same `moose` env:

```bash
cd "${MOOSE_DIR:-$HOME/projects/moose}/modules/combined"
make -j 8 METHOD=opt
```

Then:

```bash
cd fem/pipe_expansion_loop
"${MOOSE_DIR:-$HOME/projects/moose}/modules/combined/combined-opt" \
  -i path_b_solid_thermal.i
```

Writes `path_b_solid_thermal.e`. Expected fields: `T`,
`disp_x`, `disp_y`, `disp_z`, `vonmises_stress`.

`moose-opt` would also run Path B if the full moose app
is built later; it is not required.

## CI

Hosted CI is gitleaks only. The hardware job collects
`tests/test_fem_lifting_eye_smoke.py`,
`tests/test_fem_pipe_expansion_loop_smoke.py`, and
`tests/test_visit_exodus_smoke.py` with the rest of the
pure-Python tier. The FEM smokes do **not** run MOOSE.
They check file presence, study-contract keywords, input
blocks, Exodus write flags, and that the committed meshes
parse as Gmsh 2.2 with the CAD-alias sidesets. The VisIt
smoke skips when `visit` is missing or no `.e` is on disk.

To regenerate meshes from the examples (stdlib only):

```bash
python fem/lifting_eye/mesh/generate_lifting_eye_mesh.py
python fem/pipe_expansion_loop/mesh/generate_pipe_expansion_loop_meshes.py
```

## Verification

Analytic pin for the Phase 1 solid → StudyMesh → MOOSE path: a
steel box cantilever, L = 200 mm, b = h = 20 mm, E = 210 GPa,
ν = 0.3, P = 1 kN tip load in −z. The root face (`root`, x = 0)
is fixed; the tip face (`tip`, x = L) carries the force. Tip
u_z is the `SideAverageValue` of `disp_z` on `tip`.

Timoshenko (κ = 5/6 for a rectangle, G = E / (2(1+ν))):

```text
δ = P L³ / (3 E I) + P L / (κ G A)
```

Tolerance: |u_z − δ| / |δ| ≤ 2 % at 5 mm mesh (order 2). The
10 mm mesh must be no closer than the 5 mm mesh
(|err(5 mm)| < |err(10 mm)|) and the two meshes must differ.
Sign is negative. |u_x| and |u_y| stay under 1 % of |u_z|.

```bash
python -m pytest tests/test_fem_cantilever_verification.py \
  tests/test_fem_linear_static.py::test_hw_runner_moose_solve_lifting_eye \
  -m occ -v -rA
```

Needs pythonocc-core 8.0.1.2, gmsh, and a MOOSE solid-mechanics app
(`solid_mechanics-opt` or `combined-opt`; the hardware `fem`
job runs combined-opt via `KENFORMA_MOOSE_EXE`). The live
gmsh minSICN ≥ 0.10 gate is unchanged; `MeshSizeFromCurvature`
stays 6.

## What this is not

- In-app fringe plots
- A mesher product
- A CalculiX or deal.II port
- A claim that Path A replaces Path B, or the reverse
