# G24 / G25 Oct 13 staffing plan

Seat: GPU. Launched-by: Planner (Lead 2 / Andrew ruling 2026-09-30
5:21 PM CT). Branch: `cursor/g24-g25-perf-6129`.

#2884 and #2901 already landed the first slices. Matrix cells are
still Partial; this PR is the remaining **product-path** gain, not a
rescore and not a two-level / DualBrep / dense-feature BVH.

## Credit (quoted)

| Row | Matrix | Missing for full marks | CI pin |
|---|---|---|---|
| **G24** L237 Hybrid BVH / CAD instancing | Partial — shape-dispatch + 2N−1 TLAS. DualBrep parked. | A BVH or instancing change with a test | clone-grid `compile()` count vs one-object grid |
| **G25** L238 Pick performance at scale | Partial — pads + card fps UNCHANGED | Faster or more correct large-assembly pick in CI, **no new fps** | hide / `cache=None` walk vs scan, Q/C, identity |

`test_clash_perf.py` is TJ-T8 / OCC (Interference). Not a G24/G25
gate. `scene_instance_count` / `large_scene` threshold is 1e6 (G23).
Card **64.242 ms / 15.6 fps** stays.

## Baseline (this box, 2026-09-30)

Machine: Linux 6.12.94+, Intel Xeon (KVM), 4 vCPU, Python 3.12.3,
main `1975d091`. Not a laptop. Not a fps.

**G24** 128-instance pad grid, `GlslSdfCompiler.compile_assembly`:

| Scene | `compile()` | distinct | sdf chars | wall |
|---|---:|---:|---:|---:|
| one `Part` × 128 | 1 | 1 | 7154 | 41.8 ms |
| 128 `independent_copy` clones | **128** | 1 | 7154 | 77.9 ms |

`hybrid_bvh` share-key already 128→1 BLAS / 48 B / 1 extent walk
(#2884). The leftover cost is **one GLSL `compile()` per clone
object**.

**G25** product SAH, 28 gated rays, packed walk vs scan vs product
`pick_instance_along_ray` (this is the hide path: viewport drops
`HostFillCache`):

| N | Q/C | walk p50 / scan p50 | `along` cache=None p50 / scan p50 |
|---:|---:|---:|---:|
| 1024 | 0.032 | 0.27× (0.66 / 2.48 ms) | **14.5× slower** (35.9 ms) |
| 4096 | 0.011 | 0.074× (0.51 / 6.89 ms) | **12.6× slower** (87.1 ms) |
| 100k | 0.00076 | 0.022× (2.30 / 105.3 ms) | **33× slower** (3490 ms) |

Walk already beats the 0.5× scan gate. Hide / `cache=None` rebuilds
`instance_boxes` every ray.

## Planned change

**G24.** Key `compile_assembly`'s `sdf_partdef` share by
`hybrid_bvh._live_shape_key` (after `id(part)`). Clones compile once.
Stale stored `geometry_hash` is not a share key. Hash-raise falls
back to `id(part)`. Same GLSL when extents match. No public API.

**G25.** Attach the packed pick table to the node list (same pattern
as `grid_pack`). `pick_instance_along_ray` walks the scan / hide arm
(`cache is None`) above crossover when that table can bind. Live-cache
arm unchanged. No `viewport.py`. No `BVHBuilder.build` change.

## Tests that pin the gain

- `tests/test_gpu_hybrid_bvh.py`: 128-clone `compile()` count == 1
  (one-object grid); 128 distinct solids stay 128; GLSL / pick
  identity unchanged. Counts, not a tight millisecond.
- `tests/test_instance_pick_perf.py`: `cache=None` + hide checkerboard
  identity vs scan oracle; after one bind, cache=None p50 ≤ 0.5×
  scan p50 (same-process ratio). Existing Q/C ≤ 0.10 and 100k
  identity stay. Machine recorded in the print line.

## After (same box, implementation head)

**G24** 128-clone `compile()` **128 → 1**. Wall 77.9 → 48.8 ms (one-object grid 19.3 ms). Same 1 distinct shape.

**G25** 100k, 28 gated rays, table primed (product first pick):

| Arm | before p50 | after p50 | after / scan |
|---|---:|---:|---:|
| scan | 105.3 ms | 133.8 ms | 1 |
| walk (pre-bound) | 2.30 ms | 2.07 ms | 0.015× |
| `along` cache=None | **3490 ms** | **2.32 ms** | **0.017×** |
| hide checkerboard | **3385 ms** | **1.66 ms** | **0.012×** |

Hide / cache=None now beats the 0.5× scan gate. No new fps.

**F1.** Product `BVHBuilder.build` trees are a plain `list`, so tables
always enter the module LRU and each entry holds the node list
strongly. Measured (100k SAH, 199 999 nodes): numpy columns 12.0 MB;
walk-list headers 14.4 MB (9 × N × 8 B); `tracemalloc` of two bound
copies 129.6 MB. Synthetic 1M columns 120 MB + 144 MB headers; cap 8
would keep eight old trees (order of 2 GB plus eight 2M-node lists).
Cap is **2** (one live scene + one reload). A third bind evicts
(`test_plain_list_lru_evicts_the_oldest`). Docstrings name the LRU.

**F2.** Primed after-numbers sit next to the cold first `cache=None`
pick (one flatten on a never-bound tree). This box, fresh `list(nodes)`,
LRU cleared: one ray **150.3 ms**, first 28-ray batch **153.9 ms**.
Primed one-ray 0.04 ms; primed 28-ray p50 0.84 ms. The flatten is the
cold cost.

**F3.** Differently named clones of an undrawn Boss each get their
own row after one `compile()`. Clones that share `_live_shape_key`
emit the same partdef: `compile()` is feature-tree SDF only;
material and face colour are neither hashed nor in the GLSL.

## Out of scope

G26 / #1877 (`dense_castle_dice`, castle examples, named castle
docs). #1826 named-pad clocks. #1475 turbojet integration. #1656
File→New. DualBrep / two-level feature BVH. `live_tlas.py`. New fps
/ named pad. `[skip ci]`. Hardware full dispatch.
