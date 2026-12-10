# Phase D6 — DXF export, design section

**Status:** design section, written before implementation so the questions in §5
can go to Andrew first. D6 item 3.

**As of:** 2026-09-07, against `main` at `b45ff54`.
**Decided already:** Andrew's Q2 in `docs/phase-d6-outline.md` §4 — **R12
polylines first**, dimensions exploded to lines and text. R2013 with layers,
blocks and true `DIMENSION` entities stays available later; nothing here
forecloses it.

Everything below was measured against **ezdxf 1.4.4** and the four shipped
sheets, not taken from the format documentation.

---

## 1. What R12 can carry

| Needed by the sheets | R12 | Note |
|---|---|---|
| straight edge | `LINE` | |
| projected edge run | `POLYLINE` (+ `close`) | `LWPOLYLINE` is R2000+ |
| circle, arc | `CIRCLE`, `ARC` | available — see §4 |
| arrowhead, filled triangle | `SOLID` | **3 or 4 points only**; anything else must be triangulated |
| annotation text | `TEXT` | rotation and `MIDDLE_CENTER` alignment both work |
| hidden and centre lines | `LTYPE` `HIDDEN` / `CENTER` | present after `ezdxf.new('R12', setup=True)` |
| layers | `LAYER` table | works |
| **line weight** | **no** | group 370 is R2000+ and is dropped on write |
| multi-line text | no | `MTEXT` is R2000+; wrap into several `TEXT` entities |
| spline, ellipse, hatch | no | all R2000+ |

**Line weight is the one that changes the code.** Y14.2 wants a visible outline
heavier than a dimension line, and R12 has no lineweight attribute. What
survives is `POLYLINE` constant width (groups 40/41, verified in the written
file). So every stroked element that needs a weight is a width-carrying
`POLYLINE`, not a `LINE` — a decision that has to be made once, at the
primitive layer, rather than discovered per annotation.

**Unicode is handled correctly and needs no workaround.** `doc.saveas` writes
`⌀⌖Ⓜ` as the R12 `\U+2300` escapes and passes `±°` through as CP1252 bytes; no
raw UTF-8 reaches the file. (Writing to a `StringIO` bypasses that encoder and
does emit raw UTF-8 — a trap, not a defect.) Whether a *receiving* CAD renders
those escapes depends on its font, which is §5 Q1.

## 2. Where it plugs in

The `Backend` ABC is already unconstrained about the document type
(`_backend_base.py` says so outright), so `DXFBackend` is one more entry in
`_BACKENDS` and six `render_*` methods.

The cost is not there. It is that **each of the 12 annotation classes carries
one render method per backend** — `render` (SVG), `render_pdf`, `render_latex`
— so DXF is a fourth. Measured, in lines of emission code per class:

| Shape | Classes | Lines per backend |
|---|---|---|
| thin — delegates to a shared `_emit_*_<backend>` | `Balloon`, both datum symbols, both frames, `PartsList`, radial, angular (8) | 3–11 |
| thick — emits primitives inline | `LinearDimension`, `OrdinateDimension`, `BaselineDimension`, `DetailCallout` (4) | 19–51 |

The geometry itself is already backend-independent: eight `compute_*_geometry`
functions return sheet-mm arithmetic, which is what makes the thin eight thin.
DXF inherits that for free. Summing the LaTeX column gives **167 lines of
emission across the twelve**, plus
a `_dxf_helpers.py` matching `_pdf_helpers.py` and `_latex_helpers.py`.

## 3. What a real sheet becomes

SVG element census over the four shipped drawings, which maps one-to-one onto
the R12 entity set above:

| Sheet | line | path | polygon | rect | text | dashed |
|---|---|---|---|---|---|---|
| `bracket` | 12 | 8 | 5 | 2 | 24 | 0 |
| `bracket_gdt` | 15 | 8 | 8 | 7 | 32 | 0 |
| `coffee_mug` | 8 | 23 | 2 | 2 | 22 | 1 |
| `starfighter_wing` | 20 | 51 | 11 | 5 | 31 | 2 |

Nothing here needs an entity R12 lacks.

## 4. The finding Andrew's answer does not cover

Q2 settled how **dimensions** are written: exploded to lines and text. It did
not settle **part geometry**, and that is where R12 is not the constraint — the
HLR seam is.

`HiddenLineData` carries five lists of **polylines and nothing else**. Curve
identity is discarded at projection, before any backend sees it. For SVG, PDF
and LaTeX that is invisible: a 32-gon at sheet scale looks like a circle.

Measured on `bracket.kendraw`, front view:

- every projected edge arrives as **33 points**, straight ones included — the
  plate's four sides are 33 collinear points where R12 wants one `LINE`;
- each **⌀9.525 mm hole** is a regular 32-gon inscribed in the true circle:
  vertices exactly on it (radial error 0.00000 mm), **chord sagitta
  0.02293 mm** everywhere between them.

That sheet dimensions the holes **⌀9.525 ±0.025**. The approximation is
**92% of the tolerance band**, and it is one-sided — an inscribed polygon is
undersize everywhere between vertices. A CAM package cutting to that geometry
spends nearly the whole tolerance before the machine moves, gets no G02/G03
arc, and cannot recognise a drill cycle.

This is not an argument against R12. R12 has `CIRCLE` and `ARC`. It is that the
information needed to emit them is thrown away upstream, and DXF is the first
consumer for which that matters.

> **Answered and built.** Andrew took option (3) below — carry curve identity
> through the HLR seam. `HiddenLineData`'s five lists now hold
> `ProjectedPolyline`, a `list` subclass whose points are unchanged and which
> carries a `ProjectedCurve` when HLR handed back an exact one. Measured on the
> shipped sheets: `bracket` and `bracket_gdt` recover four circles at
> r = 4.76250 exactly, `starfighter_wing` recovers seven arcs including the
> hinge boss in the two pieces PR #86 measured the panel splitting it into, and
> `coffee_mug`'s swept handle recovers `None` — HLR returns B-splines there and
> nothing is fitted to them, because a *wrong* circle in a DXF is a hole
> drilled in the wrong place. Adding it moved **no byte** of SVG or LaTeX
> output on any of the four sheets.
>
> Still not covered: `SectionView`'s cut-face outline (`section.py`) is
> assembled from 3D sample points rather than from HLR edges, so it carries no
> curve identity. A section's hatch boundary in DXF would still be polygonal.

## 5. Questions for Andrew

**Q1 — do the Y14.5 glyphs go out as Unicode escapes or ASCII?**
The PDF backend sets `ascii_glyphs = True` because its font cannot draw nine of
the fourteen characteristic symbols. R12 encodes them correctly, but a classic
SHX font on the receiving end has no glyph for U+2300 and will draw a box.
`release()` already refuses GD&T on any non-LaTeX backend, so a DXF of a GD&T
sheet is a draft by construction either way.
*Recommendation: `ascii_glyphs = True`, matching PDF.* `POS ⌀0.254 M | A | B M`
reads on any machine; a row of boxes does not.

**Q2 — arcs and circles: re-fit, carry through, or ship the polygon?**
Three options, cheapest first:
1. **ship the polygon** — zero work, and the 0.023 mm above goes to the vendor;
2. **re-fit in the DXF backend** — detect a closed polyline whose points lie on
   a common circle and emit `CIRCLE`; a heuristic, and heuristics on released
   geometry are how a wrong circle looks like a right one;
3. **carry curve type through the HLR seam** — `HiddenLineData` gains an arc
   category, which is honest and is a change to a structure four backends and
   every annotation anchor read.
*Recommendation: (3), as its own PR, sized separately.* But this is Andrew's
call, not a drawings-seat call, because (3) touches the projection contract.

**Andrew took (3).** Built; see the note in §4. Q1 (ASCII glyphs) and Q3
(draft-only until the curves are exact) were both agreed as recommended.

**Q1, refined by the render.** The Y14.5 characteristics and modifiers have
no DXF control code and do degrade to ASCII, as agreed. The three glyphs that
*do* have one — ⌀ ° ± — go out as `%%c %%d %%p` instead, which keeps their
meaning in any reader. The alternative, the `\U+2300` escape, is correct R12
and is drawn as literal text by a reader that does not decode it: measured on
ezdxf's own viewer, and the render is in `docs/dxf-backend-2026-09-07/`.

**Q3 — is a DXF releasable?**
`RELEASE_BACKEND` is `'latex'` and `release()` refuses GD&T elsewhere. Does DXF
sit alongside PDF as a draft-only format, or is it a *deliverable* — the thing
that actually goes to the vendor — with a gate of its own?
*Recommendation: draft-only for now*, and revisit once Q2 is answered; a
release gate over geometry with 0.023 mm of avoidable error would be a gate
guarding the wrong thing.

**Andrew agreed, and Q2 landing changed what "draft-only" means.** The gate is
**per sheet**: `release(backend='dxf')` refuses while any curve on the drawing
reached it as sampled points rather than as a `CIRCLE` or `ARC`. `bracket`
passes it; `coffee_mug`, whose swept handle HLR names a B-spline, does not.
`export` never refuses — a draft is what you look at while deciding.

A flat "no DXF is ever releasable" would also satisfy the words, and is one
condition away if that is what was meant.

## 6. Size

| Piece | Estimate |
|---|---|
| `ezdxf` dependency + `_BACKENDS` entry + `DXFBackend` six hooks | 0.5 day |
| `_dxf_helpers.py` primitive vocabulary | 0.5 day |
| 12 `render_dxf` methods | 1 day |
| Sweep coverage + a round-trip test that re-reads the file | 0.5 day |
| **Total** | **~2.5 days**, against the outline's ~2 |

Q2 option (3) is **not** in that figure and should be estimated on its own.

## 7. Deliberately out

Blocks, true `DIMENSION` entities, paper-space layouts, and R2013 — all
available later, none needed to answer "can the vendor read it".

## 8. What the four-backend render pass found — one number, two meanings

Added 2026-09-09, from rendering all five shipped sheets through the PDF and
DXF backends and looking at them. §4 recorded a finding Andrew's Q2 answer did
not cover; this is another of the same shape — something three backends agree
about, the fourth does not, and no test is positioned to notice.

**Lettering heights are shared constants.** `FCF_TEXT_HEIGHT_MM` (3.5),
`NOTES_TEXT_SIZE_MM` (2.5), `BALLOON_TEXT_HEIGHT_MM`, `WELD_TEXT_HEIGHT_MM`,
`DATUM_TEXT_HEIGHT_MM` — every one is handed to all four backends as the same
`size` argument. **Three of the four read it as a font em size. The fourth
reads it as a capital-letter height, and the fourth is DXF.**

- the SVG path writes `font-size="3.5"` — `gdt.py`, `dimension.py` and the
  rest emit it directly — which is an em.
- `pdf.py` calls reportlab's `setFont(..., 3.5)` on a canvas already scaled to
  mm, so 3.5 is an em too. Rendered through `pypdfium2` and measured on the
  ink of flat-topped capitals, a 3.5 mm feature control frame letters
  **2.558 mm** — 0.731 of the nominal, DejaVu Sans's cap-height ratio.
  (`_pdf_helpers` registers DejaVu where it is installed and falls back to
  Helvetica, whose ratio is 0.718. The ratio moves with the font; the
  disagreement does not.)
- `_dxf_helpers.dxf_draw_text` puts it in `TEXT` group 40, which R12 defines
  as the height of a capital letter. ezdxf normalises to exactly that
  (`make_font('txt', 1.0)` reports `FontMeasurements(cap_height=1.0)`), so the
  same frame letters **3.50 mm**.

**1.37× apart on one nominal.** Neither number is eyeballed: the first is
measured off a rendered page, the second is what ezdxf reports for the style
the file declares. And on a box with DejaVu installed the two paths draw the
*same face* — ezdxf substitutes it for `txt` as well — so 1.37 is uniform to
two decimals across every string on every sheet rather than font noise. The
only difference is that one path is asked for an em of 3.5 and the other for a
capital of 3.5.

### It is not cosmetic

Compartment and cell widths are budgeted by `FCF_CHAR_WIDTH_FACTOR = 0.6` —
one constant that the FCF's `_cell_width`, the parts list, the balloons, the
revision block's `REVISION_CELL_CHARS` and the title block's `NOTES` wrap all
consume. Measured against every `TEXT` entity the backend writes on the
shipped sheets, using ezdxf's own metric for the `Standard` style the file
declares:

| sheet | `TEXT` entities | wider than the budget allots | worst |
|---|---|---|---|
| `bracket` | 24 | **24** | 1.78× |
| `bracket_gdt` | 31 | **31** | 1.78× |
| `coffee_mug` | 21 | **21** | 1.78× |
| `gusset_weldment` | 28 | **28** | 1.89× |
| `starfighter_wing` | 39 | **39** | 1.78× |
| `sae_manifold` † | 27 | **26** | 1.78× |
| `sae_manifold_section` † | 24 | **24** | 1.78× |
| `starfighter_wing_detail` ‡ | 23 | **23** | 1.78× |

*† Re-measured 2026-09-09 by the same method, after both manifold sheets
shipped (#375, #384, #389, #412). **The five rows above them reproduce to the
digit**, including the four overrun figures below — this table is confirmed
current, not refreshed because it had drifted.*

*‡ Added when the wing's detail sheet shipped later the same day (#450). It is
the first row here whose sheet did not exist when the ratio was first measured,
and it lands on the same 1.78× — which is the point: the ratio is a property of
the shared width estimate against the DXF font, not of any sheet's content.*

Every string on every sheet but one. The exception is worth naming because it
is the only evidence in this table of what the 0.6 factor is *for*:
`sae_manifold`'s `file.` — five characters, two of them a period and a narrow
`l` — comes out 6.313 mm against a 7.500 mm budget. The estimate is an average
over a whole alphabet, and a short string of narrow glyphs is the one case it
over-allots. Every string long enough to reach a cell edge is over.

What that looks like, rasterised through ezdxf's
own `drawing` add-on and compared against the same sheet through `pypdfium2`:

- the `NOTES` cell's first line crosses the title block's right rule on **six
  of the eight sheets** — by 9.87 mm on `bracket` and `bracket_gdt`, 4.90 mm on
  `starfighter_wing`, 4.55 mm on `coffee_mug`, **3.37 mm on `sae_manifold`**
  and **3.73 mm on `starfighter_wing_detail`** (whose second note line crosses
  too, by 1.87 mm); `gusset_weldment`'s and `sae_manifold_section`'s shorter
  notes fit, by 3.02 mm and 0.98 mm. The count was five of seven when this was
  written and the eighth sheet joined the overrunning side, which is the
  direction it will keep going: the cell holds 34 characters by the estimate
  and rather fewer in fact, so any note written to the estimate overruns. The revision line crosses the same rule on
  three — and note when re-measuring that the revision field **shares the NOTES
  column** (`title_block.py` puts both at x=124), so a probe that selects note
  lines by x alone picks it up too and reports `gusset_weldment` overrunning by
  0.14 mm when its notes in fact clear the rule. That is the revision line, not
  a note;
- `bracket`'s `114.300 ±0.130` and `38.100 ±0.130` **overlap by 7.67 mm**.
  Drawn at the same nominal with the PDF backend's metric they clear each
  other by 14.65 mm, which is what the layout intended;
- feature control frame text crosses its own compartment dividers on both
  sheets that carry a frame: `POS` and `D0.100(M)` on `bracket_gdt`, `POS` and
  `D0.254(M)` on `starfighter_wing`;
- `starfighter_wing`'s revision block puts `Andrew Duggleby` 6.05 mm past the
  block's right edge, through the `APPROVED` column rule on the way.

None of it is visible in SVG, PDF or LaTeX, and no test sees it: every
backend's geometry is self-consistent, and the text that overruns is text the
suite never measures against the frame beside it.

### Which side is wrong is a reading of Y14.2, not an engineering call

The width budget is calibrated to the *em* reading. Measured: the 0.6 factor
puts `REV DRAFT: GD&T NOT TYPESET` at 40.50 mm and the PDF backend's own font
at em size puts it at 40.92 mm — 1% apart, against 56.14 mm for the same
string as DXF writes it. Three backends and the width estimate agree with each
other.

The **layout** constants do not agree with them. `FCF_ROW_HEIGHT_MM` is
`FCF_TEXT_HEIGHT_MM + 2 * FCF_CELL_PADDING_MM`, and the padding constant's own
comment reads "1.5 mm either side of 3.5 mm text" — 3.5 mm of letter with
1.5 mm clear, which is cap-height language. `NOTES_TEXT_SIZE_MM`'s comment
says "Y14.2 puts the floor for this class of field at 2.5 mm". Lettering
standards mean capital-letter height by *letter height*. Under that reading
the SVG, PDF and LaTeX sheets letter their notes at **1.83 mm against a
2.5 mm floor**, and DXF is the only backend that meets it.

So the honest statement is not "DXF draws too big". It is that this package
**writes cap height in its constants, renders em size in three backends, and
budgets widths for em** — and the one backend that renders what the constants
say is the one whose text runs over the lines.

**The question for Andrew, and it needs the standard open — the same shape as
the Y14.36M field-placement one:** is Y14.2's 2.5 mm minimum a capital-letter
height?

- **If it is**, three backends letter under the floor. The fix divides the
  nominal by the rendering font's cap-height ratio in the SVG, PDF and LaTeX
  text paths — about 1.37× — and re-derives `FCF_CHAR_WIDTH_FACTOR` against
  capitals rather than ems. Every cell on every sheet gets wider; DXF needs no
  change at all.
- **If it is not** — the nominal is an em size and the constants' comments are
  loose — the fix is one line. `dxf_draw_text` writes
  `height=size * cap_ratio` rather than `height=size`, and only DXF output
  moves.

Each is a one-place change and neither is hard. **Choosing between them is a
reading of the standard**, it changes every sheet a vendor cuts from, and
guessing it would bake a wrong lettering height into the one format that goes
to a machine. Recorded here rather than guessed. Nothing in D6 or D7 is
blocked on the answer; the sheets render and export today.

### How it was found, and how to find the next one

Each sheet was exported to PDF and to DXF and rasterised with **that format's
own renderer** — `pypdfium2` for PDF, `ezdxf.addons.drawing` with the
matplotlib backend for DXF — never a hand-written parser. That rule is not
fussiness: this seat's own notes record a hand-written SVG reader drawing arcs
as their complement and then a whole sheet as blank. Export skips were zero on
all five sheets in both formats.

`scripts/render_sheets.py` (PR #324) did this for SVG; the PDF and DXF paths
are folded into it now, so `--backend all` is the pass this section came from,
in one command instead of a scratch script.

Making the DXF half of that work turned up two traps worth naming, because
each produces a *plausible* picture rather than an error and neither raises.
**Colour:** ezdxf's modelspace background is dark and it derives the ink
colour from the background, so the sheet arrives as white ink on navy — and
`set_colors` on the render context is discarded, because `draw_layout`
re-reads the layout's own properties. Hiding the axes frame to tidy that up
then removes the only dark thing on the page and leaves white ink on white
paper. **Extent:** matplotlib fits its axes to the ink, which is a fine
picture of the drawing and the wrong picture of the *sheet* — `bracket`'s ink
lands at x[82,1717] of an 1800 px image rather than spanning it, so `--zoom`
over the same millimetres would select a different region than it does in SVG
and PDF, which is the one thing a backend comparison cannot survive.

Both are pinned in `tests/test_render_sheets_script.py`, on the measurements
that separate them rather than on the image size: mean luminance is 43 when
the colours are wrong and 252 when they are right, and `set_size_inches`
forces the raster's size whether or not the axes are pinned, so comparing
sizes would pass on the bug.

`tests/test_drawing_lettering_height.py` pins the disagreement in the meantime.
The comparison is a **strict** xfail, so the day either side moves it fails
saying so rather than passing quietly; the PDF half of it renders and measures
ink, because reportlab's TTF face reports `capHeight` as the *ascender*
(759.77 for DejaVu Sans, whose capitals are 729) and a metric lookup there
would be wrong by 4%.
