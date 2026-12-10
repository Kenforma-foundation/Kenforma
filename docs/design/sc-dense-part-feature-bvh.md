# Dense single-part feature BVH for picking (phase-1 spec, #2767)

Matrix row: **Dense single-part (#features)**
([`docs/competitive-feature-matrix.md`](../competitive-feature-matrix.md) §6).
Seat: GPU (+Kernel). Branch: `cursor/sc-dense-part-feature-bvh`.
Original spec base: `main` `012ff5cb`. Fold r1 merged `origin/main`
through `7017f487`. This note is the phase-1 spec. It is not the
implementation. Kernel citations below were re-checked after that
merge; the cited line numbers hold. `gh api` on issues #2767 / #2765 /
#2766 / #2624 returned **403** — row text is taken from the matrix,
[`ROADMAP.md`](../../ROADMAP.md), and [`docs/backlog.md`](../backlog.md)
rank 23. Those issue bodies are **unverified**.

Fold r1 (Kernel [5862998592](https://github.com/Kenforma-foundation/kenforma/pull/2774#issuecomment-5862998592),
GPU [5862901601](https://github.com/Kenforma-foundation/kenforma/pull/2774#issuecomment-5862901601)
carry-ins) is spec text only. No product code and no tests are written
in this fold. Named tests and their assertions live in the test plan
below.

## Overlap (does not already cover this)

| Item | Matrix row | What it is | Why not this |
|---|---|---|---|
| #2624 U8 | Pick-buffer visible-only selection; Occlusion-aware picks | Hidden vs front face in the **pick buffer** / box. Open PR on `cursor/sc-u8-visible-picking`. Spec lives on that branch as `docs/sc-u8-visible-picking.md` (**not on this main**). | Visibility of an already-identified id. No in-solid tree. |
| #2765 | Hybrid BVH / CAD instancing | Assembly **TLAS / BLAS**, reuse/refit/rebuild. [`docs/performance-hybrid-bvh-instancing-2026-09-13.md`](../performance-hybrid-bvh-instancing-2026-09-13.md). `cursor/sc-hybrid-bvh-instancing` is **not on origin** (fetch 2026-09-28). | N instances, not features inside one solid. DualBrep stays parked. |
| #2766 | Pick performance at scale | Large-**assembly** pick / 1M pads. No branch found on origin. | Instance count, not feature count. This unit starts after the instance is known. |
| #2773 | Hybrid BVH compile | `compile_assembly` / instance boxes. | #2774 owns the only per-part feature tree. #2773 must not build its own sub-part boxes. No `BVHBuilder` output change and no `compile_assembly` change here. |
| #503 / #579 | same cell, compile/paint | `dense_plate` compile **0.453 ms** / SDF **9,157**. [`docs/gpu-dense-paint-measure.md`](../gpu-dense-paint-measure.md). | No pick identity. Laptop paint held. |

`kenforma/bvh.py:16` — "Single parts skip the BVH entirely".
`BVHBuilder.build` (`:1411`) takes `(part_index, AABB)` **instance** pairs.
`GlslSdfCompiler.compile` (`compiler.py:2370`) walks features and emits a
**flat** `sdf_scene` (`:3283`). `compile_assembly` builds a TLAS only when
`n_inst > BVH_THRESHOLD` (`:805`, `:4069`). `FaceResolver.resolve`
(`face_pick.py:549`) scores **every** placeable ACTIVE face. That is this
gap: one solid, many features.

## Fences (#1877 and Lead)

Do **not** touch or reuse `kenforma/gpu/dense_castle_dice.py`, the
dense-castle benchmark suite, `docs/gpu-dense-castle-*`, or
`examples/castle_dice_tower*`. #1877 is hands-off. Do not remeasure the
1M record (**64.242 ms / 15.6 fps**, card #684). DualBrep and CADFS stay
parked. Any paint or fps proof stays laptop-held and is **not claimed**
here.

**Ownership (stays).** #2774 owns the only per-part feature tree. It
does not change `BVHBuilder` output or `compile_assembly` (#2773). It
does not change the instance pick query (#2766). `bvh.py` is reuse-only.
#2766 owns instance-level pick latency and correctness; this unit starts
after the instance is known. Do not invent a lone-part pick pass — that
is U8 / #2766.

## Model

`examples/` has no `rocket_manifold.kenforma` (**unverified / missing**).
`examples/sae_manifold.kenforma` is a three-port block, not that bar.
Phase-2 uses a **new** in-process synthetic, ≥130 features / 65 leaves,
owned by this unit — not castle, not `--suite dense-paint`.

`tests/dense_part_pick_fixture.py` — `make_dense_pick_part(n_holes=64)`:
one plate sketch+extrude, then 64 sketch+`cut_extrude` pairs (**130**
features, same count as `dense_fixture_feature_count` in
`scripts/run_render_benchmark.py:31263`; **65** non-sketch leaves). Each
hole is its own pair so the tree grows. A linear pattern of one hole is
not this bar. Name `dense_pick_plate` so it cannot be confused with
`dense_plate`. There is no `hole` kind: `Part.hole` registers
`cut_extrude` with `method='hole'` (`part/__init__.py:258`).

## Current pick path (main `012ff5cb`; line numbers hold on `7017f487`)

1. Click → `KenformaGLViewport.emit_face_pick` (`viewport.py:2952`) →
   `pick_edge_at` (`:2918`) → `pick_face_at` (`:2821`).
2. `_read_pick_pixel` (`:2667`) returns `None` when
   `_assembly_instances` is empty (`:2684`). `load_part` (`:704`)
   **clears** that list (`:715`). `pick_at` (`:2576`) then returns **-1**
   in "single-part / no-geometry mode" (`:2591`). A lone `load_part`
   file never reaches `FaceResolver`. A 1-instance assembly is the GL
   hit path; `FaceResolver` is the identity path after a hit.
3. `pick_face_at` reconstructs the world point from packed depth
   (`face_pick.py:267`, `DEFAULT_TOLERANCE_M` `:223` = 0.1 mm), then
   `FaceResolver.resolve` (`:549`) linear-scans `_faces`.
4. `pick_edge_at` reuses that local point and `EdgeResolver.resolve`
   (`edge_pick.py:167`), already restricted to the named face.
5. `_face_resolver` (`viewport.py:2788`) caches by `id(part)` (`:2800`).
   `Part.rollback_to` (`part/__init__.py:2590`) mutates that object and
   calls `_rebuild_face_registry` (`:1271`). The cache key does not
   include `geometry_hash` (`:744`) or `rollback_index` (`:2744`).
   `undo` / `redo` install a restored registry via
   `_install_restored_state` (`:1846`) and do **not** call
   `_rebuild_face_registry`, so an event-hook list goes stale on
   Ctrl+Z.

`step_tessellate` (`kenforma/geometry/step_tessellate.py:1`) is
**import-only** view mesh. Native picking does not read it.

## Data structure

**Leaves are features.** The leaf set is every non-sketch node in
`publishing_feature_nodes(part)` (`part/active.py:480`; the same set
propagation already uses at `geometry/_propagation.py:278`). That walk
has the same suppression and skip rules as `active_feature_nodes`
(`:489`) and **ignores the rollback bar**, matching `named_faces`
(`part/__init__.py:1365`) and the linear `FaceResolver`
(`face_pick.py:532`). See
`test_the_rollback_bar_is_not_suppression_and_leaves_faces_alone`
(`tests/test_geometry_datum.py:516`). Sketches and datums are not
leaves. There is no `hole` kind. `part_idx` on `BVHNode` (`bvh.py:104`)
is the index into that leaf table, not an assembly slot.

**Lead 2 ruling 2026-09-27.** Past-bar faces are **not** dropped from
picking in phase 2. BVH == linear via `publishing_feature_nodes`. A
drop would be a separate behaviour change to the linear path. Kernel
will not change the bar semantics of `named_faces` or the registry in
phase 2.

Each leaf stores: feature name, kind, AABB in **local metres** when the
trusted-box rule applies, and the ACTIVE placeable face identifiers
that belong to that occurrence. Edges stay on `NamedFace.edges`; after
the face is named, `EdgeResolver` does not walk the whole solid.

### Face membership (B2)

Membership is `identifiers_for_stem(ids, face_stem(node))`
(`part/feature_names.py:327`, `:264`), keyed on the identifier.

- Not a split on the first `.` (that misplaces `occ_N`, e.g.
  `Rib.occ_2.top`).
- Not `created_by` (that puts pattern / mirror copies such as
  `Pat.instance_1.Boss.top` and `Mir.Boss.top` in the seed's box).
- Rounding and chamfer faces sit in their owner's leaf (`Base` for
  `Base.top.side_0.chamfer`), which is safe because a round or chamfer
  stays inside that box.
- The reported feature is this occurrence stem, not `created_by`.

Any placeable face no leaf claims goes to the always-scored bucket.
That is what guarantees BVH == linear.

### Trusted-box rule (B1)

`feature_bbox_si` (`part/__init__.py:912`) is approximate — "good
enough for camera framing; not collision detection" (`bbox_si`
docstring `:890`–`:893`). The `else` branch (`:1179`–`:1183`) returns
`None` for `pattern_*`, `mirror`, `fillet`, `chamfer`, booleans,
`shell`, `draft`, and every other kind that is not `extrude` /
`cut_extrude` / `sweep` / `revolve` / `loft` / `import_step`. Where a
box is returned it can be too tight:

- A drafted extrude (20°, 10 mm) overhangs 3.64 mm per side; the box
  is the bare profile.
- A semicircle arc profile gives 0 y-extent because
  `_profile_xy_extents` (`:990`) reads only polylines and circles.
- `cut_extrude(up_to='next')` has `depth_si=None`, so the box has
  zero thickness.

**TRUSTED-BOX RULE.** A leaf gets its tree box only for
`extrude` / `cut_extrude` with `up_to is None`, `depth_si is not
None`, no `draft_si`, `thin` false, and a profile of only polylines
and circles. (`extrude()` accepts `depth_1`/`depth_2` but stores
neither in `params`, `:2975-2991`; `depth_si=None` gives a
zero-thickness box, the same failure as `up_to`.) Every other
leaf, and any leaf where `feature_bbox_si` returns `None`, goes to the
always-scored bucket.

`feature_bbox_si` stays **read-only**. There is no `feature_bbox_si` or
`build_order` semantic change (`build_order.py` ~`:180` shares
`feature_bbox_si(..., include_subtractive=True)`). No
`EXAMPLE_HASHES`, `GEOMETRY_HASH_VERSION`, or naming change.

### Always-scored bucket

**Lead 2 ruling 2026-09-27.** The fallback is the always-scored
bucket, not a padded part box. GPU's "boxless leaf kinds fall back to
the part box" is replaced by this bucket.

A bucket leaf is scored on every query and is never pruned. Do **not**
fall back to a padded `bbox_si`: it skips the same kinds and treats
patterns as no-ops (`:888`).

### Boxes, pad, clamp, OCC, compiler cross-check

| Source | When | API |
|---|---|---|
| Feature tree | Trusted leaves only (CI) | `Part.feature_bbox_si(f, include_subtractive=True)` (`:912`). Same walk `bbox_si` (`:872`) and `build_order.py:180` already use. Read-only. |
| Always-scored bucket | Untrusted leaf, or `feature_bbox_si` is `None`, or unclaimed placeable face | No box. Scored on every query. Never pruned. |
| OCC `Bnd_Box` | OCC tier | Union `shape_bbox_si` (`geometry/step_import.py:3184`) over `NamedFace.occ_faces()` (`geometry/face.py:505`). May give a bucket leaf a real box, but only when every claimed face has non-empty `occ_faces()`; that box is padded the same way (`DEFAULT_TOLERANCE_M`), otherwise the leaf stays in the bucket. For trusted leaves, intersect with the tree box, then pad by `DEFAULT_TOLERANCE_M` (`face_pick.py:223`). |
| Compiler sketch box | Test hook only, not product behaviour | The product build does not run this cross-check. `apply_compiler_disagreement` in `kenforma/gpu/feature_bvh.py` stays as a documented test hook: given extents from `compile()` (`compiler.py:2439`) that disagree on an untrusted kind, it moves the leaf to the bucket and **never refuses the pick**. |
| Tessellation | Not used | `BRepMesh` / `step_tessellate` stay import overlay. |

Pad each **trusted** box with `AABB.padded` (`bvh.py:90`, 5e-3 m) plus
`DEFAULT_TOLERANCE_M`. Build with `BVHBuilder.build` (`:1411`). Do not
add a second SAH. Do not change `BVHBuilder` output. Do not change
`BVH_THRESHOLD` (`compiler.py:805`).

**Clamp.** Intersect a leaf box with the union of the trusted leaf
boxes over the same leaf set (`feature_bbox_si(f,
include_subtractive=False)` over the non-sketch
`publishing_feature_nodes`), **only** when every body-contributing
leaf is trusted. Never clamp to `Part.bbox_si`: it walks
`self.active_features` (`:899`) and honours the rollback bar, while
the leaf set ignores the bar, so after `rollback_to` a `bbox_si` clamp
prunes faces that `named_faces` and the linear resolver still return
(Kernel 5863078626 D1: plate plus boss, `rollback_to('Plate')`,
`bbox_si` shrinks to z 0-8 mm while the linear resolver returns
`Boss.top` at z = 20 mm). A drafted, arc, or patterned body can extend
past any box sum, so a blanket clamp is not conservative.

Threshold: `FEATURE_BVH_MIN_LEAVES = 65`. The threshold compares the
**leaf** count (non-sketch nodes in `publishing_feature_nodes`), not
`len(part.features)`. The fixture `make_dense_pick_part(64)` has 130
features and 65 leaves, so the fixture and the constant agree. Below
65 leaves, keep the linear `FaceResolver`. Phase-2 tests both sides
of the gate.

There is **no SDF sibling** and no `compiler.py` emit in this unit. A
part's field is CSG; cuts subtract. A feature-BVH `sdf_scene` built as
a min over leaves is not equivalent to the linear emit. That would
collide with #2773 and the #2654 compile paths. This row is about
picking.

### Query

Point in local metres (the reconstructed hit). Walk like
`instance_id` (`bvh.py:1358`): prune a **trusted** leaf when
`bbox.distance_squared_to(p) > tol²`; never substitute a box distance
for a leaf (identity, not a sphere-trace). Always score every bucket
leaf. Score `_distance_to_face` (`face_pick.py:446`) on faces of
collected trusted leaves **plus** the bucket. Same nearest / 0.1 mm /
ambiguous refusal as today (`:578`). Reason classes: `ambiguous`,
`tolerance`, `no placeable`, and the linear path's
`'no named face could be placed'` (`face_pick.py:569`). A miss stays
a miss.

**Exact vs current.** Identity is for points **on the solid** (the
product hit). `expected_attrs` is an unbounded plane or cylinder
(`face_pick.py:451`); a ghost point on that infinite surface can match
today and miss a tight box. Phase-2 does not change those ghost answers
on the linear path. The BVH path is allowed to refuse them. The identity
test does not use them.

### Invalidation (B4)

`geometry_hash` is a property recomputed on every read (1.08 ms on the
fixture vs 0.33 ms for one linear resolve). **Never read it per pick.**

The per-query check is a cheap token: a new public read-only
`Part.face_registry_token` (a counter bumped in `_rebuild_face_registry`
at the `self._face_registry = propagate_all(self)` assignment `:1291`
**and** in `_install_restored_state` `:1846`). `:1291` is reached from
`_register_feature` `:1268`, `suppress` / `unsuppress` / named
(`:2525`/`:2544`/`:2566`), `rollback_to` `:2627`, `clear_rollback`
`:2678`, `_hole.py` and `_flange.py`; `:1846` from undo `:1925`, redo
`:1949`, `_restore_state` `:1863` and the `undo_group` abort `:2200`.
So the two bumps cover suppress, rollback, undo, redo and the
`undo_group` abort, and phase 2 adds no further bump sites. Add it to
the Kernel phase-2 table.

Compute the full key only when the token moves. The full key is
`(geometry_hash, rollback_index, tuple of (name, suppressed) for
part.features)`. Use `part.features` (`:862`), not `_features`.
`geometry_hash` already covers `suppressed` (FeatureNode note `:268`)
and a parameter edit (changing one hole's diameter with no rollback).
The `(name, suppressed)` tuple is optional belt-and-braces.

Viewport cache: replace the `id(part)`-only cache
(`viewport.py:2800`) with `(id(part), key)` and **evict stale**
resolver entries so the dict does not grow without bound. Drop the
tree and the viewport resolver cache when the token moves — including
`rollback_to`, `clear_rollback`, `suppress` / `unsuppress`,
`_rebuild_face_registry`, `undo` / `redo`, a parameter edit, and
`load_part` / `load_assembly`.

## Pick-identity test

On `make_dense_pick_part(64)`:

1. Count features ≥ 130. Count leaves == 65. Count placeable faces ==
   70.
2. For every placeable planar / cylindrical face, take the
   `expected_attrs` sample `test_gpu_face_pick.py` already uses
   (`TestFaceResolverOnRealParts`, `:402`). Resolve through the linear
   `FaceResolver` and through the BVH resolver. Equal identifier, or
   both `None` with the same reason class (`ambiguous` / `tolerance` /
   `no placeable` / `'no named face could be placed'`).
3. One empty-space point far from the solid: both `None`.
4. After `rollback_to('Plate')`: the key moved, the tree was rebuilt,
   BVH == linear on every sample, and `named_faces` still lists the
   hole walls (70 faces). Do **not** assert that hole faces are gone.
   Do **not** assert that a hit after rollback must not name a face
   past the bar.
5. OCC: `pick_edge_at` on a hole-wall sample names the same
   `<face>.edge_N` as linear `EdgeResolver`.

Mixed-kind part (same file as the plate identity tests): a pattern, a
mirror, a drafted extrude, an arc profile, an `up_to` cut, and a
repeated name (`occ_2`). Assert BVH == linear on every sample. The
all-holes plate uses only trusted kinds, so it cannot catch B1 / B2.

## CI metric (no fps)

In one process, same fixture, same on-solid points (one per placeable
face, ≥65). Warm both resolvers. Three alternating passes of the full
point list. **Gate: mean `_distance_to_face` calls per query, BVH
against linear, ≤ 0.25** (expected about 1 to 4 against about 70).
Identity is checked before the counter. Record the median wall-time
ratio in stderr as information only. Optional loose ≤ 0.75 time
backstop. No absolute ms. No `glFinish`, no `--suite 1m-fps`, no
`--suite dense-paint`, no invented MEASURED.

BVH **build** is recorded on the same fixture (informational). No
absolute-ms gate — cloud boxes drift. A rebuild after rollback must
build a new tree (identity test 4).

## Tests (phase-2 file names)

No tests are written in this fold. Phase-2 implements these by name
and assertion:

| File | Tier | Test name | Asserts |
|---|---|---|---|
| `tests/dense_part_pick_fixture.py` | plain | builder | `make_dense_pick_part(64)` has 130 features, 65 leaves, 70 placeable named faces. Not castle. |
| `tests/test_dense_part_feature_bvh.py` | plain | `test_threshold_compares_leaf_count` | `FEATURE_BVH_MIN_LEAVES == 65`. 64 leaves stay linear; 65 leaves (the fixture) use the tree. |
| `tests/test_dense_part_feature_bvh.py` | plain | `test_trusted_box_rule_and_bucket` | Trusted extrude / `cut_extrude` (`up_to is None`, `depth_si is not None`, no `draft_si`, `thin` false, polyline+circle profile) get a tree box. Pattern, mirror, fillet, chamfer, boolean, shell, draft, arc-profile, drafted, `up_to`, and `feature_bbox_si is None` go to the always-scored bucket. No padded `bbox_si` fallback. |
| `tests/test_dense_part_feature_bvh.py` | plain | `test_face_membership_is_identifiers_for_stem` | Membership is `identifiers_for_stem(ids, face_stem(node))`. `Pat.instance_1.Boss.top` and `Mir.Boss.top` are not in the seed's leaf. `Rib.occ_2.top` is not in `Rib`. Rounding / chamfer faces sit in the owner's leaf. Unclaimed placeable faces go to the bucket. |
| `tests/test_dense_part_feature_bvh.py` | plain | `test_identity_vs_linear_on_dense_pick_plate` | Identity tests 1–3 above. Reason classes include `'no named face could be placed'`. |
| `tests/test_dense_part_feature_bvh.py` | plain | `test_rollback_to_plate_rebuilds_and_matches_linear` | Identity test 4: after `rollback_to('Plate')`, the key moved, the tree rebuilt, BVH == linear on every sample, `named_faces` still lists all 70 faces, including the 64 `Cut_n.wall`. Plus the clamp case (Kernel 5863078626 D1): a 40×40×8 plate with a 12 mm boss extruded on top (all trusted leaves), `rollback_to('Plate')`; BVH == linear on every sample, including `Boss.top` at z = 20 mm. |
| `tests/test_dense_part_feature_bvh.py` | plain | `test_mixed_kind_part_matches_linear` | Mixed-kind part: pattern, mirror, drafted extrude, arc profile, `up_to` cut, repeated name `occ_2`. BVH == linear on every sample. |
| `tests/test_dense_part_feature_bvh.py` | plain | `test_face_registry_token_and_key` | Token bumps on `_rebuild_face_registry` and on undo / redo (`_install_restored_state`). Per-query path does not read `geometry_hash`. Full key is computed only when the token moves and uses `part.features`. A parameter edit (one hole diameter, no rollback) moves the key. |
| `tests/test_dense_part_feature_bvh.py` | plain | `test_compiler_disagreement_on_untrusted_kind_goes_to_bucket` | Cross-check disagreement on an untrusted kind moves the leaf to the bucket and does not refuse the pick. |
| `tests/test_dense_part_feature_bvh.py` | plain | `test_distance_to_face_call_ratio` | Mean `_distance_to_face` call ratio ≤ 0.25 over ≥65 on-solid points. Wall time informational only. |
| `tests/test_dense_part_feature_bvh.py` | plain / skip if no offscreen GL | `test_pick_face_at_one_instance_assembly` | End-to-end `pick_face_at` on a 1-instance assembly of `dense_pick_plate`. Resolver-level identity stays plain. No lone-part pick pass. |
| `tests/test_dense_part_feature_bvh_occ.py` | `occ` | `test_trusted_occ_box_subseteq_padded_tree_box` | For every trusted leaf, OCC box ⊆ padded tree box. Bucket leaves may receive a real OCC box from the `shape_bbox_si` union. |
| `tests/test_dense_part_feature_bvh_occ.py` | `occ` | `test_edge_identity` | Identity test 5. `BRepCheck` is not a gate. |

Must stay green, no required edits: `tests/test_gpu_face_pick.py`,
`tests/test_edge_pick.py`, `tests/test_edge_pick_occ.py`,
`tests/test_ui_picking.py`, `tests/test_picking.py`,
`tests/test_gpu_edge_pick_wiring.py`. Do not add tests under
dense-castle names.

## Phase-2 files and functions by seat

**GPU (build):**

| File | Function |
|---|---|
| `kenforma/gpu/feature_bvh.py` | **New.** `FeatureBvh`: trusted-box rule, always-scored bucket, leaf table, SAH build via reused `BVHBuilder`, query walk. Keeps the conflict surface on `face_pick.py` small against #2624 and #2766. |
| `kenforma/bvh.py` | Reuse `BVHBuilder`, `AABB`, `instance_id`. No assembly TLAS change. No `BVHBuilder` output change. No new DualBrep type. |
| `kenforma/gpu/face_pick.py` | Cull hook only: `FaceResolver` scores collected trusted leaves plus the bucket. Linear path remains the identity oracle. |
| `kenforma/gpu/edge_pick.py` | No new walk. Uses the face the BVH named. |
| `kenforma/ui/gl/viewport.py` | Rekey `_face_resolvers` / `_edge_resolvers` to `(id(part), key)`; evict stale entries. Do not invent a lone-part pick buffer (U8 / #2766). |

Do **not** edit `kenforma/ui/gl/compiler.py` in this unit. Do not
change `BVH_THRESHOLD` (`:805`). Do not emit a feature-BVH
`sdf_scene`.

**Kernel (review + small API):**

| File | Function |
|---|---|
| `kenforma/part/__init__.py` | `feature_bbox_si` — **read-only**, no semantic change. `geometry_hash`, `rollback_to`, `named_faces` — already the contract. New public read-only `Part.face_registry_token` (counter bumped at `_rebuild_face_registry` `:1291` and `_install_restored_state` `:1846`; these cover suppress, rollback, undo, redo and the `undo_group` abort, so no further bump sites). Add `face_bbox_si` only if OCC tighten has nowhere honest to live. |
| `kenforma/part/active.py` | `publishing_feature_nodes` is the leaf set (read). `active_feature_nodes` is not. |
| `kenforma/part/feature_names.py` | `face_stem`, `identifiers_for_stem` — read-only. |
| `kenforma/geometry/face.py` | `NamedFace.occ_faces` — read, do not change naming. |

**Do not edit:** `kenforma/gpu/dense_castle_dice.py`,
`kenforma/gpu/shape_match.py` (assembly fingerprints),
`kenforma/gpu/live_tlas.py`, `kenforma/gpu/orbit_select.py`,
`docs/gpu-dense-castle-*`, `examples/castle_dice_tower*`, 1M pad
modules, DualBrep / CADFS. No `EXAMPLE_HASHES` /
`GEOMETRY_HASH_VERSION` / naming change.

## What makes the matrix cell `shipped`

This spec does **not** rescore the cell. A later rescore may write
`shipped` when **all** of the following are true:

1. `feature_bvh.py` + the `FaceResolver` cull build a feature BVH at
   ≥ `FEATURE_BVH_MIN_LEAVES` (65) on `dense_pick_plate` (or a later
   rocket-manifold example if one is added — none is in this tree).
2. Pick identity (above) is green on that model, including the
   mixed-kind part.
3. The in-process `_distance_to_face` **call ratio ≤ 0.25** is green.
   Wall time is informational only. No fps.
4. The cell text still discloses: laptop dense-paint held; 64.242 ms /
   15.6 fps stands; not a rocket-engine win
   ([`ROADMAP.md`](../../ROADMAP.md) "Dense single parts"); the win
   applies to parts **inside an assembly**.
5. `FaceResolver` uses the tree on the live `pick_face_at` path.
   Proof: end-to-end `pick_face_at` on a 1-instance assembly of
   `dense_pick_plate`. No lone-part pick pass.

Former criterion 4 (feature-BVH `sdf_scene` distance matches the
linear emit) is **dropped** (GPU S2). Until 1–3 and 5 land, the cell
stays **Partial** — `dense_plate` measured (#503/#579); rocket-manifold
bar open. Phase-2 does not close U8, #2765, or #2766.

## Fold r1 (Kernel 5862998592, GPU 5862901601 carry-ins)

| ID | Source | Decision | Where |
|---|---|---|---|
| B1 | Kernel | TRUSTED-BOX RULE. Tree box only for `extrude` / `cut_extrude` with `up_to is None`, no `draft_si`, `thin` false, polyline+circle profile. Else always-scored bucket. No padded `bbox_si` fallback. OCC may box a bucket leaf; trusted leaves assert OCC ⊆ padded tree box. | Data structure; OCC test |
| B2 | Kernel | Membership = `identifiers_for_stem(ids, face_stem(node))`. Not first-`.` split, not `created_by`. Reported feature is the occurrence stem. Unclaimed placeable faces → bucket. | Face membership |
| B3 | Kernel | Leaf set = `publishing_feature_nodes` (ignores the bar). Rewrite identity test 4: key moved, tree rebuilt, BVH == linear, `named_faces` still lists all 70 faces, including the 64 `Cut_n.wall`. Drop "hole faces are gone" and "a hit after rollback must not name a face past the bar". | Leaves; identity test 4 |
| B4 | Kernel | Per-query check is `Part.face_registry_token` (bumped at `:1291` and `:1846`). Token covers undo / redo. Full key only when the token moves. Use `part.features`. Never read `geometry_hash` per pick. | Invalidation; Kernel table |
| N1 | Kernel | No `hole` kind. Leaves = every non-sketch node in `publishing_feature_nodes`. | Leaves |
| N2 | Kernel + GPU N1 | Threshold compares **leaf** count. Fixture has 65 leaves. `FEATURE_BVH_MIN_LEAVES = 65`. Test both sides. | Threshold; `test_threshold_compares_leaf_count` |
| N3 | Kernel | Compiler disagreement on an untrusted kind → bucket; never refuse the pick. | Boxes table; `test_compiler_disagreement_on_untrusted_kind_goes_to_bucket` |
| N4 | Kernel | Reason classes include `'no named face could be placed'`. | Query; identity test 2 |
| N5 | Kernel | Mixed-kind part in `tests/test_dense_part_feature_bvh.py`: pattern, mirror, drafted extrude, arc profile, `up_to` cut, `occ_2`. BVH == linear. | `test_mixed_kind_part_matches_linear` |
| N6 | Kernel | Seat table: `feature_names.py` (`face_stem`, `identifiers_for_stem`, read-only), `publishing_feature_nodes`, `face_registry_token`. `feature_bbox_si` read-only. No `feature_bbox_si` / `build_order` semantic change. No `EXAMPLE_HASHES` / `GEOMETRY_HASH_VERSION` / naming change. | Phase-2 Kernel table |
| S1 | GPU | Lone `load_part` never reaches `FaceResolver`. Shipping needs end-to-end `pick_face_at` on a 1-instance assembly plus live-path criterion 5. No lone-part pick pass (U8 / #2766). Cell text: win applies to parts inside an assembly. | Pick path; shipped 4–5; `test_pick_face_at_one_instance_assembly` |
| S2 | GPU | Drop the SDF sibling and all `compiler.py` emit. Remove former shipped criterion 4. Keep "do not change `BVH_THRESHOLD`". | Data structure; phase-2 GPU table; shipped |
| S3 | GPU | Gate is deterministic `_distance_to_face` call ratio ≤ 0.25. Wall time informational only. | CI metric |
| GPU N2 / clamp | GPU, narrowed by Kernel | Clamp leaf boxes to the union of trusted leaf boxes over the same leaf set (not `Part.bbox_si`) **only** when every body-contributing leaf is trusted. | Boxes / clamp |
| Delta D1 | Kernel 5863078626, Lead 2 ruling 2026-09-27 | Clamp target is the union of trusted leaf boxes (`feature_bbox_si(f, include_subtractive=False)` over non-sketch `publishing_feature_nodes`), never `Part.bbox_si` (honours the bar; the leaf set does not). Plate + boss `rollback_to('Plate')` case added: BVH == linear. | Boxes / clamp; identity test 4 row |
| Delta D2 | Kernel 5863078626 | "70 hole walls" becomes "all 70 faces, including the 64 `Cut_n.wall`". | Test row; B3 row |
| Delta nits | Kernel 5863078626 | Trusted rule adds `depth_si is not None`. A bucket leaf gets an OCC box only when every claimed face has non-empty `occ_faces()`, padded by `DEFAULT_TOLERANCE_M`. The token's two bump sites cover suppress, rollback, undo, redo and the `undo_group` abort. | Trusted rule; OCC row; Invalidation; Kernel table |
| GPU N3 | GPU, **replaced** | "Boxless leaf kinds fall back to the part box" is replaced by Kernel's always-scored bucket. | Always-scored bucket |
| GPU N4 | GPU | Key moves on a parameter edit. Cache is `(id(part), key)`; evict stale resolver entries. | Invalidation |
| GPU N5 | GPU | OCC tighten = intersect with the tree box, then pad by `DEFAULT_TOLERANCE_M`. Fits the trusted-box whitelist. | OCC row |
| GPU N6 | GPU | New file `kenforma/gpu/feature_bvh.py`; `face_pick.py` is the cull hook only. | Phase-2 GPU table |
| Lead 2.1 | Lead 2 ruling 2026-09-27 | Fallback is the always-scored bucket, not a padded part box. | Always-scored bucket |
| Lead 2.2 | Lead 2 ruling 2026-09-27 | Past-bar faces are **not** dropped from picking in phase 2 (BVH == linear via `publishing_feature_nodes`). A drop would be a separate behaviour change. | Leaves |

## Unverified

- Bodies of #2767 / #2765 / #2766 / #2624 (403).
- `cursor/sc-hybrid-bvh-instancing` (no remote ref).
- A rocket-manifold example (not in `examples/`).
- Laptop fps / dense-paint (held; not measured here).
- Whether a future editor wraps `load_part` as a 1-instance assembly
  so the GL pick pixel fires on a lone file. Today it does not
  (`viewport.py:715`, `:2684`). That path is U8 / #2766, not this unit.
