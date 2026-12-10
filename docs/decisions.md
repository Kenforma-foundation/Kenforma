# Kenforma Decision Log

One entry per decision that constrains later work: standards, policy, API
contracts, team structure, anything that spends money. Not a changelog — a
feature shipping is not a decision. If a later seat would need to ask "why is it
like this?", the answer belongs here.

Newest first.

## How to add an entry

Copy the template. Keep it short: the decision itself in a sentence or two, and
a pointer to where the reasoning lives. Do not restate the reasoning here — the
design doc or commit already carries it, and two copies drift.

```markdown
### YYYY-MM-DD — One-line statement of the decision

**Decided by:** who actually made the call
**Status:** Active | Superseded by <entry> | Revisited YYYY-MM-DD
**Pointer:** `docs/…`, commit `abc1234`, or both

What was decided, in a sentence or two. What it rules out, if that is the
useful part. One line on the consequence a later seat has to live with.
```

Rules:

- **Dated by when it was decided**, not when it shipped. Where the date is not
  recorded anywhere, use the commit date of the artifact that settled it and say
  so.
- **Named decider.** Andrew decides standards, ITAR policy, UX, and anything
  that spends money (`docs/team-plan.md` §4.4). Seats decide inside their own
  directories. The coordinator decides cross-seat design calls.
- **Never delete an entry.** A reversed decision gets `Status: Superseded by`
  and a new entry above it. The old one stays.
- The planner seat (P) owns this file and collects open questions for Andrew.

---

## Entries

### 2026-10-13 — Micro-turbojet diffuser is a radial r–θ vaned row

**Decided by:** Andrew, 2026-10-13
**Status:** Active
**Pointer:** `examples/micro_turbojet/micro_turbojet_diffuser.kenforma`; PR #3410

The design notes named the diffuser only as vaned. Andrew: follow the design docs, and default to radial if they are silent. The shipped row is a two-guide loft on `offset_plane(XY, z)` with the chord in the disk, not an axial θ–z stator.

### 2026-09-30 — Vendor DWG is LibreDWG (`dxf2dwg`) only; no ODA fallback

**Decided by:** Andrew, 2026-09-30 08:54 CT
**Status:** Active
**Pointer:** `kenforma/export/dwg_converter.py`; PR #2882

DWG export writes R2013 DXF then runs the user-installed LibreDWG CLI (`dxf2dwg`). There is no ODA File Converter fallback. `KENFORMA_DWG_CONVERTER` is a path override for that LibreDWG executable, not a second converter. Neither binary is bundled, linked, or downloaded. Linking LibreDWG / libdxfrw / the ODA SDK / RealDWG stays out. `Drawing.export(..., backend='dwg')` still raises and names `kf1dwg` plus this path.

### 2026-09-29 — U12 phase 2: R2013 ellipse/spline entities; vendor DWG stays the converter

**Decided by:** Drawings seat (G16), following the #2632 / `docs/sc-u12-dxf.md` preference
**Status:** Active for R2013 ellipse/spline. Vendor-DWG backend superseded by the 2026-09-30 LibreDWG-only entry.
**Pointer:** `docs/sc-u12-dxf.md` checks 1, 23–27; Andrew's D6 Q2 option (3)

R2013 (`backend='dxf2013'`) emits native `ELLIPSE` and `SPLINE` when HLR names those curves. R12 (`backend='dxf'`) and KF1DWG still draw the samples, so existing R12 fixture bytes do not move. A hyperbola or parabola stays unnamed — nothing is fitted to an ellipse.

Vendor DWG is the optional LibreDWG subprocess (`export_drawing_to_dwg`). There is no ODA fallback (Andrew, 2026-09-30). `Drawing.export(..., backend='dwg')` still raises and names `kf1dwg` plus the external converter. No LibreDWG/libdxfrw/ODA SDK/RealDWG link is added.

### 2026-09-29 — Public `BooleanBuildError` for imported-operand boolean failures

**Decided by:** Andrew, 2026-09-29 (approved 10:44 CT)
**Status:** Active
**Pointer:** `kenforma/export/_step/errors.py` (`BooleanBuildError`), `docs/how-the-kernel-works.md`

A Union, Difference, or Intersection that names an imported (S1) body and fails (BOPAlgo error, `BRepCheck`-invalid result, or no solid) raises `BooleanBuildError`, a subclass of `FeatureBuildError`. Attributes `op`, `operands`, and `reason` (`tangent` / `coplanar` / `invalid_result` / `empty_result`) are the contract. `tangent` / `coplanar` are a bounded-contact heuristic applied only to `empty_result`; `invalid_result` is kept when the Build or an operand fails `BRepCheck`. Export writes no STEP. Native booleans stay on `FeatureBuildError`. One `SetFuzzyValue(1e-6 mm)` retry is allowed before the raise (it rarely rescues a real mismatch); a valid solid from that retry is kept and the export warns. There is no `kenforma.part.BooleanBuildError`. (#3450 extended the 15a/b Difference path to Union and Intersection.)

### 2026-09-29 — Default mate solve is `auto`: sparse at 256+ supported kinds

**Decided by:** Lead 2, #2903 (comments 5900885908 / 5900907711), after Kernel K1–K3 and KR-A/KR-B B1
**Status:** Active
**Pointer:** `kenforma/assembly/solver.py`; PR #2903; `docs/phase-g1-sparse-mate-solver-design.md`

`solve_assembly` and `Assembly.solve` default to `backend='auto'`. Below `_SPARSE_AUTO_MIN_MATES` (256) that is dense L-BFGS-B. At or above 256, and only when every mate kind is one the sparse Jacobian implements (FIXED, COINCIDENT, OFFSET, ALIGNED, CONCENTRIC, ANGLE, PARALLEL, PERPENDICULAR, HINGE, MIDPLANE, TANGENT), it is sparse LM. An explicit `dense` / `numpy` / `sparse` / `osqp` is left alone. A sparse-build error on the auto path falls back to dense and records the reason on `MateSolveResult.message` (and warns once per assembly key; the once-set is a bounded LRU, resettable in tests). On under-constrained models the contract is residual and `converged` parity; poses may differ along free DOF. `numpy` is the escape hatch that stays L-BFGS-B at every size. 256 is fixture safety (above every current fixture; 28 mates today), not a measured crossover — that bench is #2906.

### 2026-09-29 — S1 import face names are versioned (`s1_naming` v1 / v2)

**Decided by:** Andrew, #2869 (round 1; supersedes a plain accept of the clustered rename). Round 3 granted by Andrew via Lead 2 after Kernel RC 5897807584.
**Status:** Active
**Pointer:** `docs/phase-s1-step-import-outline.md` §2; `kenforma/geometry/step_import.py`; `kenforma/ui/import_emit.py`; PR #2869

Unstamped import nodes, and `import_step(..., s1_naming=None)`, are v1 and keep the old exact `(area, cx, cy, cz)` sort — the same `Imported.*` refs as main. Documents re-run the call on open, so the API default must not stamp v2 (Kernel 5897807584). New-import writers emit `s1_naming=2` (`S1_NAMING_CURRENT`). v2 is clustered ranks (area rel 1e-6, per-axis centroid 1e-6 × bbox diagonal, cluster-ranked tie-break) then exact measured floats; no explorer-index fallback; only bit-identical faces still tie. Unknown versions raise. No rename map. The version is out of the part hash: no pin move, no `GEOMETRY_HASH_VERSION` bump. A v1 file must not be silently restamped. Imported-part hashes still include face identifiers. Kernel follow-ups live in #2895.

### 2026-09-29 — Part.set_pose is a method, not a feature; pose is not geometry

**Decided by:** Lead 2 (ruling 2026-09-27 on #2772); G19 records it here
**Status:** Active
**Sign-off:** Kernel, GPU, OCC, Drawings
**Pointer:** `docs/design/sc-manip-part-set-pose.md`; `kenforma/part/__init__.py` `Part.set_pose`

`Part.set_pose(tx, ty, tz, rx=None, ry=None, rz=None)` is one rigid placement of the finished solid, applied after build. It is not a `FeatureNode` and not in `_PUBLIC_PART_METHODS`. Face identifiers, `_feature_digest`, and `part_geometry_hash` stay pre-placement. `GEOMETRY_HASH_VERSION` stays 1; no `EXAMPLE_HASHES` row moves. World frame is `T_instance @ T_part_pose`, applied once (`PartInstance.transform` never includes the body pose). A 4×4 SI matrix may be passed as `tx`; scale or shear raises `FeatureBuildError` (`‖RᵀR − I‖∞ > 1e-9` or `det R ≤ 0`). Mass properties are part-local (Lead ruling): `FeatureEvaluator(part, posed=False)`; the pose does not change volume, area, or centre of mass.

### 2026-09-27 — Part drawings stay unposed; in-context resolve uses the posed host; identity keeps the zero call

**Decided by:** Lead 2, 2026-09-27 (#2772 L2-a / L2-b / L2-c); Lead ruling: mass is part-local
**Status:** Active
**Sign-off:** Kernel, GPU, OCC, Drawings
**Pointer:** `docs/design/sc-manip-part-set-pose.md` (L2-a/b/c, D1, D2)

Part-document drawings project the unposed body (`FeatureEvaluator(part, posed=False)`); STEP, STL, clash, the viewport, and assembly drawings stay posed. Mass properties are part-local (Lead ruling): the pose does not change them. An in-context `ContextHandle` resolves in the host's posed part frame via `pose_frame`. A Move that returns to identity keeps `part.set_pose(0.0 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 0.0 * degree)` and does not delete the line.

### 2026-09-27 — Named views follow the FreeCAD/NX/Fusion Z-up convention

**Decided by:** Andrew, 2026-09-27 (confirmed 15:05 CT)
**Status:** Active. Supersedes the 2026-09-07 convention.
**Pointer:** `docs/drawings-view-convention.md`

Named drawing views use the FreeCAD / NX / Fusion Z-up convention:
Front looks from −Y, +X right, +Z up. The new look and screen table is the 2026-09-07
table rotated 180° about world Z. The repository is pre-public, so the
ten in-repo sheets were converted in place and there is no `.kendraw`
migration. A raw `look_dir` keeps its world meaning.

### 2026-09-24 — A cut's square box is not the cavity; rounding-order warning narrowed to later features that reach the seam

**Decided by:** Lead (Kernel fix), Andrew may override
**Status:** Active. Supersedes the build-order sentence of the 2026-09-09 K1 placement entry below; the viewport half of that entry stands
**Pointer:** `kenforma/build_order.py`, `kenforma/geometry/rounding_reach.py`, `tests/test_build_order.py`, `examples/castle_dice_tower.kenforma`

A later additive refills a cut only when one of its profiles lies strictly inside the cut or blankets the cut's profile. The bore's axis-aligned box is the square around the circle; a shelf that ends on the cylinder wall sits inside that square and is still the insert the bore was cut to hold. Warning on the square, and telling the author to move the shelf above the bore, erases the shelf. A polygon blankets a circular cut when the axes are parallel, the centre lies inside the polygon, and every edge stays at least the radius clear of that centre, over an axial overlap. Two concentric circles are a ring: it warns when the outer circle blankets the cut the way a solid disc would and the inner circle is too small to leave that hole clear. A collar whose bore contains the cut does not. A non-parallel profile falls back to the box answer when its silhouette still covers the disc; a shelf whose silhouette does not is not that fallback. Construction geometry is not profile. A non-construction line, arc, ellipse, or curve keeps the box answer.

The rounding-order warning stays, narrowed to a later feature that reaches the rounded seam — the same extent test the viewport uses. A feature whose extent cannot be bounded counts as reaching. The shared extent now places an XZ/YZ sketch in world space and bounds a full revolution; the 2026-09-09 list (extrude, cut-extrude, linear pattern only) is the history of that helper, not its current reach. The castle tray fillet passes: the tower sits clear of that arc. The inlet chamfer would still warn, because the crenels cut the rim; that chamfer sets `later_features_ok=True`, the per-rounding opt-in, because that is the order the viewport can draw.

### 2026-09-24 — SG3a: 1 MB tracked-file limit with shrinking ratchet

**Decided by:** Lead (2026-09-24)
**Status:** Active
**Pointer:** `tests/test_repo_file_size.py`; `.github/workflows/ci.yml`

No tracked file may exceed 1 MB (1_000_000 bytes) unless it is named in `REAL_ASSET_ALLOW` with a one-line reason. Files already over that limit are recorded in `KNOWN_OVERSIZE` at their byte size. That dict may only shrink: a listed file may not grow, and each SG3a/SG3b PR removes its own entries once the file is at or under the limit. A listed file that shrank but is still over the limit stays green; lower its recorded size. Consequence: CI names the file and fails when a commit adds or grows a tracked file over 1 MB.

### 2026-09-24 — Continuation block gains SIZE and SCALE; SHEET n OF m letters at 3.0 mm capital

**Decided by:** Lead, 2026-09-24
**Status:** Active
**Pointer:** `kenforma/drawing/layout/title_block.py`; `kenforma/drawing/layout/title_block_y14_1_continuation.svg.template`

(a) The reduced continuation block's bottom band is SIZE | SCALE | SHEET n OF m. The block keeps the drawing-number and revision cells. No CAGE code field (that is step 11b-6).

(b) The SHEET n OF m line letters at 3.0 mm capital height (about 4.10 mm em; cap/em 0.731), on the full block and on the reduced block. It is not a 5.0 mm capital: "SHEET 99 OF 99" and "SHEET 999 OF 999" fit the 52 mm column at this height, and the 180 × 92 full block does not grow. The baseline stays 37 mm.

Clause to be confirmed against a licensed ASME Y14.1/Y14.2 copy. per Lead reading of ASME Y14.1 / Y14.2, clause to be confirmed.

### 2026-09-19 — Kenforma FEM stack is MOOSE on libMesh; VisIt for results

**Decided by:** Andrew, via the lead (2026-09-19)
**Status:** Active
**Pointer:** `docs/fem-moose-libmesh-2026-09-19.md`; Lead FEM strategy discussion 2026-09-19; VisIt + Exodus as viz path

Product FEM path is MOOSE (application/coupling layer) on libMesh (FE kernel), with VisIt as the results viewer via Exodus. Physics phases: linear static first, then heat + thermal stress soon, nonlinear stress later. CalculiX may be a disposable demo spike only — not the product kernel. deal.II is not the chosen stack. In-app fringe plots are deferred while VisIt is enough. Consequence: future FEM seats/spikes target MOOSE/libMesh + Exodus→VisIt; do not productize CalculiX or deal.II without superseding this entry.

### 2026-09-15 — Promote AIDL + CADENA; unpark STEP S1; leave CADFS and DualBrep parked

**Decided by:** Andrew, via the lead (2026-09-15)
**Status:** Active. Supersedes the 2026-09-07 "Phase S1 STEP import stays deferred" entry for scheduling only (outline answers stand).
**Pointer:** `ROADMAP.md` §4 / §5 / §7; `docs/phase-s1-step-import-outline.md`; arXiv:2502.09819 (AIDL); arXiv:2608.00799 (CADENA)

Promote AIDL (hierarchical SolveSpace-style sketch constraints for JARVIS / Feel / Model; defer full DSL emit until solver stable) and CADENA (stepwise look-loop / reverse-eng gym for JARVIS; no full RL this quarter) into active ROADMAP tracks. Unpark STEP import (S1) — Andrew re-confirmed. Leave CADFS parked (taxonomy-only optional later; no train) and DualBrep parked (inference study only if seats idle; not viewport; not diverting the GPU 1M path). Consequence: Kernel / AI / OCC seats may take first slices; do not divert GPU 1M ladder work onto DualBrep.


**Confirmed (Andrew via Lead, later 2026-09-15):** DualBrep and CADFS stay parked **indefinitely** — not worth it. Do not propose or launch DualBrep/CADFS forks. Decision 9 boolean-build remains held (warn-and-write until Andrew explicitly supersedes).

### 2026-09-13 — Four more answers: items 1, 2, 3a, 3c

**Decided by:** Andrew, via the lead (2026-09-13)
**Status:** Active
**Pointer:** the four dated entries immediately below; the lead's relays the same day

Closes remaining open items 1 and 2, and item 3 except 3(b). `RIGHT_HOLD_MS` stays provisional at 250 pending hands-on after middle-drag orbit ships.

### 2026-09-13 — Selection tint and highlight tint are user-configurable settings

**Decided by:** Andrew, via the lead
**Status:** Active. Closes item 3(c) (PR #333 / #343; `docs/phase-u2-selection-and-context.md`).
**Pointer:** PR #333; this relay 2026-09-13

The two emphasis levels — selection tint and highlight tint — are user-configurable settings. Consequence for UI: expose them; do not hard-code the two colours as the only allowed values.

### 2026-09-13 — Middle-drag orbit (NX/SolidWorks); left-drag freed for future box-select

**Decided by:** Andrew, via the lead
**Status:** Active. Closes item 3(a) only (PR #333 / #343; `docs/phase-u2-selection-and-context.md`). 3(b) `RIGHT_HOLD_MS` stays deferred.
**Pointer:** PR #333; this relay 2026-09-13

Orbit moves to middle-drag. Left-drag is freed for a future box-select and is no longer the orbit gesture. Today's shipped left-drag orbit is what this replaces. Consequence for UI: change the default bind; do not treat middle-button-already-orbits as current behavior (PR #333 found that assumption false).

### 2026-09-13 — Picking may see through the section cut; only rendering is clipped

**Decided by:** Andrew, via the lead
**Status:** Active. Closes remaining open item 2 (PR #332).
**Pointer:** PR #332; this relay 2026-09-13

`set_clip_plane` / `clear_clip_plane` clip the rendered image, not what a click can hit. `sdf_instance_id` staying unclipped is accepted. Consequence for GPU: do not clip picking to the section plane. The two-line "also clip `sdf_instance_id`" fix is not wanted.

### 2026-09-13 — Keep the scaled-epsilon ellipse fix; 8.62% pixel move accepted

**Decided by:** Andrew, via the lead
**Status:** Active. Closes remaining open item 1 (PR #281 → #328). Newton still deferred.
**Pointer:** PR #281 (quoted 3.8%); PR #328 (measured 8.62%, 12,004 of 139,200 `spur_gear` pixels); this relay 2026-09-13

The shipped scaled-epsilon ellipse fix stays. The 8.62% pixel move is accepted as more accurate, not reverted for having been briefed as 3.8%. Newton remains deferred. Consequence for GPU: do not revert #328; do not start a Newton ellipse on this decision.

### 2026-09-13 — Eight answers, items 4–11 of the open list

**Decided by:** Andrew, via the lead (2026-09-13)
**Status:** Active
**Pointer:** the eight dated entries immediately below; the lead's relays the same day

Andrew answered eight of the eleven open questions collected at the bottom of this file. Items 1–3 were not in that call; they closed later the same day except 3(b) (`RIGHT_HOLD_MS`, deferred). Residuals each answer left behind are listed in the updated open section, not buried in the entries.

### 2026-09-13 — Narrow-span dimensions: outside arrows pointing in, and text on a leader, automatically

**Decided by:** Andrew, via the lead
**Status:** Active. Closes item 11 (PR #435).
**Pointer:** PR #435; Y14.5 §1.7.2/§1.7.6; this relay 2026-09-13

When a `LinearDimension` value is wider than its span, do both: arrowheads move outside pointing in, and the value text moves to a leader. The switch is automatic, not an author flag. Hits 3 of 7 shipped sheets today (`sae_manifold`, `sae_manifold_section`, `gusset_weldment`). Consequence for drawings: implement both, no per-dimension opt-in.

### 2026-09-13 — Replace Route 2 edge-pick with OCC-solid edges on the OCC-having tier

**Decided by:** Andrew, via the lead
**Status:** Active. Closes item 10 (PR #433).
**Pointer:** PR #433; PR #440; this relay 2026-09-13

Do not ship or keep tuning the CPU-only `expected_edges` predictor (26/214 right; 404/1,234 circular misses, all revolved). On the OCC-having tier, pick edges from the solid. No-OCC behavior is not decided — leave Route 2 uncalled there until asked. Consequence for GPU/OCC: new pick path on the conda OCC tier; stop spending seats on predictor accuracy.

### 2026-09-13 — Boolean features may export STEP with an explicit warning, not a hard refuse

**Decided by:** Andrew, via the lead
**Status:** Active. Closes item 9 (PR #425). #454 is mitigation, not the export rule.
**Pointer:** PR #425; PR #454; this relay 2026-09-13

`union` / `difference` / `intersection` / `smooth_union` may export STEP with an explicit warning; they must not hard-refuse. Those four public `Part` ops only — not `mirror` / `shell` / `loft`. Consequence: #425’s `FeatureBuildError` on boolean STEP export is now wrong and should revert to warn-and-write.

### 2026-09-13 — Y14.2 minimum lettering height is capital-letter height; backends must match

**Decided by:** Andrew, via the lead
**Status:** Active. Closes the capital-vs-em half of item 8 (PR #337 / #432). Title-block 5.0 mm stays deferred.
**Pointer:** PR #337; PR #432; this relay 2026-09-13

The already-decided 3.0 mm (A/A4) and 3.5 mm (B/A3+) minima are capital-letter heights, not font em. All four backends must match (today DXF 3.500 mm capitals vs ~2.558 mm em on the other three). Consequence: drop `test_backends_letter_at_the_same_height`’s strict xfail only after they match. Do not implement title-block 5.0 mm until that collision is decided.

### 2026-09-13 — `create_kenforma_file` may write unvalidated model content, with a clear warning

**Decided by:** Andrew, via the lead
**Status:** Active. Closes the unvalidated-file half of item 7 (PR #394). Token half already closed (PR #407).
**Pointer:** PR #394; PR #407; this relay 2026-09-13

`create_kenforma_file` may write and open model-supplied content without validating it, if the user is shown a clear warning that the file was not checked. Do not add a silent validator as a substitute. Consequence for AI (when revived): warn at write/open; the write itself is accepted.

### 2026-09-13 — `SectionView` carries its own cutting-plane label (SECTION A-A style)

**Decided by:** Andrew, via the lead
**Status:** Active. Closes the label-exists half of item 6 (PR #389). Does not decide the letter source, nor which sae_manifold sheet keeps the shared section (Y14.5 §1.4(f)).
**Pointer:** PR #389; `docs/handoffs/seat-drawings-2026-09-09b.md` §6; this relay 2026-09-13

A `SectionView` has its own cutting-plane label, SECTION A-A style. Consequence for drawings: add a label field and emit it; do not ship a second section on the same part until letter source and the sheet split are decided.

### 2026-09-13 — Regression-assert critical user-facing behavior strings only, not every UI label

**Decided by:** Andrew, via the lead
**Status:** Active. Closes item 5 (PR #361).
**Pointer:** PR #361; this relay 2026-09-13

Pin strings that promise a behavior on: shortcut help (`Ctrl+?` and kin), menus that promise automations, and export/ITAR refusal text. Ordinary UI labels do not get a test per caption. Consequence for UI: those critical surfaces only.

### 2026-09-13 — Controlled pulls refuse unless a configured probe or cache root exists; no silent `$TMPDIR` fallback

**Decided by:** Andrew, via the lead
**Status:** Active. Closes item 4 for *controlled* sources (PR #330 / #350). Does not decide uncontrolled-on-an-unconfigured-machine.
**Pointer:** PR #330; PR #350; this relay 2026-09-13

A pull of an ITAR-controlled source must refuse unless `KENFORMA_PROBE_DIR` or the controlled cache is set to a usable path. No silent `$TMPDIR` fallback for controlled sources. Consequence for AI/collab: `probe_dir()`’s temp fallback is wrong for controlled sources and must refuse.

### 2026-09-09 — Eleven recommendations, "agreed on all" (11:00Z)

**Decided by:** Andrew, via the lead (verbal, 11:00Z 2026-09-09)
**Status:** Active
**Pointer:** the eleven dated entries immediately below, one per topic; the lead's own relay

Andrew answered eleven separate recommendations the same round, each recorded here as its own dated entry rather than folded into one. Also decided the same call: the lead's merge-verification rule — count results against the list, `grep` every PR number in `git log` before reporting a batch done — is procedure as of today; QA is adding it to `docs/team-plan.md`.

### 2026-09-09 — The AI seat parks once PR #407 merges; revives on demand

**Decided by:** Andrew, via the lead
**Status:** Active
**Pointer:** PR #407 (git-token fix, open as of this entry)

The AI seat is parked (not staffed) once its last open PR (#407, moving the git token to git's own credential store rather than plaintext `QSettings`) merges. Revived on demand for AI-assisted mating or drawing text, not kept running between rounds.

### 2026-09-09 — `feature_geometry_hash` tracks the file's geometry description, not the solid; no canonicalisation

**Decided by:** Andrew, via the lead
**Status:** Active. Closes "Open, needing Andrew" item 10 (profile re-spelling vs. geometry hash)
**Pointer:** PR #376 (found the question)

Re-spelling a sketch profile (the same solid, built from different sketch entities — e.g. an `sk.line` chain rewritten as a single `sk.polyline`) may move `feature_geometry_hash`, and that is correct: the hash is a hash of what the file says, not of the resulting shape, and nothing canonicalises the two spellings to the same value before hashing. A future rewrite of the bracket's `flange_profile` should expect its hash rows to move and treat that as expected, not a regression.

### 2026-09-09 — The DXF release gate scales its refusal threshold to the sheet's own tightest tolerance

**Decided by:** Andrew, via the lead
**Status:** Active. Closes "Open, needing Andrew" item 9 (the blanket tolerance-band rule)
**Pointer:** PR #375 (found the question: a fillet at 0.24% of its band vs. a hole at 92% of its, both passing one blanket rule)

Replaces the single blanket tolerance-band threshold: a curve is refused only when its HLR-approximation sagitta exceeds 10% of the *tightest* tolerance actually printed on that sheet, not a fixed constant applied the same way regardless of what the sheet's own dimensions demand. **Implemented, 2026-09-09 (PR #428)** — **but its own body overstated the result, corrected the same day (PR #439)**: #428's claim "every shipped sheet is now DXF-releasable" checked only the curve-sagitta predicate, not an actual `release()` call. Measured via `release()` itself: 4 of 7 shipped sheets release as DXF (`bracket`, `coffee_mug`, `sae_manifold`, `sae_manifold_section`); 3 (`bracket_gdt`, `gusset_weldment`, `starfighter_wing`) are still refused, by an unrelated GD&T gate this decision never touched. The rule itself is correctly implemented; only the summary of its effect was wrong.

### 2026-09-09 — Y14.36M surface-texture fields sit at standard positions always; unused fields are left blank, never collapsed

**Decided by:** Andrew, via the lead
**Status:** Active. Closes half of "Open, needing Andrew" item 1 (the field-placement question)
**Pointer:** PR #233, #282 (raised the question); `docs/y14-36m-fields-2026-09-08/`

Settles the layout choice this seat had made without a citation: every one of the eight surface-texture fields keeps its standard position whether or not that instance of the symbol uses it, rather than the fields present shifting to fill gaps left by the ones that aren't. **Implemented, 2026-09-09 (PR #434).**

### 2026-09-09 — Edge and stud weld symbols are not added; build on request only

**Decided by:** Andrew, via the lead
**Status:** Active. Closes the other half of "Open, needing Andrew" item 1 (the two AWS A2.4 preparations this seat wasn't confident of the form for)
**Pointer:** PR #282 (shipped 11 of 13 preparations, deliberately leaving these two out)

The two AWS A2.4 weld preparations this seat couldn't confirm the symbol *form* for from examples alone (edge and stud) are not built speculatively. If a real part ever needs one, it gets built then, against the standard's own text at that point — not sooner.

### 2026-09-09 — Y14.2 lettering height: 3.0mm on A/A4, 3.5mm on B/A3 and larger, title block always 5.0mm

**Decided by:** Andrew, via the lead
**Status:** Partially implemented. Reopens as "Open, needing Andrew" item 8 — see below; the values are decided, but not which of the two existing readings (font em-size vs. DXF capital-letter height) they name
**Pointer:** PR #337 (found the 1.37× cross-backend discrepancy and the layout overlaps it caused); PR #432 (implements the sheet-lettering half); review on PR #430 (caught that the strict `xfail` is still failing and the values alone don't answer the reading question)

Names the values directly rather than picking between the two existing interpretations: sheet lettering is 3.0mm on A/A4-sized sheets, 3.5mm on B/A3 and larger, and the title block is always 5.0mm regardless of sheet size. **The sheet-lettering half is implemented, 2026-09-09 (PR #432)** — measured against real sheets at each size. **This does not close the underlying question or the strict `xfail`**: naming "3.5mm" doesn't say whether that's a font em or a DXF capital height, and measured on `main` after #432 the two readings still disagree by the same 1.368× as before. **The title-block half is not built**: a literal 5.0mm collides on 11 of 21 rows of the Y14.1 block, measured; #432's own docstring says so and ships the sheet half only.

### 2026-09-09 — Role names (rim, rounding, and the standards-helper roles) are added alongside geometric names, never replacing them

**Decided by:** Andrew, via the lead
**Status:** Active. All five helpers shipped
**Pointer:** PR #383 (rounded-rim naming blocker); ROADMAP.md's standards-helper role-names backlog item (`thread_hole`, `thread_bolt`, `oring_groove`, `sae_port`, `flange`); PR #436 (`oring_groove`, first shipped); PR #467 (`thread_hole` / `sae_port` / `flange`)

A friendlier role name for a face (a rounded rim, or a standards-helper's `bore`/`groove_floor`/`raised_face_top`) is additive, appended alongside the existing geometric name (`side_<i>`, the primitive-composition name) rather than replacing it — so nothing that already binds to the geometric name breaks the day a role name is added on top of it. Kernel implements both the already-blocked rim-naming case and the longer-pending standards-helper role names under this one rule. **`oring_groove` shipped, 2026-09-09 (PR #436)**: `groove_floor`/`groove_flank_0`/`groove_flank_1` now sit alongside the unchanged `lateral_<i>` names on three shipped o-ring parts, plus a real ordering-bug fix (both o-ring helpers stamped params after `cut_revolve` registered the feature, so naming ran before the keys existed, naming groves non-uniformly). **A real, disclosed consequence for `feature_geometry_hash`**: three `EXAMPLE_HASHES` rows moved (`oring_endcap`, `oring_housing`, `oring_piston`) — a naming-only change *can* move the hash, since it composes face identifiers as well as feature hashes; the prior expectation that naming alone never moves a hash held for #400's rim names only because no shipped example exercised the case, not because it's generally true. Consistent with the geometry-hash entry above (no canonicalisation), not a contradiction of it. **`thread_hole`, `sae_port`, and `flange` shipped, 2026-09-13**: `bore` / `counterbore` / `counterbore_floor` / `bolt_hole` / `raised_face_top` sit alongside the unchanged primitive names (`Tap.wall`, `Flange_bolt_seed.wall`, `Flange.lateral_6`). Same post-registration stamp, same rebuild. Four more hash rows move (`tapped_flange`, `sae_manifold`, `b165_flange`, `b165_rtj_flange`). **`thread_bolt` shipped, 2026-09-13**: `head_top` / `head_side` / `shank` / `runout` / `thread` / `tip` sit alongside the unchanged `lateral_<i>` names. D1's original row promised `head_top` / `head_side` / `shank_lateral` / `thread_lateral` / `tip`; the `_lateral` suffix is dropped the same way #467 dropped it from D1's `bore_lateral`. `runout` is newly coined — D1 had no name for the taper. Same post-registration stamp, same rebuild. One more hash row moves (`m8_hex_bolt`).

### 2026-09-09 — All seven STEP-export stub feature kinds raise by name, instead of warning and returning the solid unchanged

**Decided by:** Andrew, via the lead
**Status:** Implemented, 2026-09-09 (PR #425). Closed "Open, needing Andrew" item 7 (warn vs. raise for stub kinds); reopens a narrower question as item 9 below (the booleans blast radius)
**Pointer:** PR #362, #374, #379 (found and partly fixed the `mirror` case); PR #410 (independently reached the same answer for the unrelated nested-pattern defect, raising by name there too); PR #425 (implements the raise, resolves the discrepancy below)

A STEP-export stub feature kind — Andrew names seven: shell, draft, thread, helix, loft, boundary, and mirror where still unbuilt — raises `FeatureBuildError` by name instead of warning and silently returning the solid unchanged. **Resolved, 2026-09-09 (PR #425)**: four of Andrew's named seven — draft, thread, helix, boundary — don't exist anywhere in kenforma (no `Part` method, no propagator, no string); the kernel seat implemented against the code's actual `UNBUILT_FEATURE_KINDS` set instead — `union`, `difference`, `intersection`, `smooth_union`, `mirror`, `shell`, `loft` — and flagged the substitution to Andrew in the PR body rather than silently picking one. No PR-thread reply is on record confirming it; the merge itself is the only signal so far. **A real, wider consequence, not yet confirmed by Andrew**: `union`, `difference`, `intersection`, and `smooth_union` are public `Part` API a caller can reach today, so this change makes every boolean operation refuse to export — see item 9 below.

### 2026-09-09 — Edge pick for the context menu waits on the U2 laptop verdict; route 2 (a CPU-only edge predictor) is the planned approach

**Decided by:** Andrew, via the lead
**Status:** The planned approach is measured and not viable as specified, 2026-09-09 (PR #433). Reopened as "Open, needing Andrew" item 10 below
**Pointer:** PR #386 (found the gap: `pick_face_at` resolves faces only, no edge target); PR #397 (ships `fit_scene()`, recommends an `expected_edges` module as the follow-up); PR #433 (measures route 2 before building it, finds it unviable); PR #440 (fixes the edge-numbering determinism route 2 needed as a prerequisite, regardless of which route is chosen)

Edge picking for the right-click context menu (offered in SolidWorks/NX, not yet in kenforma) is scheduled work, not immediate — it waits on Andrew's own U2 laptop verdict (`docs/u2-laptop-checklist.md`, not yet run). Once scheduled, route 2 — a CPU-only edge predictor (`expected_edges`), not a new GPU-side pick — is the planned approach. **Measured before being built, 2026-09-09 (PR #433), and found not viable as specified**: a surface (plane/cone/cylinder) is analytically predictable from the feature tree, but the trimmed *boundary* left after a boolean or weld is not — of 214 sites checked, the predictor gets 26 right and wrongly predicts an edge exists on the other 188; of 1,234 circular-edge seam placements, 404 miss, all on revolved surfaces. The failure mode is the worst kind for a pick: not a refusal but a confident name for an edge that isn't under the cursor, with no cheap feature-tree test to tell the 26 from the 188 apart. Recommends fixing edge-numbering determinism first (done, PR #440) then picking edges from the solid on the OCC-having tier instead — not the originally-planned CPU-only predictor.

### 2026-09-09 — The seven U2 gap decisions in PR #386 stand as shipped

**Decided by:** Andrew, via the lead
**Status:** Active. Revisit after Andrew runs `docs/u2-laptop-checklist.md`
**Pointer:** PR #386

The seven judgment calls PR #386 made shipping U2's context-sensitive menu (toolbar built and placed inside the popup; right-click only, not left-click too; disabled entries shown greyed rather than dropped; labels rather than icons; no edge target yet; Zoom to/Hide/Properties/Fit/Front-Top-Right omitted rather than stubbed) all stand as shipped. Revisit only after Andrew has actually run the sheet through `docs/u2-laptop-checklist.md` on the laptop, since the appearance calls among them can't be checked any other way.

### 2026-09-09 — Tests assert on an error class or a stable code, never on message text

**Decided by:** Andrew, via the lead
**Status:** Active, migration in progress. QA owns the rule and its migration across the suite
**Pointer:** PR #422 (writes the rule into `docs/team-plan.md`, ships a full-tree audit and QA's own one-site migration); PR #424, #426 (kernel's and OCC's mechanical follow-ups)

A test that needs to assert a specific failure asserts the exception's class or a stable error code, never a substring of its human-readable message — a message can be reworded for clarity without that being a behavior change, and a test pinned to its wording would break for the wrong reason. QA owns both the rule going forward and migrating any existing message-text assertions. **Audited and partly migrated, 2026-09-09 (PR #422, #424, #426)**: 456 sites found across `tests/` (346 `pytest.raises(..., match=...)`, 110 `assert ... in str(exc)`); only the 9-site "mechanical" bucket for QA/kernel/OCC is migrated so far (drop `match=` where the exception class already carries the signal). 232 sites need a brand-new exception class before they can migrate at all (none built yet), and roughly 106 more mechanical sites (drawings 30, AI 48, GPU 28) are explicitly deferred as too large for one pass. Not close to done.

### 2026-09-09 — `docs/STATUS.md` and `ROADMAP.md` are the planner's files; no other seat edits them

**Decided by:** the lead
**Status:** Active
**Pointer:** `docs/team-plan.md` §4.4; PR #391 (QA), the batch-32 reconciliation PRs it conflicted against

QA's PR #391 conflicted on `STATUS.md` three times in three hours against this seat's own reconciliation batches — two seats editing the same running documents in parallel, one of whose job is specifically to reconcile them, produces exactly that. A seat states its status change in its own PR body from now on; the planner carries it into `STATUS.md`/`ROADMAP.md` on the next pass. QA is stripping its own `STATUS.md` edit from #391 accordingly.

### 2026-09-09 — A rounded rim's own new face is named `Cap.HoleFeature.rim.<kind>`

**Decided by:** kernel seat (implementation, inside `kenforma/geometry/_propagation.py`)
**Status:** Active. Closes "Open, needing Andrew" item 11 (rounded-rim naming)
**Pointer:** PR #400; PR #383 (found the blocker); PR #360 (`sae_manifold`'s own shipped fillet, whose `rounded == len(named)` rule this satisfies)

A torus face from a hole rim that whole-face rounding crosses is now named `<cap>.<hole feature>.rim.<kind>` (e.g. `Boss1.top.Cut1.rim.fillet`), derived purely from the feature tree — no OCC needed at the kernel tier — via an axial-span-reaches-cap check plus a disc-inside-polygon test, extended through pattern instances. Appended alongside the existing `side_<i>` names rather than replacing them. Re-measured: the bracket's `Boss1.top`/`.bottom` go from 4-of-8 to 8-of-8 named rounding faces, and `sae_manifold`'s `Block.top` from 4-of-5 to 5-of-5, both confirmed against the real B-rep. **Does not by itself unblock the bracket fillet**: a separate, still-open viewport issue (the SDF compiler draws a constrained-line-based host as its bounding box rather than its real outline) remains. **New follow-up, not yet built**: the new rim names aren't yet *locatable* by the drawings binder — `expected_attrs`/`match.py` have no torus-scoring branch — flagged to the OCC seat as the next task.

### 2026-09-09 — A nested pattern is fixed by flattening the whole chain onto its underlying primitive, not by caching pattern output

**Decided by:** kernel seat (implementation, inside `kenforma/geometry/_propagation.py` and `kenforma/export/_step/evaluator.py`)
**Status:** Active. Closes "Open, needing Andrew" item 13 (nested-pattern warn-vs-raise question)
**Pointer:** PR #410; PR #402 (found and measured the defect)

The obvious repair — caching a nested pattern's own output — was checked and shown to still miss the (i, 0) column, so the real fix is `_flatten_pattern`: it walks the pattern chain down to the underlying buildable primitive and composes every level's placement transform bottom-up into one flat instance list applied to that single seed. Companion fixes in `_subtree_identifiers` (naming reaches through the pattern to the underlying subtree) and `_decompose_identifier` (peels the full nested-prefix chain) keep predictions in step with what's built. Re-measured on `mount_plate`: 4 intended, 4 built, 4 named, 4 predicted — was 4/2/3/wrong. **A real behavior change, not just a fix**: a nested pattern whose seed doesn't resolve to a buildable primitive now raises `FeatureBuildError` rather than silently building nothing, resolving the warn-vs-raise question item 13 raised — raise, not warn. Five example parts' geometry hashes move, since two previously-missing bolt holes now genuinely exist. **Two related cases are pinned, not solved, in the same PR**: a mirror-of-pattern still warns and builds nothing; a pattern-of-mirror raises, per the new rule, since a mirror never resolves to a buildable seed.

### 2026-09-09 — `kenforma pull --status` follows the recursive-by-default depth limit

**Decided by:** AI seat (implementation, inside `kenforma/collab/`)
**Status:** Active
**Pointer:** PR #371; closes "Open, needing Andrew" item on `--status`'s own recursive-default question (originally raised by PR #327)

`status_assembly()`'s per-row dict gains `depth_stopped`, true only when
the walk hit `MAX_PULL_DEPTH` with unwalked pins still remaining. The
CLI now prints the same "deeper than N levels" sentence a pull would
and exits 1 rather than 0 when it fires, so `--status` can no longer
report a clean tree that a pull of the same tree would refuse.
`--no-recursive` is explicitly excluded, unaffected.

### 2026-09-09 — Strict JSON mode on the local AI tier: approved to build

**Decided by:** the lead (coordination call on PR #359's own design-doc question)
**Status:** Active
**Pointer:** PR #359 (`docs/ai-structured-output-design.md`); PR #358 (the parser-fragility measurement that raised the question)

PR #359's own open question — whether `Provider.complete(json_object=...)`
is the same fix as the already-deferred polish-path parser fix, or a
distinct upstream constraint — is answered: it is distinct (constraining
the model's output, not relaxing `_parse_response`), and the AI seat is
clear to build it. Nothing has shipped yet as of this pass; this closes
the design doc's own gating question, not the implementation.

### 2026-09-09 — Andrew's radial wheel-menu verdict: "not great" — supersedes the 2026-09-08 call

**Decided by:** Andrew, relayed by the lead (verbal, ~01:00Z 2026-09-09, after trying the shipped menu on the laptop — not written in any PR body, since this is the normal channel his answers reach this seat through)
**Status:** Active. Supersedes the 2026-09-08 "U1 item 6... a new UI direction" entry below
**Pointer:** `docs/phase-u2-selection-and-context.md` (PR #333), the written consequence of this verdict

Andrew tried the shipped radial "wheel" menu and judged it **"not great,"**
naming two concrete complaints: the right-click that opens it also
started a pan (the gesture conflict PR #333 found and PR #343 later
fixed), and a click highlighted the whole part rather than the face it
landed on. This reverses the 2026-09-08 decision that the wheel menu was
the app's new primary interaction direction — Phase U2's design note is
the written record of what replaces it, still being worked out (orbit
gesture, hold duration, tint settings, context toolbar — see "Open,
needing Andrew" below). **Correction to this seat's own PR #347 and
#356**: both checked PR #333's and #343's bodies directly, found no
verdict language in either, and recorded the claim as an unverified
relay line rather than write it down from one sentence. The verdict was
real; it simply reached this seat through the normal Andrew-to-lead
channel rather than a PR body, so PR text alone was never going to show
it. Recorded now that the lead has confirmed it directly, dated and
attributed rather than assumed either way.

### 2026-09-09 — K1's fillet-placement contradiction is resolved: host lookup extended past immediate adjacency

**Decided by:** GPU seat (implementation, inside `kenforma/ui/gl/compiler.py`)
**Status:** Active
**Pointer:** PR #345; PR #331 (found the contradiction); closes "Open, needing Andrew" item 3

`_roundings_by_host` no longer requires a rounding to immediately follow
its host feature. It now searches earlier in the feature tree for the
host and refuses only when an intervening feature's geometry reaches the
host's cap-edge seam (within the rounding radius, in both Z and XY), via
new `_rounding_blocker`/`_feature_extent` helpers — conservative by
construction, since any feature whose extent can't be bounded (anything
but extrude/cut_extrude/linear pattern) is treated as reaching the seam.
A hybrid of the three options PR #331 raised, not any one of them cleanly;
`build_order.py`'s own `_check_rounding_is_last` warning is untouched and
now agrees with the viewport. Tested on `bracket.kenforma`: edge breaks up
to 14mm from a hole 14.29mm off the plate edge are accepted, 16mm is
refused by name. **Does not by itself unblock the promised filleted
example part**: `bracket.kenforma`'s `flange_profile` isn't a single
`sk.polyline`/`sk.circle`, so the viewport still draws it as a bounding
box and refuses to round a box's edges — a separate, pre-existing rule,
now the kernel seat's to fix by redrawing the profile.

### 2026-09-09 — The section-view cut is view-only

**Decided by:** Andrew
**Status:** Active
**Pointer:** PR #319 (the question); U1's section-plane item

Unlike every other U1 gesture (mates, dragged dimensions, dragged
features), an interactive section-view cut does **not** write `section=`
back into the `.kenforma` source. The GPU seat's clip-plane API
(`uClipPlane`/`uClipEnabled`, `set_clip_plane()`/`clear_clip_plane()`)
from PR #319's handoff still needs building; this only settles what it
writes once it exists — nothing.

### 2026-09-09 — R1 stage 2's exit criterion is re-scoped to stages 3–5 together

**Decided by:** Andrew
**Status:** Active
**Pointer:** PR #308 (the finding); `docs/decisions.md` item 9 (superseded
by this entry)

Stage 2 alone missing its own ≥1,000-instance/≥30fps exit by roughly 84×
(PR #308's extrapolation) is not treated as a stage 2 failure. The
criterion was written before the real per-stage cost was known, and
Andrew agrees with the seat's own read: ≥30fps at 1,000 instances is a
target for stages 3 through 5 acting together, not for stage 2 in
isolation. No stage is re-scored as failing; the combined target still
stands.

### 2026-09-09 — Phase C2: recursive by default, depth 8, nested-hash reporting and cross-repo escalation all confirmed

**Decided by:** Andrew
**Status:** Active — Phase C2 is now fully decided
**Pointer:** PR #287 (`docs/phase-c2-transitive-pulls-design.md` §5, all
four questions); shipped in C2.a (PR #299), C2.b (PR #307), C2.c (PR
#313), C2.d (PR #321)

All four of C2's questions decided as the design doc recommended: (a) a
pull walks transitive references **recursively by default**, with
`--no-recursive` to opt out — flip the shipped default from off to on;
(b) the depth limit is **8**, with an error naming the chain; (c) a
nested part's unreachable `geometry_hash` is **reported, not a failure**
— already shipped this way; (d) pulling a nested repository **does**
correctly escalate its classification with no new code, confirmed as
wanted rather than merely tolerated. Phase C2 has no more open questions.

### 2026-09-09 — A dimension drag may write the part file it traces to, with a confirmation

**Decided by:** Andrew
**Status:** Active
**Pointer:** PR #270 (the question, U1 item 3)

A dragged dimension may write the change into the part file it traces
to, not only show it — but behind a confirmation step, since it is a
drag on one document silently rewriting a second, hash-pinned one. Not
yet built: PR #270 shipped the sheet-side trace and the show-not-write
behavior; wiring the write-with-confirmation is still open engineering
work, now unblocked rather than blocked on policy.

### 2026-09-09 — Autosave must not commit to git either

**Decided by:** Andrew
**Status:** Active — supersedes the "not yet answered" framing in PR #274
**Pointer:** PR #274 (window-close decision); this entry closes its own
follow-on question

The window-close-must-not-commit ruling (2026-09-08) extends to
`_autosave`'s own commit call too: no path in the UI commits to git
automatically, closing/window-teardown and autosave alike. Explicit
commits stay on the Git menu. Not yet built — `_autosave` still commits
as of this decision; removing it is a small follow-up now unblocked.

### 2026-09-09 — The surfacing-weld arrow-side-only rule stands

**Decided by:** Andrew
**Status:** Active
**Pointer:** PR #282 (the standards call, AWS A2.4)

A surfacing weld stays refused on any side but the arrow side — the
drawings seat's own reasoning (surfacing lays a bead onto a surface,
there is no other side of a surface to name) matches Andrew's own
reading of A2.4. No code change; this closes the "flagged for reversal
if wrong" caveat PR #282 shipped with.

### 2026-09-09 — Ellipse SDF: scale the epsilon by the semi-axes now; the Newton-iteration fix waits

**Decided by:** Andrew
**Status:** Active — partially built
**Pointer:** PR #281 (the finding), `docs/gpu-ellipse-sign-2026-09-08.md`

Take the epsilon-scaling fix — the CPU evaluator's near-boundary epsilon
scales with the ellipse's own size instead of a bare constant, a 3,600×
more accurate field at millimetre scale, accepted despite visibly moving
3.8% of `spur_gear`'s shipped pixels, since the new image is the more
correct one. **Not decided yet, and not blocking**: whether the deeper
Newton-iteration defect (wrong stationary point away from the boundary)
is worth fixing given only three shipped parts use an ellipse SDF at
all — the mid tier already mitigates the consequence by refusing to
cache ellipse-using parts (PR #292), so there is no urgency forcing that
call. Not yet built: the epsilon-scaling fix itself is still a two-line
change waiting to be made.

### 2026-09-09 — The `STEPCAFControl_Writer` migration stays on hold

**Decided by:** Andrew
**Status:** Active — no change from the 2026-09-07 STEP-import hold
**Pointer:** PR #226 (the question, D7's prerequisite); Phase S1's
2026-09-07 deferral

D1 commit 4e (the `STEPCAFControl_Writer` migration D7's exporter needs)
is not started now. Andrew's earlier hold on STEP-import work (Phase S1,
2026-09-07) extends to this migration too — D7's own exporter stays
blocked until it is picked up.

### 2026-09-09 — Clicking a face does not copy its identifier

**Decided by:** Andrew
**Status:** Active — confirms the shipped behavior
**Pointer:** PR #229 (U1 item 2)

A click on a face, with mate mode off, stays report-only: it names the
face in the status bar and selects its row in the Named faces panel, and
writes nothing — no clipboard, no insertion. The Named faces panel's own
context menu (`Insert at cursor`, `Copy face id`) remains the one
keystroke away from a copy. No code change; this confirms what shipped
was the right call rather than an oversight.

### 2026-09-08 — Closing the main window must not commit to git

**Decided by:** Andrew, relayed by the lead
**Status:** Active
**Pointer:** PR #274, `kenforma/ui/mainwindow.py`, `docs/handoffs/seat-ui-2026-09-08b.md`

Answers the open question from PR #252 (STATUS.md §4 item 32): closing the
main window must not run a git commit. Explicit commits stay on the Git
menu; with unsaved edits, the ordinary save prompt is the whole behaviour.
Both `closeEvent`'s and `close_document`'s `_git_commit('session end')`
calls are removed, closing the crash-risk path (a subprocess call at
teardown that could abort the interpreter under test load) along with the
policy question. **Not yet answered**: `_autosave`'s own commit call was
deliberately left in place, and the PR explicitly asks Andrew to confirm
whether this decision extends to it too — see "Open, needing Andrew" below.

### 2026-09-08 — K1's fillet/chamfer faces are named `<face>.side_<i>.fillet`

**Decided by:** Andrew
**Status:** Active
**Pointer:** PR #275, `kenforma/geometry/_propagation.py`,
`docs/phase-d1-named-faces-design.md`

Answers the naming question K1 step 4a raised (PR #254): a fillet or
chamfer's own new faces are named by the neighbouring `side_<i>` they sit
against, not by `<face>.edge_<N>.fillet` as the K1 outline had originally
proposed. Rejects the outline's scheme because it presumes `NamedEdge`'s
`edge_<N>` ordering — an OCC lexicographic walk this pure-Python registry
cannot reproduce without OpenCASCADE, which would let one identifier mean
different faces on CI versus a laptop. The `side_<i>` scheme is derivable
without OCC from the same `_resolve_sketch_n_sides` that already names
`side_<i>` today, so it resolves the same way on every tier.

### 2026-09-08 — Suppressing a feature suspends its datums and tolerances; it does not raise

**Decided by:** Andrew
**Status:** Shipped, PR #279 (2026-09-08)
**Pointer:** PR #258 (the finding); PR #260 (the built-ready spec);
PR #279 (the build); `kenforma/geometry/_suspension.py` (new),
`kenforma/geometry/datum.py`, `kenforma/geometry/tolerance.py`; D6's
release gate is the pattern

`validate_datum_table` and `validate_tolerance_table` currently **raise**
when a declared face stops being on the boundary, which makes suppressing
a feature that carries a datum or a tolerance an error the author cannot
work around except by clearing the declaration. That is too strict:
suppressing a feature is a normal, reversible thing to do while working,
and losing a datum table to it is not.

**The new behaviour.** Suppression puts the annotation into a
**suspended** state and warns, naming both the face and the feature; the
annotation **returns** when the feature is unsuppressed. A **draft
export warns** and renders; a **release refuses** — the same asymmetry
D6 established for a sheet that lost a view, and the reason the leniency
is safe rather than merely lenient.

What does *not* change: a face that SPLITs still refuses rather than
migrating, because which fragment inherits a reference frame or a
tolerance zone is an engineering decision and Andrew already settled it
(D5 design doc §10, answer 3). Suspension is for a face that is coming
back; a split face is not.

### 2026-09-08 — U1 item 6: named constant confirmed; the toggle becomes a right-click radial "wheel" menu, a new UI direction

**Decided by:** Andrew
**Status:** Superseded by the 2026-09-09 "wheel-menu verdict" entry above — the wheel is not the app's primary interaction direction after all
**Pointer:** PR #220 (the two questions raised); `docs/decisions.md` "Open, needing Andrew" (both now closed)

Both of U1 item 6's questions answered. **Named constant**, as shipped: a
dragged view's position stays a promoted, named literal rather than an
in-place number. **The drag toggle becomes a right-click radial "wheel"
menu** rather than a `View`-menu action with a keyboard shortcut — not just
for this toggle, but **a new interaction direction for the app as a
whole**, which the UI seat is now building rather than the narrower
menu-item alternative originally proposed.

### 2026-09-08 — Phase A1 §7: all four questions answered, "agreed on all four recommendations, go"

**Decided by:** Andrew
**Status:** Decided. `OllamaProvider` (PR #218, A1.a) already shipped from it; A1.b (the tier chooser and its five barriers) next
**Pointer:** `docs/phase-a1-local-ai-tier-design.md` §7, PR #222

1. **`CLASSIFIED` gets no AI tier at all**, not even loopback Ollama. The
   strict reading was a choice, not a forced one: §15.2 says all network
   calls are blocked and a local model makes none, so "air-gapped" had to
   be read as being about the machine.
2. **Loopback only.** A reviewable host allow-list is the future shape if a
   customer asks for a shared Ollama; not built now. `allow_remote` is a
   provider argument, never a config key, so a later `[ai] allowed_hosts`
   slots in additively rather than as a migration.
3. **A smaller default than ADR-008 assumed**: `qwen2.5-coder:14b`, not
   `llama3.3:70b`, because the renderer shares the same card. Both AI jobs
   (Python DSL completion, strict-JSON auto-dim polish) are shaped for a
   code-tuned model, and a reply that doesn't parse falls back to
   deterministic output — format adherence is load-bearing, not a nicety.
   `llama3.1:8b` is the lighter fallback, 70B the documented upgrade; now a
   plain `[ai] model` key. Model sizes deliberately not weighed against
   free VRAM here, since ollama.com is unreachable from the sandbox that
   wrote the design — the ordering is stated honestly, the exact numbers
   are not.
4. **`[ai] cloud = false` ships now**, refusing the hosted tier even for
   `UNCONTROLLED` files, with a message naming the setting.

**One thing this decision leaves behind**: `kenforma/ai/_ollama.py`'s
`DEFAULT_MODEL` still reads the pre-decision `llama3.3:70b` — flagged as
A1.c's first line rather than left as a documented-wrong default.

### 2026-09-08 — Phase K1: v1 is whole-face fillets and chamfers only, and a failed build errors

**Decided by:** Andrew
**Status:** Decided. **Started, PR #223** (`part.named_edge()`, the D1-deferred selector K1 needs first)
**Pointer:** `docs/phase-k1-fillet-chamfer-outline.md` §8

Both of K1's questions answered as the outline recommended: an SDF-approximated
fillet is acceptable against an exact B-rep for v1 (whole-face selection only,
not arbitrary edges), and a fillet that fails to build errors rather than
warns, on the same reasoning as PR #100. K1 is unblocked; nothing else in the
outline's sizing (12–17 days) changes.

### 2026-09-08 — F811/F821 graduation: sequenced now, each seat clears its own sites, QA flips the rule

**Decided by:** Andrew
**Status:** Both rules graduated, 2026-09-09 (PR #391)
**Pointer:** `docs/STATUS.md` §4 item 20; `ruff.toml`; PR #391 (F821's last site cleared, both rules now live ruff gates)

UI and GPU clear their own F811 sites (7 total: `runner.py`, `ui/app.py` ×4,
`ui/gl/compiler.py` ×2) alongside their existing R1/U1 work rather than ahead
of it. QA flips both rules from blanket-ignored to enforced once both are
clear — F821 is already effectively there, its one remaining site sitting
inside QA's own blanket-ignored `tests/` directory. **F821 cleared, 2026-09-09
(PR #391)**: QA's own last site (`tests/test_polygon_convexity.py:200`) fixed
with a `TYPE_CHECKING`-guarded import; `ruff.toml` removes F821 from its
ignore list; a permanent regression test (`tests/test_f821_graduation.py`)
mirrors F811's own graduation guard. Both rules are now live ruff gates.

### 2026-09-08 — A second AI provider: a local Ollama tier behind the swappable backend

**Decided by:** Andrew
**Status:** Decided. AI seat starting with a design section, not code
**Pointer:** `DESIGN-2026-04.md` §14

Seat 6 revives now. Ollama is the ITAR-safe local-inference tier §14 already
sketched behind the provider interface this seat built first (see "Claude is
the embedded AI, but the AI seat builds a provider interface first" below);
the seat starts by writing that design section before implementing it.

### 2026-09-08 — Correction: the fidelity pass's laptop measurement is 217.843 ms like-for-like, not 163.6

**Decided by:** n/a — a measurement correction, not a new decision
**Status:** Active. Corrects the entry below, which stays for the record
**Pointer:** PR #208

The entry below compared 140.039 ms (stage 0's baseline) against 163.642 ms
(the laptop's stage-1 A/B run) and read the pass as costing ~1.17×. That
comparison nets two unrelated changes: 140.039 ms was measured *before*
stage 1's box-distance substitution existed, and 163.642 ms is *after* it —
old geometry on the unsubstituted traversal against new geometry on the
substituted one. The like-for-like pair is **140.039 → 217.843 ms, 1.56×**,
which is *at or above* the ~210 ms projected, not below it. Andrew's
acceptance below still stands — he accepted the cost on the projection, and
1.56× is close to it — but the entry's own "well under what was projected"
claim was wrong and is corrected here rather than in place, per this log's
own convention.

### 2026-09-08 — The starfighter fidelity pass's frame cost is accepted; the laptop measures it at 163.6 ms, not the projected 210

**Decided by:** Andrew
**Status:** Decided and measured. **The 163.6 ms / 1.17× reading is corrected
above (2026-09-08) — the like-for-like number is 217.843 ms / 1.56×.**
**Pointer:** `docs/starfighter-2026-09-07/README.md`; laptop run, 2026-09-08

Andrew accepted the pass's cost on the 2026-09-07 entry's ~1.5× (210 ms)
*projection*, from the project's `t ∝ ops^1.49` power law. Today's laptop run
measures the real cost at **163.6 ms**, up from 140.039 ms — about **1.17×**,
well under what was projected and accepted. Nothing about the showcase
changes; the corrected projection stays recorded on the 2026-09-07 entry
rather than edited there, per this log's superseding convention.

### 2026-09-08 — D6 item 2: the stale-pin hard error moves to release time; load and export warn

**Decided by:** Andrew
**Status:** Decided. **Shipped, PR #213 — D6 is fully closed**, the last of its six items
**Pointer:** `kenforma/drawing/document.py:515`; `docs/STATUS.md` §4, D6 row

`Drawing.load_part` stops hard-erroring on every pinned-`geometry_hash`
mismatch. `load_part` and `export()` (draft) both log-and-warn on a mismatch;
only `release()` still refuses, and only once the D6 drawing-relevant filter
can distinguish "drawing-relevant hash still matches" (safe to update) from
"drawing-relevant hash differs" (the real stale-drawing error) — exactly the
distinction fast-forward rule 3 needed, which `load_part` alone could never
make since the views and annotations that hash needs don't exist yet at
`load_part` time. D6's one open item closes when this ships.

### 2026-09-08 — Data-taking curve constructors require Quantities like `polyline`; the callable forms are the documented exemption

**Decided by:** Andrew
**Status:** Decided. **Shipped, PR #216**
**Pointer:** PR #187, #216; `tests/test_bare_numbers_are_where_the_two_still_diverge`

`curve_points` (and any sibling taking a literal list of coordinates) must
take `pint.Quantity` points, matching `polyline`'s Tier 1.5 contract — closing
the scope gap PR #187's unit-stripping fix left open. `curve_parametric`,
`curve_explicit`, and `curve_implicit` — the callable forms — stay on bare
floats as the one documented exemption, since a callable's return value
cannot itself carry a unit through `sp.lambdify`.

### 2026-09-08 — Phase D7 (MBD): semantic-only PMI, on `Part`, refuse rather than partially export; design now, do not start

**Decided by:** Andrew
**Status:** Decided. Drawings seat designing, not implementing
**Pointer:** `docs/phase-d7-outline.md`; PR #189

All four questions decided as recommended: PMI stays semantic-only data
rather than also existing as drawn geometry; it lives on `Part`, alongside
datums; a tolerance that cannot be written to STEP refuses the export
outright rather than silently omitting it, on the DXF release gate's
precedent; and the existing ITAR gate is confirmed sufficient once export
content, not just its existence, carries tolerances. D7 is designed now — two
hard dependencies outside the drawings seat (the OCC seat's deferred D1
commit 4e, and `XCAFDoc_GeomTolerance` being unwrapped in pythonocc-core)
mean it is the wrong phase to start.

### 2026-09-08 — R1 stage 3: a thin part seen edge-on stays on the exact tracer, as a stage 4 tier rule

**Decided by:** Andrew
**Status:** Decided. **Shipped, PR #214** — refused at build (not promotion), threshold derived at `cells ≥ √3/(2×0.25) ≈ 3.46`
**Pointer:** PR #199, #201, #214; `docs/phase-r1-renderer-design.md`

The mid tier's no-pop bound, sized by a part's largest extent, misses the
criterion by 20× for a thin part's silhouette (measured on the starfighter's
wing). Rather than sizing the bound by the smallest extent (~15,000× the
memory at a 25:1 aspect ratio) or accepting the pop, such a part stays on the
exact tracer — a tier-exclusion rule stage 4 implements by aspect ratio, not
a finer brick grid.

### 2026-09-07 — The starfighter showcase gets a fidelity pass

**Decided by:** Andrew
**Status:** Done. Shipped in PR #150 — an ogive nose, a canopy, a bell
nozzle, a kinked wing with a strake
**Pointer:** `docs/starfighter-2026-09-07/README.md`; `examples/starfighter*.kenforma`

Andrew judged the starfighter showcase visually poor; the kernel seat's pass
adds the shapes above. **Consequence not yet decided**: the pass costs
frame time. `_sdPolygonEdge` calls go 122 → 161 (1.32×) — the per-instance
total across the assembly's 13 instances, weighted by each distinct part's
edge count and how many instances use it — and by the project's own
`t ∝ ops^1.49` power law that projects to roughly **210 ms against the
140 ms the assembly ran at before the pass** — about 1.5×, on a showcase.
**Method note (2026-09-08):** the numbers are right but a literal count of
`GlslSdfCompiler().compile_assembly()`'s own output no longer reproduces
them — R1 stage 1 (PR #149) made `compile_assembly` emit one definition
per *distinct* part rather than one per instance, so that count is 62
today, not 161. Re-derive with
`sum(n_instances * compile(part).count('_sdPolygonEdge('))` over the
assembly's distinct parts instead. **Resolved 2026-09-08**: Andrew accepted
the trade on this entry's ~210 ms projection; the laptop's actual measurement
came in lower, at 163.6 ms — see the 2026-09-08 entry above.

### 2026-09-07 — Phase D6's DXF questions: ASCII glyphs, curve identity through the seam, draft-only until exact

**Decided by:** Andrew
**Status:** Done — shipped in PR #143 (curve identity), #146 (R12 backend), #147 (release gate)
**Pointer:** `docs/phase-d6-dxf-design.md` §5, answers recorded in the doc itself

Three questions, all decided as the seat recommended except Q2. **Q1**, glyph
encoding: ASCII control codes for the three symbols R12 actually has one for
(⌀ ° ± → `%%c %%d %%p`); everything else goes out as literal Unicode text, on
the grounds that a reader which cannot decode `\U+2300` still shows something
rather than garbling the sheet. **Q2**, arcs and circles: Andrew took option
(3) over the recommended (2) — carry curve identity through the HLR seam
rather than re-fit or emit as sampled polygons — as its own PR, sized
separately (became PR #143). **Q3**, is DXF releasable: draft-only, as
recommended, and Q2 landing changed what that means — the release gate
(PR #147) is per-sheet, refusing `release(backend='dxf')` while any curve on
the drawing reached the backend as sampled points rather than a real `CIRCLE`
or `ARC`. `export()` (draft) never refuses. Consequence: D6's DXF item is
closed with nothing outstanding.

### 2026-09-07 — The REV cell overflow is fixed by shortening the draft marking

**Decided by:** Andrew
**Status:** Done. Shipped in PR #152 the same day
**Pointer:** `docs/revision-block-2026-09-07/README.md`; `kenforma/drawing/layout/title_block.py`

The title block's `{{revision}}` slot holds 34 characters at 52 mm / 2.5 mm
lettering. `REV ` + `DRAFT — GD&T NOT RELEASE-TYPESET` is 36 — two over —
which has been true on every GD&T sheet since D5 shipped it, unnoticed until
now. Of the three options costed, Andrew chose **option 2: shorten
`DRAFT_GDT_MARKING`** over truncating the rendered cell or widening it. The
shipped text is `'DRAFT: GD&T NOT TYPESET'` (23 characters) — `RELEASE-`
dropped as redundant with `TYPESET`, and the em-dash replaced with a colon
so the combined `REV AA — DRAFT: GD&T NOT TYPESET` (32 characters) does not
read as two em-dashes in one string, leaving two characters to spare at the
longest revision level a sheet is likely to reach. The wording is D5's own
(design doc §6, the refusal it documents), so the change went to Andrew
rather than being edited under him.

### 2026-09-07 — Phase R1: all five design questions decided, per the GPU seat's recommendation

**Decided by:** Andrew
**Status:** Done. Answers recorded directly in the design doc (PR #151)
**Pointer:** `docs/phase-r1-renderer-design.md` §8

Five questions, all decided as the seat recommended:

1. **Mid-tier representation**: a brick-grid SDF for the mid tier, a mesh
   (FlexiCubes) for far only — not both at once. The grid keeps SDF semantics
   (booleans, picking, the current shader keep working); the mesh decouples
   cost from complexity but needs a second render path.
2. **Exactness**: required only for the part under edit, not at every zoom.
   The single question that most affects the design — every cached tier past
   it is an approximation by design.
3. **Impostors**: a billboard first; only build a neural (MLP) impostor if
   the billboard actually misses. The deck's 6× claim for neural impostors is
   unverified and, by the deck's own account, not done anywhere — a research
   risk the critical path to 1M does not need yet.
4. **Platform**: desktop first. Cloud/WebGPU is not a constraint on the
   design — CUDA↔OpenGL interop, which stages 3–5 want, is desktop-only, so a
   cloud requirement would have foreclosed the fastest path.
5. **Scale**: **one million parts stays the explicit target**, decided rather
   than left implicit — 1M and 100k are the same architecture by the
   plateau argument in §5, but 1M forces the impostor tier to be excellent
   rather than merely adequate, so the number matters for how hard that tier
   has to be pushed.

Consequence: R1 proceeds past design with no open questions. Stage 0
(instrumentation, PR #145, with the 8-instance ceiling fixed ahead of it in
PR #144) has now measured the starfighter: **140.039 ms median / 7.1 fps**,
mean 19.7 / median 17 steps per ray (PR #148, `docs/STATUS.md` §3). The step
count is not the constraint — **87.0% of primary rays miss the assembly
entirely**, each still marching ~20 steps, because the BVH prune keeps a
node whenever its box is nearer than the current best distance, which is a
weak bound for a sparse part in a large box. Stage 1 (PR #149) ships one SDF
per distinct part instead of one per instance, and lets a distant BVH leaf
contribute its box distance as a valid lower bound instead of forcing a full
evaluation.

**Stage 1's exit criterion could not survive as written.** It read "the
starfighter under 95 ms, from 140.039." Between Andrew's stage-0 measurement
and stage 1's merge, the starfighter fidelity pass below (PR #150) changed
the model — the compiled scene went from 44 polygon edges to 62 — so
140.039 ms now describes geometry that no longer exists; a fresh absolute
measurement could not distinguish stage 1's effect from the fidelity pass's.
PR #155 replaced it with an A/B comparison, same binary and same (current)
geometry, box-distance bound on versus off (`--bvh-exact-k`): **at least
1.4× frame-time improvement, ~1.8× predicted**. The laptop run producing
that ratio is still outstanding. Stage 2 (PR #157) lifted the pick-id
ceiling from 8 bits to 16 (the instance id now spans the pick pixel's red
and alpha bytes, 0..65,534 usable), then resolved the other ceiling
`MAX_MATERIAL_INSTANCES` had left at 255 — a separate GL 3.3
fragment-uniform budget, not an encoding limit: PR #158 recorded the
decision (**the texture**, over packing the material arrays into vec4s,
because stage 2's own tier index is per-instance data of the same kind
and packing would only be undone again at 10,000 instances) and PR #159
shipped it — one `RGBA32F` texture row per instance, indexed by the
16-bit id. `MAX_MATERIAL_INSTANCES` is gone; `MAX_PICKABLE_INSTANCES`
(65,534, from the pick id) is the only instance ceiling left anywhere in
the renderer. PR #161 then shipped stage 2's actual exit-criterion work,
CPU-side instance culling — a per-instance trace/skip tier riding in that
same texture, padded by the shader's own shadow reach so a culled
instance can never affect a lit pixel. A 1,000-instance scene compiles
(486,307 characters of GLSL); the laptop run against stage 2's ≥30 fps
exit criterion, like stage 1's A/B ratio, is still outstanding — nothing
in R1 is blocked on an undecided question any more, only on those two
measurements.

### 2026-09-07 — Python 3.11 is dropped; 3.12 is the floor

**Decided by:** Andrew
**Status:** Done. Shipped in PR #129 the same day — `setup.py`'s
`python_requires` is `'>=3.12'` and its classifiers list only 3.12
**Pointer:** `setup.py`; `.github/workflows/ci.yml`

Consequence: the laptop is now the only test machine and it has one 3.12
env, so 3.11 stopped being something anyone could actually verify. `INSTALL.md`
should be checked for the same "3.11 or 3.12" wording next pass.

### 2026-09-07 — CI moves off hosted minutes: gitleaks stays hosted, everything else runs on the laptop

**Decided by:** Andrew
**Status:** Done. Shipped in PR #129 the same day
**Pointer:** `.github/workflows/ci.yml`; `docs/team-plan.md` §4.4

The account's hosted-runner quota (2,000 minutes/month, raised to 3,000 the
same day) ran out mid-round from parallel seats each running all six checks
on every push — every `ci.yml` run from #269 on failed in seconds, the quota
refusing to start a job rather than a code failure. Rather than raise the cap
again next month, `ci.yml` now runs one hosted gate — gitleaks, the one check
that must run somewhere token-scanning does not depend on which machine is
free — and everything else (lint, the pure-Python tier, `occ`, `gpu`/
`display`/`latex`) moves to Andrew's self-hosted laptop runner via
`hardware.yml`'s "quick" and "full" jobs under `pytest-xdist -n 8`.
Consequence: the recurring hosted-minutes cost does not recur next month;
the laptop's queue (`docs/STATUS.md` §4 item 1) absorbs what hosted CI used
to do, so its depth is now everyone's problem, not a per-PR nuisance.

### 2026-09-07 — The view-frame defect is fixed before D6 builds anything on it

**Decided by:** Andrew, on the drawings seat's recommendation
**Status:** Done. **PR #115 fixed both halves** — the reflection (negating the
sheet's 2D `y`) and the alignment (correcting `screen_right`/`VIEW_UP` to the
project's own front-face convention) — and merged. `docs/STATUS.md` §4 item 18
is closed. **The front-faces-+Y half of that alignment is superseded by
the 2026-09-27 entry** (FreeCAD / NX / Fusion Z-up). The reflection fix
stands.
**Pointer:** `docs/drawing-view-frame-2026-09-07.md`; PR #98 (the finding,
later corrected); PR #112 (the correction and a projector refactor); PR #115
(the fix, merged)

Every canonical view's screen frame comes from whatever `gp_Ax2` returns for a
bare look direction, not from a Y14.3 rule. **#112 corrected #98's own claim**:
it is not just `top`/`bottom` mirrored left-to-right — `gp_Ax2` is right-handed
about its look direction while a screen frame is right-handed about the vector
back toward the viewer, so **every canonical view is a mirror image of the
part**, and separately, `front`'s and `top`'s screen-horizontals are different
world axes, so no multi-view sheet can be laid out either. Both findings stand
without needing a front-face convention. Decided: fix before D6, rather than
let an assembly drawing — multi-view by nature — stand on the same wrong
layer. **The reflection fix itself is not yet applied** — it needs either
building the projector about `-look` or flipping the sheet's 2D `y`, and both
change every drawing's appearance, so #115 stages it as a draft for Andrew to
choose and confirm rather than merge as code. Consequence, once it lands:
every existing view rotates or mirrors and every hand-placed annotation
position in the three shipped `.kendraw` files, including the released
`bracket_gdt`'s GD&T datums, has to be re-placed against the corrected frame.

### 2026-09-07 — Phase D6 assembly drawings: BOM identity, the hash field, part number/description, one balloon per row

**Decided by:** Andrew
**Status:** Active — drawings seat unblocked for implementation
**Pointer:** `docs/phase-d6-assembly-drawing-design.md` §7

All four questions decided as the seat recommended. **Q1**, what makes two
instances one BOM row: the source path, with a warning when two rows happen to
share a geometry hash rather than the sheet silently merging them. **Q2**, the
assembly hash: its own field, separate from the part hash, so a stale-assembly
error can say whether a part moved or a pose moved. **Q3**, part number and
description: on the `Part`, not the assembly file, so two assemblies cannot
disagree about a part's own number. **Q4**, balloons: one per BOM row by
default, with the author able to add a second explicitly. Consequence: Q3 is a
kernel-seat change to `Part.__init__` that the BOM table depends on.

### 2026-09-07 — Phase U1: mate-by-picking is the top UI priority

**Decided by:** Andrew
**Status:** Active — dispatched to UI, GPU (face-level picking), and kernel
(a `NamedFace` → local normal/point helper, `Part.part_number`/`description`)
**Pointer:** `docs/phase-u1-direct-manipulation-outline.md` item 1

Pick-two-faces-get-a-mate is prioritized over the rest of the U1 outline, with
its three open questions decided: new mate text is inserted **beside the
existing mates**, not appended at end of file; the palette offers **all six**
mate kinds, not just the three in current use; the live preview **solves the
whole assembly** rather than just the two picked instances, trading speed for
a preview that cannot misrepresent the result. Consequence: today's picking
resolves to an instance, not a face — the GPU seat's face-level picking is the
long pole this depends on.

### 2026-09-07 — Phase S1 STEP import stays deferred

**Decided by:** Andrew
**Status:** Superseded by 2026-09-15 — Promote AIDL + CADENA; unpark STEP S1 (scheduling only; outline §4 answers stand)
**Pointer:** PR #105 (open), `docs/phase-s1-step-import-outline.md`

Read and set aside rather than picked up this round — nothing in the outline
is wrong, there is simply higher-priority work (the view-frame fix, D6, U1)
ahead of it. **Unparked 2026-09-15** after Andrew re-confirmed via Lead.

### 2026-09-07 — Seats P and Q have rolled to Sonnet 5

**Decided by:** Andrew (the policy below; recorded here as completed)
**Status:** Active — both rollovers done
**Pointer:** `docs/team-plan.md` §2; `docs/handoffs/seat-planner-2026-09-07.md`; PR #102

The model-per-seat cost policy below was scheduled to take effect "at their
next rollover." Both have now rolled: this session is the planner seat's
Sonnet 5 replacement, and seat Q rolled the same round (PR #102).

### 2026-09-07 — Cost policy: model per seat, and a 300k-token rollover threshold

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/team-plan.md` §2 (model per seat), §4.4 (the two cost rules), §7 (threshold)

**The evidence first, because the policy should be re-derivable.** Across
roughly 90 merged PRs through round nine, cache-read tokens exceeded output
tokens by more than 400:1 on the busiest seat. Cost here is dominated by
carrying context forward, not by generating text.
Every rule below follows from that one number.

1. **Model per seat.** Opus 5 stays where judgement is the work: kernel, OCC,
   drawings, GPU, AI/collaboration, and the lead on Fable 5.1. **P and Q move to
   Sonnet 5 at their next rollover.** Mechanical follow-ups — a docstring fix, a
   reconciliation merge, a coverage re-baseline, a doc sweep, a handoff
   verification — go to **fresh short-lived Sonnet 5 sessions** rather than
   waking a long-context Opus one. The saving is the context, not the model.
2. **The rollover threshold drops to about 300k tokens**, from about 70% of the
   window. The rest of §7 is unchanged: the threshold moved, the handoff did not.
3. **PR bodies at most 400 words plus tables**, and **the OCC tier run once
   before pushing** (§4.4).

**Consequence, recorded so it is not a surprise:** the planner seat rolls first
under this policy, in this round, and its replacement is a Sonnet 5 session.

### 2026-09-07 — The fourteen constructed GD&T symbols are confirmed

**Decided by:** Andrew, against ASME Y14.5-2018
**Status:** Active — **§11.6 closed**
**Pointer:** `docs/phase-d5-gdt-design.md` §11.6

The symbols D5.6 constructs from TikZ primitives are the shapes the standard
draws. This was the last open item in Phase D5, and the only one no test could
answer.

### 2026-09-07 — The licence line is "Proprietary — Andrew Duggleby"

**Decided by:** Andrew
**Status:** Active
**Pointer:** `README.md`

The rights holder, following the independence decision. Recorded because it is
the one thing in the sweep that a doc seat could not settle on its own.

### 2026-09-07 — The organisation name becomes project configuration

**Decided by:** Andrew
**Status:** Active — UI seat, round ten
**Pointer:** `docs/STATUS.md` §4 item 16

A `kenforma.toml` with an `[organisation]` `name`, replacing the hard-coded
default in the title block and the STEP header. **The shipped default is the
literal placeholder `<org name>`** — not a real organisation and not an empty
string, so an unconfigured drawing says plainly that it is unconfigured rather
than quietly claiming someone.

The `QSettings` key becomes `Kenforma` **with a migration**. That half was never
a rename: the old key holds users' API keys and git tokens, so changing it
without moving the contents would orphan stored credentials.

### 2026-09-07 — Y14.5 and the per-organisation rubric both stay

**Decided by:** Andrew
**Status:** Active — re-confirmed after the independence change
**Pointer:** `docs/drawings-architecture.md` (note on framing)

Both assumptions flagged in the independence sweep are re-confirmed rather than
inherited. The target market is restated as **US aerospace and broader US
engineering**, which keeps Y14.5 as the locked standard, and the per-organisation
rubric approach stays as designed.

### 2026-09-07 — The D1 design doc is corrected in place

**Decided by:** Andrew
**Status:** Active — kernel seat, round ten
**Pointer:** `docs/STATUS.md` §4 item 5; PR #76

Corrected, not annotated as superseded. Later phases read that document as a
specification, so a reader who reaches §C4 should find the form that works
rather than the one that cannot detect a dimension change plus a note saying so.

### 2026-09-07 — The NOTES overflow is fixed by wrapping

**Decided by:** Andrew
**Status:** Active — drawings seat, round ten
**Pointer:** `docs/STATUS.md` §4 item 17

Wrap, rather than shrink-to-fit or truncate. Truncating loses content silently,
which is the failure mode the skip-parity work exists to prevent; shrinking
trades legibility on a printed sheet for layout convenience.

### 2026-09-07 — Handoff notes go on their own branch

**Decided by:** the lead, on QA's wording
**Status:** Active
**Pointer:** `docs/team-plan.md` §7

A rollover handoff note is its own PR on its own branch, not folded into the
seat's last work PR. The note is the artefact the lead checks against the tree
before archiving a session, so it has to be reviewable on its own — a note buried
in a code PR gets read as commentary rather than as a claim that needs verifying.
The first two rollovers bore this out: **QA's independent check of the OCC note
found real defects** (PR #66), and the OCC pickup then found the note's hotspot
expectation wrong. Neither would have surfaced from a note reviewed as part of
someone else's diff.

### 2026-09-07 — The two runner fixes ship with the starfighter example

**Decided by:** the lead
**Status:** Active
**Pointer:** PR #86

Two `_runner.py` defects were found by building the showcase example — a re-solve
that discarded the file's declared backend, and an assembly touching a `Part`
being reported as a part file. They ship in the same PR as the example that
found them rather than being split out, because the example is the regression
test for both.

### 2026-09-07 — Kenforma is developed independently of any one organisation

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/drawings-architecture.md` (note on framing at the head)

Kenforma is no longer developed as one company's internal tool. The docs have
been swept so that no document assumes a particular organisation as the
customer, the vendor context, or the source of standards; where a decision was
justified by a fact about that organisation, **the decision stands and only the
justification is restated in general terms**.

Earlier entries in this log are **not** rewritten — they record what was decided
and why at the time, and that record is the point. Two decisions rest on
assumptions about the user that this change makes worth re-confirming rather
than inheriting:

- **Y14.5 as the locked standard** assumed a US-aerospace-primary market. If
  that is no longer the primary market, ISO 1101 deserves reconsideration
  rather than remaining a designed-but-unbuilt swappable surface.
- **The per-customer rubric approach** assumed an organisation small enough to
  have one coherent design language — the document said so outright, and used
  it to argue kenforma can beat commercial auto-dimensioning. That argument is
  weaker for a larger or more heterogeneous user base.

Neither is changed here. Both are flagged for Andrew.

### 2026-09-07 — The geometry hash serves both change detection and drawing relevance

**Decided by:** Andrew
**Status:** Active — kernel seat, round nine
**Pointer:** `docs/phase-d6-outline.md` §4

The full-part geometry hash is built with **per-feature and per-face
components**, which lets one structure answer both questions: change detection
is the digest over all components, drawing relevance the digest over the subset
a drawing references. This removes the need for a separate annotation-graph walk
and retires the conservative fallback that treated every geometry-hash mismatch
as drawing-relevant.

Assigned to the kernel seat, so it leaves Phase D6's scope.

### 2026-09-07 — DXF export is R12 polylines first

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/phase-d6-outline.md` §4

Dimensions exploded to lines and text, in the format every CAM package reads.
R2013 with layers, blocks and true `DIMENSION` entities remains available later
if a downstream vendor asks for editable geometry; the backend ABC does not
constrain the document type, so nothing is foreclosed.

### 2026-09-07 — Revision letters are recorded, never gating

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/phase-d6-outline.md` §4

Revision letters are recorded on the sheet and in history. `release()` does not
refuse to overwrite an already-released revision and there is no sign-off chain.

**This narrows the architecture doc's older framing**, which bundled the
revision letter together with released mode's hard error on a stale drawing.
The hash check stays and still errors; the revision letter is a record. Those
are now separable, and D6's design doc should say so rather than leave the
bundled description standing.

### 2026-09-07 — The git-mirror export-control gap is closed by a per-classification mirror

**Decided by:** Andrew
**Status:** Active — AI seat, round nine
**Pointer:** `docs/phase-c1-collaboration-design.md`

The mirror lives **under the controlled root, one per classification**, so a
controlled part cannot reach an uncontrolled mirror path. This follows the same
principle as the cache decision — no default location for controlled content,
and the classification decides the path rather than the caller.

### 2026-09-07 — Per-task branches are allowed for every seat

**Decided by:** the lead
**Status:** Active — from round nine
**Pointer:** `docs/team-plan.md` §4.4

A seat may open `seat/<name>-<task>` branches rather than working only on
`seat/<name>`. This removes the round-eight problem where a second unit of work
had to stack on an open PR or wait for it to merge. The one-branch rule existed
to keep review simple; per-task branches keep it simpler, because each PR is one
unit of work again.

### 2026-09-07 — C1.d refuses cross-repo inserts only; local inserts escalate

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/phase-c1-collaboration-design.md`; STATUS §2 Collaboration

The classification boundary raises `ClassificationBoundaryError` for a
**cross-repo** insert that would pull a controlled part into an uncontrolled
assembly. A **local** insert across the same boundary does not refuse — it
**escalates** the assembly's classification instead. The asymmetry is
deliberate: crossing a repository boundary is the case where the other side may
not be entitled to the geometry at all, and refusing is the only safe default;
locally, both sides are already in one controlled tree, so escalation is
correct and refusing would just be obstructive.

### 2026-09-07 — Plane visibility resets on re-run

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/ui-backlog.md`

Sketch-plane visibility is per-run state and resets when the part is re-run,
consistent with the scratchpad rule decided the day before. Not a bug to be
fixed later — the behaviour is the decision.

### 2026-09-07 — Surface callout default offsets stay at 18 mm / 12 mm

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/phase-d5-gdt-design.md` §11.2

The default leader offsets for surface callouts stay as drafted. Named
constants, so a later customer rubric can override them without touching
call sites.

### 2026-09-07 — Coverage owners, and two module reassignments

**Decided by:** the lead
**Status:** Active
**Pointer:** `docs/team-plan.md` §4.4 (ownership is directory-based)

Coverage gaps get named owners rather than sitting unassigned. Two modules
move: **`collab/` to seat 6**, and **the catalogue modules to seat 1**. Both
follow the standing rule that ownership is directory-based, so the moves are
recorded here rather than argued each round.

### 2026-09-07 — OCC and drawings roll at the end of round eight

**Decided by:** the lead, on this seat's round-seven proposal
**Status:** Active — scheduled
**Pointer:** `docs/team-plan.md` §7

The first two session rollovers are **seat 2 (OCC)** and **seat 3 (drawings)**,
at the end of round eight, each with a handoff note. The drawings seam is
**between D5.5 and D5.6**, because D5.6 validates against the spike rather than
the Python model and is the natural place for a new session to pick up. The
**at most two rollovers per round** limit is adopted as proposed.

This takes the order §7 proposed rather than ranking by context percentage —
the ranking was by what breaks if a session degrades, and the lead kept it.

### 2026-09-06 — Concentric mates mean full axis coincidence

**Decided by:** Andrew
**Status:** Active — **in flight**, GPU seat (routed there end to end, see below)
**Pointer:** `kenforma/assembly/`

A concentric mate constrains the two axes to be genuinely coincident — all three
cross-product components — rather than the weaker condition it enforced before.
Consequence: this changes solved geometry for any assembly relying on the looser
reading, so it lands with its callers swept, the way the `mate_offset` sign fix
did in PR #15.

### 2026-09-06 — TeX Live is installed on the laptop runner

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/phase-d5-gdt-design.md` D5.6/D5.7

Follows from the round-six decision that `latexmk` and TeX Live are acceptable
release dependencies. Consequence: D5.6's `latexmk` smoke test and D5.7's
golden-file `.tex` comparison have a machine to run on, so the two commits the
D5 plan names as its risk are no longer gated on tooling — only on the work.

### 2026-09-06 — Per-run UI state is a scratchpad, and the UI says so

**Decided by:** Andrew
**Status:** Active — **in flight**, UI seat
**Pointer:** `docs/ui-backlog.md`

State that lives for one run of the app is not persisted and is not promised to
be. The decision is as much about wording as behaviour: the UI must say this
**consistently**, so a user never has to guess which panel remembers and which
forgets. Consequence: the two UX calls that had been open since round three are
settled with it — **accepted auto-dim snippets land at the cursor**, and there is
**no automatic re-run** of auto-dim after an insert.

### 2026-09-06 — The `hardware.yml` changes go to Andrew as a draft, not a push

**Decided by:** the lead, following the standing rule
**Status:** **Applied.** PR #45 merged as `9b439ed`; the four changes are live in
`.github/workflows/hardware.yml` on `main`
**Pointer:** PR #45; `.github/workflows/hardware.yml`; `docs/draft-workflows/hardware.yml`

Four changes to the live hardware workflow — a mate-solver benchmark step, the
`dev` extra, per-commit push groups so a burst of merges stops discarding
intermediate runs, and `actions/checkout@v5` — were staged under
`docs/draft-workflows/hardware.yml` in PR #45 because **no seat and not the lead
can push under `.github/workflows/`**. Andrew applied them on merge: `9b439ed`
landed both the draft, kept under `docs/` for reference, and the live workflow.

**Correction to the round-six record.** The `dev` extra does *not* carry `osqp`.
`osqp` is declared in the `gpu` extra (`setup.py`, extras_require), which this
workflow does not install; `dev` carries `hypothesis`, `black`, `ruff`, `mypy`
and `matplotlib`. So PR #45 leaves the laptop's two sparse-mate-solver skips
exactly where they were — see STATUS §4 item 1. Earlier text in this seat's
round-six pass, and the body of PR #49, said the `dev` extra was what stopped
`osqp` skipping. It was not.

### 2026-09-06 — Routing calls for round seven

**Decided by:** the lead
**Status:** Active
**Pointer:** `docs/team-plan.md` §4.4 (ownership is directory-based)

Four assignments that cross a seat boundary, made explicitly rather than left to
whoever reached the file first:

- **D5.1 is written by the drawings seat** as a declared cross-directory change,
  even though `geometry/datum.py` is kernel territory. D5.1 is the substrate the
  rest of D5 sits on, and splitting it from the seat building D5.2–D5.5 would
  cost more in handoff than the boundary is worth.
- **The concentric and angle-mate fixes are written by the GPU seat end to end**
  into `kenforma/assembly/`. That seat owns the sparse solver those mates run
  through, so it holds the context the fix needs.
- **UI re-exports plus a menu smoke test are approved** — the UI seat may add the
  re-export surface its tests need.
- **Snippets land at the cursor; no automatic re-run** of auto-dim after an
  insert (Andrew's call, above).

### 2026-09-06 — Phase D5: all six open questions decided

**Decided by:** Andrew
**Status:** Active. D5 is unblocked for implementation
**Pointer:** `docs/phase-d5-gdt-design.md` §10

1. **The bracket's datums are A = `Boss1.bottom`, B = `Boss1.side_3`,
   C = `Boss1.side_0`** — the drawings seat's reading confirmed. A is the
   mounting plane, B the X-low edge the hole pattern is located from. D5.8 needs a
   real GD&T drawing to sweep, and §7 of the design says the software must not
   choose datums; this is the engineer choosing them.
2. **`Drawing.release()` refuses GD&T on a non-TikZ backend.** A plain-font
   characteristic symbol is not release typography, and the release gate is what
   makes the document controlled. The cost — no release without TeX Live — is
   accepted rather than softened to a warning.
3. **A datum on a split face is an error, never migrated.** Migration is more
   convenient and can silently move a reference frame; that is a controls question,
   and the answer is re-declare.
4. **Composite frames ship in D5**, not deferred to D6. Roughly a day across D5.2
   and D5.3, taken now on the expectation that hole patterns will want them.
5. **`latexmk` and TeX Live are acceptable release dependencies.** The
   alternatives — bundling a TeX distribution, or reimplementing TikZ in Python —
   are more work for worse output. The machine that cuts releases may assume a TeX
   install.
6. **All five Y14.5-2018 claims confirmed** against Andrew's copy: a frame attaches
   to a feature or a dimension and never to a bare point; form tolerances take no
   datum references; a frame carries at most three datum references; `I`, `O` and
   `Q` are unavailable as datum letters; there are 14 geometric characteristics.

Consequence: the entity model in §4 keeps its shape, so D5.2 can be built as
designed. Item 6 also settles a standing asymmetry — the dimensioning citations
already in the codebase came from Andrew, while these were the drawings seat's
reading; they are now his too.

### 2026-09-06 — The hardware job stays on offscreen Qt

**Decided by:** Andrew
**Status:** Active. A manually-triggered real-display job is a later item, drafted this round by QA
**Pointer:** `docs/team-plan.md` §3; `.github/workflows/hardware.yml`

`QT_QPA_PLATFORM=offscreen` remains how the laptop job runs the `display` tier, so
the automatic run stays fast and deterministic. A real-display job is drafted but
manually triggered, and **Andrew runs real-GPU tests on his laptop on request**.

Consequence, and the reason this is written down rather than assumed: the
`display` tier proves the widgets construct and behave, not that anything renders
correctly on a screen, and the `gpu` tier proves CUDA is present and the tests
pass, not that any frame rate holds. `docs/STATUS.md` §3 keeps both under
"unverified" for exactly that reason, and this decision is why they stay there.

### 2026-09-06 — Phase C1: all six open questions decided

**Decided by:** Andrew, on the coordinator's recommendation — the planner seat's
recommendations accepted verbatim
**Status:** Active. C1 is unblocked for design; **C1.d is hard-gated** on the
classification work, which shipped in PR #25
**Pointer:** `docs/phase-c1-collaboration-design.md` §Planner review

1. **No flag override** for a controlled part in an uncontrolled assembly. The
   consuming assembly declares its own classification — a header is diffable and
   reviewable where a flag is shell history. `export_step(allow_itar=True)` is the
   outlier that predates the policy, not the precedent to match.
2. **No default cache path for controlled parts.** `KENFORMA_CACHE_DIR` is
   honoured; the controlled path is a separate setting with no default, so an
   unset value is an error rather than a silent write to `$HOME`.
3. **`ref` is required**, not defaulted to `main`. A pin without a ref is a
   dependency whose intent is unstated; stricter is easy now and impossible later.
4. **`file://` is first-class**, with the same classification check as any
   transport. The risk is a property of the part, not the scheme, and test-only
   would mean the tests exercise a path users do not.
5. **Classification is re-verified on every load from cache**, and the pin records
   the classification at pull time. Any divergence is a hard error. This catches
   local tampering and a hand-edited cache, not just upstream drift.
6. **`kenforma pull` refuses in CI by default** when `CI` is set, overridable only
   by an explicit variable a human sets on that runner. A developer has been
   cleared to hold the data; a hosted runner has not, and that extraction is not
   recoverable.

### 2026-09-06 — Revolves get per-segment names `.lateral_0..N`

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. **Shipped in PR #36** — `.lateral_0..N` with `.lateral` aliasing the outermost segment for one release
**Pointer:** PR #36; `docs/face-binding-status.md` §4

A revolve names one `.lateral` however many faces it sweeps: `nozzle` builds 130
OCC faces against 1 name. Segments are named `.lateral_0` through `.lateral_N`,
with `.lateral` kept as an alias for the **outermost** segment for one release —
the same deprecation shape the `mate_offset` → `mate_distance` rename used, and
the same 1-to-many decision the annular `.lateral_outer` / `.lateral_inner` split
settled for circles. Consequence: this is a named-face contract change, so it
lands with the alias and a release note, not as a silent rename.

### 2026-09-06 — The GPU seat is spawned

**Decided by:** Andrew
**Status:** Active. Seat 4 is live on branch `seat/gpu`
**Pointer:** `docs/team-plan.md` §2

Seat 4 was held back through rounds one to four so the coordinator's attention
and the merge queue stayed manageable. It starts on the **sparse mate solver**.
The work is verifiable from day one — the laptop runner has reported the GPU tier
on every PR since round one — which is the condition the earlier deferral was
waiting on. Consequence: the "measure something" item is now owned; every GPU
performance figure in `ROADMAP.md` is still unmeasured until this seat produces
one.

### 2026-09-06 — Classification is attached to the Part and Assembly by the runner

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. **Shipped in PR #25** — and it exposed a second, worse bug; see below
**Pointer:** PR #25; the two bugs it uncovered are in `docs/STATUS.md`'s resolved list; `docs/phase-c1-collaboration-design.md` §ITAR

Every export-control gate reads one source: the `# Classification:` header the
runner already parses, attached to the object it builds. Today `export_step`
checks `getattr(part, '_classification', None)` and **nothing in `kenforma/`
ever sets it** — verified: `KenformaRunner().run('examples/nozzle.kenforma')`
reports `Classification.ITAR` while `hasattr(result.part, '_classification')` is
`False`, so *Export STEP…* writes a controlled part with `allow_itar=False` and
no error. `Assembly.classification` has the matching hole: it returns `'ITAR'`
only if an inserted file's *name* contains "itar", never reading the header.

Consequence: this is the prerequisite for C1.d's cross-repo boundary rule, and
it makes an existing, correct gate start working rather than adding a new one.
`kenforma.ai`'s gate already avoids the trap by reading the file header.

### 2026-09-06 — Annular profiles build as rings

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. **Shipped in PR #24**
**Pointer:** `docs/face-binding-status.md`

The evaluator built an annular sketch as a solid disc, so the inner cylinder the
`.lateral_inner` name referred to did not exist. Naming and geometry now agree:
the profile builds as a ring, volumes verified, and all three of the new OCC
faces bind. The lesson is recorded in the status doc — when the predictor is
already right, the way to move the binding number is to fix the geometry, not to
predict harder.

### 2026-09-06 — Both drawing backends keep rendering on a bad anchor, and record the skip

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. **Shipped in PR #29** — skip parity, a strict mode, and `coffee_mug` re-anchored so it renders 66.040
**Pointer:** PR #29; PR #21

One unresolvable anchor should not cost the sheet, and it should not matter
which format you asked for. Today SVG catches `UnboundFaceError` per annotation
and renders on with the dimension silently absent, while PDF has no per-annotation
catch and the same anchor kills the whole render. Both backends will keep
rendering **and record the skip in the result**, so `result.success` stops being
true for a sheet that lost a dimension, with a **strict mode for CI** that turns
a recorded skip into a failure. Consequence: the drawings sweep can assert on the
result instead of scraping logs and grepping the SVG for placeholders.

### 2026-09-06 — Span dimensions anchor on visible edges and corners, not side-face centroids

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. **Shipped in PR #23** — all nine bracket intents now resolve and render, and every rendered value matches its stated comment
**Pointer:** PR #23; PR #16's "Blocker found"

`linear_rule` picks the view perpendicular to the span axis, which is precisely
the view where both bounding faces are edge-on and project to a line with no
centroid. A bbox-span dimension anchored on its two bounding-face centroids
therefore cannot render — for any part, in any view — and the renderer skips it
with a caught warning, so it reads as success. Anchoring on the visible face's
edges or corners is the repair. Consequence: it changes what auto-dim emits,
which is why it is a decision rather than a bug fix.

### 2026-09-06 — `thread_hole` loses its plane default; the entry face must be named

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. **Shipped in PR #22** — the plane argument is explicit
**Pointer:** PR #22; PR #15 backlog item 1

`plane=self.XY_plane` composed with `cut_extrude`'s negative-normal travel into
a hole that silently removes nothing, for any part extruded +Z from XY — which
is nearly every kenforma part. `tapped_flange` is what that trap looked like in
the field: four bores cutting downward into open air, a well-formed feature tree,
and a suite that could not catch it. The alternative — teaching the helper to
infer the host's extent — was rejected: at declaration time there is no geometry,
only a feature tree, and it would silently override an explicit `plane=`.
Consequence: a required argument, so the failure moves from silent to loud.

### 2026-09-06 — Annular cuts keep `wall_outer` / `wall_inner` naming

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. Settles the judgement call PR #15 raised for the OCC seat
**Pointer:** PR #15 commit 3; `docs/face-binding-status.md` §3.2

The extrude side of the split shipped as `.lateral_outer` / `.lateral_inner`.
For cuts, `cut_extrude`'s own vocabulary is `.wall` / `.wall_<i>`, so an annular
cut emits `wall_outer` / `wall_inner` rather than borrowing the extrude's noun.
No shipped part has an annular cut, so nothing is renamed today; this fixes the
name before a part forces it.

### 2026-09-06 — `autodim_for_kendraw` becomes the single entry point

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. **Shipped in PR #23** as `kenforma/drawing/autodim_api.py`; `run_autodim_subcommand` is now a printer over it
**Pointer:** PR #23; PR #12's "The refactor I'd like"

One function returning an `AutodimRun` — text, intents, notes, classification,
errors — with `run_autodim_subcommand` as a thin printer over it, called by both
the CLI and the UI. Two things it fixes: the panel stops parsing formatted text
back into blocks (a coupling the UI seat would rather delete than keep testing),
and the author's `.kendraw` executes once instead of twice, since the gate probe
and the pipeline currently each execute it.

### 2026-09-06 — CI's cancel-in-progress applies to pull requests only

**Decided by:** Andrew
**Status:** Active. **Andrew edits the workflows by hand — seats cannot push them**
**Pointer:** `.github/workflows/ci.yml`; `docs/team-plan.md` §4.2

`concurrency: cancel-in-progress` is right for a PR branch, where only the tip
matters, and wrong for `main`, where every merge commit is a release candidate.
Round two proved it: six merges landed within 20 seconds and the `ci` run for
`8ed7c48` was **cancelled** mid-flight by the next merge, so that commit on
`main` has no CI result at all and never will. Consequence: merges to `main`
should still be spaced, and the workflow change is Andrew's to make.

### 2026-09-06 — Git history is not rewritten

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. Closes open question 1 from the first pass of this log
**Pointer:** `docs/STATUS.md` §4

History is not rewritten. Rewriting `main` would invalidate every existing
clone, which costs more than it buys.

### 2026-09-06 — `DESIGN.md` §2–§4 get rewritten for strict units

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. Done in the same pass that recorded this entry
**Pointer:** `DESIGN.md`; `docs/tier-1.5-strict-units-design.md`

Those sections documented the AST transformer deleted in Tier 1.5 Phase E.
Rather than leave them as history behind a banner, they are rewritten so
`DESIGN.md` is a current reference again. §5 and §6 are unchanged; §7 remains a
pointer to `ROADMAP.md`. Consequence: `DESIGN.md` is now a document that has to
be maintained, not an archive that can drift.

### 2026-09-06 — The `--ai` ITAR gate is enforced, closing the policy/code gap

**Decided by:** resolved by implementation (PR #8), under the 2026-05-14 policy
**Status:** Active. Supersedes the "warning, not a gate" entry of 2026-05-20
**Pointer:** `kenforma/ai/_policy.py`

`ITAR CONTROLLED` and `CLASSIFIED` parts are hard-disabled at the API level for
the cloud path, matching `export_step(allow_itar=False)`. Both callers — the
app's AI panel and auto-dim polish — go through `kenforma.ai`, so the gate
cannot be bypassed by using one entry point instead of the other. Policy and
code now agree; the 2026-05-20 entry below is the record of the eleven weeks
they did not.

### 2026-09-06 — `mate_offset`: the formula changes to match the docstring

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. **Shipped in PR #15** (2026-09-06)
**Pointer:** PR #15 commit 1; raised in PR #6's backlog

The docstring says a positive offset means the faces are separated along face
A's normal. The residual `dot(a.point - b.point, a.normal) - offset` is
negative in exactly that arrangement. **The formula moves, not the docstring** —
the documented meaning is the intended one. Callers were swept in the same PR,
because this changes solved geometry for every existing use. Proof the flip is
right: `rocker_arm`'s solved transforms came out **bit-identical** to the
pre-change baseline — the sign flip and the example's flipped value cancel
exactly.

### 2026-09-06 — `mate_offset` is renamed `mate_distance`

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. **Shipped in PR #15** (2026-09-06), with the `SKILL.md` mate section updated in the same PR
**Pointer:** PR #15 commit 2; PR #6

`mate_offset` becomes `mate_distance`, the industry-standard spelling
(SolidWorks, Onshape), with `mate_offset` kept as a deprecated alias for one
release. `rocker_arm` calling a `mate_distance` that never existed is what an
author guessing that name looks like; the API moves to meet the guess.
Consequence: `skills/kenforma-author/SKILL.md` must change in step, or this
recreates the API/doc gap that caused the original bug.

### 2026-09-06 — Annular profiles get `.lateral_outer` and `.lateral_inner`

**Decided by:** Andrew, on the coordinator's recommendation
**Status:** Active. **Shipped in PR #15** (2026-09-06) on four features across three examples
**Pointer:** PR #15 commit 3; `docs/face-binding-status.md` §3.2

Two concentric circles produce two OCC cylinders, and D1 names one `.lateral` —
a name that cannot bind, because it stands for two faces. Splitting it is a
**named-face contract change**: identifiers are the API that `.kendraw` files
and the binder both reference. Unblocks 4 faces immediately, and moves the UI's
unpredictable-kind test to its ellipse case only.

### 2026-09-06 — The named-face inspector stays visible by default

**Decided by:** Andrew
**Status:** Active
**Pointer:** `kenforma/ui/named_face_panel.py`; PR #7

The inspector docks visible rather than behind a menu item, with a View-menu
toggle to hide it. Named-face identifiers were the D2 ergonomic gap — an author
had to read the propagation code to learn them — and a panel nobody opens does
not close that gap.

### 2026-09-06 — The GPU seat stays unspawned until the current round is in

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/team-plan.md` §2 (seat 4), §4.5

Seat 4 waits. Its work is now *verifiable* — the laptop runner reports the GPU
tier on every PR — so this is a sequencing call about coordinator attention and
merge queue depth, not a capability gap. Round two's in-flight work across
seats 1, 3 and 5 lands first.

### 2026-09-06 — Every seat on the Kenforma team is a Claude Code agent

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/team-plan.md` §6, §2

Nine seats — coordinator, planner, QA, and six programmer seats — each a
long-lived Claude Code Remote session on its own branch. The coordinator runs on
Claude Fable 5.1; every other seat runs on Claude Opus 5. Consequence: pausing a
seat is free (archive the session, respawn from its branch), and every seat's
charter has to be written down, because a session is the only place its context
lives.

### 2026-09-06 — Sessions use the environment's configured access

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/team-plan.md` §1 risk 4 and §6

Sessions push with the normal remote and no token goes in a URL, a script, a
doc, or a commit.

### 2026-09-06 — GPU, OpenGL and OCC verification runs on Andrew's laptop; no cloud GPU spend

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/team-plan.md` §6; `docs/self-hosted-runner.md`

QA installs a GitHub Actions self-hosted runner on Andrew's NVIDIA laptop, which
already runs the full stack, so the hardware tiers report on PRs automatically.
Manual runs by Andrew are the fallback until it exists. Consequence: until the
runner is installed, every GPU, display, and OCC claim in the docs is
unverifiable in CI — which is why `docs/STATUS.md` §3 carries an explicit
unverified list.

### 2026-09-06 — Claude is the embedded AI, but the AI seat builds a provider interface first

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/team-plan.md` §6, §2 seat 6

Claude is the AI agent for testing and use now. Other providers get linked as
need and cost dictate, so seat 6's first job is a provider interface with Claude
as the default backend, shared by `ui/ai_panel.py` and
`drawing/autodim/_polish.py` — not an Ollama-only path. Consequence: the Ollama
work that has been "next, ~2 hours" since May 2026 is now explicitly *behind*
the interface, not instead of it.

### 2026-05-20 — Auto-dim AI polish is opt-in, default off, Haiku by default

**Decided by:** Andrew (recorded as "locked from the user's call")
**Status:** Active
**Pointer:** `docs/phase-d4-3-ai-polish-design.md` §"Decisions locked"; commit `8280a02`

Three linked calls. The official `anthropic` SDK rather than raw requests. A
minimal generic Y14.5 prompt, with the per-customer rubric deferred to a later
commit. And `--ai` off by default, so no invocation makes a surprise network
call or spends money; passing `--ai` without a key is a clear error rather than
silent degradation to deterministic output. Default model `claude-haiku-4-5`,
overridable with `--model`. Consequence: the deterministic auto-dim phase must
stand on its own, because most runs never reach the AI.

### 2026-05-20 — Cloud-LLM ITAR gate ships as a warning, not an enforced block

**Decided by:** Andrew, at D4.3 scoping
**Status:** **Superseded** by "The `--ai` ITAR gate is enforced" (2026-09-06). Kept as the record of the gap
**Pointer:** `docs/phase-d4-3-ai-polish-design.md` §"ITAR gate"; commit `8280a02`

D4.3 shipped a once-per-invocation printed warning that the part is being sent
to Anthropic's API, with automatic classification-based gating deferred to
"future work". The drawings architecture decision below calls for the cloud path
to be *hard-disabled* on `ITAR CONTROLLED` parts at the API level, the way
`export_step(allow_itar=False)` already is. Consequence at the time: policy and code
disagreed for eleven weeks, and `--ai` on a controlled part was prevented by
the operator reading a warning rather than by the tool. Closed by PR #8 on
2026-09-06.

### 2026-05-14 — Cloud-LLM policy: graduated, with explicit opt-in

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/drawings-architecture.md` §"Resolved decisions" item 5; commit `b902e8e`

Cloud LLM disabled by default. `UNCONTROLLED` parts may opt in via
`allow_cloud_llm=True` with a confirmation prompt (`--allow-cloud` when
headless). `ITAR CONTROLLED` parts have the cloud path hard-disabled at the API
level, mirroring the `export_step(part, allow_itar=False)` gate. One
classification field gates both export and auto-dim. Consequence: the
classification header in a `.kenforma` file is load-bearing policy, not a
comment.

### 2026-05-14 — Dimensioning standard: ASME Y14.5, and only Y14.5

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/drawings-architecture.md` §"Resolved decisions" item 1; commit `b902e8e`

Y14.5 is the default and only implemented standard for Phase D. ISO 1101 is
designed as a swappable surface but not built until a customer asks. Driven by
Spike 1 having already validated Y14.5 GD&T glyph construction in TikZ.
Consequence: Phase D5's entity model can be
Y14.5-shaped without an abstraction tax, but the swap point has to survive
design review.

### 2026-05-14 — Sheet sizes: both Y14.1 inch and Y14.1M metric, defaulting to inch

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/drawings-architecture.md` §"Resolved decisions" item 2; commit `b902e8e`

`Sheet.A()`–`Sheet.E()` for inch, `Sheet.A4()`–`Sheet.A0()` for metric, plus
`Sheet.custom(w, h)`. Sheet size is independent of the dimensioning standard — a
Y14.5-dimensioned drawing on an A3 sheet is fine.

### 2026-05-14 — Tolerances: explicit per dimension, with a warning-emitting fallback

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/drawings-architecture.md` §"Resolved decisions" item 3; commit `b902e8e`

Each dimension's `tolerance` argument is preferred; where omitted,
`Drawing.default_tolerance` applies (`LimitTol(±0.005)`) and export emits a
warning naming every dimension that fell back. Y14.5's
decimal-places-imply-precision convention is deliberately **not** enforced: in a
parametric system, formatting decides decimal places, not the author, so it
would be a footgun. Consequence: a drawing can export with default tolerances,
but never silently.

### 2026-05-14 — Auto-dim rubric is a per-customer Markdown file

**Decided by:** Andrew
**Status:** Active. **Loader shipped in PR #13** (2026-09-06); values still to be filled in by Andrew
**Pointer:** `docs/drawings-architecture.md` §"Resolved decisions" item 4; commit `b902e8e`

a rubric file in docs/, later `~/.kenforma/autodim_rubric.md`: 11 conventions
across datum selection, tolerance defaults, GD&T conventions, inspection
conventions, and threaded features. Blank conventions fall back to Y14.5
standard practice. The loader shipped as `--rubric PATH`, a default of
`~/.kenforma/autodim_rubric.md`, and `--init-rubric` to write the scaffold
(`kenforma/drawing/autodim/rubric_template.md`). Consequence: an untouched
scaffold behaves exactly like no rubric, so shipping it changes nothing until
Andrew fills in values — which is still to do.

### 2026-05-14 — Drawings live beside parts in the same repo

**Decided by:** Andrew
**Status:** Active
**Pointer:** `docs/drawings-architecture.md` §"Resolved decisions" item 6; commit `b902e8e`

`drawings/` sits beside `examples/`, with a `.kendraw` matching each
`.kenforma` by stem. `Drawing.load_part` resolves relative to the `.kendraw`
file's directory, with absolute paths and git-URL references as escape hatches.
Per-customer separation is at the repository level, not inside one installation.

### 2026-05-14 — Strict explicit units; the AST transformer is deleted

**Decided by:** Andrew (sponsor: audit finding 3.7 plus his stated preference to drop the transformer)
**Status:** Active. Shipped in Phase D (`e174c32`) and Phase E (`a2e0722`)
**Pointer:** `docs/tier-1.5-strict-units-design.md`; design doc `342feb8`

Every dimensional argument to a kenforma method must be an explicit pint
`Quantity` (`6.0 * inch`). A bare float is a `TypeError`, not a silent ambient
assumption. The `AmbientUnitTransformer` AST pass is removed entirely rather
than kept behind a flag. Three real bugs in twelve sessions traced to implicit
units, the worst being `sk.length(L) == 6.0` silently evaluating false and the
constraint never satisfying.

Consequence: `.kenforma` files written before May 2026 do not run.
`tools/migrate_units.py` rewrites most of them; six patterns need hand-fixing
and are listed in the design doc. `DESIGN.md` §2–§4, which document the
transformer, are historical from this date.

---

## Open, needing Andrew

Andrew answered eleven separate recommendations on
2026-09-09 at 11:00Z, "agreed on all" — each its own dated entry above:
the AI seat parking, geometry-hash re-spelling, the DXF tolerance-band
scaling rule, Y14.36M field placement, edge/stud welds, Y14.2 lettering
height, role names alongside geometric ones, the seven stub kinds
raising, edge-pick scheduling, the seven U2 gap decisions in PR #386
standing, and the error-assertion policy — closing former items 1, 7,
9, and 10 below in the process, item 1 by two of the eleven together.
Former item 6, Y14.2 lettering height, was closed the same round and
reopened by review as item 8; the capital-vs-em half closed 2026-09-13
and the title-block 5.0 mm half is residual 4 below. Three more arrived
the same day as PRs implemented today's decisions found new questions
in the process: item 9 (booleans STEP export, PR #425), item 10 (the
edge-pick predictor, PR #433), and item 11 (narrow-span dimension text,
PR #435). Eight of the eleven open items closed 2026-09-13 (entries above);
items 1, 2, 3(a), and 3(c) closed later the same day. Item 3 is
otherwise closed. **One deferred remainder of item 3, plus the three
residuals:**

1. **`RIGHT_HOLD_MS` stays provisional at 250** — item 3(b), deferred
   2026-09-13. Andrew skipped a value. Hands-on after middle-drag orbit
   ships (3(a)). Not a close.

2. **Uncontrolled `$TMPDIR` transit** — residual of old item 4. Controlled refuses without a configured root; pulling *uncontrolled* parts on a machine with neither knob set is not decided (PR #330).
3. **Section letter source, and which sae_manifold sheet keeps the section** — residual of old item 6. Label exists; letter origin and the Y14.5 §1.4(f) split (`sae_manifold` vs `sae_manifold_section`) do not (PR #389; drawings handoff 2026-09-09b §6).
4. **Title-block 5.0 mm collision** — residual of old item 8. Capital height is decided; which title-block fields go to 5.0 mm, and the measured collision on 11 of 21 Y14.1 rows, stay deferred (PR #337 / #432).

Andrew answered both prior round-eleven batches the same day each was
collected (2026-09-08): the eight-item batch (Phase K1's two questions,
F811/F821 graduation sequencing, the second AI provider, the starfighter
fidelity pass's cost, D6 item 2, `curve_points`'s Quantities requirement, the
D7 outline's four questions, and R1 stage 3's edge-on-thin-part tier rule),
and Phase A1's own four follow-on questions the second provider's design
raised — each its own dated entry above. All eight of the first batch's
items have since shipped in code (PR #213, #214, #216, #218, #222, #223) or
are in progress (A1.b, D7, K1's later steps).

Earlier questions in this log, for the record: whether to rewrite git history
(decided 2026-09-06, it is not rewritten), `DESIGN.md` §2–§4 (decided, rewritten), and
the `--ai` ITAR gate's priority (resolved by PR #8 shipping it).

Open questions 4–11 of the 2026-09-09 list closed 2026-09-13; items 1, 2, 3(a), and 3(c) closed later the same day. Residuals renumbered 1–4 above (3(b) deferred, then the three leftovers of 4/6/8).

New questions are collected here by the planner seat and asked together, per
`docs/team-plan.md` §4.3.
