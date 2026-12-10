# Drawings Spikes

Validation prototypes for the drawings module proposed in
`docs/drawings-architecture.md`. Each spike addresses one specific
architectural risk before production code commits to it.

## Spike index

| # | Spike | Status | Findings |
|---|-------|--------|----------|
| 1 | TikZ Y14.5 viability | ✅ Validated | LaTeX/TikZ backend confirmed for Phase D5. Found the at-position drawing macros pattern. GD&T glyphs can be constructed from TikZ primitives — no font dependency. |
| 2 | OCC `HLRBRep_Algo` hidden-line projection | 🟡 Designed, awaiting local run | Design + code committed (`hidden_line_projection.py`, `hidden_line_projection_design.md`). Needs `pythonocc-core` installed locally; the NX-validation prerequisite was retired in commit `7216b31` (the drawings pipeline itself validates the B-rep). |
| 3 | Named-face propagation through booleans | ✅ Validated | Propagation rules are computable and don't combinatorially explode. Caught one real bug in the design (split faces should inherit the original creator, not the splitter). Three additional design refinements noted for Phase D1. |

---

## Spike 1 — TikZ Y14.5 Viability

**Date:** 2026-05-13
**Status:** ✅ Validated. Proceed with LaTeX/TikZ as the release-grade backend in Phase D5.

### Question

Can TikZ render the ASME Y14.5 vocabulary cleanly enough to be the release-grade backend for kenforma drawings? Specifically: feature control frames, GD&T symbols, Y14.2 dimension styling, hidden lines, datum features, and title-block typography.

### Method

Hand-written `tikz_y14_5_spike.tex` producing a single-page drawing fragment that exercises eight specific Y14.5 rendering challenges. Compiled with `pdflatex` against TeX Live 2023. Rendered output at `tikz_y14_5_spike.png` (200 DPI).

### Result

| Test | Result | Notes |
|---|---|---|
| Feature control frame composition | ✅ Works | The make-or-break test. ⌖ ⌀ 0.1 Ⓜ A B segments render properly. |
| Y14.2 dimension lines | ✅ Works | Extension + dimension line + value-in-line with white background. |
| Hidden vs visible line styling | ✅ Works | Thick solid vs thin dashed, distinguishable at print scale. |
| Centerlines (long-short-long) | ✅ Works | Y14.2 pattern reproduces cleanly. |
| Constructed GD&T symbols | ✅ Works | Position, diameter, MMC, LMC drawn from TikZ primitives — no font dependency. |
| Datum feature symbol | ✅ Works | Square + letter + filled triangle leader. |
| Title block typography | ✅ Works | Sharp text, proper proportions. |
| Projection convention symbol | ✅ Works | Cosmetic placement bug in this hand-written spike (production-system layout would resolve). |

**Compile time:** <1s. **Output size:** 60KB.

### Architectural finding

The spike revealed a non-obvious composition issue: nested `tikzpicture` environments inside FCF cells fail with TeX font-stack errors. Same for `matrix of nodes` containing macros that themselves expand to `tikzpictures`.

**The working approach is at-position drawing macros.** Each primitive takes an `(x, y)` and draws into the current TikZ scope at that location. Example:

```tex
\newcommand{\symPositionAt}[2]{%
  \draw[line width=0.2mm] (#1,#2) circle (1.2mm);
  \draw[line width=0.2mm] (#1-1.8mm,#2) -- (#1+1.8mm,#2);
  \draw[line width=0.2mm] (#1,#2-1.8mm) -- (#1,#2+1.8mm);
}
```

This matches how the production system will think about layout (layout phase computes positions, then asks TikZ to draw there). The TikZ Y14.5 library in Phase D5 should be a flat set of `\symXxxAt{x}{y}` macros and composite at-position macros (`\fcfAt`, `\datumAt`, `\dimLinearAt`) — **not** an "object model with render method" pattern.

### Files

- `tikz_y14_5_spike.tex` — source (~270 lines, ~50 of which are reusable primitive macros)
- `tikz_y14_5_spike.pdf` — compiled output
- `tikz_y14_5_spike.png` — rendered preview at 200 DPI

---

## Spike 2 — OCC Hidden-Line Projection

**Date:** 2026-05-14 (designed; not yet run)
**Status:** 🟡 Code committed, awaiting local run with `pythonocc-core` installed.

### Question

The drawings module commits to a pipeline that runs `HLRBRep_Algo` over OCC B-reps and classifies the projected edges into visible/hidden × sharp/smooth categories. Almost everything downstream depends on that working. This spike validates it against four shipped STEP exports before any production drawings code lands.

Three failure modes the spike probes:

1. **Edge classification fidelity.** Does HLR correctly distinguish visible-sharp (silhouettes, corners), visible-smooth (tangent edges on cylinders), hidden-sharp (occluded real edges), and hidden-smooth (occluded tangent edges)? Y14.2 styling depends on this.
2. **Numerical robustness.** Are projected edges geometrically clean — no duplicated edges, no near-zero-length artifacts, no spurious intersections?
3. **B-rep validation.** The doc edits in `7216b31` argued that the drawings pipeline IS the B-rep validation that NX was going to provide. This spike is the proof: clean HLR output means a sound B-rep underneath.

### Method

Four parts from the STEP Round 1 set, chosen for HLR-relevant diversity:

| Part | Why | View |
|---|---|---|
| `bracket.kenforma` | Simplest — flat plate + circular holes | top (+Z) |
| `coffee_mug.kenforma` | Mixed cylindrical + planar, rich silhouette | front (+Y) |
| `pipe_reducer.kenforma` | Three frustums, tangent transitions | side (+X) |
| `b165_flange.kenforma` | Bolt-circle pattern (8 holes) | top (+Z) |

Pipeline per part: read STEP → `HLRBRep_Algo` → extract 4 edge categories → sample each edge uniformly (32 segments) → write SVG with Y14.2-flavoured line styling. ~420 lines, single file.

### Predictions (to be validated)

1. **Bracket projects cleanly.** Canonical simple case — if HLR can't handle this, the architecture is in trouble.
2. **Mug body shows tangent-edge clutter.** Cylindrical zones produce many `Rg1LineVCompound` edges — the right classification, will be suppressed in production styling.
3. **Pipe reducer's frustum transitions matter.** Spike reveals whether they're sharp corners or tangent transitions.
4. **Flange bolt holes test pattern integrity.** All 8 should appear as identical equally-spaced circles.
5. **Hidden edges work but are noisy.** Production code will use culling to thin them; spike doesn't.

### Result

> _Pending run. Andrew installs `pythonocc-core` locally, runs `scripts/generate_step_round1.py`, then `python spikes/drawings/hidden_line_projection.py`. Findings get folded into the design doc and this section after the run._

### Files

- `hidden_line_projection.py` — the spike (~420 lines)
- `hidden_line_projection_design.md` — design doc with full rationale, predictions, runtime setup

---

## Spike 3 — Named-Face Propagation Through Booleans

**Date:** 2026-05-13
**Status:** ✅ Validated. Phase D1 propagation rules are sound. Three design refinements identified.

### Question

Phase D1 of the drawings module proposes adding named faces to kenforma Parts. The risk: **are the propagation rules under boolean operations (cut, pattern, union, mirror) actually computable in a sensible way?**

Three specific failure modes to probe:

1. **Combinatorial explosion.** After 10–20 features, do face identifiers become unmanageable noise like `top.after_cut_0.unioned_with_cyl_3.split_4_pattern_2`?
2. **Identity ambiguity.** When a cut_extrude removes half of `top_face`, what happens to the remaining half? What about the new walls created by the cut?
3. **Stable addressability.** Can a user practically write `bracket.named_face('mounting_face')` and reach the face they intended, even after several feature edits?

### Method

Pure-Python simulation of the propagation logic — no OCC, no B-rep, no STEP. Models:

- `NamedFace` dataclass with feature-relative identifier, status (`active`/`split`/`removed`/`interior`/`merged`), and provenance chain
- `FaceRegistry` per-Part that tracks all faces (including non-active ones, so stale references get clean diagnostics)
- Stub propagation functions for `extrude`, `revolve`, `cut_extrude`, `pattern_circular`, `boolean_union`
- A worked example (5-feature representative part) plus a 20-feature stress test
- Evaluation of identifier depth, length, and addressability against usability thresholds

### Result

The propagation rules are computable and don't combinatorially explode.

**Representative part (5 features):**
- 23 active faces, 27 total tracked
- All identifiers under 50 chars / 5 segments
- One exception: the merged-face identifier `boolean_union_5.merged(extrude_4.bottom,extrude_0.top.split_1)` came out at 62 chars / 5 segments. This is **intentional ugliness** to prompt the user to rename; the threshold check correctly flagged it.

**20-feature stress test:**
- 163 active faces, 177 total tracked
- Max depth: **3 segments** (well under the threshold of 5)
- Max length: **28 chars** (well under 50)
- Longest identifier: `'pattern_12.instance_1.bottom'`

The complexity stayed flat as features were added. Patterns absorb into their own namespace; splits don't nest deeply in practice (each cut is against an active face, not a split-of-a-split-of-a-split).

### Real bug caught by writing the spike

The first iteration had `created_by` set to the splitting feature, not the originating one. This meant `pattern_circular_3.source=cut_extrude_2` was patterning every face cut_extrude_2 had ever touched — including unrelated splits of the host body's faces. The pattern instances got noise like `pattern_3.instance_1.om.split_0` (from a buggy prefix-strip on a face that wasn't actually a cut_extrude_2 face).

**Fix:** `created_by` means "the feature that ORIGINATED this face," not "the feature that last touched it." Split pieces inherit their parent's creator forward. This is a substantive design decision that affects how Phase D1 stores face metadata.

### Four design findings for Phase D1

1. **Three-level naming.** Users use human-friendly aliases (`mounting_face`); feature-relative identifiers (`extrude_0.bottom.split_1`) are the underlying truth; aliases are a thin lookup layer.
2. **Face status must be tracked** (active / split / removed / interior / merged), not just identifier existence. A stale reference returns a precise diagnostic, not a vague 'not found'.
3. **Split faces inherit their original creator**, not the splitter. (The bug above.)
4. **Pattern instances get their own namespace.** Instance 0 keeps original names; instances 1..N-1 are namespaced. The user-facing API papers over the asymmetry with `part.pattern(5).instance(N).face('top')`.

### Three open issues for Phase D1 production work

A. **Split counts come from geometry.** The spike defaults to "a cut splits a face into 2 pieces." Production needs OCC to report the actual piece count (which can be 1 for annular cuts, 3+ for cuts that loop back). This is the only place where the propagation logic is genuinely OCC-dependent.

B. **Merged faces are exempt from the usability threshold.** Their raw identifiers are intentionally ugly. Phase D1's GUI surface should mark MERGED-status identifiers as "needs alias" with a rename affordance.

C. **Child-vs-descendant lookup needs distinct APIs.** Direct children (`split_0`, `split_1`) vs all transitive pieces (`split_0.split_0`, etc). Phase D1 should expose `part.face('X').children()` and `part.face('X').descendants()` as separate methods.

### Files

- `named_face_propagation.py` — the spike (~675 lines, runs as `python spikes/drawings/named_face_propagation.py`)
- `named_face_propagation_output.txt` — captured console output (252 lines)

---

## Next steps

**Spike 2** code and design are committed. Andrew runs it locally:

```bash
conda install -c conda-forge pythonocc-core
python scripts/generate_step_round1.py
python spikes/drawings/hidden_line_projection.py
```

After Spike 2 yields clean SVGs, all three architecture-validation prototypes are done and Phase D1 (named-faces production code in `kenforma/geometry/face.py`) can begin.
