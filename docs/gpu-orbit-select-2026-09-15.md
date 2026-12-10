# Interactive orbit + select after the pick-id ceiling

Seat 4 (GPU) + seat 5 (UI), 2026-09-15. Host path, not a card fps.

#630 raised `MAX_PICKABLE_INSTANCES` to 16 777 214 (RGBA8 24-bit).
That is not this note. The remaining gap was usable orbit and
select at ≥100 k–1 M: every camera micro-move refilled the #545
live-budget skip and re-packed `uLodCut`, and a click with no GL
had no host instance path.

## What ships

- **View-key reuse.** `orbit_view_key` bins look azimuth/elevation
  to 15°, distance to ~10 % steps, and the eye to
  `distance * tan(15°)`. Same key → last cut / skip / pack.
- **Warm refill.** `TlasWalkIndex` and instance boxes are packed
  once per node list. A 15°+ orbit reuses them.
- **Vectorized `pack_lod_cut`.** Same texels; no per-node Python
  write.
- **Host pick.** Camera ray vs live AABBs. Viewport `pick_at` still
  decodes the GL pixel when a context exists; host is the fallback
  and the suite clock.
- **Large-N paint.** `instance_tiers` and box-select read the live
  skip instead of walking 100 k frustum tests / AABBs. Material
  upload is stamped on the view key so a reused skip does not
  rewrite 67 MB.

`DEFAULT_COH_BUDGET` (19) and the 4 px / grid-8 gate are not
retuned. Small-scene emit stays the shipping path. DualBrep is out.

## Host clocks (this box, 2026-09-15)

```
python3 scripts/run_render_benchmark.py --suite orbit-select --repeats 3
python3 scripts/run_render_benchmark.py --suite orbit-select \
    --instances 1000000 --repeats 1
```

| rung | inst | live | fill ms | reuse ms | 15° refill ms | pick ms |
|---|---:|---:|---:|---:|---:|---:|
| small | 13 | 13 | 6.156 | 0.021 | 6.040 | 0.038 |
| 100k | 100 000 | 1 000 | **95.014** | **0.358** | 91.364 | **0.079** |
| 1M | 1 000 000 | 1 001 | 3911.124 | **0.122** | 904.779 | **0.404** |

100k is median of 3. 1M is one pass (same convention as `--suite 1m-first-paint`). First fill includes `TlasWalkIndex` + boxes; reuse does not. Host clocks only, not a frame time. Do not invent a laptop fps.

## Laptop (aduggleby, logged-in)

```
unset QT_QPA_PLATFORM
python3 scripts/run_render_benchmark.py --suite synthetic \
    --instances 100000 --parts bracket \
    --width 1854 --height 1131 --timing timer_query
```

`--preflight-ms` may still refuse a 100 k *paint*. That refusal is
a frame-time guard, not this path. The host table above is the
number this slice owns. The follow-up 100k preflight/paint host
path is `docs/gpu-100k-card-paint-2026-09-15.md`. The 1M host
probe is `docs/gpu-1m-card-paint-2026-09-15.md`.

Host pick / box-select after #694 cache the live AABB slice so
a click does not scan N skip flags
(`docs/gpu-pick-orbit-polish-2026-09-16.md`). Card fps stays
Lead #684 **217.069 ms / 4.6 fps**.

## Not in this slice

- Pick-id encoding (#630). RGBA8 stays.
- Decision 9 booleans.
- DualBrep / CADFS.
- A 1 M card fps. STATUS / ROADMAP left to Planner.
