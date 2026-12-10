# Two shipped drawings had leader lines that were never drawn

**Found and fixed 2026-09-08** on `main` at `ed78b50`, by rendering all five
shipped sheets and looking at them — which nobody had done since the sheets
were written. Pictures are the emitted SVG rasterised by `cairosvg`.

---

## What was wrong

`_line_svg` emits a bare `<line>` with no stroke of its own; it draws only by
inheriting one from an enclosing `<g>`. Four annotations draw a leader through
`_emit_leader_svg`, and **two of them called it after closing their group**,
where the inherited stroke is SVG's default of `none`:

| annotation | leader emitted | drew? |
|---|---|---|
| datum feature symbol | inside `<g …stroke="black">` | yes |
| balloon | inside | yes |
| **weld symbol** | **after `</g>`** | **no** |
| **surface texture symbol** | **after `</g>`** | **no** |

Measured over the sheets that ship: `bracket` **1** undrawn line (its
surface-finish leader), `gusset_weldment` **2** (both weld arrows), the other
three 0.

**The arrowheads still drew** — a `<polygon>` carries its own `fill` — and that
is what let this survive. A weld symbol appeared as a floating reference line
with an arrowhead sitting on the joint and nothing joining the two:
`weld-arrows-before.png`. The surface texture symbol the same:
`surface-finish-before.png`, a tick floating above a lone arrowhead on the
plate corner.

That is not a fainter version of the right drawing. **AWS A2.4's arrow is what
says which joint the symbol applies to and which side is the arrow side** — the
thing `weld.py`'s own docstring calls "the one thing a reader must not get
wrong". `gusset_weldment` is the sheet added in PR #259 specifically to prove
weld symbols reach real output; both of its symbols pointed at nothing.

`weld-arrows-after.png` and `surface-finish-after.png` are the same regions
with the leaders inside their groups.

## Why nothing caught it

Every test passed, before and after. The sheets rendered with zero skips. The
*geometry* was right — `WeldGeometry.arrow` held the correct endpoints and
`tests/test_drawing_weld.py` asserted them. The element was in the file, at the
right coordinates. Nothing asked whether it **drew**.

Nor would a backend-parity test have differed: PDF, LaTeX and DXF each pass an
explicit width to their own line helper. **Only SVG inherits**, so only SVG
could have this bug — one backend disagreeing with three, with no comparison in
place to notice. That is `docs/STATUS.md` §4 item 26's shape exactly, one
annotation layer up.

## The guard

`tests/test_drawing_svg_leader_stroke.py`, and it is the *invariant* rather
than a per-symbol coordinate: **no `<line>` anywhere in an emitted sheet may
sit outside a group that sets a stroke.** Checked over the five shipped sheets,
and per-emitter for the two that were broken — kernel-free, by calling the
emitter with a collecting backend, because the defect is five lines of
formatting and a guard that needed OCC would not run in the tier most likely to
catch the next one. The detector has its own tests: a checker that reported
zero for everything would have made the sweep pass on the broken tree.

Mutation-checked: reverting the two emitter fixes fails exactly four tests —
`bracket`, `gusset_weldment`, and both emitters.

## The lesson, which is the same one again

The round-nine mirrored arrowheads, D5.9's inverted V-groove, this month's
datum A on a line it shared with datum C, and now this: **every one was found
by rasterising a released sheet and looking at it, and none by a test.** Green
means nothing asserted is failing. A sheet that renders is not a sheet that is
right, and the annotations most worth checking are the ones whose geometry is
already covered — because that coverage is what makes everyone stop looking.
