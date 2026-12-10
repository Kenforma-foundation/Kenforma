# Phase D5 — GD&T and the LaTeX/TikZ release backend

**Author:** Drawings seat (seat 3), for Andrew's review
**Status:** Approved and **implemented**. Andrew answered all six open questions on 2026-09-06; §10 records the answers and every one is now settled. All nine commits of the §8 plan have landed — D5.1 through D5.5 and D5.8 in round eight, D5.6 and D5.7 in round nine, which closes the phase. §11 carries the questions that arose during implementation; all are settled — §11.6, the last of them, was confirmed by Andrew against ASME Y14.5-2018 on 2026-09-07.
**Estimate:** ~4 weeks across 9 reviewable commits (this doc + 8 code commits).
**Predecessor:** D4 closed with auto-dim, the layout collision pass, and export skip parity across backends (PR #29). The drawing pipeline produces SVG and PDF with the full Y14.5 *dimension* vocabulary. It has no GD&T and no release-grade typography — the two things that make a drawing a controlled document rather than a picture.

---

## 1. Goal

A `.kendraw` that declares datums on the part, hangs feature control frames off features and dimensions, and exports a release-grade PDF through LaTeX/TikZ — with the SVG preview still rendering in under a second so authoring stays interactive.

By the end of D5, a part can go to a vendor as a formally-released drawing: geometric tolerances that are machine-readable rather than typed text, datums that point at real faces on the model, and typography that survives a print shop.

## 2. What D5 does **not** ship

- ISO 1101 mode. Y14.5-2018 stays the locked default (architecture doc §Standards). The entity model is designed so an ISO surface can swap in later; nothing is built for it.
- Tolerance *analysis* — stack-up, virtual condition, bonus tolerance arithmetic. D5 records and renders tolerances; it does not compute with them.
- Auto-dim emitting GD&T. See §7.
- DXF (D6), geometry hash (D6), BOM and revision blocks (D6).
- Surface finish and weld symbols. They live in `annotation/note.py` and are their own phase.

---

## 3. Decisions locked

### D5-1. The entity model is data; rendering is per-backend

`FeatureControlFrame` and friends are frozen dataclasses holding validated Y14.5 semantics and no drawing state. Each backend renders them. This is the same split every annotation already uses, and it is what makes the TikZ backend a check on the model: if the model cannot express a frame precisely, TikZ output is visibly wrong. Sloppy thinking shows up as a broken box.

### D5-2. A frame anchors to a **feature or a dimension**, never to a point

This is the substantive modelling decision and it differs from every annotation shipped so far. `LinearDimension` anchors on two `ViewPoint`s. A feature control frame does not: Y14.5 attaches it in one of three ways, all of which are about a *feature*, not a coordinate —

1. **Beneath a dimension**, when the tolerance applies to a feature of size (a hole's ⌀ callout with position beneath it). The frame inherits the dimension's placement and moves with it.
2. **By leader to a surface**, when the tolerance applies to a surface (flatness on a face).
3. **On the extension line** of the feature's dimension.

So the anchor field is `applies_to`, taking either an existing `Annotation` (form 1 and 3) or a new `ViewFace` (form 2) — not a `ViewPoint`. A `ViewFace` is the third member of the `ViewPoint` / `ViewCircle` family: `view.face(named_face)`, resolving through the view's `face_to_polylines` map to a projected region plus a leader attachment point.

**Consequence, and it is not hypothetical.** `ViewFace` inherits the resolution failure the drawings seat hit twice in D4: a face parallel to the view's look direction projects to a line and has no entry in `face_to_polylines`, and a back-facing one has none in any view. A frame anchored there cannot resolve. D5 handles this with the machinery PR #29 built rather than inventing a second story: an unresolvable frame is a recorded skip, it lands in the export result's warnings, `success` goes False, and `--strict` turns it into an error. Where a surface tolerance needs an anchor on an edge-on face, `ViewFace` falls back to the face's `NamedEdge`s the way the autodim span rules do (PR #23) — geometric resolution, no HLR visibility lookup.

### D5-3. Datums are declared on the **part**, not the drawing

```python
part.named_face('mounting_face').as_datum('A')
```

A datum is a property of the geometry, not of one sheet. Two drawings of the same part must not be able to disagree about which face is datum A. `as_datum` registers the letter in a part-scoped datum table and returns the `NamedFace` for chaining.

Validation at declaration: letters are single characters, `I`, `O` and `Q` are rejected (Y14.5 reserves them against confusion with 1 and 0), a letter is unique within a part, and a face may carry at most one letter.

### D5-4. Datums survive the registry rebuild the way aliases do

`propagate_all` rebuilds `FaceRegistry` from scratch on every feature registration, and `Part` re-applies the snapshotted aliases afterwards (`part/__init__.py`, the `old_aliases` path). Datum declarations go through that same re-apply, for the same reason: a datum declared before a later feature must not evaporate when that feature is added.

### D5-5. A datum on a face that becomes INTERIOR is a hard error

`FaceStatus.INTERIOR` already exists in the enum; the kernel seat is landing the marking that sets it. When it does, a datum whose face has gone interior must fail loudly at declaration-refresh time — `DatumFaceConsumedError`, naming the letter, the face and the feature that consumed it.

This is not a speculative case. `coffee_mug.kendraw` shipped for months with its only dimension missing because it anchored on `Handle.bottom`, which is the handle extrude's inner cap — consumed by the union with the mug body and absent from the B-rep entirely (PR #29). A datum in that position would silently reference nothing. The drawing must refuse.

`SPLIT` is the harder neighbour and D5 takes the conservative line: when a datum face splits, the datum does **not** migrate to a piece. It raises `DatumFaceSplitError` listing the piece identifiers, and the author re-declares on the piece they meant. Guessing which fragment inherits the datum reference frame is exactly the kind of silent wrongness a released drawing cannot carry.

### D5-6. One canonical text form, used by three consumers

`FeatureControlFrame.as_text()` returns the single-line Y14.5 reading of the frame:

```
|⌖|⌀0.100 Ⓜ|A|B(Ⓜ)|C|
```

It is the SVG fallback content, the CLI's printable form, and what tests assert on. Defining it once means the preview, the terminal and the test suite cannot drift from each other, and it gives the ASCII degradation a single place to live (`|POS|D0.100(M)|A|B(M)|C|` when the caller asks for pure ASCII).

### D5-7. SVG renders GD&T; it does not pretend to be release output

The SVG preview draws a real segmented frame — the box, the cell dividers, the datum letters — with the characteristic and modifier glyphs as Unicode text, falling back to the ASCII form of D5-6 when a glyph is unavailable. Constructed vector glyphs are TikZ's job. SVG's job is "is this the frame I meant, in the right place", answered in under a second.

### D5-8. TikZ symbols are constructed, not font-loaded

Spike 1 (`spikes/drawings/tikz_y14_5_spike.tex`, validated, renders) settled two things the design depends on. Nested `tikzpicture` environments inside frame cells fail on the TeX font stack, so the library is a flat set of **at-position macros** — `\symPositionAt{x}{y}`, `\fcfAt`, `\datumAt` — each drawing into the current scope at a given coordinate. And the 14 geometric characteristic symbols are drawn from primitives (circle plus cross for position, circle plus slash for diameter), which removes any Y14.5 symbol-font licensing or deployment question.

This matches how the pipeline already thinks: the layout pass computes positions, then asks the backend to draw there.

### D5-9. LaTeX is a `Backend`, with the same skip semantics as SVG and PDF

`LaTeXBackend` implements the same six hooks and inherits `Backend.render`'s per-annotation guard, `self.skipped`, and `strict` (PR #29). It emits `.tex`; producing the PDF is a separate `latexmk` invocation the runner shells out to, so a caller without TeX Live still gets the `.tex` and a clear error rather than a stack trace.

`note_skipped_annotation` writes a `% skipped <Type>: <reason>` comment, the direct analogue of the SVG placeholder — so the third backend is discoverable in the same two channels QA's drawings sweep already watches.

---

## 4. Data model

### `kenforma/geometry/datum.py` — new

```python
@dataclass(frozen=True)
class Datum:
    letter: str            # 'A'; single char, not I/O/Q
    face_id: str           # the NamedFace identifier it was declared on
    kind: str              # 'plane' | 'axis' | 'point', derived from the face
```

`Part.datums` is the part-scoped table, `dict[str, Datum]`. `NamedFace.as_datum(letter)` writes into it, `NamedFace.datum` reads back, `Part.datum('A')` looks up by letter.

### `kenforma/drawing/annotation/gdt.py` — new

```python
class Characteristic(Enum):        # all 14 Y14.5 characteristics
    STRAIGHTNESS, FLATNESS, CIRCULARITY, CYLINDRICITY,          # form
    PROFILE_LINE, PROFILE_SURFACE,                              # profile
    ANGULARITY, PERPENDICULARITY, PARALLELISM,                  # orientation
    POSITION, CONCENTRICITY, SYMMETRY,                          # location
    CIRCULAR_RUNOUT, TOTAL_RUNOUT                               # runout

class Modifier(Enum):
    MMC = 'M'      # maximum material condition
    LMC = 'L'      # least material condition
    RFS = None     # regardless of feature size — the default, drawn as nothing

@dataclass(frozen=True)
class ToleranceZone:
    value: float
    diametral: bool = False        # the ⌀ prefix inside the frame
    modifier: Modifier = Modifier.RFS

@dataclass(frozen=True)
class DatumReference:
    letter: str
    modifier: Modifier = Modifier.RFS      # a datum reference carries its own

@dataclass(frozen=True)
class FeatureControlFrame(Annotation):
    characteristic: Characteristic
    zone:           ToleranceZone
    datums:         tuple[DatumReference, ...] = ()
    applies_to:     'Annotation | ViewFace' = None      # D5-2
    pos:            tuple | None = None                 # None → inherit the anchor's
```

**Composite frames** (a position tolerance with a tighter pattern-locating segment above a feature-relating segment below) are one frame with two rows, not two frames:

```python
@dataclass(frozen=True)
class CompositeFrame(Annotation):
    upper: FeatureControlFrame
    lower: FeatureControlFrame     # must share `characteristic` with upper
```

Validation at construction: at most three datum references; no repeated letter; every referenced letter exists in `part.datums` at render time (not construction — the drawing may be built before the part is finished); a form tolerance (flatness, straightness, circularity, cylindricity) takes **no** datums, and passing them raises; `diametral=True` only on POSITION and the runouts.

### `kenforma/drawing/annotation/datum_symbol.py` — new

`DatumFeatureSymbol` (the boxed letter with its filled leader triangle, attached to a face or extension line) and `DatumTarget` (the divided circle with target label and area). Distinct from `Datum` above: `Datum` is the model fact, these are its two drawn representations.

### `kenforma/drawing/backend/latex.py` — new

`LaTeXBackend` plus `kenforma/drawing/backend/_tikz_y14_5.tex` — the symbol library shipped as package data and `\input` by generated documents, so a regenerated drawing does not carry 300 lines of macro preamble.

---

## 5. API, end to end

```python
# In the .kenforma — datums are part facts
part.named_face('Boss1.bottom').as_datum('A')
part.named_face('Boss1.side_3').as_datum('B')
part.named_face('Boss1.side_0').as_datum('C')

# In the .kendraw
from kenforma.drawing.annotation import (
    FeatureControlFrame, Characteristic, ToleranceZone,
    DatumReference, Modifier, DatumFeatureSymbol,
)

hole_dia = d.annotate(DiametralDimension(
    circle=top.circle(part.named_face('Cut1.wall')),
    pos=(289, 164), tolerance=BilateralTol(0.025), count=4,
))

# Form 1: beneath the dimension it qualifies. No pos of its own.
d.annotate(FeatureControlFrame(
    characteristic=Characteristic.POSITION,
    zone=ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC),
    datums=(DatumReference('A'), DatumReference('B', Modifier.MMC),
            DatumReference('C')),
    applies_to=hole_dia,
))

# Form 2: by leader to a surface. Form tolerance, so no datums.
d.annotate(FeatureControlFrame(
    characteristic=Characteristic.FLATNESS,
    zone=ToleranceZone(0.05),
    applies_to=top.face(part.named_face('Boss1.top')),
    pos=(150, 250),
))

d.annotate(DatumFeatureSymbol(datum='A',
                              applies_to=front.face(part.named_face('Boss1.bottom'))))

d.export('bracket.svg')                       # preview, <1s, ASCII-fallback glyphs
d.export('bracket.pdf')                       # reportlab draft (§6)
d.export('bracket.tex', backend='latex')      # release source
d.export('bracket_release.pdf', backend='latex', compile=True)   # via latexmk
```

## 6. What PDF does with a frame before TikZ exists

D5.5 lands PDF frame rendering before the TikZ backend (D5.6–D5.7), so there is a window — and a permanent state, since reportlab PDF remains the fast non-TeX path — where a frame must render without constructed glyphs.

Rejected: skipping the frame. That is precisely the silent-loss failure PR #29 removed, and it would mean a PDF that looks complete and is not.

**PDF draws the frame fully** — real box, real dividers, real datum letters — with characteristic and modifier glyphs from the D5-6 text form in the built-in font. It is geometrically correct and typographically plain. To stop that being mistaken for release output, a drawing containing any GD&T rendered through a non-TikZ backend gets `DRAFT: GD&T NOT TYPESET` in the title block's revision field, beside the revision letter when the drawing has one, and `Drawing.release()` refuses on a drawing with GD&T unless the backend is `latex`. The refusal is the point: the release gate is what separates a controlled document from a preview, and a plain-font ⌖ is not a released drawing.

> **Wording shortened in D6.** It was `DRAFT — GD&T NOT RELEASE-TYPESET` — 32 characters, which with `REV ` makes 36 against a cell that holds 34, so it had run off the sheet on every GD&T draft render since this section was written. Nobody caught it because it overflowed by two characters, and because until D6 item 5 the field had nothing else in it to crowd. Andrew's call was to shorten rather than to elide or to move it (`docs/revision-block-2026-09-07/README.md`). `TYPESET` alone already says it, and the colon keeps the combined form from carrying two em-dashes.

## 7. What auto-dim emits for GD&T: nothing

D5 adds no GD&T to the autodim rules, and this is a decision rather than an omission.

The deterministic rules read a `FeatureCatalog` — cylinders, linear edges, hole patterns. Nothing in it can answer the only question that matters first: **which face is datum A**. That follows from how the part is fixtured, located and inspected, none of which is in the geometry. Guess it and every tolerance in the frame is measured from the wrong place, while looking authoritative.

The rest compounds it. Position versus profile-of-a-surface, MMC versus RFS, one datum or three — each is an engineering choice with real cost at the vendor, and each is exactly what the D4.3 rubric's datum-selection and MMC-preference sections were scaffolded for. Andrew has not filled those in. Until he has, an LLM inferring them from a hole pattern is inventing a specification.

The asymmetry decides it: a missing dimension is visible to the person reading the drawing, and this seat has now fixed two cases of it. A wrong feature control frame is invisible and gets built to.

What D5 *does* add to autodim is one safe line: `format_autodim_output` reports which faces already carry datum letters, so someone pasting suggestions can see the datum context they are dimensioning into. Reporting, not proposing.

GD&T proposal is a D6+ question, and the honest gate on it is Andrew's filled-in rubric plus a corpus of his released drawings to check against.

---

## 8. Commit plan

Nine commits, each leaving the suite green. Estimates are working days.

| # | Commit | Est | Tests |
|---|---|---|---|
| **D5.0** | This design doc | 0.5 | — |
| **D5.1** | `geometry/datum.py`; `as_datum`, `Part.datums`, letter validation; survival through `propagate_all` (D5-4); INTERIOR/SPLIT errors (D5-5) | 3 | Pure-Python: letter rules incl. I/O/Q, uniqueness, one-letter-per-face. OCC: datum survives feature addition, undo/redo, alias interplay; a datum on a consumed face raises; a split face raises with piece ids |
| **D5.2** | `annotation/gdt.py` — the entity model, validation, `as_text()` (D5-6) | 3 | Pure-Python, no rendering: all 14 characteristics; form tolerance rejects datums; >3 datums rejected; duplicate letters rejected; `diametral` gated; text form and its ASCII degradation, one case per characteristic and modifier |
| **D5.3** | `ViewFace` + `view.face()`; frame anchoring (D5-2) with the NamedEdge fallback; SVG frame rendering (D5-7) | 4 | Pure-Python: anchor resolution against stub views, the three attachment forms, inheriting a dimension's placement. OCC: frame on the bracket in all three forms; an edge-on anchor resolves via NamedEdge; an unresolvable one is a recorded skip with `success` False and `--strict` raising |
| **D5.4** | `DatumFeatureSymbol`, `DatumTarget`; SVG rendering of both | 3 | Geometry of the triangle and the divided circle; target area and label; a symbol for an undeclared letter raises at render |
| **D5.5** | PDF frame + datum symbol rendering; the draft marking and the release refusal (§6) | 2 | PDF contains the frame's text form; the draft marking appears in the title block; `release()` raises for GD&T on a non-latex backend and passes on `latex` |
| **D5.6** | `_tikz_y14_5.tex` — the symbol library, promoted from the spike | 4 | Golden-file: each macro's emitted TikZ against a checked-in fixture. A `latexmk` smoke test marked `latex`, skipped when TeX Live is absent, exactly as OCC tests skip |
| **D5.7** | `LaTeXBackend` behind the `Backend` ABC (D5-9); `compile=True` via latexmk | 4 | Golden-file `.tex` for a full drawing; skip semantics parity — the same parametrized suite `test_drawing_export_skips.py` runs over svg/pdf now extends to latex; missing TeX Live gives a clear error, not a traceback |
| **D5.8** | `drawings/bracket_gdt.kendraw`; autodim datum reporting (§7); docs and phase close-out | 2 | The new drawing joins QA's `test_drawings_sweep.py` across all three backends with no skips; autodim output names the declared datums |

**Total: ~25.5 working days ≈ 4 weeks single-seat.** D5.6 and D5.7 are the risk; see below.

Sequencing: D5.1 before everything (datums are the substrate). D5.2 and D5.3 are the model and its first renderer. D5.6 can start in parallel with D5.4/D5.5 by a second pair of hands, since the TikZ library is validated against the spike rather than against the Python model.

---

## 9. Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| **Interior-face marking lands mid-phase and changes datum semantics** | High | Medium | D5.1 is written against `FaceStatus` as it exists and treats INTERIOR as a hard error from day one, so the kernel's marking turns a latent wrong into a loud one rather than changing behaviour. Coordinate the merge order with seat 1 |
| **`ViewFace` inherits the anchor problem** | Certain | Medium | Designed for, not discovered: D5-2 specifies the NamedEdge fallback and the PR #29 skip semantics up front. This is the third time this failure has appeared; treat any new anchor type as guilty until tested against an edge-on and a back-facing face |
| **TeX Live in CI** | Medium | Medium | The `latex` marker skips like `occ` does; the hosted OCC job gets a `texlive-latex-recommended` + `pgf` install, and D5.6's golden-file tests need no TeX at all — only the smoke test does |
| **TikZ output diverges from SVG placement** | Medium | High | Both backends consume the same computed positions from the layout pass. A golden-file test per backend for the same drawing, and a placement-parity test asserting the frame's anchor point matches between them |
| **Composite frames underspecified** | Medium | Medium | D5.2 ships `CompositeFrame` with the shared-characteristic constraint; if the standard turns out to need more (multiple lower segments), it is additive to the dataclass, not a rework |
| **Frame layout collides with dimensions** | High | Low | The D4 collision pass already places by footprint and role. A frame is a new footprint element kind; extending `_layout.py` is a known, tested surface |

---

## 10. Open questions — answered 2026-09-06

Andrew answered all six. Nothing in §3 changed as a result: every proposal was confirmed as written, so the locked decisions stand and the §8 plan is unchanged.

1. **The bracket's datums A, B, C** — confirmed as proposed: **A = `Boss1.bottom`** (the mounting plane, primary), **B = `Boss1.side_3`**, **C = `Boss1.side_0`**. D5.8's `bracket_gdt.kendraw` uses these.

2. **`Drawing.release()` refuses GD&T on a non-TikZ backend** — yes. The draft marking of §6 stays for preview output; a release requires TeX Live. D5-7 and §6 stand.

3. **Datum on a split face** — error and re-declare, never migrate. D5-5 stands as written, `DatumFaceSplitError` included.

4. **Composite frames** — stay in D5. `CompositeFrame` ships in D5.2 with the shared-characteristic constraint.

5. **`latexmk` and a TeX Live dependency for release output** — both acceptable. D5-9 stands.

6. **The five Y14.5-2018 claims** — all five confirmed by Andrew against his copy: a frame attaches to a feature or a dimension and never to a bare point; form tolerances take no datum references; a frame carries at most three datum references; `I`, `O` and `Q` are unavailable as datum letters; there are 14 geometric characteristics. The entity model in §4 needs no change.

   The doc still carries no pinpoint section numbers, deliberately. The claims are confirmed; the citations would be this seat's, and a wrong §-number in a standards document is worse than none.

---

## 11. Open questions raised during implementation

Added as they arise, rather than reopening §10.

### 11.1 D5.1 has not landed, and D5.3 needed it — who writes `geometry/datum.py`? — **answered**

**Raised 2026-09-06 in D5.3. Answered the same day: the drawings seat writes it, as a declared cross-directory change into `kenforma/geometry/`, with the kernel seat reading the PR body rather than the code owner writing it. Landed as D5.1.**

The §8 sequencing puts D5.1 (`geometry/datum.py`, `NamedFace.as_datum`, `Part.datums`) "before everything — datums are the substrate". It has not been written. D5.2 and D5.3 shipped around it: D5.2's `validate_datum_letter` is the shared letter rule waiting for `as_datum` to call it, and D5.3's render-time check reads `Part.datums` if a part offers one and stands down if none does, so it activates the day the table arrives and is already tested against a stub part that has one.

That is fine for a frame, which only *references* letters. It is not fine for D5.4's `DatumFeatureSymbol`, which *draws* one and has nothing to draw it from.

The question is routing, not design: `kenforma/geometry/` is the kernel seat's directory, and the drawings seat does not edit it. Either the kernel seat picks up D5.1 from §4 and §D5-3 through D5-5 as written, or the drawings seat writes it into `kenforma/geometry/` as a declared cross-directory change. **This was the lead's call, and it was made.** The kernel-side surface is deliberately small: `NamedFace` gains `as_datum`, `.datum` and one extracted helper; `Part` gains the table, two accessors and one call after the registry rebuild; all the policy lives in the new `kenforma/geometry/datum.py`.

### 11.2 Is the default surface-callout offset the house style?

**Raised 2026-09-06, in D5.3. Cosmetic; a one-line change whenever answered.**

A frame anchored to a surface with no explicit `pos` has to go somewhere, and D5.3 puts it 18 mm right and 12 mm up from the face's attachment point (`FCF_LEADER_DEFAULT_OFFSET_MM`) — far enough off the feature to read, close enough to stay associated. That number is this seat's judgement, not measured from anything. If Andrew's released drawings place surface callouts somewhere else by habit, the constant should match them; the author can always override with an explicit `pos` either way.

### 11.3 Note, not a question: `AnchorUnresolved` joined the skippable set

D5.3 added `AnchorUnresolved` to `kenforma/drawing/backend/_backend_base.py` and to `_skippable_exceptions()`. `UnboundFaceError` and `UnknownEndpointError` say "this reference does not resolve to a point"; the new one says the references resolved but the annotation still has no position — no `applies_to` and no `pos`, a dimension with no `pos` to inherit, or a frame citing a letter the part never declared. All three are one-annotation losses, so they skip like their geometry-layer cousins rather than costing the sheet. D5.4 and D5.5 reuse it.

### 11.4 No propagator emits `SPLIT`, so `DatumFaceSplitError` cannot fire yet

**Raised 2026-09-06, in D5.1. Not blocking; a note for whoever lands split propagation.**

D5-5 and Andrew's §10 answer 3 say a datum on a split face raises and never migrates, and D5.1 implements exactly that. But nothing produces `FaceStatus.SPLIT` today: `kenforma/geometry/_propagation.py` says so in as many words — marking a host face SPLIT "requires OCC's geometry-side answer" and is not implemented. `SPLIT` existed in the enum and in the registry's `transition`, and no propagator ever set it — so **it was retired on 2026-09-09**, together with `MERGED`, `DatumFaceSplitError` and the parent/child accessors that read them. A cut that divides a datum surface leaves the datum ACTIVE and still citable under the model that shipped instead: one name owning several OCC faces.

So `DatumFaceSplitError` is tested by driving `validate_datum_table` against a registry transitioned by hand. That is a real test of the rule, not a stand-in for one — but the *integration* is untested because there is nothing to integrate with yet. The `INTERIOR` / `REMOVED` / gone-away paths are exercised end to end through real part edits.

**For the kernel seat:** when split propagation lands, a datum on a face that splits will start raising. That is intended and Andrew confirmed it, but it is a behaviour change users will notice, so it is worth landing in the same release note. `Part.clear_datum(letter)` is the way out.

### 11.5 Note, not a question: a datum symbol may not contradict the part

D5.4 added a second render-time check beyond the one §4 specifies, and it is worth recording because it is a refusal authors will meet.

§4 asks that a `DatumFeatureSymbol` for an undeclared letter raise at render. D5.4 does that, and also refuses a symbol placed on a **different face** than `Part.datums` declares for that letter.

The reason is the asymmetry between the two GD&T annotation families. A feature control frame *references* a letter — it asks a question, and the existing check answers it. A datum feature symbol *asserts* one: it is the sheet's statement of where datum A is. If the sheet says A is `Boss1.top` while the model says `Boss1.bottom`, nothing errors, both statements read as authoritative, and every tolerance measured from A lands somewhere other than where it was measured from — the class of wrongness D5-3 exists to prevent, arriving through the drawing instead of through a second sheet.

Like the frame's check it stands down when no part in the drawing can answer, so a drawing built against a part with no datum table keeps working. It raises `AnchorUnresolved`, so a contradiction costs that symbol and lands in the export warnings rather than the sheet.

Not raised as a question because it follows directly from D5-3 rather than extending it. Flagged here so it is a decision on the record rather than a surprise.

### 11.6 Are the fourteen constructed symbols the right shapes? — **answered**

**Answer: yes, all fourteen are correct as drawn — confirmed by Andrew against Y14.5-2018, 2026-09-07.** That includes the four the seat flagged as worth a second look (symmetry, angularity, and the two runouts), so `_tikz_y14_5.tex` needs no shape corrections and the sheet in `docs/gdt-symbol-sheet.png` is the reference for what the library draws. This closes the last open question in §11 and the last open item of D5.

**Raised 2026-09-07, in D5.6. Not blocking: D5.7 can build on the library as it stands, and a shape correction is a one-line edit per symbol afterwards.**

D5-8 says the fourteen geometric characteristic symbols are constructed from TikZ primitives rather than loaded from a font, and D5.6 constructs them. The suite can prove they are named consistently on both sides of the Python/TeX seam and that a document calling every one of them compiles. It cannot prove they are the shapes ASME Y14.5-2018 draws, because that is not a question a test can answer — it is a question for someone with the standard open.

Andrew has already confirmed five Y14.5 claims against his copy (§10 answer 6), and this is the same kind of check on the same authority. `docs/gdt-symbol-sheet.png` is the sheet to look at: every symbol above its name, drawn at 9 mm so proportions are legible, regenerated by `python scripts/render_gdt_symbol_sheet.py`.

The seat's own confidence, so the review knows where to spend its attention:

- **Confident** — straightness, flatness, circularity, cylindricity, both profiles, perpendicularity, parallelism, position, concentricity, and the diameter prefix. Four of these (position, diameter, MMC, LMC) were validated in the D5 spike and are carried over.
- **Less confident, worth a second look** — **symmetry**, drawn here as a vertical line crossed by two horizontals; **angularity**, drawn as an acute angle on a horizontal base opening to the right; and the **two runouts**, drawn as one and two slanted arrows.

A wrong feature control frame is invisible and gets built to (§7's argument for why auto-dim emits no GD&T). A wrong *symbol* is the same failure one layer down, which is why it is a question here rather than a note.

### 11.7 Note, not a question: pdfLaTeX refuses the Unicode glyphs outright

D5.5 measured that the PDF backend's font cannot draw nine of the fourteen characteristics or either material modifier, and set `PDFBackend.ascii_glyphs = True` on that basis. LaTeX turns out to be **stricter**, not merely equal: a bare ⏤ in a generated document does not come out as a box, it stops the compile —

```
LaTeX Error: Unicode character ⏤ (U+23E4) not set up for use with LaTeX.
```

— found the first time D5.6's symbol sheet tried to label a symbol with its glyph. So `LaTeXBackend` must set `ascii_glyphs = True` as well, and nothing the TikZ layer emits may carry a non-ASCII character at all. Two tests pin it: everything `_tikz_symbols` emits is ASCII, and every line of the library outside a comment is ASCII.

This is not a limitation being worked around — it is the design working. The shape on a released sheet comes from a constructed macro, and the text beside it is the ASCII reading of D5-6. A Unicode glyph in a released drawing would mean the symbol was set in a font, which is the thing D5-8 rules out.

### 11.8 Note, not a question: what D5.6 ships, and what it deliberately does not

The spike's `\fcfAt` took eight arguments and hard-coded every segment width in TeX. That was right for a spike, which had no layout pass to ask. It is wrong for production: `compute_frame_geometry` decides every box, divider and cell centre in sheet millimetres, and §9's placement-parity risk stays a test rather than a hope only while no coordinate is invented on the TikZ side.

So the library is **symbols and nothing else** — the fourteen characteristics, the two material modifiers, the diameter prefix, and the sizing setter. A frame's box, its dividers and its leader are rectangles and lines that D5.7's backend draws from numbers it already holds, exactly as the SVG and PDF emitters do. The at-position pattern the spike found is kept in full; what is dropped is the spike's assumption that a macro should also do layout.

One invariant makes the seam work: **every symbol fits inside a square of side `\kfsymh`**, and the backend sets `\kfsymh` to the frame's text height. A one-character compartment is `FCF_MIN_CELL_WIDTH_MM` wide, which leaves exactly `FCF_TEXT_HEIGHT_MM` of ink space between its paddings — the symbol's width. That equality is why the three backends put their dividers in the same place, and it is asserted rather than described.


### 11.9 Note, not a question: what D5.7 found on the way to a released sheet

Three things the §8 plan did not anticipate, all of them facts about LaTeX rather than about kenforma, and all of them now tested.

**The escaper is not optional and it is not one pass.** TeX has ten special characters, and three of their replacements (`\textbackslash{}`, `\textasciitilde{}`, `\textasciicircum{}`) themselves contain braces. A sequential `str.replace` over the ten therefore escapes the braces its own earlier substitutions inserted, and `C:\x` comes out as `C:\textbackslash\{\}x` — which prints the literal text "textbackslash{}" on the sheet. One regex pass fixes it; the test that found it enumerates all ten rather than spot-checking, which is why it found it.

The worst of the ten is `%`: unescaped it comments out the rest of the line, so a note reading "50% fill, tapped through" silently loses everything after the percent sign **and the document still compiles**. That is the same class of failure as a dropped annotation, arriving through metadata.

**Unicode is a coverage problem, not a rendering one.** §11.7 records that pdfLaTeX refuses an unknown character outright. What D5.7 added is the split that makes that liveable: characters kenforma *generates* — ⌀, °, ±, ×, the fourteen Y14.5 glyphs — are mapped to a pinned TeX spelling, and characters an *author types* in a customer name are passed through, because pdfLaTeX sets Latin-1 through Latin Extended-B natively under `T1` + `textcomp` (measured). Anything outside both is replaced with `?` and logged, because a character that vanished from a vendor drawing without a trace is worse than one that shows up as a question mark and gets asked about.

The diameter sign's TeX spelling comes from `annotation/_symbols.py`, whose docstring anticipated the LaTeX backend reading its `'latex'` entries. It reads them at that one chokepoint rather than at each of the dozen places a glyph could enter — which is also why `LaTeXBackend.name` is `'svg'`, the same deliberate glyph-registry key the PDF backend carries. Reading the registry's TeX macro at the call site would put raw TeX inside a string that then has to be escaped.

**The TeX dependency is smaller than the spike's.** `article` + `geometry` at the sheet's exact dimensions is what a drawing sheet is; `standalone` sizes a page to its content plus a border, and lives in `texlive-latex-extra`. The whole release path needs only `texlive-latex-base`, `-latex-recommended`, `-pictures` and `-fonts-recommended`, plus `latexmk` — verified by installing exactly that set and compiling all three shipped drawings.

### 11.10 Note, not a question: `UnboundFaceError` messages arrive pre-`repr`'d

Small, and it will mislead somebody eventually. `UnboundFaceError` inherits `KeyError`, and `KeyError.__str__` is `repr` of its argument — so every one of its messages reaches a log line, a skip record or a backend marker wrapped in quotes with its escapes already spelled out, and never contains a real newline. Nothing is wrong with it; it just means a test written to exercise multi-line reason handling has to raise something else.

### 11.11 Note, not a question: the NOTES field wraps, and where the numbers came from

STATUS §4 item 17, and D5's last defect: the title block's NOTES slot was drawn as one unwrapped line, so a note wider than its cell ran through the sheet border and off the paper. All three backends did it identically, which is why the title-block parity test agreed with the bug rather than catching it — parity is a statement about agreement, not about correctness.

**Andrew's call was to wrap onto further lines** (rather than shrink-to-fit or truncate), so a note is drawn in full at the cell's own lettering height wherever it fits.

Three things are worth recording, because each is a number someone will want to change:

- **The wrap lives in `layout/title_block.py`, not in the backends.** `slots_for_drawing` publishes `notes_1` … `notes_3` and the SVG template, the PDF backend and the LaTeX label table each draw the lines they are handed. Three backends *consuming* one wrap is a stronger guarantee than three backends computing the same wrap and a test that checks they agree — there is nothing left to disagree about. The raw `{{notes}}` slot stays, unwrapped, because the module promises custom templates may use any subset of the slots.
- **The width is counted, not measured: 34 characters.** 52 mm of usable cell at 2.5 mm lettering, divided by the same `FCF_CHAR_WIDTH_FACTOR = 0.6` estimate every feature control frame's cell sizing already uses. Estimating rather than measuring is deliberate, and that is the property that matters here: SVG, reportlab and TikZ have three different sets of real font metrics, so a note that wrapped by measurement would break in three different places.

  **The residual, measured rather than assumed.** 0.6 em is an average, so a line of unusually wide glyphs is wider than 34 × 1.5 mm. Against Helvetica at 2.5 mm: a full line of ordinary note text runs 36 mm, the same text in capitals 42 mm, 34 capital `X` 57 mm — and 34 `M` or `W`, which is not a note anyone writes, 71 and 80 mm. So realistic notes clear the 52 mm cell with room to spare and the pathological ones still overhang. Measuring per backend would fix the tail case and cost the parity, which is the wrong trade for a defect that showed up as a *64-character sentence* running off the sheet.
- **Three lines, because that is what the cell holds.** The NOTES cell is 20 mm tall and carries a caption, the sheet size, a second caption and then the note. At 3 mm pitch the note's last baseline sits 1 mm above the cell floor, which is where a 2.5 mm face's descenders stop. That cost the cell's rows their alignment with the two cells beside it — its six rows are pitched to its own contents rather than to its neighbours' four — and the alternative was two lines and 68 characters of capacity, against a shipped note of 64. Beyond three lines the note is elided with an ASCII `...` (U+2026 is outside the LaTeX escaper's passthrough range) so the sheet says the note is longer than the cell rather than quietly dropping the tail.

Y14.2's 2.5 mm floor for this class of lettering is why shrink-to-fit was not the seat's own recommendation either: below it the field stops conforming, which is a worse failure than a second line.
