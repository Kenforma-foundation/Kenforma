# R1 stage 1b: the compile wall is gone, and it costs 1.15× on llvmpipe

Seat 4 (GPU/rendering), 2026-09-08. What
`docs/phase-r1-stage1b-dispatch-design.md` asked for, measured.

Everything numbered here is **Mesa llvmpipe under Xvfb** unless it says
*card*. Ratios between two shaders on the same rasteriser are worth
something; absolute milliseconds are not.

## The change, in one line

`sdf_part_N` — one function per instance, holding that instance's inverse
transform as folded constants — is replaced by `sdf_instance(int, vec3)`,
which reads the transform from a texture and branches over *distinct
shapes*. Behind `--dispatch shape`; `instance` still ships.

## Exit criterion 1: the shader stops growing. Met.

Emitted `compile_assembly` output, in characters:

| instances | `--dispatch instance` | `--dispatch shape` | ratio |
|---|---|---|---|
| 13 (synthetic, one part) | 7 908 | **5 185** | 0.656 |
| 100 | 34 370 | **5 186** | 0.151 |
| 200 | 65 247 | **5 186** | 0.079 |
| 1000 | **312 666** | **5 187** | 0.017 |
| starfighter (13 instances, 4 parts) | 15 528 | **12 909** | 0.831 |

**A thousand instances emit 1.0004× what thirteen do** — two characters,
from the node count's extra digits. The criterion was 10 %.

The starfighter shrinks by less because its 12 909 characters are mostly
four real part definitions, which this stage does not touch. Thirteen
dispatch branches become four; that is all it can save there, and it is
the honest shape of the win at shipped sizes.

## And the shader compiles. The wall is gone.

`load_assembly` into a 64×64 offscreen viewport, wall clock and peak RSS
of the whole process:

| instances | `instance` | `shape` |
|---|---|---|
| 13 | compiles | **4.3 s, 0.43 GB** |
| 100 | ~2.5 min, 5.3 GB (#224) | **4.9 s, 0.43 GB** |
| 200 | **dies** | **5.4 s, 0.43 GB** |
| 1000 | **dies** — 13.9 GB, OOM-killed (#224) | **9.5 s, 0.43 GB** |

"Dies" at 200 was re-confirmed here rather than taken from the note: with
`ulimit -v` at 6 GB it segfaults inside `glCompileShader`, which is the
same failure the OOM killer reported uncapped. The cap is there so the
container survives being shown the answer.

**A 1000-instance scene now renders a frame**, which nothing has been
able to say before: 5 943 ms at 464×300 on llvmpipe. Two things follow.
Stage 2's exit criterion is attemptable on the card for the first time.
And at that framing all 1 000 instances sit in the mid band — 10 to 22 px
of screen radius against the band's 8–32 — so stage 3's exit finally has
a scene that would engage the tier it is about, rather than the
starfighter's 220–806 px.

## Exit criterion 2: the guard. Not met, and that is the point of it.

Starfighter, 1854×1131, `--frames 5 --warmup 2`, three interleaved pairs
so drift cannot favour one arm:

| pair | `instance` | `shape` |
|---|---|---|
| 1 | 3 466.6 ms | 4 031.5 |
| 2 | 3 495.7 | 3 961.3 |
| 3 | 3 519.1 | 4 004.6 |
| **median** | **3 495.7** | **4 004.6** |

**1.15× slower at thirteen instances.** The stage note predicted exactly
this trade — a constant the driver folds, exchanged for a matrix multiply
and a texture fetch on a path #242 measured at ~48 % of the frame — and
said Andrew should get to weigh it rather than discover it. So: it is
real, it is 15 %, and it is measured on a software rasteriser.

**The sign may not survive the card, for the same reason the node table's
did not survive intact.** llvmpipe's `texelFetch` is a call into Mesa's
sampler code on the same core as everything else; on the RTX it is a
memory round-trip, and here it is one more dependent load in a chain the
traversal cannot hide. That is the identical mechanism that made the node
table 1.16× on llvmpipe and 2.5× on the laptop
(`docs/gpu-bvh-node-table-2026-09-08.md`), and the two costs are the same
shape — so I would not be surprised by either a larger regression or, if
the card's cache holds four texels per instance comfortably, a smaller
one. **This is a question for Andrew's laptop, not for this sandbox.**

Note what the trade is *not*: it is not 15 % against a scene that
compiles. At 200 instances and above there is nothing to compare, because
the other arm does not exist.

## The two modes compute the same field

Two independent checks, because a wrong transform does not fail — it
draws the part somewhere else, and somewhere else is plausible.

**Numerically, in the cloud tier.** Three rotated instances of `bracket`,
both modes compiled from the same assembly and evaluated at the same
4 000 points through `kenforma.gpu.glsl_eval` — which runs the emitted
GLSL, `texelFetch` and all, on the CPU. Max difference **3.8e-7** over a
field spanning 0.69 m; rms 7.1e-8. That is the `%.6f` literals' own
quantisation and nothing else: the float32 texels are the *finer* of the
two representations, not the coarser. `tests/test_gpu_dispatch.py` holds
this.

**In pixels.** The starfighter rendered in both modes at 464×300 under
llvmpipe: over 139 200 pixels, of which 20 084 are geometry, the largest
difference in any channel is **1**, and no pixel differs by more than 1.

The rotation is the case worth being explicit about. `mat3(a, b, c)`
takes *columns*, so a packer that wrote rows would give every instance
the inverse rotation — geometry in a wrong place that renders perfectly
well. Two tests pin it: one on the packed rows, one on the field, both
using an assembly whose rotations are not symmetric.

## What this cost elsewhere

`kenforma.gpu.glsl_eval` grew four things, each of which was a real
failure before it was a feature: `mat3` and `mat3 * vec3`; function heads
returning something other than `float` (a head it did not match was not
rejected, it was not seen as a function at all, and the name failed to
resolve much later with nothing to say why); `int` declarations and the
`int()` / `float()` casts; and the literal `1e9`, which had been
tokenising as the integer 1 followed by a name `e9`. That last one is a
plain bug in the tokeniser that the emitters' own `1e9` would have hit
the first time an assembly scene was evaluated.

It is also why `sdf_instance` is an `else if` chain assigning to `_d`
rather than early returns: `glsl_eval` refuses a `return` inside a
branch, and being able to run this shader on the CPU is the whole
correctness story above. The chain short-circuits at run time exactly as
early returns would.

## What is still true, and what is not in this stage

- **The branch does not disappear, it changes what it is over.** An
  assembly of a thousand genuinely *distinct* parts walks back into the
  same wall at the same place. Nothing shipped is near it — the
  starfighter is four — and it is written down rather than left to be
  discovered.
- **Bounds are still not in a buffer.** The node table is a texture
  already (#211) and `--bvh-table auto` is prepared and off (#245).
  Keeping the two apart is what let this be measured without the node
  table moving underneath it.
- **The default is unchanged.** `--dispatch instance` ships, the shipped
  shader does not mention `uInstanceXf`, and `tests/test_gpu_dispatch.py`
  asserts both. Flipping it is one line in
  `kenforma/ui/gl/compiler.py`, and it is Andrew's call after the card
  has priced the 1.15×.

## The command for the laptop

```
python scripts/run_render_benchmark.py --suite assembly \
    --parts starfighter --width 1854 --height 1131 \
    --frames 5 --warmup 2 --dispatch instance
python scripts/run_render_benchmark.py --suite assembly \
    --parts starfighter --width 1854 --height 1131 \
    --frames 5 --warmup 2 --dispatch shape
```

Answers: does the 1.15× hold, shrink, or reverse on the card. That
decides whether the default flips, and it is the last thing between
stage 1b and stage 2's exit.
