# GWN occupancy on `host_gate` — next step after the 2D spike

Seat 4 (GPU / performance). 2026-09-14. Follow-up to
`docs/gpu-nurbs-gwn-containment-2026-09-14.md` (#598).

**Not DualBrep.** No generative model is trained. No STATUS / ROADMAP
edit. Default `host_gate` is still AABB-centre. The TLAS and every
GLSL emit stay as they are. Occupancy is opt-in. Planner #4: product
path is the #598 incorrect-drop only; keep-too-much stays conservative.

## Why this step

#598 showed the AABB-centre PVS bins a centred ring to the hole
cell. That is not just a containment error on a grid: it is a
**drop**. If that hole cell is unseen and the wall is on screen,
`host_gate` skips the instance. That drop is the only product
change. A large AABB that stays visible while the solid does not
is keep-too-much and stays #515.

This slice wires `kenforma/gpu/nurbs_gwn.py` as a **rescue**, not
a rewrite of the gate:

* `gwn_occupied_cells` / `gwn_occupancy_for_nodes` — 2D GWN
  interior samples lifted onto the same `origin` / `span` / `grid`
  the gate already uses. z is the instance box lo / mid / hi
  (an extruded slab, not 3D trimmed NURBS).
* `host_gate(..., occupancy=)` — AABB-centre is still tested
  first. Occupancy may un-skip when that centre is unseen and a
  listed wall cell is visible. A visible centre still keeps, even
  if every occupancy cell is unseen.
* `cut_skip_for_view` forwards the same map. `first_paint_lod`,
  default `compile_assembly`, and the GLSL emit do not pass it.

The pixel gate is still projected AABB.

## Fixture

Annulus `r_in=2`, `r_out=3`, slab `z ∈ [-0.5, 0.5]`. Camera sits
in the +X wall at `(2.5, 0, 0)` and looks +X. The hole cell is
behind the camera; the wall cell the camera occupies is visible
(`visible_cells` always keeps the camera's own cell).

A filled circle is the control: GWN occupancy still includes the
AABB-centre cell, so the two paths agree.

## Tests

`tests/test_gpu_gwn_host_gate.py`

* Default / empty occupancy is bit-identical to AABB-centre.
* Wall-outward camera: AABB skips (`pvs`), GWN rescues, `wall_saved`.
* Keep-too-much: looking out from the hole, unseen occupancy
  cells do not override a visible AABB-centre.
* Occupancy is per-instance; an unlisted cousin still uses AABB.
* `cut_skip_for_view` forwards the map.
* Emitted near GLSL has no `gwn` / `occupancy` / `pvs`.

## Measured (cloud CPU, this box, 2026-09-14)

Not a GPU frame. `time.perf_counter` on
`measure_host_gate_gwn`. CPython. Occupancy is a 25×25 GWN query
(z is free: the 2D interior is tested once, then lofted through
lo/mid/hi z). The gate itself is the cheap cell test it always
was.

Annulus `r_in=2`, `r_out=3`, camera `(2.5, 0, 0) → (3.5, 0, 0)`,
`min_px=0`, grid 8, 25×25 samples:

| clock / count | value |
|---|---|
| AABB-centre cell | `(4, 4, 4)` — the hole |
| GWN-occupied cells | **120** (wall, including every z layer of this thin TLAS) |
| visible cells | 8 |
| AABB `host_gate` | **skipped** (`pvs`) |
| GWN `host_gate` | **live** |
| `wall_saved` | **True** |
| occupancy ms | 149–154 |
| AABB-gate ms / GWN-gate ms | 2.10–2.19 / 2.02–2.09 (wash; the map is already built) |

The keep is the decision. Occupancy is **~70×** the AABB gate
clock on this fixture (~153 ms vs ~2 ms). That is why it is opt-in
and why the shipping small emit does not pass it. #598's 8×8
circle-grid speedup (3.48–3.54× vs brute GWN on this box) is query
time inside the spike, not a frame.

Re-run:

```
python -m pytest tests/test_gpu_gwn_host_gate.py tests/test_gpu_nurbs_gwn.py tests/test_gpu_pvs_lod.py -s
```

## What this is not

* Not a 3D Stokes / Gunderman port.
* Not a rewrite of PVS to “the instance is its GWN cells.”
* Not a reason to turn occupancy on for first-paint or `--lod`
  by default. Occupancy is milliseconds of CPU GWN; the AABB
  gate is microseconds. A frame win is not claimed.
* Not a GLSL / DualBrep change.

Until a caller with real profiles measures a keep that the AABB
path dropped *and* that keep is worth the occupancy clock, the
default emit stays #515.
