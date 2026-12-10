# How the kernel works

**Status:** architecture stub (Wave 220 Kernel leftover, Decision 4′ 0.1 IN).
**Seat:** 1 (Kernel).
**STATUS.md:** left for Planner.

A short map of the **shipped** kernel path for an external reader:
sketch → solve / AIDL → part features → boolean solids → export / STEP.
It does not invent features. It is not a tutorial (that is the
[first-hour path](first-hour.md)). It is not a format catalog (that is
[format-spec v0.1](format-spec-v0.1.md)). It is not a redo of
#1456 AIDL AtFront consume.

Units, pint rules, and the `.kenforma` writing contract live in
[`DESIGN.md`](../DESIGN.md). This stub only names the modules an
incoming reader walks.

---

## The shipped path

```
.kenforma source
      │
      ▼
execute_kenforma_source()          kenforma.units / kenforma.runner
      │
      ▼
Part feature tree                  kenforma.part
      │
      ├─► @part.sketch             kenforma.sketch
      │         │
      │         ▼
      │   ConstraintSolver         kenforma.solver
      │   emit_aidl / solve_aidl   kenforma.solver.aidl   (optional interchange)
      │
      ├─► part features            extrude / revolve / sweep / …
      │
      ├─► boolean solids           union / difference / intersection
      │
      ├─► SDF viewport             kenforma.gpu   (F5; no OCC)
      │
      └─► FeatureEvaluator         kenforma.export.step
                │
                ▼
          StepExporter → ISO-10303-21
```

`examples/first_hour.kenforma` is the smallest file that walks
sketch → extrude → `part.union`. Open it, then F5. Writeup:
[docs/first-hour.md](first-hour.md).

---

## 1. Sketch

A `.kenforma` file is Python that builds a `Part`.
`KenformaRunner` executes it (`execute_kenforma_source`) and then
checks every sketch.

`@part.sketch(plane)` creates a `Sketch` on a reference plane
(`XY_plane` / `XZ_plane` / `YZ_plane`, an offset of those, or a
plane from a named planar face) and registers a `FeatureNode` with
`kind='sketch'`. The decorated function fills entities
(points, lines, circles, polylines, …) and optional constraints,
then returns the sketch.

Dimensional values are explicit pint `Quantity`s. The kernel
normalises to SI metres / radians at the DSL boundary. A bare
number is a `TypeError` — see DESIGN.md §2–§3.

Sketches are authoring identity, not a solid. The next additive
or cut feature consumes them by name. Duplicate sketch names
inside one `Part` raise.

Code: `kenforma/part/__init__.py` (`Part.sketch`),
`kenforma/sketch/`.

---

## 2. Solve / AIDL

After exec, the runner runs `ConstraintSolver` on each sketch
(`kenforma.solver`). The solver builds a variable registry,
reduces what it can, and converges residuals (LBFGS by default).
A polyline-only sketch with no free points is already defined by
its point list and skips the DOF warning.

**AIDL** (`kenforma.solver.aidl`, Jones et al., arXiv:2502.09819)
is the interchange, not a second kernel. G30 credit (honest Abutting+
close, or one named residual) is specified in
[`docs/sc-g30-aidl.md`](sc-g30-aidl.md):

| Direction | Entry | What it does |
| --- | --- | --- |
| Emit | `emit_aidl(obj)` | Walk a Kenforma sketch / solid / assembly → AIDL text |
| Consume | `sketch_from_aidl(text)` | Reconstruct a `Sketch` (`ast` only — no `exec`) |
| Solve | `solve_aidl(obj)` | Solid → `ConstraintSolver`; Assembly → mate solve |

Named AIDL leftovers (AtFront #1456, AtBottom, AtTop, …) consume
as first-class placement mates or honestly refuse. This stub does
not restate those rules. Unknown or mismatched constructors
refuse; they do not invent AABB geometry.

Assembly mates are a later solve (`solve_assembly` on the runner).
They are not this sketch-to-solid path.

---

## 3. Part features

The feature tree **is** the program. `Part` methods append
`FeatureNode`s in order. Executing the tree top-to-bottom builds
the solid.

Shipped kinds (format-spec v0.1 catalog — do not treat this list
as a promise of kinds that are not on that catalog):

| Kind | Role |
| --- | --- |
| `sketch` | Authoring; consumed by a later solid |
| `extrude` / `cut_extrude` | Prism; hole-role countersink included |
| `revolve` / `sweep` | `hollow=True` is cut_revolve / cut_sweep |
| `pattern_linear` / `pattern_circular` | |
| `mirror` / `loft` / `shell` / `draft` | |
| `fillet` / `chamfer` | Refuse rather than skip |
| `import_step` | S1 foreign body; compound, never fuse |
| `import_iges` | Foreign IGES body; compound, never fuse. A well-formed lone type-128 imports as an open face; B-spline loss is the OCC transfer result, not a file-pointer count |
| `union` / `difference` / `intersection` | Real solids — next section |

`smooth_union` stays in `UNBUILT_FEATURE_KINDS` and raises
`FeatureBuildError` rather than writing a stub.

Named faces (`Pad.side_0`, …) are predicted from the sketch frame
and updated by `kenforma.geometry._propagation`. STEP stamps them
as the CAF attribute `kenforma/face_name`.

Code: `kenforma/part/__init__.py`,
`kenforma/geometry/_propagation.py`.

---

## 4. Boolean solids

Decision 9 (warn-and-write) is **superseded**. Union, Difference,
and Intersection already ship (#1373 / #1375):

| API | OCC | Kind |
| --- | --- | --- |
| `part.union(A, B, …)` | `BRepAlgoAPI_Fuse` | `union` |
| `part.difference(base, tool)` | `BRepAlgoAPI_Cut` | `difference` |
| `part.intersection(a, b)` | `BRepAlgoAPI_Common` | `intersection` |

The result replaces the part's current body. `BOOLEAN_BUILD_KINDS`
is that three-kind set — the evaluator and the GLSL compiler both
read it. `BOOLEAN_STEP_WARN_KINDS` is empty.

Refuses rather than inventing a solid: fewer than two union
bodies, `merge=False` (multi-body is not this slice), a missing
seed, a cut whose result has no volume, a disjoint
intersection, `smooth_union`.

Union, Difference, and Intersection of an imported (S1) body
are real Fuse / Cut / Common. A multi-solid import whose
solids overlap is fused to true material before that boolean;
a failed self-fuse is `BooleanBuildError` (`invalid_result`).
A free face, shell, edge, wire or vertex in the same import
is the same named refuse — one solid plus a free child and
two solids plus a free child both raise, rather than
silently dropping the child.
An imported boolean that fails (BOPAlgo error, `BRepCheck`-invalid,
or no solid) raises
`BooleanBuildError` (`from kenforma import BooleanBuildError`,
also `kenforma.export`; not `kenforma.part`): `op`, `operands`,
and `reason` are stable. `tangent` / `coplanar` are a bounded-
contact heuristic applied only when the Build is `empty_result`.
An operand that fails `BRepCheck` stays `invalid_result`.
Export writes no STEP. One retry uses `SetFuzzyValue(1e-6)` mm
(rarely enough to rescue a real mismatch); a valid solid from
that retry is kept and the export warns. Imported booleans go
through `_boolean_op` (empty constructor + optional fuzzy), not
`_fuse` / `_cut` / `_common`. Native booleans still use those
three.

The first-hour file ships `part.union`. On that geometry the
boss sits on `Pad.top` and shares no volume with the pad, so
`difference(Pad, Boss)` removes no material and
`intersection(Pad, Boss)` is refused. Swapping the union does
not show those two ops. `examples/drilled_block.kenforma` is
the overlapping cut: a Ø8 mm cylinder through a block, subtracted
with `part.difference`.

---

## 5. Export / STEP

Two representations, one feature tree:

| Path | Module | Needs OCC? |
| --- | --- | --- |
| Viewport / F5 | SDF in `kenforma.gpu` | No |
| STEP / drawings HLR | `FeatureEvaluator` → `StepExporter` | Yes (`pythonocc-core`) |

`FeatureEvaluator` (`kenforma/export/_step/evaluator.py`) walks the active
feature list, maps each sketch into world coordinates from its
plane, and mutates one accumulator solid. Sketches are looked up
by name; they are not solids of their own.

`StepExporter.export` / `export_step` write ISO 10303-21.
Default scheme is AP214; `pmi=True` writes AP242DIS. Per-face
labels reuse the named-face CAF attribute. Classification rides
the `.kenforma` `# Classification:` header, never the STEP file.

The identity those files must keep is pinned by
[format-spec v0.1](format-spec-v0.1.md)
(`kenforma.geometry.format_spec`). This stub does not restamp it.

---

## Parked

**DualBrep** and **CADFS** stay parked indefinitely (Andrew via
Lead, 2026-09-15). Comments may name them. A class, import, or
call is out of scope. Do not propose or launch either.

---

## What this leftover refuses

- **A redo of #1456 AtFront.** AIDL AtFront consume already
  shipped. This file only names the AIDL interchange.
- **A first-hour rewrite.** Install → sketch → boolean → drawing
  is [docs/first-hour.md](first-hour.md).
- **A format-spec rewrite.** STEP / `.kenforma` identity is
  [docs/format-spec-v0.1.md](format-spec-v0.1.md).
- **Re-stubbing Decision 9.** U/D/I are real solids.
- **DualBrep / CADFS.** Parked.
- **`smooth_union`.** Still unbuilt.
- **A STATUS.md edit.** Planner owns that fold.

---

## Checks

`tests/test_how_the_kernel_works.py` is the machine surface:

- this file exists under `docs/`
- it names the shipped path (sketch / part / boolean)
- it names solve / AIDL and the STEP touchpoint
- DualBrep / CADFS stay parked; Decision 9 stays superseded
- it is not #1456 and does not rewrite STATUS.md
