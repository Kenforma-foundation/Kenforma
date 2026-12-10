# G24 Hybrid BVH / CAD instancing — instanced BLAS reuse

Seat: GPU. Launched-by: Planner for Kenforma Lead 2. Issue **#2765**.
Branch: `seat/gpu-hybrid-bvh-2765`. Base: `origin/main` @
`5db6e3b34c3461641d6c31a6d200ba092609bff9`.

Matrix row: **Hybrid BVH / CAD instancing**
([`docs/competitive-feature-matrix.md`](../competitive-feature-matrix.md)
L237, must-have, 1 point). Close rule in
[`docs/roadmap.md`](../roadmap.md) L67 / L187: *a BVH or instancing
change with a test (DualBrep parked)*.

`gh issue view 2765` still 403s / GraphQL-unresolved on this token.
The launch brief is the contract.

## One concrete change

**Instanced BLAS reuse across identical parts:** one local-space AABB
(the bottom-level structure) per distinct shape fingerprint; each
TLAS leaf keeps its instance slot and a world box obtained by
transforming that shared local AABB. The SAH TLAS itself stays
`BVHBuilder.build` over those world boxes — the tree the compiler
already uploads.

This is not a two-level feature BVH, not DualBrep, and not a new
GLSL traversal. Two-level feature BVH stays parked (L237; built only
if the turbojet blades or the #2766 pick benchmark measurably need
it). #1877 is hands-off.

## Why this, given the code on this main

| Already ships | Where | Why it is not this slice |
|---|---|---|
| One `sdf_partdef_k` per distinct compiled body; transforms as data | `ui/gl/compiler.py` `compile_assembly` / `_shape_dispatch_glsl` | Shader share, not a shared *host* BLAS table |
| SAH TLAS, 2N−1 nodes over instance world AABBs when N > `BVH_THRESHOLD` | `bvh.py` `BVHBuilder.build`; `compiler.py` ~4143 | Still one leaf AABB per instance, computed independently |
| Fingerprint + reuse / refit / rebuild | `gpu/shape_match.py` | Names which slots *can* share; does not store one local box |
| Local extents cached per `id(part)` for one compile batch | `compiler.py` `_world_bboxes_for_instances` | Same `Part` object only. Two `Part`s that hash equal still walk features twice |
| Compact live TLAS / named-clip cascade | `gpu/live_tlas.py` | 1M paint hygiene. Do not grow this file. W380b: no per-frame imports |

What the stack supports *best* is therefore a host **shared local
AABB + per-instance transform**, using a *live* feature-tree hash
(after collapsing `id(part)`) to decide the share, then the existing
world-margin transform and `BVHBuilder.build`. Main already grouped
by `id(part)`; the new behaviour is that **distinct `Part` objects
with an equal live hash** (clones, pinned copies) share one local
AABB. A stuffed stale `part.geometry_hash` is not a share key.
Bauer / Li's film path tracer is not the product; the reuse of the
bottom-level box is.

#2881 (`Part.set_pose`): the pose stays on the job transform
(`PartInstance.transform`). Sharing a local AABB stays correct
once that lands — this slice does not read a part-body pose.

```
  shape key k=0          shape key k=1
  local AABB (BLAS)      local AABB (BLAS)
         │                      │
    xf[i]·box              xf[j]·box
         │                      │
         └──────────┬───────────┘
                    │
           SAH TLAS (world AABBs)
           leaves keep instance slots
```

## Behind existing paths (no rendered change)

- `GlslSdfCompiler._world_bboxes_for_instances` is the production
  hook. It already promises the same boxes as `_part_world_bbox` per
  row. After this slice it groups by shape key (after collapsing
  `id(part)` so a 1k grid of one object still hashes once), walks
  `_part_local_extents` once per unique solid, and applies the same
  8-corner + 10 % world margin. GLSL, `last_bvh_nodes` topology, and
  `sdf_instance_id` do not change when the world boxes match.
- Host pick / point identity reuse `pick_instance_along_ray` and
  `instance_id` on that same node table. No `viewport.py` edit.
- `live_tlas.py` is not edited. No named-pad file. No new fps. The
  Lead card **64.242 ms / 15.6 fps** is untouched.
- No new public API: nothing added to `kenforma.gpu.__all__`,
  `kenforma.bvh` exports, or Part / runner. Helpers live in
  `kenforma/gpu/hybrid_bvh.py` as underscored names. A documented
  public constructor or `build_instanced` on `BVHBuilder` would be
  **needs Andrew** — this PR does not add one.

## Tests

Three grouping arms in `hybrid_bvh`:

| Arm | What it is |
|---|---|
| `share='id'` | Main-equivalent: one local AABB per `id(part)` |
| `share='key'` | New: merge objects with an equal *live* hash |
| `share='none'` | One AABB per job. **Not main.** Labelled control only |

1. **Identity** vs the `'id'` arm. One-`Part` grid (already one
   walk on main) and clone grids, including rotated clones. Hits
   match on instance **slot** (`jobs[i][0]`, not the job-list
   index), part identity, and face label. World boxes match
   `_part_world_bbox` per row.
2. **False share.** A clone with a different depth or sketch is
   more than one BLAS. A stuffed stale `geometry_hash` on two
   mutated parts must not collapse them.
3. **Metric (CI), deterministic.** 128 **clones** (distinct
   objects, same solid): `'key'` bytes and extent walks `<=` the
   `'id'` arm. 128 **distinct** solids: `'key'` calls
   `part_geometry_hash` once per object (`hash_calls == 128`);
   `'id'` calls it zero times. No tight millisecond gate. No fps.

## Matrix

This PR does **not** rewrite L237 to start with `shipped`. The
matrix method prefers Partial over a false Yes, and a seat rescore
is not a Planner rescore. What a later rescore needs: GPU review
accepts this as the G24 change, the identity and metric tests are
green on main, DualBrep still parked, no new public API, no new
MEASURED fps.

## Fences

| Do not | Owner |
|---|---|
| Touch `kenforma/gpu/dense_castle_dice.py`, `docs/gpu-dense-castle-*`, `examples/castle_dice_tower*` | #1877 |
| DualBrep / CADFS / feature BVH inside one dense solid | parked / G26 |
| New public API | needs Andrew |
| Grow `live_tlas.py` or add per-frame imports | W380b |
| Named-pad files; `[skip ci]` | launch brief |
| Invent a 1M fps / overwrite 64.242 ms / 15.6 fps | card #684 |
