# Large-assembly instance pick query (phase-1 spec, #2766)

Phase-1 spec only. Fold r1 is the one and final spec revision.
No product code in this commit.

Seat: GPU (+UI). Launched-by: Planner. Branch:
`cursor/sc-instance-pick-perf-d465`. Base: `origin/main` @ `338572d0`.
Citations are `file:line` on that main.

This token still 403s `gh api` on #2766. There is no
`docs/roadmap.md`. Matching files:
[`docs/competitive-feature-matrix.md`](../competitive-feature-matrix.md),
[`ROADMAP.md`](../../ROADMAP.md),
[`docs/backlog.md`](../backlog.md). Rows used:

| Source | Row (quoted) |
|---|---|
| Matrix §6 L238 | `Pick performance at scale` — Kenforma `Partial — #589 + #630 + #644 + 1M pick/named-clip pads … fps UNCHANGED vs Lead MEASURED **64.242 ms / 15.6 fps** (card #684). No new MEASURED.` must-have. |
| Backlog L96 | `Large-assembly pick, without a new fps number` — `a large-assembly pick is faster or more correct in CI, with no new named-pad file and no new fps number. The 64.242 ms / 15.6 fps card stays until a laptop measure. Travel-mode hold.` |
| ROADMAP L135 | `usable orbit+select host path (#644)` and `Pick/orbit live AABB (#702)`. Deferred (backlog L134). |

**#2766 acceptance (N4).** GPU review (comment 5862989458) quotes the
issue body (readable to that seat; 403 was this token only): **pick
latency p50/p95 plus identity against a brute-force reference, on a
generated large assembly.** That is the acceptance this spec implements.

## Fold r1 (GPU 5862989458, UI 5333773046)

| Item | Ask | Resolution |
|---|---|---|
| GPU S1 | Counted visits alone can ship a slower pick. Gate wall time too. Flatten nodes to numpy. Walk only on the scan arm above a measured crossover. Live-cache stays. | Gate at ~100k all-live: walk p50 ≤ 0.5× scan p50 and walk p95 ≤ scan p95. Keep `Q/C ≤ 0.10` on hit rays. 4096 records only. Flatten once per node table. |
| GPU S2 | Gate the product SAH, not the cheap-grid. | Gated tree is `BVHBuilder().build(boxes)` over the grid's leaf boxes. `first_paint_grid_nodes` is informational. Build output is read, never changed. |
| GPU S3 | Oracle is brute-force scan, not live-cache. Tie is `(t, live-order rank)`. | Oracle = scan arm. Walk compares `(t, rank)` = today's `np.argmin` over live order. Tie ray whose two ids are not ascending in `live_ids`. |
| GPU N1 | Culled-subtree sentinel; skip per leaf; one culled-subtree test. | Walk respects `SUBTREE_CULLED` (`bvh.py:357`). `skipped` checked at each leaf. |
| GPU N2 | ~8 long-axis diagonals; gate `Q` on hits; record max visits. | Added. Misses are recorded, not in `Q/C`. |
| GPU N3 | Drop the two-level informational arm. | Dropped. Lead parked two-level; a failing gate is the evidence. |
| GPU N4 | Quote #2766's acceptance. | Quoted above. |
| GPU N5 | Shipped criterion 1: p50 not slower than the scan it replaces. | Added. |
| UI C1 | No `viewport.py` edit; signatures stay. | Binding. Walk lives inside `pick_instance_along_ray`. |
| UI C2 | Camera-inside boxes all hit at `t=0`; same tie rule. | Binding, reconciled with S3: `(t, live-order rank)`. Matches today (`orbit_select.py:1197`). |
| UI C3 | 28 1m-polish tests + hidden_march + gl_empty_assembly stay green. | Binding. No edits to those files; no new `1m-*` tests. |

## Fences (Lead-accepted)

This row owns **only** the instance-level pick query
(`pick_instance_along_ray` / instance picking over the **existing**
TLAS) and its CI benchmark.

| Do not | Owner |
|---|---|
| Change `BVHBuilder.build` output or `compile_assembly` | #2773 |
| Build a per-part feature tree | #2774 |
| Edit `kenforma/ui/gl/viewport.py` or the pick-buffer files | #2624 — `face_pick.py`, box-select, `shaders.py`, viewport pick buffer. UI C1. |
| Touch `kenforma/gpu/dense_castle_dice.py`, dense-castle suite, `docs/gpu-dense-castle-*`, `examples/castle_dice_tower*` | #1877 |
| 1M remeasure; fps without a measured run | Card #684 stays. Mark fps **unverified** or laptop-held |
| Two-level BVH | Lead parked. A failing 100k gate is the evidence. DualBrep parked. |

## Current algorithm (main `338572d0`)

Host instance pick is a **linear live-AABB slab**, not a TLAS walk.
UI verified it runs **only when there is no pick buffer**
(`pick_at` `:2595`, `pick_face_at` `:2838`). A GL miss decodes `-1`
(`:2597-2603`) and never calls the host path.

1. `KenformaGLViewport.pick_at` (`kenforma/ui/gl/viewport.py:2576`)
   reads the GL pick pixel. Only if `_read_pick_pixel` returns
   `None` does it call `pick_instance_host` (`:2605`).
   `pick_face_at` (`:2821`) does the same (`:2838`,
   `reason='host aabb'`).
2. `pick_instance_host` builds a camera ray and calls
   `pick_instance_along_ray` (`kenforma/gpu/orbit_select.py:1201`)
   with `_hidden_tlas_nodes` or `_bvh_nodes_pending` (product
   `BVHBuilder.build` SAH) plus `HostFillCache` (`:852`) when
   present. A hide mask drops the cache (`viewport.py:2651`).
3. `pick_instance_along_ray`:
   - **Live-cache arm** (`:1233`): `ray_aabb_tmin_batch` (`:1167`)
     on `cache.live_mins` / `live_maxs` from
     `cache_live_pick_boxes` (`:1082`). `O(N_live)`. That helper
     already records a refused Python TLAS walk (0.389 ms vs
     0.028 ms). **This arm stays unchanged.**
   - **Scan arm** (`:1248`): `instance_boxes`
     (`kenforma/gpu/pvs_lod.py:1268`) then the same batch on every
     non-`skipped` row. `O(N)`. This is the brute-force oracle
     and the only arm that may gain the walk.
   - Hit = `np.argmin(t)` over that live order (`:1244`, `:1274`),
     or `-1`. `t` is clamped `max(tmin, 0)` (`:1197`), so a
     camera inside a box hits at `t = 0`.
4. Face / edge after the instance: `FaceResolver.resolve`
   (`face_pick.py:514`, `:549`). **Not this row.**

Point queries already walk the TLAS: `scene_distance`
(`kenforma/bvh.py:613`) and `instance_id` (`:1358`).
`compile_assembly` builds the table with
`BVHBuilder().build(instance_bboxes)`
(`kenforma/ui/gl/compiler.py:4143`) when `n_inst > BVH_THRESHOLD`
(`:805`). Pick does not use it.

[`docs/gpu-pick-orbit-polish-2026-09-16.md`](../gpu-pick-orbit-polish-2026-09-16.md)
refused a Python compact-TLAS walk vs the 1k numpy slab. That is
why this fold gates wall time and flattens nodes.

**Complexity.** Live-cache: `Θ(N_live)` (≤1000 under the first-paint
budget). Scan / hide: `Θ(N)` on the full instance list. The 2N−1
TLAS is unused.

## Proposed change (inside the fences)

**Query only, scan arm only.** Do not change `BVHBuilder.build` or
`compile_assembly`. Do not edit `viewport.py`.

- Flatten each node table once to numpy (child indices, mins, maxs,
  leaf ids), cached like `HostFillCache.bind`. No per-pick Python
  walk over `BVHNode` attributes.
- Walk that packed table: prune a node whose slab `tmin` is `+inf`
  or farther than the best `(t, rank)`; skip an internal node with
  `part_idx <= SUBTREE_CULLED` (`bvh.py:357`, children dropped);
  check `skipped` at each leaf. Do not pick with `scene_distance`.
- Tie-break `(t, rank)` where `rank` is the index in live order —
  the same `np.argmin(t)` over `live` / `live_ids`. First in that
  order wins, not necessarily the lowest id. Camera-inside boxes
  all have `t = 0` (`:1197`); that is today's behaviour (UI C2).
- **Ship the walk only on the scan arm** (full-N, including hide,
  where the cache is dropped) **above a crossover N** that phase 2
  measures in the same test (smallest N where walk p50 beats scan
  p50 on this box). Below that, keep the slab. The 1k live-cache
  arm is not edited.
- Count visits on a `PickVisitProfile`. Time is gated at ~100k,
  informational at 4096.

`pick_at` / `pick_face_at` signatures stay. The walk lives inside
`pick_instance_along_ray`.

## Pick-identity test

Oracle = **brute-force scan over ALL instance boxes** with the same
`skipped` mask (the scan arm). Not the live-cache arm. Same rays,
equal `int` (including `-1`).

| Fixture | Rays |
|---|---|
| `first_paint_grid_nodes(64)` (`first_paint_lod.py:4009`) | Hit through live[0] centre; opposite miss; one skipped leaf. Informational tree. |
| Overlapping pair (new, not the grid) | Camera origin **inside both** boxes → both `t = 0`; winner is lower live-order rank. Matches today. |
| Same pair, custom `live_ids` | Tie ray whose two ids are **not** ascending in `live_ids` (e.g. `[5, 2]`). Walk returns `live_ids[rank]`, not `min(id)`. |
| `BVHBuilder().build` on 64 leaf boxes | Same hit / miss / skip on the product SAH. |
| Culled subtree (N1) | `refit_hidden_tlas` / node-cull so one internal is `SUBTREE_CULLED`; walk does not enter; scan oracle agrees. |
| Hide / `skipped` checkerboard | 64-leaf SAH. |

`examples/` has no large assembly. Do not load castle.

## CI gate

Never fps. Never a named pad. Never `--suite 1m-fps`. No skip token.

**Gated fixture (S2).** Generated ~100k-instance cheap-grid **leaf**
boxes (`first_paint_leaf_pack(100_000)`, `pitch=0.35`, `half=0.05`),
all live, then `nodes = BVHBuilder().build(boxes)` — the product
SAH the viewport stores as `_hidden_tlas_nodes` /
`_bvh_nodes_pending`. `BVHBuilder` output is read, never changed.
`first_paint_grid_nodes(100_000)` is informational only.

Rays (deterministic): 16 hits through centres of a fixed id stride;
**8 diagonals through the grid's long axis** (worst case, N2); a
handful of opposite misses. Identity on every ray. **`Q/C` uses
hit rays only.** Record max visits per ray, and miss visits.

In **one process**:

| Arm | Metric |
|---|---|
| **Scan (oracle)** | `ray_aabb_tmin_batch` over all N live boxes. `C` = hit-ray count × N. Wall p50 / p95 of that batch. |
| **Walk** | Packed-node walk. `Q` = visits on **hit** rays. Wall p50 / p95 of the same rays. |

**Gates (all required):**

1. Identity vs the scan oracle on every ray (64, overlapping ties,
   culled subtree, 100k sample).
2. `Q / C ≤ 0.10` on the 100k **hit** set.
3. Walk p50 ≤ 0.5 × scan p50, and walk p95 ≤ scan p95, same
   process, ~100k all-live. (Full `O(N)` slab is about 1 ms there
   — GPU S1; **unverified** on this box until phase 2 measures.)

At **4096** (SAH over the same leaf recipe): record `Q/C`, p50/p95,
max visits. Not a gate.

Phase 2 also prints the crossover N (scan arm only).
`KENFORMA_SKIP_INSTANCE_PICK_BUDGET` does not exist; do not add it.

## Exact test list (phase 2)

| File | Tests | Tier |
|---|---|---|
| `tests/test_instance_pick_perf.py` | **New.** Identity (64 cheap-grid informational + 64 SAH); overlapping `t=0` tie; non-ascending `live_ids` tie; culled subtree; hide checkerboard; 100k SAH identity sample; **`Q/C ≤ 0.10` on hits**; **p50 / p95 wall-time gate**; crossover N recorded; 4096 recorded. | plain |
| `tests/test_gpu_orbit_select.py` | Stay green. **No edit** (UI C1). | plain |
| `tests/test_gpu_hidden_march.py` | Stay green. No edit (UI C3). | plain |
| `tests/test_gl_empty_assembly.py` | Stay green. No edit (UI C3). | plain |
| The 28 `tests/test_gpu_1m_*_polish.py` files UI named | Stay green. No edit. No new `1m-*`. | plain |

On this tip, 39 `test_gpu_1m_*_polish.py` files mention the host
pick. Phase 2 keeps **every** caller green.

## Phase-2 files by seat

GPU owns `ui/gl/`, `bvh.py`, `gpu/`
([docs/team-plan.md](../team-plan.md) §2). UI consults; UI does
not edit `viewport.py`.

| Seat | File | Function | Change |
|---|---|---|---|
| GPU | `kenforma/gpu/orbit_select.py` | `pick_instance_along_ray` `:1201`; packed walk + `PickVisitProfile` + node-table cache | Walk on the scan arm above crossover N. Live-cache arm untouched. |
| GPU | `tests/test_instance_pick_perf.py` | new | Identity, ties, cull, `Q/C`, p50/p95. |

**UI C1–C3 (binding):**

- **C1.** No `kenforma/ui/gl/viewport.py` edit. `pick_at` /
  `pick_face_at` signatures stay. Do not re-add a host fallback.
  Do not edit `tests/test_gpu_orbit_select.py`. If the
  `pick_instance_along_ray` signature must grow, wait until
  #2624 merges.
- **C2.** Camera-inside-box rays all hit at `t = 0`. The overlapping
  fixture uses `(t, live-order rank)`. That is today's
  `ray_aabb_tmin_batch` + `np.argmin`.
- **C3.** The 28 1m-polish tests plus hidden_march and
  gl_empty_assembly stay green.

Out of phase 2: `BVHBuilder.build` (read only), `compile_assembly`,
`viewport.py`, `face_pick.py`, box-select, `shaders.py`,
`dense_castle_dice.py`, named pads, fps, feature BVH, two-level,
DualBrep.

## What makes the matrix cell `shipped`

This spec does **not** rescore L238. A later rescore may write
`shipped` when **all** of the backlog row, plus #2766's acceptance,
hold on main:

1. A large-assembly pick is **faster or more correct in CI** — 100k
   identity is green, `Q/C ≤ 0.10` on hits, and **p50 is not slower
   than the scan it replaces on the gated fixture** (N5).
2. **No new named-pad file.**
3. **No new fps number.** Card #684 (**64.242 ms / 15.6 fps**)
   stays until a laptop measure.

#589 / #630 / #644 / #702 and the 1M pads do not close the cell.
A two-level build does not close it.

## Unverified

- This token still 403s #2766 / #2773 / #2774 / #2624. Acceptance
  text is quoted from GPU comment 5862989458.
- Wall time of the packed walk vs the 100k scan on this box (S1's
  "~1 ms slab" is GPU's figure, another machine).
- Crossover N (measured in phase 2).
- Laptop / card fps. Not measured here. Not claimed.
