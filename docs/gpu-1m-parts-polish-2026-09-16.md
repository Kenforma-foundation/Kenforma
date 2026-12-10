# 1M parts polish — skip the unused allocation fill

Seat 4 (GPU), 2026-09-16. Host path after #829 leaf-id.

#829 skipped the unused 1M is-leaf / leaf-nodes identity fill.
Card-paint still `np.arange` a 1M part-idx / leaf-parts
identity column the compact live TLAS never fetches. Lean
cheap-grid bind skips that unused allocation fill.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host fill ms,
from pack clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Empty parts.** Cheap-grid leaves are already id-ordered.
  `_leaf_parts_table(False, n)` is empty. Lean pin uses
  neighborhood ids as instance ids and never indexes
  `part_idx` / `leaf_parts`. `_leaf_parts_table` /
  `parts=True` stay the A/B that still `np.arange` that
  column. Same live skip. Skipped allocation fill is
  unused — compact live TLAS never fetches an identity
  instance id. Query pack still synthesizes the column if
  a full-tree mark is needed. First-paint never uploads the
  1M identity table.
- **Shipping first-paint / orbit skip the parts fill.**
  `TlasWalkIndex.from_leaves` with `pitch` / `half` leaves
  the column empty. Neighborhood pin / live budget still
  come from the skip mask. Same live skip. Same compact
  ~2k lod buffer. `FirstPaintGridHandle` stays unpack-safe
  (`len` is `2n-1`; indexing / iteration refused). Live
  counts stay numpy-safe.
- **`--suite 1m-parts-polish`.** Host A/B: 1M parts fill vs
  empty; orbit first-fill / 15° refill on the no-fill
  path. Prints `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-parts-polish
python3 scripts/run_render_benchmark.py --suite 1m-parts-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-parts-polish` print from
this box. Not a fps.

| rung | inst | live | fill | empty | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 0.004 | 0.001 | 75.253 | 51.585 |
| 1M | 1 000 000 | 1 001 | **0.176** | **0.003** | 96.460 | **85.785** |

1M extras: hist refill **0.003** ms; same-key 0.055 ms; compact 2001 nodes; 4 000 000 bytes. Host parts fill **66.04×**. #829's 1M first-fill on this class of box was **92.653 ms**; the no-fill path is **96.460 ms** (fill is not the named clock). `--suite 1m-fps` on this box: `REFUSE` / `no_gl`. No gpu-median. No llvmpipe figure.

`--suite 1m-fps` on this box:

```
1M laptop fps: REFUSE
  reason: no_gl
```

No gpu-median. No llvmpipe figure.

## Lead-laptop delta (documented, not invented)

| clock | number | what it is |
|---|---|---|
| Lead card (#684) | **217.069 ms / 4.6 fps** | 1M × bracket @ 1854×1131, `timer_query`, aduggleby |
| 1k-near (Lead) | 319.6 ms / 3.1 fps | no live budget; different bar |
| 10k first-paint (Lead, #545) | 5.415 ms / 184.7 fps | 1280×800; not this size |
| this box | REFUSE | no GPU card; `--suite 1m-fps` prints REFUSE |
| this box host polish | 1M parts fill **0.176 → 0.003 ms** (66.04×); first-fill **96.460 ms**; 15° refill **85.785 ms** | `--suite 1m-parts-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host fill / empty ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- Repeating #734 pack / #739 grid / #746 parent-column /
  #750 first-of-gather / #758 PVS-centre / #767 material /
  #775 transform / #779 TIER_SKIP / #785 NO_SHAPE /
  #793 transform-zeros / #797 material-zeros /
  #804 live-tiers / #809 gate-reason / #818 near-pin /
  #823 leaf-r2 / #829 leaf-id work.
- STATUS / ROADMAP / matrix — Planner.
