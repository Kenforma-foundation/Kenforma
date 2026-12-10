# Pipe expansion-loop study contract — Path A shell vs Path B 3D

**Seat:** FEM (Andrew via Lead, 2026-09-20).
**Phase:** 2 — one CAD host, two linear studies. Path A is
thin-wall / 2D shell linear stress. Path B is the heat +
thermal-stress physics phase from
`docs/fem-moose-libmesh-2026-09-19.md`.
**Stack:** MOOSE on libMesh; Exodus → VisIt. CalculiX and
deal.II are not the product path. DualBrep / CADFS stay
parked.
**STATUS / ROADMAP:** left to Planner. Do not edit
`docs/STATUS.md` from this seat.

Phase 1 (lifting-eye linear static) is unchanged:
`docs/fem-lifting-eye-linear-static-2026-09-20.md`.

---

## Case

One process in-plane rectangular expansion loop — NPS 2 Sch 40,
four long-radius 90° elbows between two anchors on the same
run axis — taught twice on the **same** centreline, OD, ID,
and wall.

Source of truth: `examples/pipe_expansion_loop.kenforma`
(#1397). Steel (`Material.steel()`). Authoring units are
inch; the study still speaks SI to MOOSE.

The pair exists to show **thin-wall / 2D shell linear stress
versus full 3D FEM**. Not two unrelated demos. One part, two
meshes, two decks, both Exodus files in VisIt.

| | Path A | Path B |
|---|---|---|
| Name | Thin-wall / 2D shell linear stress | Full 3D solid FEM |
| Mesh | Mid-surface shell. Thickness is a section property (`WALL`). | 3D hex through the wall; inner and outer sidesets |
| Physics | Linear-static only. Internal pressure. No conduction, no film, no solved \(T\). | Wall conduction + inner pressure + outer convection + thermal eigenstrain |
| Binary | `solid_mechanics-opt` | `combined-opt` (HeatTransferApp + SolidMechanicsApp) |
| Exodus | `disp_*`, shell `vonmises_stress`. No `T`. | `T`, `disp_*`, `vonmises_stress` |

Both paths stay linear. Neither is nonlinear metal, contact,
or a handbook flexibility factor standing in for the bend.

## Units

SI throughout. MOOSE is unitless; the numbers below *are* SI.

| Quantity | Unit |
|---|---|
| Length | m |
| Force | N |
| Stress / pressure / traction | Pa (N/m²) |
| Temperature | K |
| Conductivity | W/(m·K) |
| Film coefficient | W/(m²·K) |
| Thermal expansion | 1/K |

## Geometry (from the example)

NPS 2 Sch 40 via `pipe_size(2, 40)`. Long-radius 90° elbow:
`BEND_R = 1.5 * PIPE.nominal`. Mid-surface:
`MID_R = (OD + ID) / 2` — OD and ID are **diameters**, so
the shell tube radius is `MID_R / 2 = (OD + ID) / 4`.
Thickness is `WALL`.

| Feature | Inch (example) | SI (MOOSE) |
|---|---|---|
| OD | 2.375 | \(6.0325 \times 10^{-2}\) m |
| wall `WALL` | 0.154 | \(3.9116 \times 10^{-3}\) m |
| ID | 2.067 | \(5.25018 \times 10^{-2}\) m |
| Mid-surface diameter `MID_R` | 2.221 | \(5.64134 \times 10^{-2}\) m |
| Mid-surface tube radius | 1.1105 | \(2.82067 \times 10^{-2}\) m |
| Centreline radius `BEND_R` | 3.0 | \(7.62 \times 10^{-2}\) m |
| Elbow sweep | 90° × 4 | \(\pi/2\) rad × 4 |
| Inlet / outlet stub | 4.0 | \(1.016 \times 10^{-1}\) m |
| Outbound / return | 8.0 | \(2.032 \times 10^{-1}\) m |
| Cross leg | 12.0 | \(3.048 \times 10^{-1}\) m |

Centreline lives in XY: inlet stub along +X, four 90° LR
elbows (outbound +Y, cross +X, return −Y, outlet +X). Both
end planes are parallel to YZ — the two flange / anchor
faces on the **same run axis**.

Mesh consume: `fem/pipe_expansion_loop/mesh/generate_pipe_expansion_loop_meshes.py`
reads those inch parameters (`STUB`, `OUT`, `CROSS`, `BEND_R`)
and the `rename_face` aliases, then writes both committed
Path A/B meshes of this rectangular multi-elbow loop.
Sidesets keep the CAD aliases. Path A is the mid-surface
quads; Path B is the annular hex wall. Not a second part.
Not a mesher product.

## Named faces

Binds are the named faces on the example. Generated ids stay
valid; the aliases are what the meshes and the MOOSE decks
quote. `tests/test_example_tutorials_pipe_expansion_loop.py`
already holds both spellings.

| CAD identifier | Alias | Path A | Path B |
|---|---|---|---|
| `Loop.bottom` | `anchor_inlet` | End-circle fixity (line sideset) | Annular-end fixity |
| `Loop.top` | `anchor_outlet` | End-circle fixity (line sideset) | Annular-end fixity |
| `Bore.lateral` | `inner_bore` | Internal pressure on the shell plane (`ADDistributedLoadShell` on block `steel`; a mid-surface has no distinct ID face) | Internal pressure (`Pressure` on the ID) + fluid \(T\) (Dirichlet) |
| `Loop.lateral` | `outer_od` | Unused (no film, no solved \(T\)) | Outer convection (`ConvectiveHeatFluxBC`) |

## Material

Structural steel, isotropic, same \(E\) and \(\nu\) as the
lifting eye. Path B adds conduction and thermal expansion.

| Property | Value |
|---|---|
| Young's modulus \(E\) | \(2.10 \times 10^{11}\) Pa |
| Poisson's ratio \(\nu\) | 0.30 |
| Thermal conductivity \(k\) | 45 W/(m·K) |
| Linear expansion \(\alpha\) | \(1.2 \times 10^{-5}\) 1/K |
| Density | unused (Steady / one-step Transient) |

No plasticity, no contact, no self-weight.

## Loads and BCs (both paths)

Internal pressure \(p = 1.0\) MPa on the bore. Both nozzles
fixed: \(u_x = u_y = u_z = 0\) on `anchor_inlet` and
`anchor_outlet`. Path A also fixes `rot_x` and `rot_y` at
those end circles.

Straight-leg hoop check against \(pr/t\) with the
mid-surface radius:

\[
\frac{pr}{t} = \frac{10^{6} \times 2.82067\times 10^{-2}}{3.9116\times 10^{-3}} \approx 7.21\ \mathrm{MPa}
\]

Longitudinal membrane \(\approx pr/2t \approx 3.61\) MPa.
Both are well below steel yield — the point is the comparison,
not a code check.

### Path A only

MOOSE shell objects (`ADStressDivergenceShell`,
`ADComputeIncrementalShellStrain`,
`ADComputeIsotropicElasticityTensorShell`,
`ADComputeShellStress`). Thickness = `WALL`.
Pressure via `ADDistributedLoadShell` with
`project_load_to_normal = true` (gas pressure on the shell
plane; merged in MOOSE 2025-04, #30175). Quad winding puts
the right-hand normal along \(+\hat{r}_\mathrm{tube}\), so
a positive function is internal pressure pushing the wall
outward.

No heat modules. No prescribed \(\Delta T\). No `T` variable.

### Path B only

1. **Conduction** through the steel wall (`HeatConduction`).
   Fluid temperature on `inner_bore`: Dirichlet \(T = 423.15\) K
   (150 °C).
2. **Internal pressure** on `inner_bore` (`Pressure`, 1 MPa).
3. **Outer convective BC** on `outer_od`
   (`ConvectiveHeatFluxBC`): \(T_\infty = 293.15\) K,
   \(h = 25\) W/(m²·K). Not a prescribed OD temperature.
4. **Thermal stress** via `ComputeThermalExpansionEigenstrain`
   (\(\alpha = 1.2\times 10^{-5}\) 1/K, stress-free \(T = 293.15\) K)
   into the same small-strain elasticity as the lifting eye
   (`ComputeIsotropicElasticityTensor` +
   `ComputeLinearElasticStress`).

Through-wall \(\Delta T\) is small for steel + a still-air
film (conduction resistance \(\ll\) film). The thermal
stress that matters is constrained expansion of the hot
loop against the two fixed nozzles — the reason this
geometry is an expansion loop. Rectangular-loop flexibility
comes from the four 90° legs, not from a formula.

## Physics objects

**Path A:** shell kernels and materials listed above. One
Transient step (incremental shell strain). No
`Physics/SolidMechanics/QuasiStatic` — that action does not
build shells.

**Path B:** `HeatConduction` + `Physics/SolidMechanics/QuasiStatic`
(`strain = SMALL`, `eigenstrain_names = thermal_expansion`).
Steady Newton. Same coupling pattern as the MOOSE combined
thermomechanics tutorial.

## Binaries (aduggleby)

Path A runs on the binary already proven for the lifting
eye. `MOOSE_DIR` is the MOOSE checkout; it defaults to
`$HOME/projects/moose`:

`${MOOSE_DIR:-$HOME/projects/moose}/modules/solid_mechanics/solid_mechanics-opt`

`solid_mechanics-opt` is SolidMechanicsApp only. It does
**not** register `HeatConduction`, `HeatConductionMaterial`,
or `ConvectiveHeatFluxBC` (those live in HeatTransferApp).
Path B therefore needs CombinedApp:

`${MOOSE_DIR:-$HOME/projects/moose}/modules/combined/combined-opt`

Build once if that file is missing (same MOOSE checkout and
conda env `moose` as the 2026-09-19 spike):

```bash
cd "${MOOSE_DIR:-$HOME/projects/moose}/modules/combined"
make -j 8 METHOD=opt
```

`moose-opt` would also run Path B if someone builds the
full combined moose app; it is not on PATH on aduggleby.
Do not productize CalculiX or deal.II as a substitute.

Laptop commands: `fem/README.md`.

## What "done" means

A run on aduggleby, in the MOOSE conda env already proven
by the lifting-eye proof, that:

**Path A**

1. Reads `fem/pipe_expansion_loop/mesh/pipe_expansion_loop_shell.msh`
   consumed from `examples/pipe_expansion_loop.kenforma`,
   sidesets `anchor_inlet` and `anchor_outlet`.
2. Completes the linear-static shell solve.
3. Writes `path_a_shell_linear_static.e` (Exodus II).
4. That file carries `disp_x/y/z` and `vonmises_stress`.
   It does **not** carry `T`.
5. VisIt can open it. Field presence is enough via `ncdump`.

**Path B**

1. Reads `fem/pipe_expansion_loop/mesh/pipe_expansion_loop_solid.msh`
   from the same example, sidesets `anchor_inlet`,
   `anchor_outlet`, `inner_bore`, `outer_od`.
2. Completes the coupled conduction + small-strain solve.
3. Writes `path_b_solid_thermal.e` (Exodus II).
4. That file carries `T`, `disp_x/y/z`, and `vonmises_stress`.
5. VisIt can open it. Field presence is enough via `ncdump`.

CI does not run MOOSE. The smoke test in
`tests/test_fem_pipe_expansion_loop_smoke.py` checks the
contract, both inputs, both meshes, and the Exodus write
paths only.

## What the pair is supposed to show

Same geometry, both files in VisIt:

- Straight-leg hoop: Path A near \(pr/t\); Path B
  approaches it as \(t/r\) gets small. A large miss here
  means the two studies are not the same case.
- Elbow extrados / intrados: shell misses through-wall
  gradient and some local 3D. That disagreement is the
  lesson.
- Loop opening: Path A under pressure only vs Path B under
  pressure + solved \(T\) against fixed nozzles.
- Through-wall \(T\) and thermal stress: Path B only.

## Non-goals (this PR)

- Nonlinear / contact / self-weight / plasticity
- In-app fringe plots (VisIt is the viewer)
- Productizing CalculiX or deal.II
- DualBrep / CADFS
- Editing `docs/STATUS.md`
- Replacing Path A with Path B, or the reverse
- A handbook flexibility factor as the product path
- Blocking on a VisIt install (`ncdump` field checks are
  enough for the laptop proof notes)

Seat pointer: `fem/pipe_expansion_loop/README.md`.
