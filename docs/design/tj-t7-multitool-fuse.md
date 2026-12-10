# TJ-T7 step 2 — multi-tool fuse

Landed on the product path as `kenforma/export/_pattern_boolean.py` (additive multi-tool Fuse plus disjoint multi-tool Cut). `FeatureEvaluator._apply_pattern_copies` / `_fuse_many` call that module. The under-5 s row stays open. Merge only by Lead.

## Release notes

Fusing every copy of an additive circular or linear pattern in one boolean changes explorer face order against the previous build: on the lofted turbine proxy, 783 of 817 faces move and the volume shifts by 0.00148 mm³.

## What the step does

One multi-tool `BRepAlgoAPI_Fuse` on every additive circular or linear pattern. `SetArguments` is the current solid (the seed is already fused). `SetTools` is `placements[1:]` in that order, each tool carrying the real instance index (`skip` removed, not renumbered). One `Build()`. Cut patterns stay one `_cut` per instance.

Kernel's measurement on the turbine proxy: volume **14321.525046 mm³** becomes **14321.523566 mm³** (a shift of **0.00148 mm³**), face count stays **817**, and **783 of 817** faces sit at a new explorer index (signature `c7ab06c9` → `21fc1f14`). The same volume and the same signature appear with parallel and OBB on, with both off, and with serial and OBB on. Parallel and OBB are not the cause. The one-call fuse is.

`SetRunParallel` and `SetUseOBB` stay limited to the additive multi-fuse and the tip cut defined below. They stay off the other call sites, including the shell cut and a later bore `cut_extrude`. Fuzzy stays at the OCC default. Trim-then-pattern is not the plan: an earlier spike matched the volume and produced **844** faces against 817.

## Face order against main

Explorer order changes compared with today's sequential evaluate. "Same explorer order" holds only between planned runs, including across parallel and OBB settings. It does not hold against `main`. Name-to-face binding is geometric and does not read the explorer index. Anything that reads the explorer index on a patterned solid will see it move.

`tests/test_bladerow_perf.py::test_planned_fuse_face_ids_repeat_and_match_parallel_off` checks that two parallel+OBB builds and one parallel-off build share the 817-face signature. That test builds the solid with `planned_turbine_solid`, which is test helper code. **R4:** when this step lands, the face-order assertion has to run through `FeatureEvaluator.evaluate`, the product path. The helper does not guard that path. `test_tool_order_fallback_sorts_by_instance_index` monkeypatches the primary ordering so it raises, then asserts the fallback order on a shuffled `(index, shape)` list. `canonical_face_signature` stays unused while those planned runs agree. It does not restore `c7ab06c9`.

OCC's probe (their box, not a median of three from this session): the fuse is deterministic. Three builds in one process and three in separate processes, with parallel and OBB on and with both off, gave the same explorer order and the same STEP hash on pythonocc 7.9 and 8.0.1. That order differs from today's sequential evaluate. Eight synthetic cases match sequential fuse on volume, face count, solid count and face set, and differ only in order: instances that do not touch the base, a mix of touching and floating, tools that overlap only each other, coplanar abutting, coplanar overlap, coincident duplicates, a tool identical to the base, and a tangent ring. The one case that does not match is the invalid `transparency_inner` solid in R1 below. Fuzzy value reads back **1e-7**. `SetFuzzyValue(0)` and `SetFuzzyValue(1e-9)` both come back as 1e-7, so the value to write is **1e-7, unchanged**.

## The tip cut

`SetRunParallel` and `SetUseOBB` on a cut apply only when the feature is the tip cut of an additive circular pattern. The evaluator has no feature kind named tip cut: `cut_revolve` registers as kind `revolve` with `hollow=True`. The predicate is all five of these:

1. The feature's kind is `revolve` and `params['hollow']` is true.
2. An earlier active feature is an additive `pattern_circular`. Additive means the seed cached by `_cache_seed_shape` has `additive=True`: extrude, non-hollow revolve, non-hollow sweep, or loft.
3. No solid-modifying feature sits between that pattern and this revolve. Solid-modifying means the evaluator fuses or cuts it: `extrude`, `cut_extrude`, `revolve`, `loft`, `sweep`, `cut_sweep`, `shell`, `fillet`, `chamfer`, `pattern_linear`, `pattern_circular`, `mirror`, `union`, `difference`, `intersection`. Sketches, planes, and offset planes may sit between them.
4. The revolve axis is the same directed line as the pattern axis. Both default to Z through the origin. An axis given as a point plus a direction matches only when that line is the pattern axis.
5. Tool geometry, radial coordinate measured from that axis. Let `r_min` and `r_max` be the minimum and maximum radii of the closed profile, and let `R_seed` be the maximum distance from the axis to a point of the pattern seed. Require `r_min > 0` (the tool does not contain the axis), `r_min < R_seed` (the tool overlaps the seed), and `r_max > R_seed` (the tool extends past the seed).

`TipTrim` in `turbine_proxy_part` matches. It is a hollow revolve about Z, the next solid after additive `Blades`, profile radius 33 mm to 40 mm, seed stations out to 34 mm (`R_TIP_MM + OVERSHOOT_MM`).

No other `cut_revolve` in `examples/` or `tests/` matches. The ones that look close, and the clause they fail:

| Cut | Where | Why it is not the tip cut |
|---|---|---|
| `Groove_0` … `Groove_5` | `examples/castle_dice_tower.kenforma` | Hollow Z revolved kerfs. No additive `pattern_circular` precedes them. |
| `MugBore` | `examples/coffee_mug.kenforma` | Profile includes the axis (`r_min = 0`). No additive pattern precedes it. |
| `MuzzleBore` | `examples/starfighter_cannon.kenforma` | Profile includes the axis. No pattern. |
| `Intake` | `examples/starfighter_engine.kenforma` | Profile includes the axis. No pattern. |
| `Socket` | `examples/starfighter_fuselage.kenforma` | Axis is Y at one station. `WingPads` is an additive pattern about Z, and `Cockpit` (`cut_extrude`) sits between them. The profile includes its own axis. |
| RTJ groove | `kenforma/part/_flange.py` | Annular hollow Z revolve. It precedes the bolt pattern, and that pattern's seed is a `cut_extrude`. |
| O-ring grooves | `kenforma/part/_oring.py` (two call sites) | Annular hollow Z revolves. No additive pattern precedes them. |
| inner `cut` | `tests/test_build_order.py` | Profile includes the axis. It follows a revolve, not a pattern. |
| `Groove` | `tests/test_gl_compiler_revolve_circle.py` | Annular (circle at r = 20 mm, radius 5 mm). It follows `Disk`, not a pattern. |
| `Bore` | `tests/test_propagation_extrude_in_revolve.py` | Profile includes the axis, and it precedes the pad pattern. |
| `cut_revolve` fixtures | `tests/test_part.py`, `tests/test_step_import_s1_native_ops.py`, `tests/test_profile_must_be_buildable.py` | Bores or refusal fixtures. None is the next solid after an additive circular pattern with an annular tool past the seed. |

`examples/nozzle.kenforma`'s header mentions a bore `cut_revolve`. The file does not call it. The NGV and compressor proxies have no `cut_revolve`. A later bore `cut_extrude` (T1's turbine bore) fails clause 1.

## Additive-pattern pins

An additive pattern is a `pattern_circular` or `pattern_linear` whose seed is fused, not cut. In this tree those parts are:

* `turbine_proxy_part`, `ngv_proxy_part`, `compressor_proxy_part` in `tests/bladerow_benchmark.py` (loft seeds).
* `examples/turbine_vane.kenforma` `VanePattern` (extrude seed). `CoolPattern` is a cut and stays sequential.
* `examples/transparency_inner.kenforma` `VanePattern` (extrude seed).
* `examples/turbopump_impeller.kenforma` `VanePattern` (extrude seed).
* `examples/starfighter_fuselage.kenforma` `WingPads` (extrude seed).

No shipped example has an additive `pattern_linear`. Bracket, patterned plate, and mount plate pattern cuts.

When this step is implemented, its occ report lists each of these head vs base. Kernel's turbine measurement is the one movement already in hand. The others are the pins that report has to show:

| Test | What it pins | Part |
|---|---|---|
| `tests/test_bladerow_perf.py::test_lofted_row_identity` | volume 14321.525046 mm³, 817 faces | turbine proxy |
| `tests/test_bladerow_perf.py::test_planned_fuse_face_ids_repeat_and_match_parallel_off` | 817-face explorer order between planned runs | turbine proxy |
| `tests/test_drawing_binding_occ.py` `BINDING_FLOOR` / `DISTINCT_FACE_FLOOR` | 28 / 28 names and distinct faces | `transparency_inner` |
| same tables | 58 / 58 | `turbine_vane` |
| same tables | 78 / 78 | `turbopump_impeller` |
| same tables | 36 / 36 | `starfighter_fuselage` |
| `tests/test_drawing_binding_occ.py::TestPolylineSidesBind::test_transparency_inner_binds_most_of_its_faces` | at least 20 bound names | `transparency_inner` |
| `tests/test_drawing_binding_occ.py::TestPolylineSidesBind::test_patterned_vane_sides_bind` | a `VanePattern.instance_*.side_*` name binds | `transparency_inner` |
| `tests/test_drawing_binding_occ.py::TestNoRegressionAgainstTheAuditBaseline` | the four floors above, as `>=` | the four parts |
| `tests/test_drawing_binding_occ.py::TestIndexedRevolveLateralsBind::test_the_impellers_hub_segments_bind` | at least 38 `lateral_` names | `turbopump_impeller` |
| `tests/test_drawing_binding_segment_placement_occ.py::TestTheImpellerBindsEveryFaceItHas::test_all_seventy_eight` | 78 covered faces | `turbopump_impeller` |
| `tests/test_drawing_binding_segment_placement_occ.py::TestNothingElseMoved` | floor 58 | `turbine_vane` |
| `tests/test_active_feature_brep.py::test_unmodified_examples_keep_main_volumes` | `EXAMPLE_VOLUMES_MM3`, including `transparency_inner.kenforma` | `transparency_inner` |

`test_gearbox_flange_identity` (503314.171220 mm³, 20 faces) and the spur-gear binding floors are cut patterns. They stay in the ordinary table. The fuse does not replace their sequential `_cut`.

This step comes after both prerequisites land: the compressor benchmark model fix (separate backlog item; #2645 waives the invalid proxy and does not fix it), and the `transparency_inner` fix (its own PR: one valid solid, positive volume). This step then pins only valid, positive volumes. On the current broken example, OCC's fuse probe moved `transparency_inner.kenforma` from **-10166.370614 mm³** to **-12566.370614 mm³** by flipping solid orientation (invalid, 2 solids, negative volume; the vanes only touch the hub along a line at r = 15). `test_unmodified_examples_keep_main_volumes` stays on the affected list. Single-`Build` sequential keeps -10166.370614. The binding floors did not move.

## Timing

This PR does not change the evaluator, so it has no fuse wall time of its own. The single-`Build` same-session medians are on the step-1 PR.

OCC's probe of this fuse, on their box, is not a median of three from this session: turbine **6.6–7.2 s** (volume **14321.523566 mm³**, **817** faces), NGV **4.79 s** (**5599.649765 mm³**, **1083** faces), compressor **8.41 s** (**52134.509560 mm³**, **559** faces). The compressor proxy fails `BRepCheck` on base and on head alike. Single-`Build` is bit-identical, so validity is unchanged. #2645 waives that gate. The benchmark model fix is a separate backlog item and must land before this step.
