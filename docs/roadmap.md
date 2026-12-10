# Kenforma parity roadmap: scorecard gaps → waves

Committed as `docs/roadmap.md`. **Refreshed 2026-11-18 (main `c8458dda`, #4177) by the Planner: section 0 is the current state and the next wave.** **Updated 2026-11-18 11:30 CST (main `488d9f97`, #4182) for QA2's #4182 follow-ups: width mate and surface revolve are on main, and PR states in section 0 were re-checked with gh.** Sections 1–4 and Appendix A are the September 27 – October 5 must-have parity record (75/102 → 102/102). They are kept as history and were not re-verified in this refresh. History of this header: State as of main `79d54018` (#2753, merged 8:54 PM CT 2026-09-27). Built Sun 2026-09-27, ~10:30 PM CT as a read-only pass; this file now records Andrew's 22:02 CT ruling and the 75/102 rescore. **Updated 2026-09-29 (main `9b3bc4b9`) for the 84/102 rescore** (Wave 0, 2026-09-29). **Updated 2026-10-01 (main `6b33fc50e349f487211923f8b2d9a05fe1e06952`) for the 91/102 rescore.** **Updated 2026-10-02 (main `78aa2db99c348879b0fb87d3b92b842aa4eab312`) for the STATUS fold; score stayed 91/102.** **Updated 2026-10-02 (main `69b7e48bc8b6e49755caa2668e66f5814cf0a90c`) for the 94/102 rescore (G1 / G18 / G24).** **Updated 2026-10-03 (main `7e2e8469292f5e1b89eef5a3f951b3629ed55e35`) for the 100/102 rescore (G17 / G5 / G10 / G13 / G25 / G23).** **Updated 2026-10-05 (main `76fcc1ec`) for the 101/102 rescore (G26).** **Updated 2026-10-05 (main `239a5024`) for the 102/102 rescore (G16).**

## 0. Current state and next wave (2026-11-18)

State on main `c8458dda` (2026-11-18). Planner refresh; read-only checks of the code and of an open-PR snapshot taken 06:06–06:07 CST (89 open PRs). Measured claims only. Hardware and xcb results are not re-checked here.

Update 2026-11-18 11:30 CST: sections 0.2, 0.3 and 0.5 were re-checked against main `488d9f97` (code) and live `gh pr view` / `gh api compare` (89 open PRs at 11:30 CST).

### 0.1 Where the score stands

- **Must-have:** 102 / 102 shipped since the 2026-10-05 rescore (main `239a5024`, G16). The 2026-11-15 matrix rescore (l33_05, main `4c388626`) kept it at 102 / 102.
- **All rows:** 153 shipped / 37 Partial / 65 missing / 6 other, over 261 rows (`docs/competitive-feature-matrix.md`, header of 2026-11-15). These counts were not re-tallied in this refresh.
- **What that means:** must-have parity is done. The remaining gaps are depth rows that the SolidWorks 2026 help-tree pass added (2026-11-01), plus the Later rows in Appendix A.

### 0.2 Next wave: the biggest SolidWorks / NX gaps (Andrew yes, relayed by Lead 2 at 06:04 CST on 2026-11-18)

Three themes, in this order. The full ranked table, with sizes, seats, dependencies and gates, is the Planner's rerank of 2026-11-18. Every item here adds new public API and a save-format kind, so each needs Andrew's own approval before it merges (NEEDS-ANDREW). The theme direction alone does not approve any specific API.

| Theme | Matrix row | On main `488d9f97` (checked in code, 2026-11-18) | Not on main | Next items |
|---|---|---|---|---|
| Surface modeling | Surface features; Surface controls (both Partial) | `Part.surface_extrude`, `Part.knit`, `Part.replace_face`, `Part.surface_revolve` (#4185, merged 2026-11-18 09:24 CST) (`kenforma/part/surfaces.py`); Knit UI | sweep, loft, planar, offset surfaces; trim, extend, fill. Offset is in open #4190 (l39_184, the fresh re-cut); trim / extend / fill exist only in open #3660 | offset (open #4190); then planar, sweep, loft |
| Mates | Width / symmetric / path mates (Partial) | `Assembly.mate_midplane` (kernel #3251, AABB centres #3963, mate palette #3948); `Assembly.mate_width` (#4184, merged 2026-11-18 09:17 CST) | true symmetric about a plane, path | symmetric; then path |
| Fastening features | Fastening features (Partial) | `Part.snap_hook`, `Part.lip_groove` (`kenforma/part/_fastening.py`); Snap Hook UI | mounting boss and vent (open #3663 only); snap-hook groove; lip/groove UI (open #3935, held on Andrew's call) | salvage mounting boss and vent from #3663 as two PRs; then snap-hook groove. #3935 stays held and is not planned on |

### 0.3 Blockers and open calls (2026-11-18)

- **The stalled 2026-11-06 kernel batch.** Twelve open kernel PRs (#3629, #3642, #3643, #3660, #3663, #3665, #3666, #3685, #3688, #3691, #3709, #3737): most of the twelve edit the same feature-kind lists (#3691, #3642, #3685 and #3737 differ) (`format_spec.py`, `geometry/face.py`, `_propagation.py`, `export/_step/evaluator.py`, `part/__init__.py`). Every new Part feature kind collides with them. Most are already CONFLICTING with main. A salvage-or-close call on this batch unblocks the surface and fastening themes.
- **#3660 (offset / trim / extend / fill).** Open and CONFLICTING (`gh pr view`, 2026-11-18 11:30 CST); it has diverged from main (13 ahead, 362 behind `488d9f97` by `gh api compare`; the behind count grows with every merge). Its offset part is superseded by the l39_184 re-cut, open #4190. #3660's head sets PART_READER_VERSION = 11, while main is 7. It bundles four causes in about 3,900 lines. Planner recommendation: close it and re-cut its reviewed logic as four narrow PRs, offset first (now #4190); trim, extend and fill remain. The close is a Lead or Andrew action.
- **Save format.** Each new feature kind or mate kind is a `.kenforma` / assembly-dump change. Whether a new kind also raises `min_reader` is an Andrew call for each kind.

### 0.4 Size and process rules that still apply

- PRs aim for 200–900 changed lines as a planning target, not a cap; no size waivers (`docs/team-plan.md`, Process / merge-gate item 1).
- One PR per cause.
- Proofs at `-n 4` or less, run one at a time on the shared box.
- PRs open ready for review, not as drafts.

### 0.5 Merged and open since the `c8458dda` snapshot (gh, 2026-11-18 11:30 CST)

- **Merged to main (merge time CST):** #4183 Move Face shrink-back sizeHint (l39_178, 07:48); #4178 e2e reject() failsafes (l39_175, 08:43); #4184 width mate `Assembly.mate_width` (09:17); #4186 shared dialog_row_fit clamps (l39_180, 09:18); #4185 surface revolve `Part.surface_revolve` (09:24); #4171 angle_align JAX test sets its own x64 (l39_168, 09:30); #4188 fresh-process x64 pins (l39_171, 11:01); #4187 face moves dialog Name/note on Move→Rotate (l39_187, 11:13); #4182 this roadmap refresh (11:21). Main is `488d9f97`.
- **Open:** #4190 offset surface `Part.surface_offset` (l39_184); #4189 dialog-fit migrate pins (l39_188); #4181 Clear-dialog chrome font (l39_176).

## 1. The scoresheet

| | |
|---|---|
| **Doc** | `docs/competitive-feature-matrix.md` (the "scorecard" / "scoresheet" / parity matrix vs SolidWorks, NX and Fusion). |
| **Companion docs** | `docs/backlog.md` (ranked list; section "Scorecard wave 2026-09-26" U1–U12 names the matrix rows each unit moves), `docs/sketch-parity-plan.md` (#2687, merged 11:38 AM CT today; S1–S5 plus S2r), `docs/team-plan.md` ("Scoreboard": the matrix refresh rides every STATUS fold whose number is divisible by 25; every PR needs a `Moves:` line). |
| **Stated score** | **102 / 102 must-have rows shipped**, 0 Partial, 0 Stub. Rescore 2026-10-05 at main `239a5024` (+1: G16). Before that: 101/102, rescore 2026-10-05 at main `76fcc1ec` (+1: G26). Before that: 100/102, rescore 2026-10-03 at main `7e2e8469292f5e1b89eef5a3f951b3629ed55e35` (+6: G17, G5, G10, G13, G25, G23). Before that: 94/102, rescore 2026-10-02 at main `69b7e48bc8b6e49755caa2668e66f5814cf0a90c` (+3: G1, G18, G24). Before that: 91/102, rescore 2026-10-01 at main `6b33fc50e349f487211923f8b2d9a05fe1e06952` (+7: G3, G4, G8, G9, G12, G19, G30). Before that: 84/102, rescore 2026-09-29 at main `9b3bc4b9` (+9: G2, G6, G7, G11, G14, G15, G20, G21, G22). Before that: 75/102, rescore 2026-09-27 at main `79d54018`. The previous stated score was 77/105 (rescore #2551, merge `e83422a4`, through #2549, main `05dd2781`; that table was stale after #2715). The rescore before that was #2501 at 76/105. |
| **Recount on main today** | **102 / 102**, 0 Partial, 0 Stub (2026-10-05). This pass starts G16 with `shipped` (#3141; File > Import > DXF... and Sketch on Plane > Import DXF...; one undoable source edit; layer filter; unit choice; 400-entity limit). Import-only for 0.1; DXF export and DWG are after Oct 13 (Lead ruling 10/3); the feature-tree Import DXF... entry is a follow-up. Lead rescore 2026-10-05; main `239a5024` when G16 flipped. G26 stays shipped from the earlier 2026-10-05 rescore. G17 / G5 / G10 / G13 / G25 / G23 stay shipped from 2026-10-03. G1 / G18 / G24 stay shipped from 2026-10-02. OSQP is post-release, not this release. G23 SHIPPED via #3132 (mate-drag refit ~329 ms to under 1 ms); the QA1 1m-fps laptop card is pending at tonight's nightly checkpoint, and G23 goes back to Partial if it misses target. The earlier 2026-10-05 recount was **101 / 102**, 1 Partial, 0 Stub. The 2026-10-03 recount was **100 / 102**, 2 Partial, 0 Stub. The 2026-10-02 recount was **94 / 102**, 8 Partial, 0 Stub. The 2026-10-01 recount was **91 / 102**, 11 Partial, 0 Stub. The 2026-09-27 recount was **75 / 102**, 27 Partial, 0 Stub. Andrew ruling 2026-09-27 (22:02 CT, Kenforma Lead 2) takes three removed-before-public AI rows out of must-have: **ITAR / CLASSIFIED AI gates**, **Local AI tier (Ollama) + cloud refuse**, and **JARVIS tool-using design agent** (#2715). Stay Kenforma is 7/7 after G30. |
| **Scoring unit** | 1 point per must-have row. A row scores only when its Kenforma cell starts with `shipped`. There are no half points, so every gap row is 0/1. "Later" and "never" rows score nothing. |
| **Andrew's "~75 of 125"** | 75 is the honest recount. There is no 125 in the doc. The denominator is now 102 must-have rows (was 105; three AI rows left must-have by Andrew ruling 2026-09-27). The doc describes a "~120-row" inventory, and the tables actually have 158 rows once CADFS cross-check, later and never rows are counted. |

Not found: no scorecard skill in `/home/box/agent-data/workflows` (the directory is empty) or in managed skills, and no "Monday seat scorecard" routine file on the box. `gh search code scoresheet` finds nothing. `scorecard` hits only `docs/backlog.md`.

### Staleness: merged PRs since #2549 that touch gap rows

120 PRs merged after the #2551 rescore. Each gap row was checked against the `Moves:` lines of those PRs.

| Row | Merged PR(s) | Verdict |
|---|---|---|
| ITAR / CLASSIFIED AI gates | #2715 | **shipped → Stub (−1)**, cell already edited on main. The summary table is stale. |
| Local AI tier (Ollama) + cloud refuse | #2715 | **shipped → Stub (−1)**, same as above. |
| Suppress / unsuppress feature | #2574 (B-rep from active features: STEP, clash and drawings follow suppress) + #2626 (U5: tree and Ctrl+Shift+B write `suppress()` and rebuild, dependents skipped) | **Unverified on this rescore — stays Partial.** The OCC volume proof is on main: `tests/test_active_feature_brep.py::TestBrepHonoursTheActiveSet::test_bracket_volume_tracks_suppression_and_rollback` (bracket `HolePattern` 96512.488 → 97869.910 mm³; unsuppress restores). `FeatureEvaluator.evaluate` walks `active_feature_nodes`. This planner environment has no pythonocc, so the solid-volume claim was not re-run here. Main is red on #2754 (Ctrl+Shift+B sheet pin) until #2756 merges. |
| Manipulators (triad / drag handles) | #2635 (U6 assembly Move triad), #2638 | **No change.** The #2635 body says "the matrix cell stays Partial. This does not add a point to 77/105" (no `Part.set_pose`, so part bodies can't be moved). That 77/105 figure is the #2635-era score; the live denominator is 102. |
| Keyboard shortcuts consistency | #2636 (U9), #2557 | **No change.** #2636's close condition is a Lead laptop display pass of `tests/test_shortcut_conflicts.py`. Main is red on 2 Ctrl+Shift+B shortcut_conflicts (#2754), so that condition isn't met. |
| Under/over-constrained DOF feedback; Constraints DOF / status feedback | #2627, #2687 | **No change on the 2026-09-27 pass.** #2627 merged the spec only (`docs/sc-u2-dof-feedback.md`). The chip later shipped: 9b (#2696), 9c (#2872), 9d (#2698), plus #2868 / #3005. Credited 2026-10-02. |
| Mate solver at scale | #2573 (JAX compile cache), #2575 | **No change** (evidence only; OSQP deferred, #2615 still has 10k solve timeouts). |
| Background / associative rebuild | #2593 (geometry-hash v2) | **No change** (groundwork; U10 #2631 is the row). |
| Broken / cropped / auxiliary (later) | #2661 | Could move missing → Partial, but the row is "later", so the score doesn't change. |
| Sketch offset / mirror in sketch (later) | #2674 | Same: later row, 0 points. |
| Dimensional constraints | #2695 (S2a) | Already shipped. 0 points. |

**Recomputed:** **75/102**. The two AI cells plus JARVIS left must-have (Andrew ruling 2026-09-27). Suppress is the one plausible new credit and stays Partial until a rescore with pythonocc verifies the volume test.

## 2. Gap rows (must-have, not shipped): 27 rows after the 2026-09-27 rescore, 18 after the 2026-09-29 rescore

Rows marked **shipped (2026-09-29)** in the State column were credited by the 2026-09-29 rescore and no longer score as gaps. G13 is **shipped (2026-10-03 9:38 CT)**; OSQP solver work is a post-release roadmap item, not this release. They stay in the table as history.

Each live gap row is 0/1 now and 1 point when shipped. G27–G29 stay in the table as history; they are never after Andrew ruling 2026-09-27 and do not score. The 27 live gaps are G1–G26 and G30. "What's missing" quotes the matrix cell or the backlog acceptance. Owner and state come from open PR/issue titles, bodies and `Moves:` lines (59 open PRs, 26 open issues; those counts are as of the 2026-09-27 ~10:30 PM CT read-only pass and are unverified against the live GitHub set on this commit).

| # | Row (matrix line) | Pillar | Missing for full marks | Open PRs / issues | Seat | State |
|---|---|---|---|---|---|---|
| G1 | Under/over-constrained DOF feedback (L45) | 1 Model | Per-entity colour, "N DOF left" chip, jump to the free entity (9b/9c); redundant vs conflicting still one status (9d) | #2696 (9b), #2698 (9d), #2872 (9c), #2868, #3005 | Kernel + UI | **shipped (2026-10-02)**: overlay DOF stack #2696 / #2698 / #2872 / #2868 / #3005 |
| G2 | Sketch trim / extend / split (L47) | 1 Model | `Sketch.extend`, `Sketch.split` (19b); overlay still refuses between-crossings clicks (19c) | #2630 (ready, mergeable); issue #2529 (arc ends) | Kernel + UI | **shipped (2026-09-29)**: #2630 merged |
| G3 | Fillet (edge / face) (L60) | 1 Model | Variable radius / setback | #2972 (public 2-tuple; setback is the Later row); #2989 (Edit Feature radii + error panel) | Kernel | **shipped (2026-10-01)**: #2972 merged `8774ed2a`; cell starts with `shipped` (`or` reading; setback is L235 Later) |
| G4 | Chamfer (L62) | 1 Model | Angle other than 45° (distance-distance / distance-angle) | #2634 merged `7a5f94274c43ca07dc0f78fa3482fde5895fd9dd` | Kernel | **shipped (2026-10-01)**: #2634 distance-distance / distance-angle / chains / viewport omit |
| G5 | Shell (openings) (L63) | 1 Model | Shell with draft / per-face thickness | #3002 / #3096 / #3106 / #3117 / #3120 (UI; supersedes #2633) | Kernel + UI | **shipped (2026-10-03)**: per-face thickness + viewport + UI #3120 |
| G6 | Hole (wizard / thread callouts) (L65) | 1 Model | Real wizard flow (standard threaded / cbore / csk) rather than helpers + LH stamp | #2629 U1 (ready, mergeable); bugs #2711, #2657 | UI (+Kernel, Drawings) | **shipped (2026-09-29)**: #2629, #2833, #2836, #2837 merged |
| G7 | Suppress / unsuppress feature (L80) | 1 Model | Cell still Partial: OCC volume proof is on main but unverified here (no pythonocc). #2574 + #2626 landed. | #2756 (Ctrl+Shift+B QAction, fixes #2754); issue #2754 | UI | **shipped (2026-09-29)**: OCC volume proof passed on 8.0.1 at main (occ-gate run 36579725220) |
| G8 | Fillet: CADFS cross-check (L91) | 1 Model | Moves with G3 | #2972 | Kernel | **shipped (2026-10-01)**: #2972 merged `8774ed2a`; cell starts with `shipped` (moves with G3) |
| G9 | Chamfer: CADFS cross-check (L92) | 1 Model | Moves with G4 | #2634 | Kernel | **shipped (2026-10-01)**: moves with G4 (#2634) |
| G10 | Shell: CADFS cross-check (L93) | 1 Model | Moves with G5 | #3120 (moves with G5; supersedes #2633) | Kernel + UI | **shipped (2026-10-03)**: moves with G5 |
| G11 | Hole: CADFS cross-check (L94) | 1 Model | Moves with G6 | #2629 | UI | **shipped (2026-09-29)**: moves with G6 |
| G12 | Top-down + bottom-up (L111) | 2 Assemble | Assembly UI inserts a part and creates one in context (not only the Python API) | #2974 merged `f84e14a0b6df0462f19c8cd4f7db6a4e7e73d3ee`; remaining scope #2997 / #3007 | UI | **shipped (2026-10-01)**: #2974 Insert new part in context; #2997 / #3007 follow-ups |
| G13 | Mate solver at scale (warm-start / sparse) (L132) | 2 Assemble | Large-assembly warm-started sparse solve, recorded; OSQP is post-release (not this release) | #2903 merged `c3fd82b0` (closes #2615); follow-ups open in issue #2906 | Kernel | **shipped (2026-10-03 9:38 CT)**: #2903 plus Lead ruling; follow-ups open in issue #2906; OSQP is a post-release roadmap item |
| G14 | Hole callouts from wizard (L168) | 3 Document | Wizard hole's thread / depth / cbore / csk / spotface show up as a drawing callout | #2629 U1 ("Suggest dimensions writes one nX hole callout"); #2653 (format only, Moves none) | UI + Drawings | **shipped (2026-09-29)**: #2629 merged |
| G15 | Background / associative rebuild (L171) | 3 Document | Rebuild report, draft notice, `repin_after_review` (13a–c) | #2631 U10 (conflicting, Drawings RC at `3adf66b9`); issues #2732, #2733, #2734 | Drawings | **shipped (2026-09-29)**: #2631 merged; #2732–#2734 closed |
| G16 | DXF / DWG (L178) | 3 Document | Import-only for 0.1; DXF export and DWG after Oct 13 (Lead ruling 10/3) | #3141 (`239a5024`); #2632 + phase 2 #2882 | Drawings (+Kernel import) | **shipped (2026-10-05)**: #3141 File > Import > DXF... and Sketch on Plane > Import DXF...; one undoable source edit; layer filter; unit choice; 400-entity limit; import-only for 0.1; feature-tree Import DXF... is a follow-up; Lead rescore 2026-10-05; main `239a5024` when G16 flipped |
| G17 | STEP import (B-rep body) (L191) | 4 Interop | 12b ShapeFix / multi-solid split / named errors, 12c foreign round-trip, 12d headless drawing view; imported-operand boolean | #3085 (STEP colour; closes #2856 / #2857); follow-up #3094 (split-face / coplanar colour by face identity; assembly component / instance colours) | OCC | **shipped (2026-10-03)**: STEP colour #3085 (`dba66471`); 12b #2527, 12c #2854, 12d #2859, 15a #2846; #3094 chunk 1: split-face / coplanar colour match; #3094 item 4: assembly component / instance colours consumed (single-level pinned; nested Location is composed, nested pin deferred) |
| G18 | Constraints DOF / status feedback (L212) | 5 Feel | Chip doesn't say "N DOF left"; strokes not coloured per entity (9b/9c) | #2696 (9b), #2872 (9c), #2698 / #2868 / #3005 | UI | **shipped (2026-10-02)**: same overlay DOF stack as G1 |
| G19 | Manipulators (triad / drag handles) (L213) | 5 Feel | #2635 assembly triad + #2881 `Part.set_pose`; cell flipped in #2971 | #2971 merged `736696455a3ec3f8dd84faaa4d2b97916e85db08` | UI + Kernel | **shipped (2026-10-01)**: #2971 viewport triad + part-body Move |
| G20 | Pick-buffer visible-only selection (L221) | 5 Feel | AABB fallback / occlusion polish | #2624 U8 (conflicting) | GPU | **shipped (2026-09-29)**: #2624 merged (modal quick-mates hang #2866 is separate) |
| G21 | Occlusion-aware picks (L222) | 5 Feel | Front face wins an occluded pick | #2624 U8, #2670 (edge picking, draft) | GPU | **shipped (2026-09-29)**: #2624 + #2670 merged |
| G22 | Keyboard shortcuts consistency (L223) | 5 Feel | Laptop display pass: every binding unique and matching the sheet | #2756 (ready); issue #2754 | UI | **shipped (2026-09-29)**: #2756 merged; `test_shortcut_conflicts.py` 15/15 on the laptop display tier |
| G23 | Work toward ~1M instances (L234) | 6 Perf | Render scale 0.5 + effects gate at N≥1e6 is in (#2764 / #2791). Incremental visibility walk for `load_assembly` / mate-drag refit (#3132). | #3132 merged `7e2e8469` (G23 fps, #3113) | GPU | **shipped (2026-10-03)**: G23 SHIPPED via #3132 (mate-drag refit ~329 ms to under 1 ms); the QA1 1m-fps laptop card is pending at tonight's nightly checkpoint, and G23 goes back to Partial if it misses target. |
| G24 | Hybrid BVH / CAD instancing (L237) | 6 Perf | A BVH or instancing change with a test (DualBrep parked) | #2884 merged `69978deab86cbc0f6027a3a15f76d0fea52c7109`; later perf #2975 / #2999 / #3014 | GPU | **shipped (2026-10-02)**: #2884 instanced BLAS reuse; #2975 / #2999 / #3014 are later perf on main |
| G25 | Pick performance at scale (L238) | 6 Perf | Faster or more correct large-assembly pick in CI, no new fps number | #2975 / #3000 / #3017 / #3023 / #3102 | GPU | **shipped (2026-10-03)**: #2975 hide-path walk, #3000 flatten / lazy table, #3017 bind-then-hide, #3023 A1–A3, #3102 hide+skip mask |
| G26 | Dense single-part (#features) (L239) | 6 Perf | Rocket-manifold bar; feature BVH (rank 23) | #3119, #3128, #3142, #3168 | GPU | **shipped (2026-10-05)**: #3119 / #3128 / #3142 / #3168; laptop dense-paint held; assembly path not covered; Lead rescore 2026-10-05; main `76fcc1ec` when G26 flipped |
| G27 | ITAR / CLASSIFIED AI gates (was L255) | 7 Stay | **Left must-have.** Removed before public release (#2715). Andrew ruling 2026-09-27 moved the row to never. | none | — | never (not a score row) |
| G28 | Local AI tier (Ollama) + cloud refuse (was L256) | 7 Stay | **Left must-have.** Removed (#2715). Andrew ruling 2026-09-27 moved the row to never. | none | — | never (not a score row) |
| G29 | JARVIS tool-using design agent (was L259) | 7 Stay | **Left must-have.** Dock / `ToolLoop` removed by #2715. Andrew ruling 2026-09-27 moved the row to never. | #2628 U11 (spec only, draft; dock it targets is gone) | — | never (not a score row) |
| G30 | AIDL hierarchical sketch solver (L261) | 7 Stay | `solve_aidl` solves one named residual, or Abutting+ closed honestly | #2977 merged `cbd7ca6b41d3e66da64e65a3ecc884a0e823985f`; live membership #2998; review nits #3009 `c5397308fc2a03d62ebefb7508c32a7605bfb0f6` | Kernel + Foundation | **shipped (2026-10-01)**: Path A honest close (#2977 / #2998 / #3009). Path B parked. |

### Totals

- **After the 2026-10-05 rescore (0 missing):** Model anything common 0 · Feel like CAD 0 · Performance at scale 0 · Stay Kenforma 0 · Document for release 0 · Assemble 0 · Interop 0. Credited this pass: G16. All 102 must-have rows are shipped (import-only for G16; DXF export and DWG after Oct 13).
- **After the 2026-10-05 rescore (1 missing):** Model anything common 0 · Feel like CAD 0 · Performance at scale 0 · Stay Kenforma 0 · Document for release 1 (G16) · Assemble 0 · Interop 0. Credited this pass: G26. G16 stays Partial (DXF import, PR #3141, release-blocking).
- **After the 2026-10-03 rescore (2 missing):** Model anything common 0 · Feel like CAD 0 · Performance at scale 1 (G26) · Stay Kenforma 0 · Document for release 1 (G16) · Assemble 0 · Interop 0. Credited this pass: G17, G5, G10, G13, G25, G23. G26 stays Partial.
- **After the 2026-10-02 rescore (8 missing):** Model anything common 2 (G5, G10) · Feel like CAD 0 · Performance at scale 3 (G23, G25, G26) · Stay Kenforma 0 · Document for release 1 (G16) · Assemble 1 (G13 cell still Partial) · Interop 1 (G17). Credited this pass: G1, G18, G24.
- **After the 2026-10-01 rescore (11 missing):** Model anything common 3 (G1, G5, G10) · Feel like CAD 1 (G18) · Performance at scale 4 (G23–G26) · Stay Kenforma 0 · Document for release 1 (G16) · Assemble 1 (G13 cell still Partial) · Interop 1 (G17). Credited this pass: G3, G4, G8, G9, G12, G19, G30.
- **After the 2026-09-29 rescore (18 missing):** Model anything common 7 · Feel like CAD 2 · Performance at scale 4 · Stay Kenforma 1 (AIDL) · Document for release 1 · Assemble 2 · Interop 1. Credited: G2, G6, G7, G11, G14, G15, G20, G21, G22.
- **Points missing by pillar at the 2026-09-27 rescore (27):** Model anything common 11 · Feel like CAD 5 · Performance at scale 4 · Stay Kenforma 1 (AIDL) · Document for release 3 · Assemble 2 · Interop 1. The three AI rows (G27–G29) are never and do not count.
- **Points missing by theme (2026-10-05):** feature depth left is **0** (G5/G10 shipped); picking / feel leftover is **0** (G1/G18 shipped); dense performance **0** (G26 shipped); DXF **0** (G16 shipped import-only, #3141). OSQP is post-release. G23 SHIPPED via #3132 (mate-drag refit ~329 ms to under 1 ms); the QA1 1m-fps laptop card is pending at tonight's nightly checkpoint, and G23 goes back to Partial if it misses target. AI rows are out of the score.
- **Unowned (no actionable open PR or issue):** G16 shipped 2026-10-05 (#3141, import-only; main `239a5024` when G16 flipped). G26 shipped 2026-10-05 (#3119 / #3128 / #3142 / #3168). G23 SHIPPED via #3132 (mate-drag refit ~329 ms to under 1 ms); the QA1 1m-fps laptop card is pending at tonight's nightly checkpoint, and G23 goes back to Partial if it misses target. G3/G8 shipped in #2972 (UI follow-up #3001). G4/G9 shipped in #2634. G12 shipped in #2974. G19 shipped in #2971. G30 shipped in #2977 / #2998 / #3009. G1/G18 shipped in #2696 / #2698 / #2872 / #2868 / #3005 (9c is #2872). G24 shipped in #2884. G17 shipped in #3085 (follow-up #3094 open). G5/G10 shipped in #3120 (kernel #3002 / #3096 / #3106 / #3117). G13 shipped 2026-10-03 9:38 CT (#2903 plus Lead ruling; follow-ups open in issue #2906; OSQP post-release). G25 shipped in #2975 / #3000 / #3017 / #3023 / #3102. G27–G29 left must-have.

## 3. Waves (priority order)

Owner seats: Kernel, OCC, Drawings, GPU, UI, UX, Examples, QA, FEM (paused). Size: S ≈ one small PR, M ≈ 2–3 PRs or one large one, L ≈ multi-step with a spec and a build.

### Wave 0: rescore hygiene (docs only). Planner, S
- Recount after #2715 and Andrew ruling 2026-09-27 (22:02 CT, Kenforma Lead 2): three removed-before-public AI rows (ITAR / CLASSIFIED AI gates, Local AI tier, JARVIS) leave must-have. Denominator 105 → 102. Stay Kenforma 6/7. Score **75/102**.
- Andrew ruled: take those three out of the must-have count. That replaces the Wave 0 options (A: keep as Stub at 105; B: re-scope only the two gate rows to never at 75/103). JARVIS leaves with them.
- Suppress (G7) stays Partial on this rescore. #2574 + #2626 are on main; the volume proof is `test_bracket_volume_tracks_suppression_and_rollback` (OCC). **Unverified here** (no pythonocc). Main is red on #2754 Ctrl+Shift+B until #2756. Prefer landing #2756 before a later credit.
- Also stated in team-plan: the matrix refresh rides STATUS folds divisible by 25.
- **Projected: 75/102** (76/102 if a later rescore verifies Suppress).
- **Rescore 2026-09-29 (main `9b3bc4b9`): 75/102 → 84/102.** Credited on evidence at main: G2 (#2630), G6 / G11 / G14 (#2629 + #2833 / #2836 / #2837), G7 (OCC volume proof `test_bracket_volume_tracks_suppression_and_rollback` passed on OCC 8.0.1 against main in occ-gate runs 36573438740–36579725220), G15 (#2631; #2732–#2734 closed), G20 / G21 (#2624, #2670), G22 (#2756; `test_shortcut_conflicts.py` 15/15 on the laptop display tier at `e17bdda2` and `b9745eda`; the tier's overall timeout is the #2866 modal quick-mates hang). **G17 stays Partial**: 12b–12d and 15a merged, but S1 name stability is 5-of-6 strict xfail pending #2861, PMI / colour consume skip on 8.0.1, and 15b is parked on Andrew.
- **Stated now: 84/102.** Waves 2, 3 and 6 below already counted these rows, so their ceilings are unchanged; the credited rows are done, not still to build.

### Wave 1: turbojet (TJ) chain. Andrew GO 3:16 PM CT today
Must-have points: **0**. The doc stays as it is: every TJ PR's `Moves:` names a row that is already shipped (Loft, Pattern, Polygon/slot/ellipse/spline, Interference) or a "later" row (3D sketch, Loft with guides). The chain matters for the showcase and for 21 main-red OCC fails (fixed by #2685), not for the score.

| Order | Item | Row(s) touched | Seat | Depends on | State | Size |
|---|---|---|---|---|---|---|
| done | #2685 OCC 7.9 pipe/ellipse/loft fixes | none (CI health; closes #2745–#2748) | OCC | — | merged 8:54 PM CT | — |
| 1 | #2654 GPU loops phase 1 (undrawn, never a wrong shape) | none | GPU | — | PR open, mergeable | S |
| 1 | #2640 TJ-T2 viewport draws general lofts + patterned loft seeds | Loft; Pattern (shipped) | GPU | — | PR open, mergeable | M |
| 2 | #2642 TJ-T5 angled datum planes + wrapped section lofts | 3D sketch (later; missing → Partial); dedupe undrawn notice with #2654 | Kernel | #2654 (dedupe); Lead order T5 before T3 | PR open, mergeable | M |
| 3 | #2757 TJ-T3 B-spline sketch edges in STEP (folds #2643) | Polygon/slot/ellipse/spline (shipped) | OCC | KR-A confirm @15d989bc done | PR open, mergeable | M |
| 4 | #2641 TJ-T1 sized lofted blades: spec then build, stacked on #2548 | none (example geometry) | Kernel + Examples | T2, T5, T3; #2548 | spec only (draft, conflicting); build launching | L |
| 5 | #2644 TJ-T4 loft guides / continuity / vertex correspondence | Loft with guides (later) | Kernel/OCC | T3; fold OCC nits 5331936641 + KR-A S1-r2 | spec only (draft) | L |
| 6 | #2646 TJ-T6 general sweep (spec + contract; phase 2 solid/dialog/viewport) | Sweep (shipped) | Kernel | T4 | PR open (phase 1) | L |
| 7 | T7 multi-tool fuse: prereqs #2655 (transparency_inner valid solid) + compressor benchmark BRepCheck (#2785), then #2656 | none | Kernel + Examples; OCC for #2812 | #2645 merged; prereqs | spec (draft); #2785 prereq draft (0.5 mm station inset works around #2812); #2812 (`_loft` overshoots its end section, booleans silently invalid or short) owned by OCC, release item after #2792 (Lead 2, 2026-09-28) | M |
| 8 | #2647 TJ-T8 assembly clash performance | Interference (shipped) | Kernel | T1 geometry; #2651/#2652 clash PRs | spec only (draft); "T8 waits" | M |
| — | #2548 micro-turbojet example; issues #2758 (compressor_row_identity timeout), #2742 (tapered sweep miter) | none | Examples / OCC | T1 | draft / issues | M |

**Projected after Wave 1: 75/102 (+0).** Suppress credit, if a later rescore verifies it, is +1 on top of every later figure.

### Wave 2: sketch parity (`docs/sketch-parity-plan.md`, backlog rank 1)
S2a (#2695) merged 8:52 AM CT. **S2r ranks directly after S2a**, ahead of S2b, S3 and S4 (Andrew 9:38 AM CT: every sketch tool from a canvas right-click).

| Order | Item | Row(s) | Points | Seat | Depends on | State | Size |
|---|---|---|---|---|---|---|---|
| 1 | **S2r** #2724 canvas right-click sketch tools + fixed sketch ring | none (Context menu / right-hold is a later row) | 0 | UI (spec UX) | UXC LIFT + UX CONFORMS done; QA full OCC; laptop proof (warn Andrew) | PR open, mergeable | M |
| 2 | #2706 solver mm/inch-scale convergence (Lead: top priority) | none directly (enables DOF 0 proofs) | 0 | Kernel | QA OCC, KR-A + KR-B | PR open | M |
| 3 | S1 land: #2630 trim/extend/split | **G2** | **+1** | Kernel + UI | merge before #2666 (both edit `_sketch.py`) | PR open, mergeable | M |
| 3 | S1 land: #2666 sketch fillet/chamfer, #2672 sketch mirror/pattern, #2663 sketch on its plane, #2659 right-click sketch on plane (rebase after #2724) | none (Sketch offset/mirror is later) | 0 | Kernel / UI | #2672 KR-B RC; #2659 conflicting, rebases on #2724 | PRs open (#2659 draft) | M |
| 4 | DOF 9d #2698 → 9b #2696 → 9c conflict list + Remove (#2872) | **G1**, **G18** | **+2** | Kernel → UI → UI | 9c shipped as #2872 after 9d + `replace_spans` (#2638 merged) | **shipped (2026-10-02)**: #2696 / #2698 / #2872 / #2868 / #3005 | L |
| 5 | S2b #2688 K1–K3 (point–line, `along=`, diameter) + S2b UI (no PR) | none | 0 | Kernel → UI | S2a | kernel draft; UI unowned | M |
| 6 | S2c K4–K6 + UI (reference dims, `at=`, redundant query) | none | 0 | Kernel → UI | S2b | unowned | M |
| 7 | S3 constraints (tangent first slice, on-curve, fix, equal radius, collinear, glyphs, inference) | none | 0 | UI (+Kernel collinear), spec UX | S3 spec (UX) | unowned | L |
| 8 | S4 drawing feel (one-stroke undo first slice, typed values, L/R/C/A keys, construction, arcs, centre rectangle, live drag) | none | 0 | UI, spec UX | S4 spec; centerline ruling | unowned | L |
| 9 | S5 proof (10 reference sketches to DOF 0, 100-entity solve budget TBD, UX grade, Andrew laptop) | confirms G1/G18 | — | QA + UX + Andrew | S2–S4; arc angles #2529 | unowned | M |

**Projected after Wave 2: 78/102 (+3).**

### Wave 3: drawings (Document for release, plus the hole wizard that feeds it)

| Item | Row(s) | Points | Seat | Depends on | State | Size |
|---|---|---|---|---|---|---|
| #2629 U1 Hole Wizard (dialog, ISO/ANSI, fit class, nX callouts via Suggest dimensions); fix bugs #2711 (wizard sketch 5 DOF), #2657 (rename leaves `_counterbore`) | **G6, G11, G14** | **+3** | UI (+Kernel, Drawings) | UXC once rebased; Kernel hash ack | PR open, mergeable | L |
| #2631 U10 background/associative rebuild + #2732 / #2733 / #2734 (rebound rows, hole-callout values, multi-sheet) | **G15** | **+1** | Drawings | resolve conflict; Drawings RC at `3adf66b9` | PR open (conflicting) | M |
| #2632 U12 DXF R2013 + external converter (phase 2 build has no PR) + #3141 DXF import | **G16** | **+1** | Drawings (+Kernel) | phase 2 after #2591 | **shipped (2026-10-05)**: #3141 import-only; export and DWG after Oct 13; Lead rescore 2026-10-05; main `239a5024` when G16 flipped | L |
| Non-scoring drawings: #2653 Y14.5 hole-callout format, #2613 reference set, #2577 load_assembly, #2591 release refuses rollback, #2619 / #2730 / #2731 / #2738 / #2741 collision and title-block follow-ups | none | 0 | Drawings | — | PRs / issues | M |

**Projected after Wave 3: 83/102 (+5).**

### Wave 4: booleans (Wave 209 follow-through)
Must-have points: **0.** "Boolean union / subtract / intersect" and "Boolean features survive export honestly" are already shipped (Wave 209 #1373/#1375). These items close the caveats written in those cells.

| Item | Row(s) | Seat | Depends on | State | Size |
|---|---|---|---|---|---|
| Rank 19: 18b union MERGED/INTERIOR + intersection REMOVED; 18c OCC test that every ACTIVE name binds a distinct face (18a #2519 merged) | Boolean U/S/I caveat | Kernel | — | unowned | M |
| Rank 16: imported-operand boolean (15a Cut on S1 body, 15b stable `BooleanBuildError`) | Boolean export caveat; strengthens G17 | OCC + Kernel | #2527 helps | unowned | M |
| `smooth_union` still refuses; `merge=False` multi-body | Multi-body parts (later) | Kernel | — | unowned | M |
| #2759 drilled-block example teaching Difference | none | Examples | — | PR open | S |

**Projected after Wave 4: 83/102 (+0).**

### Wave 5: modelling depth (Kernel)

| Item | Row(s) | Points | Seat | Depends on | State | Size |
|---|---|---|---|---|---|---|
| #2634 U3 chamfer distance modes / chains / viewport omit | **G4, G9** | **+2** | Kernel | rebase vs #2654 `_chain_reason` | **shipped (2026-10-01)**: #2634 `7a5f94274c43ca07dc0f78fa3482fde5895fd9dd` | M |
| #2633 U4 shell per-face thickness, drafted walls: build PR | **G5, G10** | **+2** | Kernel (+GPU viewport) | spec approved by all seats | **shipped (2026-10-03)**: #3002 / #3096 / #3106 / #3117 / #3120 (UI supersedes #2633) | L |
| Variable-radius / setback fillet | **G3, G8** | **+2** (`or` reading: setback is the Later row, L235) | Kernel | — | **shipped (2026-10-01)**: #2972 `8774ed2a02c4f46edf9b95b0ea9ff9d7eb6c3eab`; UI follow-up #3001 / #2989 | L |

**Projected after Wave 5: 89/102 (+6).**

### Wave 6: feel like CAD / picking (UI, GPU)

| Item | Row(s) | Points | Seat | Depends on | State | Size |
|---|---|---|---|---|---|---|
| #2624 U8 visible-only + occlusion-aware picking; #2670 edge picking | **G20, G21** | **+2** | GPU | resolve conflict; GPU RC | PR open (conflicting) / draft | M |
| #2756 Ctrl+Shift+B QAction (#2754) + Lead laptop display pass of `test_shortcut_conflicts.py` (the #2636 close condition) | **G22** | **+1** | UI (+Lead laptop) | #2756 merge | in flight | S |
| Part-body Move (`Part.set_pose`) on the #2635 triad | **G19** | **+1** | UI + Kernel | #2635 + #2881 merged | **shipped (2026-10-01)**: #2971 `736696455a3ec3f8dd84faaa4d2b97916e85db08` | M |

**Projected after Wave 6: 93/102 (+4).**

### Wave 7: interop and assembly (deferred in the 2026-09-26 scorecard wave)

| Item | Row(s) | Points | Seat | Depends on | State | Size |
|---|---|---|---|---|---|---|
| STEP 12b #2527, then 12c foreign round-trip, 12d headless drawing view | **G17** | **+1** | OCC | 12a #2510 merged | **shipped (2026-10-03)**: STEP colour #3085 (closes #2856 / #2857); #3094 chunk 1 split-face / coplanar colour by face identity; #3094 item 4 assembly component / instance colours consumed (single-level pinned) | L |
| Assembly UI insert + create-in-context | **G12** | **+1** | UI | — | **shipped (2026-10-01)**: #2974 / #2997 / #3007 | L |
| Warm-started sparse large-assembly mate solve (#2615 10k timeout) | **G13** | **+1** | Kernel | #2573 merged | **shipped (2026-10-03 9:38 CT)**: #2903 plus Lead ruling; follow-ups open in issue #2906; OSQP is post-release, not this release | L |

**Projected after Wave 7: 96/102 (+3).**

### Wave 8: performance at scale (GPU; travel-mode, laptop-held)

| Item | Row(s) | Points | Seat | Depends on | State | Size |
|---|---|---|---|---|---|---|
| Ranks 21–22 (render scale 0.5, no soft-shadow/AO for N≥1e6) + fresh Lead `--suite 1m-fps` MEASURED | **G23** | **+1** | GPU (+Lead laptop / gpu2) | gate shipped (#2764 / #2791); #3132 incremental visibility walk | **shipped (2026-10-03)**: G23 SHIPPED via #3132 (mate-drag refit ~329 ms to under 1 ms); the QA1 1m-fps laptop card is pending at tonight's nightly checkpoint, and G23 goes back to Partial if it misses target. | M |
| Hybrid BVH / instancing change with a test | **G24** | **+1** | GPU | — | **shipped (2026-10-02)**: #2884 instanced BLAS reuse; later perf #2975 / #2999 / #3014 | M |
| Large-assembly pick faster/correct in CI (no new fps) | **G25** | **+1** | GPU | Wave 6 U8 | **shipped (2026-10-03)**: #2975 / #3000 / #3017 / #3023 / #3102 | M |
| Rank 23 feature BVH inside one dense solid (≥130 features) | **G26** | **+1** | GPU | laptop dense-paint proof | **shipped (2026-10-05)**: #3119 / #3128 / #3142 / #3168; laptop dense-paint held; assembly path not covered; Lead rescore 2026-10-05; main `76fcc1ec` when G26 flipped | L |

**Projected after Wave 8: 100/102 (+4).**

### Wave 9: Stay Kenforma (rulings plus Kernel)

| Item | Row(s) | Points | Seat | Depends on | State | Size |
|---|---|---|---|---|---|---|
| AIDL: `solve_aidl` solves one named residual, or Abutting+ closed honestly | **G30** | **+1** | Kernel | Wave 2 solver work | **shipped (2026-10-01)**: Path A #2977 / #2998 / #3009 | L |
| JARVIS live ToolLoop: #2628 spec targets the dock #2715 removed | G29 | 0 (never; Andrew ruling 2026-09-27) | UI | — | never | L |
| ITAR gates / Local AI tier: removed pre-public | G27, G28 | 0 (never; Andrew ruling 2026-09-27) | — | — | never | — |

**Projected after Wave 9: 101/102** (AIDL only). Suppress still Partial / unverified. If a later rescore credits Suppress, that's **102/102**. The three AI rows are already out of the denominator.

### Non-scoring seats
- **Examples:** #2548, #2665, #2675, #2655, #2667, #2713, #2714, #2759: 0 matrix points (critic items).
- **QA:** #2760 occ-gate, #2669 runner hardening: CI health, 0 points.
- **FEM (paused):** #2664. FEA is on the matrix's "Never / out of scope" list, so 0 points.

## 4. Score projection summary

| After wave | Points gained | Projected |
|---|---:|---|
| Stated in doc (#2551) | — | 77/105 (stale) |
| Recount on main (#2715), still at 105 | −2 | 75/105 |
| W0 rescore (Andrew ruling: three AI rows leave must-have; Suppress unverified) | denom −3 | **75/102** |
| W0 rescore 2026-09-29 (G2, G6, G7, G11, G14, G15, G20, G21, G22 credited; G17 held) | +9 | **84/102 (stated)** |
| W0 rescore 2026-10-01 (G3, G4, G8, G9, G12, G19, G30 credited; G13/G16/G23/G24/G25 held) | +7 | **91/102 (stated)** |
| W0 rescore 2026-10-02 (G1, G18, G24 credited; G13/G16/G17/G23/G25 held) | +3 | **94/102 (stated)** |
| W0 rescore 2026-10-03 (G17, G5, G10, G13, G25, G23 credited; G16/G26 held) | +6 | **100/102 (stated)** |
| W0 rescore 2026-10-05 (G26 credited; G16 held) | +1 | **101/102 (stated)** |
| W0 rescore 2026-10-05 (G16 credited; all 102 must-have shipped) | +1 | **102/102 (stated)** |
| W1 TJ chain | +0 | 75/102 |
| W2 sketch parity | +3 | 78/102 |
| W3 drawings (+ hole wizard) | +5 | 83/102 |
| W4 booleans | +0 | 83/102 |
| W5 modelling depth | +6 | 89/102 |
| W6 feel / picking | +4 | 93/102 |
| W7 interop / assembly | +3 | 96/102 |
| W8 performance | +4 | 100/102 |
| W9 AIDL | +1 | 101/102 |
| Later Suppress credit (unverified on 2026-09-27) | credited 2026-09-29 | 102/102 |

The wave rows above are the 2026-09-27 plan. As of the 2026-10-05 rescore, **102/102** are shipped. All 102 must-have rows are shipped (0 Partial). G16 shipped import-only in #3141 (Lead rescore 2026-10-05; main `239a5024` when G16 flipped; DXF export and DWG after Oct 13). G26 shipped in #3119 / #3128 / #3142 / #3168 (Lead rescore 2026-10-05; main `76fcc1ec` when G26 flipped; laptop dense-paint held; assembly path not covered). G1 / G18 shipped in #2696 / #2698 / #2872 / #2868 / #3005 (9c is #2872). G24 shipped in #2884. G17 shipped in #3085 (follow-up #3094 open). G5 / G10 shipped in #3120 (kernel #3002 / #3096 / #3106 / #3117). G13 shipped 2026-10-03 9:38 CT (#2903 plus Lead ruling; follow-ups open in issue #2906; OSQP post-release). G25 shipped in #2975 / #3000 / #3017 / #3023 / #3102. G23 SHIPPED via #3132 (mate-drag refit ~329 ms to under 1 ms); the QA1 1m-fps laptop card is pending at tonight's nightly checkpoint, and G23 goes back to Partial if it misses target. G4 / G9 shipped in #2634 (`7a5f94274c43ca07dc0f78fa3482fde5895fd9dd`). G12 / L111 shipped in #2974. G19 shipped in #2971. G30 shipped in #2977 / #2998 / #3009. G3 / G8 shipped in #2972 (UI follow-up #3001). These are ceilings. A row scores only when a rescore finds its cell starts with `shipped`, and the doc's rule is "Prefer Partial over a false Yes / shipped".

## Appendix A: non-must-have rows not shipped (score 0 either way)
As of 2026-10-05; see section 0 for the 2026-11-18 wave, which moves width / symmetric / path mates, surface features and fastening features forward.
Later: Auto-constrain, 3D sketch (T5 moves it to Partial), Sketch offset/mirror (#2674 merged, #2672 merged 2026-10-15), Shared/derived sketch, Loft with guides (T4), Variable/face fillet setbacks, Rib (×2), Direct edit, Multi-body, Configurations, Delete/thicken, In-context edit, Flexible subassemblies, Assembly configurations, Envelope proxies, Width/symmetric/path mates (midplane shipped #3251 / #3963 / #3948; the rest moved into the 2026-11-18 wave, section 0), Clearance analysis, Exploded views, Broken/cropped/auxiliary (#2661 merged the auxiliary view), AI auto-drawing, MBD/PMI D7, Templates, AP242/PMI, IGES, Parasolid, STL (#2662 merged 2026-09-28), Context menu/right-hold (S2r #2724), Ribbon, SDF lattice, Cancel long rebuild, Selective load, Voice AI, CADENA, Research scout.
Post-release: OSQP mate-solver backend (G13 shipped without it; not the Oct 13 release).
Never: Sheet metal, Weldments, Freeform, Mesh repair, Mechanical mates, Fastener Toolbox, Native SW/NX open, Cloud/PDM, CADFS train, DualBrep.
