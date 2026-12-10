# Revision block — renders, and one finding

D6 item 5. Two PNGs, committed so Andrew can look rather than read a
description of a picture.

## `starfighter-wing-rev-a.png`

`drawings/starfighter_wing.kendraw` with the revision block it now
carries. Upper right per Y14.35, right edge aligned with the title
block's, header plus one row: `A | Initial release | 2026-09-07 |
Andrew Duggleby`.

The block is anchored at its **top-left**, which is the one place this
differs from every other block on the sheet. A revision block gains a
row each time the drawing is revised; anchored at the top, revision B's
sheet is revision A's sheet plus a line, and the diff of the two shows
the change. Anchored at the bottom, every row already drawn moves up
6 mm and the diff is the whole block.

## `title-block-rev-cell-overflow.png` — the finding, and it predates D6

The title block's REV cell **cannot hold the D5 draft marking.** In the
crop, `REV A — DRAFT — GD&T NOT RELEASE-TYPESET` runs through the cell
border and off the right edge of the sheet.

Measured rather than eyeballed. The `{{revision}}` text starts at x=124
in the 180 mm block and stops 4 mm short of the edge, so it has 52 mm at
2.5 mm lettering — **34 characters** by the same deterministic estimate
the NOTES cell wraps with:

| String | Characters | Fits in 34 |
|---|---|---|
| `REV A` | 5 | yes |
| `REV ` + `DRAFT — GD&T NOT RELEASE-TYPESET` | **36** | **no — by two** |
| `REV A — DRAFT — GD&T NOT RELEASE-TYPESET` | **40** | no |

**The 36 is pre-existing.** The marking has overflowed since D5 shipped
it, by two characters, on every GD&T sheet rendered through SVG or PDF —
which is why nobody caught it. The crop is from a render made while
combining the letter with the marking, which is the 40; that combination
was **tried and reverted** on discovering this, so nothing in this PR
makes the overflow worse. The letter is not lost by the revert: a sheet
with a `RevisionBlock` carries it in the upper right, which is where
Y14.35 puts it anyway.

Not fixed here, because the fix is a choice and two of the three options
change something D5 owns:

1. **elide the slot** to 34 characters, as the parts list and NOTES cell
   already do — cheap, and it truncates the one message a reader must
   not miss;
2. **shorten `DRAFT_GDT_MARKING`** — `DRAFT — GD&T NOT TYPESET` is 24
   and leaves room for a letter, but the wording came from the D5 design
   doc §6 and Andrew confirmed the refusal it belongs to;
3. **give the marking its own slot** with room, and leave REV to the
   letter — the most correct and the largest, since it touches the
   template.

Recommendation is (2), and it is Andrew's wording to change, so it goes
to him rather than being changed under him.

---

## `title-block-rev-cell-fixed.png` — Andrew took option 2

`DRAFT_GDT_MARKING` is now **`DRAFT: GD&T NOT TYPESET`**, 23 characters.
`RELEASE-` goes because `TYPESET` alone already says it, and the colon
replaces an em-dash so the combined form does not read
`A — DRAFT — GD&T NOT TYPESET` with two of them.

The letter is no longer dropped to make room. `starfighter_wing`, at
revision A, now reads `REV A — DRAFT: GD&T NOT TYPESET`; `bracket_gdt`,
unrevised, reads `REV DRAFT: GD&T NOT TYPESET`. Both render clean
through all four backends with no warnings and no skips.

Measured in a browser against the SVG's real font rather than by the
character estimate, because the estimate is what got this wrong once:

| | chars | rendered | in a 52 mm cell |
|---|---|---|---|
| old, no letter | 36 | 55.22 mm | **over by 3.22 mm** |
| old, with a letter | 40 | 60.50 mm | **over by 8.50 mm** |
| new, no letter | 27 | 40.10 mm | fits |
| new, with `A` | 31 | 45.38 mm | fits |
| new, with `AA` | 32 | 47.04 mm | fits |

**The estimate is optimistic by about 5%.** The real average advance at
2.5 mm is 1.583 mm — a factor of 0.633 where `FCF_CHAR_WIDTH_FACTOR`
assumes 0.600 — so the cell holds about 32 average characters, not the
34 the constant computes. The new worst case is 32 characters, which
passes the count and passes the measurement with 5 mm to spare, so the
two agree here; near the boundary they would not. The constant stays as
it is because being the *same* estimate in four backends is what it is
for, and it is documented as an estimate. Worth knowing before anyone
spends the last two characters.

## A second thing the same crop shows, not fixed here

**The REV line is struck through by the divider at y=37.** The template
puts the field's baseline at block-local y=36 and its 2.5 mm body runs
to 38.5, so the horizontal divider crosses the glyphs. It is in the
before crop too — it was just harder to notice behind a string that was
also running off the sheet.

Not fixed with the wording, because it is a different defect with a
different fix: moving the baseline up clears the divider and closes on
the DRAWING NO. line at y=41, so it is a title-block layout change
across four backends rather than a constant. Raised rather than
absorbed.
