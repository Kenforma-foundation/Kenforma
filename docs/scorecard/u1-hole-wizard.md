# U1 Hole Wizard — phase 1 spec

Scorecard unit U1. Seats: Kernel (`part/` / hole chart), UI (dialog), Drawings (callout).
Phase 1 is this note only. UI APPROVES the UI half (review 5326091477). Drawings APPROVES item 7 at `69a9c408` (PR comment 5846828625). Kernel APPROVE WITH CHANGES at `267e2ef8` (issue comment 5846862327) is folded below, including an explicit OK on the eight ASME B18.2.8 clearance values. The ISO 273 table matches in all three fits. Lead has ruled on (a), (b), and (c). Lead confirms that U1 defines the one shared modeless pick session.

## Row closes when

Moves: Hole (wizard / thread callouts); Hole (Model depth cross-check, CADFS 15-op); Hole callouts from wizard

The three matrix cells are Partial today (SolidWorks / NX / Fusion are Yes on each). A cell moves to `shipped` only when every behaviour below is true in the app and the named test fails if that behaviour is removed. This unit extends `Part.hole`, Place hole, `HoleCallout`, and left-hand thread stamps. It does not add a second hole feature, a second callout class, or a second thread table.

1. **Hole Wizard is reachable.** Features ▸ Hole Wizard, the toolbar Hole button, the command palette (the existing `hole` command, also found by "wizard"), and the planar-face context menu open one dialog titled Hole Wizard. The face menu stays on the existing `place_hole` key. Shortcut stays Ctrl+Shift+H.
   - Test: `tests/test_ui_hole_wiring.py` (palette, toolbar, Features menu, and face-menu key still dispatch `_place_hole_on_face`) and `tests/test_ui_hole_dialog.py` (window title is Hole Wizard for place and for edit).

2. **ISO metric and ANSI inch are chosen in the dialog.** Standard is a control. ISO metric lists metric fastener sizes only. ANSI inch lists UNC/UNF sizes only. The size list is the data table for that standard, filtered to sizes the chart can resolve.
   - Test: `tests/test_ui_hole_dialog.py` builds the dialog, switches standard, and asserts the size combo equals `common_sizes(standard=...)`.

3. **Types and parameters.** Types stay simple, counterbore, countersink, and tapped. Parameters are size, fit class, and depth or through. A tapped hole shows the tap drill `Part.hole` will cut, taken from the existing `thread_spec` (not a typed-in diameter). Right / Left hand stays on tapped holes. Place and edit both title the window exactly `Hole Wizard`. In a millimetre file, a right-hand M8 tap shows the readout exactly `Tap drill 6.8 mm` (value plus unit; 6.8 is `thread_spec('M8').tap_drill_mm` shown to three decimal places with trailing zeros stripped).
   - Test: `tests/test_ui_hole_dialog.py` asserts those two literals exactly (`== 'Hole Wizard'` and `== 'Tap drill 6.8 mm'`). Through hides depth. A blind accept with an empty depth is refused. Left is offered only for tapped.

4. **Fit class selects the clearance.** ISO accepts fine, medium, and coarse. ANSI accepts close, normal, and loose. `fit` is normalised the same way as `kind`. A name from the other standard, or any other token, raises `ValueError` that names the size's standard and its three classes. There is no silent cross-mapping. An explicit `fit=` on a tapped hole raises, the same way `hand=` does on a hole that is not tapped. A tapped hole still stamps today's default `hole_fit` (`medium` on an ISO tap) so its hash does not move. A Quantity `size=` accepts only an omitted fit or `fit='custom'`. `fit='custom'` on a chart size raises. `hole_chart_note` takes `fit`. The bore that moves is the clearance on simple, counterbore, and countersink holes. The countersink cone depth moves with that bore. A tapped bore does not change. Fit is not part of the auto-name (`{prefix}_{size_token}` plus the counter). `feature_edit._HOLE_PREFIX` stays as it is. No new param key is added; `hole_fit` is the stamp that already exists. An omitted fit on an unchanged row stamps today's `hole_fit` and keeps that feature's hash byte-identical. An omitted fit is the standard class: medium for ISO, normal for ANSI, and that normal is the ASME B18.2.8 minimum, including the eight corrected sizes. There is no `fit='legacy'`.
   - Test: `tests/test_hole.py` checks every row of the tables below. `tests/test_part_hole.py` builds an M8 coarse hole, a 1/2 normal hole at 0.562 in, and a hole `fit` cannot ignore: 1/2 loose at 0.609 in, or #10 close at 0.206 in. A 1/2 close hole is 0.531 in, which is today's normal, so that assert cannot catch a regression that drops `fit`. These three `#10-24` countersink tests each pin the bore at 0.221 in: `tests/test_hole.py::TestHoleSpec::test_un_countersink_is_82_degrees`, `tests/test_gl_countersink_cone.py` `test_un_82_degree_uses_the_shallower_taper`, and `tests/test_countersink_step_cone.py` `test_un_82_degree_uses_the_shallower_taper`. An M8 medium hole followed by an M8 coarse hole is named `Hole_M81` and `Hole_M82`. An omitted fit on an M8 hole and on a 1/4-20 hole stamps `medium` and `normal`, and those hashes match today's. `fit='legacy'` raises.

5. **Points on the picked planar face.** The wizard requires a planar face (the selection or the face-menu target). The user places one or more points on that face. Each point is written as its own `part.hole(..., center=(u, v))` with the same kind, size, depth or through, and hand. `center=` is in the file's length unit. `fit=` is written only when it is not the omitted-fit class (medium for ISO, normal for ANSI). A default fit omits `fit=`. That default cuts the published normal or medium, including the eight corrected sizes. Edit of a call that had no `fit=` reopens as that default and, if the user leaves the fit alone, does not insert `fit=`. A typed point in the dialog adds a centre. A click on that face while the wizard is open adds the face-plane coordinates of the click. One point at the face origin remains a valid placement. A click that is not on that planar face adds no point and sets the status line to exactly `Hole Wizard places points on the selected planar face.`
   - Test: `tests/test_ui_hole_emit.py` — two centres produce two `part.hole` calls whose `center=` magnitudes are in the file unit. A coarse ISO hole writes `fit='coarse'`. A medium ISO hole and a normal ANSI hole omit `fit=`. An edit of a call with no `fit=` still omits it. `tests/test_ui_hole_dialog.py` — adding a point appends it, and a refused click asserts that status literal and an unchanged point list. A non-XY face test clicks a world point on a side face or an offset face, re-runs, and finds the hole axis through that world point within 1e-6 m. That is the frame and sign check against `Part.hole(center=)`.

6. **The feature is what `HoleCallout` already reads.** `Part.hole` still composes `cut_extrude` (simple, counterbore, countersink) or `thread_hole` (tapped) and stamps `hole_kind`, `hole_size`, `hole_standard`, `hole_fit`, diameters, depth, thread, and `thread_hand`. No new feature kind, no new param key, and no new annotation class. The nX rule reads those stamps and does not create or rename features. Left-hand taps still letter LH.
   - Test: existing `tests/test_part_hole.py`, `tests/test_drawing_annotation_hole_callout.py`, and the LH hole tests stay green. A new case in `tests/test_drawing_annotation_hole_callout.py` formats a coarse simple hole and a left-hand tap from the feature params.

7. **Drawings call out wizard holes as one nX `HoleCallout`.** Suggest dimensions (`autodim_drawing`) groups wizard holes that share kind, size, fit, thread, hand, and depth and that show as circles in the same view. The group is one `HoleCallout(count=N)`, leadered to one representative hole (the alphabetically first feature name). `count=4` renders the existing `format_hole_callout` prefix (`4×`). The text is that formatter: thread designation for a tap, the counterbore symbol for a counterbore, the countersink symbol for a countersink, and depth or THRU. A left-hand tap includes LH and does not group with a right-hand tap. A plain `cut_extrude` circle does not gain a hole callout. Mark-as and a hand-written `HoleCallout.of` keep working.
   - **No diametral dimension on a called-out bore.** A bore that receives this callout, including one that already has a hand-written or Mark-as `HoleCallout`, gets no `DiametralDimension` from `diametral_rule`. Position dims stay.
   - **Entry-face view.** The callout goes on the principal view looking into the entry face (look direction opposite that face's outward normal; Z-up, so a hole entering the top face lands on `top`). A view where the bore circle is hidden is not a candidate. If this PR can't reach real hidden-line (HLR) visibility, the rule is geometric. A principal view is a hole-callout candidate only if it looks along `hole_axis` from the entry side (blind holes), or from either side (through holes). Section and Detail views are never candidates. `hole_axis` is not a new param: it is the catalog cylinder axis signed by the feature's plane and cut direction, and that direction is part of the group key. When top and bottom both show the circle, `top` wins for a top-face entry. A through hole takes the bottom view when top is not on the sheet. A blind hole entering the top face never takes the bottom view. An HLR version is a later unit. There is no `hole_hidden_views` param.
   - **Already called out.** A feature that already has a hand-written or Mark-as `HoleCallout` with `count=1` is left out of the automatic group; the other members of that group still call out. A hand-written `HoleCallout` with `count=N` (N greater than 1) on any member of an identical group suppresses the automatic callout for the whole group. A 4X written on the second feature does not leave an automatic 3X on the other three.
   - **Position dims for several `part.hole` features.** Four collinear wizard holes still produce position dims. `baseline_rule` reads `catalog.hole_patterns`, and pattern detection in `kenforma/drawing/autodim/_catalog.py` must include those holes when each bore is its own `CylindricalFeature`. The nX rule does not affect kernel naming. Drawings owns the edit to `_catalog.py`. Kernel owns the size data.
   - Test: `tests/test_drawing_autodim_hole_wizard.py`. A 4-point placement of identical holes yields one callout with `count=4`, not four callouts. That run emits no `DiametralDimension` for those bores and still emits a position dim. A top/bottom pair puts the callout on `top` when the holes enter the top face. On a real Part, a blind hole entering the top face gets the top view only, never the bottom, and a through hole takes the top view, or the bottom view when top is not on the sheet. A feature that already has `HoleCallout.of` or a Mark-as hole callout with `count=1` is absent from the automatic group. A hand-written `count=4` on the second of four identical holes suppresses the automatic callout for the whole group, so there is no automatic 3X. One hole of each wizard type still checks thread designation, counterbore and countersink symbols, and depth. A plain circle still gets a diametral dim and no hole callout.

8. **Edit definition reopens the wizard, and the dialog gains `fit`.** Edit Feature on a hole opens Hole Wizard on that call's type, size, standard, fit, depth or through, hand, and centre. `HoleEdit` stores `fit`. A computed `fit=` is refused, the same as the other computed arguments. Switching standard (M8 to 1/4-20, or the reverse) or changing the kind to tapped resets or drops `fit=`, so the rewrite never writes an invalid pair. Leaving the fit alone does not insert `fit=` on a call that had none. Accept rewrites that one `part.hole` call. It does not add extra points.
   - Test: the hole-edit tests round-trip `fit` and `center`, refuse a computed `fit=`, and show that a standard switch or a change to tapped does not keep a fit from the other standard. `tests/test_ui_hole_dialog.py` opens an edit with `fit` filled in.

9. **Tables live in data, and the test walks every row.** Clearance diameters, counterbore diameters and depths, and the size lists live in one pure-data module (stdlib only). `kenforma/hole.py` is the lookup `Part.hole` and the dialog call. The dialog does not embed those diameters. `hole_chart_note` takes `fit`. Countersink angle stays 90° (ISO) and 82° (ANSI). Countersink diameter stays the existing ~2× nominal rule. Lead ruled that the module is `kenforma/hole_data.py`, top-level next to `hole.py`, and Kernel owns it. Importing it, from this repo root, loads only `kenforma` and `kenforma.hole_data`. Every other new top-level module is in the stdlib, and `hole_data.__file__` is this checkout's file. It must not import `kenforma.part`, `kenforma.geometry`, `kenforma.ui`, `kenforma.hole`, OCC, or numpy. `hole.py` keeps its single `kenforma.thread` import. `part/_hole.py` keeps the lazy import. The comment on the millimetre clearance dict stops calling those values inches. `HoleSpec.fit` documents fine, medium, coarse, close, normal, loose, and `custom`.
   - Test: `tests/test_hole.py` asserts `hole_spec` against every row of the tables below. The dialog chart note for ISO coarse and ANSI close shows that row's diameter. An import-time guard asserts that importing `kenforma.hole_data` never imports `kenforma.part` or `kenforma.geometry`.

10. **Regenerate every example, drawing, and fixture whose geometry changes.** Existing files' hole geometry changes on re-run. Andrew knows. Kernel measured fallout on main `52521a08` as 0 of 46 examples, 0 drawings, and 0 STEP, hash, or golden fixtures. Phase 2 repeats that search: calls to `part.hole` / `hole_spec`, plus a grep for the old decimals 0.1495, 0.177, 0.196, 0.531, 0.656, 0.781, 0.906, and 1.063 and their millimetre and SI equivalents. Any example, drawing, or fixture diff that appears is regenerated and listed under `Geometry files regenerated:`. An unlisted diff is a blocker. If the search is still empty, the line is `Geometry files regenerated: none` and it names the search. The three `#10-24` countersink tests are pins, not regenerated fixtures. The release note stays, including the `fit='close'` migration line.

### Published values

Kernel OK'd these clearances at `267e2ef8`. The model cuts the tabulated minimum, not a tolerance band. The data test asserts every row. #4 and #5 are optional and are not required.

**ISO 273:1979** (primary PDF read by Kernel; confirmed 2024). Fine / medium / coarse, informational H12 / H13 / H14. Millimetres. Medium already matches main. All 15 keys in today's `_ISO_CLEARANCE_MM`:

| Size | Fine | Medium | Coarse |
|---|---:|---:|---:|
| M3 | 3.2 | 3.4 | 3.6 |
| M4 | 4.3 | 4.5 | 4.8 |
| M5 | 5.3 | 5.5 | 5.8 |
| M6 | 6.4 | 6.6 | 7 |
| M8 | 8.4 | 9 | 10 |
| M10 | 10.5 | 11 | 12 |
| M12 | 13 | 13.5 | 14.5 |
| M14 | 15 | 15.5 | 16.5 |
| M16 | 17 | 17.5 | 18.5 |
| M18 | 19 | 20 | 21 |
| M20 | 21 | 22 | 24 |
| M22 | 23 | 24 | 26 |
| M24 | 25 | 26 | 28 |
| M27 | 28 | 30 | 32 |
| M30 | 31 | 33 | 35 |

**ISO 261:1998** first-choice coarse pitches stay in `kenforma/thread.py`: M6×1, M8×1.25, M10×1.5. Tap drill stays `thread_spec` (75% engagement). The M8 coarse tap drill equals `thread_spec('M8').tap_drill_mm`. This unit does not add a second pitch table.

**ASME B18.2.8-1999** Table 2, close / normal / loose, minimum hole diameter, inches. Kernel checked every value. A star marks a normal that differs from main. Pitch does not change the clearance.

| Size | Close | Normal | Loose | Main today |
|---|---:|---:|---:|---:|
| #6 | 0.154 | 0.170 | 0.185 | 0.1495 |
| #8 | 0.180 | 0.196 | 0.213 | 0.177 |
| #10 | 0.206 | 0.221 | 0.238 | 0.196 |
| 1/4 | 0.266 | 0.281 | 0.297 | 0.281 |
| 5/16 | 0.328 | 0.344 | 0.359 | 0.344 |
| 3/8 | 0.391 | 0.406 | 0.422 | 0.406 |
| 7/16 | 0.453 | 0.469 | 0.484 | 0.469 |
| 1/2 | 0.531 | 0.562 | 0.609 | 0.531 |
| 5/8 | 0.656 | 0.688 | 0.734 | 0.656 |
| 3/4 | 0.781 | 0.812 | 0.906 | 0.781 |
| 7/8 | 0.906 | 0.938 | 1.031 | 0.906 |
| 1 | 1.031 | 1.094 | 1.156 | 1.063 |

The eight starred normals are the correction Kernel OK'd: #6, #8, #10, 1/2, 5/8, 3/4, 7/8, and 1. Old 1/2, 5/8, 3/4, and 7/8 equal the B18.2.8 close minima. Old #6, #8, #10, and 1 match no table Kernel found.

**Legacy, not B18.2.8.** #12 (0.221 in) and 9/16 (0.594 in) are absent from the standard, not merely absent from the rows cited above. Every inch source Kernel read runs #0 through #10, then 1/4 upward. In the data module their normal value is marked `kenforma legacy, no B18.2.8 row`. `fit='close'` and `fit='loose'` raise for them. Neither is in `UN_SIZES`, so the dialog does not list them.

**ASME B18.3** socket-head counterbore, inch, stays: 1/4 is 0.438 in by 0.281 in. Metric counterbore stays the ISO 4762 chart: M8 is 14.0 mm by 8.6 mm.

**UNC / UNF (ASME B1.1).** 1/4-20 and 1/4-28. Tap drill equals `thread_spec` (1/4-20 is the module's documented ~0.201 in).

## Release note

Re-running an existing part changes the hole diameter for eight ANSI normal sizes. The chart now cuts the ASME B18.2.8 normal minimum. A #10 normal hole that was 0.196 in becomes 0.221 in. The same correction applies to #6 (0.1495 in to 0.170 in), #8 (0.177 in to 0.196 in), 1/2 (0.531 in to 0.562 in), 5/8 (0.656 in to 0.688 in), 3/4 (0.781 in to 0.812 in), 7/8 (0.906 in to 0.938 in), and 1 in (1.063 in to 1.094 in). 1/4, 5/16, 3/8, and 7/16 stay the same. A file that is not re-run keeps the geometry it already has.

That move is the bore of simple, counterbore, and countersink holes. The countersink cone depth moves with the bore. A `#10-24` countersink bore goes from 0.196 in to 0.221 in, and its cone depth from 0.1058 in to 0.0915 in. These three tests pin that bore at 0.221 in: `tests/test_hole.py::TestHoleSpec::test_un_countersink_is_82_degrees`, `tests/test_gl_countersink_cone.py` `test_un_82_degree_uses_the_shallower_taper`, and `tests/test_countersink_step_cone.py` `test_un_82_degree_uses_the_shallower_taper`. Tapped geometry is unchanged; the hash moves. On `#6-32`, `#8-32`, `#10-24`, `#10-32`, `1/2-13`, `5/8-11`, `3/4-10`, `7/8-9`, and `1-8`, the tap drill and the cut stay the same, and the recorded clearance diameter changes to the new normal (`#10-24` stamps `hole_clearance_si` of 0.221 in), so `part_geometry_hash` moves. The `fit='close'` migration on 1/2, 5/8, 3/4, and 7/8 restores that old diameter (`1/2-13` `fit='close'` is 0.531 in) and the solid, and the hash still moves because `hole_fit` changes from `normal` to `close`. An M8 hole, tapped or simple, keeps its hash. There is no `fit='legacy'`. To keep the previous diameter, write `fit='close'` on 1/2, 5/8, 3/4, and 7/8 (close is the old normal on those four). For #6, #8, #10, and 1 in, a custom Quantity `size=` is how a simple hole gets the old diameter back. This note stays in the PR body. Existing files change on re-run. Any example, drawing, or fixture diff is regenerated and listed; an unlisted diff is a blocker.

Follow-up, not this PR: UN counterbore diameters for #6, #8, and #10, and ISO M8 and M10, disagree with ASME B18.3 and DIN 974-1. Those values stay. A countersink deeper than the slab still has no warning, and the 2× major countersink diameter has not been checked against ISO 15065 or ASME B18.6.3.

## Lead ruling

**(a) Where `hole_data` lives.** `kenforma/hole_data.py` is top-level next to `hole.py`, and Kernel owns it. Importing `kenforma.part` costs about 609 ms and 49 kenforma modules, against about 16 ms and 3 modules for `kenforma.hole`. `geometry/` costs about 302 ms and 30 modules. A planned import-time guard test asserts that importing `kenforma.hole_data` never imports `kenforma.part` or `kenforma.geometry`.

**(b) What an omitted `fit` does on the eight corrected sizes.** The default changes to the standard size. There is no `fit='legacy'` option. The release note and the PR body carry the `fit='close'` migration line and name the three pinned `#10-24` countersink tests. Existing files' hole geometry changes on re-run, and Andrew knows. If any example, drawing, or fixture diff appears in phase 2, it gets regenerated and listed. An unlisted diff is a blocker.

**(c) Who owns the edit to `kenforma/drawing/autodim/_catalog.py`.** Drawings owns `_catalog.py`. Kernel owns the size data. The PR body's `Shared registry touched:` line says so. The nX rule does not create or rename features.

### Out of scope

Spotface and taper stay callout kinds only. No cosmetic helix, no Toolbox fastener, no new countersink-diameter standard, no second palette command.

## Survey (what already ships)

| Piece | Where | What it does | Gap against the rows |
|---|---|---|---|
| `Part.hole` | `kenforma/part/_hole.py` | simple / tapped / counterbore / countersink. Composes `cut_extrude` or `thread_hole`. Stamps `hole_kind`, `hole_fit` (always `medium` or `normal`), diameters, depth, `thread_hand`. | No `fit=` argument. One centre. |
| Size chart | `kenforma/hole.py` | Python dicts. ISO 273 medium only. One UN series labeled normal. Counterbore ISO 4762 / ASME B18.3. Countersink ~2× at 90°/82°. | Not a data module. One fit class. Several UN "normal" values are not B18.2.8 normal minima (table above). |
| Threads | `kenforma/thread.py` | ISO 261 pitches, ASME B1.1 UNC/UNF, tap drill at 75% engagement, left/right hand. | Reuse. Do not copy the table into the dialog or into `hole_data`. |
| Place hole dialog | `kenforma/ui/hole_dialog.py`, `hole_place.py`, `hole_emit.py` | Kind, size, through, depth, hand. Writes one `part.hole` at `center=(0, 0)` unless a caller sets `center`. | No standard control, no fit class, no tap-drill readout, no point list. Title is "Place hole". |
| Reachability | `kenforma/ui/mainwindow.py` (`_hole_action`, Ctrl+Shift+H), `primary_chrome.py` (toolbar key `hole`, palette `CommandSpec('hole')`), `context_menu.py` (`KEY_PLACE_HOLE`, "Place hole…") | Toolbar, palette, Features menu, face menu. | Labels say Hole / Place hole, not Hole Wizard. Same command is the one to retitle. |
| Edit definition | `kenforma/ui/feature_edit.py` `HoleEdit` | Reopens `HoleDialog` and rewrites the `part.hole` call. | Does not round-trip fit or the centre. |
| `HoleCallout` | `kenforma/drawing/annotation/hole_callout.py` | `format_hole_callout` / `HoleCallout.of` read the stamps: thread designation, LH, THRU or depth, counterbore and countersink symbols. | Drawn only when the `.kendraw` or Mark-as asks. |
| Autodim | `kenforma/drawing/autodim/_rules.py`, `_layout.py`, `_catalog.py` | Diametral, linear, baseline, and hole-pattern position dims. Suggest dimensions runs this. `diametral_rule` emits one diametral per cylinder group. `_identify_hole_patterns` only walks a `CylindricalFeature` with `count >= 2`. `_pick_view_for_axis` returns the first parallel view. | No `HoleCallout` intent. A called-out bore would also keep its diametral dim. Patterns of several count-1 `part.hole` features are invisible to `baseline_rule`. |

Matrix text this spec is closing:

- Features table: "Partial — `Part.hole` + Place hole (#645) + `HoleCallout` (#650) + LH `thread_hand` (#1216/#1217/#1215) + Mark-as hole callout (#1325); not a SW Hole Wizard clone".
- CADFS 15-op row `Hole`: "Partial (helpers + LH stamp ≠ wizard)".
- Document table: "Partial — `HoleCallout` + Mark-as hole callout (#1325) + D7 sheet consume …; not SW wizard parity".

## Implementation plan (after approval)

Kernel

- Add `kenforma/hole_data.py` next to `hole.py` (Kernel owns it) with every ISO 273 row and every ASME B18.2.8 row above, the existing counterbore charts, and the size lists. #12 and 9/16 keep today's normal, marked legacy, and refuse close and loose. Stdlib only. An import-time guard asserts that importing `kenforma.hole_data` never imports `kenforma.part` or `kenforma.geometry`.
- `hole_spec` and `Part.hole` gain `fit=` with the validation in item 4. No new param key. Fit stays out of the auto-name. Geometry stays `cut_extrude` / `thread_hole`. No `fit='legacy'`.
- The eight starred normal diameters are the omitted-fit default. `fit='close'` is the migration for 1/2, 5/8, 3/4, and 7/8.
- Fix the comment that calls the millimetre dict inches, and list all six fit classes plus `custom` on `HoleSpec.fit`.
- Pin the `#10-24` countersink bore at 0.221 in in all three tests named in the release note. If any example, drawing, or fixture diff appears, regenerate it and list it. An unlisted diff is a blocker. The release note stays.

UI

- Extend `HoleDialog` / `HolePlacement` / `HoleEdit` with standard, fit, tap-drill readout, and a point list. Window title is exactly `Hole Wizard` for place and edit. Place and edit share the form.
- `hole_emit.call_text` writes one call per point, `center=` in the file's length unit, and `fit=` only when it is not medium (ISO) or normal (ANSI).
- The wizard is the first user of the pick session below. It stays modeless.
- Every source write from place or edit goes through `KenformaEditor.replace_spans(edits, *, label, source_undo=None)` (U6 #2635 adds it in `kenforma/ui/editor.py`). `replace_span` is the one-edit wrapper. One commit is one undo step, including several `part.hole` calls. `KenformaEditor.setText` is not used. `setText` stays for other callers. Ctrl+Z restores the pre-commit text.
- Retitle the existing command: Features menu, palette label (`CommandSpec` key stays `hole`, add a `wizard` search stem), toolbar tooltip, face-menu label. Do not add a second action.

## Pick session

U1, U3 (Fillet), and U4 (Shell) share one modeless pick session. Lead confirms that U1 defines it. U3 and U4 call this API and do not start a second picker. The module is `kenforma/ui/pick_session.py`. One session is installed at a time, so exactly one dialog receives viewport clicks.

```python
def start(owner, *, pick_filter, on_preview, on_commit) -> None:
    """Install owner as the only pick session.

    pick_filter(hit) -> str | None
        None accepts the hit. A string refuses it.
    on_preview(hit) -> None
        Called only for an accepted hit. Does not write source.
    on_commit() -> None
        The owner's write. Runs inside commit().
    """

def offer_pick(hit) -> None:
    """Viewport entry. A refused hit does not call on_preview and does
    not change the dialog. The status line shows the filter string."""

def commit() -> None:
    """Call on_commit once, then end the session."""

def cancel() -> None:
    """Esc or Cancel. Write nothing. End the session."""

def close_for_run() -> None:
    """Run while the dialog is open. Close it. Write nothing."""
```

- `start` while another owner is live closes that dialog by `cancel` (no source write), then installs the new owner.
- The dialog stays modeless: `show()`, not `exec()`, so the viewport still takes clicks.
- Hole Wizard's filter accepts a point on the planar face the wizard was opened on. Anything else, including an edge, returns exactly `Hole Wizard places points on the selected planar face.`
- `on_commit` performs one `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`. `replace_span` is the one-edit wrapper. That write is one undo step, leaves the buffer modified, and does not clear the undo stack. U6 implements it. U1 does not add a second replace helper.
- Tests: `tests/test_ui_pick_session.py` (second start cancels the first with the buffer unchanged; Esc and `close_for_run` write nothing; a refused hit leaves the point list unchanged and sets the status literal). `tests/test_ui_hole_emit.py` asserts one undo restores the pre-commit source.

Drawings (Lead ruling, 2026-09-26: one nX `HoleCallout`; no diametral dimension on a called-out bore)

- Add a hole-callout rule beside the existing autodim rules and call it from `autodim_drawing`. Group wizard holes that share kind, size, fit, thread, hand, and depth and show as visible circles in the same view into one `HoleCallout.of(..., count=N)` on the representative (alphabetically first feature name). Text stays `format_hole_callout`.
- Place that callout on the principal view looking into the entry face. A view where the bore circle is hidden is not a candidate. If this PR can't reach real hidden-line (HLR) visibility, the rule is geometric. A principal view is a hole-callout candidate only if it looks along `hole_axis` from the entry side (blind holes), or from either side (through holes). Section and Detail views are never candidates. `hole_axis` is the catalog cylinder axis signed by the feature's plane and cut direction, and that direction is part of the group key. Top/bottom with entry on the top face selects `top`. A through hole takes the bottom view when top is not on the sheet. An HLR version is a later unit. There is no `hole_hidden_views` param.
- `diametral_rule` emits no `DiametralDimension` for a bore that has this callout or an existing hand-written / Mark-as `HoleCallout`. Position dims stay.
- Skip a feature that already has a hand-written or Mark-as `HoleCallout` with `count=1`. A hand-written `count=N` (N greater than 1) on any member of an identical group suppresses the automatic callout for the whole group.
- Drawings owns the edit to `kenforma/drawing/autodim/_catalog.py`: extend pattern detection so several `part.hole` bores still fill `catalog.hole_patterns` when they are separate `CylindricalFeature`s. `baseline_rule` is unchanged in what it reads. Kernel owns the size data. The nX rule does not create or rename features.

Tests

- Extend `tests/test_hole.py`, `tests/test_part_hole.py`, `tests/test_ui_hole_dialog.py`, `tests/test_ui_hole_emit.py`, `tests/test_ui_hole_wiring.py`, `tests/test_drawing_annotation_hole_callout.py`.
- Add `tests/test_drawing_autodim_hole_wizard.py` and `tests/test_ui_pick_session.py`.
- Behaviour checks against every table row. Pin the `#10-24` countersink bore at 0.221 in in all three tests named in the release note. No source-text pins. An import-time guard asserts that importing `kenforma.hole_data` never imports `kenforma.part` or `kenforma.geometry`.
- `tests/test_helper_call_arity.py` if `Part.hole` or `hole_spec` gain a parameter.
- OCC tests are not the target. If a touched OCC file's count moves, report head versus base. The plain tier is `pytest tests -n 4 -m "not occ and not gpu and not display and not latex"`. The geometric top/bottom cases run on a real Part and are `-m occ` because they build the solid. They do not read hidden-line data. An HLR version is a later unit.
- Phase 2 CI: there are no hosted jobs. The final push may omit `[skip ci]`. Do not wait on GitHub runs. Report the box proofs (plain tier head versus base with head-only failure ids, `tests/test_helper_call_arity.py`, `-m occ` counts for touched occ files, ruff 0.15.8). Merge only by Lead.

Shared registry (planned)

- Shared registry touched: Drawings owns `kenforma/drawing/autodim/_catalog.py`. Kernel owns the size data in `kenforma/hole_data.py`.
- `CommandSpec` label and search stems, toolbar tooltip, and the face-menu label for the existing hole command. Keys `hole` and `place_hole` stay.
- New shared UI API: `kenforma/ui/pick_session.py` (`start`, `offer_pick`, `commit`, `cancel`, `close_for_run`) and `KenformaEditor.replace_spans(edits, *, label, source_undo=None)` implemented by U6, with `replace_span` as the one-edit wrapper.
- `TARGETED_SUBSET`: no addition planned. New tests stay under `tests/` and `kenforma/` and do not read docs.
- Schema versions: none. Hole parameters are source keywords on `part.hole`, not a stored schema.

User-visible change (planned): Hole Wizard on the toolbar, in the command palette, and on the face menu; ISO or ANSI, fit class, and points on the face; Suggest dimensions writes one nX hole callout per identical group on the entry-face view, with no diametral dimension on those bores.

Hardware quick run: pending until phase 2 has a UI build to exercise.
