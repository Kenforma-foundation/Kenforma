# 1M pin-id polish — skip the unused pin remask

Seat 4 (GPU), 2026-09-16. Host path after #853 pack-id.

#853 skipped the unused 1M pack-id invert.
Card-paint still zeros + copies a 1M pin remask
`pin_near_arr` never fetches. `leaves_near_ids` already
named the pin set — shipping applies those ids and
skips that unused remask. `scatter=True` stays the A/B
(short skip masks / callers that only have the 1M table).
Scatter / A-B paths that still need the remask are
unchanged.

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

- **Empty pin remask.** `leaves_near_ids` already holds the
  neighborhood pin set. Budget ranking already named the
  live ids. Shipping applies those pin ids onto the skip
  and skips the unused 1M zeros + copy. `_pin_skip_table(False,
  skip, n, ids)` is empty. `_pin_skip_table` / `scatter=True`
  stay the A/B that still zeros + copies the 1M skip
  (short skip masks / callers that only have the table).
  Same live skip. First-paint never uploads a 1M pin remask
  column.
- **Shipping first-paint / orbit skip the pin remask.**
  `cut_skip_for_first_paint` keeps `leaves_near_ids` on the
  report via `_union_sorted_ids` and applies them with
  `_apply_pin_ids`. Neighborhood pin / live budget still
  come from the skip mask. Same live skip. Same compact
  ~2k lod buffer. `FirstPaintGridHandle` stays unpack-safe
  (`len` is `2n-1`; indexing / iteration refused). Live
  counts stay numpy-safe.
- **`--suite 1m-pinids-polish`.** Host A/B: 1M pin remask
  vs empty; orbit first-fill / 15° refill on the no-remask
  path. Prints `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-pinids-polish
python3 scripts/run_render_benchmark.py --suite 1m-pinids-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-pinids-polish` print from
this box. Not a fps.

| rung | inst | live | fill | empty | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 0.020 | 0.001 | 64.750 | 72.563 |
| 1M | 1 000 000 | 1 001 | **0.097** | **0.001** | 92.766 | **94.787** |

1M extras: hist refill **0.002** ms; same-key 0.053 ms; compact 2001 nodes; 1 000 000 bytes. Host pin remask **65.39×**. #853's 1M first-fill on this class of box was **92.328 ms**; the no-remask path is **92.766 ms** (remask is the named clock). `--suite 1m-fps` on this box: `REFUSE` / `no_gl`. No gpu-median. No llvmpipe figure.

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
| this box host polish | 1M pin remask **0.097 → 0.001 ms** (65.39×); first-fill **92.766 ms**; 15° refill **94.787 ms** | `--suite 1m-pinids-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host remask / empty ms are the numbers this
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
  #823 leaf-r2 / #829 leaf-id / #835 parts / #842 NaN-seen /
  #848 live-id / #853 pack-id work.
- STATUS / ROADMAP / matrix — Planner.
