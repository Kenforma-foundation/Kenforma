# U4 Shell — row-close spec (phase 1)

> First shippable slice on this tree: kernel + OCC per-face
> thickness (`Part.shell(..., face_thickness=…)`,
> `BRepOffset_MakeOffset.MakeThickSolid`, opening/override and
> convex-radius refusals, volume and source round-trip tests).
> Viewport G1–G6, toolbar Shell, Add override, and the dialog
> pick session stay Next. Draft-then-shell on the solid is
> covered by the OCC tests; the drafted viewport is Next.

Seat: Kernel, with the shell dialog. Branch: `cursor/sc-u4-shell`.
Base: `f0789307bc201697f5c410ed4a33108117d8d2d1` (#2637).

This note is the phase-1 spec. No feature code lands in this
commit. GPU (PR comment 5846765213) approves the viewport part
once G1–G6 below are in this spec. APPROVE 5846831642 adds
phase-2 nits N1–N4, folded here. UI review 5326091577 is folded
here (Add override, U1's shared modeless pick session #2629,
U6's `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`
#2635). UI APPROVE 5326112108: build the
toolbar change on the #2602 base, so Shell is never a 13th entry
while Undo and Redo are still in the tuple. Lead's ruling after
the first UI review puts Shell in the 12th `PRIMARY_TOOLBAR`
slot. OCC review 5326094588 is folded here. APPROVE WITH NITS
5326112790 is folded here. Kernel APPROVE WITH CHANGES
5846864919 is folded here. Every seat has approved this text.
Merge only by Lead.

## What already ships

`Part.shell(thickness, openings=…)` (`kenforma/part/__init__.py`)
stores one positive `thickness_si` and optional opening identifiers.
`kenforma/export/_step/evaluator.py` `_hollow_solid` runs
`BRepOffsetAPI_MakeThickSolid.MakeThickSolidByJoin` with a uniform
inward offset (`-thickness_mm`). A closed hollow is that offset cut
out of the solid. On this base (#2637), a closed offset that comes
back as a `TopoDS_Shell` is promoted by `_solid_from_closed_shell`
before the cut. `ShapeFix_Solid.SolidFromShell` runs only when
`BRepCheck_Shell.Closed` reports the shell closed and
`_free_edge_count` is zero. That count skips degenerated edges
(`BRep_Tool.Degenerated`, `kenforma/export/_step/evaluator.py`).
The closed-path cut sits in a `FeatureBuildError` handler
(`_hollow_solid`, lines 4146–4157). An open shell raises and is
not wrapped. Openings are the maker's closing faces and are
marked `REMOVED` (`kenforma/geometry/_propagation.py`
`propagate_shell`). Names are `<shell>.inner` / `<shell>.outer`.

The viewport (`kenforma/ui/gl/compiler.py` `_emit_shell`) hollows a
closed shell with `sdf_subtract(d, d + t)`. An opening whose suffix
is `top` or `bottom` on the last box or Z-cylinder seed takes
`_emit_open_shell`, which cuts an axis-aligned inset box or
cylinder. A wall thicker than that seed's half-extent returns the
unhollowed field (`tests/test_shell_builds.py`
`test_a_wall_thicker_than_the_solid_leaves_the_body`).

OCC already refuses a non-positive wall, a missing solid, an unknown
opening, a wall thicker than planar remaining-face clearance, and an
`IsDone` result whose volume did not drop
(`_refuse_if_shell_thicker_than_solid`,
`_refuse_if_shell_did_not_hollow`). Those messages say the wall is
thicker than the solid. They do not name a local curvature radius.
A cylinder's lateral is non-planar, so the clearance pre-check skips
it; a wall thicker than the radius can fall through to the generic
offset failure or the volume check. The viewport stays silent.

`ShellDialog` (`kenforma/ui/shell_dialog.py`) edits thickness and
literal openings. Features ▸ Shell and the palette key `shell`
(`kenforma/ui/command_palette.py`) call `_place_shell_from_menu`,
which requires a face already selected and locks that face as the
only opening (`ask_shell_place`, `openings_writable=False`).
Right-click Shell this face does the same
(`kenforma/ui/context_menu.py`). Edit Feature reopens `ShellDialog`
for an existing `part.shell` (`kenforma/ui/feature_edit.py`
`ShellEdit`). The primary toolbar has no Shell item
(`PRIMARY_TOOLBAR` in `kenforma/ui/primary_chrome.py` is 11 verbs;
`PRIMARY_TOOLBAR_LIMIT` is 12). `drawing_buckets` hides Shell with
a palette key and no `toolbar_key`. Place and edit today write
the buffer with `KenformaEditor.setText`
(`kenforma/ui/editor.py`), which resets undo history and clears
the modified flag.

`Part.draft` is a separate shipped feature. Nothing in `Part.shell`
takes a per-face thickness or a draft.

## What "no draft" means

Matrix cells, both must-have, both Partial:

- Features table, **Shell (openings)**: SW / NX / Fusion Yes;
  Kenforma "uniform wall + named-face openings; no draft".
- CADFS 15-op table, **Shell**: the same three Yes cells; Kenforma
  "named-face openings; no draft". `docs/backlog.md` says this row
  moves when Shell (openings) moves. It is the same project.

The three baselines' Shell commands (SolidWorks Shell, NX
Insert → Offset/Scale → Shell, Fusion Shell) take a default
thickness, faces to remove, a per-face override (SW
Multi-thickness, NX alternate thickness, Fusion per-face
thickness), and a direction (SW Shell outward, NX Reverse
Direction, Fusion Inside / Outside / Both). Draft angle is a
different command in all three. Their molding order is draft the
walls, then shell: the inner wall is a normal offset of the
drafted outer wall, so it stays at the same draft angle and the
thickness is constant perpendicular to that wall.

The row's "no draft" is that order. Shelling a body that already
carries `Part.draft` must leave the inner walls drafted. A draft
angle field on the shell dialog is not what those Shell commands
have, and this unit does not add one. Shell outward / inside /
outside is the baselines' direction control; this unit keeps
today's inward offset.

Survey of the current offset: inside a convex polytope,
`max(plane_i)` is an exact interior distance, and `sdf_box` plus
`_emit_draft`'s `sdf_intersect` planes is that polytope. A closed
onion `d + t` therefore offsets each drafted plane along its
normal. The open path throws that away: `_emit_open_shell`
rebuilds an axis-aligned inset from `_last_shell_seed`, so an
opening on a drafted box draws vertical inner walls. A closed
cylinder of radius 5 mm with a 6 mm wall takes the same `d + t`
onion and draws a solid body with no error. OCC
`MakeThickSolidByJoin` of a drafted box is already correct
(OCC review 5326094588): at 5° and at 10°, top open, the inner
walls are parallel to the outer drafted faces and a 2 mm wall
measures 2.000000 mm at the top and at the bottom.
`MakeThickSolid` is not a curvature refusal. On OCCT 7.9 and
8.0.1 an r5 cylinder with a 6 mm open-top wall returns done,
valid, and non-self-intersecting at 1526.8 mm³, which is a
flipped r1 bore. The closed 6 mm shell with the Arc join returns
a null shape.

Shell-then-draft is the reverse order. `_emit_draft` would cut
only the outer wall. An outward draft (a plane outside the box)
is not what `_emit_draft`'s intersection represents. Both are out
of scope for this row. The viewport test angle is inward.

## Row closes when

1. **Per-face thickness.** A shell has a default wall and any
   number of face overrides. `part.shell(2 * mm, openings=…,
   face_thickness={'Boss.bottom': 4 * mm})` hollows with 2 mm on
   faces that are not listed and 4 mm on `Boss.bottom`. An opening
   is removed, so it cannot also carry an override; `Part.shell`
   refuses that pair by name. A missing face, or a non-positive
   override, is refused at the call. The dialog shows the default
   and the overrides, and Edit Feature writes them back into the
   call.
   How a face gets an override: **Add override** arms the next
   face click in the pick session. That click adds the face at the
   override thickness shown in the dialog. A face that is already
   an opening is refused with the sentence
   `'{face}' is an opening, so it has no wall thickness.` and is
   not added. The kernel refuses that same pair.
   A G1-tangent chain of non-opening faces shares one thickness
   (OCC, item c). OCC spreads one value along the chain, so an
   unlisted tangent neighbour does not keep the default when its
   neighbour carries a different override.
   `Part.shell` can spot that chain only on native fillets (a
   fillet the part history recorded). It refuses mixed thicknesses
   there and names the faces. The check that covers every solid,
   including an import, is in `_hollow_solid`. After
   `BRepLib.EncodeRegularity(shape, 1e-6)`, an edge is G1 when
   `BRep_Tool.Continuity(edge, f1, f2)` is not `GeomAbs_C0`.
   `_hollow_solid` refuses a mixed chain and names the faces.
   `face_thickness` is stored only when the map is non-empty, the
   same way `openings` is stored only when the list is non-empty
   (`Part.shell` in `kenforma/part/__init__.py`). An empty map or
   `None` is omitted. A uniform shell's source stays
   byte-identical, and so does its geometry hash. Writing
   `face_thickness={}` changes the example hashes below; leaving
   the key off restores them.
   Viewport (G3): this is required for the box seed, the Z-cylinder
   caps, and drafted planes. Each override id is resolved with
   `named_face_frame` and matched by plane normal, not by a suffix
   string. A box becomes six per-side insets: centre and
   half-extents are computed per axis and are not a symmetric
   shrink. A drafted plane uses its own `t_face`. When the seed is
   known, the closed path uses that same plane form.
   **Test:** `tests/test_shell_builds.py`, OCC. A 10 mm cube, top
   opened, default 1 mm, bottom override 3 mm, built with
   `BRepOffset_MakeOffset` (`SetOffsetOnFace`). Volume 552.000 mm³
   (rel 1e-9), 11 faces, 1 shell, 1 solid. Outer bottom to inner
   bottom is 3 mm and a side wall is 1 mm, each within 1e-6 mm
   absolute, point-to-face (`BRepExtrema_DistShapeShape`, a point
   on the outer face interior to the inner face). A plain test
   refuses an opening that is also an override, a non-positive
   override, and a native-fillet tangent chain with two
   thicknesses, without OCC.
   OCC, same file: a 20 mm box with r5 vertical fillets, top
   open, default 2 mm, one flat side at 3 mm, raises
   `FeatureBuildError` and names the chain. Today that case
   silently builds 4104.602 mm³ with every side at 3 mm. A probe
   on both OCC versions found 8 tangent edges on that filleted
   box and 0 on a cube.
   Plain `compile_part_field` (G6): bottom override 3 mm
   reads wall at 2 mm and cavity at 4 mm.
   Uniform shells stay on the baselines. `open_box.kenforma` keeps
   `sha256:6267b925c503cf8d5ee88b60cf867b8ad4a7e6224016549e643310bb0edb89fd`
   (21160.0944 mm³, STEP 38142 B) and
   `shelled_block.kenforma` keeps
   `sha256:34de907c983b04935a48209e41492c3819184af412aee429f6a857b37003af18`
   (14562.5000 mm³, STEP 30433 B), in
   `tests/test_geometry_hash.py` and
   `tests/test_active_feature_brep.py`. Both example sources stay
   byte-identical. `tests/test_shell_builds.py` volumes 488 mm³
   and 424 mm³ stay, and the GLSL for a uniform shell stays.
   Expected re-baselines: 0. List any change.

2. **Drafted walls stay drafted.** Draft the side faces of a box
   (`Part.draft`, inward angle, pull `+Z`, neutral on the bottom),
   then shell inward with the top open. Each inner side wall is
   parallel to its outer drafted face (normals agree within
   1e-9 rad; see the test) and the wall thickness measured along
   the normal equals the shell thickness. That 1e-9 rad is the
   angle tolerance only. It is not the 1e-9 m length constant in
   row 5. The outer face still carries the draft angle against
   `+Z`. The dialog has no draft-angle field.
   Viewport (G1): `_emit_draft` records each tilted plane (unit
   normal, offset, source face id) next to `_last_shell_seed`.
   The open cavity is the existing open inset box intersected with
   each recorded plane shifted inward,
   `dot(p, n) - offset + t_face`. That is exact for convex shapes.
   Inner walls are parallel to the drafted faces at normal
   distance `t`. One plane per drafted face. The field is not
   evaluated a second time.
   Validity (G2): those planes and the seed count only when every
   feature between the seed and the shell is a draft. A fillet, a
   hole, or a boolean in between clears both (everywhere
   `_last_shell_seed` is cleared, including the reset near
   `compile`) and takes the G5 fallback. A stale inset is not
   emitted.
   **Test:** `tests/test_shell_builds.py`, OCC. At 5° and at 10°,
   top open, wall 2 mm: the angle between each inner side normal
   and its outer drafted face normal is ≤ 1e-9 rad, and the
   distance from points on the outer drafted face at 1/8 and 7/8
   of its height to the inner face is 2.000000 mm ± 1e-6 mm
   (point-to-face). Plain
   `compile_part_field` (G6), a 20 mm cube, 5° inward draft on the
   four sides, pull `+Z`, neutral on the bottom, `t = 1 mm`, top
   open:
   - Just below the top, at the mid-width of each side, sample
     along the inward normal of the drafted face. Wall at `0.5t`,
     cavity at `1.5t`, and a bisected zero crossing at `t` within
     1e-4 mm.
   - One sample between the drafted inner wall and the old
     vertical inner wall, at the top. It reads as wall. Under the
     current axis-aligned inset it reads as cavity.
   - Inner bottom: wall at `0.5t`, cavity at `1.5t`.

3. **Openings picked in the viewport.** Toolbar Shell…, palette
   Shell…, Features ▸ Shell…, and Shell this face open the shell
   dialog. Lead's ruling: `PRIMARY_TOOLBAR` stays capped at 12
   modeling verbs. Undo and Redo move to a separate quick-access
   group outside that cap (#2602). The 12th slot is Shell, with
   `toolbar_key='shell'`. Build that toolbar edit on the #2602
   base (UI APPROVE 5326112108). Shell is the 12th entry. It is
   never a 13th entry while Undo and Redo are still in
   `PRIMARY_TOOLBAR`. The cap test counts only
   `PRIMARY_TOOLBAR`. Clicking a named face adds it to the
   openings list; clicking it again removes it. OK writes those
   identifiers as `openings=`. An empty list is a closed hollow.
   Shell this face starts the list with the face under the cursor.
   The user can confirm a shell without typing a face id.
   Picking uses the shared modeless pick session defined by U1
   (#2629, `docs/scorecard/u1-hole-wizard.md`). Shell does not
   open a second session and does not use a modal `exec()` that
   blocks the viewport. Exactly one picking dialog receives
   viewport clicks. Opening Hole Wizard, Fillet, or a second Shell
   closes or refuses the dialog already picking. A click on a face
   or edge this dialog cannot use changes nothing, and the status
   line says why. Cancel or Esc writes nothing. Run while the
   dialog is open closes it without writing.
   **Test:** `tests/test_ui_shell_place.py` and
   `tests/test_ui_shell_emit.py` (plain) for the placement record
   and the `part.shell` text. `tests/test_ui_draft_shell_wiring.py`
   (display) for the toolbar button, the palette trigger, and the
   Features menu row reaching the dialog, and for a viewport face
   pick landing in `openings=`.
   `tests/test_primary_chrome.py` `TestPrimaryToolbarCap` still
   passes at 12: `len(PRIMARY_TOOLBAR) == 12`,
   `PRIMARY_TOOLBAR_LIMIT == 12`, and `shell` is one of those
   twelve. Undo and Redo are not in that tuple. A display test
   covers Add override, the
   opening-face refusal sentence, Cancel/Esc writing nothing, and
   Run closing the dialog without a write.

4. **Edit Feature reopens that dialog.** Selecting the shell in
   the feature tree and choosing Edit Feature (tree or Features ▸
   Edit Feature…) opens the same dialog with the default thickness,
   the per-face overrides, and the openings filled from the call.
   OK rewrites those literals through U6's shared writer
   `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`
   on `kenforma/ui/editor.py` (#2635). `KenformaEditor.replace_span`
   is the one-edit wrapper. Place and edit never call
   `KenformaEditor.setText`. A computed `thickness=WALL` or a
   computed `openings=` is still refused, as today's edit is.
   Viewport picks during edit change a literal openings list, and
   Add override arms the next face click the same way as place.
   **Test:** `tests/test_ui_feature_edit_dialog.py` (the dialog
   fields) and the source rewrite in `kenforma/ui/feature_edit.py`'s
   existing shell-edit tests, extended for `face_thickness`.

5. **Thickness past the local convex curvature radius is an error.**
   `MakeThickSolid` is not the refusal. Before the maker, for every
   face that is not an opening, compute the smallest convex
   principal radius (the centre of curvature lies inside the
   material). A cylinder and a sphere have one analytic radius. A
   cone has no single radius: its convex radius at a point is
   (distance from the axis) / cos(semi-angle). Use the minimum
   over the face's v-range. A face that reaches the apex has
   radius 0 and is refused for any wall. For a torus, use the
   minor radius on its convex side only (the inner half is
   concave). A saddle or other mixed face, including that torus
   inner half and a B-spline, has two principal curvatures.
   `BRepLProp_SLProps` evaluates both on a UV grid that includes
   the boundary. The face orientation signs each one: convex
   means the centre of curvature lies inside the material. Refuse
   on the smallest convex principal radius. The concave principal
   radius does not refuse. Skip a sample where curvature is
   undefined. For any other surface, use that same grid. Refuse
   when that radius ≤ that face's thickness (its override, or the
   default) + `_SHELL_CURVATURE_TOL_SI`. The check uses each
   face's own thickness.
   The pre-check is convex-only, and that is correct for an
   inward shell: offsetting a concave face inward grows its
   radius to r + t, so it does not collapse locally. Kernel's
   probe builds a concave fillet of radius 1 mm at 0.5 mm, 2 mm,
   and 3 mm. A concave pocket that runs into the opposite wall is
   a global collision. That stays
   `_refuse_if_shell_thicker_than_solid`, and once
   `face_thickness` exists that clearance uses each face's own
   thickness. An inside fillet of radius 1 mm with a 2 mm wall
   builds.
   A convex fillet whose radius is at or below the wall is refused
   even though a sharp inner corner would be a true shell.
   `BRepOffset` cannot drop the collapsed face. The rule refuses
   at equality, so the message says the thickness is not less than
   that face's convex radius.
   `evaluate` does not return the unhollowed solid and does not
   return the flipped bore. One formatter is shared by
   `_hollow_solid` and the compiler, so the viewport and OCC use
   the same wording. The formatter and the one length tolerance
   live in `kenforma/geometry/_propagation.py`, beside
   `_CONCENTRIC_TOL_SI`, `_REVOLVE_TOL_SI`, and `_FUSION_TOL_SI`
   (N2, Kernel 5846864919). The face token is
   `shell_curvature_face_label` in that same module: a bound
   non-rounding registry id (`Boss.lateral`), else `{selector}.fillet`
   for a fillet or chamfer (circle-cap and edge-list fillets have no
   matcher id), else `{kind} of {owner}`. Equal radii tie-break on
   the lex-smallest label. OCC and the viewport both call it. The
   constant is
   `_SHELL_CURVATURE_TOL_SI = 1e-9` (1e-9 m, which is 1e-6 mm).
   OCC, the compiler, and GPU G4 import that constant. OCC
   compares in millimetres, so it converts once (×1000). The
   compiler and G4 stay in metres. A literal `1e-6` copied into
   the compiler would be 1e-6 m, a thousand times too loose.
   This constant is not the 1e-9 rad draft-normal check, and it
   is not the maker's 1e-3 mm tolerance. GPU G4 uses this same
   rule (not a separate `t >= radius` test): both the open and
   the closed path raise when the convex radius ≤ the wall +
   `_SHELL_CURVATURE_TOL_SI`. A closed cylinder of radius 5 mm
   and height 20 mm with a 6 mm wall is the silent viewport case
   today (`d + t` draws a solid). `load_part` / `_rebuild_shader`
   deliver that error to `_run`'s handler. The viewport is not
   blanked, and paint does not throw.
   The viewport box path that returns the unhollowed body when the
   wall is thicker than a half-extent stays (`compile_part_field`,
   `test_a_wall_thicker_than_the_solid_leaves_the_body`; that
   test's docstring says STEP refuses this). STEP already refuses
   the same case through `_refuse_if_shell_thicker_than_solid`.
   Optionally (N4), that viewport path also records the G5
   diagnostic, so the viewport is not silent where OCC refuses.
   Post-checks still run after the maker (item d) and are not
   enough on their own: the open 6 mm cylinder is done, valid, and
   smaller than the original solid.
   **Test:** `tests/test_shell_builds.py`, OCC. Cylinder radius
   5 mm, height 20 mm. Closed shell 6 mm raises. The same cylinder
   with the top open and a 6 mm wall raises, and does not return
   1526.8 mm³. The same cylinder, top open, wall 5.0 mm, raises
   (equality: today the open case is
   `Standard_ConstructionError` and the closed case says it
   produced no solid). The same cylinder, top open, wall 5.1 mm,
   raises, and does not return 1570.328 mm³. Today that open
   shell is done and valid and removes only 0.468 mm³. The same
   cylinder, top open, 4 mm, builds: 1520.531 mm³, 1 shell. The
   sentence the error panel and the
   status bar show, and that OCC raises, is exactly
   `'{name}': thickness {thickness_mm:.4f} mm is not less than the {radius_mm:.4f} mm convex radius of face {face}.`
   Plain: `GlslSdfCompiler.compile` raises `FeatureBuildError`
   with that sentence for the closed cylinder (G6). A display or
   window test asserts the same sentence reaches `_run` (error
   panel and status bar) from `load_part` / `_rebuild_shader`.

6. **An opening the planes cannot express falls back to a closed
   hollow (G5).** A non-cap opening, or a body that is not the
   recorded seed, emits the closed onion. The compiler records a
   diagnostic that names the feature, through the same API as U3
   (#2634, comment 5846775229):
   `GlslSdfCompiler.record_viewport_omit(feature_name)` in
   `kenforma/ui/gl/compiler.py` appends the feature's `name` to
   `self._viewport_omissions` (internal; not public API). `compile`
   clears that list at the start, the same reset G2 names beside
   `_last_shell_seed = None`.
   `kenforma.gpu.glsl_eval.compile_part_field` copies that tuple
   onto the field as `field._viewport_omissions`. U3's geometric
   fallback is the sharp edge. U4's G5 fallback is the closed
   onion. The diagnostic is the same list of feature names. The UI
   can show the omission. Run does not report an error. This is
   not a build error. OCC remains the solid. The diagnostic is
   pinned by a plain test.
   A fillet, hole, or boolean between the seed and the shell takes
   this fallback (G2), not a stale inset. A convex fillet still
   raises on that closed-onion fallback. The convex-radius record
   is kept apart from the seed and the planes, so a G2 clear does
   not drop it (N1). Only added primitives, and fillets on the
   convex side, count. Subtracted primitives and holes are concave
   and never raise. A cone uses its smallest radius, the same face
   minimum as OCC.

The CADFS **Shell** row closes on these same behaviours. There is
no second shell project.

Out of scope, and not claimed by the tests: shell then draft, and
an outward draft. #2637, merged at `f0789307`, already promotes a
closed filleted-box offset to a solid. A 20 mm box with r5
vertical fillets and a closed 4 mm wall is 5853.097 mm³
(`tests/test_shell_builds.py`
`test_closed_filleted_box_is_a_valid_solid`). U4 does not
re-plan `ShapeFix_Solid.SolidFromShell`, the free-edge check, or
the cut wrapper.
U4's `_hollow_solid` edit does touch that code. The new maker
still returns into the closed path #2637 added:
`_solid_from_closed_shell` (the free-edge check, and the
degenerated-edge skip at `kenforma/export/_step/evaluator.py`) and
the cut try/except at lines 4146–4157. Phase 2 keeps both. It
does not delete the promotion, does not count a degenerated edge
as free, and does not put `_cut` back outside the
`FeatureBuildError` handler.

## Implementation plan (after approval)

Files, by seat ownership in `docs/team-plan.md`. This unit is
Kernel plus the dialog; the hollow and the viewport have to change
for the behaviours above to be true on screen.

- Kernel — `kenforma/part/__init__.py` `Part.shell`: accept
  `face_thickness` (face identifier → length), store SI values
  only when the map is non-empty (omit `{}` and `None`, as
  `openings` is omitted when empty). Refuse a non-positive
  override, an override that is also an opening, and a
  native-fillet G1-tangent chain with mixed thicknesses.
  `Part.shell` cannot see a tangent chain that is not a native
  fillet. `kenforma/geometry/_propagation.py`: define
  `_SHELL_CURVATURE_TOL_SI = 1e-9` beside the other `_*_TOL_SI`
  constants, and the shared curvature sentence. Openings stay
  `REMOVED`; overrides do not add names.
  `kenforma/geometry/rounding_select.py`: read the map the
  way `shell_opening_ids` reads openings.
- OCC — `kenforma/export/_step/evaluator.py` `_hollow_solid`. The maker is
  `BRepOffset_MakeOffset`: `Initialize` with the default inward
  offset, mode Skin, `Intersection=False`, `SelfInter=False`,
  join `GeomAbs_Arc`, `RemoveIntEdges=False`, tolerance 1e-3 mm,
  then `AddFace` for each opening, `SetOffsetOnFace` for each
  override, then `MakeThickSolid`. Those arguments reproduce
  today's `MakeThickSolidByJoin` BRep text on a uniform shell.
  Do not switch the join. `MakeThickSolidByJoin` has no per-face
  value. Drafted faces offset along their normals, which the 5°
  and 10° probes already show. Before the maker, keep
  `_refuse_if_shell_thicker_than_solid` (planar clearance, each
  face's own thickness) and run the convex-only per-face
  pre-check in row 5. Import `_SHELL_CURVATURE_TOL_SI` and
  convert it once to millimetres. A saddle refuses on its convex
  principal radius only. The viewport sentence about a
  half-extent wall is not permission for this path to return an
  unhollowed box. A tangent chain with mixed thicknesses is
  refused here, before the maker: after
  `BRepLib.EncodeRegularity(shape, 1e-6)`, an edge is G1 when
  `BRep_Tool.Continuity(edge, f1, f2)` is not `GeomAbs_C0`.
  `BRepFilletAPI` output already carries those flags. After the
  maker, keep the post-checks: `IsDone`, `Shape()` not null,
  `BRepCheck_Analyzer` valid, volume strictly between 0 and the
  original minus 1e-3 mm³ (`_refuse_if_shell_did_not_hollow`
  stays), and shell count 1 with openings or 2 when closed.
  After the new maker, the closed path still calls
  `_solid_from_closed_shell` and the cut try/except that #2637
  added (lines 4146–4157). Keep the free-edge check and the
  degenerated-edge skip at line 4287. Do not add a second
  `SolidFromShell` and do not remove the one that is there.
  Those post-checks stay
  and are not a substitute for the pre-check. Wall distances are
  1e-6 mm absolute, point-to-face, not `BRep_Tool.Tolerance`.
  The 1e-9 rad normal check is a separate tolerance. The
  curvature sentence comes from the formatter in
  `_propagation.py`.
- UI — `kenforma/ui/shell_dialog.py`, `shell_place.py`,
  `shell_emit.py`, `feature_edit.py` (`ShellEdit`,
  `_apply_shell_edit`): default thickness, per-face rows, openings
  list, including Add override. `kenforma/ui/mainwindow.py`:
  palette, the Shell toolbar button, Features ▸ Shell…, and
  Shell this face open the dialog on the shared modeless pick
  session from U1 (#2629). `PRIMARY_TOOLBAR` gains Shell as the
  12th verb (`kenforma/ui/primary_chrome.py`), with a stem that
  contains no space and an `action_attr` that starts with `_`.
  Build that edit on the #2602 base, so Shell is never a 13th
  entry while Undo and Redo are still in the tuple.
  `drawing_buckets` gives that row `toolbar_key='shell'`. Undo and
  Redo stay out of `PRIMARY_TOOLBAR` (#2602). Palette key `shell`
  stays. Blank Ctrl+K shortlist stays
  `extrude, hole, fillet, sketch, …`. Place and edit write through
  `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`
  in `kenforma/ui/editor.py` (#2635). `KenformaEditor.replace_span`
  is the one-edit wrapper. Never `KenformaEditor.setText`.
- GPU — `kenforma/ui/gl/compiler.py`:
  - G1. `_emit_draft` records each tilted plane (unit normal,
    offset, source face id) beside `_last_shell_seed`.
    `_emit_open_shell` emits the existing open inset box and
    intersects it with each plane shifted inward,
    `dot(p, n) - offset + t_face`. Exact for convex shapes. No
    second field evaluation.
  - G2. Planes and seed are valid only when nothing but drafts sits
    between the seed and the shell. Clear both wherever
    `_last_shell_seed` is cleared, including the reset near
    `compile`. Anything else goes to G5. The convex-radius record
    is separate from the seed and the planes. A G2 clear does not
    drop it (N1).
  - G3. Per-face thickness for the box seed, Z-cylinder caps, and
    drafted planes. Match override ids with `named_face_frame` by
    normal. A box gets a separate inset per side. A drafted plane
    gets its own `t_face`. The closed path uses the same plane form
    when the seed is known.
  - G4. The same convex rule as OCC row 5, on both the open and
    the closed path: raise when the convex radius ≤ the face
    thickness + `_SHELL_CURVATURE_TOL_SI` imported from
    `kenforma/geometry/_propagation.py` (N2). Do not write a
    metre literal of `1e-6`. A saddle refuses on its convex
    principal radius only. That covers a cylinder seed, a cone
    at its face minimum, and a convex fillet. A convex fillet
    between the seed and the shell still raises on the closed-onion
    fallback, because the radius record survives the G2 clear
    (N1). Only added primitives, and fillets on the convex side,
    count. Subtracted primitives and holes never raise. A
    concave fillet does not raise. The message is the shared
    formatter's sentence, including the face, and it says "is not
    less than". `load_part` / `_rebuild_shader` surface it to
    `_run`.
  - G5. An opening the planes cannot express falls back to the
    closed onion. The diagnostic is U3's
    `record_viewport_omit(feature_name)`, appending to
    `_viewport_omissions` (N3, internal). The same list is what
    `compile_part_field` copies onto `field._viewport_omissions`.
    Optionally (N4), the box half-extent path that returns the
    unhollowed body records that diagnostic too — not done in
    this slice (unreachable today behind thicker-than-solid).

Tests (behaviour, OCC markers on the solid tests):

- `tests/test_shell_builds.py` — per-face volume and wall distances;
  drafted open shell normals and thickness; curvature
  `FeatureBuildError`, including the r5 cylinder at 5.0 mm and at
  5.1 mm. The filleted-box tangent chain (20 mm box, r5 vertical
  fillets, top open, default 2 mm, one flat side 3 mm) raises
  `FeatureBuildError` and names the chain. #2637 already pins the
  closed filleted box in this file
  (`test_closed_filleted_box_is_a_valid_solid`,
  `test_all_twelve_edges_filleted_is_a_valid_solid`,
  `test_an_open_shell_raises`,
  `test_a_failed_cut_raises_feature_build_error`). U4 does not
  replace those tests. Class `TestTheNamesMatchTheSolid` is
  already `@pytest.mark.occ`. Uniform `open_box` and
  `shelled_block` keep their geometry hashes, and their sources
  stay byte-identical, with `face_thickness` absent.
- Plain `compile_part_field` (G6), in the shell viewport tests: the
  20 mm / 5° / `t = 1 mm` samples (wall at `0.5t`, cavity at
  `1.5t`, zero crossing at `t` within 1e-4 mm, and the sample that
  is wall only after the drafted inset); the 3 mm bottom override
  (wall at 2 mm, cavity at 4 mm); the closed r5 / 6 mm cylinder
  raise; the G5 fallback on `field._viewport_omissions`. A convex
  fillet past the G2 clear still raises. Optionally, the box
  half-extent path records that same diagnostic (N4).
- `tests/test_ui_shell_place.py`, `tests/test_ui_shell_emit.py` —
  plain.
- `tests/test_ui_shell_dialog` / `tests/test_ui_feature_edit_dialog.py`
  — dialog fields and Edit Feature.
- `tests/test_ui_draft_shell_wiring.py` — display; toolbar,
  palette, Features menu, Shell this face, viewport pick, Add
  override. One test asserts the curvature sentence reaches
  `_run` via `load_part` / `_rebuild_shader`, as an exact literal
  on the error panel and the status bar. One test asserts place
  and edit go through
  `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`
  (a one-edit call may use `KenformaEditor.replace_span`) and that
  Ctrl+Z restores the previous source in one step.
- `tests/test_primary_chrome.py` `TestPrimaryToolbarCap` — counts
  only `PRIMARY_TOOLBAR` and still passes at 12, with `shell` in
  that tuple.

`TARGETED_SUBSET` is not edited. `tests/test_primary_chrome.py` is
already on that list and is re-run because `PRIMARY_TOOLBAR`
changes. No schema version exists on feature params. The registry
this unit touches is palette key `shell`, the Shell toolbar item,
and `toolbar_key='shell'`.

Phase 2 (not this commit) stays gated on the U6 writer PR
(#2635) and on #2602. This rebase does not open that gate.
`[skip ci]` on implementation commits.
The final push may omit `[skip ci]`. There are no hosted jobs;
do not wait on runs. Report box proofs (plain tier head-vs-base,
`tests/test_helper_call_arity.py`, `-m occ` counts on the touched
OCC files, ruff 0.15.8). Screenshots of the dialog, a viewport
opening pick, and a drafted shelled body. Merge only by Lead.
