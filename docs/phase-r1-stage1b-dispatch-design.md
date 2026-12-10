# R1 stage 1b — dispatch by data, not by branch

Seat 4 (GPU/rendering), 2026-09-08. The stage note the lead asked for
before any code.

> **Shipped, behind `--dispatch shape`.** Exit criterion 1 met with room
> to spare — a 1000-instance scene compiles, and its shader is 1.0004×
> the size a 13-instance one emits. Exit criterion 2, the guard, is
> **not** met: the starfighter is 1.15× slower on llvmpipe, which is the
> trade this note predicted and said Andrew should weigh rather than
> discover. Measurements and the laptop command:
> [docs/gpu-stage1b-dispatch-2026-09-08.md](gpu-stage1b-dispatch-2026-09-08.md).

## What this is

Stage 1's deferred half, written down as its own stage because its
justification changed. It was "transforms and BVH bounds in a buffer,
still linear, so it is a constant and not a fix". It is now the fix for
a wall, and the wall is not the one §7 predicted.

## Why now — two reasons, hardest first

**1. Nothing above ~100 instances compiles.** Measured
(`docs/gpu-1000-instance-compile-2026-09-08.md`): a 1000-instance scene
is OOM-killed inside `glCompileShader`, 13.9 GB, before a frame exists.
200 instances dies too; 100 takes ~2.5 minutes and 5.3 GB. **Stage 2's
exit criterion is unreachable until this changes**, on any driver, and
no amount of making the frame faster helps a shader that does not
compile.

**2. Traversal and dispatch are about half the frame** — not the three
quarters §7 inferred. The leaf counter (#242) measured leaf SDF
evaluation at ~48 % of the shipped frame on the card. So removing the
unrolled chain attacks part of the other half. That is worth having and
it is **not** the prize §7 described; this note exists partly to stop
that overstatement propagating into the work.

## The shape of the problem

The geometry is already shared. What is not:

Re-measured on `main` at `5d79065`, 2026-09-08, by the session that
picked this up. The first pass of this table was taken on the stage-note
branch before #242 merged, so every row was one line and 18 characters
smaller — that difference is the leaf counter's single `_leafEvals++;`
in `_bvh_leaf`, emitted once per scene at any instance count. Nothing
about the shape of the problem moved; the numbers below are what the
tree emits today.

| instances | lines | chars | `sdf_partdef_k` | `sdf_part_N` wrappers | dispatch branches |
|---|---|---|---|---|---|
| 13 (synthetic) | 191 | 7 908 | **1** | 13 | 13 |
| 100 | 713 | 34 370 | **1** | 100 | 100 |
| 1000 | **6 113** | **312 666** | **1** | **1 000** | **1 000** |

One shape definition, a thousand wrappers, and a thousand-branch
unrolled `if` chain the driver must inline inside the sphere-tracing
loop. Python emits all 312 KB in 0.31 s; the cost is entirely the
driver's.

The wrapper column counted *occurrences* of `sdf_part_N` in the first
pass — 2 000 at a thousand instances, because each wrapper is defined
once and called once. It is 1 000 functions, and the correction is worth
making because the two thousand is what the prose then repeated. Either
way the count grows with the instance count, which is the point.

The starfighter is the same shape at a benign size: 332 lines, 15 528
chars, **4** `sdf_partdef_k`, **13** dispatch branches. Note the
asymmetry — the chain is over *instances*, and the thing that actually
varies is the *shape*. Four, not thirteen. One, not a thousand.

## The change

`sdf_part_N` is already nothing but a baked transform and a call:

```glsl
float sdf_part_7(vec3 p) {
    vec3 _lp = mat3(...) * p + vec3(...);
    return sdf_partdef_0(_lp);
}
```

Move the transform into a texture beside the material row each instance
already has, and dispatch over shapes. Sketch — `matRot`, `matOffset`
and `matShapeIndex` do not exist yet and are what this stage would add:

```glsl
float _bvh_dispatch(int _id, vec3 p) {
    vec3 _lp = matRot(_id) * p + matOffset(_id);
    int  _k  = int(matShapeIndex(_id));
    if (_k == 0) return sdf_partdef_0(_lp);
    ...                              // one branch per distinct shape
    return 1e9;
}
```

Then the scene shader **stops growing with the instance count**: a
1000-instance assembly of one part emits what a 1-instance one does.
The starfighter's thirteen branches become four.

Per-instance texture rows are not new work — `material_texture.py`
already carries four texels per instance and #211's node table showed
the pattern. A rigid transform is a further three texels (rotation rows)
plus one for the offset and the shape index.

## Exit criterion

Two parts, and the second is a guard rather than a goal.

1. *A 1000-instance synthetic assembly **compiles**, and its scene
   shader is within 10 % of the size a 13-instance one emits.* This is
   what the stage is for, and it is checkable offscreen — llvmpipe is a
   real GLSL compiler and it is where the wall was found. The wall today
   is between 100 and 200 instances, so **200 compiling is the first
   thing to check** and 1000 is the criterion.

2. *The starfighter's frame time does not regress.* Not a goal — the
   stage may well be frame-time-neutral — but the change trades a
   constant the driver folds for a matrix multiply and a texture fetch,
   on a path #242 measured at ~48 % of the frame. It could plausibly
   cost more than the dispatch chain saves at thirteen instances, and a
   stage that unblocks a thousand by making thirteen worse is one Andrew
   should get to weigh rather than discover. `--bvh-table` is the
   precedent: emit both behind a switch, measure the pair, report the
   ratio.

The first is measurable here; the second needs the card, so the switch
has to exist before the number can be asked for.

## What could go wrong

- **A matrix multiply per leaf evaluation, where there was a baked
  constant.** The driver currently constant-folds each instance's
  transform. This trades that for three dot products and a texture
  fetch on a path #242 measured at ~48 % of the frame, so it could cost
  more than the dispatch chain saves at small instance counts. The
  honest response is the one #224 used: emit both behind a switch and
  measure the starfighter, rather than argue.
- **The branch does not actually disappear** — it becomes a chain over
  shapes, still unrolled. For an assembly of a thousand *distinct*
  parts the wall returns at the same place. Nothing shipped is near
  that, and it should be written down rather than discovered.
- **Precision.** A transform read as float32 from a texture is not the
  literal the compiler folded. The pick path resolves faces from hit
  depth in local coordinates, so an error here moves a face boundary;
  `tests/test_gpu_face_pick.py` is the guard and it needs a case at the
  new precision.

## Not in this stage

Bounds in a buffer. The BVH node table is already a texture (#211), and
#245 landed the machinery for taking the array form back below a
size threshold — `--bvh-table auto`, off by default until the card has
measured the pair. Whether to enable it is Andrew's call. Keeping the
two apart means the transform change can be measured without the node
table moving underneath it.
