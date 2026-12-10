# TJ-T8: assembly clash-check performance

Status: phase 1 spec. No clash-path code in this commit. Owning seats: Kernel (`kenforma/assembly/`) and OCC (the hot calls are `BRepExtrema` and `BRepClass3d`). The panel sentence is a small declared hunk in `kenforma/ui/`, which the UI seat owns.

The profile tables below are the original capture on `main` `52521a08` merged locally with `origin/examples/micro-turbojet` `d64f4b77` (local merge `ec639904`). This fold did not re-measure. Numbers from the Kernel issue comment and from OCC review `5326575338` are labelled as those reviews. Anything this sandbox did not run is **unverified here**.

## Folds

| Fold | Head | Base | What landed |
|---|---|---|---|
| 0 | `79000359` | `52521a08` | Spec and the first profile. T7's second `Build()` subtracted once. |
| 1 | `e9a8f271` | `79d54018` (merge `4eca87eb`) | Kernel REQUEST CHANGES (issue comment 5847461768). UI review 5326346083. OCC APPROVE WITH CHANGES, review 5326575338. Named phase-2 techniques, relative gates, identity plan, panel literals, fixture blobs. T7 step 1 (#2645) is on this main. |
| 2 | `5083059a` | `b7668664` | Kernel REQUEST CHANGES (issue comment 5862561078). Last fold. Option (a): no extrema reorder. K5 in-process base switch and warm-up. K3/R3 record-only outcome hook. Nits. Planner already fixed the PR body (item 4). |

## Fold 1 resolutions

Reviewed head `7900035925d48229ef635edcac98ce849b0173b8`. No inline review comments. The UI and OCC reviews are the other two seat notes on that head.

| Item | Source | Resolution |
|---|---|---|
| K1. Name a mechanism that reaches ≤ 10.0 s, or re-scope | Kernel required | Item 1 is **unchanged: strict AABB miss**. The three result-identical techniques OCC prototyped (single `Perform`, extrema multithreading, cheaper-first order with the box filter) are the phase-2 plan. OCC's table on that review's box puts the T7-adjusted tree at about 36 s → about 18 s (**estimate from that review, ~0.50×**, unverified here). Phase 2's CI gate is that proven ratio, not ≤ 10 s. The row-close ≤ 10.0 s / 0.28× target stays, and this plan does not yet name a result-neutral mechanism that closes 18 → 10. See [Phase 2 techniques](#phase-2-techniques) and [Budgets](#row-closes-when). |
| K2. Every pruning or sample change must be proven conservative | Kernel required | Phase 2 uses only the result-neutral set: classifier reuse (optional), drop vertex/centroid samples outside the overlap AABB, skip a solid's own vertices against itself, cheaper-first `AND` order, single extrema `Perform` (empty constructor, `SetMultiThread`, `LoadS1`/`LoadS2`, one `Perform()`), extrema multithreading with **no reorder**. **Not allowed without a proof:** fewer or moved grid points, an early return before the grid, or a change to `_GRID`, `_PROBE_POINTS`, or `_MAX_BOX_PAIRS`. No new lower bound is named; `_proven_clear` stays the bound. Near-miss pins at 2e-4, 1e-4, 5e-5, and 0 mm on non-axis-aligned geometry are in the identity plan. Fold 2 takes Kernel option (a). |
| K3. Identity test plan against main | Kernel required | [Identity](#identity). Existing unit classes stay. Pins in both `thin=True` and `thin=False`. The 29 contact-clear pairs are their own assertion. `distance_si` and the pair set compare exactly. The #2548 volume oracle stays a separate test. Fold 2 adds the record-only outcome hook (aabb / proven / gap / shell / contact / clash). |
| K4. Fixture and gate must exist in CI | Kernel required | [Fixture](#fixture). The 22 example blobs are pinned to `d64f4b77` / #2548. Until #2548 merges, phase 2 checks a copy under `tests/`, not a new example-registry row. The current skip in `test_micro_turbojet_is_pinned_when_the_example_is_present` is the record until that copy or merge exists. |
| K5. Host-robust perf gate | Kernel required | The base is main's clash path, restored by a test-only switch in `clash.py` (main's two-shape constructor for the distance query, single-threaded extrema, today's point order, no box filter; main dropped its second extrema `Perform()` at `e2e9ed59`, and the depth query keeps constructor plus `Perform()`). One discarded warm-up `clashes()` call (process-wide `brep_cache`, LRU `BREP_CACHE_LIMIT = 32`), then head and base interleaved in one process, N ≥ 5 pairs (even: head then base; odd: base then head). The gate is the median of those per-run `head/base` ratios, not a single sample and not `min(head)/min(base)` (#3058). Record load / `os.cpu_count()` / `OCC.VERSION`. `KENFORMA_SKIP_CLASH_BUDGET` skip. Absolute ≤ 10.0 s is the quiet-reference-host row-close figure only. |
| K6. Relationship to thin-crossing P1 | Kernel required | Cite #2589 (`a6cc4cc4`). `_thin_overlap` behaviour, caps, and pin tests are unchanged. Phase 2 does not reorder extrema solutions, so the thin probe still walks OCC index order. No coarse sample removed in phase 2 relies on the thin probe to catch what the coarse pass would have caught. |
| K7. Exact panel sentences | Kernel required + UI B1–B3 | [Panel sentences](#panel-sentences). Literals, U+2026, `mark_stale` on `_checking`, and the existing pin replacements. The panel hunk stays in this unit. |
| K8. Hash / face-name / cache-key impact | Kernel required | **None.** Phase 2 changes no geometry hash, face name, `brep_reuse_key`, `part_geometry_hash`, or `GEOMETRY_HASH_VERSION`. Classifier / `Bnd_Box` reuse is one query, keyed like `_precheck_key`, not `id(shape)` across queries. Row item 5's later feature-hash cache is out of scope. `_note_truncation('box walk', …)` and `NoBoundaryDistance` text stay. |
| R1. Name the techniques in the plan | OCC required | [Phase 2 techniques](#phase-2-techniques). The old "fewer samples and a tighter bound" line is gone. |
| R2. Multithreaded extrema and ordering | OCC required | Phase 2 does not reorder extrema solutions. `SetMultiThread(True)` is enabled only in-process (a keyword from `find_clashes`; `clash_placed_solids` defaults it off, so the worker stays single-threaded). A test asserts that the multithreaded solution sequence (`NbSolution`, and per index the support types, support shapes and points) equals the single-threaded one on the existing thin-crossing cases and the turbojet fixture, on OCC 7.9.0 and 8.0.1. If it ever differs, multithreading stays off. |
| R3. Identity pins cannot catch a missed clash | OCC required | Keep `STARFIGHTER_CLASHES` in the head gate. Add a positive turbojet-path fixture (nudged vaporiser × manifold) and a thin-sliver case. Phase 2 adds a record-only outcome hook in `clash_placed_solids` (one label per return: aabb / proven / gap / shell / contact / clash). Compare that full sequence, not only the hit list. |
| R4. Make the gate relative | OCC required | Same-session T7-adjusted base, ≤ 0.60× for phase 2 (the proven-technique band; OCC measured ~0.50×, **unverified here**). Row-close remains ≤ 0.28× (Kernel's 10.0/35.765; OCC wrote 0.3×). `KENFORMA_SKIP_CLASH_BUDGET`. #3058 replaced min-of-3 with the median of N≥5 interleaved per-run `head/base` ratios. |
| R5. T1 stand-in depends on T7 step 2 | OCC required | The < 20 s stand-in is contingent on T7 step 2 (multi-tool fuse), not only on the double `Build()`. Pair pins are captured after T7 step 2 lands, or re-verified then. Ten of the 22 turbojet files use `pattern_*`. |
| B1–B3. Panel wait states, `mark_stale`, existing pins | UI required | [Panel sentences](#panel-sentences). |
| UI note. Counter jumps after AABB | UI non-blocking | Spec now says so. 342 of 435 pairs are AABB-clear. Unverified here. |
| UI note. Hidden dock has no progress | UI non-blocking | Fine for T8. Status-bar mirror while the dock is hidden is UI backlog, not this unit. |
| OCC nit. Item 1 "keeps" in-band gaps | OCC note | Corrected: `_overlap` already clears any positive AABB gap, including a gap inside the 1e-4 mm band. Sending in-band gaps to the exact path would be a new, safe change. Phase 2 does not do that. |
| Kernel nit. Hunk table lists files only | Kernel note | `step.py` is in [Not this unit](#not-this-unit), not the hunk table. |
| Kernel nit. `_volume_overlap` docstring | Kernel note | Phase 2 fixes the `_volume_overlap` docstring (`clash.py:1027`) when it clips vertices: a solid's own vertex is ON itself, so `and` never counts it as IN/IN. The "vertices catch a corner buried in the other solid" text is there, not in `_coarse_overlap`. |
| Kernel nit. `thin=False` misses some cases | Kernel note, for Planner | T8 must not change those results. Follow-up row, not this unit. |
| T3 #2757 | Planner | **No conflict.** See [T3](#t3-2757). |

## Fold 2 resolutions

Reviewed head `b76686648390d7b7697c8523a42cd3be556421b9`. Kernel re-review, issue comment 5862561078. Last fold. Item 4 (PR body) is Planner's; this fold does not edit the PR body.

| Item | Source | Resolution |
|---|---|---|
| 1. K2 / R2 / K6. "sorted truncate" is not result-identical | Kernel required | **Option (a).** Phase 2 does not reorder extrema solutions. `SetMultiThread(True)` is enabled only in-process (a keyword from `find_clashes`; `clash_placed_solids` defaults it off, so the worker stays single-threaded). A test asserts that the multithreaded solution sequence (`NbSolution`, and per index the support types, support shapes and points) equals the single-threaded one on the existing thin-crossing cases and the turbojet fixture, on OCC 7.9.0 and 8.0.1. If it ever differs, multithreading stays off. |
| 2. K5. Phase-2 gate cannot be measured as written | Kernel required | The base is main's clash path, restored by a test-only switch in `clash.py` (main's two-shape constructor for the distance query, single-threaded extrema, today's point order, no box filter; main dropped its second extrema `Perform()` at `e2e9ed59`, and the depth query keeps constructor plus `Perform()`). One discarded warm-up `clashes()` call (the process-wide `brep_cache`, LRU `BREP_CACHE_LIMIT = 32`), then head and base interleaved in one process, N ≥ 5 pairs; the gate is the median of those per-run ratios (#3058; the original fold used min-of-3). Implementation row is a turbojet copy **and** a timing helper. |
| 3. K3 / R3. Pair-outcome comparison has no mechanism | Kernel required | Phase 2 adds a record-only outcome hook in `clash_placed_solids` (one label per return: aabb / proven / gap / shell / contact / clash). The base sequence is produced by the item-2 switch in the same run, or captured once on a named main sha and committed to `tests/clash_pins.py` as the list plus its sha256. Head must match for the turbojet fixture, the positive vaporiser × manifold fixture and the thin-sliver case, in both `thin` modes and both pre-check modes. |
| 4. K1. PR body contract | Kernel required | Planner already replaced the body. This fold does not edit it. |
| Nit. Single `Perform` | Kernel note | Empty constructor, `SetMultiThread`, `LoadS1`/`LoadS2`, then one `Perform()`. Not "keep the constructor result". `_boundary_depth_mm` (`clash.py:1548–1549`) gets the same double-compute removal. |
| Nit. `_volume_overlap` docstring | Kernel note | The "vertices catch a corner buried in the other solid" text is in `_volume_overlap` (`clash.py:1027`), not `_coarse_overlap`. |
| Nit. Panel pins | Kernel note | Pins also include `Interference  ·  2 pairs  ·  partial` and the `verifying` captions (`test_ui_interference_panel.py` l.144, 151, 152, 174). `show_partial` with unknown `total` keeps today's `VERIFYING_CAPTION`. |
| Nit. Name the thin-sliver cases | Kernel note | The 0.2 mm oblique plate (a clash in both `thin` modes; Kernel 5883999060), and the 9e-5 mm planar overlap (a clash with `thin=True` only). |

## T7

T7 step 1 (#2645) has landed on `origin/main`: `_fuse` and `_cut` keep the two-argument constructor and do not call `Build()` again. This unit still does not edit those functions. The original 1.987 s second-`Build()` exclusive time is T7's and is subtracted once from the `52521a08` profile. After this fold merges `origin/main`, a new same-session base is already the T7-adjusted path. This fold did not take that reading.

T7 step 2 (#2656, multi-tool fuse) is a separate draft. It is not in this unit. OCC's R5 stands: on a T1-count stand-in, `_placed_solid` of the patterned blades is dominated by that fuse. T7's published proxies put that step at **46.9 s → 4.8 s** (NGV) and **78 s → 8.4 s** (compressor). Those figures are T7's, not a T8 measurement. Additive patterns change face order; T8 pair pins wait for that land or are re-verified after it.

## T3 (#2757)

**No conflict** with the approved T3 build at `15d989bc`. T3's files are the spline exporter, `kenforma/geometry/hashing.py`, sketch loop helpers, and loft tests. T8's phase-2 files are `clash.py`, the interference panel constants, and clash/panel tests. T8 still does not edit `step.py` or `hashing.py`. T3 keeps `GEOMETRY_HASH_VERSION = 1`. T8's hash impact is none.

If the T1 stand-in later uses T3-built spline loft sections, recapture those pair pins on that tree. That is a fixture recapture, not a T3/T8 edit clash.

## #2589 (thin-crossing P1)

P1 landed as #2589 (`a6cc4cc4`). Its brief set a gate of no more than 10% over a 40.4 s baseline; Lead accepted +11%. The original T8 base **37.752 s** already includes P1 (852 `IntTools_FaceFace` calls in that profile). T8 does not duplicate P1. It may edit `_volume_overlap` / `_coarse_overlap` only in the result-neutral ways named below. `_thin_overlap`'s behaviour, `_MAX_BOX_PAIRS=32`, `_PROBE_POINTS=12`, the truncation warning, and the existing thin-crossing pin tests stay. No coarse sample removed in phase 2 is allowed to lean on the thin probe for a clash the coarse pass would have caught.

## #2637 and #2561

#2637: no turbojet part uses `shell`, and the clash path never reaches `_hollow_solid`. No interaction.

#2561: main's clash path is already spawn processes (`SpawnClashPool`). The only file overlap is the panel hunk. If that rebase lands before phase 2, phase 2 rebases onto it so the panel hunk is written once.

## Row closes when

1. **Broad phase, unchanged: strict AABB miss.** `Assembly.clashes` keeps the solid `Bnd_Box` prefilter in `clash_placed_solids` (`kenforma/assembly/clash.py`). `_overlap` returns `None` on any positive axis-aligned gap, including a gap inside the contact band `_DEGENERATE_MM` (`1e-4` mm). `clash_placed_solids` already returns `None` when `_overlap(...) is None`. Phase 2 does not send in-band gaps to the exact path. Boxes that meet (flush or overlapping) still take the existing exact path: face-box / shared-axis bound (`_proven_clear`), then `BRepExtrema`, then the shell rule, then the interior probe. That classifier stays. `BRepAlgoAPI_Common` is not part of `Assembly.clashes`. `Bnd_OBB` is not added: OCC's review found AABB already clears 342 of 435 pairs and `_proven_clear` costs 0.4–0.5 s on that box.
2. **Skip rules, existing meaning only.** Each rule below is already how a pair becomes a non-clash. Phase 2 does not add a mate-table skip or a same-part-file skip.
   - An instance is never paired with itself. `find_clashes` walks `i < j` (`clash.py` `find_clashes`). `clash(a, b)` raises `ValueError` when `a is b`.
   - An instance with no `Part` is left out of the pair list (`find_clashes`).
   - A part with no active solid is not a clash. `_placed_solid` returns `None`, and `_clash_pair` returns `None`. The pool uses the same rule (`kenforma/tools/clash_subprocess.py`, the prepare loop, #2574).
   - Solid AABBs that miss are clear (`_overlap` returns `None`, `clash_placed_solids` returns `None`).
   - A face-box or shared-axis gap past the contact band, with every shell `OUT` of the other solid, is clear (`_proven_clear`). `IN`, `ON`, and `UNKNOWN` are not clear. The mass centroid is not a clearance. Phase 2 does not add another bound.
   - Face-to-face contact is clear when no sample is strictly inside both solids (`clash.py` module docstring; `_volume_overlap`). A declared `mate_coincident` is not itself a skip. The fuel-manifold × vaporiser pairs are coincident mates and they still run the interior probe; that is the current rule, and it stays.
   - Two instances of one part file are still checked. Nothing in `find_clashes` treats “same part” as a non-clash.
3. **Progressive results.** The delivery path on main stays: `InterferenceChecker.report_ready` → `MainWindow._on_interference_report`, which drops a delivery whose `revision` or `assembly_id` no longer matches. A partial delivery with a new hit calls `show_partial` and `apply_clash_report`. A partial delivery with no new hit calls only `show_pair_progress`. The final delivery calls `load_report`. Only the final delivery, and only when `announce` is set, sends `clash_notice` (empty result: nothing). T8 changes none of that, and does not change the viewport marks. The panel *text* for the three wait states is the table in [Panel sentences](#panel-sentences).
4. **Cancellation.** A superseding rebuild or a close cancels between pairs by the existing path: `_run` calls `_invalidate_interference` before the runner, `InterferenceChecker.invalidate` bumps the revision and calls `SpawnClashPool.cancel`, and close calls `InterferenceChecker.shutdown`. Queued pairs are dropped. A worker inside `Perform` is killed (`Process.kill`); `Perform` holds the GIL and ignores `SIGTERM` (`clash_subprocess.py` module comment on `PAIR_TIMEOUT_S`). No second cancel event.
5. **Optional, already measured on the original tree.** Reusing one `BRepClass3d_SolidClassifier` per solid across the query changed `37.752 s` to `37.063 s` (0 hits either way). Caching `Bnd_Box` is a `0.066 s` phase. Neither closes the budget. A feature-hash key, if a later cache is kept, is `brep_reuse_key` / `part_geometry_hash` (`GEOMETRY_HASH_VERSION` in `kenforma/geometry/hashing.py`). That later cache is **out of scope**. Any classifier or `Bnd_Box` reuse in phase 2 lives for one query and is keyed like `_precheck_key`, not by `id(shape)` across queries. T7 (#2645) owns `_fuse` and `_cut`. This unit does not edit those functions. Pattern-seed sharing stays optional and is not required for the clash budget.
6. **Budgets.** Method for every numbered reading: in-process `assembly.clashes()` (default `thin=True`), after `KenformaRunner.run` on the turbojet fixture in [Fixture](#fixture). Wall clock is `time.perf_counter`. The base is main's clash path, restored by a test-only switch in `clash.py` (main's two-shape constructor for the distance query, single-threaded extrema, today's point order, no box filter; main dropped its second extrema `Perform()` at `e2e9ed59`, and the depth query keeps constructor plus `Perform()`). One discarded warm-up `clashes()` call (the process-wide `brep_cache`, LRU `BREP_CACHE_LIMIT = 32`), then head and base interleaved in one process, N ≥ 5 pairs (even: head then base; odd: base then head). The gate is the median of those per-run `head/base` ratios (#3058), not a single sample and not `min(head)/min(base)`. Record load average, `os.cpu_count()`, and `OCC.VERSION` next to the number.

   **Original capture** (one run, `perf_counter`, 4 vCPU Intel Xeon, 15 GiB RAM, Linux, pythonocc-core 7.9.3, `OCC.VERSION` 7.9.0, double `Build()` still present): interactive **7.013 s**, clash **37.752 s**, 0 clashes. T7-adjusted by subtracting the measured second `Build()` **1.987 s**: clash **35.765 s**. Interactive **7.013 s** does not move. `report_clashes` (`thin=False`) on a warm process: **27.122 s**, 0 clashes.

   **Phase-2 CI gate (this plan can reach).** Same session, same host, head vs the T7-adjusted base restored by the test-only switch above (current `main` after #2645): median of N≥5 interleaved per-run `head/base` ratios ≤ **0.60** (#3058; the original plan used `min(head) ≤ 0.60 × min(base)`). OCC's cumulative prototype on review `5326575338` sat at about **0.50×** (36.42 s → 18.06 s on 7.9; 36.05 s → 17.79 s on 8.0.1). Those are that review's numbers, **unverified here**. 0.60× is the slack band around that prototype, not a claim that this fold measured 0.60×. `KENFORMA_SKIP_CLASH_BUDGET` skips the ratio so a loaded CI box does not fail on noise.

   **Row-close target (not this phase-2 plan).** Head ≤ **0.28×** the same-session T7-adjusted base (10.0 / 35.765; OCC rounded the same idea to 0.3×), and **≤ 10.0 s** on the quiet reference host that produced 37.752 s. Phase 2 does not close the row. Closing 18 → 10 needs a further result-neutral mechanism with a prototype number on the same tree. This fold does not have one. See [What is left after ~18 s](#what-is-left-after-18-s).

   **T1 stand-in**, until #2641 lands: the same assembly with patterned blades at 12 compressor, 13 diffuser, 37 NGV, and 28 turbine (lofted sections when that feature is on the tree, otherwise the existing extrude at those counts). The **< 20.0 s** head budget is contingent on T7 step 2, which dominates `_placed_solid` on those patterned parts. It is **not** a T8-only claim, and it is **unverified here**. T7's boolean half is not counted twice. Pair pins on that stand-in are captured after T7 step 2, or re-verified then.

7. **Identity.** See [Identity](#identity).

## Profile

Measurement tree, local only, not pushed: `main` `52521a08` merged with `origin/examples/micro-turbojet` `d64f4b77` (local merge `ec639904`). `origin/cursor/async-interference-check-d3e1` (`d0dd0f5b`) did not merge cleanly. Conflicts: `kenforma/ui/assembly_view.py`, `interference.py`, `interference_check.py`, `interference_panel.py`, `mainwindow.py`, `tests/test_ui_interference.py`, `tests/test_ui_interference_wiring.py`. That branch is 55 commits behind `main` and has three commits of its own. It was left out of the measurement.

`KenformaRunner.run` on the assembly: 7.013 s, success, 30 instances with a part, 69 mates. Candidate pairs: 435 = 30×29/2. `Assembly.clashes`: 37.752 s, **0 hits**. Historical #2561 figures (72.8–79.5 s, 15 pairs) were not reproduced on this tree. The 15 pairs in the current test comment are the retired centroid hits.

Kernel's review box (pythonocc 7.9.3 / `OCC.VERSION` 7.9.0, load 12 → 27 on 4 vCPU) did **not** reproduce 37.752 s as wall time: two in-process clash runs were **69.549 s** and **63.402 s** wall, **44.286 s** and **39.500 s** CPU. Peak RSS 185 MB. That is why the gate is a same-session ratio, not an absolute second count on every host.

OCC's review box (pythonocc 7.9.0 and 8.0.1, load average 4–5; compare ratios) read base **40.19 s** / **37.28 s** for the same method. Attribution matched the table below, with one miss: constructor **5.816 s** and `Perform` **5.780 s** are not two phases of one query. `_boundary_extrema` (`clash.py:946-947`) builds `BRepExtrema_DistShapeShape(a, b)`, which already computes the distance, and then calls `Perform()` again. That double work sits in `clash.py`, which T8 owns. On six synthetic contact cases the constructor-only result and the constructor-plus-`Perform` result were identical (`IsDone`, `Value`, `NbSolution`, solution points in order) on both OCC versions. **Unverified here.**

### Phases (wrapper-inclusive, one `clashes()` call)

| Phase | Calls | Seconds | What it is |
|---|---:|---:|---|
| Pair enumeration | 435 | 0.035 | `find_clashes` minus the pair bodies. 435 candidates, 0 clashes |
| `_placed_solid` | 30 | 4.379 | `FeatureEvaluator` plus `BRepBuilderAPI_Transform`. The 74 Fuse and 74 Cut builds sit here. See the boolean section |
| `Bnd_Box` / `brepbndlib.Add` | 1424 | 0.066 | Solid and face boxes |
| `_proven_clear` | 93 | 0.812 | Face-box gap and shared-axis shells |
| `BRepExtrema_DistShapeShape` | 47 | 11.602 | Constructor 5.816 s exclusive, `Perform` 5.780 s exclusive |
| Shell containment | 18 | 0.121 | `_shell_contained` |
| Volume / interior probe | 29 | 20.726 | `_volume_overlap`. `BRepClass3d_SolidClassifier.Perform` 7965 calls, 19.654 s exclusive. `_coarse_overlap` 14.971 s of that |
| Volume properties | 30 | 0.054 | `_centroid_mm`. `brepgprop_VolumeProperties` 96 calls, 0.145 s exclusive, some inside the part build |
| `IntTools_FaceFace.Perform` | 852 | 0.296 | Thin crossing probe, exclusive |
| `BRepAlgoAPI_Common` | 0 | 0 | Not called by `Assembly.clashes` |
| `BRepMesh_IncrementalMesh` | 0 | — | No Python call. Any tessellation sits inside `DistShapeShape` or the classifier |

Python overhead is the remainder after those OCC frames: on the order of 1 s of the 37.752 s. cProfile counted 3,105,145 function calls.

### Pair outcomes

| Outcome | Pairs |
|---|---:|
| AABB miss | 342 |
| Broad-phase clear (`_proven_clear`) | 46 |
| Gap clear (extrema, then shells out) | 18 |
| Contact clear (interior probe, no shared interior) | 29 |
| Clash | 0 |

342 + 46 + 18 + 29 = 435. 47 extrema calls = 18 + 29. 93 `_proven_clear` calls = 46 + 47.

On this assembly the AABB miss is almost immediate, so a live pair counter jumps (UI review: to about 390 of 435) and then crawls through the contact pairs. That is honest progress, not a bug.

### Ten slowest pairs

| Seconds | Outcome | Pair | Dominant piece |
|---:|---|---|---|
| 8.199 | gap clear | `outer_liner` × `fuel_manifold` | extrema 8.127 s |
| 5.779 | contact clear | `fuel_manifold` × `vaporiser_2` | volume probe 5.537 s |
| 4.828 | contact clear | `fuel_manifold` × `vaporiser_1` | volume probe 4.563 s |
| 3.680 | contact clear | `fuel_manifold` × `vaporiser_3` | volume probe 3.421 s |
| 3.453 | contact clear | `fuel_manifold` × `vaporiser_4` | volume probe 3.205 s |
| 2.237 | contact clear | `fuel_manifold` × `vaporiser_0` | volume probe 1.992 s |
| 0.684 | contact clear | `nozzle_ring` × `exhaust_cone` | extrema 0.543 s |
| 0.678 | contact clear | `fuel_manifold` × `vaporiser_5` | volume probe 0.420 s |
| 0.667 | contact clear | `outer_liner` × `combustor_head` | extrema 0.442 s |
| 0.385 | contact clear | `diffuser_backplate` × `intake_horn` | volume probe 0.181 s |

The six manifold × vaporiser pairs are `mate_coincident` on `ManifoldEnd` / `StubEnd_i` (`examples/micro_turbojet.kenforma` on the #2548 branch). Blade parts are not in this list. `compressor_wheel`, `turbine_wheel`, `nozzle_ring`, and `diffuser_backplate` are the parts T1’s counts will make heavier; `nozzle_ring` × `exhaust_cone` is the slowest of those here, at 0.684 s.

### cProfile, top 15 cumulative

`37.752 s` total. Path prefix `/tmp/tj-t8-measure/` omitted.

| cumtime | calls | function |
|---:|---:|---|
| 37.752 | 1 | `assembly/__init__.py:2196(clashes)` |
| 37.748 | 1 | `assembly/clash.py:267(find_clashes)` |
| 37.713 | 435 | `assembly/clash.py:705(_clash_pair)` |
| 33.332 | 435 | profiler wrapper around `clash_placed_solids` |
| 33.328 | 435 | `assembly/clash.py:729(clash_placed_solids)` |
| 20.727 | 29 | `_volume_overlap` |
| 19.658 | 7965 | `BRepClass3d.py` `Perform` |
| 19.654 | 7965 | `BRepClass3d_SolidClassifier_Perform` |
| 19.530 | 9354 | `builtins.any` |
| 19.522 | 7837 | `clash.py:1565(_inside)` |
| 19.507 | 15674 | `_inside` genexpr |
| 19.503 | 7837 | `clash.py:1722(_in)` |
| 14.971 | 29 | `_coarse_overlap` |
| 11.602 | 47 | `_boundary_extrema` |

### cProfile, top 15 exclusive

| tottime | calls | function |
|---:|---:|---|
| 19.654 | 7965 | `BRepClass3d_SolidClassifier_Perform` |
| 5.816 | 47 | `new_BRepExtrema_DistShapeShape` |
| 5.780 | 47 | `BRepExtrema_DistShapeShape_Perform` |
| 1.987 | 148 | `BRepBuilderAPI_MakeShape_Build` |
| 1.025 | 74 | `new_BRepAlgoAPI_Fuse` |
| 0.962 | 74 | `new_BRepAlgoAPI_Cut` |
| 0.296 | 852 | `IntTools_FaceFace_Perform` |
| 0.145 | 96 | `brepgprop_VolumeProperties` |
| 0.067 | 1 | `GeomInt.py` import |
| 0.063 | 68154 | `TopoDS_Shape_IsSame` |
| 0.062 | 1704 | `_face_tolerance_mm` |
| 0.062 | 2840 | `brepbndlib_Add` |
| 0.058 | 167 | `_faces_incident` |
| 0.057 | 107115 | `TopExp_Explorer_Current` |
| 0.056 | 32970 | `BRep_Tool_Tolerance` |

### Follow-up measurements (same machine, still 0 hits)

| Change | Seconds | Note |
|---|---:|---|
| One classifier object per solid for the whole query | 37.063 | 30 classifiers, 7837 `Perform`s, 15424 vertices enumerated |
| Classify only vertices inside the overlap AABB | 36.648 | 15424 vertices down to 2754 kept, 5752 `Perform`s |

Those two are the only T8-owned savings the original spec measured (0.69 s and 0.42 s). They do not close 35.765 → 10.

`report_clashes` (`thin=False`) on the warm process: 27.122 s, 0 hits, `unavailable is None`.

## Phase 2 techniques

Phase 2 starts only after Planner’s GO with Kernel and OCC approval. It lands the three techniques OCC prototyped as result-identical on the whole pair-outcome hash, plus the identity and panel work. It does not drop sample points. It does not change `_GRID`, `_PROBE_POINTS`, or `_MAX_BOX_PAIRS`.

OCC's cumulative table (review `5326575338`; load average 4–5; **unverified here**; each row includes the rows above it; pair-outcome hash `45ce01e602` on every row, 0 clashes):

| Variant (cumulative) | 7.9 wall | 8.0.1 wall |
|---|---:|---:|
| base | 40.19 s | 37.28 s |
| + T7 single Build | 36.42 s | 36.05 s |
| + one extrema `Perform` | 30.83 s | — |
| + `SetMultiThread(True)` on extrema | 25.93 s | 25.22 s |
| + coarse probe: same points, cheaper order | 18.06 s | 17.79 s |

Positive control on that review: `starfighter.kenforma`, 4 hull × wing clashes, same outcome hash, 1.29 s → 0.47 s (7.9) and 1.20 s → 0.42 s (8.0.1). Peak memory 227–252 MB either way. `test_assembly_clash.py`, `test_clash_subprocess.py`, and `test_micro_turbojet_interference.py` with `-n 2` on 7.9: 145 passed, 4 skipped on base and on the prototype.

### 1. Single extrema `Perform`

`_boundary_extrema` today constructs `BRepExtrema_DistShapeShape(a, b)` and then calls `Perform()`. The shape constructor already computes (`IsDone` is True before `Perform()` on 7.9.0). Phase 2 does **not** keep that constructor result: `SetMultiThread(True)` after the computing constructor does nothing. The single `Perform` is the empty constructor, then `SetMultiThread`, then `LoadS1`/`LoadS2`, then one `Perform()`. The same double-work shape T7 removed from `_fuse` / `_cut`, but here it is T8-owned. `_boundary_depth_mm` (`clash.py:1548–1549`) has the same constructor-plus-`Perform()` double compute on the thin-probe depth gate and gets the same removal; it is result-identical, so it rides along. OCC: constructor time equals `Perform` time; constructor-only and constructor-plus-`Perform` matched on the six contact cases and on the turbojet. Contact pairs keep the same `Value` and solutions.

### 2. Extrema multithreading, in-process only, no reorder

Phase 2 does not reorder extrema solutions. `SetMultiThread(True)` is enabled only in-process (a keyword from `find_clashes`; `clash_placed_solids` defaults it off, so the worker stays single-threaded). `_thin_overlap` still builds `_contact_face_pairs` from those solutions in OCC index order (`clash.py:1277`) and truncates at `_PROBE_POINTS` (12) and `_MAX_BOX_PAIRS` (32); `_crossing_candidates` (`clash.py:1128`) keeps that order within each rank (`candidates.sort` keys on rank only, and the sort is stable). A test asserts that the multithreaded solution sequence (`NbSolution`, and per index the support types, support shapes and points) equals the single-threaded one on the existing thin-crossing cases and the turbojet fixture, on OCC 7.9.0 and 8.0.1. If it ever differs, multithreading stays off.

Pool workers (`default_pool_size` = `min(4, cpu_count - 2)`) stay single-threaded because `clash_placed_solids` defaults the keyword off. The in-process `assembly.clashes()` path is the one that may enable it.

A multithreaded extrema inside a future `occ_section` is fine by OCC's T7 probe: pythonocc holds the GIL across the call and the OSD threads do not touch Python.

### 3. Cheaper-first order, same points, box filter

Keep the same sample set (grid, vertices, centroids). Three order/filter changes, all result-identical because `AND` commutes and a point strictly inside both solids lies inside both boxes:

- Skip points outside the overlap AABB.
- Classify a vertex of A against B first (it sits on A's boundary, so the A test almost never answers IN).
- Classify grid points against the solid with fewer faces first.

OCC: `_coarse_overlap` 15.7 s → 7.6–7.8 s on that box. The original spec's vertex-clip row saved only 0.4 s because it filtered vertices and did not reorder.

When phase 2 clips vertices, it also fixes `_volume_overlap`'s docstring (`clash.py:1027`). Today's text says the vertices "catch a corner buried in the other solid". Because `and` short-circuits, a solid's own vertex is ON itself and never counts.

### Result-neutral options that may ride along

- Reuse one `BRepClass3d_SolidClassifier` per solid for the query (original spec: 37.752 → 37.063 s).
- Drop a solid's own vertices from the IN test against itself.

These do not change `_GRID` and do not return before the grid.

### Not allowed without a new proof

- Fewer or moved grid points, or `_GRID` other than 5.
- An early return before the grid.
- Changing `_PROBE_POINTS` or `_MAX_BOX_PAIRS`.
- A new "tighter bound" in front of extrema, unless it is a proven lower bound on the true distance and returns clear only when that bound is > `_DEGENERATE_MM` and every shell is OUT (the `_proven_clear` contract). No such extra bound is named. Face-box and shared-axis already are `_proven_clear`. OBB (`Bnd_OBB`) is not worth it on this tree. `BRepExtrema_ShapeProximity` is mesh-based and only a conservative prefilter; it is not used.

Kernel's grid counterexample: a 1 mm slab fully inside a block (100 mm³ shared) with a connector that stretches the slab's AABB to 11 mm. `_GRID=5` is a CLASH in all four modes (pre-check on/off × thin on/off). `_GRID=3` is a CLASH with `thin=True` but **clear with `thin=False`**. That is why "fewer samples" is not a plan.

Pairwise `Common`, a global `BOPAlgo_Builder` general fuse, or a mesh clash would all change the classifier (strictly-inside sampling, 1e-4 mm band, 1e-7 classifier tolerance). They cost more than the exact path here. Out of scope.

## What is left after ~18 s

OCC's remaining cost after the three techniques, **estimate from that review, unverified here**: `_coarse_overlap` ~7.7 s, `_thin_overlap` ~5.7 s, `_placed_solid` ~2.0–2.3 s. Most of `_placed_solid` on a T1-count tree is T7 step 2, not T8.

This fold does not name a result-neutral cut that takes that remainder to ≤ 10 s. A later fold has to bring a prototype number on the same tree, or Lead re-scopes the row.

## Boolean double build (T7 owns the fix)

`FeatureEvaluator._fuse` and `_cut` on `52521a08` called the two-argument constructor and then `Build()`. The constructor has already run the boolean. `Build()` ran it again. T7 step 1 (#2645) dropped that second call. This unit does not edit those functions. `_common` has the same shape and was not called on this assembly.

`KenformaRunner.run` does not evaluate solids. A direct timing of every `BRepAlgoAPI_Fuse` / `Cut` / `Common` during that call recorded 0 constructions. The booleans are inside the cold `Assembly.clashes` evaluate (`_placed_solid`).

Same cProfile as the 37.752 s clash wall (74 Fuse, 74 Cut, 148 `MakeShape.Build` calls, 0 Common):

| Execution | Exclusive seconds |
|---|---:|
| Fuse constructor (first build) | 1.025 |
| Cut constructor (first build) | 0.962 |
| `Build()` (second build, 148 calls) | 1.987 |
| Both executions | 3.974 |
| Half that a single build keeps | 1.987 |

A later `time.perf_counter` wrap of the same constructors, without editing `_fuse` or `_cut`, confirmed the split on a 35.945 s clash wall: Fuse constructor 0.987 s and `Build()` 0.989 s, Cut constructor 0.933 s and `Build()` 0.932 s (second build 1.921 s). Interactive wall on that run was 6.675 s with 0 boolean calls. The published pair below uses the original 7.013 s / 37.752 s capture so the subtraction matches one profile.

| | Interactive `KenformaRunner.run` | Cold `Assembly.clashes` |
|---|---:|---:|
| Measured, double build still present | 7.013 s | 37.752 s |
| Fuse + Cut, both executions | 0 s | 3.974 s |
| Second `Build()` only | 0 s | 1.987 s |
| With that second build removed (T7, not T8) | 7.013 s | 35.765 s |

T8 does not subtract 1.987 s again. Interactive open does not move when the second `Build()` goes away. OCC's review: adding T7's single Build alone gave 4.46 → 2.28 s on `_placed_solid` on 7.9 (−2.18 s; spec −1.987 s), identical outcomes.

## What already ships

- Kernel query: `Assembly.clashes` → `find_clashes` → `clash_placed_solids` (`kenforma/assembly/__init__.py`, `kenforma/assembly/clash.py`). Contact band `1e-4` mm. Pre-check can be forced off with `KENFORMA_CLASH_PRECHECK=0`.
- Chrome: `kenforma/ui/interference.py` `report_clashes` calls `clashes(thin=False)` so a viewport load skips the face-crossing probe. The dock does not run that synchronous call on the open path.
- Open path: `MainWindow._run_now` → `_run`. The assembly loads with `clash_report=None`, then `_schedule_interference` starts the pool (`kenforma/ui/mainwindow.py`). Today's panel still says “verifying” and `N of M pairs` (`kenforma/ui/interference_panel.py`). Phase 2 replaces those literals; see [Panel sentences](#panel-sentences).
- Pool: `kenforma/ui/interference_check.py` and `kenforma/tools/clash_subprocess.py`. Workers are spawn processes. `default_pool_size` is `min(4, cpu_count - 2)` (2 on the original 4-vCPU machine). Cancel drops the queue and kills a busy worker. Per-pair timeout `PAIR_TIMEOUT_S = 60`.
- #2561 (`cursor/async-interference-check-d3e1`, `d0dd0f5b`) is the older open-before-check branch. Main already has that shape. The branch does not merge cleanly, so it is not the base for phase 2.

Unchanged warnings and errors: `_note_truncation('box walk', …)` / `'crossings'` / `'contact faces'` (`clash thin %s truncated: kept %d of %d`), and `NoBoundaryDistance` (`BRepExtrema produced no boundary distance`).

Determinism: `find_clashes` walks `i < j` and sorts by `(a, b)`. The pool report sorts its hits (`interference_check.py`). Result order stays deterministic under any parallel pair execution as long as those sorts stay.

## Panel sentences

Replace `VERIFYING_TITLE` and `VERIFYING_CAPTION` in `kenforma/ui/interference.py`. Use one ellipsis character (`…`, U+2026), not three dots. Drop the words "verifying" and "partial".

| State | Method | Header | Caption |
|---|---|---|---|
| Started, no count yet | `show_verifying` | `Interference` | `Checking interference…` |
| Count moving, no hits | `show_pair_progress` | `Interference` | `Checking interference… 40 of 435 pairs` |
| Hits so far | `show_partial` | `Interference  ·  2 pairs so far` | `Checking interference… 40 of 435 pairs` |
| Finished | `load_report` | unchanged | unchanged |

Singular form of the hits header: `Interference  ·  1 pair so far`.

`mark_stale` today decides whether to append `  ·  stale` by looking for the substring `'verifying'` in the header. After that word is gone, switch it to the `_checking` flag (read the flag before clearing it):

- An edit **during** a check: header `Interference  ·  stale`, caption `STALE_CAPTION` (`stale`).
- An edit **after** a finished check: today's behaviour (`Interference  ·  1 pair  ·  stale` on a one-hit report, caption `stale`).

`tests/test_ui_interference_panel.py` pins the old literals at the verifying, partial, and pair-progress tests: `Interference  ·  verifying`, `verifying`, `Interference  ·  1 pair  ·  partial`, `Interference  ·  2 pairs  ·  partial`, `Interference  ·  verifying  ·  40 of 190 pairs` (l.144, 151, 152, 174). Replace them with the table, and add the singular `Interference  ·  1 pair so far`. When `show_partial` is called with `total` unknown, today's caption is `VERIFYING_CAPTION` (`verifying`); after the literal swap that caption is the started-state `Checking interference…` until a count exists.

If the dock is hidden, the user still gets no progress during the check. Fine for T8. Mirroring the caption into the status bar while the dock is hidden is UI backlog.

## Fixture

`micro_turbojet.kenforma` is not on main. #2548 is still an open draft. The original profile used a local merge (`ec639904`) of `52521a08` + `d64f4b77`. Kernel checked the 22 example files blob-for-blob against `d64f4b77`; this fold checked the same 22 blobs on #2548 head `9cf82e75` and they still match.

Phase 2 gets the fixture one of two ways, in this order:

1. After #2548 merges the 22 files into `examples/`.
2. Until then, a stand-in checked in under `tests/` (not a new example-registry row), copied from those blobs.

Pin: commit `d64f4b775e95c9427c4e3dc9d6d4f1d5e5608b53`. Seventeen of the 22 blobs still match #2548 head `9cf82e75`. #3026 rewrote the assembly header and the four blade-row files (lofted airfoils); those five hashes below are the new pins.

- `micro_turbojet.kenforma` `484f1ad0cc9c7281d7bdda12a1e0f11cb568b70b`
- `micro_turbojet_bearing.kenforma` `4000e830ac7f9563fb13918253405891ee98f629`
- `micro_turbojet_casing.kenforma` `cd026b04ae9a15833a6598971a4d2d20bffa321b`
- `micro_turbojet_combustor_head.kenforma` `0d1f281640f08e8635af33062015f4e5c3cda955`
- `micro_turbojet_compressor.kenforma` `22c0ce04649243704798b343b165ef7e61457edb`
- `micro_turbojet_diffuser.kenforma` `839c75e139cea8de5649dcce5f477336d2d6380b`
- `micro_turbojet_exhaust.kenforma` `6f765d411da5fc1d339a13230ace9f862c5edf24`
- `micro_turbojet_fuel_manifold.kenforma` `1e28f70d1cdbd03779144f8797e642095fa4f490`
- `micro_turbojet_housing_rear.kenforma` `724aa7720a2aa6e24723af60d580fc719d2fbf53`
- `micro_turbojet_intake.kenforma` `90d947f1ff15236546e73f97646e1325887f5d7d`
- `micro_turbojet_liner_inner.kenforma` `6646c40aad8ce3a8ddf57c869a045dcb0f78735c`
- `micro_turbojet_liner_outer.kenforma` `b17220ce1089df25d806458445020176579b95ac`
- `micro_turbojet_ngv.kenforma` `ca4a51145cb25da91f927126934158a6b7dce427`
- `micro_turbojet_nut.kenforma` `af7e95dde64fb393470df52189981c867a33a62a`
- `micro_turbojet_nut_hot.kenforma` `dd52f2d2ec1e2db6e7997927b8586a5d08c1aeb0`
- `micro_turbojet_screw.kenforma` `4c988979a010513d91d819ec478cfebac207b141`
- `micro_turbojet_shaft.kenforma` `4c110a3b40605ae686d6f26f3ded707cdcf830fe`
- `micro_turbojet_sleeve_aft.kenforma` `76b1f16e3e49923c66c2cd2110a00a9378f9e9fc`
- `micro_turbojet_sleeve_front.kenforma` `45cfdfac7452d4705e85360c8d9f1766a5bc5ef3`
- `micro_turbojet_tunnel.kenforma` `69e3b4132ab7f8bf95513cccb362b10d5e292eab`
- `micro_turbojet_turbine.kenforma` `8392b1d91703b5fcade93d14b4131b2b272dc4b4`
- `micro_turbojet_vaporiser.kenforma` `971c40b6f246717e6c1dfa7828a5615ee1bf7e78`

Until that copy or merge exists, `test_micro_turbojet_is_pinned_when_the_example_is_present` keeps skipping, and there is no absolute-seconds job to fail.

## Identity

The turbojet golden set is the empty set. `tests/clash_pins.py` gains that pin beside `STARFIGHTER_CLASHES`. The empty set cannot catch a false negative, so:

- `STARFIGHTER_CLASHES` (the four hull × wing-root pairs) stays in the head gate.
- Add at least one **positive** interference fixture on the turbojet path, for example a vaporiser translated so it crosses the manifold.
- Add a thin-sliver case: the 0.2 mm oblique plate (`test_an_oblique_plate_the_grid_misses_clashes`; a clash in both `thin` modes, and the old `thin=False` no-hit was a false negative, Kernel 5883999060) and the 9e-5 mm planar overlap (`test_the_planar_overlap_floor_inside_the_contact_band`; a clash with `thin=True` only).
- Run `find_clashes` with the pre-check on, with the pre-check off, and with `KENFORMA_CLASH_PRECHECK=0`, on base and on head, for both `thin=True` and `thin=False`. `report_clashes` is the viewport path (`thin=False`).
- Compare the **full pair-outcome sequence**, not only the hit list. Phase 2 adds a record-only outcome hook in `clash_placed_solids` (one label per return: aabb / proven / gap / shell / contact / clash). The base sequence is produced by the item-2 switch in the same run, or captured once on a named main sha and committed to `tests/clash_pins.py` as the list plus its sha256. Head must match for the turbojet fixture, the positive vaporiser × manifold fixture and the thin-sliver case, in both `thin` modes and both pre-check modes. OCC hashed that sequence (`45ce01e602` on the empty turbojet).
- "Touching stays non-clash" is its own assertion: the 29 contact-clear pairs and the flush mates.
- Tolerance: `distance_si` equal exactly (hits are 0.0) and the pair set equal exactly. `Clash` carries no volume.
- The #2548 `VOLUME_TOL_MM3 = 1e-3` oracle (`tests/test_micro_turbojet_interference.py`, four exempt coincident slivers under `0.02` mm³) stays a separate test at those thresholds.

Every existing clash unit case must pass unchanged, including `TestThinCrossings`, `TestPrecheckAgreesWithTheDistanceQuery`, `TestShellContainment`, flush and equal-radius contact, and the planar depth boundaries at 1e-5, 4e-5/5e-5, 9e-5 and 1e-3 mm (`test_the_planar_overlap_floor_inside_the_contact_band` pins 1e-5, 4e-5, 9e-5; 5e-5 is the traced floor and is not a pin).

Near-miss pins for any bound that claims clearance: gaps of 2e-4, 1e-4, 5e-5, and 0 mm on non-axis-aligned geometry (Kernel's rotated diamond-edge probe: AABBs overlap, `_proven_clear` was False, extrema returned exactly the gap). Main's pruning must not drop a true clash.

Every other example assembly that `tests/test_clash_subprocess.py` already compares to `find_clashes` keeps a pair pin captured on base and asserted on head (same names, `distance_si` equal). The fifteen `rotor_shaft` hits named in `tests/test_assembly_clash.py` stay absent; they were centroid artefacts at gaps 0.2–30.5 mm.

T8 must not change the known `thin=False` misses that `thin=True` already catches (Kernel: a box corner buried 0.05 mm and 0.5 mm in a rotated block, and a pin r5.05 in a bore r5.00). Those are a Planner follow-up, not a T8 result change. Update 2026-11-29: #4556 (edge and face samples) reports all three with the probe off; eccentric pressed pins (`dx-0.05`, `tube_in_tube_pressed_ecc`) still miss at `thin=False`.

Pair pins that walk patterned turbojet parts are captured after T7 step 2, or re-verified then.

## Implementation plan

Phase 2 starts only after Planner’s GO with Kernel and OCC approval.

| File | Seat | Test |
|---|---|---|
| `kenforma/assembly/clash.py` | Kernel, OCC approval | Golden pins; record-only pair-outcome hook; MT-equals-ST extrema sequence; test-only base switch; `tests/test_assembly_clash.py` |
| `kenforma/ui/interference.py` | UI (declared hunk) | `VERIFYING_TITLE` / `VERIFYING_CAPTION` literals |
| `kenforma/ui/interference_panel.py` | UI (declared hunk) | `tests/test_ui_interference_panel.py` |
| `tests/clash_pins.py` | Kernel | Turbojet empty set beside `STARFIGHTER_CLASHES`; optional committed base outcome list plus sha256 |
| `tests/test_assembly_clash.py` | Kernel | Pre-check on/off/`KENFORMA_CLASH_PRECHECK=0`; `thin` on and off; positive vaporiser × manifold; 0.2 mm oblique plate and 9e-5 mm planar overlap |
| `tests/test_ui_interference_panel.py` | UI | Header/caption table, singular, `mark_stale` during and after a check |
| a turbojet copy and timing helper under `tests/` | Kernel | Phase-2 ratio; T1 stand-in after T7 step 2 |

Dependencies: phase 2 targets `main` (already includes T7 step 1). #2561 does not have to land first. If that rebase lands before phase 2, phase 2 rebases onto it so the panel hunk is written once. T7 step 2 lands on its own branch. This unit does not edit `_fuse` or `_cut`.

No new command, palette row, toolbar entry, `TARGETED_SUBSET` row, schema version, or example registry. Shared registry touched: none. Phase 2 changes no geometry hash, face name, `brep_reuse_key`, `part_geometry_hash`, or `GEOMETRY_HASH_VERSION`.

Viewport: this unit does not add a feature type. Clash marks stay the marks the panel already paints. No GPU follow-up.

## Not this unit

- `kenforma/export/step.py` `_fuse`, `_cut`, `_common` — T7.
- T7 step 2 multi-tool fuse — #2656.
- T1 lofted blade counts — #2641 / the T1 build.
- T3 spline exporter — #2757. No shared files.
- Status-bar progress while the Interference dock is hidden — UI backlog.
- Changing the known `thin=False` misses — done in #4556 (2026-11-29), except the eccentric pressed pins.
- A feature-hash clash cache keyed by `brep_reuse_key` / `part_geometry_hash`.
- Sending AABB gaps inside the 1e-4 mm band to the exact path.
