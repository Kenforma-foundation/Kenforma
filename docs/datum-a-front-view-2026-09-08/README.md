# Datum A was identified in a view that cannot show it

**Rendered 2026-09-08** on `main` at `a0b9559`. Both sheets are the **emitted
SVG**, rasterised by `cairosvg` rather than by a hand-written parser — the
grooves and weld-symbol recipes both record a picture that was wrong because the
plotting script was, and this removes that from the chain entirely.

Closes the residual `docs/STATUS.md` §4 item 21 left open when PR #195 fixed the
anchor half: *"a datum on a back-facing face is still identified in a view that
cannot show it — an authoring change to the `.kendraw`, stated rather than left
implied."*

---

## What was wrong

`drawings/bracket_gdt.kendraw` had one view. Datum A is `Boss1.bottom`, the
underside of a 6.35 mm plate, and in a top view that surface faces away from the
camera and has **no edge of its own**. D5.3's NamedEdge fallback did what it is
for and reconstructed a region from the face's edges — which for a face with
area is the whole outline. So A's triangle landed on the plate's outline.

Datum C is `Boss1.side_0`, a flank that is genuinely edge-on from above and is
*drawn* as that same outline line.

Measured, before and after, from `_resolve_attachment` on the rendered sheet:

| datum | face | anchor before | anchor after |
|---|---|---|---|
| A | `Boss1.bottom` | (146.331, **225.800**) | (216.000, **74.825**) |
| B | `Boss1.side_3` | (292.200, 175.000) | unchanged |
| C | `Boss1.side_0` | (216.000, **225.800**) | unchanged |

**A and C anchored on the same drawn line**, differing only in x. Two datum
features identified on one line, on a sheet that renders clean, resolves every
symbol, and passes every assertion in `tests/test_drawing_bracket_gdt.py`.

`before-both-on-one-line.png` is that sheet. Both triangles sit on the top edge
of the outline.

## The fix, and why it is not a resolver change

Nothing was wrong with the resolver. The surface was being identified in a view
that cannot show it, which is an authoring question, and Y14.5 answers it: a
planar datum feature is identified on the **edge view** of its surface.

So the sheet gains a front view — third angle, below the top view, on the same
vertical centre — and datum A moves onto it. `Boss1.bottom` is the lower of that
strip's two horizontal lines, and 74.825 is exactly half the plate's thickness
below the view's centre at 78. `after-a-on-the-front-view.png` and
`after-front-view-detail.png`.

## The gain beyond correctness

`Boss1.bottom` **no longer needs the fallback at all**. In the front view it is
genuinely drawn, so its region comes from real projected polylines rather than
being reconstructed from edges. That is measured
(`test_a_no_longer_needs_the_edge_fallback_at_all`) and it is the argument for
the front view being the *right* view rather than merely a different one. B and
C still need the fallback and still exercise it.

## What the render caught that no assertion did

The defect itself, which is the point. Every existing test passed both before
and after: the sheet rendered with zero skips, all three symbols resolved, the
release gate behaved identically. The only way to see it was to rasterise the
sheet and notice two triangles on one line — the same lesson as the mirrored
arrowheads of round nine and the inverted V-groove of D5.9.

One thing this recipe did *not* repeat: the rasteriser is `cairosvg`, so the
picture is not a second implementation that can be wrong on its own. The first
attempt here was a hand-rolled parser and it drew an empty sheet, because the
view geometry is `<path d="M … L …">` inside a transformed `<g>` and the script
handled neither. Checking the SVG's own element vocabulary is what found that;
the plot would have read as "the drawing has no geometry".
