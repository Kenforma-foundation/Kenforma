# The DXF backend — two renders, and what looking at them caught

Both PNGs are the written `.dxf` read back and drawn by ezdxf's own
viewer, not the SVG of the same sheet. What is in the picture is what a
consumer gets.

## `bracket-r12.png`, `starfighter-wing-r12.png`

The measurement the phase turned on, read back out of the file:

| | before | after |
|---|---|---|
| a ⌀9.525 hole | 33-vertex POLYLINE, 0.02293 mm chord sagitta | `CIRCLE`, r = 4.762500, sagitta 0 |
| a straight plate edge | 33 collinear vertices | 2 |
| the whole bracket sheet | ~300 polyline vertices | **40** |

The wing's hinge boss comes out as `ARC` entities in the pieces the
panel splits it into. The mug's swept handle stays a polyline, because
HLR names it a B-spline and nothing is fitted to what it cannot name.

The wing also carries its revision block, upper right. `RevisionBlock`
merged (#141) after this branch cut, so it arrived here with no
`render_dxf` and the sheet came back with an annotation skipped — caught
by `test_every_annotation_class_can_draw_to_dxf`, which counts the
renderers from the source rather than from what a shipped sheet happens
to use. That is what the test is for.

## What looking caught

**The straight edges.** The first version emitted every non-curve
polyline through all 33 of its samples, and a comment in it said going
through the curve identity "would gain nothing but a branch". That was
wrong by 31 vertices per edge, and only visible by counting what
actually landed in the file. The design section had already measured
it; the code had not acted on it.

**The Unicode escape.** The first render drew `4× \U+23009.525 ±0.025`
as literal text. The file was *correct* — `\U+2300` is the sanctioned
R12 encoding and `decode_dxf_unicode` recovers ⌀ from it — but ezdxf's
own viewer does not decode it, which is what a naive reader does. So
the three glyphs DXF has had a native control code for since R12 now
use it: ⌀ ° ± go out as `%%c %%d %%p`, and no escape survives in the
file at all. That is Andrew's Q1 answered one better rather than
differently: the Y14.5 characteristics and modifiers have no control
code and still degrade to ASCII, so a frame reads `POS ⌀0.254(M)|A|B(M)`.

A false alarm worth recording too: the bracket's note reads
`4 x ⌀.375 holes`, and the missing leading zero looked like an encoding
bug eating a digit. It is the author's text — ASME writes inch values
under one without a leading zero — and a round-trip test through
`decode_dxf_unicode` showed the escape reads exactly four hex digits and
loses nothing. Checked before it was written up.
