# TJ-T7 — lofted blade-row build performance

## Folds

| Fold | Head | Base | What landed |
|---|---|---|---|
| 1 | `de2f463d` | `52521a08` | Spec and the first profile. Kernel REQUEST CHANGES, issuecomment-5847307208, four required items. |
| 2 | `3748ac7f` | `f0789307` | Rebase onto #2637. Pinned helper, determinism tests, parallel+OBB scoped to the pattern fuse and the tip cut, proxy timings for the NGV and the compressor. OCC review still pending. |
| 3 | `6c692098` | `f0789307` | Kernel REQUEST CHANGES, issuecomment-5847650057. Tip-cut predicate, face order against main, fallback test forces the primary path to fail. |
| 4 | `63b1d670` | `f0789307` | Lead ruling: this PR lands step 1 only, the bit-identical single-`Build` change. The multi-tool fuse is a separate PR. The under-5 s row stays open. |
| 5 | `0ce5e5c1` | `f0789307` | OCC APPROVE WITH CHANGES, review 5326500126. NGV and compressor identity through `FeatureEvaluator.evaluate`. Compressor `BRepCheck` waived. Relative timing gate. |
| 6 | `5d2be2bc` | `f0789307` | Lead ruling. Compressor validity stays waived: invalid on base and head alike, single-`Build` bit-identical. Fuse waits on the benchmark-model fix and the `transparency_inner` fix. |
| 7 | `9617f11e` | `96c3e86f` | OCC APPROVE WITH CHANGES, review 5326806442. Compressor volume pin keyed on `OCC.VERSION` (7.9.0 and 8.0.1). Main merged; no hand-resolved hunks. |
| 8 | `3452539a` | `96c3e86f` | Kernel REQUEST CHANGES, issue comment 5849383967. Unknown `OCC.VERSION` values use the 8.0.1 capture with `rel=1e-5` and do not raise. `7.9.0` and `8.0.1` stay exact. `_fuse` and `_cut` are checked with `ast` for no `Build()` call. The 0.75 ratio gate stays. |

This PR is step 1. It drops the second `Build()` in `_fuse` and `_cut`. The under-5 s row stays open. The multi-tool fuse is the next PR. Merge only by Lead.

## Overlap with #2637 (`f0789307`)

#2637 changes `kenforma/export/step.py` only. Two edits:

* The class docstring at the old line 900 grows by two lines (a closed shell is promoted with `ShapeFix_Solid.SolidFromShell`). Every later line in the file moves by **+2**.
* `_hollow_solid` wraps its `_cut` in a `FeatureBuildError` handler, and a new `_solid_from_closed_shell` (`:4167`) plus `_free_edge_count` (`:4268`) refuse an open offset shell. The shell's cut is `self._cut` at **`:4148`**.

Pattern, loft, and the pairwise helpers are the same functions, at the shifted lines below. The shell path is one of the **19** `_fuse` / `_cut` call sites. This PR's edit is inside `_fuse` and `_cut`: the two-argument constructor stays, the following `Build()` goes. That is two extra comment lines and one removed call in each helper, so lines after `_cut` move by **+2** relative to `f0789307`. On this commit, after the merge of main `96c3e86f`, the shell cut is `:4243`, `_solid_from_closed_shell` is `:4262`, and `_free_edge_count` is `:4363`. `SetRunParallel` and `SetUseOBB` are not set.

Line cites in the table are `f0789307` except `_fuse`, `_cut`, and the shell `_cut`, which are this commit after main `96c3e86f`. `part.loft` on `f0789307` is `kenforma/part/__init__.py:2742-2816`.

| Symbol | Line |
|---|---|
| Loft dispatch, seed cache, fuse into the accumulator | `kenforma/export/step.py:1120-1123` |
| `_cache_seed_shape` | `:2444` |
| `_apply_transform` (`copy=False` shares geometry) | `:2465` |
| `_own_placements` / `_flatten_pattern` | `:2481` / `:2535` |
| `_apply_pattern_linear` | `:2616` (fuse/cut at `:2636`) |
| `_apply_pattern_circular` | `:2640` (fuse/cut at `:2658`) |
| `_fuse` / `_cut` definitions | `:2950` / `:2965` (this commit, after main `96c3e86f`; `:2909` / `:2924` before that merge; `:2923` on `f0789307`) |
| `_loft` | `:3973` |
| Shell `_cut` | `:4148` on `f0789307`, `:4243` on this commit |

## Row closes when

This PR does not close the row. It lands step 1. The row stays open until the under-5.0 s gate below is met.

1. **The 28-blade row in this note is a proxy, not T1's turbine.** It has 27 vertices, a flat disk, and no bore cut. T1's turbine (spec on `cursor/tj-t1-sized-lofted-blades`) has 32-vertex sections, a conical disk over a 10.202 mm wheel, and a bore `cut_extrude` after the tip trim. The **under-5.0 s** gate is re-pinned on T1's committed blade builder once T1 phase 2 lands. Until that builder is in the tree, this unit does not treat the proxy's wall time as that gate. The step-1 check that does run is relative, in one session: the median of three `FeatureEvaluator.evaluate` calls of `turbine_proxy_part()` divided by the median of three pre-change evaluates (the second `Build()` restored on the same helpers) is at most **0.75**. `KENFORMA_SKIP_BLADE_ROW_BUDGET` skips that check. That ratio does not catch a restored second `Build()`: base `step.py` passes it at **0.6587**. `test_fuse_and_cut_do_not_call_build` reads `_fuse` and `_cut` with `ast` and refuses a `Build` call. The 0.75 threshold stays. Volume pins use **±0.01 mm³**. Test: `tests/test_bladerow_perf.py::test_single_build_ratio_against_pre_change`, marked `occ`.
2. A cold `FeatureEvaluator.evaluate` of `turbine_proxy_part()` matches the pre-change path and the capture on `f0789307`: volume **14321.525046 mm³** within **0.01 mm³**, face count **817**, one solid, the same explorer order, the same STEP bytes aside from the `FILE_NAME` timestamp, evaluator warnings empty, and `BRepCheck_Analyzer` valid. Test: `tests/test_bladerow_perf.py::test_lofted_row_identity`, marked `occ`. The NGV proxy is the same kind of check: volume **5599.649764 mm³** within **0.01 mm³**, **1083** faces, one solid, same explorer order, same STEP bytes, valid. Test: `test_ngv_row_identity`. The compressor proxy matches volume within **0.01 mm³**, **559** faces, explorer order and STEP bytes. The volume pin is keyed on `OCC.VERSION`: **52134.509560 mm³** on 8.0.1 (the capture on `f0789307`) and **52134.648889 mm³** on 7.9.0, each within **0.01 mm³**. Those differ by **0.139 mm³** (2.67e-6 relative) because the solid fails `BRepCheck`, so the absolute volume depends on the OCC build. Head still equals the pre-change path on each version (exact float equality). Any other version does not raise. It uses the 8.0.1 capture with `pytest.approx(rel=1e-5)`, which covers both reviewed volumes. `test_compressor_pin_unknown_occ_version_uses_relative_fallback` monkeypatches `OCC.VERSION` to `8.0.2` and checks that fallback. Lead waived it as a validity gate: it fails `BRepCheck` on base and head alike, and single-`Build` is bit-identical, so validity is unchanged. The model fix is a separate backlog item and must land before the fuse PR. This PR does not fix the model. The compressor `BRepCheck` prerequisite and the `transparency_inner` prerequisite stay waived on this single-`Build` PR.
3. `examples/gearbox_flange.kenforma` keeps volume **503314.171220 mm³** within **0.01 mm³**, face count **20**, one solid, warnings empty. Recaptured on `f0789307`. Test: `tests/test_bladerow_perf.py::test_gearbox_flange_identity`, marked `occ`.
4. The proxy tree, in order, is `disk_profile` sketch, `Disk` revolve (`hollow` false), `section_0`..`section_2` sketches, `Blade` loft, `Blades` `pattern_circular`, `tip_trim_profile` sketch, `TipTrim` revolve with `hollow=True`. `cut_revolve` registers as kind `revolve`. Test: `tests/test_bladerow_perf.py::test_benchmark_tree`, plain tier.
5. **Step 1 keeps today's geometry.** Dropping the second `Build()` is bit-identical to `f0789307`: same volume, same face count, same explorer order. Examples stay byte-identical. `pytest tests -m occ` on this commit and on `f0789307`, same environment, shows no moved pin. A moved pin stops the fold for Lead.
6. **The multi-tool fuse is the next PR, not this one.** Kernel measured that one-call fuse moving the turbine proxy by **0.00148 mm³** (14321.525046 → 14321.523566) and reordering **783 of 817** faces (explorer signature `c7ab06c9` → `21fc1f14`). That PR lists every additive-pattern pin that moves and carries the release-notes line for the face reorder. The tip-cut rule and the statement that face order changes against `main` belong there. The fallback-sort test on this branch (`test_tool_order_fallback_sorts_by_instance_index`) monkeypatches the primary ordering so it raises, then asserts the index order. The evaluator does not call that helper yet.
7. A user opening or rebuilding a part whose solid is a lofted body plus `pattern_circular` waits on this evaluate. No new command, palette row, or toolbar button. Viewport drawing of a general loft stays with T2 (`cursor/tj-t2-loft-viewport`); this unit does not change `kenforma/ui/gl/`.

## What already ships

| Piece | Where on `f0789307` | Behaviour |
|---|---|---|
| `part.loft`, `pattern_circular`, `cut_revolve`, `offset_plane` | `kenforma/part/__init__.py:2742`, `:2665`, `:2420`, `:3007` | The proxy is expressible. No API change. |
| Loft solid | `kenforma/export/step.py:3973` | `BRepOffsetAPI_ThruSections`, `CheckCompatibility(False)`. Three or more sections are a smooth loft. |
| Seed cache | `:1120-1123`, `:2444` | The loft is built once. The pattern reads that shape. |
| Placement | `:2465`, `:2640-2659` | `gp_Trsf` and `BRepBuilderAPI_Transform(..., copy=False)`. Each copy is then fused on its own. |
| Pairwise boolean | `:2909`, `:2924` | Two-argument constructor (already `IsDone`). This commit does not call `Build()` again. |
| Whole-part B-rep cache (#2571) | `kenforma/geometry/brep_cache.py:439-445` | Original `evaluate` unless `part._kenforma_share_brep`. Only `Part.independent_copy` sets that flag. A one-off part evaluates fresh. |

Kernel confirmed there is no Kernel hunk: the node's kind, name, params, and `suppressed` are what `feature_geometry_hash` reads, and the evaluator does not write them. Pattern instance names come from the tree (`Blades.instance_N.Blade.side_j`).

## Step 1 timing

Same session, three product evaluates each side, alternating, inside `test_single_build_ratio_against_pre_change`. The pre-change side is `FeatureEvaluator.evaluate` with the second `Build()` restored on the two-argument fuse and cut. Machine: Linux 6.12.94+, KVM, Intel Xeon, 4 vCPU, 16 GiB, no swap. Python 3.12.14, pythonocc-core 8.0.1, OpenCASCADE 8.0.1. One-minute load across the six runs moved from 0.62 to 0.98.

| Tree | Samples (s) | Median |
|---|---|---:|
| Base, second `Build()` restored | 28.404, 28.888, 28.930 | **28.888 s** |
| Head, second `Build()` dropped | 14.348, 14.468, 14.413 | **14.413 s** |

Every run: volume **14321.525046 mm³** within 0.01 mm³, **817** faces. Head / base is **0.499** (2.00×). The gate is that ratio at most **0.75**, and `KENFORMA_SKIP_BLADE_ROW_BUDGET` skips it. An earlier session on the same machine, separate processes, was base median 28.512 s (28.564, 28.469, 28.512) and head median 14.525 s (14.525, 14.432, 14.539), load 0.03 to 0.81, ratio 0.510.

Kernel's box (8 vCPU, shared), the pair named in the Lead ruling: **33.99 s** with the second `Build()`, **16.50 s** without it, **2.06×**, bit-identical (volume 14321.525046 mm³, explorer signature `c7ab06c9`).

`examples/gearbox_flange.kenforma` stays **503314.171220 mm³**, **20** faces.

## Examples and occ, head vs base

`examples/` in git is unchanged. 38 example parts were exported on both trees. 37 STEP bodies match aside from the `FILE_NAME` timestamp. `volute_casing` has the same volume **1234976.4110666213 mm³** and **167** faces on both; three cartesian points differ by **1.47e-14 mm** (a written `0.` becomes `-1.469576158977E-14`). Six files are assemblies and were not exported as parts. `pipe_expansion_loop` fails to export on both trees (`BRepOffsetAPI_MakePipeShell` is not done).

`pytest tests -m occ`, same interpreter, this branch's tests, `step.py` swapped:

| Tree | Failed | Passed | Skipped | Xfailed |
|---|---:|---:|---:|---:|
| Base, second `Build()` kept | 74 | 2105 | 314 | 1 |
| Head, second `Build()` dropped | 74 | 2105 | 314 | 1 |

The failure set matches. The failures are already present with the second `Build()` kept: missing `ezdxf`, `MakePipeShell` not done, and binding floors this OCC build already misses (turbine vane 40 against a floor of 58, turbopump impeller 72 against 78). Those counts did not move.

Touched file `tests/test_bladerow_perf.py` (the whole file, not `-m occ`) on `3452539a`. The file is not on main `96c3e86f`. Each run is one process. Python 3.12.14, pytest 9.1.1. Xfailed is 0 on both.

| `OCC.VERSION` | pythonocc-core | Result |
|---|---|---|
| 8.0.1 | 8.0.1 | 13 passed, 1 skipped, 0 xfailed, 531.13 s |
| 7.9.0 | 7.9.0 | 13 passed, 1 skipped, 0 xfailed, 529.53 s |

The skip is `test_compressor_brepcheck_is_valid` (`invalid on base; see backlog`). 7.9.0 also emitted three Swig deprecation warnings. The six occ passes from `9617f11e` are still there. The new occ pass is `test_compressor_pin_unknown_occ_version_uses_relative_fallback`. The six plain passes are the four from `9617f11e` plus `test_compressor_volume_pins_keep_the_reviewed_values` and `test_fuse_and_cut_do_not_call_build`. Known versions still use the exact pins and `abs=0.01`. Any other version uses the 8.0.1 capture with `rel=1e-5`.

Plain tier, `pytest tests -m "not occ and not gpu and not display and not latex"`, Python 3.12.3, pytest 9.1.1, `-n 4`, same interpreter, each tree imported from its own checkout. Head was run after the OCC file finished, so the two processes did not share the box.

| Tree | Failed | Passed | Skipped | Xfailed |
|---|---:|---:|---:|---:|
| Head `3452539a` | 3 | 28817 | 220 | 4 |
| Main `96c3e86f` | 3 | 28811 | 220 | 4 |

Head-only failure ids: none. The three failures are the same ids on both trees, and this environment has no PyQt6: `test_gl_empty_assembly.py::TestFitAndHomeOnAnEmptyScene::test_fit_leaves_that_camera_finite`, `test_home_restores_that_camera`, and `test_gl_resident_bindings.py::test_a_wheel_pose_reaches_stderr_under_default_logging`. Head's six extra passes are the plain tests in `tests/test_bladerow_perf.py`. `ruff 0.15.8 check .` exits 0. `part_geometry_hash` over every `examples/*.kenforma` is 67 parts, 67 pinned, drift empty. `GEOMETRY_HASH_VERSION` is 1. `git diff 96c3e86f -- examples` is empty.

## What this PR changes

`_fuse` (`:2950`) and `_cut` (`:2965`). The two-argument constructor already runs the boolean. This commit does not call `Build()` after it. That is all 19 call sites, including the shell cut and `gearbox_flange`'s bolt cuts. The pairwise loops in `_apply_pattern_circular` and `_apply_pattern_linear` stay. `SetRunParallel` and `SetUseOBB` are not set. `_common` still calls `Build()`; it is not one of the 19 sites.

## Compressor validity

Lead waived the compressor benchmark as a validity gate. `compressor_proxy_part` fails `BRepCheck_Analyzer` on base and on head alike. Single-`Build` is bit-identical, so validity is unchanged. The test waiver stays **invalid on base; see backlog**. The benchmark model fix is a separate backlog item. It must land before the fuse PR. This PR does not fix the model. Identity (volume, face count, explorer order, STEP bytes) still matches the pre-change path. The turbine and NGV proxies are valid on both paths.

| Proxy | Volume mm³ | Faces | `BRepCheck` |
|---|---:|---:|---|
| Turbine | 14321.525046 | 817 | valid, a gate |
| NGV | 5599.649764 | 1083 | valid, a gate |
| Compressor | 52134.509560 on 8.0.1; 52134.648889 on 7.9.0 | 559 | waived: invalid on base; see backlog |

## Planned next step

A separate PR, not this one. One multi-tool `BRepAlgoAPI_Fuse` on every additive circular or linear pattern. Do not land that here.

Kernel's numbers for that step on the turbine proxy: volume **14321.523566 mm³** (a shift of **0.00148 mm³**) and **783 of 817** faces at a new explorer index. Face count stays 817. Cut patterns stay one `_cut` per instance. That PR lists the additive-pattern pins head vs base and adds the release-notes line for the face reorder. The tip-cut predicate (which other cuts it catches) and the statement that explorer order changes against `main` are specified there. `canonical_face_signature` stays unused while planned runs agree with each other.

OCC's probe of that fuse (their box, not a median of three from this session): turbine **6.6–7.2 s** (volume **14321.523566 mm³**, **817** faces), NGV **4.79 s** (**5599.649765 mm³**, **1083** faces), compressor **8.41 s** (**52134.509560 mm³**, **559** faces). Explorer order is deterministic across repeats, processes, and parallel/OBB settings, and it differs from today's evaluate. Eight synthetic edge cases match sequential fuse on volume, face count, solid count and face set, and differ only in order: instances that do not touch the base, a mix of touching and floating, tools that overlap only each other, coplanar abutting, coplanar overlap, coincident duplicates, a tool identical to the base, and a tangent ring. Fuzzy value reads back **1e-7** (`SetFuzzyValue(0)` and `SetFuzzyValue(1e-9)` both come back as 1e-7). Write **1e-7, unchanged**.

The fuse PR comes after both prerequisites land: the compressor benchmark model fix, and the `transparency_inner` fix (its own PR: one valid solid, positive volume). That fuse then pins only valid, positive volumes. Nothing in this PR changes for that example. Single-`Build` sequential keeps **-10166.370614 mm³**. OCC's probe of the fuse on the current broken example moved it to **-12566.370614 mm³** by flipping solid orientation (invalid, 2 solids, negative volume). `tests/test_active_feature_brep.py::test_unmodified_examples_keep_main_volumes` stays on the fuse PR's affected-test list.

* **R4.** The face-order test for that step asserts on `FeatureEvaluator.evaluate`, the product path. `planned_turbine_solid` is test helper code and does not guard the product path.

### Kernel seat — no hunk

Unchanged from fold 1. `kenforma/part/` already exposes the features. The #2571 cache is not on this cold path. No new cache key.

## Dependencies

* **T1** owns the micro-turbojet blades and the ≤ 20 s open. This unit's 5 s gate is re-pinned on T1's committed builder (turbine, NGV, and compressor). The builders in `tests/bladerow_benchmark.py` stand in until that builder exists. The example is not on `f0789307`.
* **T3** spline sections and **T4** guided lofts run inside `_loft`, before the loft dispatch caches the seed (`:1120-1123`). The pattern still sees one seed and shared placements. The identity pins cover the polyline seed only.
* This unit does not depend on T2, T5, or T6. Viewport drawing of the lofted row stays T2.

## Benchmark builder

`tests/bladerow_benchmark.py` is the pin. The constants Kernel's prose rebuild had to guess are named there:

* Camber: `phi` linear in chord fraction, leading edge at fraction 0, trailing edge at 1. Before the centroid shift the leading edge is at axial 0 and the trailing edge at `+AXIAL_CHORD_MM` (6.802).
* NACA trailing coefficient `NACA_A4 = -0.1015`.
* Thickness along the camber normal `(-cos phi, sin phi)`, positive for `theta <= pi`.
* YZ `offset_plane` maps sketch `(u, v)` to world `(radius, u, v)`.
* Turbine and NGV sections are centroid-shifted. Compressor strips are not.
* Turbine stations 21.80 / 27.90 / 34.00 mm, t/c 0.20 → 0.08, flat disk r = 22.80 mm from z = −3.901 to 3.901, tip trim r = 33 to 40, axial −7.901 to 7.901. No bore.
* NGV: shrouds r = 21.982–23.982 and 31.816–34.016, chord 5.222 mm, t/c 0.15, 37 vanes, sections at 22.982 / 27.899 / 32.816 mm.
* Compressor: quarter-ellipse hub from r = 7.30 at z = 0 to r = 33 at z = 20.86, six strips, thickness 0.748 mm, exit theta 30° linear in z, 12 blades, no shroud trim.

Identity pins are `test_lofted_row_identity`, `test_ngv_row_identity`, `test_compressor_row_identity`, and `test_gearbox_flange_identity`. Each row test compares `FeatureEvaluator.evaluate` with the pre-change path (volume within 0.01 mm³, face count, explorer order, STEP bytes). The compressor validity check is skipped: invalid on base; see backlog. The fallback-sort test forces the primary ordering to fail. The evaluator does not call that helper. `test_planned_fuse_face_ids_repeat_and_match_parallel_off` still builds with `planned_turbine_solid`. That is not the product-path face-order check. The product-path check is the row identity tests.
