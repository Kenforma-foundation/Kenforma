# The angular dimension's arc, on the shared contract

**Rendered 2026-09-08** on `main` at `8819cfa`. `arcs.png` is the **emitted SVG**
parsed back and plotted, before and after, for five sweeps.

---

## Before and after

| | before | after |
|---|---|---|
| arc implementations in `angular.py` | **4**, one per backend | 0 — one `_AngGeometry.arc_angles` and four calls |
| sweep normalisations written out | 4 | 1 |
| tests comparing one backend's arc to another's | **0** | 20 |
| dead code | the SVG large-arc branch | removed, and its reason pinned |

`docs/weld-grooves-2026-09-08/README.md` named this migration as deferred, with
the reason: it needed before/after bytes from a sheet carrying an angular
dimension, and none ships. This is that evidence, built synthetically.

## What the picture shows

Five sweeps — 45° and 135°, each way round, plus a quadrant. Every arc is drawn
identically before and after. **The only visible change is the grey dot**: where
the SVG path *starts* moves to the other end in the two clockwise cases, because
a clockwise sweep is now emitted as the same arc named from its other end. A
stroke has no direction, so nothing else moves. R12's `ARC` has always required
that renaming and did the swap itself; now every backend gets it from one place.

## Why byte-identity was the wrong bar, and what was used instead

SVG and TikZ bytes *are* identical for the three counter-clockwise cases. For
the two clockwise ones they differ, and must: the endpoints swap. DXF bytes
never compare against themselves at all (`$TDCREATE`).

So the comparison is of **the arc each backend traces**, recovered from its own
emitted text in its own vocabulary and reduced to `(centre, radius, start°,
span°)` counter-clockwise. That form needs a tolerance — SVG names its arc by
endpoints written at the sheet's own 0.001 mm, so angles recovered from it
differ in the fourth decimal — and 0.02° is the one used. Result: **identical in
all five cases, for all three readable backends, before and after.** PDF has no
readable arc in its output, so what is checked there is that it asks for exactly
one, with the geometry's own numbers.

## The gap this closes

Nothing compared one backend's arc against another's before. What the B5 tests
say about it is `'<path d="M ' in out and ' A ' in out` — true of any arc,
**including the complement**: the same circle the other way round, which is most
of the circle rather than a small error and looks entirely deliberate in
whichever emitter gets it wrong. That gap is why the arithmetic was left
un-migrated when the primitives landed. Four mutations confirm the new tests
bite: leave a clockwise sweep un-swapped, hand one backend the angles reversed,
take the DXF centre from `arc_a` instead of the vertex, or let the value text and
the arc disagree — each fails a named test.

## A limitation, recorded rather than fixed

`_compute` normalises the sweep into (−π, π], so **an angular dimension cannot
express a reflex angle**: 240° between two rays is dimensioned as 120° and drawn
as 120°. The two agree, which is what makes it a limitation rather than a defect
— nothing on the sheet says 240. It also made the old SVG emitter's large-arc
computation unreachable, since `abs(delta) > π` is false for every normalised
delta. `TestTheLargeArcFlagIsAlwaysZero` pins both halves, so the day somebody
lets the sweep exceed 180° the flag is made to follow rather than quietly
staying 0.
