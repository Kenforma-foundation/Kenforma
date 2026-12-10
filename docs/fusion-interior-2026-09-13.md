# INTERIOR at fusion: the remaining plane-phantoms after the through-cut class

**Measured by the OCC seat, 2026-09-13**, on `main` after #475, then
on this slice. The through-cut probe class is done
(`docs/through-cut-floor-2026-09-09.md`). 39 plane-phantoms remained,
all fusion-consumed extrude/sweep bottoms. This note is the design
for marking those caps `INTERIOR` at fusion time, the measurement of
the first vertical slice, and what it deliberately left alone.

No STATUS / ROADMAP edits; the counts live in
`tests/test_through_cut_floor_baseline.py`.

---

## Why this is not another binder through-test

A through-cut floor has material on one side of the predicted plane
and air on the other. The binder can ask "does this cut cover the
host?" and answer `nonexistent`. A fused interface has material on
**both** sides. There is nothing for a probe past the plane to find.
`docs/face-binding-status.md` §3.7 item 2 already named the
mechanism: the vanes claim `Disk.top` at score 0.000 and lose it,
which is the right outcome reached by luck rather than by knowing
the face is absent.

The registry already has the status. Stacked sweeps retire touching
caps to `INTERIOR` (`_mark_fused_caps_interior`). `named_faces()`
returns `active_faces()` only, so an INTERIOR name leaves the binder
population instead of offering it a phantom plane. That is the
lever. Predicting `nonexistent` in `expected_attrs` would be a
second copy of a decision the kernel already owns.

---

## The rule, and why it is narrow

`_mark_fused_extrude_caps_interior` fires only when the feature tree
proves all of:

1. **Two one-directional extrudes.** Symmetric and `up_to` are
   refused. Cuts are not visited.
2. **Coplanar caps** on frames that share UV axes, to a nanometre.
3. **Opposing outward normals.** Material on both sides of the
   plane. Two prisms leaving the same plane in the same direction
   are a *merge* (the underside stays on the boundary) and are
   refused.
4. **Profile containment**, child over-approximated, host as itself:
   disc ⊆ disc / annulus; ellipse via its circumcircle; polygon ⊆
   convex host. Equality is contained — two equal discs weld both
   caps. A micrometre overhang is not.

Only the **contained** cap is retired. A vane covers a patch of the
disk, not the disk. A bolt head on a smaller shank keeps
`HeadBody.bottom` — that is the washer face, and it is on the
boundary. Retiring it would be the same class of mistake the
same-plane span union made with `HingeBore`.

Sound rather than complete, like the sweep rule and
`_mark_consumed_sides_removed`. A false INTERIOR retires a face a
drawing can dimension. A missed one only leaves today's known gap.

---

## What the slice hits

Measured on every shipped example through the runner, no OCC
required — this is a registry transition.

| Part | Faces retired | Why |
|---|---|---|
| `turbine_vane` | 18 × `Vane1.bottom` (seed + 17 pattern clones) | Ellipse on the annular disk's top. Circumcircle sits inside the ring. |
| `bolt`, `bolt_stack` × 4, `rocker_arm:push_rod` | `ShankBody.top` | Smaller shank cap contained in the head. **Not a `.bottom`**, so it does not move the phantom census. `HeadBody.bottom` stays ACTIVE. |
| `pipe_reducer` | four sweep caps | Already INTERIOR before this slice. Unchanged. |

`EXAMPLE_HASHES` moves on those seven rows (naming-only; the solids
are unchanged). The six bolt copies still share one hash.

---

## What it refuses, and why

These stay ACTIVE. They are the rest of the 39, plus real floors
this rule must not touch.

| Case | Why the rule does not fire |
|---|---|
| `coffee_mug` `Handle.bottom` | Host is a revolve. Different class. |
| `starfighter_fuselage` `RootPad.bottom` (×4, and again on the assembly) | Buried into a revolve, not standing on an extrude cap. |
| `Strake.bottom` | Polygon-in-polygon; the wing planform is not a convex host this reader will claim. |
| `Boss.bottom` | XY extrude through the panel, not a cap-on-cap weld. |
| `turbopump_impeller` vane bottoms (6) | Host is a revolve. Same class as Handle. |
| `transparency_inner` vanes | Same-side start on XY with a revolved hub. The root intersects the hub wall; the bottom is only partly inside the meridian. |
| `Gusset.bottom` | Exposed near side of a sideways extrude. |
| `HingeBore.bottom` | A cut floor. This function never sees a cut. |
| SAE port floors on `sae_manifold` | Cut floors. Same. |
| `Block.bottom`, `Disk.bottom`, `HeadBody.bottom` | On the boundary. |

The next slices, in order of remaining count and of how much new
machinery they need:

1. **Extrude start-cap buried in a revolve** — Handle, RootPad,
   turbopump vanes. Needs the revolve profile evaluated in the
   start-cap's plane (the same profile-at-station idea #468 used
   along an axis, turned to a plane cut).
2. **Non-convex / side-face fusion** — Strake on Panel, Boss
   piercing the wing, gusset joints. Caps are the wrong question;
   some of these are side faces, not bottoms.
3. Same-side merges, if any remaining name is a phantom only
   because OCC fused two coplanar undersides into one face.

Do not reopen a through-cut test for any of these.

---

## Binder counts

`named_faces()` is `active_faces()`. An INTERIOR `.bottom` leaves
the `_classify` population in
`tests/test_through_cut_floor_baseline.py` rather than moving to
`nonexistent`. The 18 vane bottoms were the documented phantoms in
§3.7 item 2 — they never bound. Removing them cannot unbind a floor
they never won; `assign_matches_multi` is still global, so the
whole-part assertion stays.

| | before (#475) | after this slice |
|---|---:|---:|
| `plane-bound` | 66 | **66** |
| `plane-phantom` | 39 | **21** |
| `nonexistent` | 64 | **64** |
| `FUSION_CONTAINED` | 18 | **0** |

The 66/21/64 row is the arithmetic of the registry change against
the #475 baseline. The OCC classify that pins it runs on the
laptop; `HingeBore` and a `sae_manifold` `*Port*.bottom` are
asserted bound in the same file.

---

## Tests

- `tests/test_propagation_fused_extrude_caps.py` — the rule, the
  refusals, the shipped parts, pattern clones inheriting INTERIOR.
- `tests/test_through_cut_floor_baseline.py` — the three binder
  counts, `FUSION_CONTAINED`, `HingeBore`, SAE port floors.
- `tests/test_geometry_hash.py` — seven rows, solids unchanged.
