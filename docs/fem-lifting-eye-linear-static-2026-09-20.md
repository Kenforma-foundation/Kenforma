# Lifting-eye linear-static study contract

**Seat:** FEM (Andrew via Lead, 2026-09-20).
**Phase:** 1 only — linear static. Heat + thermal stress is the
next example, outlined, not solved here.
**Stack:** MOOSE on libMesh; Exodus → VisIt. See
`docs/fem-moose-libmesh-2026-09-19.md`. CalculiX and deal.II
are not the product path. DualBrep / CADFS stay parked.
**STATUS / ROADMAP:** left to Planner. Do not edit `docs/STATUS.md`
from this seat.

---

## Case

A steel bolted pad eye (one flat base plate + centred lug)
under a vertical hoist load. The plate is bolted down. The
hoist pulls on the eye bore.

This is the first product-shaped FEM slice: one study, one mesh,
one linear-elastic solve, one Exodus file VisIt can open.

## Units

SI throughout. MOOSE is unitless; the numbers below *are* SI.

| Quantity | Unit |
|---|---|
| Length | m |
| Force | N |
| Stress / pressure / traction | Pa (N/m²) |
| Young's modulus | Pa |

## Material

Structural steel, isotropic linear elastic:

- \(E = 2.10 \times 10^{11}\) Pa
- \(\nu = 0.30\)

No plasticity, no contact, no self-weight. Density is unused
in a Steady linear-static solve.

## Geometry

Source of truth: `examples/lifting_eye.kenforma` (bolted
pad eye; FEM aliases still the #1390 contract).
One rounded-rect plate, a lug centred on it and symmetric
about the XZ midplane, a 5 mm root quarter-round in the
lug profile, 2×2 M8 clearance holes, and a hoist bore
through both cheeks. The cheeks are sharp. Steel
(`Material.steel()`). Authoring units are mm; the
study still speaks SI to MOOSE.

The hex mesh is a coarse envelope of those extents (one
block for the plate, a rectangle of `LUG_W` × `LUG_T` ×
`LUG_H`). `PLATFORM_T` is 0 — there is no raised pad.
Crown and root quarter-rounds stay CAD-only. The mesh
stays 0-origin; the solid is pad-centred.

| Feature | Size (from the example) |
|---|---|
| Base plate | 104 mm × 72 mm × 6 mm (X × Y × Z), corner radius 8 mm |
| Raised platform | none (`PLATFORM_T` = 0; the plate is the pad) |
| Envelope base height | 6 mm (`FLANGE_T` + `PLATFORM_T`; what the hex consumes) |
| Lug | 80 mm wide (`LUG_W`) × 22 mm thick × 56 mm above the plate (`LUG_H`) |
| Hoist bore | Ø 20 mm, centre 16 mm above the plate top (concentric with the R40 crown; crown centre at z = 22 mm) |
| Root fillet | 5 mm quarter-round in the lug profile, where each side meets the plate (CAD-only) |
| Edge break | none; cheek edges are sharp |
| Bolt holes | M8 clearance (Ø 9 mm through), 2×2, 10 mm inset from the flange edges |

Mesh consume: `fem/lifting_eye/mesh/generate_lifting_eye_mesh.py`
reads those millimetre parameters and the `rename_face`
aliases from the example, writes a coarse hex
(`fem/lifting_eye/mesh/lifting_eye.msh`, Gmsh 2.2 ASCII)
of **this** envelope (the plate as one block, lug as a
rectangle) + 2×2 bolts + hoist bore — **1482 nodes /
808 hex** — and stamps sidesets with the CAD aliases.
MOOSE `FileMeshGenerator` reads that file. Not a second
part. Not a mesher product. A later seat may swap in an
OCC-derived Exodus / XDA; the sideset names stay the
aliases below.

## Boundary conditions

Binds are the named faces on the example. Generated ids
stay valid; the aliases are what the mesh and the MOOSE
deck quote. `tests/test_example_tutorials_lifting_eye.py`
already holds both spellings.

| CAD identifier | Alias | Condition |
|---|---|---|
| `Flange.bottom` | `mount_face` | Base fixity: \(u_x = u_y = u_z = 0\) |
| `Bolt1.wall` | `bolt_1` | Bolt-pattern fixity (front-left M8) |
| `Bolt2.wall` | `bolt_2` | Bolt-pattern fixity (front-right) |
| `Bolt3.wall` | `bolt_3` | Bolt-pattern fixity (back-left) |
| `Bolt4.wall` | `bolt_4` | Bolt-pattern fixity (back-right) |
| `HoistBore.wall` | `hoist_bore` | Hoist load: uniform +Z traction. \(F = 10\) kN over \(A = 2\pi r t\) with \(r = 10\) mm, \(t = 22\) mm, so \(t_z \approx 7.234\) MPa |

`lifting_eye_linear_static.i` uses those alias names as
boundaries: Dirichlet on `mount_face bolt_1 bolt_2 bolt_3
bolt_4`, Neumann on `hoist_bore`.

The traction is a pin-load smear, not a cosine bearing
distribution and not a shackle-contact solve.

## Physics

MOOSE `Physics/SolidMechanics/QuasiStatic`, small strain,
`ComputeIsotropicElasticityTensor` + `ComputeLinearElasticStress`.
Steady Newton solve. One time step. That is the whole phase-1
physics list.

## What "done" means

A run on aduggleby, in the MOOSE conda env already proven by
the prior spike, that:

1. Reads the mesh consumed from
   `examples/lifting_eye.kenforma`, sidesets named
   `mount_face`, `bolt_1`..`bolt_4`, `hoist_bore`.
2. Completes a linear-static solve.
3. Writes `lifting_eye_linear_static.e` (Exodus II).
4. That file carries displacement (`disp_x/y/z`) and stress
   (`vonmises_stress`, plus the diagonal stress components).
5. VisIt opens the Exodus file.

CI does not run MOOSE. The smoke test in
`tests/test_fem_lifting_eye_smoke.py` checks the contract, the
input, the mesh, and the Exodus write path only.

Laptop commands: `fem/README.md`. `MOOSE_DIR` is the MOOSE
checkout; it defaults to `$HOME/projects/moose`. The solver
is `${MOOSE_DIR:-$HOME/projects/moose}/modules/solid_mechanics/solid_mechanics-opt`.

## Non-goals (this PR)

- Heat conduction, convection, thermal expansion, thermal stress
- Nonlinear / contact / self-weight
- In-app fringe plots (VisIt is the viewer)
- Productizing CalculiX or deal.II
- DualBrep / CADFS
- Editing `docs/STATUS.md`

## Next example

Process pipe expansion loop on **one** CAD file
(`examples/pipe_expansion_loop.kenforma`), taught as two
paths on that same rectangular loop: **A** thin-wall / 2D shell
linear stress, **B** 3D solid with conduction + pressure
+ outer convection + thermal stress. Phase-2 contract:
`docs/fem-pipe-expansion-loop-phase2-2026-09-20.md`.
Lifting-eye phase 1 is unchanged.
