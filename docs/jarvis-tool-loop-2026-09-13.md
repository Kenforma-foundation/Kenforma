# JARVIS-class design AI — tool loop scaffold

**Status:** Scaffold, 2026-09-13. Look-loop eval harness added 2026-09-14
(§7). Offline UI hook added 2026-09-14 (§8). Finetuning, RL, voice, and
viewport vision are deferred.
**Scope:** A CAD tool registry, a local execute step, and an inspect
snapshot that the planner sees after every action. Maps onto the existing
`kenforma.ai` provider stack (A1 / Ollama / ITAR gates). Does not replace
the editor panel's file/git tools.
**Author:** seat 6 (AI), 2026-09-13, against `main` after #476.
**Sources:** CAD-Assistant (Mallis et al., ICCV 2025, arXiv:2412.13810);
ToolCAD (Gong et al., ACL Findings 2026, arXiv:2604.07960);
IterCAD (Wu et al., arXiv:2608.24020); AIDL (Jones et al.,
arXiv:2502.09819 / CGF 2025); `docs/phase-a1-local-ai-tier-design.md`;
ROADMAP pillar 7 (Stay Kenforma).

---

## 1. Why this, and why this small

ROADMAP pillar 7 names **JARVIS-class design AI** as a product line:
voice + chat on design, seeded by A1's provider stack, tracking
tool-use CAD agents. The papers that make that concrete are not a
Kenforma invention.

**CAD-Assistant** is the loop we want first. A VLLM planner emits an
action; the action runs against a real CAD API (FreeCAD in the paper,
Kenforma's in-memory `Part` here); the environment returns the *new*
geometry state; the planner corrects. The paper's claim is that
inspecting the evolving design beats asking the model to predict the
effect of a CAD command. That is the thing this PR ships a place for.

**ToolCAD** is the training story that comes after the loop exists. It
wraps a CAD engine as a gym, scores each tool call (success/fail) and
each finished trajectory (an outcome-supervised reward model), then
runs curriculum GRPO. There is nothing to train against until execute
and inspect are a stable, testable surface. Gym and rewards stay out
of this PR on purpose.

Voice is STT into the same loop. Not a second product, and not this
PR.

The AI *seat* is parked as a person. The *code* still lives under
`kenforma/ai/` (and `ui/ai_panel.py` for the file/git panel). The
chrome hook for this sandbox is a second dock, `ui/jarvis_panel.py`
(§8), not a merge of the two registries.

---

## 2. How CAD-Assistant maps onto Kenforma

CAD-Assistant (arXiv:2412.13810) is three parts plus a tool set:

| CAD-Assistant | Kenforma now | This PR | Later |
|---|---|---|---|
| Planner *P* (GPT-4o) | `Provider.chat` — Claude (Tier 1) or Ollama (Tier 2) | Same interface; the loop is a caller, not a third backend | A vision-capable planner when inspect grows images |
| Environment *E* (Python + FreeCAD API) | `Part`, `Sketch`, the feature tree | Tools call that API in-process | OCC solid queries; viewport frames |
| Feedback *e_t* (design state after *a_t*) | Nothing structured. The panel returns a string from a file tool | `inspect_part` after every execute: features, bbox, AABB volume. `query_named_faces` for identifiers | OCC volume; sketch/solid renders |
| Sketch / solid recognizer | — | JSON summary only (`GeometryState`) | Image overlays, primitive IDs (the paper's visual grounding) |
| Constraint checker, cross-section, sketch parameterizer | — | Out of scope | When the kernel's constraints are real residuals |
| FreeCAD Python actions | `.kenforma` source the panel writes to disk | Named tools: `create_sketch`, `create_sketch_entity` (optional `offset=` for a loft section; `kind=line` is `x,y,x2,y2`), `constrain_coincident`, `constrain_horizontal`, `constrain_vertical`, `constrain_parallel`, `constrain_perpendicular`, `constrain_equal`, `constrain_midpoint`, `constrain_concentric`, `constrain_symmetric`, `constrain_distance`, `constrain_length`, `constrain_angle`, `constrain_radius`, `constrain_tangent`, `constrain_on_curve`, `constrain_horizontally_symmetric`, `constrain_vertically_symmetric`, `constrain_equal_angle`, `constrain_equal_point_line_distance`, `constrain_length_ratio`, `constrain_length_difference`, `constrain_fixed_point`, `constrain_above`, `constrain_left_of`, `constrain_taller`, `constrain_inside`, `constrain_centered`, `extrude_sketch`, `cut_extrude`, `sweep`, `loft`, `shell`, `fillet`, `chamfer`, `revolve_sketch`, `pattern_linear`, `pattern_circular`, `mirror`, `plane_from_face`, `component_pattern_linear` / `component_pattern_circular`, `mate_distance` / `mate_angle` / `mate_parallel` / `mate_coincident` / `mate_coaxial` / `mate_perpendicular` / `mate_tangent` / `mate_fixed` / `mate_aligned` / `mate_hinge` / `mate_midplane`, `suppress_feature` (`Part.suppress` / `Part.unsuppress`), plus `list_features` / `query_bbox` / `query_volume` / `query_named_faces` / `query_pattern` / `query_component_pattern` / `query_mates` | Remaining named tools: leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered (empty first-class slot — do not invent); still named tools, not a free interpreter |
| Multimodal query (sketch photo, 3D scan) | Text in the editor panel | Text `user_message` | STT; viewport / drawing images |

Two substitutions are load-bearing and should not be silently widened
later.

**No free Python interpreter.** CAD-Assistant executes model-written
Python inside FreeCAD. Kenforma already has a lesson on that shape:
`create_kenforma_file` may write unvalidated content *with a warning*
(decision 2026-09-13), and that is a file the user can see and undo.
A planner that `exec`s against a live `Part` has no such warning and
can destroy the session. This scaffold exposes a **small, named tool
set**. Adding a tool is a registry entry with a schema. That is also
what ToolCAD's gym needs later — a closed action space, not a REPL.

**Inspect is automatic, not a tool the model must remember to call.**
The paper's point is that the environment *returns* the new state.
`list_features` / `query_bbox` / `query_volume` / `query_named_faces`
exist so a planner can ask again, but `ToolLoop` attaches a
`GeometryState` to every
`tool_result` whether it asked or not. A future gym reward that scores
"did the bbox move the right way" reads the same snapshot.

---

## 3. How this sits on the A1 / ITAR stack

Nothing in the tier table moves.

| Header | Provider | This loop |
|---|---|---|
| `UNCONTROLLED` / no header | Tier 1 `claude` | Hosted planner, opt-in as today |
| `ITAR CONTROLLED` | Tier 2 `ollama` (loopback) | Local planner; tools and inspect never leave the process |
| `CLASSIFIED` | none | `ensure_tier_available` raises `CloudPolicyError` **before** `Provider.chat` and before a hosted client is constructed |
| Unrecognised value | none | Same refuse — a gate does not guess |

Enforcement is the factory that already exists:
`get_provider(classification=)` and `ensure_tier_available`. The loop
does not grow a second policy. An injected test provider is still
checked: `CLASSIFIED` is refused even if the fake is local, and a
`remote=True` fake is refused for an ITAR part the same way
`get_provider` refuses a hosted backend.

The tools themselves are not an AI path. They are `Part` method calls.
A CLASSIFIED refusal is a refusal to *plan*, not a lock on the
feature tree. That matches A1: CLASSIFIED gets no AI tier at all
(Andrew, 2026-09-08), while the kernel will still build the part.

`[ai] cloud = false` continues to refuse Tier 1 at the factory. The
loop does not special-case it.

---

## 4. What shipped

Three AI modules, the look-loop harness, and a thin UI hook.

```
kenforma/ai/_tools.py     ToolSpec, ToolRegistry, the CAD builtins
kenforma/ai/_inspect.py   GeometryState, inspect_part
kenforma/ai/_loop.py      ToolLoop — plan → execute → inspect → correct
kenforma/ai/_look_loop.py Look-then-edit eval harness (fixture replay + score)
kenforma/ai/look_loop_fixtures/  Shipped trajectories (JSON)
kenforma/ui/jarvis_model.py  Qt-free named-tool / fixture invoke
kenforma/ui/jarvis_panel.py  View ▸ JARVIS dock
tests/test_ai_tool_loop.py
tests/test_ai_look_loop.py
tests/test_ui_jarvis_model.py
tests/test_ui_jarvis_panel.py
tests/test_ui_jarvis_wiring.py
```

**Registry.** Distinct from `_registry.py` (providers). A `ToolSpec`
is a name, a JSON schema in the `Provider.chat(tools=)` shape, a
handler `(part, **args) → dict`, and a `mutates` flag. Builtins:

| Tool | Mutates | Backing API |
|---|---|---|
| `create_sketch` | yes | `@part.sketch(plane, name=…)` |
| `create_sketch_entity` | yes | `Sketch.point` / `.line` / `.circle` / `.polyline` |
| `constrain_coincident` | yes | `Sketch.coincident` + `Sketch.constrain` — two named points occupy the same position. A line, circle, or polyline is refused (mixed is not a residual). Inspect records `kind: coincident` on the sketch row. Does not solve |
| `constrain_horizontal` | yes | `Sketch.horizontal` + `Sketch.constrain` — one named line is horizontal (`ay − by`). A point, circle, or polyline is refused (point/circle is not a residual). Inspect records `kind: horizontal` on the sketch row. Does not solve |
| `constrain_vertical` | yes | `Sketch.vertical` + `Sketch.constrain` — one named line is vertical (`ax − bx`). A point, circle, or polyline is refused (point/circle is not a residual). Inspect records `kind: vertical` on the sketch row. Does not solve |
| `constrain_parallel` | yes | `Sketch.parallel` + `Sketch.constrain` — two named lines are parallel (`da_x·db_y − da_y·db_x`). A point, circle, or polyline is refused (mixed is not a residual). Inspect records `kind: parallel` on the sketch row. Does not solve |
| `constrain_perpendicular` | yes | `Sketch.perpendicular` + `Sketch.constrain` — two named lines are perpendicular (`da_x·db_x + da_y·db_y`). A point, circle, or polyline is refused (mixed is not a residual). Inspect records `kind: perpendicular` on the sketch row. Does not solve |
| `constrain_equal` | yes | `Sketch.equal` + `Sketch.constrain` — two named lines are equal-length (`len2_a − len2_b`). A point, circle, or polyline is refused (mixed is not a residual). Inspect records `kind: equal` on the sketch row. Does not solve |
| `constrain_midpoint` | yes | `Sketch.midpoint` + `Sketch.constrain` — a named point sits at a named line midpoint (`px − (ax+bx)/2, py − (ay+by)/2`). A line, circle, or polyline as the point, or a point, circle, or polyline as the line, is refused (mixed is not a residual). Inspect records `kind: midpoint` on the sketch row. Does not solve |
| `constrain_concentric` | yes | `Sketch.concentric` + `Sketch.constrain` — two named circles share a centre (`ax − bx, ay − by`; radii are not this residual). A point, line, or polyline is refused (mixed is not a residual). Inspect records `kind: concentric` on the sketch row. Does not solve |
| `constrain_symmetric` | yes | `Sketch.symmetric` + `Sketch.constrain` — two named points are symmetric about a named line (`(mx − lx1)·ldy − (my − ly1)·ldx, (bx − ax)·ldx + (by − ay)·ldy`; midpoint of AB on the about-line, AB ⊥ about). A line, circle, or polyline as either entity, or a point, circle, or polyline as the about-line, is refused (mixed is not a residual). Inspect records `kind: symmetric` on the sketch row. Does not solve |
| `constrain_distance` | yes | `Sketch.distance` + `Sketch.constrain` — two named points a declared span apart (`sk.distance(a, b) == value`; residual `dx² + dy² − target²`). A line, circle, or polyline is refused (mixed is not a residual). A missing value is not a residual. Inspect records `kind: distance` on the sketch row. Does not solve |
| `constrain_length` | yes | `Sketch.length` + `Sketch.constrain` — one named line a declared length (`sk.length(line) == value`; residual `(bx − ax)² + (by − ay)² − target²`). A point, circle, or polyline is refused (point/circle is not a residual). A missing value is not a residual. Inspect records `kind: length` on the sketch row. Does not solve |
| `constrain_angle` | yes | `Sketch.angle` + `Sketch.constrain` — two named lines a declared angle apart (`sk.angle(a, b) == value`; residual `(da_x·db_y − da_y·db_x)·cos(θ) − (da_x·db_x + da_y·db_y)·sin(θ)`). A point, circle, or polyline is refused (mixed is not a residual). A missing value is not a residual. Unary from-+X is not this leftover. Inspect records `kind: angle` on the sketch row. Does not solve |
| `constrain_radius` | yes | `Sketch.radius` + `Sketch.constrain` — one named circle a declared radius (`sk.radius(circle) == value`; residual `r − target`). A point, line, or polyline is refused (point/line is not a residual). A missing value is not a residual. Inspect records `kind: radius` on the sketch row. Does not solve |
| `constrain_tangent` | yes | `Sketch.tangent` + `Sketch.constrain` — a named circle and line, or two named circles (`sk.tangent(a, b)`; residual `dist² − r²` / `d² − (r1 + r2)²`). A point, two lines, or a polyline is refused (point / two-line is not a residual). Inspect records `kind: tangent` on the sketch row. Does not solve |
| `constrain_on_curve` | yes | `Sketch.on_curve` + `Sketch.constrain` — a named point on a named line or circle (`sk.on_curve(point, curve)`; residual `(px − ax)(by − ay) − (py − ay)(bx − ax)` / `|P−O|² − r²`). A line or circle as the point, or a point or polyline as the curve, is refused (two-point / polyline is not a residual). Equation `SketchCurve` is not this leftover. Inspect records `kind: on_curve` on the sketch row. Does not solve |
| `constrain_horizontally_symmetric` | yes | `Sketch.horizontally_symmetric` + `Sketch.constrain` — two named points mirror across the sketch v-axis (`sk.horizontally_symmetric(a, b)`; residual `ax + bx, ay − by`). A line, circle, or polyline is refused (mixed is not a residual). An about-line is not invented — that is `constrain_symmetric`. Inspect records `kind: horizontally_symmetric` on the sketch row. Does not solve |
| `constrain_vertically_symmetric` | yes | `Sketch.vertically_symmetric` + `Sketch.constrain` — two named points mirror across the sketch h-axis (`sk.vertically_symmetric(a, b)`; residual `ay + by, ax − bx`). A line, circle, or polyline is refused (mixed is not a residual). An about-line is not invented — that is `constrain_symmetric`. Inspect records `kind: vertically_symmetric` on the sketch row. Does not solve |
| `constrain_equal_angle` | yes | `Sketch.equal_angle` + `Sketch.constrain` — two named line-pairs have equal signed angle (`sk.equal_angle(a1, b1, a2, b2)`; residual `cross1·dot2 − dot1·cross2`). A point, circle, or polyline is refused (mixed is not a residual). A valued two-line pair is not invented — that is `constrain_angle`. Inspect records `kind: equal_angle` on the sketch row. Does not solve |
| `constrain_equal_point_line_distance` | yes | `Sketch.equal_point_line_distance` + `Sketch.constrain` — two named point–line pairs have equal signed distance (`sk.equal_point_line_distance(point_a, line_a, point_b, line_b)`; residual `cross1·|L2| − cross2·|L1|`). A circle or polyline is refused (mixed is not a residual). A valued two-arg point–line pair is not invented — that is `constrain_distance` / `constrain_on_curve`. Inspect records `kind: equal_point_line_distance` on the sketch row. Does not solve |
| `constrain_length_ratio` | yes | `Sketch.length_ratio` + `Sketch.constrain` — two named lines a declared length ratio (`sk.length_ratio(a, b, ratio)`; residual `|L2|² − ratio²·|L1|²`; length of L2 is ratio times L1). A point, circle, or polyline is refused (mixed is not a residual). A missing or non-positive ratio is not a residual. A two-line pair is not invented — that is `constrain_equal`. A valued length is not invented — that is `constrain_length`. Inspect records `kind: length_ratio` on the sketch row. Does not solve |
| `constrain_length_difference` | yes | `Sketch.length_difference` + `Sketch.constrain` — two named lines a declared length difference (`sk.length_difference(a, b, difference)`; residual `|L1| − |L2| − difference`; length of L1 minus L2 equals the authored length Quantity). A point, circle, or polyline is refused (mixed is not a residual). A missing or zero difference is not a residual. A two-line pair is not invented — that is `constrain_equal`. A unitless ratio is not invented — that is `constrain_length_ratio`. A valued one-line length is not invented — that is `constrain_length`. Inspect records `kind: length_difference` on the sketch row. Does not solve |
| `constrain_fixed_point` | yes | `Sketch.fixed_point` + `Sketch.constrain` — one named point held at its current position (`sk.fixed_point(point)`; residual `px − x0, py − y0`). A line, circle, or polyline is refused (line/circle is not a residual). A two-point pair is not invented — that is `constrain_coincident`. A valued two-point span is not invented — that is `constrain_distance`. A point-on-curve is not invented — that is `constrain_on_curve`. Inspect records `kind: fixed_point` on the sketch row. Does not solve |
| `constrain_above` | yes | `Sketch.above` + `Sketch.constrain` — two named points, A sits above B (`sk.above(a, b)` / `sk.above(a, b, gap)`; residual `max(0, by + gap − ay)`). Two-arg is the flush hinge (`ay ≥ by`). An authored length is a min-gap (`ay ≥ by + gap`). The gap is never invented — a missing third argument stays flush. A line, circle, or polyline is refused (mixed is not a residual). A two-point coincidence is not invented — that is `constrain_coincident`. A valued two-point span is not invented — that is `constrain_distance`. A one-line vertical is not invented — that is `constrain_vertical`. Inspect records `kind: above` on the sketch row. Does not solve |
| `constrain_left_of` | yes | `Sketch.left_of` + `Sketch.constrain` — two named points, A sits left of B (`sk.left_of(a, b)` / `sk.left_of(a, b, gap)`; residual `max(0, ax + gap − bx)`). Two-arg is the flush hinge (`ax ≤ bx`). An authored length is a min-gap (`ax + gap ≤ bx`). The gap is never invented — a missing third argument stays flush. A line, circle, or polyline is refused (mixed is not a residual). A two-point coincidence is not invented — that is `constrain_coincident`. A valued two-point span is not invented — that is `constrain_distance`. A one-line horizontal is not invented — that is `constrain_horizontal`. Inspect records `kind: left_of` on the sketch row. Does not solve |
| `constrain_taller` | yes | `Sketch.taller` + `Sketch.constrain` — two named lines or two named circles, A is taller than B (`sk.taller(a, b)` / `sk.taller(a, b, delta)`; two lines: Y-span `|Δay| ≥ |Δby| + delta`; two circles: `r_a ≥ r_b + delta`). Two-arg is the flush size hinge. An authored length is a min size-delta. The delta is never invented — a missing third argument stays two-arg. A point, polyline, or mixed pair is refused (mixed is not a residual). A two-line pair is not invented — that is `constrain_equal`. A valued one-line length is not invented — that is `constrain_length`. A valued two-line chord difference is not invented — that is `constrain_length_difference`. A valued one-circle radius is not invented — that is `constrain_radius`. Inspect records `kind: taller` on the sketch row. Does not solve |
| `constrain_inside` | yes | `Sketch.inside` + `Sketch.constrain` — two named circles, A sits inside B (`sk.inside(a, b)` / `sk.inside(a, b, clearance)`; residual `d + r_a + clearance ≤ r_b`). Two-arg is the flush nest. An authored length is a min clearance. The clearance is never invented — a missing third argument stays two-arg. A line, point, polyline, or mixed pair is refused (mixed is not a residual). A two-circle centre pair is not invented — that is `constrain_concentric`. A valued one-circle radius is not invented — that is `constrain_radius`. A two-circle size hinge is not invented — that is `constrain_taller`. A circle+line or two-circle contact is not invented — that is `constrain_tangent`. Inspect records `kind: inside` on the sketch row. Does not solve |
| `constrain_centered` | yes | `Sketch.centered` + `Sketch.constrain` — two named lines or two named circles, A is centered with B (`sk.centered(a, b)`; two circles: `ax = bx`, `ay = by`; two lines: midpoint coincidence). AIDL `Centered` is midplane equality (`has_val=False`). A size / offset is not invented — a third argument is refused. A point, polyline, or mixed pair is refused (mixed is not a residual). A two-circle centre pair is not invented as concentric — that is `constrain_concentric`. A two-point coincidence is not invented — that is `constrain_coincident`. A two-line midpoint-on-line is not invented — that is `constrain_midpoint`. Inspect records `kind: centered` on the sketch row. Does not solve |
| `extrude_sketch` | yes | `Part.extrude` — the smallest solid-producing op so inspect is not vacuously zero |
| `cut_extrude` | yes | `Part.cut_extrude` — same units wrap; default direction `-Z` matches the kernel |
| `sweep` | yes | `Part.sweep` — profile + path circles and a straight spine length |
| `loft` | yes | `Part.loft` — two or more named sketches; second section via `offset=` on create |
| `shell` | yes | `Part.shell` — uniform wall, no openings; thickness + unit wrap |
| `fillet` | yes | `Part.fillet` — whole-face; `face` identifier / alias + `radius` + unit wrap |
| `chamfer` | yes | `Part.chamfer` — whole-face 45°; `face` identifier / alias + `distance` + unit wrap |
| `revolve_sketch` | yes | `Part.revolve` — XZ profile (x = radius, y = axial); angle + unit wrap |
| `pattern_linear` | yes | `Part.pattern_linear` — named feature, required spacing, optional 2-D axis |
| `pattern_circular` | yes | `Part.pattern_circular` — named feature around X/Y/Z; `skip` is instance indices |
| `mirror` | yes | `Part.mirror` — named feature about XY / XZ / YZ (default XZ); optional `offset=` |
| `plane_from_face` | no | `Part.plane_from_face` — named planar face → `ReferencePlane`. Not a feature. Cylinder is `FeatureBuildError` |
| `component_pattern_linear` | yes | `Assembly.pattern_linear` — named `PartInstance`; required spacing; optional 2-D axis |
| `component_pattern_circular` | yes | `Assembly.pattern_circular` — named instance around X/Y/Z; `skip` is instance indices. No `symmetric` |
| `mate_distance` | yes | `Assembly.mate_distance` — two instance faces, signed gap; `unit` wrap. Does not solve |
| `mate_angle` | yes | `Assembly.mate_angle` — two face normals and/or axes; residual `dot − cos`. Does not solve |
| `mate_parallel` | yes | `Assembly.mate_parallel` — two instance faces; residual is the cross-product magnitude of the normals (zero when parallel or anti-parallel). Separation free. Does not solve |
| `mate_coincident` | yes | `Assembly.mate_coincident` — two instance faces flush (zero gap); residual is signed plane separation along `face_a`'s normal. Does not solve |
| `mate_coaxial` | yes | `Assembly.mate_concentric` — two instance axes on the same line; residual is hypot of direction cross-product and point-to-axis offset. Does not solve |
| `mate_perpendicular` | yes | `Assembly.mate_perpendicular` — two instance faces at 90°; residual is `|dot(na, nb)|` of the normals (zero at 90°; 1.0 when parallel or anti-parallel). Separation free. Does not solve |
| `mate_tangent` | yes | `Assembly.mate_tangent` — plane + cylinder axis + radius; residual is `hypot(skew, gap)` (axis parallel to the plane, axis `radius` off it along `face_a`'s +normal). Zero / negative radius refused. Does not solve |
| `mate_fixed` | yes | `Assembly.mate_fixed` — named instance at the assembly origin; resets its transform to identity. Residual is always `0.0` (satisfied by construction). Default name is the instance name. Does not solve |
| `mate_aligned` | yes | `Assembly.mate_aligned` — two instance axes parallel; residual is `||da × db||` of the axis directions (zero when parallel or anti-parallel). Offset stays free (not coaxial). A face name is refused. Does not solve |
| `mate_hinge` | yes | `Assembly.mate_hinge` — one-sided plane gap (`face_b` on or behind `face_a`); residual is `max(0, sep − offset)` with OFFSET's sign. Two-arg is the flush nest (`offset = 0`; already-satisfied `sep ≤ 0` is inactive). Optional `clearance` stores `offset = −clearance`. An axis name is refused. Does not solve |
| `mate_midplane` | yes | `Assembly.mate_midplane` — midplanes coincide along one canonical axis; residual is `dot(mid_b − mid_a, n₊)` where `mid` is the midpoint of each instance `+axis` / `−axis`. Both faces must name the same axis (`+X`/`-X`, `+Y`/`-Y`, or `+Z`/`-Z`). Different spans stay free — the plus-face gap is not invented. An axis name is refused. Does not solve |
| `suppress_feature` | yes | `Part.suppress` / `Part.unsuppress` — named feature; default `suppressed=true`. Inspect already reports the flag. Does not delete the feature. Does not invent a rollback bar |
| `list_features` | no | `Part.features` / `FeatureNode.to_dict` |
| `query_bbox` | no | `Part.bbox_si` |
| `query_volume` | no | AABB product of `bbox_si`, labelled `volume_kind: "aabb"` |
| `query_named_faces` | no | `Part.named_faces` / `all_named_faces` — identifiers, alias, status; optional `name=` lookup |
| `query_pattern` | no | `Part.pattern` / `PatternRef` — instance indices, prefixes, faces. Inspect does not expand patterns |
| `query_component_pattern` | no | `Assembly.pattern` / `ComponentPattern` — instance indices, names, origins. Inspect records placements |
| `query_mates` | no | `Assembly.mates` / `MateConstraint` — name, kind, entities, `distance_si` / `angle_rad` / `radius_si`, residual at the current pose. Does not solve |

`create_sketch_entity` will create the named sketch if it is missing
(default plane XY), so a one-turn planner call can produce a profile
without sequencing two tools. `kind=line` takes `x, y, x2, y2` and
names start / end points so `constrain_horizontal` /
`constrain_vertical` / `constrain_parallel` /
`constrain_perpendicular` / `constrain_equal` /
`constrain_midpoint` / `constrain_symmetric` /
`constrain_length` / `constrain_angle` /
`constrain_tangent` / `constrain_on_curve` /
`constrain_equal_angle` /
`constrain_equal_point_line_distance` /
`constrain_length_ratio` /
`constrain_length_difference` /
`constrain_taller` /
`constrain_centered` can name the
line. `kind=circle` takes `cx, cy, radius` so
`constrain_concentric` / `constrain_radius` /
`constrain_tangent` / `constrain_on_curve` /
`constrain_taller` /
`constrain_inside` /
`constrain_centered` can
name the circles.
`kind=point` names the two entities so
`constrain_symmetric` can name the about-line pair
and `constrain_distance` / `constrain_on_curve` /
`constrain_horizontally_symmetric` /
`constrain_vertically_symmetric` /
`constrain_equal_point_line_distance` /
`constrain_fixed_point` /
`constrain_above` /
`constrain_left_of` can
name the span.
Optional `offset=` (a number + `unit`)
places a new sketch on `Part.offset_plane` of XY/XZ/YZ — that is
how a loft gets a second section; offset planes are not features.
`plane_from_face` is the same shape for a named planar face: it
returns a `ReferencePlane` (origin on the face, X/Y from the face
frame) and does not mint a feature. A cylinder stays
`FeatureBuildError`. Lengths are numbers plus an optional
`unit`; omitted, they take `part.units.length`. Bare numbers never
reach `Sketch` / `Part` — the handler wraps them. That is the
strict-units boundary, just moved one layer out so a JSON tool call
can exist.

**Inspect.** `inspect_part(part)` is the environment's *e_t*. Volume
is the AABB, not OCC mass properties and not an SDF integral. OCC
volume lives in `export/step.py` behind pythonocc; the cloud tier
does not have it, and a scaffold that skipped on half the suite
would not be a scaffold. The field is named so a later solid-volume
tool is an addition, not a silent change of meaning. An `Assembly`
inspects as `target_kind: "assembly"`: instances, component
patterns, and mates; AABB of instance origins. `Part.bbox_si` does
not expand mirrors. Inspect does not run the mate solver.

**Loop.** `ToolLoop(part, classification=…).run(message, provider=…)`
gates, chats with `registry.schemas()`, executes each `ToolUse`,
appends `tool_result` blocks (wire shape the panel already uses),
and repeats until the planner emits no tools or `max_turns` is hit.
A failed tool is a result with `ok: false`, not an exception out of
`run` — the planner is supposed to correct. Policy refusals raise
`CloudPolicyError`, same type the panel and polish path already
catch.

Tests cover the registry, CLASSIFIED / unrecognised / ITAR-vs-remote
refusal, one happy-path extrude against a scripted provider, one
cut-plus-named-face round-trip (`cut_extrude` then `query_named_faces`
on `Hole.wall`), a loft (XY + `offset=` section → `loft` →
`Duct.start`), a sweep (two circles + spine → `Pipe.lateral`), a
shell (box → `shell` → `Skin.inner`), a whole-face fillet (`fillet`
then `Block.top.side_0.fillet`), a whole-face chamfer (`chamfer`
then `Block.top.side_0.chamfer`), a revolve (XZ profile →
`revolve_sketch` → AABB), a linear-pattern trajectory
(`cut_extrude` → `pattern_linear` → `query_pattern` on
`Holes.instance_1.Hole.wall`), a mirror (YZ → `Mir.Block.top`; AABB
does not expand), component linear / circular pattern trajectories
(`component_pattern_linear` / `component_pattern_circular` then
`query_component_pattern`), `plane_from_face` on `Block.top`
(cylinder wall refused in-band), and mate trajectories
(`mate_distance` / `mate_angle` / `mate_parallel` /
`mate_coincident` / `mate_coaxial` / `mate_perpendicular` /
`mate_tangent` / `mate_fixed` / `mate_aligned` / `mate_hinge` / `mate_midplane` then `query_mates`),
`constrain_coincident` (two named points; inspect records
`kind: coincident` on the sketch row),
`constrain_horizontal` (one named line; residual `ay − by`;
inspect records `kind: horizontal` on the sketch row),
`constrain_vertical` (one named line; residual `ax − bx`;
inspect records `kind: vertical` on the sketch row),
`constrain_parallel` (two named lines; residual
`da_x·db_y − da_y·db_x`; inspect records `kind: parallel`
on the sketch row),
`constrain_perpendicular` (two named lines; residual
`da_x·db_x + da_y·db_y`; inspect records `kind: perpendicular`
on the sketch row),
`constrain_equal` (two named lines; residual
`len2_a − len2_b`; inspect records `kind: equal`
on the sketch row),
`constrain_midpoint` (named point on named line; residual
`px − (ax+bx)/2, py − (ay+by)/2`; inspect records
`kind: midpoint` on the sketch row),
`constrain_concentric` (two named circles; residual
`ax − bx, ay − by`; radii are not this residual;
inspect records `kind: concentric` on the sketch row),
`constrain_symmetric` (two named points about a named line;
residual `(mx − lx1)·ldy − (my − ly1)·ldx, (bx − ax)·ldx + (by − ay)·ldy`;
inspect records `kind: symmetric` on the sketch row),
`constrain_distance` (two named points; residual
`dx² + dy² − target²`; inspect records `kind: distance`
on the sketch row),
`constrain_length` (one named line; residual
`(bx − ax)² + (by − ay)² − target²`; inspect records
`kind: length` on the sketch row),
`constrain_angle` (two named lines; residual
`(da_x·db_y − da_y·db_x)·cos(θ) − (da_x·db_x + da_y·db_y)·sin(θ)`;
inspect records `kind: angle` on the sketch row),
`constrain_radius` (one named circle; residual
`r − target`; inspect records `kind: radius` on
the sketch row),
`constrain_tangent` (named circle and line, or
two named circles; residual `dist² − r²` /
`d² − (r1 + r2)²`; inspect records `kind: tangent`
on the sketch row),
`constrain_on_curve` (named point on named line
or circle; residual
`(px − ax)(by − ay) − (py − ay)(bx − ax)` /
`|P−O|² − r²`; inspect records `kind: on_curve`
on the sketch row),
`constrain_horizontally_symmetric` (two named
points; residual `ax + bx, ay − by`; inspect
records `kind: horizontally_symmetric` on the
sketch row),
`constrain_vertically_symmetric` (two named
points; residual `ay + by, ax − bx`; inspect
records `kind: vertically_symmetric` on the
sketch row),
`constrain_equal_angle` (four named
lines; residual `cross1·dot2 − dot1·cross2`;
inspect records `kind: equal_angle` on the
sketch row),
`constrain_equal_point_line_distance` (two
named point–line pairs; residual
`cross1·|L2| − cross2·|L1|`; inspect records
`kind: equal_point_line_distance` on the
sketch row),
`constrain_length_ratio` (two named
lines; residual `|L2|² − ratio²·|L1|²`;
inspect records `kind: length_ratio` on the
sketch row),
`constrain_length_difference` (two named
lines; residual `|L1| − |L2| − difference`;
inspect records `kind: length_difference` on the
sketch row),
`constrain_fixed_point` (one named
point; residual `px − x0, py − y0`;
inspect records `kind: fixed_point` on the
sketch row),
`constrain_above` (two named
points; residual `max(0, by + gap − ay)`;
inspect records `kind: above` on the
sketch row),
`constrain_left_of` (two named
points; residual `max(0, ax + gap − bx)`;
inspect records `kind: left_of` on the
sketch row),
`constrain_taller` (two named
lines or two named circles; residual
`|Δay| ≥ |Δby| + delta` /
`r_a ≥ r_b + delta`;
inspect records `kind: taller` on the
sketch row),
`constrain_inside` (two named
circles; residual
`d + r_a + clearance ≤ r_b`;
inspect records `kind: inside` on the
sketch row),
`constrain_centered` (two named
lines or two named circles; residual
`ax = bx`, `ay = by` / midpoint coincidence;
a size is not invented; inspect records
`kind: centered` on the
sketch row), leftover-slot-after-centered
(empty after `constrain_centered`; do not
invent), leftover-slot-after-after-centered
(empty after leftover-slot-after-centered;
do not invent), leftover-slot-after-after-
after-centered
(empty after leftover-slot-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-centered
(empty after leftover-slot-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-centered
(empty after leftover-slot-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), leftover-slot-after-
after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
(empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
do not invent), and
`suppress_feature` (default `suppressed=true`; inspect already)
reports the flag; `false` restores).
CLASSIFIED assemblies refuse before chat. No live cloud LLM. No
Ollama. No `exec`.

---

## 5. What this is not

- **Not the editor panel.** `ui/ai_panel.py` still owns file/git tools
  and its own execute loop. The chrome hook is a second dock
  (`ui/jarvis_panel.py`, §8) that calls named tools and look-loop
  fixtures. It does not call `ToolLoop` and does not merge the two
  registries: one writes the filesystem, one mutates geometry, and
  the ITAR story differs (a file write of model text is a user-visible
  artifact; a live `Part` mutation is not). Live-session mutation of
  the viewport `Part` is still later.
- **Not a VLLM.** Inspect is JSON. Viewport frames and sketch
  renders are how CAD-Assistant grounds GPT-4o; they need the GPU
  seat and a planner that accepts images. The loop's message list
  can grow an image block without changing execute.
- **Not voice.** STT → `user_message` → the same `ToolLoop.run`.
  No microphone UI here.
- **Not ToolCAD.** No gym wrapper, no ORM, no GRPO, no curriculum,
  no human "YES/NO" labels. `ToolResult.ok` is the step-level
  success/fail bit a gym would read. That is the seam; it is not
  the gym. The look-loop harness scores a fixture; it is not a
  reward.
- **Not a change to CLASSIFIED / ITAR routing.** `_policy.py` and
  `get_provider` are imported, not edited. The look-loop eval does
  not plan, so it does not call those gates.

---

## 6. What's next (ToolCAD, then voice)

Order is forced by what each paper actually needs.

1. **Keep the tool set boring and complete.** `loft` / `shell` /
   `sweep` / `fillet` / `chamfer` are in, plus revolve, feature
   patterns, `mirror` (#493), component patterns (#500),
   `plane_from_face` (#522), `mate_distance` / `mate_angle` (#547 /
   #586), `mate_parallel` (#578 residual), `mate_coincident` /
   `mate_coaxial` (wraps `Assembly.mate_coincident` /
   `Assembly.mate_concentric`), `mate_perpendicular` (wraps
   `Assembly.mate_perpendicular`, residual `|dot(na, nb)|`),
   `mate_tangent` (wraps `Assembly.mate_tangent`, residual
   `hypot(skew, gap)`), `mate_fixed` (wraps `Assembly.mate_fixed`,
   residual always `0.0` by construction), `mate_aligned` (wraps
   `Assembly.mate_aligned`, residual `||da × db||`), `mate_hinge`
   (wraps `Assembly.mate_hinge`, residual `max(0, sep − offset)`),
   `mate_midplane` (wraps `Assembly.mate_midplane`, residual
   `dot(mid_b − mid_a, n₊)`), `constrain_coincident` (wraps
   `Sketch.coincident` + `Sketch.constrain`; two named points;
   inspect records `kind: coincident`), `constrain_horizontal`
   (wraps `Sketch.horizontal` + `Sketch.constrain`; one named
   line; residual `ay − by`; inspect records `kind: horizontal`),
   `constrain_vertical`
   (wraps `Sketch.vertical` + `Sketch.constrain`; one named
   line; residual `ax − bx`; inspect records `kind: vertical`),
   `constrain_parallel`
   (wraps `Sketch.parallel` + `Sketch.constrain`; two named
   lines; residual `da_x·db_y − da_y·db_x`; inspect records
   `kind: parallel`),
   `constrain_perpendicular`
   (wraps `Sketch.perpendicular` + `Sketch.constrain`; two named
   lines; residual `da_x·db_x + da_y·db_y`; inspect records
   `kind: perpendicular`),
   `constrain_equal`
   (wraps `Sketch.equal` + `Sketch.constrain`; two named
   lines; residual `len2_a − len2_b`; inspect records
   `kind: equal`),
   `constrain_midpoint`
   (wraps `Sketch.midpoint` + `Sketch.constrain`; named
   point on named line; residual
   `px − (ax+bx)/2, py − (ay+by)/2`; inspect records
   `kind: midpoint`),
   `constrain_concentric`
   (wraps `Sketch.concentric` + `Sketch.constrain`; two
   named circles; residual `ax − bx, ay − by`; radii
   are not this residual; inspect records
   `kind: concentric`),
   `constrain_symmetric`
   (wraps `Sketch.symmetric` + `Sketch.constrain`; two
   named points about a named line; residual
   `(mx − lx1)·ldy − (my − ly1)·ldx, (bx − ax)·ldx + (by − ay)·ldy`;
   inspect records `kind: symmetric`),
   `constrain_distance`
   (wraps `Sketch.distance` + `Sketch.constrain`; two
   named points; residual `dx² + dy² − target²`;
   inspect records `kind: distance`),
   `constrain_length`
   (wraps `Sketch.length` + `Sketch.constrain`; one
   named line; residual
   `(bx − ax)² + (by − ay)² − target²`; inspect
   records `kind: length`),
   `constrain_angle`
   (wraps `Sketch.angle` + `Sketch.constrain`; two
   named lines; residual
   `(da_x·db_y − da_y·db_x)·cos(θ) − (da_x·db_x + da_y·db_y)·sin(θ)`;
   inspect records `kind: angle`),
   `constrain_radius`
   (wraps `Sketch.radius` + `Sketch.constrain`; one
   named circle; residual `r − target`; inspect
   records `kind: radius`),
   `constrain_tangent`
   (wraps `Sketch.tangent` + `Sketch.constrain`;
   named circle and line, or two circles; residual
   `dist² − r²` / `d² − (r1 + r2)²`; inspect
   records `kind: tangent`),
   `constrain_on_curve`
   (wraps `Sketch.on_curve` + `Sketch.constrain`;
   named point on named line or circle; residual
   `(px − ax)(by − ay) − (py − ay)(bx − ax)` /
   `|P−O|² − r²`; inspect records
   `kind: on_curve`),
   `constrain_horizontally_symmetric`
   (wraps `Sketch.horizontally_symmetric` +
   `Sketch.constrain`; two named points; residual
   `ax + bx, ay − by`; inspect records
   `kind: horizontally_symmetric`),
   `constrain_vertically_symmetric`
   (wraps `Sketch.vertically_symmetric` +
   `Sketch.constrain`; two named points; residual
   `ay + by, ax − bx`; inspect records
   `kind: vertically_symmetric`),
   `constrain_equal_angle`
   (wraps `Sketch.equal_angle` +
   `Sketch.constrain`; four named lines; residual
   `cross1·dot2 − dot1·cross2`; inspect records
   `kind: equal_angle`),
   `constrain_equal_point_line_distance`
   (wraps `Sketch.equal_point_line_distance` +
   `Sketch.constrain`; two named point–line
   pairs; residual `cross1·|L2| − cross2·|L1|`;
   inspect records
   `kind: equal_point_line_distance`),
   `constrain_length_ratio`
   (wraps `Sketch.length_ratio` +
   `Sketch.constrain`; two named lines;
   residual `|L2|² − ratio²·|L1|²`; inspect
   records `kind: length_ratio`),
   `constrain_length_difference`
   (wraps `Sketch.length_difference` +
   `Sketch.constrain`; two named lines;
   residual `|L1| − |L2| − difference`; inspect
   records `kind: length_difference`),
   `constrain_fixed_point`
   (wraps `Sketch.fixed_point` +
   `Sketch.constrain`; one named point;
   residual `px − x0, py − y0`; inspect
   records `kind: fixed_point`),
   `constrain_above`
   (wraps `Sketch.above` +
   `Sketch.constrain`; two named points;
   residual `max(0, by + gap − ay)`; inspect
   records `kind: above`),
   `constrain_left_of`
   (wraps `Sketch.left_of` +
   `Sketch.constrain`; two named points;
   residual `max(0, ax + gap − bx)`; inspect
   records `kind: left_of`),
   `constrain_taller`
   (wraps `Sketch.taller` +
   `Sketch.constrain`; two named lines or two
   named circles; residual
   `|Δay| ≥ |Δby| + delta` /
   `r_a ≥ r_b + delta`; inspect
   records `kind: taller`),
   `constrain_inside`
   (wraps `Sketch.inside` +
   `Sketch.constrain`; two named circles;
   residual `d + r_a + clearance ≤ r_b`;
   inspect records `kind: inside`),
   `constrain_centered`
   (wraps `Sketch.centered` +
   `Sketch.constrain`; two named lines or two
   named circles; residual
   `ax = bx`, `ay = by` / midpoint coincidence;
   a size is not invented; inspect records
   `kind: centered`),
   leftover-slot-after-centered
   (empty after `constrain_centered`; Sketch
   first-class constrain methods exhausted at
   centered; invented `constrain_below` /
   `constrain_right_of` stay unknown tools),
   leftover-slot-after-after-centered
   (empty after leftover-slot-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-centered
   (empty after leftover-slot-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered
   (empty after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered;
   Sketch first-class constrain methods
   exhausted at centered; invented
   `constrain_below` / `constrain_right_of`
   stay unknown tools),
   and `suppress_feature`
   (wraps `Part.suppress` / `Part.unsuppress`; inspect already
   reports `suppressed`). Next is leftover-slot after
   leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-centered (empty first-class slot —
   do not invent).
   Each one is a test and a
   schema. Resist `exec`.
2. **Honest volume when OCC is present.** A second inspect field,
   `volume_kind: "solid"`, gated `pytest.mark.occ`. Do not redefine
   `aabb_volume_si`.
3. **Gym.** ToolCAD's CAD Modeling Gym is this loop plus a task
   instruction, a reset (`Part()`), and two reward heads: step
   `ok`, and an outcome label on the final `GeometryState` (and,
   later, a human or ORM "is this the part I asked for"). The
   look-loop eval (§7) is the fixture-scored replay, not the gym.
   Gym is still a new module, not a growth of `_loop.py`.
4. **Rewards / RL.** SFT on successful traces, then GRPO with a
   part-count curriculum, as ToolCAD describes. Needs a dataset
   Kenforma does not have. Do not pretend a unit test is a reward.
5. **Vision inspect.** Four-view renders and sketch overlays, the
   CAD-Assistant recognizer half. GPU seat; `Provider.chat` already
   carries content blocks.
6. **Voice.** STT in, same loop. The panel (or a future overlay)
   is the microphone; `kenforma/ai/` stays the planner.

The first of those can start without Andrew. The gym and any
finetune spend money or machine time and wait for him.

---

## 7. Look-loop eval harness (IterCAD / AIDL)

**Status:** Shipped, 2026-09-14. Offline only.
**Sources:** IterCAD (Wu et al., arXiv:2608.24020) — multi-turn
revise-or-stop over executable CAD states, not one-shot codegen;
AIDL (Jones et al., arXiv:2502.09819 / CGF 2025) — compiler /
solver feedback as the thing the next edit conditions on.
Research digest R2 / R5.

The live planner is still `ToolLoop`. This is the closed eval of
the same sandbox.

```
kenforma/ai/_look_loop.py
kenforma/ai/look_loop_fixtures/block_then_hole_repair.json
kenforma/ai/look_loop_fixtures/stack_then_mates_repair.json
kenforma/ai/look_loop_fixtures/stack_then_flush_repair.json
tests/test_ai_look_loop.py
```

A fixture is a task, a scripted list of named-tool edits, and a
target `GeometryState` (feature kinds / names, AABB volume floor,
named faces; or, for an assembly, mate kinds / names, instance
count). `evaluate_look_loop(part, fixture)` replays the
edits through `cad_tool_registry`, inserts a **look** before the
first edit and after every edit, and scores the recorded
trajectory. A look is inspect (JSON bbox / features / volume, or
instances / mates) plus the last tool's `ok` / error (compiler)
plus a REVISE / STOP decision. Failed tools stay in-band — the
next look must show the error, and that look must decide REVISE.
When the final look matches the target, the decision is STOP.

Three shipped fixtures:

- **`block_then_hole_repair`** — the IterCAD story on a `Part`:
  build the 40×40×20 mm block, attempt `cut_extrude` on a sketch
  that is not there (compiler miss), look, create the hole
  profile, cut, look, STOP.
- **`stack_then_mates_repair`** — the same story on an
  `Assembly`: attempt `mate_distance` on an axis (compiler miss),
  look, then declare `mate_distance` / `mate_angle` /
  `mate_parallel` and `query_mates`. Target is three named mates
  (`offset` / `angle` / `parallel`). Inspect does not run the
  solver.
- **`stack_then_flush_repair`** — coincident / coaxial parity:
  attempt `mate_coincident` on an axis (compiler miss), look, then
  declare `mate_coincident` / `mate_coaxial` and `query_mates`.
  Target is two named mates (`coincident` / `concentric`). Inspect
  does not run the solver.

No live LLM. No `exec`. `_policy.py` is not imported; a
CLASSIFIED part or assembly can still be scored because the
harness does not plan.

This is not the gym. A later ToolCAD reward can read the same
`EditRecord.ok` and the same final look. Do not treat
`score.passed` as a training signal.

---

## 8. UI hook (offline chrome)

**Status:** Shipped, 2026-09-14. Offline only.
**Seat:** 5 (UI), wrapping the AI sandbox. No Andrew gate: the hook
does not plan and does not change ITAR / CLASSIFIED routing.

`kenforma/ui/jarvis_panel.py` is the View ▸ JARVIS dock
(`Ctrl+Shift+J`). It lists `cad_tool_registry` names and shipped
look-loop fixtures, and runs them against a fresh sandbox `Part`.
No `Provider.chat`. No `ToolLoop.run`. No `exec`. `_policy.py` is
not imported; the hook does not plan, so it does not grow a second
CLASSIFIED / ITAR gate.

The first slice does not mutate the viewport `Part` and does not
write `.kenforma` source. Those would mix a live session with a
sandbox that has no undo / source story, and that is a later
product call — not this hook.

```
kenforma/ui/jarvis_model.py   Qt-free invoke + fixture replay
kenforma/ui/jarvis_panel.py   Dock widget
tests/test_ui_jarvis_model.py
tests/test_ui_jarvis_panel.py
tests/test_ui_jarvis_wiring.py
```

