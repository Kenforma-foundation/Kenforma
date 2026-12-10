# What the leaf bound is still worth, and the rule for deciding it

Seat 4 (GPU/rendering), 2026-09-09. `--ab bvh-exact-k` is new here: the
first A/B knob whose arms are numbers rather than strings. It exists
because `docs/gpu-leaf-share-after-order-2026-09-09.md` left one
question open and answered it only by a sequential sweep, which is not
evidence.

**The decision rule is written down before the card runs**, because a
threshold chosen after seeing a number is not a threshold.

## The question

`BVH_EXACT_K = 2.0` ships: a leaf farther than 2 of its own box radii
contributes its box distance instead of its SDF. `docs/gpu-stage4-plateau-2026-09-08.md`
§1 measured that bound worth **1.39×** at 100 instances — on the `fixed`
traversal, which no longer ships. Since a leaf the cull reaches before
the ray does is never evaluated at all, the ordered traversal takes
1.71× of the leaf evaluations away before the bound sees them, and the
bound's own value should fall. By how much is the question.

## Measured, interleaved

Synthetic `bracket` grid, `--dispatch shape`, 464×300, three interleaved
rounds. **llvmpipe — a hypothesis, not a number of record.**

| N | `2` (ships) | `1e9` (no bound) | ratio | pixels differing |
|---|---|---|---|---|
| 100 | 723.5 ms | 771.7 | **1.067×** | 1 414 of 139 200 |
| 1 000 | 1 873.6 | 2 043.2 | **1.091×** | 2 833 of 139 200 |

Control 0 differing on both. No spread warning on either: the rounds are
tight (3.9 % and 5.5 %) against gaps of 6.7 % and 9.1 %.

Against §1's 1.39× on the `fixed` order, and against the same sweep run
sequentially the same afternoon, which read 1.07× and 1.09× — the
sequential and interleaved numbers agree here, which is luck rather than
vindication and is why the interleaved one is the one quoted.

**The bound is not image-neutral, which §1 did not report.** 1.0 % of
pixels at 100 instances and 2.0 % at 1 000, spread over the whole frame
rather than clustered. That is the expected consequence of a looser
field terminating the march at a slightly different place, and it is
never an overstep — a box distance is a lower bound on everything the
box contains, which is the invariant `tests/test_bvh.py` pins. But it
means the bound trades a measurable amount of image for its speed, and
until now nobody had put a number on the trade.

## The rule

The arms are "the shipped bound" and "no bound at all". Nothing would
ship `1e9` for speed — it is strictly slower. So the only thing this
A/B can decide is whether the bound still **earns the image it costs**.

**It flips** — the substitution comes out, `BVH_EXACT_K` goes with it,
and the traversal gets simpler and more exact — if the card reads
**≤ 1.02× at both 100 and 1 000 instances**, with a non-zero pixel diff
confirming the arms genuinely differ and a zero control. At that point
the bound is costing 1–2 % of pixels for a difference inside the
measurement, and removing it is a simplification rather than a
regression.

**It does not flip** on anything else, and specifically:

- **not on a number measured here.** llvmpipe has been wrong in sign
  three times and low by three once; 1.067× is a hypothesis. The
  standing rule holds — no default moves without a card number.
- **not on one instance count.** 1.067× and 1.091× point the same way;
  a card reading that splits them (say 1.01× at 100 and 1.15× at 1 000)
  means the bound's value depends on scene density and the answer is
  "keep it", not "average them".
- **not on the pixel count.** 1–2 % is the *cost* side. It argues for
  removing a bound that buys nothing; it argues for nothing at all about
  a bound that buys 1.09×.

**What this does not measure**, and it is the obvious follow-up: whether
a *different* K is better than 2.0. The knob's arms are fixed at the
shipped value and no-bound; `--bvh-exact-k K` still takes any float for
a single arm, so a K sweep is available but is not an interleaved A/B.
If the card says the bound still earns its keep, that sweep is the next
question and it wants its own arms.

## The laptop line

```
python scripts/run_render_benchmark.py --suite synthetic --parts bracket \
    --instances 100 --ab bvh-exact-k --ab-rounds 3 --dispatch shape
python scripts/run_render_benchmark.py --suite synthetic --parts bracket \
    --instances 1000 --ab bvh-exact-k --ab-rounds 3 --dispatch shape
```

Both print a ratio, a control and a pixel diff. The 1 000-instance line
needed `--preflight-ms 30000` here because llvmpipe puts the no-bound arm
over the 5 s ceiling; on the card it should not, and **if it refuses, that
is the guard working and the line to report rather than override**.

Counts alongside the ratio, since counts survive the driver. On the
shipping order at 100 instances:

| arm | leaf evals / ray | steps / ray |
|---|---|---|
| `2` (ships) | **24.1** | 27.7 |
| `1e9` (no bound) | **36.8** | 27.3 |

**1.53× fewer leaf evaluations for 1.067× of frame** — which is the
whole finding in one line, and the reason the rule above is written the
way it is. The bound removes a third of the leaf work and buys 7 %,
because on the ordered traversal leaf work is no longer where the frame
goes. (The steps differ by 1.5 %, unlike the `near`/`fixed` pair whose
steps were identical: a looser field really does march slightly
differently, which is also where the 1 414 pixels come from.)

If the card's ratio disagrees with llvmpipe's, those counts are the same
on both machines and are what the disagreement has to be explained
against.
