# Drawings Module — Architecture Design

**Status:** Architecture design. No code changes proposed. The six gating decisions are resolved (see "Resolved decisions" below); auto-dim rubric values are filled in by Andrew during Phase D4.
**Sponsor:** Andrew. Parts need to ship to downstream vendors as formally-released engineering drawings, with Y14.5 dimensioning and GD&T.
**Effort estimate:** ~14 weeks of focused work across 5 phases (see Roadmap).

> **Note on framing, 2026-09-07.** Kenforma is now developed independently of any
> one organisation. This document was written when a single sponsor organisation
> was assumed, and its references have been made neutral. **The decisions are
> unchanged** — only the way they are justified. Two of them rest on assumptions
> about the user that are worth re-confirming rather than inheriting: **Y14.5 as
> the locked standard** (which assumed a US-aerospace-primary market) and **the
> per-customer rubric approach** (which assumed an organisation small enough to
> have one coherent design language). Both are recorded in `docs/decisions.md`.

## What this document is

A design proposal for adding a drawings module to kenforma. The output is a structured way to produce ASME Y14.5-compliant engineering drawings from kenforma Parts, with controlled revisions, optional AI-assisted dimensioning, and high-quality release output via LaTeX/TikZ.

This is **architecture before code.** Three working prototypes (a hidden-line projection spike, a named-face propagation spike, a TikZ output spike) should land before any production code in `kenforma/drawing/` is written. Those prototypes are listed at the end.

## Standards landscape

The user-facing standard is **ASME Y14.5-2018**, Dimensioning and Tolerancing. Adjacent standards that this module must understand:

- **ASME Y14.100** — Engineering Drawing Practices (sheet layout, line conventions, title blocks)
- **ASME Y14.1 / Y14.1M** — Sheet sizes (A through E for inch, A4 through A0 for metric)
- **ASME Y14.41** — Digital Product Definition Data Practices (Model-Based Definition; relevant if MBD is eventually wanted instead of paper drawings)
- **ISO 1101 / ISO 5459 / ISO 14405** — GPS (Geometrical Product Specifications), the European/international counterpart to Y14.5

Because the primary target market is **US aerospace** (with European practice secondary), **Y14.5 is the locked-in standard for Phase D**. The module is designed so an ISO 1101 mode can be added in Phase D5+ as a swappable surface (different projection-convention symbol, different GD&T symbology where it diverges, mm-default units, ISO tolerance grades). ISO is not built until a customer asks. See "Resolved decisions" below for the full rationale.

Note for record: the original audit conversation referenced "ASTM G&D." ASTM is a materials and testing standards body and doesn't publish drawing standards. The dimensioning standard throughout this document is Y14.5.

## The five concerns a drawing system handles

Engineering drawings aren't viewport screenshots with text on top. The work splits into five concerns with very different computational character:

1. **Views.** Orthographic projections, section views, detail views, auxiliary views. Each is a 2D projection of a 3D B-rep with hidden-line treatment.
2. **Annotations.** Dimensions (linear, angular, radial, diametral, ordinate, baseline), notes, surface finish, weld symbols.
3. **GD&T.** Datum features, datum reference frames, feature control frames with geometric tolerance types and material modifiers.
4. **Sheet metadata.** Title block, revision history, BOM, sheet size, scale, projection convention.
5. **Output.** PDF (release), DXF (CAM), SVG (preview).

Each is handled by a distinct subsystem; see the module layout below.

## Where drawings live in the pipeline

A `.kendraw` file is a separate document that references one or more `.kenforma` files. Like Inventor's `.idw` vs `.ipt`. The reasoning:

- **Engineering drawings have a different lifecycle than the model.** A drawing gets formally released with a revision letter; a model is edited day-to-day. Mixing them into one file conflates two things with different change-control requirements.
- **Drawings are signed off by people who don't touch the model.** Manufacturing engineering reviews drawings; design engineering reviews models. The artifacts need to be addressable separately.
- **A part may have multiple drawings.** Detail drawing, assembly drawing, fabrication drawing — all of the same part, used in different contexts.

The `.kendraw` file is Python (consistent with `.kenforma`), imports a Part by path with explicit revision pinning (see next section), and declares views, annotations, and sheet metadata. Running a `.kendraw` produces a `Drawing` object; exporting it produces SVG / PDF / DXF.

## Revision pinning

This section captures the most important engineering-controls decision in the design.

### The three hashes

A `.kendraw` file pins three independent values when it references a part:

1. **Git ref** (`'a3b2c91'`) — the commit at which the .kenforma file was authored or last validated.
2. **File hash** (`sha256:e4d5...`) — SHA-256 of the .kenforma source text at that commit. Cheap to compute, exact.
3. **Geometry hash** (`sha256:9f81...`) — SHA-256 of a canonicalized serialization of the resulting Part after running the .kenforma file. Captures the geometric meaning independent of source formatting.

Computing the geometry hash requires defining a **canonical form** for a Part: feature list with resolved parameters in SI units, named-face manifest, B-rep topology summary (face count, edge count, named-edge map), classification metadata. Two source files that compile to geometrically-identical results must produce the same geometry hash. This is what makes intelligent fast-forwarding possible (see below).

### The fast-forward rules

When a `.kendraw` is run against a newer commit of the part file, the loader checks the three values and applies one of four rules:

| Condition | Action | Audit log |
|---|---|---|
| File hash matches → no change | Update Git ref silently | none |
| File hash differs, geometry hash matches | Update file hash + Git ref | "Source refactored; geometry unchanged" |
| Geometry hash differs, drawing-relevant geometry hash matches | Update all three hashes | "Part changed; not in any view/annotation" |
| Drawing-relevant geometry hash differs | **Hard error in released mode**; warning + update in draft mode | "Drawing references changed geometry; re-release required" |

> **Built, and at a different moment than this section assumed — D6 item 2,
> Andrew's answer, 2026-09-08.** Rules 3 and 4 are live. What changed is
> *when* they fire: not at `load_part`, which is where the check used to
> live, but at export and release.
>
> The reason is sequencing rather than difficulty. A `.kendraw` loads its
> part at the top of the file and builds its views and annotations
> afterwards, so at `load_part` time there is no annotation graph — and
> the drawing-relevant subset is exactly what the annotation graph
> defines. Nothing at that moment can distinguish rule 3 from rule 4, which
> is why the loader raised on every mismatch and why §"Drawing-relevant
> geometry hash" below called that the conservative fallback.
>
> So the three moments are now:
>
> | moment | what it does |
> |---|---|
> | `Drawing.load_part` | records the mismatch on the `PartRef` (`pinned_geometry_hash`, `geometry_changed`) and logs it |
> | `Drawing.export` | warns and renders — a draft is what you look at while deciding |
> | `Drawing.release` | rule 4 raises `PartGeometryChangedError`; rule 3 fast-forwards the pin in the `.kendraw` and logs |
>
> The comparison is `Drawing.relevance_hash()` — the drawing-relevant
> geometry hash, as a method on the object it is a property of — against
> `Drawing(pinned_relevance_hash=...)`, which the author declares. **The
> relevance pin is drawing-level, not per-part**, because relevance is a
> property of the sheet: it is the digest over what *these* annotations
> reference, across every part the drawing loads.
>
> A drawing that declares no relevance pin gets rule 4, because
> `relevance.is_relevant` treats an unknown state as not-a-match. Letting
> a sheet that never said what it was pinned to fast forward would be
> trusting a comparison nobody made — and it means every drawing written
> before this behaves at release exactly as it did.
>
> **This is a contract change, not a refactor**, and the thing it costs is
> named here rather than left to be discovered: a stale pin used to
> surface the moment the file was run, and now surfaces when the sheet is
> rendered. That was judged an acceptable trade because the hard error
> exists to stop a *released* drawing changing silently, and release is
> the one point where the annotations exist and the question is
> answerable.

The fourth condition is the engineering-controls value. A released drawing should never silently change. When a part's referenced geometry actually changes, the drawing is **stale** and requires an explicit re-release with a new revision letter. The hard error is what enforces the chain of custody between the drawing on the shop floor and what was signed off.

### Drawing-relevant geometry hash

This is the subtlest of the three. The drawing-relevant geometry hash covers only the part's features/faces/edges that this specific `.kendraw` references via its views and annotations. Computing it requires walking the drawing's annotation graph and projecting back to the part. This is real work; deferred to **Phase D6** (post-MVP). Until then, any geometry-hash mismatch is treated as drawing-relevant (conservative).

> **Done — `kenforma/drawing/relevance.py`, and `Drawing.relevance_hash()`.**
> The walk shipped in PR #134; the check that consumes it shipped with D6
> item 2 (see the callout above). "Until then" ended: a mismatch is only
> treated as drawing-relevant when the sheet declared no relevance pin, or
> when the pin says the referenced subset really did move.

### Draft vs released modes

- **Draft mode (default during authoring).** Hash mismatches log a warning and the loader updates the pinned hashes automatically. Andrew can iterate freely.
- **Released mode (`Drawing.release(revision='A')`).** Hash mismatches are hard errors. The drawing is frozen; the only way forward is a new revision.

The `Drawing.release()` call creates an immutable artifact: a snapshot of the current part hashes plus the drawing state plus the revision letter. The release goes into the .kendraw file as a structured comment block that the loader respects. Subsequent edits without bumping the revision letter raise an error.

> **Superseded in part by Andrew's D6 Q3** (`docs/phase-d6-outline.md` §4; built in `kenforma/drawing/revision.py`). Two claims in the paragraph above no longer hold. **Revision letters are recorded, never gating** — `release()` does not refuse to overwrite an already-released revision and there is no sign-off chain, so "subsequent edits without bumping the revision letter raise an error" is not the behaviour. And the **history is declared in the `.kendraw`** through `Drawing.revise()` rather than written back into it as a generated comment block: rendering does not mutate the author's file, and D4.1 already autocommits that file on render, so a second history written inside it could disagree with the one git keeps. What does survive is the hash check: the hard error on a *stale* drawing is a property of the drawing-relevant geometry hash (`kenforma/drawing/relevance.py`), and the two were bundled in this paragraph only because they arrived together.

### Solver determinism subsection

kenforma's assembly mate solver is iterative and can converge to mate-equivalent but transform-different solutions depending on warm-start state. For the geometry hash to be stable, the canonical form is defined **at the level of named-face topology and dimensions**, not absolute poses. A drawing's geometry doesn't care which way an unconstrained free instance rotates around a redundant axis.

Concretely, the canonicalization rules:

- Mate residuals are rounded to a tolerance (1e-9 m / 1 nrad) before hashing.
- Transform components along under-constrained DOFs are omitted from the hash.
- Order-dependent fields (the order of free instances in the solve) are sorted by instance name before hashing.

These rules need to be implemented and tested rigorously; that work belongs in a separate **canonical-form design doc** that follows this one.

### File format example

```python
# bracket_dwg.kendraw

from kenforma.drawing import Drawing, Sheet, ReleaseInfo

# Pinned reference to the part at a specific commit.
part = Drawing.load_part(
    'parts/bracket.kenforma',
    git_ref       = 'a3b2c918',
    file_hash     = 'sha256:e4d5f8c2...',
    geometry_hash = 'sha256:9f81a7c4...',
)

# ... drawing definition ...

# Release block: drawing is frozen unless this is removed or revision bumped.
__release__ = ReleaseInfo(
    revision = 'A',
    date     = '2026-05-13',
    author   = 'Andrew Duggleby',
    notes    = 'Initial release for vendor RFQ.',
)
```

## The geometric input problem

Engineering drawings need **clean B-rep edges** to project. kenforma's primary kernel is SDF-based; that's wrong for drawing generation.

Computing edges, faces, and silhouettes from an SDF is research-grade (ridge/valley detection on the gradient, CVT-based feature-preserving mesh extraction). Computing them from a B-rep is mature — every CAD kernel does it.

So: **the drawings module consumes the same OCC B-rep that the STEP export produces.** The B-rep is the source of truth for both. If STEP export fails for a part, drawings can't be generated for it either. This isn't a limitation — it's correct factoring. The OCC kernel is where edges live; drawings and STEP both consume edges.

A consequence worth noting: **drawings work itself validates the OCC B-rep.** Spike 2 (OCC hidden-line projection on a shipped STEP file) is functionally an end-to-end check that the OCC kernel is producing the edges we expect for kenforma parts. If `HLRBRep_Algo` yields clean projected edges, the B-rep underneath is sound. We don't need a separate external-CAD validation gate before starting drawings work — the drawings pipeline IS the validation. This unblocks Phase D1 / Spike 2 from waiting on the Tier 3.4b NX validation cycle.

The projection pipeline:

1. Drawing requests a view of a part at a specified projection (front/top/right/iso/section/detail).
2. Drawing module asks the STEP export pipeline for the OCC TopoDS_Shape.
3. Module runs OCC's `HLRBRep_Algo` (Hidden Line Removal) on the shape from the view's projection direction.
4. Module gets back classified 2D edge lists: visible-sharp, visible-smooth, hidden-sharp, hidden-smooth, outline.
5. Module renders these into the view's 2D coordinate system with appropriate line styles per Y14.100.

This is all using OCC's built-in capabilities. No new geometry kernel work needed for views.

## Named faces — the prerequisite

GD&T cannot work without named faces on the model. A feature control frame says "the position of feature X relative to datums A B C." Datums A, B, C are **named geometric features on the model**, not strings on the drawing. Without somewhere to attach datums, GD&T is just rendered text — not machine-readable, not validatable, not usable for downstream Model-Based Definition workflows.

kenforma doesn't have named faces today. The SDF doesn't know "the top face" from "the bottom face"; the user can't say `bracket.face('mounting_face')`. Adding named faces is **mandatory infrastructure** for proper drawings.

The scope of the named-faces project, summarized here but deserving its own design doc:

- Face tagging at feature creation. `extrude()` produces a body with named faces (`'top'`, `'bottom'`, `'side_0'`, `'side_1'`, ...).
- Tag propagation through booleans. A `cut_extrude` doesn't destroy the host body's face names; it adds new names for the cut walls and may split named faces (e.g. cutting through `'top'` produces `'top.split_0'` and `'top.split_1'`).
- User-facing rename API. `bracket.face('top').rename('mounting_face')`.
- Tag survival across STEP export. The OCC face tags need to roundtrip through STEP face annotations so the drawing module can map B-rep faces back to named features.
- Tag survival across assembly. A named face on an instance is addressable as `assembly.instance('inlet').face('mounting_face')`.

Effort estimate: ~2 weeks. This is **Phase D1** below.

### Propagation rules (validated by Spike 3)

`spikes/drawings/named_face_propagation.py` validated the propagation logic against a 5-feature representative part and a 20-feature stress test. The 20-feature stress test produced 163 active faces with **maximum identifier depth 3 segments and maximum length 28 characters** — well under the 5-segment/50-character usability thresholds. Propagation does not combinatorially explode.

Four design refinements from the spike:

1. **Three-level naming.** Users use human-friendly aliases (`mounting_face`); feature-relative identifiers (`extrude_0.bottom.split_1`) are the underlying truth; aliases are a thin lookup layer.
2. **Face status must be tracked** (active / split / removed / interior / merged), not just identifier existence. The registry is append-only in identifiers; status transitions in place. A stale reference returns a precise diagnostic (`FaceWasSplitError` with the piece identifiers; `FaceWasRemovedError` naming the feature that ate it) rather than a vague 'not found'.
3. **Split faces inherit their original creator**, not the splitter. (Caught as a real bug while writing the spike: if `created_by` is overwritten on split, then patterning a cut feature accidentally patterns all the unrelated host-body faces it happened to split.) `created_by` means "the feature that originated this face" and is set once at face birth.
4. **Pattern instances get their own namespace.** Instance 0 keeps original names; instances 1..N-1 are namespaced as `pattern_N.instance_K.{original}`. The user-facing API papers over the asymmetry with `part.pattern(N).instance(K).face('top')`.

Three open issues for Phase D1 production work:

- **Split counts come from geometry.** The spike defaults to "a cut splits a face into 2 pieces." Production needs OCC to report the actual piece count (which can be 1 for annular cuts, 3+ for cuts that loop back). This is the only place where the propagation logic is genuinely OCC-dependent.
- **Merged faces are exempt from the usability threshold.** Their raw identifiers (`boolean_union_5.merged(extrude_4.bottom,extrude_0.top.split_1)`) are intentionally ugly. The GUI's named-face panel should mark MERGED-status identifiers as "needs alias" with a rename affordance, not try to shorten the raw form.
- **Child-vs-descendant lookup needs distinct APIs.** Direct children (`split_0`, `split_1`) vs all transitive pieces (`split_0.split_0`, etc) — `part.face('X').children()` and `part.face('X').descendants()` should be separate methods.

## Module layout

```
kenforma/
  geometry/                ← NEW: named geometric features (Phase D1)
    face.py                ← NamedFace, FaceTag, propagation through booleans
    edge.py                ← NamedEdge, derived from named-face intersections
    datum.py               ← Datum (label + DatumFeature reference)
    canonical.py           ← canonical-form serialization for geometry hash

  drawing/                 ← NEW: the drawing module
    document.py            ← Drawing class — top-level container
    sheet.py               ← Sheet (size, scale, projection convention, title block)
    release.py             ← ReleaseInfo, hash checking, fast-forward rules

    view/
      orthographic.py      ← top/front/right/iso projection via HLRBRep_Algo
      section.py           ← section view through a cutting plane
      detail.py            ← zoomed detail view with source-region circle
      auxiliary.py         ← perpendicular-to-face projection
      _hidden_line.py      ← HLRBRep_Algo wrapper, edge classification

    annotation/
      dimension.py         ← Linear, Angular, Radial, Diametral, Ordinate, Baseline
      tolerance.py         ← LimitTol, BilateralTol, UnilateralTol
      gdt.py               ← FeatureControlFrame, DatumReference, Tol enum, Modifier
      note.py              ← Notes, surface finish (Y14.36M), weld symbols (AWS A2.4)

    autodim/               ← AI-assisted dimensioning (Phase D4)
      intent.py            ← DimensionIntent — structured output from semantic phase
      semantic.py          ← LLM-driven semantic phase (asks questions, proposes scheme)
      layout.py            ← deterministic 2D layout phase (collision avoidance, leader routing)
      rubric.py            ← the owner's house conventions; per-customer document

    layout/
      _placement.py        ← view placement on sheet (manual + future auto)
      _leader.py           ← leader-line routing around obstacles
      title_block.py       ← title-block template engine

    backend/
      svg.py               ← Native SVG (preview, fast, no deps)
      latex.py             ← LaTeX/TikZ (release, slow, requires TeX Live)
      dxf.py               ← DXF via ezdxf (CAM)
      _backend_base.py     ← BackendBase ABC; Drawing is backend-agnostic
```

## Author-facing API

A `.kendraw` file looks like this:

```python
# bracket_dwg.kendraw
from kenforma.drawing import Drawing, Sheet
from kenforma.drawing.view import OrthographicView, SectionView
from kenforma.drawing.annotation import LinearDimension, FeatureControlFrame
from kenforma.drawing.annotation.gdt import Tol, Modifier
from kenforma.drawing.annotation.tolerance import LimitTol

part = Drawing.load_part(
    'parts/bracket.kenforma',
    git_ref       = 'a3b2c918',
    file_hash     = 'sha256:e4d5f8c2...',
    geometry_hash = 'sha256:9f81a7c4...',
)

d = Drawing(sheet=Sheet.B(scale='1:2', projection='third_angle'))

# Views — positions are sheet-relative (mm from lower-left)
front = d.view(OrthographicView(part, projection='front', pos=(50, 100)))
top   = d.view(OrthographicView(part, projection='top',   pos=(50, 200)))
right = d.view(OrthographicView(part, projection='right', pos=(150, 100)))

# Linear dimension — references named edges on the part, projected through the view
d.annotate(LinearDimension(
    from_     = front.endpoint(part.named_edge('bottom_left')),
    to_       = front.endpoint(part.named_edge('bottom_right')),
    tolerance = LimitTol(plus=0.005, minus=0.005),
))

# GD&T — references named datums on the part
d.annotate(FeatureControlFrame(
    feature           = front.face(part.named_face('mounting_face')),
    tolerance_type    = Tol.POSITION,
    tolerance_value   = 0.1,
    material_modifier = Modifier.MMC,
    datums            = ['A', 'B', 'C'],
))

# Export — backend selection is per-call
d.export('bracket_dwg.svg')                        # SVG preview
d.export('bracket_dwg.pdf', backend='latex')       # LaTeX/TikZ release
d.export('bracket_dwg.dxf')                        # DXF R12 for CAM
d.export('bracket.dxf', backend='dxf2013')         # DXF R2013 ASCII
d.export('bracket.kf1dwg', backend='kf1dwg')       # first-slice KF1DWG
```

Notes on this API:

- **Views own a 2D coordinate system.** `front.endpoint(...)` returns a 2D point in sheet coordinates by projecting the 3D point of the named edge through the view's projection. Dimensions live in 2D sheet space; the back-pointer to the named edge preserves their geometric meaning across part edits.
- **Sheet positions are explicit, not auto-laid-out.** Auto-layout is famously hard; commercial CAD struggles. Starting explicit with optional `Sheet.auto_layout_views()` later is the right phasing.
- **Drawings re-run the .kenforma file** to get the part. They don't snapshot it. When Andrew updates the part, views update; annotations remain anchored to named features. If a named face is deleted, the drawing loader raises a hard error.
- **`Drawing` is the entry-point class**, mirroring `Part`. One `Drawing` object per `.kendraw` file.

## Backend strategy

This is where the LaTeX/TikZ decision lands.

**Two backends, deliberately.**

### Native SVG backend (Phase D2, primary authoring path)

Python-only. No external dependencies. Generates SVG directly via the `Drawing` object walker.

- **Fast.** Sub-second renders.
- **Suitable for screen preview** in the kenforma GUI and for sharing low-stakes drawings.
- **Not suitable for release.** Limited typography, no precise text metrics, font availability varies across viewers.

This is the always-available default. The GUI calls this on every edit to show the user what their drawing looks like.

### LaTeX/TikZ backend (Phase D5, release path)

Generates `.tex` source as TikZ; shells out to `pdflatex` to produce PDF.

- **Release-grade typography.** Math symbols, GD&T symbols (via a custom TikZ library for Y14.5 glyphs), precise font metrics, proper kerning.
- **Vector output, infinitely zoomable, with PDF metadata.**
- **`.tex` source is text** — diffable in Git, reviewable in pull requests, version-controllable like code.
- **Slow.** 5–30 seconds per drawing for typical engineering content.
- **Requires TeX Live as a runtime dependency.** Acceptable for Andrew's workstation; not for shop-floor deployment.

The LaTeX backend is the **release path**. Andrew authors with SVG previews, runs LaTeX for the final release artifact, commits both `.kendraw` and `.tex` to Git, ships the `.pdf` to vendors.

There's a real architectural benefit to having LaTeX as one backend: **it forces the internal representation to be rigorous.** If you can describe a feature control frame correctly in TikZ, you've understood it correctly. The drawing module's internal `Drawing` model has to be precise enough that LaTeX can render it without ambiguity. Sloppy thinking shows up as broken TikZ output. The discipline is good for the codebase.

### Backend-shared internal representation

Both backends consume the same internal `Drawing` object. The object is a structured tree:

```
Drawing
  Sheet (size, scale, projection, title_block)
  Views: list of View
    OrthographicView | SectionView | DetailView | AuxiliaryView
      origin (sheet coords), scale, projection, hidden_line_data
  Annotations: list of Annotation
    Dimension | FeatureControlFrame | Note | SurfaceFinish | WeldSymbol
    each carries back-pointers to NamedFace / NamedEdge on the Part
  ReleaseInfo (revision, date, author, notes, hash snapshot) | None
```

This shape decouples the data from the backend. Adding a new backend (e.g., raw PostScript, native CAD format) is a self-contained project that doesn't touch the rest of the module.

### TikZ custom library scope

The LaTeX backend needs a TikZ-side library implementing:

- Dimension lines (extension lines, witness lines, dimension lines, arrowheads per Y14.2)
- Y14.5 GD&T symbols (position, flatness, perpendicularity, parallelism, runout, profile, etc. — 14 symbols total)
- Feature control frame layout (segmented box with proper internal spacing)
- Datum target symbols
- Projection convention symbols (first-angle / third-angle indicators)
- Title block per Y14.1
- Section line patterns (Y14.2)

Call this 3–4 weeks of TikZ library development. There's precedent (`circuitikz`, `pgfplots`) for engineering-domain TikZ libraries. There's not, to my knowledge, a complete Y14.5 TikZ library available open-source — building this is a real contribution.

**Architectural pattern (from Spike 1).** TikZ Spike 1 (see `spikes/drawings/`) validated TikZ viability and revealed a non-obvious composition constraint: nested `tikzpicture` environments inside feature-control-frame cells fail with TeX font-stack errors. The working pattern is **at-position drawing macros** — each primitive takes `(x, y)` and draws into the current TikZ scope at that location:

```tex
\newcommand{\symPositionAt}[2]{%
  \draw[line width=0.2mm] (#1,#2) circle (1.2mm);
  \draw[line width=0.2mm] (#1-1.8mm,#2) -- (#1+1.8mm,#2);
  \draw[line width=0.2mm] (#1,#2-1.8mm) -- (#1,#2+1.8mm);
}
```

The Y14.5 library is therefore a flat set of `\symXxxAt{x}{y}` macros for individual glyphs plus composite at-position macros (`\fcfAt`, `\datumAt`, `\dimLinearAt`). This matches how the production system thinks about layout anyway — the layout phase computes positions, then asks TikZ to draw there.

**GD&T symbols are constructed, not font-loaded.** Spike 1 also confirmed that GD&T glyphs can be drawn from TikZ primitives (a circle + cross for position, a circle + slash for diameter, etc.) at acceptable visual quality. This eliminates the deployment concern of finding/licensing a Y14.5 symbol font.

### Why not just LaTeX?

The "skip SVG, go straight to LaTeX" alternative was considered. Rejected because:

- Interactive authoring with 5–30s render times is unworkable. Andrew needs to see his drawing change in <1s when he tweaks a dimension.
- Shop floor / vendor regeneration shouldn't require TeX Live. The PDF is the artifact; the `.tex` is the canonical source; but a vendor receiving a `.kendraw` from Andrew shouldn't need a TeX install to regenerate the drawing if it's been updated.
- The SVG-then-LaTeX split forces the internal model to be backend-agnostic, which has compounding architectural value.

## Auto-dimensioning

This is the most novel piece of the design. The framing matters because most "AI in CAD" proposals are misaligned with what AI is good at; this one isn't.

### The wrong framing

"Train a neural net on what a part needs for auto dimensions." Rejected because:

- No clean training distribution exists. Parts vary enormously by industry, customer, shop conventions.
- Training on a public CAD-drawing corpus would teach the model average commercial-grade conventions — which is what Andrew specifically doesn't want for these parts.
- A trained model is opaque: when it gets it wrong, you can't debug it; you have to retrain. Engineering controls require explainability.

### The right framing

**Dimensioning is a constraint satisfaction problem with style preferences.** A complete dimension scheme satisfies five requirements:

1. **Manufacturability** — every feature reachable by the manufacturing process needs enough dimensions to make it.
2. **Reference frame consistency** — dimensions chain from datums, not float around arbitrarily.
3. **Tolerance accumulation control** — choosing chain vs baseline vs GD&T is an engineering decision with downstream consequences.
4. **Readability** — dimensions shouldn't cross each other, double up, or violate Y14.5's leader-line rules.
5. **Non-redundancy** — Y14.5 explicitly prohibits redundant dimensions.

Requirements 1–3 are **engineering decisions**. 4–5 are **layout decisions**. They have very different AI fits.

### Two-phase architecture

**Phase A (semantic) — LLM with structured tool use.**

The drawing module computes a feature inventory of the part (holes, pockets, bosses, named faces, datums-already-declared). It hands this to an LLM along with the owner's dimensioning rubric (see below). The LLM:

1. Asks a small number of disambiguating questions ("What's the primary functional datum for this part?", "Is this a precision component or general-purpose?", "What's the inspection method?")
2. Proposes a structured `DimensionIntent` object — which features get which dimension types, what tolerance class, what datums apply.
3. The user reviews and corrects in the GUI. The LLM is good at recognizing the *kind* of part; the user makes the final call.

**Phase B (layout) — deterministic algorithm.**

Takes the `DimensionIntent` plus the geometric constraints plus the sheet space, produces actual 2D placement. This is the well-studied problem of automatic dimensioning layout — force-directed positioning, mixed-integer programming for assignment, A* for leader routing around obstacles. The literature goes back to the early '90s. Implementation, not research.

The phase boundary is what makes this tractable: the LLM doesn't have to know how to avoid leader-line collisions; the layout algorithm doesn't have to know about GD&T conventions.

### The house rubric

The system prompt for Phase A contains a per-customer rubric capturing house conventions. Example fragments:

- "For rocket-engine components, the primary datum is the bore axis unless explicitly overridden."
- "Hole patterns get position tolerance MMC from the bore datum."
- "Mating faces get surface profile tolerance, not flatness + position."
- "Inspection is CMM-default; favor GD&T over linear dimensioning with tight tolerances."
- "Threaded holes follow the organisation's internal thread-spec table (link)."

This rubric is **not** a kenforma-distributed file. It's per-customer; each organisation drops their own into `~/.kenforma/autodim_rubric.md` or similar. As Andrew uses the system, his corrections feed back as few-shot examples that extend the rubric.

This approach works because **the target organisation is small.** A company of a few dozen engineers with a consistent design language can write a 5-page rubric that captures its conventions. An automotive OEM with thousands of engineers can't, which is why commercial CAD's auto-dimensioning is so bad. kenforma can be better here precisely because the user is small enough to have a coherent design culture. **This is an architectural bet on organisation size, not a detail** — see the note on framing at the head of this document.

### Hard requirement: ITAR-safe execution

Any LLM call from kenforma that ships part geometry to a hosted API service is potentially an ITAR violation depending on the part. For the aerospace parts kenforma targets this is not hypothetical.

**Auto-dimensioning must run on a local LLM (Ollama) by default.** The pending Ollama integration item in the audit (~2hr) is directly on the critical path here:

1. Ollama integration lands first as a generic LLM backend in kenforma.
2. Auto-dimensioning's Phase A is built against the local-LLM interface.
3. Cloud LLM (Anthropic API, OpenAI, etc.) becomes a non-default opt-in for uncontrolled parts only, with an explicit `allow_cloud_llm=True` flag and a confirmation prompt.

The classifications metadata already on the Part (`UNCONTROLLED` / `ITAR CONTROLLED`) is the gate. If the Part is classified, the cloud-LLM path is disabled at the API level. This is the same pattern as `export_step(part, allow_itar=False)`.

### Model choice

For Phase A, a mid-sized local model (Llama 3.1 70B, Mistral Large, Qwen 2.5 72B) running on Andrew's workstation should be sufficient. The task is structured-output generation given a feature inventory and a rubric — it's not asking the model to invent new physics. Smaller models (8B–13B) probably can't handle the GD&T semantics reliably; that needs empirical validation.

For Phase B, no model. Pure algorithm.

## Drawing-as-data

Once `.kendraw` files produce structured `Drawing` objects, those objects are queryable programmatically. This is real value once a project has 50+ parts and manual tracking gets painful. Example queries:

- "Show me every drawing where this part appears."
- "List all GD&T tolerances tighter than 0.005 across the parts library."
- "Find drawings that reference a now-deleted named face." (Detects stale drawings before they fail at release time.)
- "Compute the total tolerance stack for this assembly across all its detail drawings."

This isn't a separate module; it's an emergent capability of having structured `Drawing` objects with back-pointers to model geometry. The API design just needs to ensure the back-pointers are addressable and serializable.

## Roadmap

Total: ~14 weeks of focused work. Each phase ships a working artifact; no phase is "preparation for a later demo."

### Phase D1 — Named faces ✅ Done (May 2026)

Original scope:
- Face tagging at feature creation
- Tag propagation through booleans, splits, patterns
- Rename API
- Tag survival across STEP export (OCC face annotations)
- Tests against the existing 26 shipped examples

**Status:** complete through Commit 4c, with Commit 4d (boolean
primitives + mirror) and Commit 4e (STEPCAFControl_Writer migration
+ named-face attribute attachment + G1 continuity hints) deferred.
The deferred sub-commits are not blocking Phase D2: named faces
work as Python-side data attached to the Part, and the STEP
exporter produces geometrically complete B-reps for every kenforma
example part (validated end-to-end by Spike 2 — OCC HLR projection
on bracket, coffee_mug, pipe_reducer, b165_flange).

What's in place:
- `kenforma.geometry` package with `FaceStatus`, `NamedFace`,
  `FaceRegistry`, plus alias validation and exception types
- Propagators for every feature kind in shipped code (sketch,
  extrude, revolve, sweep, cut_extrude, cut_revolve, cut_sweep,
  pattern_linear, pattern_circular, mirror, union, intersection,
  difference, smooth_union)
- Part integration: from-scratch rebuild on every feature mutation;
  named-face API surface (`named_faces`, `named_face`, `rename_face`,
  `aliases`, ...); aliases survive undo and suppress
- STEP exporter now handles closed-loop-of-lines sketches, every
  pattern kind, sweeps (cone/cylinder dispatch), and all the
  boolean primitives via the existing `_fuse`/`_cut` helpers
- Spike 2 validates the full pipeline: kenforma → STEP →
  STEPControl_Reader → HLRBRep_Algo → SVG, with all four parts
  producing geometrically correct projections

What's deferred (Commit 4d-4e):
- Boolean primitives (`union`, `difference`, `intersection`,
  `smooth_union`) and `mirror` are wired to dispatch but unused by
  the shipped parts. They'll be exercised when a real part needs
  them; the implementation is well-understood.
- STEPCAFControl_Writer migration would attach named-face
  identifiers as TDF_Label attributes on each TopoDS_Face, making
  the names survive into the STEP file and round-trip through
  other CAD systems. Phase D2 doesn't need this — names live as
  Python-side data on the Part — but it's the right finish for
  Phase D1 when there's a downstream consumer that benefits.
- G1 continuity hints on tangent edges would shift some edges
  from the `_sharp` to `_smooth` HLR categories. Purely a styling
  refinement; not blocking.

**Deliverable:** `kenforma.geometry.face` and `kenforma.geometry.registry`
modules. Real shipped parts populate sensibly:
  bracket: 11 named faces (after pattern_linear)
  coffee_mug: 10
  pipe_reducer: 12
  b165_flange: 19 (after pattern_circular)
Suite: 1113 passed, 25 skipped, 0 failing. Spike 2 produces
readable SVG projections of all four parts.

### Phase D2 — Basic orthographic views + linear dimensions ✅ Done (May 2026)

- `Drawing`, `Sheet`, `OrthographicView` classes
- `HLRBRep_Algo` integration for hidden-line projection
- Linear dimensions between two view points
- SVG backend only
- Title block as literal SVG template
- Explicit view placement

**Deliverable:** working `.kendraw` → `.svg` pipeline for single-part detail drawings with linear dimensions. Andrew can preview but not yet ship to vendors.

**What landed**, by commit (HEAD `3421096` and follow-ons):

- **Commit 0** (design): `docs/phase-d2-drawings-design.md` — ten locked decisions, six-commit implementation plan, risk register.
- **Commit 1**: data model (`Sheet`, `Drawing`, `DrawingMetadata`, `PartRef`, `ReleaseInfo`, `Tolerance` family). 98 tests.
- **Commit 2**: loader + CLI. `Drawing.load_part(__file__, path, file_hash=...)` resolves paths, computes SHA-256, warns + autorewrites stale pins (or raises in strict mode). `kenforma draw <path>` subcommand on the existing binary. Minimal SVG placeholder. 39 tests.
- **Commit 3**: HLR projection production code. `project_part(part, look_dir)` lifts Spike 2 into production. `HiddenLineData` with five Y14.2 categories + face_to_polylines map + bbox. `OrthographicView` with lazy HLR cache. `ViewPoint` (symbolic 2D point, frozen, equal-by-value). 35 pure-Python tests + OCC-gated end-to-end.
- **Commit 3.5** (first attempt at face binding): used `HLRBRep_HLRToShape.*Compound(face)` per-source overloads. Documented as resolved in the design doc — didn't actually work on Andrew's pythonocc 7.9.3 (overloads wrapped but no-op). The triage spike `spikes/drawings/diagnose_face_binding.py` confirmed: 50 successful calls returning zero edges.
- **Commit 3.6** (the working strategy): 2D coordinate matching. Project each input face's 3D bbox corners through the same HLR projector to get a 2D bbox; bin each output polyline into the face whose 2D bbox contains its midpoint. Smaller-area bbox wins on overlap (handles nested geometry like hole-in-plate). After fixing a `NamedFace.__hash__` regression (D1's plain `@dataclass` was unhashable in production use — the test mocks were frozen), all 23 OCC tests pass on Andrew's machine.
- **Commit 4**: SVG backend + Y14.1 title block. `Backend` ABC with canonical render order. `SVGBackend` — mm coordinates throughout, engineering Y-up via single outer transform. Y14.2 line styling. Mustache-style `{{slot}}` title-block template engine; built-in 180×50 mm Y14.1 template in lower-right corner. 68 tests.
- **Commit 5**: `LinearDimension`. Y14.5-style layout (extension lines with gap + overshoot, dimension line, filled arrowheads, value text rotated and normalized to [-90°, +90°]). Three tolerance suffix forms (`±0.005`, `+0.010 / -0.005`, `+0.020 / -0.000`). Default-tolerance flow with export-time audit warning. View/Annotation ABCs refactored into `_abc.py` to break a circular import. Two bug fixes in Commit-3 corner/centroid helpers surfaced and resolved. 30 tests.
- **Commit 6**: `drawings/bracket.kendraw`, `drawings/coffee_mug.kendraw`, `tests/test_drawing_examples.py` — re-runs every shipped `.kendraw`, validates SVG is well-formed XML with title block + view + dimensions. Phase D2 closeout.

**Suite at closeout:** 1239 passed in sandbox, 23 passed locally with OCC, 7 skipped (the OCC-gated and example tests when OCC isn't installed). No regressions; D1's 253 tests still pass after the `NamedFace.__hash__` refinement.

**Known limitations carried into D3:**

- **Face binding drift — retired 2026-09-06.** ~~Commit 3.6's positional
  pairing of OCC's `TopExp_Explorer(FACE)` traversal order with D1's
  `face_registry.active_faces()` order is fragile.~~ There is no positional
  pairing left in production, and has not been since Phase D4.2.a:
  `kenforma/drawing/view/_hidden_line.py::_build_face_index` collects the OCC
  faces, asks `binding.expected.expected_attrs` what each `NamedFace` should
  look like, extracts each OCC face's real surface with
  `binding.occ_attrs.occ_face_attrs`, and hands both to
  `binding.match.assign_matches`. Order is never used. The specific symptom
  named here is gone too: bracket's four `HolePattern` instances each bind to
  their own cylinder (asserted by
  `tests/test_drawing_binding_occ.py::test_bracket_still_binds_its_four_hole_walls`)
  and b165_flange's eight bolt-hole walls bind to eight distinct cylinders.
  Measured by the seat-2 audit: **71 → 265** distinct OCC faces bound of 510
  named across the shipped examples, duplicate claims **30 → 0**.

  Binding is not finished, but the remaining gaps are different in kind from
  the one this paragraph described — they are missing *predictions*, not
  mispaired ones. They are ranked by face count in
  **`docs/face-binding-status.md` §3**: sweeps predict no geometry at all,
  revolve laterals carry an axis but no radius, through-cut floors that the
  depth-equality heuristic misses, `.lateral` for ellipse and annular
  profiles, and non-circular cut profiles. Read §3 rather than this
  paragraph.
- Linear dimensions anchor to face *centroids* (bbox-centers), not to feature edges. `NamedEdge` arrives in D3 and lets dimensions anchor to `top_edge.start_point` etc. for true edge-to-edge dimensions.
- Only one view per drawing in the shipped examples — multi-view layout is D3.
- No PDF or LaTeX output — D3 and D5 respectively.
- The first `.kendraw` author has to know the bracket's NamedFace identifiers by reading the D1 propagation code; an inspector view in the UI to enumerate them is a D3+ ergonomic win.

### Phase D3 — Multi-view layout + all dimension types + PDF output ✅ Done (May 2026)

- Section views (cutting plane intersection)
- Detail views (zoomed callouts)
- Radial, diametral, angular, ordinate, baseline dimensions
- PDF export via reportlab
- Hidden-line treatment (dashed lines for occluded edges)

**Deliverable:** kenforma can produce a recognizable engineering drawing. Still no GD&T or LaTeX.

**Status:** complete. Thread A (face binding by attribute matching, then
`NamedEdge`) closed at `b4e143c`; Thread B (multi-view auto-layout, section
views, detail views, radial/diametral/angular/ordinate/baseline dimensions)
closed at `6fa68d9`; Thread C (PDF backend through reportlab, including views,
annotations and the title block) closed at `22b0d45`, which closes the phase.
The face binding shipped here is attribute matching, not the
binding-by-geometric-provenance fix the D2 limitation above calls for — that
limitation is still open. See `docs/phase-d3-drawings-design.md`.

### Phase D4 — Auto-dimensioning ✅ Done (May 2026)

- Ollama integration (separate audit item, prerequisite)
- `DimensionIntent` structured output
- LLM-driven Phase A (semantic)
- Deterministic Phase B (layout)
- House rubric template
- GUI integration: a "Suggest dimensions" button that walks Andrew through the questions

**Deliverable:** Andrew clicks "Suggest dimensions" on a part with no dimensions; system asks 3–4 questions; produces a complete dimensioning scheme; Andrew reviews and accepts/edits.

**Status:** shipped as a CLI, not as a button, and without the Ollama
prerequisite. D4.1 autocommit on `kenforma draw` at `3a04f90`; D4.2 feature
catalog, the diametral / linear / baseline / pattern-position rules, the layout
pass and the `kenforma autodim` CLI across `0945661`–`633b0b1`; D4.3 optional
Claude polish behind `--ai`, default off, at `8280a02`.

Every item from the original scope has now shipped. The GUI **Suggest
dimensions** surface landed in PR #12 (`Ctrl+Shift+D`, worker-threaded, with the
AI-polish checkbox gated on classification), **layout collision detection** in
PR #16, and the per-customer **rubric loader** in PR #13 (`--rubric`,
`--init-rubric`, an 11-convention scaffold). Ollama was superseded — the AI seat
built a provider interface first, and `kenforma/ai/` shipped in PR #8
(`docs/decisions.md`, 2026-09-06).

**The edge-on anchor bug is fixed (PR #23).** Span dimensions used to anchor on
their two bounding faces' centroids, in the view `linear_rule` picks — which is
exactly the view where those faces are edge-on, project to a line, and have no
centroid. Four of `bracket`'s nine intents could not render, including both
plate-envelope dimensions, and `export` caught each failure and carried on, so
it read as success.

Spans now anchor on a bounding **edge** of each face. `NamedEdge` resolution
goes from the OCC edge's 3D point straight through the view's projector with no
HLR visibility lookup, so it works for an edge-on face and a back-facing one
alike — including `Boss1.side_1`, which resolves in no orthographic view at all.
**All nine intents now resolve and render, and every rendered value matches its
stated comment.** Two position dimensions became `BaselineDimension`s in the
same change: as `LinearDimension`s they measured a straight-line diagonal and
would have rendered 26.941 mm while claiming 19.050 mm, so fixing the anchor
alone would have shipped a wrong number.

`autodim_for_kendraw` also landed (PR #23) as the single entry point returning an
`AutodimRun`, with `run_autodim_subcommand` a printer over it, so the UI no
longer parses formatted text and the author's `.kendraw` executes once.

**The export-skip semantics are settled and shipped (PR #29).** The same class
of failure had reached the module from the other end: `coffee_mug.kendraw` was
shipping with its only dimension missing, its `LinearDimension` anchored on
`Handle.top` / `Handle.bottom` centroids in a front view where the face is
edge-on. QA's new drawings sweep caught it on its first run — the per-file tests
had passed all along, because a drawing can render, be well-formed, carry a title
block and still have lost half its dimensions.

The two backends had also been failing differently: SVG caught `UnboundFaceError`
per annotation and rendered on with `result.success` still `True`, while PDF had
no per-annotation catch and the same anchor killed the whole render. Whether a
bad anchor costs you the sheet is a design call; that it depended on which format
you asked for was not.

Andrew's decision, 2026-09-06, now implemented: **both backends keep rendering
and record the skip in the result**, with a **strict mode** that turns a recorded
skip into an error for CI. `coffee_mug.kendraw` is re-anchored off the handle's
side faces and renders **66.040 mm**. The sweep can now assert on the result
rather than scraping logs and grepping the SVG for placeholders, and **no xfails
remain in the repo** — `tests/test_drawings_sweep.py` keeps the machinery with
empty tables, so the next known-broken drawing is registered with a named cause
instead of quarantined.
the fix lands.
`docs/phase-d4-1-drawing-autocommit-design.md`,
`docs/phase-d4-2-a-feature-catalog-design.md` and
`docs/phase-d4-3-ai-polish-design.md`.

### Phase D5 — GD&T + LaTeX/TikZ backend (~4 weeks)

The hardest phase. GD&T semantics + the TikZ Y14.5 library + LaTeX backend all interlock.

- Datum declarations on the part (`part.named_face('mounting').as_datum('A')`)
- `FeatureControlFrame` with full Y14.5 entity model
- Material modifiers (M, L, S)
- Composite frames
- Datum target symbols
- TikZ library for Y14.5 symbols and dimension styles
- LaTeX/TikZ backend
- ASCII rendering of GD&T symbols in the SVG preview (fallback for non-LaTeX environments)

**Deliverable:** kenforma produces release-grade engineering drawings with full GD&T, output via LaTeX/TikZ as vector PDF.

### Phase D6 — Drawing-relevant geometry hash + DXF + BOMs + revisions (~2 weeks)

- Walk drawing's annotations to compute drawing-relevant geometry hash
- Fast-forward rule (3) becomes functional
- DXF export via ezdxf
- Assembly drawing BOM
- Revision block + change tracking
- Surface finish symbols (Y14.36M)
- Weld symbols (AWS A2.4)

**Deliverable:** complete drawings module. Andrew can author, preview, release, ship to CAM and vendors.

## Resolved decisions

These six gating decisions are settled. Each is summarized below; the full reasoning, alternative paths, and consequences are recorded in commit `b902e8e` (the recommendations doc that was used to settle them).

1. **Standard: ASME Y14.5.** Default and only implemented dimensioning standard for Phase D. ISO 1101 mode is designed as a swappable surface but not built until a customer asks. Choice driven by the primary target market being US aerospace, and by Spike 1 having already validated Y14.5 GD&T glyph construction in TikZ.

2. **Sheet sizes: both Y14.1 inch and Y14.1M metric, defaulting to inch.** `Sheet.A()` through `Sheet.E()` for inch (8.5"×11" through 34"×44") and `Sheet.A4()` through `Sheet.A0()` for metric (210×297 mm through 841×1189 mm), plus `Sheet.custom(width, height)`. Sheet size is independent of the dimensioning standard — a Y14.5-dimensioned drawing on an A3 sheet is fine.

3. **Tolerance handling: explicit per dimension; warning-emitting fallback otherwise.** Every dimension's `tolerance` argument is preferred. Where it's omitted, `Drawing.default_tolerance` applies (default: `LimitTol(plus=0.005, minus=0.005)`). A warning surfaces at export time naming the dimensions that used the default. Y14.5's "decimal-places-imply-precision" convention is **not** enforced — it's a footgun in a parametric system where formatting decides decimal places, not the user.

4. **Auto-dim rubric: a per-customer Markdown file at `~/.kenforma/autodim_rubric.md`, scaffolded from `kenforma/drawing/autodim/rubric_template.md`.** *(This decision was originally recorded as a rubric file in docs/; that file was never created and the template above is what shipped.)* The rubric covers 11 conventions across 5 categories: datum selection (primary/secondary/tertiary defaults), tolerance defaults (linear and angular), GD&T conventions (position vs hole patterns, surface profile vs flatness+position, MMC vs RFS preference), inspection conventions (default method, surface texture), and threaded features (tap-drill convention, optionally cosmetic thread display). The 11 are scaffolding; Andrew fills in values during Phase D4 setup. Conventions left blank default to Y14.5 standard practice.

5. **Cloud-LLM policy: graduated with explicit opt-in.** Cloud-LLM disabled by default. `UNCONTROLLED` parts may opt in via `allow_cloud_llm=True` with a UI confirmation prompt (or `--allow-cloud` for headless). `ITAR CONTROLLED` parts have the cloud path hard-disabled at the API level, mirroring the existing `export_step(part, allow_itar=False)` gate. The same classification field gates both export and auto-dim.

6. **Drawing storage: co-located with parts in the same repo.** `drawings/` sibling to `examples/`, with each part's `.kenforma` having a matching `.kendraw` of the same stem (e.g. `examples/bracket.kenforma` ↔ `drawings/bracket.kendraw`). `Drawing.load_part` resolves paths relative to the `.kendraw` file's directory by default, with absolute paths and git-URL references available as escape hatches for cross-repo work. Per-customer separation is at the repository level, not within one kenforma installation.

## Prerequisites and dependencies

Before any production code in `kenforma/drawing/` lands:

- **Three throwaway prototypes** to validate the architecture:
  1. **TikZ output spike.** ✅ **Done.** See `spikes/drawings/`. Validated TikZ viability for Y14.5 rendering; LaTeX/TikZ backend confirmed as Phase D5 path. Found the at-position drawing macros pattern (incorporated into "TikZ custom library scope" above).
  2. **OCC hidden-line projection spike.** Load one shipped STEP export. Run `HLRBRep_Algo`. Dump the result as a hand-written SVG. Confirms the projection geometry works and looks right. ~100 lines. Also serves as the validation check for the B-rep (see "drawings work itself validates the OCC B-rep" in the projection pipeline section above) — replaces the previously-planned dependency on an external NX validation cycle.
  3. **Named-face propagation spike.** ✅ **Done.** See `spikes/drawings/named_face_propagation.py`. Propagation rules don't combinatorially explode (20-feature stress test had max identifier depth 3 / max length 28 chars). Found one real bug in the design (split faces should inherit the original creator, not the splitter). Three design refinements folded into "Propagation rules (validated by Spike 3)" above.

Each spike is ~1 session of work. None of them ships production code; all three sharpen the design before commitment.

## Alternatives considered and rejected

### Generate drawings from the SDF directly

Skip the B-rep entirely; do hidden-line removal on the SDF via gradient ridge detection. Rejected because: research-grade, no production-quality open-source implementations, would require months of original kernel work. The OCC path is mature and battle-tested.

### Use FreeCAD's drawing module

FreeCAD has a TechDraw workbench. Rejected because: it's tied to FreeCAD's whole document model; integration would mean either embedding FreeCAD or duplicating its drawing layer. Both worse than building native.

### Use commercial CAD via STEP roundtrip

Export STEP → open in NX/SolidWorks → make drawing manually → export PDF. This is the workflow kenforma replaces. Rejected as a target because: it's what we're trying to replace; it doesn't version-control; the drawing isn't programmatically queryable; revisions require manual chain-of-custody work.

### Skip drawings, go straight to MBD (Model-Based Definition)

Y14.41 MBD attaches dimensions and tolerances directly to the 3D model; vendors consume the annotated 3D model rather than 2D drawings. The future of CAD documentation. Rejected as a starting point because: shop floors and small machine shops still want paper drawings. MBD requires customers' downstream toolchains to support it; many don't. **MBD is reasonable as Phase D7, building on the same `FeatureControlFrame` infrastructure.** The Y14.41 entities serialize natively from Phase D5's data model.

### Render directly to PDF (skip LaTeX)

Use reportlab or PyPDF directly; produce production PDFs without the LaTeX dependency. Possible. Rejected because: typesetting quality matters for documents that need to look right for decades; LaTeX's track record is unmatched; `.tex` source is version-controllable in ways that PDF isn't. But this is a defensible alternative if the LaTeX dependency proves problematic at deployment time. The two-backend split means we can always add a third (native PDF) without changing the data model.

## Open questions

Issues this design doesn't resolve, that should be addressed in subsequent design docs:

- **Canonical-form serialization for the geometry hash.** Needs its own design doc; the solver-determinism subsection here is a sketch, not a specification.
- **Named-face tag propagation through assembly mates.** When two parts mate, do faces on the contact surfaces get merged tags? Probably not; they should stay independent. Worth thinking through.
- **Auto-dim Phase B layout algorithm.** Force-directed vs MIP vs simulated annealing. Each has tradeoffs (speed, optimality, predictability). Needs empirical comparison against real parts.
- **Tolerance stack analysis.** Phase D6 mentions "compute total tolerance stack for this assembly." That's a non-trivial analysis depending on assembly graph topology. Either Phase D7 or a separate feature.
- **Drawing comparison / diff.** Given two `.kendraw` files (or two revisions of the same one), what's the diff? Visual? Structural? Both? Useful for review workflows. Probably emerges naturally from drawing-as-data.

## Open questions

This document is a starting point, not a commitment. With the six gating decisions resolved (see "Resolved decisions" above), the remaining things to settle before Phase D1 lands are:

- The phasing (especially: is Phase D1 named-faces the right starting point, or does something else come first?).
- The LaTeX-as-release-backend decision specifically (this is the most contentious choice and the one most easily revised).

Once those settle, Phase D1 (named faces) production work begins. Spike 2 (OCC hidden-line projection) runs in parallel as the final architecture-validation prototype — Spikes 1 and 3 are already done.
