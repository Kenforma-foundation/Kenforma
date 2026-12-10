# The mid tier saves 2.64× at ten thousand instances, and costs 6 % at two

Seat 4 (GPU/rendering), 2026-09-08. R1 stage 3's exit is *10,000
instances at ≥30 fps*. Until stage 1b that scene had never compiled, so
the only number the tier had was the one from a scene it was never for.

Everything here is **Mesa llvmpipe under Xvfb** — ratios and behaviour,
never numbers of record. The absolute milliseconds below are a software
rasteriser's and mean nothing on the card.

## The scene exists now

`--suite synthetic --instances 10000 --dispatch shape`: **5,188 chars of
GLSL, compiled in 26.3 s at 0.48 GB peak RSS.** On the instance path the
same scene is 3.1 MB of source and is OOM-killed inside
`glCompileShader`; 200 instances already dies
(`docs/gpu-stage1b-dispatch-2026-09-08.md`).

## Where the instances land, and why it took a second attempt

The mid tier is a band in *screen* radius — 8 to 32 px — so which scene
engages it is a function of resolution and framing as much as of instance
count. 10,000 instances of `starfighter_engine`, visible instances only:

| resolution | below the band | **in it** | above |
|---|---|---|---|
| 1854×1131 | 0 | 3,921 | 5,985 |
| **928×566** | 0 | **9,906** | 0 |
| 464×283 | 3,900 | 6,006 | 0 |

**The first attempt at this measured nothing, and the reason is worth
writing down.** `--suite synthetic` defaults to `bracket`, and `bracket`
is refused by the thin-parts rule at 2.86 cells against a floor of 3.46.
So the obvious command — the one anybody would type first — reports
`10000 instances share 0 grid(s)` and `0 bricked`, which is correct
behaviour and reads like a broken tier. Anyone measuring stage 3 needs a
part the tier will accept; of the 26 shipped examples, 21 pass the
thickness gate at a 32 px switch radius and 5 do not.

## The measurement

10,000 × `starfighter_engine` at 928×566, `--dispatch shape`, `--smoke`.
Two pairs, run in opposite arm order so a warm-up effect cannot be the
answer, plus one uncontended repeat of the slow arm:

| arm | run 1 | run 2 | tier histogram |
|---|---|---|---|
| analytic | 72,124 ms | 72,664 | 9,906 traced, 0 bricked, 94 culled |
| `--bricks` | 27,529 | 27,295 | **0 traced, 9,906 bricked**, 94 culled |

**2.64×.** One grid, **1.0 MB**, a 63³ atlas with 320 slots, built in
1.0 s and shared by all 9,906 instances — the distinct-part claim cashed
out at the scale it was made for.

## What this changes about the question Andrew was asked

The tier's only previous number is #224's: at `--zoom 8` on the
starfighter it engaged on **2 of 13** instances and made the frame **6 %
slower**, and the open question became "is the mid tier worth it at
2-of-13?".

That question has the wrong subject. The tier is a scale mechanism: it
pays a texture fetch per leaf on the instances it caches, and buys the
removal of an analytic trace on all of them. At 2-of-13 it pays on two
and eleven still march — the fetch is pure overhead and 6 % is what
overhead looks like. At 9,906-of-9,906 nothing marches and it is 2.64×.

Note the direction. **llvmpipe is the pessimistic rasteriser for this
tier** — its `texture3D` is software where the RTX has a unit — and it is
the arm that produced the unfavourable 6 % on the same hardware that
produces 2.64× here. So the 2.64× is a floor of sorts, in a way the 6 %
never was.

**Neither number is stage 3's exit.** 27.5 s a frame says nothing about
30 fps. What has changed is that the exit is now attemptable and there is
a ratio to check the card against.

## For the laptop

Section 4 of the block on #272 measures the tier at `--zoom 8`, which is
its worst case. It is worth keeping — the sign at 2-of-13 is still
unknown on the card — but it should not be the only thing asked, and on
its own it would answer "the mid tier costs 6 %" for a second time.

```bash
# 4b — the mid tier at the scale it is for: 10,000 instances, all of them
#      in the band. llvmpipe says 2.64x FASTER (72,394 -> 27,412 ms).
#      Not stage 3's exit; the ratio the exit run should be read against.
python scripts/run_render_benchmark.py --suite synthetic \
    --parts starfighter_engine --instances 10000 \
    --width 1854 --height 1131 --frames 30 --dispatch shape
python scripts/run_render_benchmark.py --suite synthetic \
    --parts starfighter_engine --instances 10000 \
    --width 1854 --height 1131 --frames 30 --dispatch shape --bricks
```

At 1854×1131 that framing puts 3,921 of 9,906 in the band and the rest
above it, so expect a smaller ratio than 2.64× — the point of running it
at the resolution of record is that it is the same framing every other
number on the card uses, not that it is the tier's best case. `--parts
starfighter_engine` is not decoration: with the default `bracket` this
pair measures nothing, twice.

## What is still open

- **Stage 3's exit itself**: 10,000 instances at ≥30 fps, on the card.
- **The sign at 2-of-13.** Still unknown on real hardware, and still the
  question the `--zoom 8` pair answers.
- **Ellipse parts are refused from the tier** as of this round
  (`docs/gpu-ellipse-sign-2026-09-08.md`), so `turbine_vane`,
  `turbopump_impeller` and `spur_gear` are on the exact tracer whatever
  their screen radius.
