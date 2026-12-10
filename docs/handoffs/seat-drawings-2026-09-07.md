# Handoff — seat 3, drawings and standards

**Written:** 2026-09-07, at the end of round eight, per `docs/team-plan.md` §7.
**Rolling between:** D5.5 and D5.6. The next session starts the TikZ work.
**Read first:** your §2 charter, `docs/phase-d5-gdt-design.md` (the whole thing — it is the spec), then this.

---

## 1. Where the work stands

### Merged

| slice | PR | what it is |
|---|---|---|
| D5.0 | #31 | the design doc |
| D5.2 | #39 | the Y14.5 entity model — `Characteristic`, `Modifier`, `ToleranceZone`, `DatumReference`, `FeatureControlFrame`, `CompositeFrame` |
| D5.3 | #46 | `ViewFace` + `view.face()`, frame anchoring, SVG frame rendering |
| D5.1 | #51 | `geometry/datum.py`, `NamedFace.as_datum`, `Part.datums` |

D5.1 landed *after* D5.2 and D5.3, out of the §8 order. D5.2 and D5.3 were written around its absence and the seams are tested; see §2.3.

### Open, on `seat/drawings`, awaiting the lead

**PR #56** carries four commits. It started as D5.4 alone; D5.5, D5.8 and the runner change stacked onto it because a seat has one branch and one branch can carry one PR. Each is a separate, self-describing commit:

- **D5.4** — `DatumFeatureSymbol`, `DatumTarget`, SVG rendering of both.
- **D5.5** — PDF rendering of frames and symbols, the draft marking, `Drawing.release()`.
- **D5.8** — `drawings/bracket_gdt.kendraw`, and the bracket's datums declared in `examples/bracket.kenforma`.
- **runner** — `draw_drawing()` and `DrawResult.drawing`, for the UI seat's preview pane.

If the lead merges #56 as one commit, all four land together. Nothing in the tree half-built: every commit is green on both suites on its own.

### Designed, not started

**D5.6** (the TikZ symbol library) and **D5.7** (`LaTeXBackend`). Both fully specified in the design doc — §8's table, D5-8 and D5-9. This is what you are picking up. §4 below is the part of it that is not written down anywhere else.

---

## 2. What I know that the docs do not

### 2.1 The anchor problem is the spine of this phase, and it has bitten four times

A face that is **parallel to the view's look direction** projects to a line, and a **back-facing** one projects to nothing. Neither gets an entry in the HLR `face_to_polylines` map. That single fact has cost this project annotations four separate times:

1. **PR #16** — four bracket auto-dim intents anchored on edge-on faces, silently skipped.
2. **PR #23** — `NamedFace.edges` returned `[]` for *every face on every real part*, because `propagate_all` discarded the registry's `_part` back-reference. The D3 feature was dead in production and no test noticed, because every test built its registry by hand.
3. **PR #29** — `coffee_mug.kendraw` shipped for months with its only dimension missing: `Handle.bottom` is the handle extrude's inner cap, consumed by the union with the mug body, absent from the B-rep entirely. No view could ever have resolved it.
4. **D5.3** — `ViewFace` would have inherited all of it.

**The fix, and the thing to keep:** `OrthographicView._resolve_face_region` tries `face_to_polylines` first and falls back to projecting the face's `NamedEdge`s straight from 3D — no visibility lookup at all. `FaceRegion.source` records which path answered (`'polylines'` / `'edges'`), and it is on the result rather than hidden inside the resolver *because tests need to assert it*.

**Do not remove that field to tidy the API.** It is what lets `test_drawing_bracket_gdt.py` prove that all three of the bracket's datum faces still need the fallback. When you add the TikZ backend, the anchor layer is already done — you consume `FrameGeometry`, not faces — but if you ever add a new *anchor type*, treat it as guilty until tested against an edge-on face and a back-facing one. That instruction is in the design doc's risk table; the four incidents above are why it is phrased that strongly.

### 2.2 Placement is computed once and formatted N times, and that is load-bearing

`compute_frame_geometry`, `compute_datum_symbol_geometry` and `compute_datum_target_geometry` are **pure arithmetic in sheet mm**. They take an annotation and an origin and return boxes, cell positions and text points. The SVG and PDF emitters make no placement decisions at all.

This is what makes the design doc's §9 risk — "TikZ output diverges from SVG placement" — a test rather than a hope. `tests/test_drawing_gdt_pdf.py::TestPlacementParity` already checks SVG against PDF.

**When you write the TikZ backend, consume the same functions.** If you find yourself computing a coordinate inside `latex.py`, stop: that is the drift the parity test exists to catch, and the test will not catch it if the third backend never goes through the shared path. Extend `TestPlacementParity` to three backends as part of D5.7, not after it.

One wrinkle to expect: SVG and PDF frames legitimately differ in *width*, because the box is sized from the text and the two use different text forms. What must match is the **centre** they are placed on and the **leader tip**. That is exactly how the existing parity test is written.

### 2.3 D5.1 landed late, so two checks were built to stand down and then switch on

D5.2 and D5.3 shipped before `Part.datums` existed. Rather than guess, both datum checks read the table *if a part offers one* and do nothing if none does:

- `gdt._declared_datum_letters(drawing)` returns `None` for "no part in this drawing can answer".
- `datum_symbol._check_letter_agrees_with_the_part` short-circuits on that `None`.

**This is still live behaviour, not dead scaffolding.** A drawing built against a stub part — which is most pure-Python tests — gets no datum checking. That is deliberate and tested. Do not "clean it up" by making the check unconditional; you will break every test that uses a mock part, and more importantly you will make a drawing of a datum-free part unrenderable.

When D5.1 finally landed it turned the checks on, and **two of my own D5.3 OCC tests started failing — correctly.** They cited datums A/B/C against a part declaring none. The fix was in the fixture (declare the frame), not the assertion. If you see that shape of failure again, check which side is wrong before touching the assertion.

### 2.4 The font measurement, and why D5-8 is right

This is the most useful thing I learned this round and it is not in the design doc.

`kenforma/drawing/annotation/_pdf_helpers.py` registers **DejaVu Sans** when it can find it, specifically so ⌀, ° and ± render in PDF. They do. That is why `PDFBackend.name` is `'svg'` — it is a *glyph-registry key*, not the backend's identity, and it points dimensions at the Unicode prefixes the font can draw. Do not "fix" that to `'pdf'`; `tests/test_drawing_backend_pdf.py::TestBackendName` pins it and explains why.

The Y14.5 glyphs are a different story. **DejaVu's notdef width is 6.00 at 10 pt**, and at exactly that width sit:

> ⌖ position · Ⓜ MMC · Ⓛ LMC · ⌭ cylindricity · ⌰ total runout · ⌯ symmetry · ⌒ profile of a line · ⌓ profile of a surface · ⏤ straightness

Nine of the fourteen characteristics and **both** material modifiers. Half a frame would render as boxes; on a machine that falls back to Helvetica, all fourteen would.

So `PDFBackend.ascii_glyphs = True`, and PDF draws `|POS|D0.100(M)|A|B(M)|C|`. **This is also the direct evidence for D5-8** — the decision that TikZ constructs the 14 symbols from primitives rather than loading a symbol font. The spike concluded it; this measures it. If anyone asks you to justify building glyphs by hand in D5.6, this is the answer.

`tests/test_drawing_gdt_pdf.py::TestTheFontCannotDrawTheGlyphs` derives the notdef sentinel from a CJK ideograph's width rather than hard-coding 6.00, so it stays honest on a machine with a different font, and its failure message says what to re-check if coverage ever changes.

### 2.5 Dead ends and things deliberately not done

- **`FCF_MIN_CELL_WIDTH_MM` started at 5.0 and did nothing.** A one-character cell already measures 5.1 mm. I set it to `FCF_ROW_HEIGHT_MM` (6.5) so "no compartment is narrower than it is tall" — a real drafting rule, and now the constant actually fires, on exactly the datum-letter cell. A test pins that it is the only cell that reaches the floor.
- **`DatumTarget(area=0)` is refused rather than treated as a point target.** A point target is expressed by *omitting* the area, the way Y14.5 expresses RFS by omitting a modifier. Two spellings of one thing is how drawings start disagreeing with themselves.
- **A `CompositeFrame` has one `pos`, delegating to its upper segment.** It is one box. I found this the direct way — the anchoring pass reads `frame.pos` for every frame kind and `CompositeFrame` did not have one.
- **A datum symbol with only a `pos` and no `applies_to` is refused**, unlike a frame, which may float. A datum is established by a feature; a floating triangle establishes nothing.
- **Six copies of the view-local→sheet transform exist.** D5.3 moved the real one onto `OrthographicView.to_sheet` and converted one caller (`dimension._view_point_to_sheet`). The other five are untouched on purpose — de-duplicating them is a separate change that would widen a GD&T PR into every annotation module. It is a genuine, safe cleanup for a quiet round.
- **`Backend.render` guards `render_annotation` but not `render_view` or `render_title_block`.** A view whose HLR fails still kills the whole render, on both backends. I have flagged this every round since D4 and never actioned it, because it is not GD&T work and widening a PR into it is exactly what the rules say not to do. It is real, it is small, and it belongs to whoever has a spare slice.

---

## 3. Open questions, and who owns each

| # | question | owner | state |
|---|---|---|---|
| 1 | **No propagator emits `FaceStatus.SPLIT`.** `_propagation.py` says so in as many words. So `DatumFaceSplitError` is tested against the status directly and cannot fire in production yet. When split propagation lands, a datum on a splitting face starts raising — intended, Andrew-confirmed, but a user-visible behaviour change that belongs in that release note. `part.clear_datum(letter)` is the way out. | **kernel seat** | design doc §11.4; raised in PR #51's body |
| 2 | Surface-callout default offset, 18 mm right / 12 mm up | **Andrew — answered.** Keep it. | design doc §11.2; now settled, kept as one named constant `FCF_LEADER_DEFAULT_OFFSET_MM` |
| 3 | `latex` pytest marker | **QA — done**, PR #55. Use that name, and `tests/_latex.py::require_latex()` | ready for D5.6 |
| 4 | TeX Live on the laptop runner | **Andrew — done**, installed 2026-09-06 | the D5.6 smoke test can run there |
| 5 | The unguarded `render_view` / `render_title_block` above | unowned | see §2.5 |

Nothing is blocking D5.6.

---

## 4. First three things I would do next

**1. Confirm the pickup with something small.** Read your charter, this note, `docs/phase-d5-gdt-design.md` and `docs/STATUS.md`. Then check `spikes/drawings/tikz_y14_5_spike.tex` — it is validated and it renders, and D5-8 rests on two findings in it that you should see with your own eyes before building on them:

   - **Nested `tikzpicture` environments inside frame cells fail on the TeX font stack.** That is why the library is a flat set of *at-position* macros — `\symPositionAt{x}{y}`, `\fcfAt`, `\datumAt` — each drawing into the current scope at a given coordinate, rather than composable pictures.
   - **The 14 symbols are drawn from primitives** (circle plus cross for position, circle plus slash for diameter), which removes any Y14.5 symbol-font licensing question. §2.4 above is the measured argument that this was the right call.

   That shape is not incidental: it matches how the pipeline already thinks. The layout pass computes positions, then asks the backend to draw *there*.

**2. D5.6 — `_tikz_y14_5.tex`, promoted from the spike.** Ship it as package data that generated documents `\input`, so a regenerated drawing does not carry 300 lines of macro preamble. Golden-file tests per macro against a checked-in fixture; those need no TeX at all. One `latexmk` smoke test marked `latex`, guarded by `tests/_latex.py::require_latex()`, which skips cleanly where TeX is absent and runs on Andrew's laptop.

**3. D5.7 — `LaTeXBackend` behind the `Backend` ABC.** Six hooks, and it inherits `Backend.render`'s per-annotation guard, `self.skipped` and `strict` for free — do not reimplement any of that. `note_skipped_annotation` writes `% skipped <Type>: <reason>`, the direct analogue of SVG's comment, so QA's sweep watches the third backend through the same two channels. Register `'latex'` in `backend/__init__.py::_BACKENDS`; `document.RELEASE_BACKEND` is already `'latex'` and `Drawing.release()` already refuses everything else, so the gate closes the moment the backend exists.

   Two things to carry in as you go: extend `TestPlacementParity` to three backends (§2.2), and add `'latex'` to `test_drawings_sweep.py::BACKENDS` — its comment already says TikZ joins the list when it lands, and `bracket_gdt.kendraw` is waiting there as the drawing that exercises the whole vocabulary.

Then D5.9 closes the phase.

---

## 5. Orientation

**Files this seat owns:** `kenforma/drawing/annotation/`, `backend/`, `layout/`, `document.py`, `sheet.py`, `autodim/` (except `_polish.py`), `drawings/*.kendraw`, and their tests.

**Files this seat touched outside that, all disclosed in PR bodies:** `kenforma/drawing/view/orthographic.py` (`ViewFace`, `to_sheet`), `kenforma/drawing/_runner.py` (`draw_drawing`), `kenforma/geometry/datum.py` + `face.py` + `__init__.py` and `kenforma/part/__init__.py` (D5.1, routed here by the lead), `examples/bracket.kenforma` (the bracket's datums), `tests/test_drawings_sweep.py` (the shipped-drawing count).

**The load-bearing tests, and what breaks if you change them:**

- `test_drawing_annotation_gdt_occ.py` and `test_drawing_bracket_gdt.py` — the edge-on and back-facing anchors on real geometry. If these go green after you delete the fallback, the fallback was not what they were testing.
- `test_drawing_gdt_pdf.py::TestPlacementParity` — three backends must agree. Extend it, do not weaken it.
- `test_drawing_gdt_pdf.py::TestTheFontCannotDrawTheGlyphs` — the measurement behind `ascii_glyphs` and behind D5-8.
- `test_drawings_sweep.py` — QA's, not this seat's. It fails if any shipped drawing drops an annotation on any backend. It is the reason three separate silent-loss bugs were found rather than shipped.

**Suite as of this handoff:** OCC 4442 passed / 33 skipped, pure-Python 3855 passed / 146 skipped, `ruff check .` clean. Both run with `QT_QPA_PLATFORM=offscreen`. The sandbox OCC environment is Miniforge at `~/mf/envs/occ/bin/python` (pythonocc-core 7.9.3, python 3.12); it is not committed and each session builds its own.
