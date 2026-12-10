# The REV line and the title block's top-row divider

**Measured 2026-09-08** on `main` at `c827dfb`, all four backends, and the
crops here are `drawings/starfighter_wing.kendraw` before and after the fix.
Companion to `docs/revision-block-2026-09-07/`, which found the overflow in
the same field and left this behind it.

---

## What was wrong

The title block's top row ends at a horizontal rule at block-local **y=37**.
The revision line has to sit above it. It did not agree with itself about
where:

| backend | reads it from | REV baseline | vs the y=37 rule |
|---|---|---|---|
| SVG | `title_block_y14_1.svg.template` | **36.0** | **1.0 mm below — struck through** |
| PDF | a literal in `backend/pdf.py` | 37.5 | 0.5 mm above |
| LaTeX | `TITLE_BLOCK_LABELS` | 37.5 | 0.5 mm above |
| DXF | `TITLE_BLOCK_LABELS` | 37.5 | 0.5 mm above |

The `drawing_number` row above it disagreed the same way — **40.5** in the
template against **41** everywhere else.

`git log -S"124, 37.5"` puts 37.5 in `backend/pdf.py` at `22b0d45`, Phase D3,
so the two readings have differed since the second backend existed. Neither
number was chosen: 0.5 mm is what was left over, and −1.0 mm is what the
template did with a cell that could not hold three rows.

**Why nothing caught it.** `test_drawing_backend_latex.py` pins PDF against
LaTeX, and `TestNotesWrapParity` pins all three against `NOTES_LINE_ROWS` —
but only for the note's three rows, which is exactly why that cell is right.
Every other row of the SVG template was compared to nothing.

## SVG, before and after

The divider crosses the glyphs at mid-cap height. 20 px/mm, chromium.

![SVG before](title-block-svg-before.png)

![SVG after](title-block-svg-after.png)

## PDF, before and after

Not struck — the finding the predecessor's note got wrong — but sitting on
the rule with no descender space.

![PDF before](title-block-pdf-before.png)

![PDF after](title-block-pdf-after.png)

## What the fix is

The cell spans y=37…50, 13 mm, and carries three rows: a 2.5 mm caption, a
4 mm number, a 2.5 mm revision line. At 45 / 41 / 37.5 it does not fit — with
the revision line lifted clear of the rule, the drawing number's descenders
reach **0.14 mm into** its cap height. So the row moved as a whole, and the
CUSTOMER cell beside it moved with it so the two captions stay on one line:

| row | was | is |
|---|---|---|
| `CUSTOMER` / `DRAWING NO.` caption | 45 | **46** |
| `customer` / `drawing_number` | 40.5 (SVG) / 41 | **42** |
| `revision` | 36 (SVG) / 37.5 | **38.5** |

38.5 is derived rather than typed — `REVISION_BASELINE_MM` is
`TITLE_BLOCK_TOP_ROW_DIVIDER_MM + REVISION_BASELINE_CLEARANCE_MM`, and the
clearance is 0.6 × the lettering height. `TITLE_BLOCK_LABELS`, `backend/pdf.py`
and the SVG template all end up on the same numbers.

## The tests that keep it

- `TestTheTemplateRowsAreTheSharedRows` parses the shipped template and
  compares **every** row to `TITLE_BLOCK_LABELS`. This is the comparison whose
  absence was the actual defect.
- `TestEveryRowStaysInsideItsCell` asserts the general rule: no row's ink
  crosses a rule or the block edge, and stacked rows keep ≥0.5 mm of ink gap.
  Nominal metrics (cap 0.72 em, descender 0.21 em), on the same argument
  `FCF_CHAR_WIDTH_FACTOR` is written down for — four backends have four sets of
  real metrics, and a layout that fitted by measurement would fit differently
  in each.
- `TestTheRevisionLineClearsTheDivider` asserts the clearance rule, that the
  constant matches the rule the dividers table draws, and that SVG and PDF
  actually put the line there.

## Whole block, after

![the top row after](title-block-after-whole.png)
