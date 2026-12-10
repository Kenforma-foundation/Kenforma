# 1M bind polish — skip the unused 2M-node Python post-order

Seat 4 (GPU), 2026-09-16. Host path after #723 refill.

#723 skipped the unused 2N−1 cut / dead mark on a compact-TLAS
refill. The 1M bind still paid a 2M-node Python post-order just
to mark reachable-from-root. Queries already propagate by numpy
layers. The 1M skip also materialised a Python list and converted
it back on every fill.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host bind ms,
from budget clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Numpy reachable-from-root.** `TlasWalkIndex.from_nodes`
  marks reachable with a BFS flood. Same set as
  `_postorder_from_arrays`. The Python post-order stays the A/B
  reference (`use_postorder=True`). Same pin / cut / dead.
- **Skip stays numpy.** `host_gate` keeps `skipped_arr`.
  `apply_live_budget_arr` ranks without a 1M `tolist`.
  `cut_skip_for_first_paint` uses those arrays. Public
  `skipped` / `apply_live_budget` still materialise a list
  when a caller indexes `is True`.
- **`--suite 1m-bind-polish`.** Host A/B: post-order bind vs
  root flood; list budget vs array budget; orbit first-fill /
  15° refill. Prints `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-bind-polish
python3 scripts/run_render_benchmark.py --suite 1m-bind-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

| rung | inst | live | bind post | bind root | budg list | budg arr | first | refill |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 12.972 | 7.146 | 2.760 | 2.568 | 57.925 | 59.284 |
| 1M | 1 000 000 | 1 001 | **1391.168** | **848.480** | **48.424** | **27.913** | 1017.749 | **157.012** |

1M extras: cheap-grid 5770.453 ms; same-key 0.072 ms;
compact 2001 nodes. Host bind **1.64×**; live budget **1.73×**.
#723's 1M 15° refill on this class of box was **208.996 ms**;
the skip-arr path is **157.012 ms**. `--suite 1m-fps` on this
box: `REFUSE` / `no_gl`. No gpu-median. No llvmpipe figure.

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
| this box host polish | 1M bind **1391.168 → 848.480 ms** (1.64×); budget **48.424 → 27.913 ms** (1.73×); 15° refill **157.012 ms** | `--suite 1m-bind-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host bind / budget ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- STATUS / ROADMAP / matrix — Planner.
