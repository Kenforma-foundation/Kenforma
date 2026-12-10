# Drawings seat — rollover note, 2026-09-08 (b)

**This is the §7 rollover note.** The session it closes can be archived once
this merges. A note dated the same day already exists
(`seat-drawings-2026-09-08.md`); that one is the *incoming* session's
verification of its predecessor. This is the outgoing note for the work after it.

**Verified against `main` at `7cb6fb8`**, not recalled — and re-verified there
after main moved 24 commits under this note, which caught one claim going stale
(below). Where a
claim is a judgement rather than a measurement it says so.

## What closed

| | state |
|---|---|
| **D6** | closed — fast-forward rule 3 was the last item (#213) |
| **D7 design** | `docs/phase-d7-mbd-design.md`, all four of Andrew's answers (#226) |
| **D7.1** | shipped — `NamedFace.tolerance`, `Part.tolerances`, `FeatureControlFrame.of`, `geometry/tolerance.py` (#237) |
| **Weld groove family** | complete — 8 types, A2.4's eight preparations less the scarf (#231) |
| **Y14.36M fields** | complete — 8 fields plus the all-around circle (#233) |
| **Arc contract** | one convention, four backends; `angular.py` migrated (#231, #243) |
| **Weldment sheet** | `drawings/gusset_weldment.kendraw`, the first shipped drawing carrying a weld symbol (#259) |

## What D7 needs next, and from whom

**Both remaining prerequisites are outside this seat.** Re-checked on
`7cb6fb8`. Note this blocks the *exporter*, not the seat: Andrew's suppression
decision (first thing, below) is drawings work and is unblocked.

1. `STEPCAFControl_Writer` appears in `kenforma/export/step.py` **only inside
   comments** — the exporter is still vanilla `STEPControl_Writer` writing
   AP214. Until D1 commit 4e lands there is no XCAF document, and the exporter,
   semantic datums and dimensions, and the ITAR test (design doc §6, which needs
   `export_step(pmi=True)` to exist) are all blocked. **OCC seat.**
2. `XCAFDoc_GeomTolerance` is not wrapped in pythonocc-core 7.9.3 —
   `ClassNotWrappedError`. Blocks semantic *tolerances* specifically.
   `XCAFDoc_Dimension` and `XCAFDoc_Datum` are wrapped. **Not drawings work.**

Re-run `spikes/drawings/ap242_pmi_spike.py` rather than believing either.

## Open questions, with owners

- **Y14.36M field placement — Andrew.** Position *is* the field name on that
  symbol; nothing is labelled. The placement has never been checked against the
  standard's text and the module says so. **The only question this seat owns
  that is still waiting on somebody.** Everything else is decided; what is left
  is building.
- ~~`bracket_gdt`'s two frames onto the bracket part — kernel seat, in flight.~~
  **Closed: the kernel seat shipped it in #258**, between this note being
  written and being merged. `examples/bracket.kenforma` declares both
  tolerances and `drawings/bracket_gdt.kendraw` now calls
  `FeatureControlFrame.of` for each. Checked, since the second is this seat's
  file: the sheet runs, both frames resolve — `|⌖|⌀0.100 Ⓜ|A|BⓂ|C|` and
  `|⏥|0.050|` — and it exports with no skips. **D7 §8's "what lands first" row
  is therefore complete**, and nothing about the drawing side of D7 is left.

## What I know that the docs do not

- **A wrong picture is convincing.** Three defects this round were invisible to
  every assertion and obvious in a render; twice more the *rasteriser* was
  wrong about a correct sheet. Check the emitted SVG's own text before trusting
  a plot. Recipes: `docs/weld-grooves-2026-09-08/`,
  `docs/angular-arc-2026-09-08/`, `docs/weldment-sheet-2026-09-08/`.
- **`find_module` is gone in 3.12.** A meta-path finder written that way blocks
  nothing and reports every `.kendraw` as pure. Use `find_spec`.
- **Byte-identity is often the wrong bar.** Across a representation change,
  compare what is *drawn*. DXF never compares against itself (`$TDCREATE`).

## First three things

**1. Build Andrew's suppression decision** (2026-09-08, `docs/decisions.md`).
Decided after this note was drafted and **not built** — it did not fit before
the rollover, so it is handed over with its full specification rather than
half-done. It is unblocked and it is the first thing.

> Suppressing a feature whose faces carry datums or tolerances **must not
> raise**. The annotation enters a **suspended** state with a warning naming
> **both the face and the feature**; it **returns** when the feature is
> unsuppressed. A **draft export warns** and renders; a **release refuses** —
> D6's release-gate pattern.

Where it lands: `validate_datum_table` (`geometry/datum.py`) and
`validate_tolerance_table` (`geometry/tolerance.py`) stop raising for the
consumed case and mark instead; `Part._datums` / `Part._tolerances` carry the
state; `Drawing.export` / `Drawing.release` enforce the asymmetry.

Two things the specification does not settle, so decide them deliberately:
`Datum` and `Tolerance` are **frozen** dataclasses, so suspension is either a
field set through `dataclasses.replace` or a side-set on the `Part` — the
second keeps the value objects value-like; and the warning must name the
**feature**, which neither validate function is currently given, so the
suppression call site has to pass it down.

**A SPLIT face still refuses** and must keep refusing. Suspension is for a face
that is coming back; which fragment inherits a reference frame is an
engineering decision Andrew already settled (D5 §10, answer 3). Do not fold
the two together — the consumed path and the split path share a shape and
mean opposite things.

**2. D7's exporter, when prerequisite 1 clears.** Re-check it each round; it is
the gate. Then semantic datums and dimensions into AP242, then the refusals
(design doc §5), then the ITAR test. **Never a dimensions-only exporter** —
that is the partial dataset §5 exists to refuse.

**3. More A2.4 weld types** — plug, slot, spot, seam, back, surfacing, edge,
stud. They need circles and rectangles rather than arcs, so the arc contract
does not carry them; unblocked, and the smallest of the three.
