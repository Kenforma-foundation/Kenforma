# NURBS / GWN curved BVH containment — spike

Seat 4 (GPU / performance). 2026-09-14. Research scout, not a
product hook. Follow-up (opt-in occupancy on `host_gate`, emit
unchanged): `docs/gpu-gwn-host-gate-2026-09-14.md`.

Spainhour, Whitlock, Weiss — *Spatially Accelerated Winding Numbers
for Curved Geometry*, [arXiv 2605.19200](https://arxiv.org/abs/2605.19200).
Adaptive NURBS subdivision + a BVH that stores uncentered moments, then
Taylor-approximates far clusters and evaluates nearby rational Bézier
pieces exactly.

**Not DualBrep.** No generative model is trained. No STATUS / ROADMAP
edit. `pvs_lod.host_gate`, the TLAS, and every GLSL emit stay as they
are.

## Why this vs the shipping proxy

The host gate (#515) treats an instance as its world AABB:

* PVS cell = `cell_of(AABB centre)`
* Screen-size = projected AABB side
* A point is “in” the instance if it is in that box

That is conservative for a convex solid and **wrong as containment**
for a ring, a C, a crescent, or any concave / holed CAD part. The
AABB centre of a centred annulus sits in the hole. `host_gate` then
bins the whole instance to the hole’s cell.

The paper’s claim, specialised to Kenforma: keep the curve, pack
moments in the BVH, and only fall back to a direct winding number
when the query is near a leaf. Containment is `round(|w|)`
(`|w| >= 0.5`).

## What this spike is

| Piece | Where | Honest limit |
|---|---|---|
| Exact circle / annulus / half-annulus as quadratic rational Bézier (Bezier-extracted NURBS) | `kenforma/gpu/nurbs_gwn.py` | 2D only |
| 10% scene-AABB-diagonal split (paper §3.2) | `adaptive_subdivide` | Same heuristic; no 3D patch split |
| Uncentered moments `2+4+8` from the endpoint chord (paper §3.1, 2D) | `chord_moments` | Exact for every far query; not Gunderman quadrature |
| Binary BVH, longest-axis median | `build_gwn_index` | Not Karras, not the shipping SAH TLAS |
| Far: 0th+1st+2nd Taylor, `β = 2` | `approx_winding` | CAD-like closed curves; messy SVG used `β = 4` |
| Near: Spainhour 2024 clip (outside the curve AABB → chord) | `direct_winding` | Recurse; no atan2-vs-acos leaf micro-opt |
| AABB / PVS comparison | `measure_containment`, `compare_pvs_cells` | CPU grid, not a frame |

3D trimmed NURBS (Stokes + Gunderman 10-point rules, paper §3.1) is
the other half of the paper and is **not** this slice. A GPU port is
the paper’s own future work, not ours today.

## Fixtures

* **Annulus** `r_in=2`, `r_out=3`. Hole at the origin. AABB is
  `[-3,3]²`. Shipping proxy: origin is inside. GWN: origin is
  outside; wall is inside.
* **Half-annulus** `r_in=1`, `r_out=2`. Bay at `(0, 0.4)` sits in the
  AABB and outside the solid.
* **8×8 circle grid** (spacing 4, radius 0.8). 256 extracted
  quarters. AABB of the whole cluster fills the gaps; GWN does not.
  This is where far-field Taylor is cheaper than walking every curve.

A filled circle is the control: AABB and GWN agree on a point that
is actually inside.

## Tests

`tests/test_gpu_nurbs_gwn.py`

* `TestAabbOvercontains` / `TestPvsAabbCentreMissesTheRing` — the
  **failing current approach**. They pass because they assert the
  AABB / AABB-centre PVS disagreement.
* `TestDirectGwn` / `TestMomentPackedBvh` / `TestAdaptiveSubdivision`
  — the **passing spike**. Hole and bay are outside; a 17×17 grid
  has zero GWN-vs-direct containment disagreements; far queries
  take the Taylor node.

## Measured (cloud CPU, this box, 2026-09-14)

Not a GPU frame. Not the 1k-near card number. `time.perf_counter`
on `measure_containment` / `compare_pvs_cells`. CPython, no OpenMP.

**Annulus `r_in=2`, `r_out=3`, 33×33 grid** (1 089 queries),
`β=2`, split 10%, 0th+1st+2nd Taylor. Eight input quarters → 48
leaves. This is the **containment** fixture, not the speed one:

| clock / count | value |
|---|---|
| subdivided leaves / BVH nodes | 48 / 95 |
| AABB inside / GWN inside | **841 / 372** |
| AABB false-pos / false-neg | **469 / 0** |
| GWN vs direct disagreements | **0** |
| max `\|Δw\|` | 9.975e-03 |
| Taylor / direct leaf evals | 8 922 / 7 268 |
| AABB ms / GWN-BVH ms / direct ms | 0.10 / 244–285 / 242–275 (wash) |
| PVS AABB-centre cell | `(4,4,4)` — **not** in the 48 GWN-occupied cells |

The moment BVH is a wash against brute-force GWN here (two runs:
244 / 242 ms and 285 / 275 ms). That matches the paper’s “<10
input primitives, agglomeration can lose” caveat. The win is the
decision: AABB over-contains **43%** of the grid (469 / 1 089).
Shipping PVS bins the instance to the hole cell; GWN never puts an
interior sample there.

**8×8 circle grid**, spacing 4, radius 0.8, 21×21 queries (441),
256 extracted quarters (already under the 10% cap, so no extra
split). This is the **query-time** fixture:

| clock / count | value |
|---|---|
| leaves / BVH nodes | 256 / 511 |
| AABB inside / GWN inside | 361 / 52 |
| AABB false-pos / false-neg | 309 / 0 |
| GWN vs direct disagreements | **0** |
| max `\|Δw\|` | 1.020e-02 |
| Taylor / direct leaf evals | 6 497 / 974 |
| AABB ms / GWN-BVH ms / direct ms | 0.04–0.07 / 142–168 / 487–497 |
| query speedup vs direct | **2.9–3.6×** (three runs) |

Nested 12-ring (96 input pieces → 456 leaves, 21×21): 0
disagreements, max `\|Δw\|` 2.4e-02, **2.94×** vs direct (303.5 /
892.9 ms). Same story: many primitives, far-field pays.

Re-run:

```
python -m pytest tests/test_gpu_nurbs_gwn.py -s
```

## What would have to be true to ship this

1. 3D trimmed faces, not just 2D profiles. The paper’s Stokes
   rewrite + quadrature, or Kenforma already has an analytic SDF
   and does not need GWN for watertight feature trees.
2. A reason the AABB proxy is costing a *frame*, not just a
   containment error on a ring. Today’s PVS skip is conservative
   in the “keep too much” direction for a large AABB, and
   *incorrectly drops* a ring whose centre cell is unseen while
   the wall is on screen. That second case is the one worth a
   product change.
3. A GPU / GLSL port is research, not a weekend splice into
   `uLodCut`.

Until then this module is the CPU spec and the measurement.

## References

* Spainhour, Whitlock, Weiss 2026. Spatially Accelerated Winding
  Numbers for Curved Geometry. arXiv:2605.19200.
* Spainhour, Gunderman, Weiss 2024. Robust containment queries
  over collections of rational parametric curves via generalized
  winding numbers. ACM TOG 43(4).
* Barill, Dickson, Schmidt, Levin, Jacobson 2018. Fast winding
  numbers for soups and clouds. ACM TOG 37(4).
* Spainhour, Weiss 2026. Robust containment queries over
  collections of trimmed NURBS surfaces via generalized winding
  numbers. ACM TOG 45(3). (3D half; not implemented here.)
