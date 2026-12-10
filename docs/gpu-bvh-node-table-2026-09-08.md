# The node table as a texture costs a real 1.16× — measured, not argued

Seat 4 (GPU/rendering), 2026-09-08. What #211 bought, what it cost, and
what part of the cost is recoverable.

## Background

#211 moved the BVH node table out of the shader source and into an
`RGBA32F` texture, because at 1 999 nodes the ten `float[N]` constructors
reached 21 KB on one line and NVIDIA rejected the shader with
`error C1068: too much data in type constructor`. That fixed the compile.
It also made the starfighter **2.5× slower** on Andrew's laptop —
37.601 ms → 94.844 ms at 1280×800. My own PR predicted the risk and
measured nothing.

Two accessor paths cannot be compared by argument, so `--bvh-table
array|texture` now emits either shape behind the *same three function
signatures*. The traversal source is byte-identical between them
(`tests/test_gpu_bvh_texture.py` pins that), so the accessor is the only
difference in the comparison.

## The measurement

Cloud sandbox, **Mesa llvmpipe under Xvfb** — a software rasteriser, not
a GPU. Starfighter, 13 instances, 25 nodes. `--width 1854 --height 1131`
= **2 096 874 pixels**, the same on every arm. `--frames 5 --warmup 2`,
`GL_TIME_ELAPSED`, two independent runs per arm.

| node table | run 1 | run 2 | median | vs array |
|---|---|---|---|---|
| `array` — ten const arrays | 4 224.6 ms | 4 303.4 ms | **4 264** | 1.00× |
| `texture`, shift/mask (this PR) | 4 919.0 | 4 933.3 | **4 926** | **1.16×** |
| `texture`, `%` and `/` (on main) | 5 050.3 | 5 013.4 | **5 032** | **1.18×** |

**The regression reproduces in direction and not in magnitude.** llvmpipe
says +16 % where the laptop said +152 %. That is what a software
rasteriser would be expected to say: its `texelFetch` is a call into
Mesa's sampler code running on the same core as everything else, whereas
on real hardware it is a memory round-trip whose latency has to be hidden
— and here it cannot be, because the traversal is a serial chain of
dependent loads: the node index comes off a stack, addresses a texel,
and the result decides the next iteration. Nothing else is in flight to
cover it.

## What the traversal actually charges

Counted, not assumed (`test_the_traversal_costs_two_fetches_per_node_visit`):

- **two fetches per node visit, unconditionally** — `_bvhMin` and
  `_bvhMax`, both read *before* the `_bd > d` test that discards the
  node, and both needed by it: the box distance is
  `max(min − p, max(p − max, 0))`. A rejected node still pays two
  fetches, and most visited nodes are rejected. That is what a BVH is.
- a **third** fetch, the children, only for an interior node that was not
  rejected.

Two is a floor for this layout, not slack: six floats do not fit in one
RGBA texel.

## What this PR recovers, and what it does not

`NODES_PER_ROW` is 256, so the shader now takes row and column by shift
and mask instead of `/` and `%`. A GPU has no integer divide unit, and
the traversal did two divisions and two remainders per node visit on a
value not known until the node left the stack.

It is worth **2.1 %** on llvmpipe (5 032 → 4 926 ms) and should be worth
more on hardware, where an integer divide is a called sequence rather
than one instruction. It is a real saving and it **does not explain the
regression**: the remaining 1.16× is the fetch itself.

## What to do about the rest — Andrew's call, not mine

`samplerBuffer` (GL 3.1) would replace the 2-D addressing with
`texelFetch(buf, node * 3 + k)`. After the shift/mask change that saves a
mask and a shift, and it costs a ceiling: GL guarantees only 65 536
texels for a texture buffer = **21 845 nodes ≈ 10 900 instances**,
against the 2-D layout's guaranteed 262 144 nodes ≈ 131 000. I do not
think a mask and a shift are worth a 12× cut in a guaranteed limit, so
**this PR does not take it**.

The lever that would actually close the gap is a size threshold: emit the
array below the driver-safe size and the texture above it.
`array_table_fits()` already measures that boundary in the dimension that
failed — characters in one constructor — and puts it near 90 instances,
which is *every shipped example*, the starfighter included.

I argued against exactly this in #211: "a path that switches at some node
count is a path that is exercised only in the scenes nobody runs". That
argument was sound and it is now outweighed by a measured 2.5× on the
only machine with a GPU. The counter-risk is real and has an answer: it
would be the *texture* path that stopped being exercised by hand, and
`--suite synthetic` exercises it deliberately.

One thing to weigh first: per
`docs/gpu-1000-instance-compile-2026-09-08.md`, no scene above ~100
instances currently compiles at all, for reasons unrelated to the node
table. Until that is fixed, the texture path's whole reason for existing
is unreachable in practice — which makes the threshold cheaper to adopt
than it looks, and also means it is not urgent.
