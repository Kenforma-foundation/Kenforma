# Phase D7 — Model-Based Definition, semantic PMI

**Author:** Drawings seat (seat 3)
**Status:** Design section. **All four of the outline's questions are answered**
(§7); everything else here is a proposal the seat will build when the two
prerequisites in §8 clear. **Design only — not started, by the lead's
instruction**, because those prerequisites are not this seat's to clear.
**As of:** 2026-09-08, against `main` at `2ebbf76`.
**Scope source:** [docs/phase-d7-outline.md](phase-d7-outline.md), and through it
`docs/drawings-architecture.md` §"Alternatives considered and rejected" —
*"MBD is reasonable as Phase D7, building on the same `FeatureControlFrame`
infrastructure."*
**Worked example:** `examples/bracket.kenforma` and `drawings/bracket_gdt.kendraw`
— the one shipped pair carrying a full Y14.5 vocabulary.

Every claim below about the toolchain was produced by running
`spikes/drawings/ap242_pmi_spike.py`, which ships beside this document for
exactly that reason. Both prerequisites were **re-checked on `2ebbf76`** while
writing this, not carried forward from the outline.

---

## 1. What D7 is, now that the questions are answered

**The tolerances stop being a picture of the part and become part of the
model.** A vendor's CMM software reads the STEP file and gets the feature
control frames as machine-readable entities, rather than a human reading them
off a sheet.

The outline listed four items. Andrew's answer to Q1 removes two of them:

| item | in D7? |
|---|---|
| 1. Semantic PMI into STEP AP242 | **yes** |
| 2. A PMI carrier in the model layer | **yes** |
| 3. Presentation PMI — the drawn annotation positioned in 3D | no (Q1) |
| 4. A viewer for it | no (Q1) |

That is the difference between about a week of drawings work and about a
quarter with a new UI surface. **The released drawing is what you look at**; the
STEP file is what a machine reads.

## 2. Where PMI lives — on the `Part`

**Andrew's answer to Q2, and the shape it implies.** A tolerance goes on the
part, beside the datums that are already there.

The precedent is exact and already shipped. D5-3 put datums on the `Part` —
`part.named_face('Boss1.bottom').as_datum('A')`, stored in `Part._datums`,
read back through `Part.datums` — *so that two drawings of one part could not
disagree about which face is datum A*. A tolerance is the same argument: a
flatness callout is a fact about the part, and two sheets that disagree about
it are two sheets one of which is wrong.

**Proposal, following `datums`' own shape:**

```python
part.named_face('Boss1.top').tolerance(
    Characteristic.FLATNESS, ToleranceZone(0.05))

part.named_face('Cut1.wall').tolerance(
    Characteristic.POSITION,
    ToleranceZone(0.100, diametral=True, modifier=Modifier.MMC),
    datums=('A', DatumReference('B', Modifier.MMC), 'C'))
```

stored in `Part._tolerances` and read back through `Part.tolerances`, with
`clear_tolerance` mirroring `clear_datum`. The three arguments are exactly
`FeatureControlFrame`'s semantic three — `characteristic`, `zone`, `datums` —
because §2 of the outline measured that those transfer to AP242 unchanged.

**What the drawing becomes.** A `FeatureControlFrame` on a sheet stops being
the definition and becomes a *view* of one:
`d.annotate(FeatureControlFrame.of(part.named_face('Boss1.top'), pos=...))`,
which looks the tolerance up on the part and refuses if the part does not
declare it — the same refusal `_check_datums_declared` already makes
for datum letters, and for the same reason.

**The authoring change, named rather than discovered.** `bracket_gdt.kendraw`
declares its two frames inline today. Under this answer they move into
`examples/bracket.kenforma` beside the three `as_datum` calls, and the
`.kendraw` references them. That is a **real change to a shipped file in the
kernel seat's directory**, it is the visible cost of Q2's answer, and it should
be routed rather than reached for.

**Backwards compatibility.** `FeatureControlFrame(...)` with an inline
characteristic and zone keeps working, exactly as a drawing of a part with no
datum table keeps working today (`gdt._declared_datum_letters` returns `None`
and the check stands down). A part that declares nothing is not a wrong part;
it is a part nobody has done MBD for.

## 3. The anchor, one dimension up — and why it is the easy half

`FeatureControlFrame` carries five fields. `characteristic`, `zone` and
`datums` are semantics and go straight across. `applies_to` is a **`ViewFace`**
— a face projected into a view — and `pos` is **sheet mm**. A model has
neither.

So the carrier in §2 anchors on a **`NamedFace`** directly. That is the anchor
layer `docs/handoffs/seat-drawings-2026-09-07.md` §2.1 describes costing this
project four separate incidents, and the standing instruction is to treat a new
anchor type as guilty until tested against an edge-on face and a back-facing
one.

**In 3D both of those cases disappear**, and it is worth being precise about
why rather than just cheerful: they are artefacts of *projection*. A face
parallel to the look direction projects to a line and a back-facing one
projects to nothing, which is why `_resolve_face_region` needs its `NamedEdge`
fallback and why `FaceRegion.source` exists. A `NamedFace` in the model is not
projected at all. The whole apparatus is unnecessary here, which is why item 2
is the small one.

**What replaces it as the thing to get right:** a `NamedFace` that no longer
binds to an OCC face. The face-binding audit's own numbers say this is not
hypothetical — `docs/face-binding-status.md` tracks the gap, and a tolerance
attached to a name the exporter cannot pair with a `TopoDS_Face` has nothing to
hang on. That is a *refusal*, and §5 is where it lands.

## 4. The export path, measured

An XCAF document, the tolerance objects on labels, and
`STEPCAFControl_Writer` under the AP242 schema:

```
TDocStd_Document('MDTV-XCAF')          # a str, not TCollection_ExtendedString
  XCAFDoc_DocumentTool.ShapeTool       # AddShape, AddSubShape per NamedFace
  XCAFDoc_DocumentTool.DimTolTool      # AddGeomTolerance / AddDatum
    XCAFDimTolObjects_GeomToleranceObject   ← the D5 semantic three
STEPCAFControl_Writer.SetDimTolMode(True)
Interface_Static.SetCVal('write.step.schema', 'AP242DIS')   ← after the writer
```

**The vocabulary transfers with no translation layer worth the name.** All
fourteen of kenforma's `Characteristic` members map one-to-one onto
`XCAFDimTolObjects_GeomToleranceType`, and `Modifier.MMC/LMC/RFS` onto
`GeomToleranceMatReqModif_M/_L/_None`. The outline's §2 table is that mapping
and the spike prints it. Datum targets go the *other* way and are worth naming
as such: OCC carries five `DatumTargetType_{Point,Line,Circle,Rectangle,Area}`
and kenforma's `DatumTarget` expresses two of them — a circle when `area` is
set, a point when it is not — so that transfer is lossless in the direction D7
needs and the other three are room to grow into, not work to do.

**Two toolchain traps, both of which cost time in the spike.** A
`TDocStd_Document` takes a plain `str` — passing a
`TCollection_ExtendedString` aborts the process with `Standard_NullObject`
rather than raising. And `Interface_Static.SetCVal('write.step.schema', …)` is
a **no-op until a STEP writer has been constructed**, so setting it first
yields an AP214 file silently; `export/step.py` already has that order right
(writer at :1503, statics at :1514) and D7's writer must keep it.

## 5. The refusal — Andrew's answer to Q3

**`export_step(..., pmi=True)` raises while the tolerances cannot be written.**

Re-measured on `2ebbf76`: `XCAFDoc_GeomTolerance` — the attribute class that
carries a `GeomToleranceObject` onto a label — **is still not wrapped** in
pythonocc-core 7.9.3 and raises `ClassNotWrappedError`. `XCAFDoc_Dimension` and
`XCAFDoc_Datum` both are. A tolerance label with no object attached writes
nothing at all: no `GEOMETRIC_TOLERANCE` entity of any kind reaches the file.

So a first D7 *could* write semantic dimensions and datums and silently omit
every feature control frame. **It must not.** A vendor reading that file sees
dimensions and datums and has no way to know the tolerances were unwritable
rather than absent — a partial MBD dataset is more dangerous than none, because
none is obviously none.

This is the DXF release gate's argument exactly (D6 Q3): `Drawing.release`
refuses a DXF while any curve on it reached the sheet as sampled points,
because *a wrong circle in a DXF is a hole cut in the wrong place*. The same
refusal, one phase later.

**What is refused, precisely.** Three conditions, each with its own message:

| condition | refusal |
|---|---|
| the toolchain cannot write geometric tolerances at all | `PMIUnavailable` — names the unwrapped class and the pythonocc version |
| the part declares a tolerance on a `NamedFace` the exporter cannot bind | `PMIUnbound` — names the face, like `UnboundFaceError` does on a sheet |
| the part declares a tolerance citing a datum letter it does not declare | reuses the existing datum check's message |

`export_step(pmi=False)` — the default — is unaffected and keeps writing AP214
geometry exactly as it does now. Nothing existing changes.

**A fourth condition, added 2026-09-08.** A part may now declare a tolerance
that is *suspended* — the feature whose face carries it is suppressed, so the
declaration stands and the geometry does not (Andrew's decision,
`docs/decisions.md`; `kenforma/geometry/_suspension.py`). `Drawing.release`
already refuses that, and **the PMI exporter must refuse it on the same terms**
rather than writing the tolerance onto a shape that has not got the face. It is
the row above's argument again: a dataset whose callouts describe a different
solid is worse than one with no callouts, because the reader cannot tell.
`part.suspended_annotations` is the whole of the check.

## 6. ITAR — Andrew's answer to Q4

**Confirm rather than assume.** The existing gate is
`export_step(part, allow_itar=False)`, enforced at the API level and covering
the *file*. D7 does not change what the gate covers; it changes what the file
carries. A STEP file with PMI holds strictly more design intent than one
without — tolerances are how a part is actually made, and a tolerance scheme is
often the most sensitive thing on a drawing.

**The check to run, and it is a test rather than an opinion:** export an
`ITAR CONTROLLED` part with `pmi=True` and assert the refusal fires *before*
any document is built, on the same path and with the same error as
`pmi=False`. If the PMI path can reach an XCAF document at all for a controlled
part, the gate is in the wrong place. That test belongs in the first D7 commit,
not the last.

## 7. Questions — all four answered

| # | question | answer |
|---|---|---|
| Q1 | semantic export only, or a viewer? | **Semantic only.** No presentation PMI, no viewer. |
| Q2 | do the D5 objects carry PMI, or does PMI get its own model? | **Its own, on the `Part`** — like datums, on D5-3's argument. |
| Q3 | what when a tolerance cannot be written? | **Refuse**, on the DXF gate's precedent. |
| Q4 | is the existing ITAR gate enough? | **Confirm it, with a test** — see §6. |

Recorded by the lead on Andrew's behalf, 2026-09-08, and in
`docs/decisions.md`. Each was this seat's recommendation in
`docs/phase-d7-outline.md` §4; all four were taken.

### Two more, 2026-09-09

Both routed through the lead, both as recommended, and **neither needs code** —
they are recorded because a decision nobody wrote down gets re-litigated.

| # | question | answer |
|---|---|---|
| Q5 | does the surfacing weld keep its arrow-side-only rule? | **Yes, it stays.** |
| Q6 | is the `STEPCAFControl_Writer` migration still on hold? | **Yes, still on hold.** |

**Q5** is `WeldSymbol.__post_init__`'s refusal of a surfacing weld placed on the
other side of the reference line, built in #282. A2.4 draws surfacing as a
build-up on the *arrow-side* face and gives the other side no meaning, so the
constructor refuses rather than drawing a symbol a welder would have to guess
at. The refusal stands as built.

**Q6** keeps §8's prerequisite 1 exactly where it was. Every semantic-export
step below depends on an XCAF document that production does not have, so **the
exporter step stays blocked, and nothing under this seat should be planned
against it landing.** The model-layer work §8 puts first — `Part.tolerances`,
`FeatureControlFrame.of` — is unaffected: it was chosen for needing neither
prerequisite, and that is still true.

## 8. Prerequisites, cost, and what lands first

**Two prerequisites, neither this seat's**, both re-checked on `2ebbf76`:

1. **D1 commit 4e — the `STEPCAFControl_Writer` migration.** Still deferred,
   and deferred *by decision* as of 2026-09-09 (Q6 above) rather than by
   nobody having got to it.
   `STEPCAFControl_Writer` appears in `kenforma/export/step.py` only inside a
   comment describing the migration; the exporter still uses the vanilla
   `STEPControl_Writer` and writes AP214. There is no XCAF document in
   production, and every line of §4 needs one. **OCC seat.**
2. **`XCAFDoc_GeomTolerance` is not wrapped in pythonocc-core 7.9.3.** Still
   true. Options, increasing in cost: patch and rebuild the wrapper for one
   class; contribute it upstream; emit the AP242 entities into the STEP text
   directly; or wait for a release that wraps it. **None is drawings work**, and
   the third looks cheap and is not — hand-writing AP242 entity graphs beside a
   writer that also emits them is how two sources of truth start.

| step | size | blocked on |
|---|---|---|
| `Part.tolerances` + `NamedFace.tolerance` | 1–2 days | — |
| `FeatureControlFrame.of(...)`, and moving `bracket_gdt`'s frames onto the part | 0.5–1 day | routing the `examples/` change |
| The ITAR test (§6) | 0.5 day | — |
| Semantic **datums and dimensions** into AP242 | 1–2 days | prerequisite 1 |
| Semantic **tolerances** | 1 day once unblocked | prerequisite 2 |
| The refusals (§5) | 0.5 day | — |

**What lands first, and it is not the exporter.** `Part.tolerances` and the
`FeatureControlFrame.of` lookup need neither prerequisite: they are model-layer
work, they make `bracket_gdt` say the same thing in a better place, and they
are what the exporter will consume when it can exist. **Do not start with the
exporter**, and specifically do not start with the dimensions-only exporter that
demonstrably works — that is precisely the partial dataset §5 refuses.

**Worth doing meanwhile**, from the outline's §5, and both now the drawings
seat's next tasks rather than filler:

- **A weldment example sheet.** `WeldSymbol` shipped in D5.9 and no shipped
  drawing carries one, so its four-backend coverage lives only in the test
  module. Needs a welded part in `examples/` — the kernel seat's directory, so
  it needs routing.
- ~~**More AWS A2.4 weld types and the remaining Y14.36M fields.**~~ **Both
  done.** The Y14.36M fields closed in #233; the weld family went from 8 to 13
  with the non-groove types — plug or slot, spot, seam, back or backing,
  surfacing — and `WeldGeometry` grew a `circles` field for the closed ones.
  **Two A2.4 types are deliberately left**, edge and stud: for those the
  symbol's *form* is uncertain rather than its proportions, and an edge weld
  symbol is drawn as the figure this package already uses for a square groove.
  They need somebody with the standard's text — the same shape of open question
  as Y14.36M field placement, and the same answer: do not guess a symbol a
  welder reads. See `docs/weld-non-groove-2026-09-08/`.

*`bracket_gdt`'s datum-A anchor, the third item the outline listed here, was
fixed in PR #195.*

---

*Written by the drawings seat. Toolchain claims come from running
`spikes/drawings/ap242_pmi_spike.py` against pythonocc-core 7.9.3 in the sandbox
conda environment and reading the written files back; tree claims were checked
against `main` at `2ebbf76`. Sizes are judgement, not measurement, and the two
prerequisites are outside this project's control.*
