# U3 — Fillet and Chamfer (spec)

Phase 1 only. The Kernel seat approves this spec before product code.
Base: `52521a08cb968fd7ba30966bd5b909aadceb5b7d`.

**Staleness note (2026-10-01).** U3 still does not close the fillet
cells. `#2972` (merge `8774ed2a`) later shipped L60 / L91 under the
`or` reading: both Kenforma cells now start with
`shipped — two-radius variable (...)`. Setback stays the Later row.
This scorecard's "cells stay Partial" sentences below are the U3-phase
text; they are not the live matrix. Edit Feature showing every radius
(r0 and r1) is the #2989 follow-up, not U3.

Moves:

- **Fillet (edge / face)** — `docs/competitive-feature-matrix.md:60`. This unit does not close it. The cell stays `Partial — K1 whole-face and named-edge (`<face>.edge_N`); no variable/setback`.
- **Chamfer (feature table)** — `:62`, today `Partial — K1 whole-face and named-edge; 45° only`. This unit closes it once the new modes build, have tests, and are drawn in the viewport.
- **Fillet** — CADFS `:91`. This unit does not close it. The cell stays `Partial (whole-face + named-edge; no variable/setback)`.
- **Chamfer** — CADFS `:92`, today `Partial (whole-face + named-edge; 45°)`. This unit closes it on the same condition as `:62`.

The later row **Variable / face fillet setbacks** (`:61`, `missing`, priority `later`) is not in Moves. Lead confirmed this scope: U3 closes Chamfer only (`:62` and `:92`). The fillet cells (`:60` and `:91`) stay unedited. This PR does not edit the matrix.

## What already ships

| Surface | Where | Behaviour today |
|---|---|---|
| Part API | `kenforma/part/__init__.py` `Part.fillet` / `Part.chamfer` / `_round_edges_of_face` | One face, one `<face>.edge_N`, or a list. One `radius` or one `distance`. The chamfer docstring says the two-distance and distance-angle forms are deferred and that `distance=` alone means 45°. |
| B-rep | `kenforma/export/_step/evaluator.py` `_build_rounding` | `BRepFilletAPI_MakeFillet` / `BRepFilletAPI_MakeChamfer`, then `Add(size_mm, edge)` on every selected edge. That chamfer `Add` is the symmetric distance. |
| Viewport | `kenforma/ui/gl/shaders.py` `sdf_chamfer_intersect`; `kenforma/ui/gl/compiler.py` | One size per rounding. The chamfer field is the 45° plane. One rounding per extrude host. Top and bottom of a plain extrude only. |
| Place | `kenforma/ui/fillet_dialog.py`, `chamfer_dialog.py`, `rounding_emit.py`, `mainwindow.py` `_place_fillet_from_menu` / `_place_chamfer_from_menu` | The dialog shows the already chosen face or edge as a label and collects one magnitude. OK writes `part.fillet(...)` / `part.chamfer(...)` and runs. |
| Edit | `kenforma/ui/feature_edit.py` `FilletEdit` / `ChamferEdit`; `mainwindow.py` `_edit_feature` | Features ▸ Edit Feature and the tree reopen the same dialogs and rewrite radius or distance. The feature name stays. |
| Toolbar / palette | `kenforma/ui/primary_chrome.py` | Fillet is a toolbar item and a palette row (`_fillet_action`). Chamfer is a palette row and a Features menu item, and it is not on the toolbar. |
| Edge pick | viewport `pick_edge_at`, context menu “Fillet this edge…” / “Chamfer this edge…” | One click selects one edge. The dialog does not take further viewport picks. |
| Names | `kenforma/geometry/_propagation.py` `propagate_rounding` | New profile-side faces are `<face>.side_<i>.fillet` / `<face>.side_<i>.chamfer`. Neighbour names survive. |

No tangent-chain flag, no second chamfer distance, no chamfer angle, no flip, and no per-set radii.

## Row closes when

### Fillet cells stay open

Variable-radius fillets and setback fillets stay out of U3. Both must-have fillet cells name that gap, and U3 does not claim them:

- `:60` Fillet (edge / face) stays `Partial — K1 whole-face and named-edge (`<face>.edge_N`); no variable/setback`
- `:91` CADFS Fillet stays `Partial (whole-face + named-edge; no variable/setback)`

`:61` Variable / face fillet setbacks stays `missing` / `later`. That row is a radius that changes along one edge, and the corner setback. This unit does not implement either. This PR does not edit the matrix.

What U3 adds for fillet is place-and-edit of the constant-radius edge fillet K1 already builds: viewport picks, several constant radii on one feature, and the three `tangent_chain` cases below. A radius set is one constant radius on its own edges. Whole-face fillet stays the K1 form, every edge of one face. That work leaves `:60` and `:91` open.

### Chamfer modes

U3 closes `:62` and `:92` once distance-distance and distance-angle build, have tests, and are drawn in the viewport. `distance=` alone stays the 45° chamfer.

The reference face is the face named in `<face>.edge_N`. For a whole-face chamfer it is the selected face, for every edge of that face. `d1` is the setback on that named face. It is not hard-wired to the cap: an id such as `Box.side_0.edge_N` puts `d1` on `Box.side_0`.

1. **Distance-distance.** `distance` is the setback on the reference face. `distance2` is the setback on the other face at that edge.
2. **Distance-angle.** `distance` is the setback on the reference face. `angle` is the angle between the chamfer face and that reference face. The setback on the other face is exactly `distance·tan(angle)`.

`flip=False` keeps that reference. `flip=True` swaps which face is the reference, so the two setbacks swap, and for distance-angle both `distance` and the angle move to the other face. Equal-distance ignores `flip`. A named lateral face is the same swap as `flip`: each swaps once, and both together swap twice.

That is the one convention the viewport depth check, the OCC build, and the tests share. `Add(d1, d2, E, F)` and `AddDA(d1, angle, E, F)` put `d1` on `F`. `F` is the named face, or the other face when `flip` is true. The shader passes the same pair: `d1` on the named face, `d2` on the other, and `flip` swaps which face is `n`. The setback that runs down the extrude is the one on the vertical face. On a cap with `flip` false that is `distance2` or `distance·tan(angle)`. One swap puts `distance` on the vertical face. The viewport depth check compares that side setback with the extrude depth. The larger setback is only the reach check. A 40×40×3 mm plate, `distance=5*mm` and `distance2=1*mm` on `Plate.top.edge_1`, puts 5 mm on the top and 1 mm down the side. OCC builds 4700.0 mm³ (100 mm³ removed) on 7.9.0 and 8.0.1, and the viewport draws it. The flipped call puts 5 mm down the side, and both refuse.

Tests 2, 3, 5, 6, 7, and 20 keep those setbacks. They sample 1e-5 mm into the solid and ±1e-3 mm along the face. A probe that steps the long leg by the same 1e-3 mm it steps into the solid sits inside the material, because the plane there is `EPS·(long/short)` from the setback.

The face passed to OCC (`F` in `Add(d1, d2, E, F)` and `AddDA`) is the OCC face, inside the named face's group, that contains the edge. It is not chosen by OCC iteration order. `TopExp.MapShapesAndAncestors` checks that this face touches the edge. A face that does not is `FeatureBuildError` naming the feature and the edge. OCC would otherwise accept a non-adjacent face and put `distance` on the edge's other face.

`distance > 0` and `distance2 > 0`, otherwise `ValueError`. `angle` strictly inside `(0°, 90°)`, otherwise `ValueError`. `distance2` together with `angle` is a `TypeError`, as is `distance2` or `angle` without `distance`. A bare float angle is a `TypeError`.

`AddDA` takes radians. `angle_rad` is passed through unchanged. `IsDone()==False` raises `FeatureBuildError` naming the feature, the mode, the edge set, and the implied second setback `distance·tan(angle)`. `MakeChamfer` raises no exception for a bad angle. An in-range angle whose setback does not fit the neighbouring face fails the same way: 80° with distance 1 mm fails on a 5 mm face, and 0.5 mm on that face builds; 89° with distance 2 mm fails because `d·tan(angle)` overruns the face, and 1° builds with the other setback `d·tan(1°)`.

### Fillet edge picks and tangent chain

Fillet… opens a dialog that accepts viewport edge clicks. A click adds `<face>.edge_N` to the active radius set. A click on a seed already in that set removes it. The context-menu rows and a pre-selected edge still seed the dialog.

`MakeFillet.Add` and `MakeChamfer.Add` always complete the G1 chain from one seed. OCC's cutoff is 0.1 rad, which is 5.729578°. `SetParams` does not change it. A box probe, documented and not asserted, chains at 5.0°, 5.5°, 5.70°, and 5.729° (`NbEdges = 2`) and does not chain at 5.7296°, 5.73°, 5.75°, 5.8°, 6.0°, or 6.5° (`NbEdges = 1`). The switch sits between 5.729° and 5.7296°. 5.73° is 0.0004° above the cutoff, so the test asserts 5.0° and 6.5°. The behaviour is identical on OCCT 7.9 and 8.0.1. There is no version gate.

The fillet checkbox is checked when the dialog places a new fillet, and that placement writes `tangent_chain=True`. Edit Feature round-trips the stored value. Editing an old fillet does not insert the key unless the user changes the checkbox. Three cases:

1. **Key omitted.** Legacy behaviour: whatever OCC produces today, including its native chain, with no readback check. Existing files rebuild unchanged.
2. **Explicit `tangent_chain=False`.** The refusal comes from OCC's contour readback, not from the kernel prediction. After `Add` of the seeds, every edge `Edge(Contour(seed), i)` must be `IsSame` with an edge in the selection. An extra edge is `FeatureBuildError` naming the feature, the seed, and those extra edges. A kink the prediction misjudges must not let a larger OCC chain through under `False`. The flag is not stored as intent the solid ignores.
3. **`tangent_chain=True`.** The kernel predicts the 0.1 rad chain, and the builder checks that prediction against OCC's contours.

The prediction the builder checks lives in `rounding_select.py`. At a shared vertex the test is `|t1·t2| ≥ cos(0.1 rad)`. Each tangent is the curve derivative at that vertex's parameter, not a chord, so a curved edge uses the tangent at its end. The absolute value drops edge orientation. Seam edges of periodic faces are never traversed (`_drop_periodic_seam_edges` in `step.py`). Degenerate edges (`BRep_Tool.Degenerated`) are skipped. Branching includes every qualifying continuation, as a set that does not depend on walk order. A closed loop keeps a visited set; returning to the seed ends the walk and is a legal full chain. A 90° box corner fails the test.

`rounding_select.py` and the plain field tier run without OCC. On that tier an extrude-cap chain comes from the profile: the same tangent test on the profile edges at a shared vertex. The compiler uses that profile prediction for C6 and for drawing the chain. The builder still checks an explicit `True` against OCC's contour readback.

The builder does not walk the solid. For `True` it adds the seeds, then reads OCC's contours with `NbContours`, `NbEdges`, and `Edge`. A mismatch raises `FeatureBuildError` naming the feature and the first differing edge. The omitted key does not run that check.

Chamfer has no `tangent_chain` key. `MakeChamfer.Add` follows the omitted-key path: OCC's native chain, no readback. A chamfer of the slot arc alone is the three-edge result.

On the slot, `Add` of the arc, of the arc plus both tangent lines, and of one tangent line are one contour of three edges. The closing edge is a second contour. A rounded-rectangle top loop grows from one seed to all 8 edges.

Whole-face fillet is still every edge of that face, sharp corners included.

### Overlaps and mixed contours

Overlaps are detected through OCC contours, after chain expansion, before `Build()`. Before each set's `Add`, `Contour(edge) != 0` means another set already owns that edge. Edges are compared with `IsSame`, not with id strings and not with `id()` on the Python wrapper. The error names both sets and the stable edge ids.

The same edge added at r=2 mm and then at r=4 mm builds silently at r=4 mm today. That is a refusal. An arc at one radius and a tangent line at another is the same refusal. Adding an edge again inside one set stays allowed.

Two radii on one fillet contour are that same check (C6). The error names the edge ids and the conflicting values. OCC would otherwise build an order-dependent variable fillet (1167.49 mm³ versus 1179.64 mm³ on the slot). The compiler raises that same `FeatureBuildError` before it emits a field. It is not `record_viewport_omit`, and it is not a viewport-only raise.

One chamfer feature has one mode and no `sets=`, so two chamfer modes cannot arise inside one call. That half of the old C6 test is dropped. A second chamfer feature runs on the already-chamfered solid, not on the same builder. Different radii on sharp corners build. A sharp corner can take any one of the three chamfer modes. Those are separate contours.

The refusal covers every edge id in every list and every set of the feature. Any feature whose ids name more than one face is `FeatureBuildError` before `_auto_name`. Two sets that each name one face, on two different faces, are that refusal. On main, `step.py:2126-2130` takes `rounding_face_id` or the first selector, then resolves the whole `selectors` union in `_edges_for_named_selectors`. A probe of `['Box.top.edge_0', 'Box.side_1.edge_0']` builds 11974.248 mm³, the same solid as `Box.top.edge_0` alone, so `side_1` is silently dropped. The `Fillet` or `Chamfer` counter does not move. Viewport picks that add a set and then click an edge on the next face hit this refusal. U3 does not change `_edges_for_named_selectors`. Per-face resolution is a follow-up: each id resolved on its own face, deduped with `IsSame`, not `id()`. U3 lifts this refusal after that follow-up lands.

When `name=` is present, the message subject is that name. When `name=` is absent, the subject is exactly `Fillet at line N` or `Chamfer at line N`, with `N` the line of the call's first token (`ast.Call.lineno`), including when the call spans several lines. The message is exactly `{subject} names more than one face: {faces}.` Faces are comma-separated in the order the ids first name them. A bare fillet whose ids first name `Box.top` and then `Box.side_1`, on line 40, is exactly `Fillet at line 40 names more than one face: Box.top, Box.side_1.` Tests assert that string with `==`. The error also carries the faces as a field.

Once #2608 lands, the host is resolved through the registry's `created_by`, not `partition('.')` (`compiler.py:957`) or `rpartition('.')` (`_propagation.py:3720-3732`). A test is added when #2608 merges. #2608 is still open.

On fillet `IsDone()==False`, `FeatureBuildError` carries each `FaultyContour`'s edges (mapped back to `<face>.edge_N`), the radius set, and `StripeStatus`. A 6 mm radius on a 5 mm edge is status 3 (`ChFiDS_StartsolFailure`). Tests assert the class and those fields. `MakeChamfer` has no fault API, so a failed chamfer names the feature and the mode. The builder does not call `BadShape()`; pythonocc raises `KeyError`.

### Several radius sets

One fillet feature holds one or more sets. Each set is a positive radius and a non-empty edge list. One set emits the positional call and omits `sets=`. Two or more emit `sets=`. A whole-face selector and `sets=` in one call is a `TypeError`.

```python
part.fillet('Box.top.edge_0', radius=2 * mm, tangent_chain=True, name='Rim')

part.fillet(
    sets=[
        (2 * mm, ['Box.top.edge_0']),
        (4 * mm, ['Box.top.edge_2']),
    ],
    tangent_chain=True,
    name='Breaks',
)

part.chamfer('Box.top.edge_0', distance=1 * mm, name='Lead')
part.chamfer('Box.top.edge_0', distance=1 * mm, distance2=2 * mm, name='Lead')
part.chamfer(
    'Box.top.edge_0', distance=1 * mm, angle=30 * degree,
    flip=True, name='Lead',
)
```

`flip=True` is written only when it is on. Equal-distance omits `distance2`, `angle`, and `flip`. Lengths stay pint quantities in the file unit. Params on the feature node stay SI (`radius_si`, `distance_si`, `distance2_si`, `angle_rad`). `selector`, `selectors`, and `selector_kind` stay the union of every edge in the feature, so `rounding_edge_ids`, `selected_side_indices`, and `propagate_rounding` keep working. Per-set radii live in `sets`, in SI.

### Defaults and the geometry hash

`_feature_digest` hashes every params key. A new key on an old call, even a default, moves `part_geometry_hash` and stales `.kendraw` pins. U3 writes no new key whose value is the default:

- equal-distance omits `distance2`, `angle`, and `flip`
- one radius set stays the positional call and omits `sets=`
- an old fillet keeps an omitted `tangent_chain` unless the user changes the checkbox
- chamfer never writes `tangent_chain`

A new fillet writes `tangent_chain=True`. Omitted and `True` are different cases: the readback runs only for `True`.

Five examples stay on the old call and the old params. A kernel test asserts the same params dict and the same `part_geometry_hash` for each. An OCC test asserts the same volume (`rel=1e-7`) and the same face count for each. The hash is taken from the feature tree, not the B-rep, so the OCC check is the rebuild proof.

- `examples/filleted_block.kenforma` — whole-face fillet on `Block.top`
- `examples/chamfered_block.kenforma` — whole-face chamfer on `Pad.top`
- `examples/sae_manifold.kenforma` — whole-face fillet on `Block.bottom`
- `examples/castle_dice_tower.kenforma` — whole-face fillet on `Tray.bottom`, and whole-face chamfer on `Tower.top` with `later_features_ok=True`
- `examples/open_box.kenforma` — `['Box.bottom.edge_0', 'Box.bottom.edge_2']`

### One auto-name

`_auto_name` runs once per feature, after every refusal. A refused call (`distance2` with `angle`, angle out of range, a non-positive size, an empty set, whole-face mixed with `sets=`, a feature whose edge ids name more than one face) does not advance the `Fillet` or `Chamfer` counter. Several radius sets are one node, one `_register_feature`, and one `_auto_name('Fillet')`.

Placement writes no `name=`. A new feature takes the auto-name. Edit keeps an existing `name=` byte-for-byte and does not insert one on a bare call. Edit of a fillet rewrites the edges and the sets. It is not chrome that leaves the selector untouched.

### Dialogs, toolbar, palette, tree

Lead ruling: `PRIMARY_TOOLBAR` stays capped at 12 (`PRIMARY_TOOLBAR_LIMIT` in `kenforma/ui/primary_chrome.py`). Eleven slots are filled today. The 12th slot goes to Shell on U4 #2633, not to Chamfer. This PR does not add a toolbar item. Chamfer is reached from the palette and from Features ▸ Chamfer…. Palette `CommandSpec('chamfer')` gains `action_attr` so that row and the menu share one `QAction`. `_chamfer_action` is not a `ToolbarItem`. Fillet stays on the toolbar and in the palette. A Fillet/Chamfer toolbar flyout is a backlog item. This PR does not build it: no flyout, no menu under the Fillet button, and no second toolbar icon.

Toolbar **Fillet…**, palette **Fillet…**, palette **Chamfer…**, and Features ▸ Chamfer… always place a new feature. A fillet or chamfer selected in the tree does not turn those commands into edit. Editing is Features ▸ **Edit Feature…** and double-click / activate on the tree row. Those reopen the same dialog for that feature.

Edge picking waits until U1 #2629 merges. This PR does not define `kenforma/ui/pick_session.py` and does not stack on #2629's branch. After #2629 is on main, rebase onto main and call only U1's API (`start()` returns None, `offer_pick(hit)`, module `commit()` / `cancel()`). #2634 merges after #2629. Until then Place opens the dialog with `show()` and does not receive viewport clicks. Edit dialogs stay on `exec()`. Run does not call `close_for_run`. The document re-runs through `_run_now()` only when Auto is off (#2635). When Auto is on, the write does not call `_run_now`; the Auto timer runs once.

The fillet dialog lists radius sets (radius, edge list, add set, remove set) and the tangent-chain checkbox. The chamfer dialog adds a mode (equal distance, two distances, distance and angle), the second field for the asymmetric modes, and Flip side, enabled only for those modes.

Source writes go through U6 #2635 `KenformaEditor.replace_spans` in `kenforma/ui/editor.py`. Place and edit each call it once. They do not call `setText`. `setText` stays the loader. `KenformaEditor.replace_span` is the one-edit wrapper. U3 calls `KenformaEditor.replace_spans`.

```python
KenformaEditor.replace_spans(edits, *, label, source_undo=None)
```

Each edit is `(start, end, expected, text)`. `text[start:end]` must equal `expected`, or the method writes nothing and returns `The code at that span changed. Nothing was written.` One call is one undo step. Ctrl+Z restores the previous source in one step.

Edit keeps an existing `name=` byte-for-byte. A bare call, with no `name=`, stays bare: the rewrite does not insert one. An edit of an old fillet does not insert `tangent_chain` unless the user changes the checkbox.

### Naming and rebuild

`propagate_rounding` keeps the spelling `<face>.side_<i>.fillet` and `<face>.side_<i>.chamfer` for profile-side faces. Neighbour names stay. Mode, flip, chain, and which radius set owned the edge do not rename those faces. Evaluating the same source twice yields the same feature name, the same stored params, the same volume, and the same new face identifiers.

### Viewport

The viewport is a raymarcher. There is no OCC mesh fallback. The viewport never raises for a feature whose OCC solid builds. `FeatureBuildError` stays where the builder also refuses the solid: the side setback at least the extrude depth, a fillet radius at least a cylinder's radius, an explicit `tangent_chain=False` whose G1 chain is larger than the selection, a non-adjacent chamfer face, a setback `distance·tan(angle)` that does not fit, a C6 conflict (two fillet sets on one predicted contour, including equal radii), and an open chain of separate lines. An elliptical extrude, an annular extrude, a circle off XY, a mixed or unreadable host, and a public two-radius fillet (`radius=(r0, r1)`) are `_note_rounding_undrawn` / `_append_undrawn`, not a raise. Two-radius is a public authoring form, not a test-only hook. The compiler uses the profile's 0.1 rad prediction for that C6 check, before it emits a field, and raises that same `FeatureBuildError`. The `load_part` catch passes any compiler `FeatureBuildError` through. It is not drawn as a sharp stand-in. The backstop handles every other exception.

`kenforma/ui/gl/shaders.py` `sdf_chamfer_intersect` is today's 45° plane, `max(sdf_intersect_sharp(a, b), (a + b + d) * 0.70710678)`, with `a` and `b` the outward face distances.

(a) **All three chamfer modes are one plane through both setbacks, written in named-face and other-face terms.** `n` is the outward distance to the named face. `o` is the outward distance to the other face. `d1` is the setback on the named face. `d2` is the setback on the other face. `n` and `o` are outward distances, negative inside, so the plane is `n/d2 + o/d1 + 1 = 0`, normalized by `sqrt(1/d1² + 1/d2²)`:

`(n/d2 + o/d1 + 1) / sqrt(1/d1² + 1/d2²)`

At `n = 0` the zero is at `o = -d1`, an inset of `d1` along the named face. At `o = 0` the zero is at `n = -d2`, an inset of `d2` along the other face. The shader comment uses named and other, not cap and side, so an id that names `Box.side_0` needs no special case. When `d1 = d2 = d` this is `(n + o + d) / sqrt(2)`, today's field. Distance-angle uses `d2 = d1·tan(angle)`, the same other setback `AddDA` builds. The plane normal is proportional to `(1/d2, 1/d1)`, so the angle from the named-face normal has tangent `d2/d1`. `flip` swaps which face is `n`. The SDF uses the same 0.1 rad profile prediction as the plain tier. `True` and an omitted key draw that chain, because that is the solid. `False` draws only the selected edges, and only when the builder accepts them. Straight-edge exactness assumes the 90° dihedral of an extrude, which holds for every host this unit draws. On a circular edge the same local frame is the cone OCC's asymmetric chamfer makes. Same hosts as today's chamfer, one plane per edge, no new limits.

(b) **Several radius sets are drawn per edge.** One fillet feature is still one rounding on its host. Each edge emits `sdf_round_intersect` with that edge's radius, combined with `max` (the accumulator `_rounded_selected_sides` already uses). Where the differently sized edges do not share a vertex, that is exact. Where they meet at a vertex, it is exact except within `max(r)` of that vertex, because OCC builds a corner patch there. The shader comment states that limit. That approximation has no tree marker.

(c) **An edge the compiler cannot express renders sharp.** The part stays visible. The solid is exact. The compiler records the feature through `GlslSdfCompiler._note_rounding_undrawn` / `_append_undrawn` in `kenforma/ui/gl/compiler.py`. It appends `(name, kind, reason)` to `self.last_undrawn`, which `compile` clears at the start (the same reset U4 G2 names, beside `_last_shell_seed = None`). `kenforma.gpu.glsl_eval.compile_part_field` copies that list onto the returned field as `field.last_undrawn`. There is no `record_viewport_omit`. A public two-radius fillet uses this same channel with the §4 sentence as the reason. U4 #2633 G5 uses `_append_undrawn` when an opening it cannot express falls back to the closed hollow: the geometric fallback there is the closed onion, and here the edge stays sharp. Run does not report an error.

The feature-tree row gets a visible, non-blocking marker on its own channel, `FeatureTree.set_viewport_omit_marks` in `kenforma/ui/feature_tree.py`. That channel is not `set_edit_marks`, so a DeCAD first-divergence mark or a failed mark does not overwrite it and this marker does not overwrite those. The tooltip is exactly `Shown without the fillet or chamfer in the viewport. The solid is exact.` The same sentence appears in the viewport status line while that feature is selected or hovered, in the tree or in the viewport. Tree and status-line tests assert that literal with `==`. No dialog. No banner.

The expected path is per-feature `_note_rounding_undrawn` inside the compiler. `GlslSdfCompiler._roundings_by_host` records an unexpressible rounding on `last_undrawn` and leaves the host sharp; it raises `FeatureBuildError` only where the builder also refuses. `Viewport.load_part` calls `compile(part)` (`kenforma/ui/gl/viewport.py`). Any compiler `FeatureBuildError` passes through the backstop catch, not only C6. It is reported, and it is not drawn as an omission. The backstop handles every other exception. A test builds a lateral-face fillet and a lateral-face chamfer, which OCC builds, and asserts the tree row is present and the undrawn notice equals that sentence with `==` on select and on hover.

A lateral `Box.side_0`, a sketch the emitter cannot read, a feature that reaches the seam, and a host that comes after the rounding are this case when OCC still builds them. `tests/test_sdf_rounding_matches_brep.py` stops expecting `FeatureBuildError` for those and asserts the omission plus a sharp-edge sample. The depth and cylinder-radius raises stay, because OCC refuses those solids.

## Tests

OCC tests live in a new file `tests/test_u3_fillet_chamfer_occ.py` with module `pytestmark = pytest.mark.occ`. **25 tests. Base count for that file: 0 (file absent). Head count: 25.**

`tests/test_part_fillet_brep_occ.py` stays **22** occ tests and is not edited for this unit. Other existing fillet files stay at their base marks: `test_drawing_radial_on_fillet.py` 8, `test_example_sae_manifold_fillet.py` 5 marked of 10, `test_k1_fillet_ordering_conflict.py` 1, `test_bracket_is_not_filletable.py` 1. `test_part_fillet_chamfer.py` has 42 functions. Pytest collects 43 on base, because `test_a_non_positive_size_raises` is parametrized twice. `test_propagation_fillet.py` (11) is unmarked.

Setbacks in tests 2, 3, and 7 are within 1e-6 m, which is 1e-3 mm in the builder's units. Volume comparisons use `pytest.approx(rel=1e-7)`. The angle in test 5 is measured between plane normals. Tests assert `FeatureBuildError` and its fields (feature, seed, extra edges, both sets, edge ids, conflicting values, `StripeStatus`), not message prose, except the two-face message, which is asserted with `==`.

1. `distance=` alone on a box edge matches today's 45° chamfer (volume at `rel=1e-7`, and face count).
2. Distance-distance on a square box edge, `distance=2*mm`, `distance2=4*mm`: 2 mm on the named face, 4 mm on the other face (1e-6 m, 1e-3 mm in builder units). Same lengths as plain field test F1.
3. `flip=True` swaps those two setbacks, same tolerance.
4. Distance-angle at 45° on that square edge matches the equal-distance solid (`rel=1e-7`).
5. Distance-angle at 30°, `distance=2*mm`: the angle between the chamfer-face normal and the named-face normal is 30° (1e-6 rad), the named-face setback is 2 mm, and the other setback is `2·tan(30°)` mm. Same lengths as plain field test F2.
6. `flip=True` on distance-angle measures the angle from the other face.
7. Whole-face distance-distance on a box top, 2 mm and 4 mm: 2 mm on the top plane for every top edge, 4 mm on each lateral (1e-6 m, 1e-3 mm in builder units). Same lengths as plain field test F4.
8. Slot, `tangent_chain=True` on the arc: the contour matches OCC's native chain (three edges), the readback passes, and the volume matches adding the three edges (`rel=1e-7`). Adding the closing edge is a second contour and a different volume.
9. Slot, explicit `tangent_chain=False` on the arc: `FeatureBuildError` names the feature, the arc seed, and the two tangent lines. No solid.
10. Slot, key omitted: the legacy solid is the same three-edge chain and the same volume and face count as test 8. The builder does not raise a readback mismatch.
11. A sharp box edge, key omitted and explicit `False`: each fillets only that edge (`rel=1e-7`). A 90° corner is outside 0.1 rad, so the chain is not larger than the selection.
12. C2 threshold. A 5.0° kink chains (`NbEdges = 2`) and a 6.5° kink does not (`NbEdges = 1`). The 5.70° / 5.73° probe is documented above and is not an assertion.
13. Rounded-rectangle top loop, one seed. The omitted key gives OCC's native 8 edges. `True` gives those same 8 edges and the readback passes. Explicit `False` on that seed is refused.
14. Two radius sets, 2 mm and 4 mm, on opposite top edges (sharp corners, separate contours): one feature node, volume different from either radius on both edges (`rel=1e-7`). Same radii as plain field test F5.
15. C6 fillet: two radii on the slot contour raise `FeatureBuildError` before `Build()`, naming the edge ids and the conflicting values. No solid. Adding an edge again inside one set does not raise. The chamfer half is dropped as two modes on one call: one chamfer feature has one mode and no `sets=`. In its place, a chamfer edge list whose ids name two faces (`Box.top.edge_0` and `Box.front.edge_1`) raises `FeatureBuildError` before `_auto_name`. A bare call's message is exactly `Chamfer at line N names more than one face: Box.top, Box.front.` The `Chamfer` counter does not move.
16. The same edge in two sets, r=2 mm then r=4 mm: `FeatureBuildError` names both sets and the edge. OCC would have built that edge at r=4 mm.
17. An arc in one set and a tangent line in another: `FeatureBuildError` after chain expansion, naming both sets and the shared edges.
18. The feature's edge ids, across every list and every set, name more than one face. A fillet edge list `['Box.top.edge_0', 'Box.side_1.edge_0']`, one radius set that names two faces, and two single-face sets on two faces (`sets=[(2 * mm, ['Box.top.edge_0']), (4 * mm, ['Box.side_1.edge_0'])]`) each raise `FeatureBuildError` before `_auto_name`. A bare call's message is exactly `Fillet at line N names more than one face: Box.top, Box.side_1.` The `Fillet` counter does not move. A single-face control, `['Box.top.edge_0', 'Box.top.edge_2']`, builds and takes `Fillet1`.
19. Distance-angle at 1° builds, and the other setback is `d·tan(1°)`. At 89°, `FeatureBuildError` names the implied setback `d·tan(89°)`.
20. Whole-face distance-angle with `flip=True`: `distance` and the angle sit on the lateral faces.
21. A face that does not touch the edge is `FeatureBuildError` (C3). The public API derives the face from the edge id, so the test calls the builder's face helper directly with a crafted face, or a monkeypatched face group.
22. The five examples (`filleted_block`, `chamfered_block`, `sae_manifold`, `castle_dice_tower`, `open_box`) match their pre-U3 volume (`rel=1e-7`) and face count.
23. Two evaluations of a new fillet: same feature name, same params, same volume (`rel=1e-7`), same `<face>.side_<i>.fillet` identifiers.
24. Whole-face fillet and distance-only chamfer with no new keywords match the pre-U3 box solids (`rel=1e-7`).
25. A 40×40×3 mm plate, `Plate.top.edge_1`, `distance=5*mm`, `distance2=1*mm`: volume 4700.0 mm³, 100 mm³ removed. The same call is drawn by the viewport on the plain tier. `flip=True` puts 5 mm down the side and the viewport refuses it.

Slot fixture for 8, 9, 10, 15, and 17: extrude a profile that is a line, a semicircular arc tangent to that line, a second line tangent to the arc, and a closing line that meets both lines at a right angle. Height 5 mm in the OCC probe. Seed is the arc's top edge. The 0.1 rad prediction includes the two lines and stops at the closing edge.

Kernel tests added to `tests/test_part_fillet_chamfer.py` (unmarked, no OCC). **14 new functions, none parametrized.** Base is 42 functions and 43 collected items. Head is 56 functions and 57 collected items. Tests 9 and 12 below are one collected item each. They assert on the feature node, not on message text, except the two-face message, which is asserted with `==`.

1. `TypeError` for `distance2` together with `angle`.
2. `TypeError` for `distance2` without `distance`.
3. `TypeError` for `angle` without `distance`.
4. `TypeError` for a bare float angle.
5. `TypeError` for an empty set.
6. `TypeError` for whole-face mixed with `sets=`.
7. `ValueError` for a non-positive `distance`.
8. `ValueError` for a non-positive `distance2`.
9. `ValueError` for `angle` outside `(0°, 90°)`.
10. `30 * degree` is stored as `angle_rad == 0.5235987756` within 1e-10.
11. An omitted `tangent_chain` reads as absent. Explicit `True` and explicit `False` are stored.
12. Each of the five examples keeps its pre-U3 params dict and its pre-U3 `part_geometry_hash`. No new key appears.
13. A refused call does not advance `_auto_name`. That includes an edge list naming two faces, and two single-face sets on two faces. A bare call's message equals `Fillet at line N names more than one face: Box.top, Box.side_1.`
14. Two radius sets on one feature take one auto-name.

UI tests (unmarked): the emitted call text matches the samples above, including `tangent_chain=True` on a new fillet and no `tangent_chain` on a chamfer or on an edited old fillet whose checkbox the user did not change. Equal-distance omits `distance2`, `angle`, and `flip`. Fillet is on the toolbar and in `PALETTE_COMMANDS`. Chamfer is in `PALETTE_COMMANDS` and on the Features menu. The toolbar test asserts `'chamfer'` is not a toolbar key and `len(PRIMARY_TOOLBAR) <= PRIMARY_TOOLBAR_LIMIT`. It does not pin the toolbar keys as unchanged from base. This PR does not add a flyout. Edge picking is not in this PR; it waits for U1 #2629. Edit Feature on a fillet returns the sets read from the source call. One set takes the dialog radius, including a raw `(2.0 * mm, edges)` tuple with no `radius=` keyword. Two or more sets refuse a radius change. Edge rewrites wait for the post-#2629 rebase. Edit Feature on a chamfer returns the stored mode and flip. An edit of a call that already has `name='Rim'` keeps that `name=` byte-for-byte. An edit of a bare call does not add `name=`. Place and edit each call `KenformaEditor.replace_spans` once and do not call `setText`. Ctrl+Z restores the previous buffer in one step.

The viewport-omit UI test: a lateral-face fillet that OCC builds shows a tree row, the omit marker is on `set_viewport_omit_marks` and leaves a DeCAD mark on that row in place, the tooltip and the status line, on select and on hover, each compare equal with `==` to `Shown without the fillet or chamfer in the viewport. The solid is exact.`. No dialog opens and no banner is shown. The `load_part` catch is what lets `_update_feature_dag` run for that part.

Plain field tests in `tests/test_u3_fillet_chamfer_field.py` (unmarked, `compile_part_field`). **18 tests. Base 0, head 18** (F1–F7 plus the fold's depth, per-set radius, chamfer-chain, equal-overlap, and force-unrounded cases, plus elliptical, annular, off-XY, and mixed omissions, and a fillet at least the depth). The box is the 2 in × 2 in × 1 in extrude from `tests/test_sdf_rounding_matches_brep.py`. These are the GPU samples for (a)–(c):

- F1, (a). Distance-distance on one top edge, `distance=2*mm`, `distance2=4*mm`. The named face is the top. The zero is at 2 mm along the named face and at 4 mm along the other face, each within 1e-6 m.
- F2, (a). Distance-angle at 30°, `distance=2*mm`, named face the top. The field's plane normal makes 30° with that face (1e-6 rad). The other setback is `2·tan(30°)` mm. Straight-edge exactness assumes the 90° dihedral of an extrude.
- F3, (a). `flip=True` swaps the F1 insets and swaps which face F2's 30° is measured from.
- F4, (a). Whole-face distance-distance, 2 mm and 4 mm: `d1` on the selected top for every edge.
- F5, (b). Two radius sets, 2 mm and 4 mm, on opposite top edges (they share no vertex). Sample each fillet's arc midpoint: the zero is at that edge's own radius along the bisector, within 1e-6 m. A pair that shares a vertex is the documented approximation, and only within `max(r)` of that vertex; this sample stays outside that ball. No omit marker.
- F6, (c). Fillet of `Box.side_0`, which OCC builds and the compiler cannot express. `compile_part_field` returns a field, `field.viewport_omissions` names the feature, and a sample on that lateral edge matches the unrounded box.
- F7, (a). The same plane as F1, with no special case. The edge id names `Box.side_0`, so `n` is the outward distance to that face. The zero is at 2 mm along the named face and at 4 mm along the other face, each within 1e-6 m.

## Implementation plan

Owning seat: Kernel. The task includes the UI dialog. Cross-directory edits, named here for a second read before merge:

| Path | Seat | Change |
|---|---|---|
| `kenforma/part/__init__.py` | Kernel | `distance2`, `angle`, `flip`, `sets`, `tangent_chain`. Refusals run before `_auto_name`. One auto-name per feature. Old calls gain no default keys. |
| `kenforma/geometry/rounding_select.py` | Kernel | Profile-edge prediction at `cos(0.1 rad)`, no OCC on this tier. Three `tangent_chain` cases. Chamfer has no flag. |
| `kenforma/geometry/hashing.py` | Kernel | No new params key on a default. The five examples keep their hash. |
| `kenforma/geometry/_propagation.py` | Kernel | Same face spelling for the new modes. `selector` stays the union of the edges. |
| `kenforma/export/_step/evaluator.py` `_build_rounding` | OCC | `Add(d1, d2, E, F)` and `AddDA` (radians). Face adjacency is `MapShapesAndAncestors` in the builder's face helper. `True` reads contours back. Explicit `False` is that readback (`IsSame` against the selection), not the kernel prediction. Fillet C6 and same-face overlaps via `Contour(E)` and `IsSame` before `Build()`. Fillet faults list `FaultyContour` and `StripeStatus`. Chamfer faults name the feature and the mode. No `BadShape()`. No version gate (7.9 and 8.0.1). U3 does not change `_edges_for_named_selectors`. |
| `kenforma/ui/fillet_dialog.py`, `chamfer_dialog.py`, `feature_edit.py`, `rounding_emit.py`, `rounding_place.py`, `mainwindow.py` | UI | Place is modeless (`show()`). Edit uses `exec()`. This PR does not call `pick_session`. Place and edit call `KenformaEditor.replace_spans`. `_run_now()` only when Auto is off. Edit Feature reads sets from the source call. One set takes the dialog radius. Two or more sets refuse a radius change. Edge rewrites wait for the post-#2629 rebase. Toolbar and palette only place. |
| `kenforma/ui/feature_tree.py` | UI | `set_viewport_omit_marks`, its own channel. Tooltip literal asserted with `==`. |
| `kenforma/ui/primary_chrome.py`, Features menu | UI | Palette `CommandSpec('chamfer')` gains `action_attr`. `PRIMARY_TOOLBAR` is unchanged. The 12th slot is Shell's, on U4. No Fillet/Chamfer flyout. |
| `kenforma/ui/gl/compiler.py`, `kenforma/ui/gl/shaders.py`, `kenforma/ui/gl/viewport.py`, `kenforma/gpu/glsl_eval.py` | GPU | Chamfer plane `(n/d2 + o/d1 + 1) / sqrt(1/d1² + 1/d2²)`, named and other, 90° extrude dihedral. Per-edge radii (b). `_note_rounding_undrawn` / `_append_undrawn` for (c). `load_part` is a backstop: it logs the traceback, draws the host with no rounding, and passes any compiler `FeatureBuildError` through. The backstop handles every other exception. |

`docs/STATUS.md` and `ROADMAP.md` stay with the planner. The matrix stays for Lead's rescore. `:60` and `:91` stay unedited. U3 closes Chamfer only. Per-face resolution in `_edges_for_named_selectors` is a follow-up, and U3 does not change `step.py` for it. The multi-face refusal is lifted after that follow-up lands. The #2608 host lookup through `created_by` is tested when #2608 merges.

Shared registry, planned for phase 2: palette command spec `chamfer` gains `action_attr` in `primary_chrome.py`. `PRIMARY_TOOLBAR` is unchanged and stays at the 12-item cap; the 12th slot is Shell's on U4. `TARGETED_SUBSET` unchanged (new tests read `tests/` and `kenforma/`). Schema versions unchanged.

Phase 2 checks, after the seat approves: plain tier `pytest tests -n 4 -m "not occ and not gpu and not display and not latex"` head against base, head-only failure ids at zero; `tests/test_helper_call_arity.py`; `-m occ` counts on the touched occ file (24 vs 0) and on `test_part_fillet_brep_occ.py` (22 vs 22); `test_part_fillet_chamfer.py` collected 57 vs 43 (42 functions on base; `test_a_non_positive_size_raises` is parametrized twice; the 14 new tests are not parametrized); field file 7 vs 0; ruff 0.15.8 exit 0. Commits until the final push carry `[skip ci]`. The final push may omit `[skip ci]`. There are no hosted jobs; do not wait on runs. Report box proofs. Screenshots of the fillet dialog opened from the toolbar and the chamfer dialog opened from the palette. Merge only by Lead.
