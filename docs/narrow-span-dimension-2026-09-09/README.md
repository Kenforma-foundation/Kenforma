# A dimension narrower than its own text, on three shipped sheets

**Found 2026-09-09 by the drawings seat, in a render.** Measured, not
fixed: the remedy is a reading of Y14.5 and is Andrew's, and the
measurement is here so the question can be answered without anyone
re-deriving it.

**Not a regression.** `LinearDimension` has placed text this way since
D2. What is new is that sheets with short spans now ship — the two
manifold sheets carry port depths of 2.540 mm, and `gusset_weldment` a
12.70 mm span — and nothing in the suite compares a dimension's text
against the line it belongs to.

## What it looks like

![sae_manifold's two port depths](sae-manifold-depths.png)

`sae_manifold.kendraw`, the section's two depth dimensions, SVG at 10×.
The `2.540 ±0.130` value runs vertically across the whole crop and
through the section view's own geometry; its two arrowheads, drawn
inward on a 2.540 mm span, meet and cross into a bowtie. The
`17.475 ±0.130` beside it overruns its extension lines at both ends.

## The measurement

The value text is `<span>.000 ±0.130` — 20 to 21 characters at
`DIM_TEXT_HEIGHT` 3.5 mm and the shared `FCF_CHAR_WIDTH_FACTOR` of 0.6,
so **25.2 to 27.3 mm wide whatever the span is**. A dimension is
overrun whenever its span is under about 27 mm.

| span (mm) | text (mm) | overruns by |
|---|---|---|
| 2.540 | 25.20 | **+22.66** |
| 9.931 | 25.20 | **+15.27** |
| 12.700 | 27.30 | **+14.60** |
| 22.225 | 27.30 | **+5.07** |
| 30.000 | 27.30 | −2.70 |
| 50.800 | 27.30 | −23.50 |

Narrowest linear dimension on each shipped sheet, measured through
`_view_point_to_sheet` on the rendered drawing:

| sheet | narrowest span | its text | |
|---|---|---|---|
| `sae_manifold` | 2.54 mm | 25.20 mm | **overruns** |
| `sae_manifold_section` | 2.54 mm | 25.20 mm | **overruns** |
| `gusset_weldment` | 12.70 mm | 27.30 mm | **overruns** |
| `bracket` | 38.10 mm | 27.30 mm | fits |
| `starfighter_wing` | 64.01 mm | 27.30 mm | fits |
| `coffee_mug` | 66.04 mm | 27.30 mm | fits |
| `bracket_gdt` | 38.10 mm | 27.30 mm | fits |

**Three of seven.** `starfighter_wing_detail`, added later the same day,
is not in the table and is not an omission: it carries no
`LinearDimension` at all — its one dimension is a `DiametralDimension`,
whose value hangs on a leader rather than between extension lines, so
there is no span for its text to overrun. Whether the same remedy
question applies to a *radial* callout crowded by its own circle is not
measured here.

An earlier pass of this same finding reported "no
shipped sheet hits it, the narrowest is 50.8 mm" — that was `bracket`'s
dimensions taken for all seven sheets', and it is corrected here rather
than left standing. The two sheets furthest over are the two newest.

## Why it is not fixed here

Y14.5 gives two remedies and does not make one of them mandatory: the
value may be placed **outside the extension lines with a leader**
(§1.7.2), and the arrowheads may be placed **outside the extension
lines pointing inward** (§1.7.6). Real drawings use each, and combine
them, by judgement about the space available.

Choosing between them changes what a released sheet looks like on three
sheets that have shipped, and this seat does not decide a reading of the
standard — the same disposition as the Y14.2 lettering-height question
in `docs/phase-d6-dxf-design.md` §8. What is decided here is nothing;
what is measured is above.

**The question for Andrew:** when a linear dimension's value is wider
than the span it measures, does the value go outside the extension lines
on a leader, do the arrowheads go outside pointing inward, or both — and
is the switch automatic at a measured width, or an author's explicit
choice on the annotation?

Either answer is a change to `_compute_geometry` in
`kenforma/drawing/annotation/dimension.py` and its four emitters, plus
the arrowhead placement the second remedy moves. Neither is large. Both
move three shipped sheets, which is why the answer comes first.
