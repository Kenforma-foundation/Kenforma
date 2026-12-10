# Sketch selection on its plane (#2958)

Seat: UI. Launched-by: Planner (seat P) for Lead 2. Status: **design note
only**. No production code in this PR. Base: `origin/main`
`75f9e3d895a9e0d319f8c9ac1c55480260899263`. Citations below are
`file:line` on that tip.

Issue **#2958** (P1, release target). UX 5370654873 read it: its
acceptance matches §4 / §5. The Planner launch, #2953, and the live
defects on this main are the rest of the brief.

Sources:

- #2953 body and comments, including UX review
  [5370419949](https://github.com/Kenforma-foundation/kenforma/pull/2953#pullrequestreview-5370419949)
  (CHANGES REQUESTED) and QA comment
  [5917483104](https://github.com/Kenforma-foundation/kenforma/pull/2953#issuecomment-5917483104).
- Lead 2 ruling on #2663 (comment
  [5915961276](https://github.com/Kenforma-foundation/kenforma/pull/2663#issuecomment-5915961276),
  2026-09-30): main's overlay model wins; no hybrid. Keep main's
  `z_offset` path, pen cache, and hover / feedback dots. Do not restore
  #2663's overlay.
- UX review
  [5370654873](https://github.com/Kenforma-foundation/kenforma/pull/2959#pullrequestreview-5370654873)
  (APPROVED WITH CHANGES; single spec round). R1–R9 below are decisive.
- QA comment
  [5917859917](https://github.com/Kenforma-foundation/kenforma/pull/2959#issuecomment-5917859917)
  (NOT PASS at `640b31b6`): concrete §4 oracles; test 6 cannot
  pass as multi-select because the tree is `SingleSelection`.
- Lead 2 (note fold, not a new round): #2958 does **not** add
  `ExtendedSelection`. Test 6 is single-select; multi-select
  sketch highlighting is a later item.
- QA comment
  [5918211268](https://github.com/Kenforma-foundation/kenforma/pull/2959#issuecomment-5918211268)
  (NOT PASS at `2a17d930`): empty-space clear needs a tree
  change; §4 nits below.
- `examples/coffee_mug.kenforma` on this tip.

This note is the #2958 design. The code slice is a later PR. It must
follow this approach, not #2663's overlay.

Matrix row the later build moves (no points until that build):
**Sketch-on-plane overlay authoring**
([docs/competitive-feature-matrix.md](../competitive-feature-matrix.md)
L213).

---

## 1. What is wrong on this main

Three independent defects. QA 5917483104 reproduced all three on
#2953 @ `b36a515c` and on main. #2953 only moved selected / hover pens
onto a cache; it does not close #2663's user-visible path, and Lead
ruled that it must not do so by restoring #2663's overlay.

### 1.1 A tree-selected sketch is not drawn

`SketchOverlay._draw_sketches`
(`kenforma/ui/sketch_overlay.py:1077-1114`) walks `part.features` and
skips every sketch whose `f.visible` is false
(`sketch_overlay.py:1088-1089`). The eye column is the only writer of
that flag (`FeatureTreePanel._toggle_visibility` /
`_apply_visibility`, `kenforma/ui/feature_tree.py:1578-1613`).
`visibility_changed` only calls `overlay.update()`
(`kenforma/ui/viewport.py:3905-3909`). It never treats selection as a
reason to paint.

Tree selection is a different signal. `FeatureTreePanel._on_item_clicked`
emits `feature_selected` with the feature name
(`feature_tree.py:1661`). `select_feature` does the same
(`feature_tree.py:1024-1041`). `KenformaViewport._load_feature_tree`
forwards that signal and nothing else
(`viewport.py:3846`). The window uses it for the drag gizmo
(`KenformaMainWindow._on_feature_selected`,
`kenforma/ui/mainwindow.py:3935`). No caller tells the overlay
which *sketch features* are selected.

`SketchOverlay.set_selected_names` (`sketch_overlay.py:566-568`) is
entity-name peach, not a feature-tree set.
`KenformaViewport._sync_overlay_selection` (`viewport.py:2722-2735`)
pushes `selected_overlay_lines` (in-sketch picks) into that set. A
search of `kenforma/ui` on this tip finds no `_sync_selected_sketches`
and no `set_selected_sketches`.

QA: with the eye off, a tree-selected mug sketch and a shot with
nothing selected are pixel-identical. With the eye on, the sketch
draws in normal teal at 1.5 px, not as a selection.

### 1.2 `sk.polyline` is never drawn

`Sketch.polyline` (`kenforma/sketch/_sketch.py:345-417`) stores a
`SketchPolyline` only in `sketch._polylines` and `_entities`. It does
not create `sk.line` segments. `SketchPolyline` is always closed: the
last point joins the first, and there is no `closed` flag
(`kenforma/sketch/_entities_curve.py:515-520`).

`_draw_sketch_entities` (`sketch_overlay.py:1208-1331`) walks
`_lines` (`:1232`), `_circles` (`:1249`), `_arcs` (`:1272`),
`_points` (`:1297`), `_curves` (`:1313`), and `_ellipses` (`:1321`).
It never reads `_polylines`. The feedback-dot list is the same three
stores (`:1291-1294`). `_stroke_uv_polyline`
(`sketch_overlay.py:1734-1743`) exists for arcs, curves, ellipses, and
drafts; nothing feeds it a `SketchPolyline`.

On `examples/coffee_mug.kenforma`, `handle_profile`, `outer_profile`,
and `inner_bore` are each one four-point `sk.polyline` (`:85-93`,
`:105-113`, `:130-138`). Selecting those sketches, even if the eye
gate in §1.1 were open, still emits zero segments. `finger_hole` is
`sk.circle` (`:151-155`) and would stroke if it were walked — it is
not walked while the eye is off, and when it is walked it is placed
wrong (§1.3).

### 1.3 An XZ sketch is drawn lying on XY (`z_offset`)

`_draw_sketches` asks `_sketch_z_offset` for a scalar
(`sketch_overlay.py:1103-1104`). That helper sums preceding
`extrude` `depth_si` values (`sketch_overlay.py:1135-1150`). It does
not read `plane_obj`, `SketchPlane`, an offset, or a face frame.

`_draw_sketch_entities` then builds every point as `(u, v, z)`
(`:1236-1237`, `:1260`, `:1285-1289`) and `_stroke_uv_polyline`
projects `(u, v, z)` the same way (`:1737-1738`). UV is treated as
world XY. The accumulated extrude depth is world Z.

That is the kernel's XY convention only
(`kenforma/geometry/sketch_frame.py:30-32`):

```
XY @ off → (x, y, off)
XZ @ off → (x, off, y)      sketch-y is world-z
YZ @ off → (off, x, y)      sketch-x is world-y, sketch-y is world-z
```

Mug `finger_hole` is `@part.sketch(part.XZ_plane)`
(`examples/coffee_mug.kenforma:151-155`). Its centre is `(F_X, F_Z)` =
`(2.25, 2.00)` inch = `(0.05715, 0.0508)` m, on world XZ at y = 0. The
one preceding extrude is `Handle` at `H_REACH + H_OVERLAP` = 1.30 inch
= 0.03302 m (`coffee_mug.kenforma:96-99`). `_sketch_z_offset` returns
that 0.03302 m — the handle-slab depth, not the cut axis. The overlay
then paints the circle at world `(0.05715, 0.0508, 0.03302)`, an XY
point with a Z bump, instead of `(0.05715, 0.0, 0.0508)` on XZ.

QA's orbited shot: the stroke sits at the XY-lying position, not at
the XZ one. `handle_profile` is worse still: it is an offset YZ
plane (`coffee_mug.kenforma:81-84`) with no preceding extrude, so
`z_offset` is 0 and the rectangle is drawn on world XY.

The kernel already places these planes. `sketch_frame_for_node`
(`kenforma/geometry/sketch_frame.py:464-488`) reads
`params['plane_obj']` (or the sketch's `_plane` plus
`plane_offset`). `sketch_plane_frame` (`:125-184`) and
`placed_sketch_frame` (`:187-220`) cover XY / XZ / YZ, an offset of
those, and a face-anchored `ReferencePlane` whose `.frame` is the
authority (`:132-135`). The overlay already lifts a *draft* through
that frame with `world_from_uv` (`kenforma/ui/sketch_draw.py:679-684`,
used at `sketch_overlay.py:1727-1730`). Committed entities do not.

---

## 2. One approach: selected-sketch paint on main's walk

**Keep main's overlay.** Do not restore #2663's overlay model. Lead
ruled against a hybrid on 2026-09-30.

#2663's overlay, which this slice must not bring back:

- A parallel `_selected_sketches` store that replaced the eye gate and
  rewrote `_draw_sketch_entities`.
- A new UI lift stack (`sketch_feature_frame`, `overlay_lift_uv`,
  `gl_solid_project`) and a `_build_projection` frustum rewrite to
  match GL `uv.y ∈ ±0.5`.
- `ensure_sketch_overlay` / `deliver_sketch_part` inside
  `KenformaGLViewport.initializeGL` (`kenforma/ui/gl/viewport.py`).
- Dropping main's `_entity_pen_cache`, hover dots, and (on today's
  main) the #2920 / #2923 sitting isolation
  (`_dim_other_sketches`, `_sketch_is_sitting`).

The re-pushed #2953 (`78d5d708`, then `e45fb043`) adds that same
`_selected_sketches` store, those lift helpers, and a
`tests/test_ui_sketch_selection.py` that already uses the §4 names.
That is the #2663 overlay model. This slice may reuse the *name*
`set_selected_sketches` only as a feature-name set that opens the
eye-or-selected gate on main's existing `_draw_sketches`. It must
not take #2953's lift stack, frustum rewrite, or overlay replacement.

This slice adds three local gates on the walk that already exists.

### 2.1 Files and functions

| File | Functions | What changes |
|---|---|---|
| `kenforma/ui/sketch_overlay.py` | `_draw_sketches` | Draw when `f.visible` **or** the feature name is in a selected-sketch set. One walk per feature: eyed and selected still strokes once (B2). Draw even when the plane quad is hidden (R3). Do not write `feature.visible` or `_VISIBLE_PLANES`. Keep the rollback gate (R4): a sketch below the bar does not draw. Sitting: sitting sketch is entity peach only; other selected sketches are dimmed, not peach (R5). |
| `kenforma/ui/sketch_overlay.py` | `set_selected_sketches` (new) | Feature-name set, distinct from `set_selected_names` (entity peach). Empty clears. Calls `update()`. |
| `kenforma/ui/sketch_overlay.py` | `_draw_sketch_entities` | Walk `_polylines` with the existing pen helper. A closed `SketchPolyline` is `len(points)` segments, last to first. Take a `SketchPlaneFrame` instead of `z: float`. Lift each UV with `world_from_uv` on the kernel frame's `ax_x` / `ax_y` only (R9). Outside sketch mode, every tree-selected sketch uses the `selected` token at 2.5 px (R1). Keep `_entity_pen_cache` and `_draw_feedback_dots`. |
| `kenforma/ui/sketch_overlay.py` | `_stroke_uv_polyline` | Lift samples through the frame, not `(u, v, z)`. |
| `kenforma/ui/sketch_overlay.py` | `_sketch_z_offset` | Stop calling it from `_draw_sketches`. **Non-binding preference:** delete it (no other callers on this main). Test 2 still proves the old `z_offset` point is unused. |
| `kenforma/ui/viewport.py` | `_push_tree_sketch_selection` (new) | The current sketch row (R2, single-select). A non-sketch row or a clear empties the set. Does not move the camera (R6). |
| `kenforma/ui/feature_tree.py` | selection announce + `_clear_selection_if_empty` (new) | **Do not** call `setSelectionMode`. The tree stays `SingleSelection` (`feature_tree.py:297` never sets a mode). **`itemSelectionChanged` only** (R2), not `currentItemChanged`. A clear or a non-sketch row emits empty. Today's `feature_selected` is name-only and never emits empty (`:1661`, `:1040`). `select_feature` / `focus_feature` stay on this path. **`_clear_selection_if_empty(pos)`:** if `self._tree.itemAt(pos) is None`, call `self._tree.clearSelection()` and `self._tree.setCurrentItem(None)`. Invoke it from the existing viewport `eventFilter` (`feature_tree.py:415`, `:1331`) on `MouseButtonPress`, before the `_bar_drag_origin is _NO_DRAG` early return (`:1368`), or from a viewport `mousePressEvent`. `SingleSelection` does not clear or emit on an empty click without this. Test 6 and §5 step 7 drive exactly that path. Not `ExtendedSelection`. |
| `tests/test_ui_sketch_selection.py` | (new) | All §4 names, including test 4. |

Unchanged, only consumed:

- `kenforma.geometry.sketch_frame.sketch_frame_for_node` — non-sitting
  sketches.
- `overlay._active_frame` — the sitting sketch (B1). That is the
  object `_draw_draft` already lifts through
  (`sketch_overlay.py:1727-1730`), written by
  `KenformaViewport.set_sketch_plane` from `placed.frame`
  (`viewport.py:2351-2355`).
- `kenforma.ui.sketch_draw.world_from_uv`
- `SketchOverlay.set_selected_names` / `_sync_overlay_selection` —
  in-sketch entity peach, unchanged.

### 2.2 `ui/gl` is not touched

No edit under `kenforma/ui/gl/`. `initializeGL`
(`kenforma/ui/gl/viewport.py:1179-1185`) already constructs the
overlay after the GL context exists; `load_part` already forwards the
part when `_overlay` is set (`:960-961`). Tree-select after the
window has painted does not need #2663's `ensure_sketch_overlay`.
**GPU does not review this note or the later code slice**, unless that
slice later touches `ui/gl` (it must not, under this design).

`_build_projection` is not rewritten. Drafts already sit on the
kernel frame through `world_from_uv`; committed entities join that
path. A frustum-scale mismatch, if one remains, is a follow-up, not
this slice.

### 2.3 What this is not

- Not a second overlay widget.
- Not viewport picking of a sketch (R7; UXC MEDIUM on #2663). The
  overlay stays `WA_TransparentForMouseEvents`. Tree plus
  `select_feature` / `focus_feature` cover the release.
- Not depth-tested hidden-line dashes (UXC MEDIUM).
- Not writing the eye, `_VISIBLE_PLANES`, or `#2920` / `#2923`
  isolation. Selection never moves the camera (R6).
- Not `ExtendedSelection` / multi-select sketch highlighting
  (Lead 2; later item). The tree stays `SingleSelection`.
- Not closing #2663 by merging its branch.

### 2.4 UX rulings (5370654873)

- **R1:** same peach `selected` colour at 2.5 px.
- **R2:** the current (single) selected sketch row draws. A later
  click replaces it. Multi-select sketch highlighting is a later
  item, out of scope for #2958.
- **R3:** a selected sketch draws even when its plane is hidden.
- **R4:** nothing below the rollback bar draws (test 8).
- **R5:** in sketch mode, a tree-selected sketch that is not the
  sitting one draws dimmed.
- **R6:** selection never moves the camera.
- **R7:** viewport pick is out of scope.
- **R8:** a sketch with no frame is skipped, with no `z_offset`
  fallback (test 9).
- **R9:** kernel frame axes only.

### 2.5 Non-binding preference (UI 5370634533)

Delete `_sketch_z_offset` (it has no other callers on this main).
Apply part pose once, the same way the draft path does
(`T_instance @ T_part_pose`); the overlay does not apply it a second
time.

---

## 3. Placement uses the sketch's real plane

For each sketch feature `f` that `_draw_sketches` decides to paint:

1. If `f` is the sitting sketch (`viewport.sketch_plane` set),
   `frame = overlay._active_frame` (B1). Otherwise
   `frame = sketch_frame_for_node(f)`
   (`kenforma/geometry/sketch_frame.py:464-488`).
2. Every entity UV `(u, v)` becomes
   `world_from_uv(frame, u, v)`
   (`kenforma/ui/sketch_draw.py:679-684`).
3. `_project` that world point with the overlay MVP already in use.

How each plane kind is obtained — already implemented, not re-derived
in the overlay:

| Plane | Where | Frame |
|---|---|---|
| `part.XY_plane` / `XZ_plane` / `YZ_plane` | `params['plane_obj']` → `sketch_plane_name` + `sketch_plane_frame` | XY `(x, y, off)`; XZ `(x, off, y)`; YZ `(off, x, y)` (`sketch_frame.py:30-32`, `:79-83`). Offset 0 unless the `ReferencePlane` carries one. |
| `part.offset_plane(...)` | Same `plane_obj`; `ReferencePlane.offset` along the plane normal (`sketch_plane_frame:136-184`) | Origin is `offset * normal`. Mug `handle_profile` is YZ at `R_BOT - H_OVERLAP` = 1.40 inch. |
| Face plane (`part.plane_from_face`) | `plane_obj.frame` is the authority (`sketch_plane_frame:132-135`, `placed_sketch_frame:187-220`) | Origin on the face, in SI metres. Axes from the face, or a canonical plane within `ALIGN_DEG` (including XZ's left-handed +Y normal). |

**Sitting sketch (B1).** When `viewport.sketch_plane` is set and `f`
is that sitting sketch, committed entities lift through
`overlay._active_frame` — the same frame `_draw_draft` uses at
`sketch_overlay.py:1727-1730`. Do not re-derive a second frame from
`sketch_frame_for_node` for that feature while it is sitting. An
in-progress line and a committed line at the same UV must land on
the same pixel on offset and face planes.

Placement asserts hard-coded world points, never values computed
with `sketch_frame_for_node`. `finger_hole` (not sitting) is on XZ.

If `sketch_frame_for_node` returns `None` for a non-sitting sketch,
skip it (fail closed). Do not fall back to `(u, v, z_offset)` (R8).

---

## 4. Acceptance tests (exact names)

Nine tests, all in `tests/test_ui_sketch_selection.py`. Names (1)–(5)
and (7) stay the UX 5370654873 set. Test 6 is renamed for
single-select (Lead 2). Tests 8 and 9 cover R4 and R8 (QA
5917859917). This design PR does not add the files. Placement
asserts hard-coded world points, never values computed with
`sketch_frame_for_node`. Test 5 is the only `sketch_frame_for_node`
comparison, and it is a frame-equality check, not a placement
oracle. UI 5370634533 B1–B3 are checked here.

The test file owns a `_LineRecorder`: a `QPainter` stand-in, or a
monkeypatch of `QPainter.drawLine` / `drawPolyline` for the duration
of one `overlay.paintEvent` onto an 800×600 `QImage`. Main has no
stroke recorder; do not add one in production. A "stroke" is one
`drawLine` call (or one `drawPolyline` segment). Pen width is
`painter.pen().widthF()`.

Shared 1 px camera for tests 1–3: copy
`tests/test_ui_sketch_normal_to.py` `_park_camera` (`:204-211`)
exactly. Overlay 800×600:

```
cam.azimuth = 37.0
cam.elevation = 21.0
cam.distance = 0.42
cam.target = (0.01, 0.02, 0.03)
cam.view_up = (0.0, 0.1, 0.995)
```

1. `test_tree_selection_draws_a_closed_polyline_and_deselect_clears_it`
   in `tests/test_ui_sketch_selection.py`.
   Fixture: one sketch on `part.XY_plane`, `sk.polyline` square
   `[(0, 0), (10*mm, 0), (10*mm, 10*mm), (0, 10*mm)]`, name
   `square`. Closed `SketchPolyline` → 4 segments (last to first).
   Drive `itemSelectionChanged` (not `_draw_sketches(visible=True)`).
   Project the four corners with the `_park_camera` pose. Count
   `_LineRecorder.drawLine` calls whose endpoints match those
   projections. Deselect through a clear-emitting
   `itemSelectionChanged` (not `feature_selected`, which never
   emits empty). `feature.visible` is unchanged.
   **B2.** A sketch that is both eyed and tree-selected strokes
   **once**: 4 `drawLine` calls, not 8, with the 2.5 px selected
   pen. On deselect it returns to 1.5 px teal with the eye still
   on.

2. `test_mug_tree_selection_draws_four_sketches_finger_hole_on_xz`
   in `tests/test_ui_sketch_selection.py`.
   Load `examples/coffee_mug.kenforma` with
   `execute_kenforma_source` (no OCC import; the four sketches
   exist after the script runs). `outer_profile`, `inner_bore`,
   and `handle_profile` are each one 4-point polyline. Select each
   through the tree. Each draws; the three profiles include their
   closed polylines (4 `drawLine` calls each).
   Assert the `hole` **ring**, not only the `hole_center` point
   mark. `finger_hole` is `sk.circle` at `(F_X, F_Z)` with
   `F_R = 0.325` inch = `0.008255` m, drawn as the existing 32-gon
   (`sketch_overlay.py:1248-1265`). Pin two samples:
   - +X: world `(0.065405, 0.0, 0.0508)` m
   - +Z: world `(0.05715, 0.0, 0.059055)` m
   neither at the `z_offset` XY-lying point
   `(0.05715, 0.0508, 0.03302)`. The optional `hole_center` mark
   is at `(0.05715, 0.0, 0.0508)` m; it is not the required
   oracle.
   Fixed camera: `_park_camera` as pinned above (az 37, el 21,
   dist 0.42, target `(0.01, 0.02, 0.03)`,
   `view_up (0.0, 0.1, 0.995)`). Project the expected world
   sample with `_project` (`sketch_overlay.py:349`) and require
   the matching `drawLine` endpoint within 1 px.
   Deselect removes the strokes. Eyes stay off.
   **B3.** No-OCC path. Do not mark the test `occ`. Must show
   **PASSED**, not SKIPPED, on the docs-following code-slice CI
   (plain / targeted subset).

3. `test_xz_offset_and_face_planes_project_within_one_pixel`
   in `tests/test_ui_sketch_selection.py`.
   The same `_park_camera` pose as test 2. Hard-coded world
   points, within 1 px, plus B1:
   - on XZ, UV `(0.020, 0.030)` lands at world
     `(0.020, 0.0, 0.030)` m;
   - on the offset YZ plane, the `handle_profile` corner
     `(-H_HALF_T, H_Z0)` lands at world
     `(0.03556, -0.00508, 0.01778)` m;
   - face-plane fixture, no OCC and no `plane_from_face`:
     `ReferencePlane('face', SketchPlane.XY, 0.0, frame)` with
     `frame = SketchPlaneFrame(origin=(0.020, 0.020, 0.008),
     ax_x=(1.0, 0.0, 0.0), ax_y=(0.0, 1.0, 0.0),
     normal=(0.0, 0.0, 1.0))` — first_hour `Pad.top` centre of
     the 40×40×8 mm pad (`examples/first_hour.kenforma:44-46`,
     `:75`). The `SketchPlane.XY` argument is required:
     `plane=None` makes `sketch_frame_for_node` return `None`.
     UV `(0.0, 0.0)` lands at `(0.020, 0.020, 0.008)` m;
     UV `(0.010, 0.010)` lands at `(0.030, 0.030, 0.008)` m.
   **B1.** XZ-offset sitting case: `part.offset_plane(part.XZ_plane,
   offset=10*mm)`. Origin is `(0.0, 0.010, 0.0)` m (XZ normal is
   +Y). Sit that sketch (`overlay._active_frame` is that offset
   frame). A committed endpoint and a draft point at UV
   `(0.020, 0.030)` both land at world `(0.020, 0.010, 0.030)` m
   and project within 1 px of each other, because committed
   entities lift through the same frame as drafts
   (`overlay._active_frame`, `sketch_overlay.py:1727-1730`).

4. `test_deselect_and_unhover_restore_the_1_5_pen`
   in `tests/test_ui_sketch_selection.py` only (not the pen-cache
   file; #2953's overlay must not land here). Regression guard:
   main already restores 1.5 px after `set_selected_names(())` and
   hover clear. Select an entity, then `set_selected_names(())`,
   and assert the DOF / active **1.5 px** pen. Clear hover the
   same way.

5. `test_selected_frame_matches_the_sketch_entry_frame`
   in `tests/test_ui_sketch_selection.py`.
   Frame-equality check only — not a placement oracle (§3 / this
   section still forbid `sketch_frame_for_node` as a world-point
   source). For an XZ sketch, the offset-YZ `handle_profile`, and
   the test-3 face `ReferencePlane`: after `begin_entry(window,
   placed)` / `set_sketch_plane`, `overlay._active_frame` (the
   object `KenformaViewport.set_sketch_plane` writes from
   `placed.frame`, `viewport.py:2351-2355`) equals
   `sketch_frame_for_node(f)` (`origin`, `ax_x`, `ax_y` within
   1e-9). Read `placed.frame` and `overlay._active_frame`; do not
   re-derive.

6. `test_selecting_another_sketch_moves_the_highlight_and_deselect_clears_it`
   in `tests/test_ui_sketch_selection.py`.
   Single-select only. The tree stays `SingleSelection`
   (`feature_tree.py:297`); #2958 does not add `ExtendedSelection`.
   Drive the real tree widget with a plain left click, not Ctrl.
   Helper: row rect via `panel._tree.visualItemRect(item)` on the
   name column; `QTest.mouseClick(panel._tree.viewport(),
   Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
   rect.center())`.
   - Click `outer_profile`: it strokes peach at 2.5 px;
     `itemSelectionChanged` fires.
   - Click `finger_hole`: the highlight **moves**. `outer_profile`
     strokes go; only `finger_hole` strokes peach at 2.5 px.
   - Click `MugBody`: a non-sketch row empties the set; every
     sketch stroke clears.
   - Empty-space click: a viewport pixel **below the last
     feature** where `panel._tree.itemAt(pt) is None`.
     `QTest.mouseClick(panel._tree.viewport(),
     Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
     pt)` must enter `_clear_selection_if_empty(pt)` (§2.1),
     which calls `clearSelection()` / `setCurrentItem(None)`,
     fires `itemSelectionChanged` with an empty selection, and
     clears every stroke. Without that helper, `SingleSelection`
     keeps the row and emits nothing. Do not deselect by
     `clearSelection()` from the test itself.
   Multi-select sketch highlighting is a later item, out of
   scope for #2958.

7. `test_tree_selection_moves_no_camera_writes_nothing_and_respects_sketch_mode`
   in `tests/test_ui_sketch_selection.py`.
   Split internally into three asserts (one test, three blocks):
   - **Camera / writes (R6).**
     `cam = window._gl()._camera`;
     `pose = read_pose(cam)` (`kenforma.ui.safe_camera.read_pose`).
     `pose` is equal before select, after select, and after
     deselect. Editor buffer: `window._editor.text()` is
     unchanged. Chrome undo: `stack = window._chrome_undo_stack()`
     (`mainwindow.py:14369-14372`) may be `None` when the tree is
     missing; if `stack is not None`, `stack.kinds` is the
     `@property` (`undo_scope.py:217-218`), not `kinds()`, and
     equals `()`. Part undo: `getattr(part, '_undo_stack', ())`
     is empty.
     `feature.visible` and `plane_is_visible(...)` are unchanged.
   - **Hidden plane (R3).** Hide the sitting / source plane
     (`set_plane_visible(plane, False)`). A selected sketch still
     strokes.
   - **Sitting dim (R5).** Inside a sitting session, selecting
     another sketch leaves
     `window._sketch_entry_session.visibility` and `.camera`
     untouched and draws that other sketch with the inactive
     pen: `sketch_color('inactive')` = `(137, 220, 235, 90)` at
     **1.5 px** (`sketch_overlay.py:72`, `:1110-1114`,
     `:1171-1172`, `:1198`) — not peach 2.5 px.
     `restore_entry` restores exactly the pre-entry snapshot.

8. `test_rollback_hides_sketches_below_the_bar`
   in `tests/test_ui_sketch_selection.py` (R4).
   On the mug part, `part.rollback_to(Handle)` (or park the bar
   so `rollback_index` is the `Handle` row). **Control:**
   tree-select `handle_profile` (index 0, above the bar) —
   `_LineRecorder` records 4 strokes. Tree-select `finger_hole`
   (a later sketch, below the bar) — 0 strokes. The rollback
   skip in `_draw_sketches` (`sketch_overlay.py:1082-1091`)
   stays; selection does not override it. Without the control
   the below-bar case already passes on main (selection draws
   nothing).

9. `test_sketch_with_no_frame_is_skipped`
   in `tests/test_ui_sketch_selection.py` (R8).
   A `kind='sketch'` node whose `params['plane_obj']` is not a
   placeable plane **and** whose `params['sketch']._plane` is
   unplaceable (`None` or a name not in XY/XZ/YZ).
   `sketch_frame_for_node` falls back to `_plane`
   (`sketch_frame.py:480-487`); both must fail or it returns a
   frame. Turn the **eye on** (`feature.visible = True`) so main
   reaches `_sketch_z_offset` and would stroke; the slice skips
   and records 0 strokes. `_sketch_z_offset` is not called. No
   `(u, v, z_offset)` fallback. With the eye off, main never
   reaches the helper and the test would pass on main.

Offscreen / stub viewport is enough for every test. None of them
is `occ`. (2) and (3) stay on `execute_kenforma_source` / a
hand-built `ReferencePlane` so B3 shows PASSED on the plain
tier.

---

## 5. Laptop screenshot steps (QA)

Use a real `MainWindow` on the laptop (xcb). A stub GL viewport is
acceptable if the machine has no PyOpenGL; the overlay is a QPainter
child. Save under `~/kf-qa-out/pr2958/` (or the code-slice PR number).

1. Open `examples/coffee_mug.kenforma`. Run (F5). Confirm the four
   sketches `handle_profile`, `outer_profile`, `inner_bore`,
   `finger_hole` are in the feature tree and their eyes are **off**.
2. Orbit so XY and XZ are distinguishable (not a top view). Shoot
   the baseline: no tree selection, no peach strokes.
3. Click `handle_profile`. The closed four-segment rectangle appears
   in peach at 2.5 px on the offset YZ handle slab, not on world XY.
   The eye stays off. Shoot.
4. Click `outer_profile`, then `inner_bore` (single-click replace).
   Each closed polyline appears on XZ, then disappears when the
   other row is selected. Shoot each.
5. Click `outer_profile`, then `finger_hole` (single-select
   replace, R2). The highlight moves: `outer_profile` strokes
   go; only `finger_hole` is peach at 2.5 px. Shoot each.
   Ctrl-click does not keep two rows — the tree is
   `SingleSelection`; multi-select highlighting is a later item.
6. Click `finger_hole` alone. The circle sits on XZ at the handle's
   cut axis (world y = 0), **not** at the handle-slab Z / the
   XY-lying position. If this stroke is visibly off the cut, the
   code slice is blocked (R9). Shoot.
7. Click empty tree space **below the last feature**. That press
   is `_clear_selection_if_empty` (§2.1): `itemAt` is `None`, so
   `clearSelection()` runs. All extra strokes are gone. Eyes
   still off. Shoot. Pixel-compare to step 2.
8. Turn one eye on (`outer_profile`). The profile draws in normal
   teal at **1.5 px**. Select a different sketch, then deselect.
   The eyed sketch stays 1.5 px teal; the selected one came and went
   at 2.5 px peach.
9. In an active sketch (or with entity names set), hover one entity
   and select another: 2.5 px preselection / peach. Clear both:
   1.5 px. Shoot.

The shot Planner asked for on #2953 — a tree-selected closed polyline
on its real plane — is step 3 plus step 6. That shot cannot be
produced from this main or from #2953; it is the code-slice proof.

---

## 6. Out of scope

- Merging or cherry-picking #2663 / the #2953 UX fold that restored
  that overlay.
- `kenforma/ui/gl/**`, shaders, pick buffer, camera.
- Viewport pick of a sketch; dashed hidden segments; annotation-fit
  of the two-row FCF (UXC MEDIUMs on #2663).
- Changing `feature.visible`, `#2920` / `#2923` Normal-To, or sitting
  isolation.
- `ExtendedSelection` and multi-select sketch highlighting (Lead 2;
  later item). The feature tree stays `SingleSelection`
  (`feature_tree.py:297`).
- Hardware full. The code slice runs hardware quick on its own PR.

---

## 7. Next

UI APPROVED 5370840742 at `2a17d930`. UX CONFORMS 5370846318 at
`2a17d930`. QA 5918211268 fold: `_clear_selection_if_empty` is
the named §2.1 path (test 6 / §5 step 7); test 2 camera is
`_park_camera` with `view_up` pinned; test 3 carries
`SketchPlane.XY`; `stack.kinds` is a property; tests 8 and 9
discriminate on main. GPU does not review: `ui/gl` is untouched.
Lead merge after QA re-verdict; then the #2958 code slice.
