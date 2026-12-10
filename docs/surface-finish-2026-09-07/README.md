# Surface texture symbols — the renders, and what looking at them caught

ASME Y14.36M, on the D5.2–D5.5 pattern. Two PNGs, committed so Andrew
can look rather than read a description of a picture.

## `the-three-kinds.png`

Left to right: `ANY` (the bare tick, any production method), `REMOVE`
(the bar closing the vee into an equilateral triangle — material
removal required), `NO_REMOVE` (a circle tangent to both legs — removal
prohibited), then one with the extension line out carrying
`0.8 GROUND` above and a lay symbol below, then one with a machining
allowance to the left of the vee.

The kind is required rather than defaulted, and that is the one design
decision here worth arguing about. `NO_REMOVE` on a face somebody then
machines is scrap; `REMOVE` on a face meant to stay as cast is a part
that costs more than it should. Neither is a typographic error.

## `bracket-1p6-ra.png`

`drawings/bracket.kendraw` now carries `1.6` Ra with removal required,
on the plate's machined face. It renders through all four backends with
no warnings and no skips, so the sweep covers it.

## Two things the render caught

**The lay symbol was a notdef box.** `⊥` has no glyph in the PDF
backend's font — the same measured gap that made `ascii_glyphs` exist —
and none in a DXF reader's SHX font. It was being passed through as
author text without going near the degradation machinery. There is now
a `LAY_ASCII` table and the backend is asked, exactly as `gdt.py` asks
it: on a backend that cannot draw it, `⊥` prints `PERP`. Spelled out
rather than a near-miss like `T`, because a wrong symbol on a shop
drawing is worse than a spelled-out one.

**The leader ran diagonally across the whole plate.** The first version
of the callout on `bracket.kendraw` gave the symbol an explicit
`pos=(300, 250)`, and `Boss1.top` is the whole plate face, so its attach
point is the plate's centre — a leader from one corner to the middle,
crossing every other line on the sheet. The same failure the wing's span
dimension had, and visible the same way. The sheet now takes the default
offset, which is 14 mm from the attach point.

**And the leader had no arrowhead** in the first version, unlike a datum
symbol's. It now goes through the same per-backend leader helpers the
datum symbols use, so there is one arrowhead implementation rather than
two that could disagree.

## What is not claimed

Where the roughness value, process and lay sit relative to the extension
line is a **layout choice**, not a standards claim. The seat has not
checked the exact field positions against the text of Y14.36M and says
so — the same disclosure `parts_list.py` makes about its row order. The
*symbol* is checked: three kinds, 60° legs, the long one twice the
short, the bar closing an equilateral triangle, the circle tangent to
both legs.
