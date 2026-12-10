# Headless VisIt Exodus smoke

**Seat:** FEM (Andrew via Lead, 2026-09-20).
**Stack:** MOOSE on libMesh; Exodus → VisIt. See
`docs/fem-moose-libmesh-2026-09-19.md`. CalculiX and deal.II
are not the product path. DualBrep / CADFS stay parked.
**STATUS / ROADMAP:** left to Planner. Do not edit
`docs/STATUS.md` from this seat.

This note is the laptop / CI contract for the headless
MOOSE → Exodus → VisIt loop. It does not add in-app fringe
plots.

---

## Product map (viz only here)

| Code | Role |
|---|---|
| **MOOSE** | Structural / multiphysics FEM. Use it for as much as it covers. |
| **OpenFOAM** | Basic CFD / RANS (later). Same vis pattern: result → VisIt. |
| **NEK5000** | LES / DNS (later). Same vis pattern. |
| **VisIt** | The viewer. Headless SaveWindow is the smoke. |

This PR only lands the VisIt Exodus smoke. OpenFOAM and
NEK5000 do not get a script in this change; when those
seats write a result VisIt can open, they reuse
`scripts/visit_exodus_smoke.py` (or a sibling with the
same OpenDatabase → Pseudocolor → SaveWindow shape).

---

## What the smoke proves

Without a human at the GUI:

1. VisIt opens an Exodus II file (`OpenDatabase`).
2. It Pseudocolor-plots a named field (`AddPlot` +
   `DrawPlots`).
3. `SaveWindowAttributes` writes a PNG.
4. That PNG exists, is larger than 1 KB, and starts with
   the PNG magic bytes.

Exit 0 only on that success. Open / plot / save failure
is non-zero.

---

## Headless run

VisIt must be on PATH as `visit` or `visit-cli`. On
aduggleby the Lead is installing conda env `visit`.
Activate that env, or pass `--visit-bin`.

```bash
eval "$(conda shell.bash hook)"
conda activate visit

python scripts/visit_exodus_smoke.py \
  --exodus fem/pipe_expansion_loop/path_a_shell_linear_static.e \
  --var vonmises_stress \
  --out-png /tmp/path_a_vonmises.png
```

The script invokes `visit -cli -nowin -s <session>` (or
`visit-cli -nowin -s <session>`). There is no window.

Lifting-eye field is the same name:

```bash
python scripts/visit_exodus_smoke.py \
  --exodus fem/lifting_eye/lifting_eye_linear_static.e \
  --var vonmises_stress \
  --out-png /tmp/lifting_eye_vonmises.png
```

---

## MOOSE → Exodus → VisIt

Generate the Exodus on the laptop. `MOOSE_DIR` is the MOOSE
checkout; it defaults to `$HOME/projects/moose`. Do not commit `*.e`.
`fem/**/*.e` is gitignored. Meshes (`.msh`) and decks
(`.i`) stay in the tree.

**Path A (prefer — smaller shell mesh)**

```bash
eval "$(conda shell.bash hook)"
export CONDA_BUILD="${CONDA_BUILD-}"
set +u
conda activate moose
set -u
cd fem/pipe_expansion_loop
"${MOOSE_DIR:-$HOME/projects/moose}/modules/solid_mechanics/solid_mechanics-opt" \
  -i path_a_shell_linear_static.i
```

Writes `path_a_shell_linear_static.e`. Plot
`vonmises_stress`.

**Lifting eye**

```bash
cd fem/lifting_eye
"${MOOSE_DIR:-$HOME/projects/moose}/modules/solid_mechanics/solid_mechanics-opt" \
  -i lifting_eye_linear_static.i
```

Writes `lifting_eye_linear_static.e`. Same field.

Full laptop notes: `fem/README.md`.

---

## pytest

```bash
python -m pytest tests/test_visit_exodus_smoke.py -q
```

- No `visit` / `visit-cli` on PATH → the live PNG test
  skips. Wrapper unit tests still run (fake `visit`).
- VisIt present but no Exodus artifact → live test skips
  with the generate command above. There is no committed
  tiny synthetic Exodus in `tests/`.
- Both present → script runs; PNG exists, size > 1 KB,
  header `\x89PNG\r\n\x1a\n`.

`tests/test_fem_pipe_expansion_loop_smoke.py` asserts that
no Exodus under `fem/` is **tracked**. A laptop-generated
`.e` on disk is fine; committing one is not.

---

## Later: OpenFOAM / NEK5000

Same pattern, different reader:

1. Solver writes a VisIt-readable result (Exodus, VTK,
   or the native reader VisIt already ships).
2. Point `scripts/visit_exodus_smoke.py` (or a sibling)
   at that file and a known field.
3. Headless SaveWindow + PNG header check.

Do not invent a second viz stack. DualBrep / CADFS stay
parked. Do not edit `docs/STATUS.md`.
