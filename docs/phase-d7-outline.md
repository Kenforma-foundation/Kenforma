# Phase D7 — outline

**Status:** outline, not a design doc. One page, written to decide whether D7 is
the right next phase and what Andrew would have to settle before it starts. The
full design doc comes after those answers, on the D5 and D6 pattern.

**As of:** 2026-09-08, against `main` at `6fad173`.
**Scope source:** `docs/drawings-architecture.md` §"Alternatives considered and
rejected", *Skip drawings, go straight to MBD* —
*"MBD is reasonable as Phase D7, building on the same `FeatureControlFrame`
infrastructure. The Y14.41 entities serialize natively from Phase D5's data
model."* That sentence is the thing this outline is here to test.

Every claim below about what the tree and the toolchain do was **run**, in the
sandbox conda environment (pythonocc-core 7.9.3, OCC 7.9), not read. Where a
number is judgement rather than measurement it says so.

---

## 1. What D7 is

**Model-Based Definition: the tolerances stop being a picture of the part and
become part of the model.** ASME Y14.41 defines a dataset where dimensions,
tolerances, datums and notes are attached to the 3D geometry itself, and the
vendor consumes the annotated model rather than a sheet.

Four items, and they are not one kind of work:

1. **Semantic PMI into STEP AP242** — the feature control frames, datums and
   dimensions written as machine-readable entities on the B-rep.
2. **A PMI carrier in the model layer** — something that attaches a tolerance to
   a `NamedFace` in 3D rather than to a projected face on a sheet.
3. **Presentation PMI** — the *drawn* annotation in 3D, positioned on a plane in
   space, which is what a viewer displays. Distinct from (1) and much larger.
4. **A viewer** — somewhere to look at (3).

The deliverable the architecture doc has in mind is (1) plus (2). Whether (3)
and (4) are in the phase at all is Q1 below, and it is the difference between
roughly a week and roughly a quarter.

## 2. What it depends on

### The D5 entity model already *is* the AP242 vocabulary

This is the good news, and it is measured rather than hoped. Every one of
kenforma's fourteen Y14.5 characteristics has a one-to-one counterpart in OCC's
`XCAFDimTolObjects_GeomToleranceType`, which carries fifteen (its extra is
ISO's separate `Coaxiality`, which Y14.5 folds into position and concentricity):

| kenforma `Characteristic` | OCC `GeomToleranceType_` |
|---|---|
| `STRAIGHTNESS` `FLATNESS` `CIRCULARITY` `CYLINDRICITY` | `Straightness` `Flatness` `CircularityOrRoundness` `Cylindricity` |
| `PROFILE_LINE` `PROFILE_SURFACE` | `ProfileOfLine` `ProfileOfSurface` |
| `ANGULARITY` `PERPENDICULARITY` `PARALLELISM` | `Angularity` `Perpendicularity` `Parallelism` |
| `POSITION` `CONCENTRICITY` `SYMMETRY` | `Position` `Concentricity` `Symmetry` |
| `CIRCULAR_RUNOUT` `TOTAL_RUNOUT` | `CircularRunout` `TotalRunout` |

`Modifier.MMC / LMC / RFS` map onto `GeomToleranceMatReqModif_M / _L / _None`;
`DatumTarget`'s shapes onto `DatumTargetType_{Point,Line,Circle,Rectangle,Area}`;
the dimension family onto `DimensionType_Size_{Diameter,Radius,…}` and
`DimensionType_Location_LinearDistance`. **D5.2's entity model needs no
translation layer worth the name.** The architecture doc's claim survives.

### What does *not* survive is the anchor, exactly one dimension up

`FeatureControlFrame` carries five fields: `characteristic`, `zone` and `datums`
are semantics and go straight across; `applies_to` is a **`ViewFace`** — a face
projected into a view — and `pos` is **sheet mm**. In a model there is no view
and no sheet. So the phase's real work is not the vocabulary, it is a second
anchor kind: a tolerance that names a `NamedFace` in 3D.

That is the same anchor layer `docs/handoffs/seat-drawings-2026-09-07.md` §2.1
describes costing this project four separate incidents, and its lesson applies:
**treat a new anchor type as guilty until tested against the cases that broke
the old one.** In 3D the edge-on and back-facing cases disappear — nothing is
projected — which is a genuine simplification and the reason (2) is small.

### The toolchain: half of it is reachable from Python, and half is not

Measured by writing files and reading them back.

**Dimensions work end to end.** Building an XCAF document, attaching an
`XCAFDimTolObjects_DimensionObject` through `XCAFDoc_Dimension`, and writing
with `STEPCAFControl_Writer(SetDimTolMode(True))` under `write.step.schema =
AP242DIS` produces a file whose `FILE_SCHEMA` is AP242 and which contains
`DIMENSIONAL_SIZE`, `SHAPE_DIMENSION_REPRESENTATION` and the value as a real
`LENGTH_MEASURE`. 356 entities, written and grepped.

**Geometric tolerances do not.** `XCAFDoc_GeomTolerance` — the attribute class
that carries a `GeomToleranceObject` onto a label — **is not wrapped in
pythonocc-core 7.9.3**: constructing it raises
`OCC.Core.Exception.ClassNotWrappedError`. `XCAFDoc_Dimension` and
`XCAFDoc_Datum` are both wrapped; this one is the gap. Without it there is no
Python path from a `GeomToleranceObject` to a label, and a tolerance label with
no object attached writes **nothing at all** — verified: `AddGeomTolerance` plus
`SetGeomTolerance`, then a write, yields a file with no `GEOMETRIC_TOLERANCE`
entity of any kind.

This is the same shape as the Phase D2 finding where `HLRBRep_HLRToShape`'s
per-source overloads were wrapped but no-op, and it is the single fact that
sizes D7. **Feature control frames are the point of Y14.41 PMI, and today they
cannot be written from Python.** Options, in increasing cost: patch and rebuild
pythonocc's wrapper for one class; contribute the wrapper upstream; emit the
AP242 entities directly into the STEP text; or wait. None of them is drawings
work, and the third is the kind of thing that looks cheap and is not.

### Two prerequisites in other seats' files

- **D1 commit 4e is still deferred.** `STEPCAFControl_Writer` appears in
  `kenforma/export/step.py` only in a comment describing the migration; the
  exporter still uses the vanilla `STEPControl_Writer` and writes AP214. There
  is no XCAF document in production, and PMI needs one. This is the OCC seat's
  file and its long-standing deferred item; D7 does not start without it.
- **Datums are already on the part** (D5.1, `geometry/datum.py`,
  `NamedFace.as_datum`), which is the one model-layer prerequisite that *is*
  done. D5-3 put them there so two drawings of one part could not disagree —
  and that decision is what makes them addressable from a model with no drawing
  at all.

### One toolchain gotcha, recorded because it cost a wrong finding

`Interface_Static.SetCVal('write.step.schema', …)` returns `False` and has no
effect **until the STEP controller has been initialised**; constructing any
STEP writer does it. Set the schema before the writer exists and the call is
silently discarded and the file comes out AP214 — which is what happened on the
first run of the spike above, and briefly looked like a defect in kenforma's own
exporter. It is not: `export/step.py` constructs its writer at line 1503 and
sets the statics at 1514, which is the right order. Checked before writing it
up, per the handoff note's §2.5.

## 3. Size

Judgement, not measurement, and the spread on item 1 is the honest part.

| Item | Size | Blocked on |
|---|---|---|
| XCAF document + `STEPCAFControl_Writer` migration | 2–3 days | OCC seat (D1 4e), not this phase |
| Model-layer PMI carrier — a tolerance on a `NamedFace` | 1–2 days | Q2 |
| Semantic **dimensions** into AP242 | 1–2 days | — |
| Semantic **tolerances** into AP242 | **1 day, or a fortnight, or never** | the unwrapped class |
| Presentation PMI (annotation planes in 3D) | 1–2 weeks | Q1 |
| A viewer | not costed | Q1 |

**Without presentation PMI and a viewer, D7 is about a week of drawings work on
top of the OCC seat's migration — and one dependency nobody in this project
controls.** With them it is a quarter and a new UI surface.

## 4. Questions for Andrew

**Q1 — is D7 semantic PMI written and never displayed, or does the model get a
viewer?** The architecture doc's framing is "vendors consume the annotated 3D
model", which needs only the file. A viewer is what makes MBD usable *here*,
and it is the whole of items 3 and 4. **Recommendation: semantic only.** The
STEP file is the deliverable a vendor's CMM software reads; kenforma's own
viewer is an SDF sphere-tracer with no annotation layer, and putting one there
is a GPU-seat project competing with Phase R1. If Andrew wants to *see* the PMI,
the cheapest honest answer is that a released drawing already shows it.

**Q2 — do the D5 annotation objects become the PMI carriers, or does PMI get its
own model?** `FeatureControlFrame`'s semantics transfer exactly and its anchor
does not. Two shapes: split the class so the semantic half is shared and the
anchor is a parameter, or let `Part` carry its own tolerance table the way it
already carries datums, and have a drawing reference it. **Recommendation: the
second.** D5-3 put datums on the part precisely so two drawings could not
disagree about datum A; a tolerance on the part is the same argument, and it
makes the drawing a *view* of the definition rather than its home. The cost is
that `bracket_gdt.kendraw`'s frames would move into `examples/bracket.kenforma`
— a real authoring change, and Andrew's call rather than the seat's.

**Q3 — what should happen when the toolchain cannot write a tolerance?** Given
§2, a first D7 can write semantic dimensions and datums and *not* geometric
tolerances. That is a partial dataset, and a partial MBD dataset is more
dangerous than none: a vendor who reads the STEP and sees dimensions may
reasonably assume the tolerances are absent rather than unwritable.
**Recommendation: refuse.** `export_step(pmi=True)` raises until tolerances can
be written, the same shape as the DXF release gate (D6 Q3) — which also chose to
refuse rather than ship geometry it could not vouch for.

**Q4 — ITAR.** A STEP file with PMI carries strictly more design intent than
one without: tolerances are how a part is actually made. The existing gate
(`export_step(allow_itar=False)`) already covers the file. Worth confirming that
Andrew considers it sufficient rather than assuming it, since the export's
*content* is what changes.

## 5. Recommendation

**D7 is the right phase to design and the wrong one to start.** The design work
— Q1 through Q4, the carrier shape, the anchor kind — is worth doing now while
D5 and D6 are fresh. The implementation has two hard dependencies that are not
this seat's: the OCC seat's deferred D1 commit 4e, and one unwrapped class in
pythonocc.

Two things worth doing in the meantime, in this seat's own files and needing no
answers:

- **`bracket_gdt`'s datum-A anchor** (`docs/STATUS.md` §4 item 21) — now the
  only known defect in shipped output, and it is *in the anchor layer D7
  extends*: a back-facing face's `NamedEdge` fallback spans the whole outline
  and the symbol takes its centroid. Fixing it before building a second anchor
  kind on top is cheaper than after.
- **The weldment example sheet.** `WeldSymbol` shipped in D5.9 and no shipped
  drawing carries one, so its four-backend coverage lives only in the test
  module. A welded part would put it on a sheet where it belongs.

**Do not start D7 by writing a partial PMI exporter.** The tempting first
commit — dimensions only, since they demonstrably work — is precisely the
partial dataset Q3 says to refuse.

---

*Written by the drawings seat. Toolchain claims were produced by running code
against pythonocc-core 7.9.3 in the sandbox conda environment and reading the
files back; tree claims were checked against `main` at `6fad173`. Sizes are
judgement, not measurement, and §3's largest row is a range because its
dependency is outside this project.*
