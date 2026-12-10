# 1M refill polish — skip the unused full-tree mark

Seat 4 (GPU), 2026-09-16. Host path after #715 fill/refill.

#715 vectorized the 1M bind and packed the compact live TLAS
on refill. The shipping orbit fill still paid a 2N−1
desired-cut / subtree-dead mark. After #694 that mark is not
uploaded — the compact ~2k lod buffer is.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host mark ms,
from refill clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Skip-mark refill.** `cut_skip_for_orbit` calls
  `cut_skip_for_first_paint(..., full_cut=False)`. Near leaves
  still pin. The 2N−1 cut / dead mark is skipped when the
  compact live TLAS will pack the lod buffer. Same live skip
  as `full_cut=True`.
- **Leaner projected AABB.** `projected_aabb_px_batch` walks
  eight corners without an `(N, 8, 3)` slab. Same inf rules.
  Same answers (max abs diff ~2e-7 on this box).
- **`--suite 1m-refill-polish`.** Host A/B: full 2N−1 mark vs
  pin-only; first-paint fill both ways; orbit first-fill / 15°
  refill on the skip-mark path. Prints
  `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-refill-polish
python3 scripts/run_render_benchmark.py --suite 1m-refill-polish --instances 10000
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

| rung | inst | live | mark full | mark pin | paint full | paint pin | first | refill |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 1.759 | 0.518 | 11.614 | 10.213 | 65.508 | 63.993 |
| 1M | 1 000 000 | 1 001 | **120.236** | **42.700** | **267.826** | **167.647** | 1719.761 | **208.996** |

1M extras: cheap-grid build 5771.828 ms; same-key 0.076 ms;
compact 2001 nodes. Host unused mark **2.82×**; first-paint fill
**1.60×**. Same skip both arms. #715's 1M 15° refill on this
class of box was **426.257 ms**; the skip-mark path is
**208.996 ms**. `--suite 1m-fps` on this box: `REFUSE` /
`no_gl`. No gpu-median. No llvmpipe figure.

`--suite 1m-fps` on this box: `REFUSE` / `no_gl`. No
gpu-median. No llvmpipe figure.

## Lead-laptop delta (documented, not invented)

| clock | number | what it is |
|---|---|---|
| Lead card (#684) | **217.069 ms / 4.6 fps** | 1M × bracket @ 1854×1131, `timer_query`, aduggleby |
| 1k-near (Lead) | 319.6 ms / 3.1 fps | no live budget; different bar |
| 10k first-paint (Lead, #545) | 5.415 ms / 184.7 fps | 1280×800; not this size |
| this box | REFUSE | no GPU card; `--suite 1m-fps` prints REFUSE |
| this box host polish | 1M unused mark **120.236 → 42.700 ms** (2.82×); first-paint fill **267.826 → 167.647 ms** (1.60×); 15° refill **208.996 ms** | `--suite 1m-refill-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host mark / refill ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- STATUS / ROADMAP / matrix — Planner.
