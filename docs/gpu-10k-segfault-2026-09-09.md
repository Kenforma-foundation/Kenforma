# The 10,000-instance crash is a hang, not a limit

Seat 4 (GPU/rendering), 2026-09-09. Andrew's RTX PRO 2000 died with
**`SEGMENTATION FAULT (core dumped)`** on both lines of section 4b —
10,000 × `starfighter_engine` at 1854×1131, shape path — after the
shader compiled and, on the first line, after the first-paint message.
No GL error, no driver message, no Python traceback.

This is what the evidence says it is, what it says it is not, and the
guard that now stands in front of it.

## It is not a resource ceiling

The obvious reading is that 10,000 instances exceeds something the card
enforces and llvmpipe does not. Reproduced offscreen — same scene, same
part, same dispatch, `faulthandler` on, `glGetError` after every stage:

```
GL_MAX_TEXTURE_SIZE                    16384
GL_MAX_3D_TEXTURE_SIZE                 2048
GL_MAX_TEXTURE_IMAGE_UNITS             32
GL_MAX_FRAGMENT_UNIFORM_COMPONENTS     16384

bvh nodes            19,999
bvh texture          768 x 79   RGBA32F  (0.97 MB)
transform texture    4 x 10000  RGBA32F  (0.64 MB)
scene GLSL           5,962 chars

12 frames: all ok, no GL error.  pick_at -> 9564.  SURVIVED
```

**Every resource is two orders of magnitude inside its limit**, the
widest texture is 768 of 16 384, and the tallest is 10 000 of 16 384.
The pick path — the other place a 10,000-instance scene could overflow
something, with its 16-bit id — answers correctly.

**One caveat, stated rather than assumed away.** These are llvmpipe's
limits, not the card's. GL 3.3 *guarantees* only 1 024 for
`GL_MAX_TEXTURE_SIZE`, and the transform and material textures are
10 000 rows tall, so a driver reporting the bare minimum would reject
them. I do not have the card's numbers and have not guessed at them.
`--gl-limits` prints them and exits without rendering anything; it is
one line on the laptop and it settles this branch of the question
outright.

The traversal stack is also not it: `_stack_depth` is 32, and the actual
peak stack for a 10,000-leaf tree is **16**.

## It is duration

The card completed 1 000 brackets at **2 084.7 ms** the same evening.
Two independent routes to what 10,000 × `starfighter_engine` costs it:

| route | estimate |
|---|---|
| llvmpipe/card factor at this resolution (22.2×, from the 1 000-bracket pair) applied to llvmpipe's own 10 000-instance frame | **13.0 s** |
| the card's own exponent between 13 and 1 000 instances (0.59), extrapolated one decade — and for the *lighter* part | **8.2 s** |

**One draw call of eight to thirteen seconds.** A display-attached GPU's
driver does not distinguish a slow shader from a hung one; it resets the
context, and the process holding it dies. That the reset arrives as
SIGSEGV with no GL error is exactly what a context reset looks like from
inside the client.

It also explains the two lines dying at *different* points. The first
printed its first-paint message — that clock is CPU-side, so it stops
when the driver accepts the draw, not when the GPU finishes it — and
died in the warm-up loop, on the first frame anyone waited for. The
second built a brick cache first, which paints while it works, so it met
the same wall earlier.

And it explains why 1 000 instances is fine and 10 000 is not, without
any threshold in the code: 2.1 s is under the watchdog and 13 s is not.

## What is in front of it now

`--preflight-ms`, default **5 000**. Before timing, two smaller frames
are rendered and frame cost is fitted against pixel count; if one frame
at the requested size is estimated above the ceiling, the run refuses
and says why, rather than handing the driver forty of them.

5 000 ms sits above the largest frame the card has actually completed
(2 084.7 ms) and below both estimates of the one that killed it.

**Two probes, not one, and that is the whole design.** The first version
rendered a single small frame and scaled by pixel count. It read
**373 s** for a frame that takes 4.2 s, because a probe that small is
almost entirely fixed cost — the resize rebuilds the surface and the
frame after it carries a compile. Fitting `t = fixed + slope · pixels`
across two sizes and extrapolating on the slope alone removes that term.

**And the probe must read back the size it was given, not the size it
asked for.** The second version asked for 58×35 and 116×70; the window
manager clamped both to its 400×300 minimum, so both probes measured the
same frame, the fit was degenerate, and the estimate came out **0.0 s**
for the same 4.2 s frame. It now records `view.width()`/`view.height()`
after the resize, notices when both land on one size, and reports the
probe as a floor instead of fitting a line through one point. Measured
that way it reads 4.1 s against an actual 4.18 s.

The estimate is never allowed below the largest probe, because a probe
is a real frame at a real size no larger than the target. A guard that
can read below a measured frame is a guard that lets the bad case
through.

## What would falsify this

The duration reading makes a prediction that costs one laptop minute:
**the same 10,000-instance scene at a much smaller resolution should
survive.** Frame cost is close to linear in pixels here (#208: 1.94× the
time for 2.05× the pixels), so 464×283 is about 1/16 the work — under a
second on the card, well inside any watchdog.

- **If it survives**, the crash is duration and the guard is the right
  shape. The 10 000-instance scene is then measurable at reduced
  resolution and extrapolable, which is worth having on its own.
- **If it dies at any resolution**, this note is wrong: something about
  10 000 instances is unacceptable to the driver regardless of how long
  the frame runs, and the next place to look is the material and
  transform textures at 10 000 rows against what NVIDIA enforces for a
  `RGBA32F` sampler bound to a fragment shader.

## Not measured here

Whether the driver's own timeout is configurable on Andrew's machine,
and what it is set to. If it is several seconds, the ceiling above is
about right; if it is two, the ceiling should come down to match, and it
is one constant.
