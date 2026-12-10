# Phase D6 — outline

**Status:** outline, not a design doc. One page, written to decide whether D6 is
the right next phase and what Andrew would have to settle before it starts. The
full design doc comes after those answers, on the D5 pattern.

**As of:** 2026-09-07 (second pass), against `main` at `9d71a38`.
**Scope source:** `docs/drawings-architecture.md` §"Phase D6", which sizes it at
~2 weeks. **Andrew has now answered the three questions this outline put to him**
— see §4 — and the estimate in §3 is revised accordingly.

---

## 1. What D6 is

Six items, from the architecture doc:

1. Walk a drawing's annotations to compute a **drawing-relevant geometry hash**
2. **Fast-forward rule (3) becomes functional** — the consequence of (1)
3. **DXF export** via `ezdxf`
4. **Assembly drawing BOM**
5. **Revision block + change tracking**
6. **Surface finish symbols** (Y14.36M) and **weld symbols** (AWS A2.4)

The stated deliverable is "complete drawings module: Andrew can author, preview,
release, ship to CAM and vendors."

**These are not one phase's worth of one kind of work.** Items 1–2 are hashing
and cache invalidation. Item 3 is a fourth backend. Item 4 needs a drawing type
that does not exist. Item 5 is release lifecycle. Item 6 is annotation drawing —
the same shape of work as D5.2–D5.5, and arguably D5's tail rather than D6's
head. Splitting on that seam is the one recommendation in §5 still open.

## 2. What it depends on

**D5 must close.** D5.6/D5.7 (TikZ + LaTeX) are the remaining risk items.

**The full-part geometry hash does not exist.** This is the one to know about.
`docs/phase-d1-named-faces-design.md` §144 specifies the canonical form —
`identifier|alias|status|created_by|provenance:[f1,f2,...]`, one line per face,
sorted, SHA-256 — and says "Phase D1 produces the full-part hash that D6 will
filter." **It does not.** Verified against the tree at `1f16f0e`: every
`hashlib` call in `kenforma/` hashes source text (`drawing/document.py:322`,
`collab/_remote.py:51`), a URL (`collab/_cache.py:99`), or a colour seed
(`color/oklch.py:111`). Nothing hashes geometry. `geometry_hash` is a field
carried verbatim and never computed, in `drawing/document.py`, `collab/_remote.py`
and `collab/_pins.py`; `tests/test_drawing_loader.py:317` says so outright —
"stored but not validated in D2".

Three documents assume it exists (`drawings-architecture.md` §"Revision
pinning", `phase-c1-collaboration-design.md` §§117/125/240, and the D1 design
doc itself). None of them is wrong about what it should be — they are wrong
about it being built.

**Resolved: this is no longer D6's.** Andrew assigned it to the kernel seat for
round nine, built with **per-feature and per-face components**. That structure is
what makes Q1's answer cheap — see §4.

**There is no assembly drawing type.** Item 4 (BOM) needs one. `kenforma/drawing/`
has no `AssemblyDrawing` and no assembly-drawing path; `Assembly` exists in
`kenforma/assembly/` but nothing renders one as a drawing. A BOM is a table over
a structure D6 would have to introduce first.

**`Drawing.release()` shipped in D5.5** (PR #56), so item 5 now has the surface
it builds on. Andrew's Q3 answer settles what it does: record, never gate.

**`ezdxf` is not a dependency.** `drawing/backend/__init__.py` and
`_backend_base.py` both name it as D6's, and the backend ABC is deliberately
unconstrained about the document type, so the seam is ready. Adding the dep is
trivial; the fidelity question below is not.

## 3. Size, re-estimated against the answers

| Item | Was | Now | Why it moved |
|---|---|---|---|
| Full-part geometry hash | ~0.5 day | **0 (leaves D6)** | Kernel seat, round nine |
| Drawing-relevant filter | 1–4 days | **2–3 days** | Q1 answered, and per-component hashing makes it a selection, not a graph walk from scratch |
| DXF export | 2 days – 1 week | **~2 days** | Q2 answered: R12 first |
| Assembly drawing type | 3–5 days | **3–5 days** | Unchanged, and still the largest single item |
| BOM over it | 1–2 days | **1–2 days** | Unchanged |
| Revision block | ~2 days | **~1.5 days** | Q3 answered: record only, no gating, no released-state question |
| Surface finish + weld | ~4 days | **moves to D5** | Recommendation below |

**D6 is now ~9.5 to 13.5 days — roughly 2 to 2.7 weeks**, against the ~3 to 4.5
this outline estimated before the answers and the ~2 the architecture doc
records. It landed close to the original figure, but not because the original
was right: the hash left the phase entirely, and both open questions resolved to
their cheaper option.

**The largest remaining item is the one nobody has costed by building anything
near it** — the assembly drawing type, at 3–5 days. Everything else in D6 now has
either a written specification or a precedent in the module. If the estimate is
wrong, it is wrong there.

## 4. Andrew's answers

**Q1 — what is the geometry hash for? → Both, via per-component hashing.**
The hash serves change detection *and* drawing relevance, built by the kernel
seat in round nine with **per-feature and per-face components**.

This is the answer that makes the rest cheap, and it is worth saying why. The
question was posed as a choice because a drawing-relevant hash sounded like it
needed its own annotation-graph walk. With per-component hashing it does not:
**change detection is the digest over all components, drawing relevance is the
digest over the referenced subset.** One structure answers both, and D6's
remaining work is mapping annotations to component keys rather than computing
anything new. The conservative fallback — "any geometry-hash mismatch is treated
as drawing-relevant" — can then go away, which is what makes fast-forward rule
(3) actually useful rather than merely present.

**Q2 — DXF fidelity? → R12 polylines first.**
The cheaper option, and the one every CAM package reads. Dimensions are exploded
to lines and text. R2013 with layers, blocks and true `DIMENSION` entities stays
available later if a downstream vendor asks for editable geometry; nothing in
the R12 path forecloses it, because the backend ABC does not constrain the
document type.

**Q3 — do revision letters gate? → No. Recorded, never gating.**
Revision letters are recorded on the sheet and in history. `release()` does not
refuse to overwrite an already-released revision, and there is no sign-off chain.

This one is worth a note for whoever writes the design doc. The architecture
doc's §"Draft vs released modes" describes released mode as the thing that
"enforces the chain of custody between the drawing on the shop floor and what
was signed off", with hash mismatches as hard errors. **Andrew's answer narrows
that**: the hard error on a stale drawing is a property of the *hash* check,
which stays, while the *revision letter* is a record rather than a lock. Those
were bundled together in the original text and are now separable. The design doc
should say so explicitly rather than leave the older framing standing.

## 5. Recommendation, updated

**D6 is the right next phase after D5 closes.** One scoping change survives the
answers:

- **Move surface finish and weld symbols into D5**, or a D5.9. They are
  annotation work on the D5.2–D5.5 pattern, need no new machinery, and are the
  items most likely to be wanted before DXF is. This is the one open
  recommendation in this document.

The second recommendation — pulling the geometry hash out ahead of D6 — has been
adopted: it is the kernel seat's round-nine work.

That leaves D6 as: drawing-relevant filter, DXF (R12), assembly drawing + BOM,
revision block. **The assembly drawing type is the item to watch**, both because
it is the largest and because it is the only one D6 introduces from nothing.

---

*Written by the planner seat. Every claim about what does and does not exist in
the tree was checked against `main` at `9d71a38` in a sandbox with no
OpenCASCADE, CUDA or display — so the claims here are about code presence and
structure, not about runtime behaviour. Sizes are judgement, not measurement.*
