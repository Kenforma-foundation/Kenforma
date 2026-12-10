# Phase K1 — Fillets and Chamfers — Outline

**Status:** 🔲 Outline only. Nothing implemented; nothing decided.
**Requested by:** Andrew, round ten. Written by seat 1 (geometry kernel).
**Date:** 2026-09-07.
**Scope of this document:** enough to size the work, name the hard parts,
and put the two questions that need Andrew in front of him. Not a design
doc — a design doc follows once the questions below are answered.

Fillets and chamfers are the last common feature kinds kenforma cannot
express. `DESIGN.md` already records the gap from the export side:
*"The `BRepFilletAPI_MakeFillet` half of the STEP target; there is no
fillet feature in the kernel to export."* The kernel half is this phase.

---

## 1. The text API

Both take edges and a size, and both accept the two things a user
already has in hand:

```python
part.fillet(part.named_face('Boss1.top').edges, radius=2.0 * mm,
            name='TopRound')
part.fillet('Boss1.top.edge_0', radius=2.0 * mm)          # by identifier
part.chamfer(part.named_face('Bore.lateral').edges,
             distance=0.5 * mm, name='BoreLeadIn')
```

- **A named face's edge set** — `face.edges` returns `list[NamedEdge]`
  today, so "round every edge of this face" is the natural first form
  and the one most users want.
- **One or more named edges**, by identifier string. `NamedEdge` exists
  with identifiers `<face_identifier>.edge_<N>`, ordered
  lexicographically by 3D start point.

**`part.named_edge('…')` does not exist.** D1 built `NamedEdge` and
deferred the selector API explicitly — *"the user-facing API for
selecting edges waits for D2 when there's actual use"*. This phase **is**
that use, so `part.named_edge()` is a prerequisite of it, not something
to lean on. Until it exists the only route is
`part.named_face('Boss1.top').edges[0]`, which is why the API above
takes an identifier string directly.

`radius` and `distance` are pint Quantities like every other dimension.
A chamfer's second form (two distances, or a distance and an angle) is
deferred; `distance=` alone means a 45° chamfer.

**One problem to solve before any of this:** `NamedEdge` is derived
*from OCC*. `face.edges` walks the built compound, which means the edge
set is empty without OpenCASCADE — and the kernel's own tier has none.
So a `.kenforma` that fillets `Boss1.top.edges` would build a
zero-edge fillet on CI and a real one on a laptop. Either the edge
enumeration gains a pure-Python derivation for the profile shapes the
propagators already understand, or `fillet` records the *selector*
(`'Boss1.top'`, all edges) rather than the resolved edge list and
resolves late, in whichever evaluator is running. **The second is
cheaper and is what this outline assumes**: the feature stores what the
user asked for, not what OCC answered.

## 2. The feature tree and the named-face propagator

A fillet is a `FeatureNode` like any other — `kind='fillet'`, params
carrying the selector, the radius in SI, and the resolved edge
identifiers when they were given explicitly. It goes through
`Part._register_feature`, so the registry rebuilds from scratch as it
does for every mutation.

**What a fillet does to faces**, and the naming that follows:

| | |
|---|---|
| creates | one new face per filleted edge |
| shrinks | the two faces the edge lay between — same names, smaller |
| removes | nothing, unless the radius consumes a neighbour entirely |

Naming the new face after the edge it replaces gives
`Boss1.top.edge_0.fillet`, which is the brief's proposal and the right
one: it is derivable without geometry, unique by construction, and it
tells a reader where the face came from. A chamfer gets `.chamfer`.

**The neighbours' names survive unchanged**, and that is the property
worth stating loudly: `Boss1.top` is still `Boss1.top` after its corner
is rounded, so a drawing that dimensioned it keeps working. This is the
same rule the seam work established in PRs #54 and #57 — a name
survives the operations that reshape its face — and it is why fillets do
not need the `SPLIT` machinery that D1 specified and never built (see
the corrections in `docs/phase-d1-named-faces-design.md`).

Two propagator cases need care:

- **A fillet whose radius eats a neighbour.** The neighbour's face
  ceases to exist. `FaceStatus.REMOVED` already means exactly this and
  is already assigned by the cut propagators, so the machinery is there
  — but the propagator cannot *know* this without geometry, which is
  question 1 below in miniature.
- **A filleted edge on a patterned instance.** The identifier composes
  the way every other one does:
  `HolePattern.instance_2.Cut1.wall.edge_0.fillet`. No new rule.

`NamedEdge`'s own docstring already anticipates this phase: *"adding a
fillet to one corner reorders one or two indices but leaves the rest
alone."* Ordering is by 3D start point, so a new edge inserts rather
than renumbering everything — but it does move some indices, and any
`.kendraw` naming `edge_3` on the affected face is affected. Worth a
release note when it lands.

## 3. The three paths, and what each can promise

### 3a. OCC B-rep — exact

`BRepFilletAPI_MakeFillet` and `BRepFilletAPI_MakeChamfer`, applied to
the accumulated solid in `FeatureEvaluator._apply_feature`. **The
landing spot already exists**: `'fillet'` and `'chamfer'` are in that
method's stub list today and warn-and-skip, so the wiring is a
replacement rather than an insertion.

The work is not the call, it is the failure handling. `MakeFillet`
fails, and fails in ways that are ordinary user error:

- radius larger than the shorter neighbouring face — the classic
- adjacent filleted edges whose surfaces would self-intersect
- an edge on a seam, or a tangent chain OCC will not resolve
- `IsDone()` false with no diagnosis beyond that

Each needs a message naming the edge and the radius, not
`StdFail_NotDone`. This is most of the OCC effort.

### 3b. GLSL SDF viewport — approximate, and honest about it

> **Corrected 2026-09-08, and the correction matters.** This section's
> "what the renderer can do exactly" is a fillet applied to *every edge
> of a primitive*, and Andrew's whole-face ruling was later read — here,
> in the handoff note, and in the task that followed — as if a face were
> a primitive. It is not. `fillet('Box.top')` rounds four of a box's
> twelve edges; round-by-offset rounds all twelve, removes 2.47× the
> material, and puts 103 of 20,000 sampled points on the wrong side of
> the surface. The exact construction is a two-argument rounded
> intersection at the seam, and it is measured against the B-rep in
> **`docs/phase-k1-step5-sdf-design.md`**, which supersedes this section.

A rounded convex edge is exact in SDF terms: offset the shape inward by
`r` and grow the result by `r`, and a `k`-smooth-min rounds a union's
seam. Neither is the same operation as "round *this* edge":

- **What the renderer can do exactly**: a fillet applied to *every* edge
  of a primitive, via the round-by-offset identity. Also a smooth union
  between two features, which is what `smooth_union` already emits.
- **What it can only approximate**: a fillet on a *selected* edge. The
  SDF has no notion of which edge a point is near without a per-edge
  distance term, so a selective fillet becomes either a per-edge
  correction (a rounded-cylinder subtraction along the edge, correct
  near the edge and wrong far from it, which sphere tracing tolerates
  because it only needs a lower bound) or a visual approximation the
  viewport shows and the B-rep does not match.

This is question 1.

### 3c. The pure-Python layer — bounds and prediction, not solids

There is **no** third solid evaluator. `kenforma/gpu/sdf.py`'s
`KernelEvaluator` is a documented placeholder that answers "empty
space" everywhere. What runs in pure Python and must still answer
sensibly for a fillet is the *prediction* layer:

| what | what a fillet needs from it |
|---|---|
| `Part.feature_bbox_si` | a fillet grows nothing; return the host's box, or None |
| `build_order.check_build_order` | a fillet after a cut is legal; do not warn |
| the named-face propagators | §2 above |
| `drawing/binding/expected.py` | expected attributes for the new face: a cylinder of radius `r` about the edge, or a torus at a corner |
| `geometry/hashing.py` | already generic over params — a fillet moves the hash for free |

The binder entry is the real work here; the rest are small.

## 4. STEP export

Once 3a exists, STEP needs nothing new: the fillet is in the solid
before the writer sees it, and `DESIGN.md`'s note is discharged. The
cosmetic question — whether a fillet face should carry a name in the
STEP file — is the same Commit 4e question already open under seat 2.

## 5. Drawings

Two things change on a sheet:

- **Silhouette.** A filleted edge stops projecting as a hard line and
  becomes a tangent transition. HLR classifies tangent edges as `_sharp`
  today — the known `GeomAbs_G1` gap already recorded under seat 2 — so
  a filleted part would draw with lines a draughtsman would not.
  Fillets make that gap visible rather than theoretical.
- **Radius callout.** `R2` on a fillet is standard practice.
  `RadialDimension` already exists
  (`kenforma/drawing/annotation/radial.py`), so this is anchoring an
  existing annotation to a new face rather than building one — which is
  why the drawings line in §9 is small. The anchor is the new named
  face, which is why naming it derivably (§2) matters beyond tidiness.

## 6. Deferred, deliberately

- **Variable-radius fillets.** OCC supports them; nothing else here
  would, and no shipped part needs one.
- **Edge chains / tangent propagation** ("fillet this edge and everything
  tangent to it"). Requires tangency reasoning the pure-Python layer
  cannot do. The explicit edge list is the v1 selector.
- **Face fillets and full-round fillets.**
- **Chamfer by two distances or distance-and-angle.**

## 7. Ordering and rebuild cost

Fillets are **last**. A fillet applied before a cut that crosses it
produces a different (and usually wrong) solid, and the build-order
checker should say so — the same class of warning it already emits for
a cut followed by an additive feature that refills it.

Cost: the registry rebuilds from scratch on every mutation, and OCC
fillet operations are among the most expensive in the library. A part
with twenty filleted edges rebuilt on every edit is the first case where
that model will hurt. The mitigation already named in D1's risk register
— caching the registry per feature-list prefix — becomes worth doing
here rather than hypothetically.

---

## 8. Questions for Andrew

**Q1. Is a fillet the SDF viewport approximates acceptable, while the
B-rep is exact?** The viewport and the exported solid would disagree
near a selectively filleted edge. The alternatives: accept the
divergence and say so in the UI; restrict v1 to all-edges-of-a-face
fillets, which both paths can do exactly; or hold fillets until the
viewport can do them exactly, which is a much larger piece of work.
*Recommendation: accept the divergence, with a per-edge correction good
enough that it is invisible at normal zoom, and a note in the viewport
when a part contains a selective fillet.*

**Q2. When a fillet fails to build, is that an error or a warning?**
OCC's `MakeFillet` fails on ordinary user error — a radius larger than
its neighbour. Skipping with a warning matches how every other
unsupported feature behaves in the evaluator today and keeps a sheet
renderable; erroring matches the fact that a part exported without a
fillet somebody asked for is wrong, and would go to a vendor as wrong.
*Recommendation: error. This is the same shape as the
`thread_blind=True` metadata that shipped describing a hole the solid
did not have (PR #100) — a quiet skip becomes a wrong part in someone
else's hands.*

## 9. Size

Per path, for one engineer, assuming the questions above are answered
first:

| Path | Days | Notes |
|---|---:|---|
| Text API + feature tree | 1 | the smallest piece |
| Named-face propagator + edge selectors | 2–3 | §1's late-resolution decision is here; includes `part.named_edge()`, which D1 deferred to "when there's actual use" and this is |
| OCC B-rep + failure diagnosis | 3–4 | the calls are a day; the messages are the rest |
| GLSL SDF | 3–5 | wide, because Q1 sets the target |
| Pure-Python prediction (`expected.py`, bbox, build order) | 2 | binder entry dominates |
| Drawings: radius callout | 1–2 | excludes the `GeomAbs_G1` tangent-edge work, which is seat 2's and larger |
| **Total** | **12–17** | plus the tangent-edge gap if sheets are to look right |

The two extremes are the ones to watch: the OCC failure messages and the
GLSL approximation are where an estimate like this usually goes wrong.
