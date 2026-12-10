# Hybrid BVH update policy + CAD instancing — first slice

Seat 4 (GPU/rendering), 2026-09-13. Design and measurement, not a
1M-instance renderer. Andrew's Performance-at-scale pillar wants
**1,000,000 interactive instances**. This note maps the path that
ships today onto a two-level BVH with a reuse / refit / rebuild
policy, and records the 1k-bracket number honestly.

**Steal the update policy, not a film path tracer.**

- Bauer / Li, SIGGRAPH 2026 Talks — *A Hybrid BVH Structure for
  Interactive GPU Ray Tracing*. Project:
  https://www.yiningkarlli.com/projects/hybridbvh.html
- Ivson / Celes, SIBGRAPI 2014 — instanced massive CAD via shape
  matching → GPU multi-draw.
  https://github.com/potato3d/instancing

Nothing in `ui/gl/`, `bvh.py`, or `gpu/` becomes a Disney production
tracer. The useful pieces are: **TLAS over instances, BLAS per unique
shape, dirty-instance buckets, and reuse / refit / rebuild per edit.**

---

## 1. What ships today, named in their language

| Hybrid / CAD term | Kenforma today | Where |
|---|---|---|
| **BLAS** (unique geometry) | One `sdf_partdef_k` per distinct compiled body; optional brick grid per distinct part | `ui/gl/compiler.py` `compile_assembly`; `gpu/brick_cache.py` |
| **TLAS** (instances in world space) | SAH BVH over instance world AABBs; node table is an `RGBA32F` texture | `bvh.py` `BVHBuilder`; `gpu/bvh_texture.py` |
| **Instance data** | Inverse rigid transform + shape index; material / cull tier | `gpu/transform_texture.py`; `gpu/material_texture.py`; `gpu/culling.py` |
| **Shape share** | Part identity, then compiled GLSL text (`defs_by_part` / `defs_by_text`) | `compiler.py` |
| **Dispatch** | `'shape'` (default): one branch per distinct shape. `'instance'` kept for A/B | `set_dispatch` |
| **Traversal order** | `'near'` (default since 2026-09-09). `'fixed'` is the control arm | `bvh.set_child_order` |
| **Update** | `reuse` / `refit` / `rebuild`. Transform-only skips GLSL emit and the shader rebuild; a one-part solid change rewrites that `sdf_partdef` and refits the TLAS; spawn / delete still rebuilds the scene | `compiler.update_assembly`; `viewport.load_assembly`; `bvh.refit_tlas` |

The analytic SDF *is* the BLAS. A brick grid is a cached BLAS for
the mid band. There is no second mesh BVH and this note does not
propose one.

Kenforma is already a two-level renderer in the only sense that
matters at shipped sizes: **one field per unique solid, N
placements.** The update path honours that split: a transform-only
edit reuses every BLAS and refits the TLAS; a one-part solid change
rewrites that `sdf_partdef` and refits dirty leaves; spawn / delete
or a first load is still a full rebuild.

```
                    sdf_scene / sdf_instance_id
                              │
                    SAH BVH  (TLAS, world AABBs)
                              │
              ┌───────────────┼───────────────┐
              │               │               │
        leaf i=0          leaf i=1        leaf i=N
        xf row 0          xf row 1        xf row N
              │               │               │
              └──────┬────────┴────────┬──────┘
                     │                 │
              sdf_partdef_0     sdf_partdef_k     ← BLAS
              (brick grid 0)    (brick grid k)
```

---

## 2. The policy to steal

Bauer / Li put instanced objects in a two-level BVH and partition
*non*-instanced geometry into Mega-BLAS buckets by how it is about
to change. Each bucket then gets the cheapest legal update:
**reuse**, **refit**, or **rebuild**.

Kenforma's analog of a Mega-BLAS bucket is a set of instances that
need the same kind of work this frame:

| Bucket | What changed | Policy | Kenforma today |
|---|---|---|---|
| static | nothing | **reuse** BLAS + TLAS leaf | `update_assembly` returns last GLSL; no texture re-upload |
| moved | transform / mate only | **refit** TLAS leaf AABB; reuse BLAS | skip GLSL emit + `_rebuild_shader`; `refit_tlas` + re-upload xf / BVH |
| edited | feature tree / dimension | **rebuild** that `sdf_partdef`; refit TLAS | that body rewritten; other BLAS reused |
| spawned / deleted | instance list | **rebuild** TLAS; reuse every untouched BLAS | whole scene |

`kenforma/gpu/shape_match.py` names those three kinds
(`reuse` / `refit` / `rebuild`) and groups instances that can share
a BLAS. `GlslSdfCompiler.update_assembly` is the live entry the
viewport calls. `compile_assembly` still always rebuilds — that is
the number `--suite scale` times. `'instance'` dispatch folds
transforms into wrappers, so a move there is still a rebuild. A
one-part solid edit under `'shape'` recompiles that `sdf_partdef`
only (`rebuilt_shapes == 1`) and splices it into the last GLSL.

Ivson / Celes is the other half: **find** the duplicates, then
instance them. Kenforma already instances what it can see (one
`Part`, many placements; or two `Part` objects that emit the same
GLSL). It cannot yet say "these two files are the same solid" without
compiling both. The fingerprint prefers `geometry_hash`, then compiled
text, then object identity — the same two keys `compile_assembly`
already uses, plus the hash the collab pin already carries. A proper
Ivson matcher (moments, surface-type histograms) is a later step,
and only if the hash misses real CAD duplicates.

Their GPU multi-draw is a rasterizer technique. Kenforma's share is
one `sdf_partdef` and a transform row, not a GL draw call per
instance. Do not port the draw loop.

---

## 3. The instance ladder

ROADMAP pillar 6, staged honestly. Do not treat the stale
1,000-bracket frame time as the bar.

| Rung | Target | Status (2026-09-13) |
|---|---|---|
| **1k, near-camera, re-measure** | Shipping `'near'` + `'shape'` at 1854×1131. Report gpu ms / fps. | **Done on the card (Lead, 2026-09-13):** 319.6 ms / 3.1 fps @ 1854×1131, 1000×`bracket`. This slice is the next rung: cheaper node visit, not another compile trick. |
| **10k, no segfault** | Stage 3 exit. Compile already works on `'shape'`. | **STATUS item 33, open.** Card dies after compile, around first paint. Diagnosed as an 8–13 s draw (driver reset), not a resource ceiling. `--preflight-ms 5000` refuses instead of crashing. |
| **100k** | Shader already ~constant in N under `'shape'`. Cost is traversal + texture height. | Not attemptable until 10k paints. Stated texture ceiling is 262,144 BVH nodes (~131k instances) at `NODES_PER_ROW = 256`. |
| **1M** | Interactive orbit / select / use. | Needs TLAS refit, a cheaper node visit, and almost certainly a representation below analytic march for everything that is not under the cursor. |

### The 1k-bracket numbers (two of them)

**319.6 ms / 3.1 fps**, 1,000 × `bracket`, 1854×1131, timer_query,
Lead 2026-09-13 on aduggleby, shipping `'near'` + `'shape'`. This is
the card number of record. Not planner-sandbox-measured.

**2,084.7 ms / 0.48 fps**, same scene, 2026-09-09, PR #339, was
**`fixed` child order**. Do not treat it as the shipping bar.

llvmpipe once predicted ~3.72× at 1,000 for `'near'` vs `'fixed'`
on the old uncommitted node-visit sampler. The card's own pair is
2,084.7 → 319.6, about **6.5×**, which is the same *direction* and
larger than that guess. Do not invent a third 1k number from
software ratios.

STATUS item 33 is the 10k hang, not the 1k number. The ROADMAP line
that says "2,084.7 ms / 0.48 fps is `fixed`-order (item 33)" is
tying the stale 1k figure to the 10k crash that used it as the
extrapolation anchor. Both are true; they are not the same defect.

### CPU half, this environment (not the card)

`--suite scale --instances 1000 --parts bracket --repeats 5`, shipping
`'shape'` / `'near'`. No GL. Cloud-agent box, 2026-09-13. Numbers of
record for *compile / refit*, not for a frame:

| N | distinct shapes | compile ms (median of 5) | BVH build ms | refit ms | sdf chars | BVH nodes |
|---|---|---|---|---|---|---|
| 1,000 × bracket | 1 | **186–217** | **154–177** | **31–38** | 6,036 | 1,999 |

#479's two runs on this class of box were 180.124 / 149.655 and
191.273 / 160.086 compile / SAH. This slice's compile column is the
same clock and the same scatter. **`refit ms` is the new column:**
one instance translated, `update_assembly`, `emitted=False`, same
GLSL. 31–38 ms vs 186–217 ms compile / 154–177 ms SAH — the SAH
walk is skipped; only the dirty leaf AABB and ancestor unions run.
Absolute milliseconds are a cloud agent's CPU and are **not** the
card.

A frame time on this box would be llvmpipe and is not a number of
record. The laptop command is printed by the suite.

---

## 4. What shipped (this slice, after #479)

#479 named the policy and measured the CPU compile. This slice
honours `refit` on the live path.

1. **`bvh.refit_tlas`** — copy the node table, write new leaf AABBs,
   union ancestors. No SAH re-split. New list identity so the
   viewport's upload guard cannot skip the write.
2. **`GlslSdfCompiler.update_assembly`** — classifies against the
   last snapshot. All-`reuse`: return last GLSL. Any-`refit` and no
   `rebuild`: skip emit, rebuild transform rows, `refit_tlas`.
   Anything else, including `'instance'` dispatch with a move, calls
   `compile_assembly`. `compile_assembly` itself still always
   rebuilds so `--suite scale` stays an honest compile clock.
3. **`KenformaGLViewport.load_assembly`** — keeps one compiler for
   the life of the widget and follows `plan_for_kind`: skip
   `_rebuild_shader` on reuse / refit; dirty transform + BVH upload
   stamps on refit; do not steal the camera or the selection on a
   mate-drag.
4. **`AssemblyCompileStats.update` / `.emitted`** — the boolean the
   tests pin. A transform-only edit is `update='refit'`,
   `emitted=False`, same `last_sdf_glsl`.
5. **`--suite scale`** now times the translation-only
   `update_assembly` as well, and prints the laptop command below.

No default flips. No 1M rewrite. **STATUS item 33 (10k first-paint
SEGFAULT) is not this PR.** A compile that succeeds is not a frame
that paints.

---

## 5. Cheaper node visit (after #481)

Handoff 2026-09-09c item 2: after `'near'` flattened the *count*,
the frame is the cost of a visit. Counted on this box, 400 queries,
shipping `near_first`. CPython wall time is the interpreter; the
card pays `length` and the extra texel fetches. Work counts are
the number of record here.

1,000 random spheres (synthetic field, not the bracket):

| arm | ms | visits/q | sqrts/q |
|---|---|---|---|
| legacy `near` (sqrt every pop + two more for order) | 29.1 | 29.9 | 58.9 |
| this slice | **24.3 (1.20×)** | **22.4 (1.33×)** | **1.30 (45×)** |

Compiled 1,000-bracket TLAS (`--suite scale` walk, leaf = box):

| arm | ms | visits/q | sqrts/q |
|---|---|---|---|
| legacy `near` | 25.5 | 20.7 | 40.5 |
| this slice | **23.5 (1.09×)** | **18.7 (1.11×)** | **0.55 (74×)** |

Hot path: two texel fetches (`_bvhMin` / `_bvhMax`) plus `length`
on every pop, and on `'near'` four more fetches and two more
`length`s per internal node for the child-order test — then the
same two boxes fetched again when the child came off the stack.

What shipped:

1. **Squared cull.** `bd > d` is `bd² > d²` (`d >= 0`). A rejected
   node — most visits — never takes `length` / `sqrt`. The identity
   walk (`sdf_instance_id`) has no sqrt left at all.
2. **Reuse the child boxes `'near'` already paid.** A nearer leaf
   is applied in place (no stack round-trip, no second pair of
   fetches). A child whose box is already farther than `d` is not
   pushed. After an inlined near leaf, the far child is re-tested
   against the tighter `d`.
3. **`--suite scale`** now times that CPU walk (`trav ms`, `vis/q`,
   `sqrts/q`) on the compiled TLAS. Same command as §8. This box,
   2026-09-13, 1,000 × bracket, median of 5 compile/refit plus the
   walk: compile 274 ms, SAH 223 ms, refit 42 ms, **traverse 28.4 ms
   / 18.9 vis/q / 0.58 sqrts/q**. Shape-path source at 1k × bracket:
   **6 742 chars** vs 6 036 on main (+706, the cheaper-visit block).
   Still O(1) in N (13 vs 1000 is 0.03 %) and **47×** smaller than
   `'instance'` (316 922). The first emit without the helper was
   7 783 and failed the old `/50` pin (6 324).

Same reachable set, same one-sided bound. Not an LOD. **STATUS
item 33 is not this PR.** Absolute milliseconds are this box's
CPU and are not the card.

---

## 6. Per-`sdf_partdef` rebuild (after #492)

#481 honoured `refit` on a move. #492 cheapened a visit. This
slice honours `rebuild` on a one-part solid edit: that BLAS only.

1. **`GlslSdfCompiler.update_assembly`** — when the slot count,
   dispatch, and child-order are unchanged and `'shape'` is
   selected, a dirty fingerprint recompiles that part to
   `sdf_partdef_k`, splices the body into the last GLSL, and
   refits dirty TLAS leaves. Unchanged bodies are not
   `compile()`'d again. A new unique solid appends a shape and
   grows the dispatch chain. A shrink, a gap, spawn / delete, or
   `'instance'` dispatch still walks `compile_assembly`.
2. **`AssemblyCompileStats.rebuilt_shapes`** — how many BLAS
   bodies this call compiled. `compile_assembly` sets it to
   `distinct_shapes`. A one-part edit is `update='rebuild'`,
   `emitted=True`, `rebuilt_shapes=1`. Transform-only stays
   `update='refit'`, `emitted=False`, `rebuilt_shapes=0`.
3. Tests in `tests/test_gpu_refit.py` pin that contrast.

No default flips. **STATUS item 33 (10k first-paint SEGFAULT) is
not this PR.** Brick-grid rebuild stays out of band — the cache
is still opt-in and is not built inside a frame.

---

## 7. What remains

Item 33 (10k paints without a driver reset) is **not this slice**.
A cheaper visit helps the climb and does not claim the first-paint
SEGFAULT. Then the 4-ary node table / committed node-visit sampler
(handoff 2026-09-09c items 1–2). Spawn / delete still rebuilds the
TLAS from scratch.

Laptop re-measure of 1k-`near` after the emitter change is the
command in §8. The 319.6 ms figure is the *pre*-#492 card
number; do not overwrite it with a CPU ratio.

---

## 8. Commands

CPU half, anywhere (compile + refit + CPU traverse; this environment can run it):

```
python scripts/run_render_benchmark.py --suite scale --instances 1000 --repeats 5
```

Card frame time, shipping traversal — **aduggleby laptop**, do not
compare to 0.48 fps:

```
cd ~/kenforma && env -u QT_QPA_PLATFORM python scripts/run_render_benchmark.py \
    --suite synthetic --instances 1000 --parts bracket \
    --width 1854 --height 1131 --smoke --bvh-order near
```

10k is still the crash (item 33). Do not send it at the card without
`--preflight-ms` (default 5000 already refuses). `--gl-limits` first
if the question is a texture-height ceiling rather than duration.
