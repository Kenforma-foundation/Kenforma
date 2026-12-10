# 1M PVS polish — skip the unused centre scatter

Seat 4 (GPU), 2026-09-16. Host path after #750 box.

#750 skipped the unused 1M first-of gather. The 1M gate
still scattered every AABB centre into 8³ cells the cheap-
grid lattice already is. Shipping orbit / paint mark from
those visible cells. Near-leaf pin walks a lattice
neighborhood, not 1M distances.

#684 printed a real gpu-median on aduggleby:

```
1M laptop fps: MEASURED
  gpu median 217.069 ms / 4.6 fps
  method: timer_query
  1000000 × bracket @ 1854×1131
```

That is still the card number of record. This slice does not
invent another. Do not invent a laptop fps from host PVS ms,
from lattice clocks, or from llvmpipe. `--suite 1m-fps` is still
measure-or-refuse.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS stay parked. Decision 9 is not
this slice. STATUS / ROADMAP left to Planner.

## What ships

- **Lattice PVS.** `pvs_skip_from_cheap_grid` bins the cube
  axes (`(a - side/2) * pitch`) and marks from the 8³ visible
  cells. Same skip as the 1M centre scatter. `host_gate`
  uses it when the shipping leaf rows are the boxes.
  `scatter=True` stays the A/B. Occupancy stays on the
  scatter — GWN rescue is not this path.
- **Lattice pin.** `TlasWalkIndex.from_leaves(..., pitch,
  half)` walks a neighborhood then the exact AABB test.
  Same near mask. `scatter=True` stays the 1M walk.
- **Shipping bind keeps the lattice.** `HostFillCache.bind`
  and `cut_skip_for_first_paint` pass `leaf.pitch` /
  `leaf.half`. Same live skip. Same compact ~2k lod buffer.
  `FirstPaintGridHandle` stays unpack-safe (`len` is `2n-1`;
  indexing / iteration refused). Live counts stay numpy-safe.
- **`--suite 1m-pvs-polish`.** Host A/B: centre scatter vs
  lattice mark; 1M near walk vs neighborhood; orbit first-
  fill / 15° refill on the lattice path. Prints
  `1M laptop fps: UNCHANGED`.

`--suite 1m-fps` is unchanged (measure-or-refuse). Headless
still REFUSES without a number. This box has no PyOpenGL /
no card.

## Host clocks (this box, 2026-09-16)

```
python3 scripts/run_render_benchmark.py --suite 1m-pvs-polish
python3 scripts/run_render_benchmark.py --suite 1m-pvs-polish --instances 10000
python3 scripts/run_render_benchmark.py --suite 1m-fps
```

Default N is 1 000 000. Cheap-grid, fitted camera. Same live
skip both arms. Host clocks only. Do not invent a laptop fps.

The table below is the `--suite 1m-pvs-polish` print from
this box. Not a fps.

| rung | inst | live | scatter | lattice | first | refill |
|---|---:|---:|---:|---:|---:|---:|
| 10k gate | 10 000 | 1 000 | 6.659 | 7.576 | 51.649 | 54.662 |
| 1M | 1 000 000 | 1 001 | **91.490** | **7.601** | 84.450 | **81.521** |

1M extras: pin scatter **31.394** → lattice **0.703** ms; same-key 0.065 ms; compact 2001 nodes. Host PVS **12.04×**. Host pin **44.65×**. #750's 1M first-fill on this class of box was **134.446 ms**; the lattice path is **84.450 ms**. `--suite 1m-fps` on this box: `REFUSE` / `no_gl`. No gpu-median. No llvmpipe figure.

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
| this box host polish | 1M PVS **91.490 → 7.601 ms** (12.04×); pin **31.394 → 0.703 ms** (44.65×); first-fill **84.450 ms**; 15° refill **81.521 ms** | `--suite 1m-pvs-polish`; not a fps |

A new card number is `env -u QT_QPA_PLATFORM python
scripts/run_render_benchmark.py --suite 1m-fps --smoke` on
a logged-in aduggleby session. If that prints REFUSE, that
reason is the answer.

## This box

Cloud / headless cannot produce a gpu-median. llvmpipe is
not a record. Host PVS / lattice ms are the numbers this
slice owns.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1M card fps invented from host skip clocks or llvmpipe.
- Retuning `DEFAULT_COH_BUDGET` or the 4 px / grid-8 gate.
- Repeating #734 pack / #739 grid / #746 parent-column /
  #750 first-of-gather work.
- STATUS / ROADMAP / matrix — Planner.
