---
name: kenforma-debug
description: Diagnose and fix problems in Kenforma .kenforma files, B-Rep booleans, TNP face bindings, dirty STEP imports, and over-constrained sketches when something is wrong — the file fails to build, throws a runtime error, or builds but renders incorrectly (closed cavity, missing handle, slab in the wrong place, geometry visible from one angle but not another). Use this whenever a user reports an existing kenforma file is broken, a B-Rep boolean/STEP import fails, a sketch is over-constrained, or a screenshot doesn't match design intent. Examples that trigger this skill — "this kenforma file won't build", "I get a DimensionalityError from kenforma", "my mug came out as a solid cylinder", "BRepAlgoAPI_Cut failed", "overconstrained sketch", "kenforma traceback says X". Do not use this for authoring new parts from scratch (use kenforma-author for that), or for general Python debugging unrelated to kenforma.
---

# Debugging Kenforma Files

When a kenforma file is broken, the question is almost never "what does the API look like" — it's "which of the half-dozen documented failure modes is this one." This skill is a triage flowchart and a fix catalog.

## The three failure categories

Every kenforma bug falls into one of three buckets:

1. **Hard failure** — `runner.run(path)` returns `success=False` with a Python traceback. The file didn't execute. The error message tells you what's wrong.
2. **Silent SDF failure** — file builds, classification is right, features show up in the tree, but the rendered geometry is wrong. Common with cuts that don't overshoot, polylines with explicit close, or revolves on the wrong plane.
3. **Camera or units confusion** — file is fine, geometry is fine, but the user is looking at it from a bad angle or in the wrong unit system and thinks it's wrong.

Always ask yourself which category before fixing. Cat 1 is fast (read the error). Cat 2 needs you to walk the feature tree mentally and predict what the SDF should look like. Cat 3 means the file is *fine* and the answer is "rotate the view" or "check your UnitSystem call."

## Triage flowchart

Get the user to run this and share the output:

```python
from kenforma.runner import KenformaRunner
result = KenformaRunner(verbose=True).run('path/to/file.kenforma')
print('success:       ', result.success)
print('classification:', result.classification.value)
print('errors:        ', result.errors)
print('exception:     ', result.exception[-1500:] if result.exception else None)
print('features:      ', [(f.name, f.kind) for f in result.part._features] if result.part else None)
```

Branch on what comes back:

| Output | Category | Look at |
|--------|----------|---------|
| `success=False` with `errors=[...]` | Hard failure | the error message itself; map to the catalog below |
| `success=True`, expected feature names in `features`, but render is wrong | Silent SDF failure | the SDF catalog below |
| `success=True`, screenshot looks "off" but feature tree is right and dimensions match the source | Camera / units | "Camera and unit confusion" section |

If you don't have a screenshot or the runner output, ask for one of them before guessing.

## Hard-failure catalog

These are real error messages produced by the kenforma runner. Match the message to the cause.

### `Cannot convert from 'inch' to 'dimensionless'`

The full traceback usually ends in `pint/facets/plain/quantity.py", line 599, in __float__`.

**Cause:** A `pint.Quantity` was passed somewhere a plain float was expected. Most often this was historic behavior of `sk.polyline()` — it used to crash on bare-float tuples like `[(0.0, 0.0), ...]` because a runner-side AST transformer wrapped them first. That transformer was removed in Tier 1.5 Phase E, so on any current kenforma this specific case cannot happen; if you're seeing it from `polyline`, the user is running an older kenforma. Tell them to `git pull`.

The modern failure for a bare-float polyline is the opposite message — `Sketch.polyline expects each point to contain length Quantities … Got bare int` — and it means exactly what it says: give the coordinates units.

The same error can fire from sketch entity methods if someone passes an already-wrapped Quantity in (e.g., extracted from another sketch and re-passed). The fix is to unwrap: `value.to('meter').magnitude` and re-pass as a plain float.

### `Circle 'c' already exists in sketch` (or `Line`, `Polyline`, `Point`)

**Cause:** Two entities in the same sketch were given the same `name=`. Sketch entities live in per-kind dictionaries keyed by name — duplicates collide.

**Fix:** rename one. If the user is iterating over a list, use unique names like `f'hole_{i}'`.

### `name 'X' is not defined`

**Cause:** Plain Python NameError. A typo in a parameter name, or a parameter referenced before it was defined.

**Fix:** spelling. Common subtle ones: `WALL` vs `WALLS`, `R_TOP_IN` vs `R_TOP_INNER`, `ZERO` (forgot to define it).

### `Sketch 'X' not found` (during STEP export)

**Cause:** A feature references a sketch by name string, but no sketch with that name was registered. Happens when `@part.sketch` decorator was forgotten and the function was just defined.

**Fix:** confirm the sketch function has `@part.sketch(part.XX_plane)` above it.

### `BRepAlgoAPI_Fuse failed` / `BRepAlgoAPI_Cut failed` (STEP export only)

**Cause:** OpenCascade's boolean engine couldn't merge two solids. Usually because faces are tangent or coincident at a near-zero tolerance.

**Fix:** add a small overlap (0.001" or 0.01mm) where the bodies meet. The kenforma SDF renderer is more forgiving than OCCT.

### `pythonocc-core is required for STEP export`

**Cause:** Trying to export STEP without the OCC kernel installed. This is a packaging issue, not a file bug.

**Fix:** `conda install -c conda-forge pythonocc-core=8.0.1.2`. Not on PyPI.

## Silent-SDF-failure catalog

These build cleanly but produce wrong geometry. The user usually reports them by screenshot.

### "My cup is a solid cylinder, not hollow"

**Cause:** `cut_revolve` ends at the same axial coordinate as the body it's cutting. Subtraction of two coincident surfaces produces a closed shell with no opening.

**Fix:** make the cut sketch overshoot the body by 0.05" – 0.5":

```python
HEIGHT    = 4.00 * inch
OVERSHOOT = 0.50 * inch
BORE_TOP  = HEIGHT + OVERSHOOT   # cut ends ABOVE the rim
```

Apply this to any cut: `cut_extrude` depth must exceed the material thickness; `cut_revolve` profile must extend past the outer surface.

### "The handle is inside the cup, not outside"

**Cause:** Cut features were applied **before** the handle was added. The cut hollows out a cavity; then the handle is unioned in, and the part of the handle inside the cavity volume sits in empty space (visible).

**Fix:** order each cut *after* the additive features that build the material it's meant to remove. For the mug, the cavity cut needs the body to exist first, and the finger-hole cut needs the handle to exist first:

1. `extrude` handle (additive)
2. `revolve` body (additive — fuses with handle)
3. `cut_revolve` cavity (subtractive — also thins the handle's inner portion)
4. `cut_extrude` finger hole (subtractive)

The constraint is per-cut, not global. A cut earlier in the file, then more additive material later that doesn't intersect the cut, is perfectly fine. Just make sure each cut sees the material it's supposed to remove.

### "The handle is in the wrong place / floating off to the side"

**Cause:** The sketch plane and extrude direction don't match the user's mental model. Common pattern: someone sketched the handle on `XZ_plane` thinking it would extrude "to the right" but XZ extrudes in +Y.

**Reference table:**

| Sketch plane | Extrude direction | Sketch axes (1st, 2nd) |
|--------------|-------------------|-----------------------|
| `XY_plane`   | +Z                | (X, Y) |
| `XZ_plane`   | +Y                | (X, Z) |
| `YZ_plane`   | +X                | (Y, Z) |
| `offset_plane(YZ_plane, x)` | +X starting at `x` | (Y, Z) |

For a handle sticking out the +X side of a Z-axis-revolved body, sketch on `offset_plane(part.YZ_plane, offset=R_outer)` with the rectangle in (Y, Z) coords centered on Y=0. Extrude in +X.

### "The pipe reducer looks like a cylinder"

**Cause:** The taper is genuinely subtle (a few degrees half-angle on industrial reducers) and the camera defaults can land near-parallel to the pipe's long axis, compressing the taper to invisibility.

**Fix:** rotate the view. The camera framing was improved in mid-2026 to pick a side-view orbit when the part's longest axis is +Z; if the user's kenforma is older they can `git pull`. Alternatively, drag-orbit the viewport until you're looking broadside at the pipe.

### "Through-cuts render as shallow dimples — but the SDF dump shows correct dimensions"

**Symptom:** A `cut_extrude` with depth equal to (or close to) the body's thickness, sketched on a plane that lands exactly on the body's surface, renders as a shallow dimple in the viewport. Inspecting the SDF (via the diagnostic recipe) shows the cut cylinder has the correct height and is positioned correctly to fully pierce the body. So the geometry math is right but the rendering is wrong.

**Cause:** Boundary-coincidence in single-precision floating point. When the cut's start or end face lands exactly on the body's surface (e.g. sketching on `offset_plane(XY_plane, body_top)` and cutting with `depth=body_thickness`), the cut SDF and body SDF both evaluate to ~0 at that boundary cell. Round-off lets the body surface "win" at the boundary, leaving a faint shell where the cut should fully open.

**Fix in kenforma:** the SDF emitter inflates every cut cylinder by 0.5mm on each end (1mm total) without shifting the center. This was added in commit `06ccb8f`. If you're on a kenforma version older than that, pull and rebuild.

**User-side workaround if you can't update kenforma:** sketch on `offset_plane(XY_plane, body_top + small_epsilon)` instead of exactly on the surface, OR pass `depth = body_thickness + small_epsilon` so the cut overshoots the far face by a hair. Either gives the cut clear surface separation.

**Diagnostic check** — if cuts look like dimples, run the SDF inspection. If the SDF cylinders show the correct height (matching your `depth=` parameter in SI metres) but the viewport disagrees, you're hitting boundary-coincidence. If the heights are wrong, you're hitting a different bug.

### "I added a cut_extrude on an offset plane and nothing happened"

**Cause:** The cut's `direction=` doesn't reach the body it was supposed to cut. `cut_extrude` defaults to `direction='-Z'`, meaning the cut extends from the sketch plane in the **negative** plane-normal direction. If the body sits on the **positive** side of the sketch plane, the cut goes the other way and subtracts from empty space — no visible change, no error.

**Fix:** identify which side of the sketch plane your body lies on, and pick the matching direction.

```python
# Body extruded from XY_plane upward (lives at z=0..THICK).
# Sketch on offset_plane(XY, offset=THICK) is at the top face of the body.
# Default '-Z' (cut downward) is correct — it goes from z=THICK down into the body.

# Sketch on offset_plane(XY, offset=THICK + 5) is ABOVE the body.
# Default '-Z' starts at offset and cuts down toward the body — works if depth >= 5.

# Sketch on offset_plane(XY, offset=BELOW) is BELOW the body, want to cut up:
part.cut_extrude(sk, depth=D, direction='+Z')   # cut upward into the body

# To "punch a hole through this slab" with the sketch on the slab's midplane:
part.cut_extrude(sk, depth=SLAB_THICKNESS + slop, symmetric=True)
```

**Diagnostic:** look at the SDF emission. The cut-cylinder's Z coordinate should be inside the body's Z range. If it's outside, your direction is wrong:

```python
from kenforma.runner import KenformaRunner
from kenforma.ui.gl_viewport import GlslSdfCompiler
r = KenformaRunner().run('your_file.kenforma')
print(GlslSdfCompiler().compile(r.part))
```

Search for `sdf_cylinder_z` lines — the third number in the `vec3(...)` is the cut center's Z. Compare to where your body lives.

### "I called thread_hole(blind=True) but the viewport shows a through-hole"

**Cause:** This is a v1 limitation, not a bug. The `cut_extrude` SDF emitter auto-pierces the body, so `thread_hole` bores always render as through-cuts in the viewport regardless of `blind=True/False`.

**What's actually correct:** the `thread_blind=True` tag and the functional `thread_depth_si` are both recorded in the feature metadata. STEP export reads these and emits a proper blind tapped hole. The viewport just doesn't show the bottom of the bore.

If you need the viewport to show the bottom of the hole *now* (before STEP export support lands), build it manually as a `cut_extrude` with explicit `depth=` matching your tap-drill depth, and tag it with the spec in a comment for later.

### "thread_bolt hex head doesn't look hexagonal"

**Cause:** Also a v1 limitation. The hex head is rendered as a cylinder at the across-corners radius (~D), not as a real 6-sided prism. The SDF emitter doesn't have a hex-prism primitive yet.

**Workaround:** none in v1 — wait for V2, or override by sketching the hex profile manually and revolving/extruding it yourself. The `thread_bolt` metadata still tags the head style correctly for STEP export.

### "I added a feature but it doesn't show up"

**Cause:** Either (a) the feature is hidden inside another feature (e.g., a small extrude entirely inside a larger one before the cut runs), or (b) the SDF builds but the feature is suppressed.

**Diagnostic:** check `part.active_features` vs `part.features`. If the feature shows in `features` but not `active_features`, it's been suppressed.

### "First-inserted part disappears when a 3rd part is added to the assembly"

**Symptom:** A 2-part assembly renders fine. Add a 3rd `insert()` call and the FIRST inserted part vanishes from the viewport. Each part renders correctly when loaded standalone. The diagnostic snippet below shows all parts have full feature lists in memory.

**Cause:** The flat-union loop in `compile_assembly` chained `sdf_union(_fd{j-1}, _fd{j})` instead of `sdf_union(running_accumulator, _fd{j})`, dropping every instance except the last two from the final scene SDF. Fixed in commit that added `test_three_part_assembly_all_parts_render`. Pull and rebuild if you're on a kenforma version older than that.

**Diagnostic snippet** (paste into a terminal pointing at your assembly):

```python
from kenforma.runner import KenformaRunner
from kenforma.ui.gl_viewport import GlslSdfCompiler
import re

r = KenformaRunner().run('your_assembly.kenforma')
glsl = GlslSdfCompiler().compile_assembly(r.assembly)
m = re.search(r'float sdf_scene\(vec3 p\) \{(.*?)\}', glsl, re.DOTALL)
print(m.group(1) if m else 'sdf_scene not found')
```

The emitted `sdf_scene` should chain `_fd0`, `_fd1`, `_fd2`, ..., into a single union via a running accumulator. If you see `sdf_union(_fd0, _fd1)` followed by `sdf_union(_fd1, _fd2)` (rather than `sdf_union(_fu1, _fd2)`), you're on the buggy code.

### "Duplicate sketch name '...'"  /  "Loop made N features but only the last one's geometry shows up"

**Cause:** A `@part.sketch` decorator inside a loop or helper function registered multiple sketches under the same Python function name. Each call silently overwrote the previous registration. Downstream `cut_extrude` / `extrude` / `revolve` operations referenced the sketch by name and all resolved to the LAST registration, so the geometry of every iteration except the last was effectively a duplicate of iteration N. The features all show in the tree with their distinct `name='Hole0'`, `name='Hole1'`, etc., and run without error — only an SDF render reveals the wrong geometry.

As of [a recent fix], kenforma now raises `ValueError: Duplicate sketch name '<name>'` at the second registration. If you're seeing this error, you have a real bug — fix one of two ways:

1. **For uniform repetition** (e.g. 16 bolts on a circle): use `part.pattern_circular(seed_feature, axis, count, angle)` or `part.pattern_linear`. This is the documented and supported path.
2. **For non-uniform features** (e.g. 12 standard holes + 4 oversized at different positions on the same PCD): give each sketch a unique name. Either rename the inner Python function per-call, or pass `name=f'bolt_template_{idx}'` to the decorator:

```python
def make_hole(idx, cx, cy):
    @part.sketch(top_plane, name=f'hole_template_{idx}')   # ← unique name
    def hole_template(sk, cx=cx, cy=cy):
        c = sk.point(cx, cy)                # cx, cy are Quantities
        sk.circle(c, 0.1 * inch)
        return sk
    return part.cut_extrude(hole_template, depth=1.5 * inch, direction='-Z',
                            name=f'Hole{idx}')
```

The closure-binding trick (`def f(sk, cx=cx, cy=cy)`) is necessary for closure capture but not sufficient — the decorator key is `func.__name__`, which is the same for every closure created from the same `def`.

### "Nothing renders in the 3D viewport, but the UI shows no errors"

**Cause:** The fragment shader probably failed to compile. The geometry build succeeded (so the UI's error panel is empty) but the GPU rejected the generated GLSL, leaving the viewport blank. **Shader errors only appear in the terminal where you launched the app**, not in the UI panel.

**Diagnostic:** check the terminal output. Look for lines like `Fragment shader error:` followed by `error C1013: function "X" is already defined`, `error C7011: implicit cast`, or similar GLSL compiler messages. These tell you the real failure.

**Common causes** for a blank viewport with no UI error:

- **Assembly with multiple revolved parts** (the canonical case — fixed in commit `6492698`): two parts each defined `_poly0` and the shader had duplicate function definitions. If you see this on an older kenforma, pull and rebuild.
- **Camera positioned outside the scene**: parts loaded but the camera target/distance puts them outside the view frustum. Try double-clicking the viewport (if there's a "fit" hotkey) or scrolling to zoom out aggressively. If parts are very small (e.g. millimetres in an inch-system project) or very far from origin, this is more likely.
- **A custom feature emitting malformed GLSL**: less common but possible if you're hacking on the SDF emitter.

**If you can run kenforma from a terminal**, do that — the OpenGL diagnostics are essential for figuring out shader-level problems. From the desktop launcher you'd never see them.



**Cause:** Either (a) the feature is hidden inside another feature (e.g., a small extrude entirely inside a larger one before the cut runs), or (b) the SDF builds but the feature is suppressed.

**Diagnostic:** check `part.active_features` vs `part.features`. If the feature shows in `features` but not `active_features`, it's been suppressed.

### "Polygon edges look weird, especially near corners"

**Cause:** Explicit closing point at the end of a polyline. The GLSL emitter auto-closes via `(i+1) % n`, so an explicit final vertex matching the first creates a degenerate zero-length edge.

**Fix:** drop the duplicated last point.

```python
# Wrong — the last (ZERO, ZERO) duplicates the first
sk.polyline([(ZERO, ZERO), (W, ZERO), (W, H), (ZERO, H), (ZERO, ZERO)])

# Right — let the emitter close it
sk.polyline([(ZERO, ZERO), (W, ZERO), (W, H), (ZERO, H)])
```

### "Self-intersecting polyline renders as something weird"

**Cause:** A polyline whose edges cross each other (figure-8, bowtie, etc.) doesn't have a well-defined inside/outside for the polygon SDF. The renderer makes a guess based on winding number, which can produce unexpected solids.

**Fix:** either redesign the profile to be simple (non-self-intersecting), or split it into multiple sketches and union them with separate features.

### "My revolve produced a sphere/disk instead of the shape I drew"

**Cause:** The sketch plane doesn't contain the revolution axis. If you sketch on `XY_plane` (with sketch axes X and Y) and revolve around `part.axis.Z`, the axis is *perpendicular* to the sketch plane. The math still produces something, but it's not what you want.

**Fix:** for a Z-axis revolve, sketch on `XZ_plane` (sketch axes are X and Z, axis Z lies in the plane). The standard idiom: sketch-X is radial distance from the axis, sketch-Y (which is world Z) is axial position along the axis.

| Revolve axis | Sketch on… |
|--------------|------------|
| `part.axis.Z` | `XZ_plane` or `YZ_plane` |
| `part.axis.Y` | `XY_plane` or `YZ_plane` |
| `part.axis.X` | `XY_plane` or `XZ_plane` |

## Camera and unit confusion

These aren't bugs — they look like bugs.

### "The part is too small / too big"

Read the unit on each parameter, not the `UnitSystem` line. Since Phase D every dimension carries its own unit (`WIDTH = 6.0 * inch`), and `UnitSystem('inch', 'degree')` only declares the *display* units for annotations and STEP headers — it converts nothing and interprets nothing. A part that comes out 25× too big was written with the wrong unit on its constants, not with the wrong `UnitSystem`.

So the fix is per-parameter: change `6.0 * inch` to `6.0 * mm` where that was the intent, or let pint do it (`(6.0 * inch).to('mm')`). Changing the `UnitSystem` line alone rescales nothing and will not move the geometry.

### "The mug is on its side / the pipe is horizontal"

The camera's up vector is +Y, but parts revolved around Z naturally point along +Z. So a Z-axis cylinder ends up "lying down" in the viewport. This is a deliberate convention — changing it would affect every example.

The camera framing on recent kenforma picks a side-view for Z-longest parts so the taper is visible. If the user's part still looks horizontal, they can drag-orbit to pitch it upright, or `git pull` if their kenforma predates the fix.

### "I rotate left and the part rotates right"

Camera convention: drag-right rotates scene right (camera azimuth decreases). Drag-down tips top of scene away. Pan: drag-the-scene-under-cursor. Scroll up: zoom in. This was tightened in mid-2026; if any axis still feels wrong, `git pull`.

## How to diagnose without a screenshot

If the user only describes the problem in words, ask for either:

1. The output of the triage runner snippet above, or
2. A screenshot of the viewport plus the file content.

Don't guess from a verbal description for silent-SDF cases — there are too many ways for "the cup is wrong" to mean different things. A 30-second screenshot saves an hour of back-and-forth.

If they can't share either, walk them through the feature tree mentally. Get the file content, list each feature in order (additive → subtractive matters), and predict what the SDF should look like at each step.

## When a `.kendraw` cannot find a face

`.kendraw` files anchor views and dimensions to named-face identifiers — `Boss1.top`, `Cut1.wall`, `Boss1.side_2`, `HolePattern.instance_3.Cut1.wall`. A drawing that suddenly cannot resolve one is usually a face that a later feature consumed, not a typo.

Don't send the user into `kenforma/geometry/_propagation.py` to work out what the ids should be. Open the editor's **Named faces** panel (**View → Named Faces**, `Ctrl+Shift+F`) after a successful run: it lists every named face of the part with the feature that created it and its status, and double-clicking a row copies the id. Faces that are gone stay in the list, dimmed, with the reason:

| Status | What happened | What to do |
|---|---|---|
| `split` | a later feature cut the face into pieces, which have their own ids | anchor to one of the pieces |
| `removed` | a cut took the face away entirely | anchor to a face that still exists |
| `interior` | a boolean welded the face inside the solid | same |
| `merged` | combined with another face; the id is machine-generated and ugly | give it an alias with `part.rename_face(...)` and use that |

Headless equivalents: `part.named_faces()` for the live ones, `part.all_named_faces()` for every face with its status.

An id that is right and still doesn't produce a dimension is a different problem — the face exists in the registry but did not *bind* to a real B-rep face during export. `docs/face-binding-status.md` has the measured per-part numbers and the known gaps; polyline `side_N` faces used to be in that bucket and are not any more.

## v0.2.0 B-Rep, TNP & Solver Diagnostic Recipes

Kenforma v0.2.0 ships programmatic diagnostic & healing modules for OCC B-Rep booleans, topological invariants, TNP face survival, missing-reference ghosting, over-constrained sketches, revision diffs, and dirty STEP imports. Every module below imports cleanly without OCC; OCC-only functions lazy-import OpenCASCADE when called.

### 1. Boolean healing (`boolean_healing`)

When `BRepAlgoAPI_Fuse` / `Cut` / `Common` fails on near-coplanar or tangent faces, use the progressive `SetFuzzyValue` retry ladder + `ShapeUpgrade_UnifySameDomain` healer:

```python
from kenforma.geometry.boolean_healing import (
    BooleanHealConfig,
    diagnose_shape,
    execute_healed_boolean,
)

cfg = BooleanHealConfig(fuzzy_ladder_mm=(0.0, 1e-4, 1e-3, 1e-2), unify_same_domain=True)
res = execute_healed_boolean("cut", base_shape, tool_shape, config=cfg)
print(res.is_valid, res.fuzzy_tol_used_mm, res.volume_mm3)
diag = diagnose_shape(res.shape)
```

### 2. B-Rep topological & Euler-Poincaré audit (`brep_invariants_v2`)

Verify watertightness, manifoldness, tolerance ceilings, and Euler-Poincaré genus (`V - E + F = 2(S - G)`):

```python
from kenforma.geometry.brep_invariants_v2 import (
    audit_brep_invariants_v2,
    compute_euler_characteristic,
    estimate_genus_from_euler,
)

audit = audit_brep_invariants_v2(shape, max_tol_mm=0.05, require_watertight=True)
chi = compute_euler_characteristic(audit.n_vertices, audit.n_edges, audit.n_faces)
genus = estimate_genus_from_euler(chi, n_shells=max(1, audit.n_shells))
```

### 3. TNP face-ID survival & parametric fuzzing (`tnp_unified_graph`, `tnp_fuzz_harness`)

Track face lineage across `BRepTools_History` steps so downstream fillets and drawing annotations rebind automatically, or fuzz parametric mutations to catch brittle references:

```python
from kenforma.geometry.tnp_unified_graph import FaceGeomSignature, UnifiedTNPGraph
from kenforma.geometry.tnp_fuzz_harness import TNPFuzzConfig, run_tnp_fuzz_harness

tnp = UnifiedTNPGraph()
node = tnp.register_face("BasePad", "top", signature=FaceGeomSignature(1600.0, (20.0, 20.0, 10.0), (0.0, 0.0, 1.0)))
tnp.bind_drawing_ref(node.stable_id, "SHEET-1", "DIM-1")
tnp.record_history_step("EdgeFillet", modified_map={node.stable_id: [("top_trimmed", node.signature)]})
resolved = tnp.resolve_drawing_bindings("SHEET-1")

# Run deterministic parametric TNP survival fuzzing (requires OCC):
fuzz_report = run_tnp_fuzz_harness(TNPFuzzConfig(seed=42, n_mutations=8))
```

### 4. Freeze-bar prefix & missing-reference ghosting (`freeze_ghosting`)

When an upstream edit deletes a face referenced by a downstream fillet or sketch, `FreezeGhostingManager` preserves ghost descriptors and ranks geometric re-attachment candidates:

```python
from kenforma.part.freeze_ghosting import FaceDescriptor, FreezeGhostingManager

mgr = FreezeGhostingManager()
# Register frozen prefix snapshot, record ghost references when faces vanish,
# and query ranked re-attachment candidates against live FaceDescriptors.
```

### 5. Over-constrained sketch diagnosis (`conflict_explainer`)

When `kenforma check -v` reports conflicting or redundant sketch constraints, use the SVD left-nullspace + minimal unsatisfiable subset (MUS) explainer to identify the exact redundant constraint to delete:

```python
import numpy as np
from kenforma.solver.conflict_explainer import diagnose_constraint_conflicts

report = diagnose_constraint_conflicts(
    jacobian=J,
    residuals=r,
    constraint_ids=["c_horiz", "c_len_1", "c_len_2"],
)
print(report.redundant_ids, report.conflicting_ids, report.suggested_removals)
```

### 6. Revision B-Rep semantic diff (`brep_semantic_diff`)

Compare Rev A vs Rev B solids to pinpoint added/removed/modified faces, volume/area deltas, and broken PMI/drawing bindings before releasing an ECO:

```python
from kenforma.geometry.brep_semantic_diff import diff_occ_shapes

diff = diff_occ_shapes(shape_rev_a, shape_rev_b, pmi_bound_face_ids=("Pad.top",))
print(diff.added_faces, diff.removed_faces, diff.impacted_pmi_faces)
```

### 7. Dirty STEP / IGES import healing (`step_import_healer`)

For external vendor STEP files with open shells, tiny sliver gaps, or inconsistent face orientations, sew and heal on import with automatic semantic face labeling:

```python
from kenforma.geometry.step_import_healer import StepHealConfig, import_and_heal_step

healed = import_and_heal_step(
    "vendor_housing.step",
    config=StepHealConfig(sewing_tol_mm=1e-2, fix_solid=True),
    face_prefix="Vendor",
)
print(healed.is_valid, healed.n_solids, len(healed.face_labels))
```

## When the bug is in kenforma itself, not the file

Kenforma is a young project. Some bugs that look like file errors are actually emitter or runner bugs. Tell-tale signs:

- The same exact code that worked yesterday now fails (and the user didn't change it). Check `git log` on the kenforma repo.
- The error message references a kenforma internal file (e.g., `kenforma/sketch/_sketch.py:234`) and the line in question doesn't relate to anything the user wrote.
- The geometry depends on a feature interaction (e.g., offset-plane sketches with circle cuts) that wasn't tested before this user tried it.

If you suspect a kenforma bug, suggest the user file an issue with: a minimal reproducer (smallest possible file that fails), the full traceback (not truncated), and the kenforma git commit hash (`git rev-parse HEAD` from the repo).

## Reference: a known-good minimal file

When in doubt, get the user to first run a minimal known-good file to confirm their kenforma install works. If this fails, the problem is environmental, not in their file:

```python
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, inch, degree
from kenforma.part  import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('inch', 'degree')
reg   = ColorRegistry()

W    = 2.0  * inch
H    = 2.0  * inch
T    = 0.25 * inch
ZERO = 0    * inch

part = Part(name='test_box', units=units, material=Material.aluminum(),
            registry=reg, color_hue=200.0)

@part.sketch(part.XY_plane)
def base(sk):
    sk.polyline([(ZERO, ZERO), (W, ZERO), (W, H), (ZERO, H)], name='outline')
    return sk

Box = part.extrude(base, depth=T, name='Box')
```

If this file fails to build, the problem is the kenforma install, not the user's file. (A version of this file written in the pre-Phase-D style — `W = math.fabs(2.0)`, `ZERO = 0` — now fails on purpose: the AST transformer that made bare floats work is gone. That failure is a stale *file*, not a broken install.)
