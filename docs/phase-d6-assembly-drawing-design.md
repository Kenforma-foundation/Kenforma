# Phase D6 — the assembly drawing type

**Author:** Drawings seat (seat 3), for Andrew's review
**Status:** Design section, written before any code. The questions in §7 are
what the implementation is waiting on; everything else is a proposal the seat
will build if nobody objects.
**As of:** 2026-09-07, against `main` at `a23192c`.
**Scope source:** `docs/phase-d6-outline.md` §1 item 4 and §5 — "the assembly
drawing type is the item to watch, both because it is the largest and because it
is the only one D6 introduces from nothing", sized there at 3–5 days.
**Worked example:** `examples/starfighter.kenforma` — 13 instances, 28 mates.

Every claim below about what the tree does and does not contain was read out of
`main` at `a23192c`. Where something is measured rather than read, it says so.

---

## 1. What an assembly sheet is

**A view of the solved assembly, with annotations that address instances rather
than faces of one part.** Concretely, and in the order the work falls out:

1. **The view projects the assembly**, not a part. Today `OrthographicView`
   takes `part` and refuses `None` (`view/orthographic.py:309`), and
   `project_part` evaluates exactly one `Part` to one OCC compound
   (`view/_hidden_line.py:211`). An assembly view has to evaluate *n* parts,
   transform each by its instance pose, and project the union.
2. **Its annotations are instance-scoped.** A dimension on an assembly sheet is
   usually an *interface* dimension — this instance's face to that instance's
   face — and both ends must say which instance they mean before they say which
   face.
3. **It carries a BOM and balloons** instead of the part sheet's dimension set.
   An assembly drawing that repeats the part drawings' dimensions is the classic
   drawing-office error: the part sheet is the authority for the part, and the
   assembly sheet is the authority for the *relationship*.

What it is **not**: a new backend, a new annotation vocabulary, or a second
title block. Everything D2–D5 built applies unchanged the moment a view can
project an assembly and an annotation can name an instance.

## 2. Instance identity — the addressing scheme

The runner already gives instances stable identity, and it is the identity the
sheet should use rather than inventing one.

| Where | What it gives |
|---|---|
| `PartInstance.name` | `'hull'`, `'wing_0'`… Explicit in `insert(name=…)`, else the filename stem plus a 1-based index (`assembly/__init__.py:802`) |
| `Assembly.instances` | Insert order, and it is stable: the file is executed top to bottom |
| `PartInstance.source_path` | Which `.kenforma` built it |
| `PartInstance.remote` | The `RemotePart` pin, when it came from another repo (C1.c) |
| `PartInstance.transform` | 4×4 world pose, SI metres |
| `tests/test_geometry_hash.py` | Already keys its pinned table `'<stem>:<instance name>'` — an existing, shipped precedent for exactly this addressing |

**Proposal: `instance.name` is the identity, and the sheet's addressing scheme
is `'<instance name>'` / `'<instance name>:<named face>'`,** matching the hash
table's spelling. It is authored by the assembly file, it is unique within an
assembly (the runner's default appends an index), and it survives a re-solve
because it is not derived from geometry.

## 3. Named faces through an instance — the gap

This is the part that is not a small extension, and it is worth being precise
about why.

**`PartInstance.face(name)` is not the face a drawing means.** It returns a
`FaceRef` for *mate* declarations — a canonical direction (`'+Z'`) or an
explicit normal and point, in the instance's local frame
(`assembly/__init__.py:472`). It is unrelated to the part's `NamedFace`
registry, and STATUS §4 item 13 records that it defaults `point_local` to the
part origin. A drawing annotation needs `part.named_face('Panel.side_3')` — a
registry entry the HLR binder can pair with an OCC face.

**The binder's key collides across instances.** `HiddenLineData.face_to_polylines`
and `face_to_occ_face` are keyed by `NamedFace` (`view/_hidden_line.py:113`),
and `_build_face_index(part, compound)` pairs OCC faces to `NamedFace`s by
attribute matching. The starfighter inserts one `starfighter_wing.kenforma` four
times, so four instances present the *same* `NamedFace` objects, in four
different world positions. Keyed by `NamedFace`, the fourth wing's root pad
overwrites the first three.

**Proposal: key the assembly view's binding by `(instance name, NamedFace)`, and
build the index per instance.** The seam already exists and is deliberate:
`project_part` splits into `_project_compound(part, compound, look_dir)` so a
caller that transforms the compound between evaluation and HLR can interpose —
`SectionView` and `DetailView` already do exactly that (`view/section.py:225`, `view/detail.py:156`). An assembly view evaluates each
instance, applies its transform, keeps a per-instance face index, and unions the
compounds for one HLR pass. One HLR run, *n* face indexes.

**Proposal for the authoring surface:** `view.face(inst.named_face('Panel.side_3'))`,
where `PartInstance.named_face` is a thin accessor returning an
instance-qualified reference. Existing part-sheet code is untouched: a
`NamedFace` still means what it meant.

## 4. Balloons and the BOM

**The contract: one balloon ↔ one BOM row ↔ one instance identity, and the item
number is assigned by the BOM, not by the author.** Hand-numbering balloons is
how an assembly sheet and its BOM come to disagree, which is the only failure
mode that matters here.

**Quantity rolls up by part, not by instance.** Four `wing_0..3` are one BOM row
with QTY 4. The roll-up key is the thing that decides whether two instances are
"the same part" — see Q1.

Available for BOM columns today, read off the tree: `instance.part.name`,
`instance.source_path`, `instance.part.material.name`, `Material.density`
(kg/m³, optional), `instance.remote` for a cross-repo pin, and
`Assembly.classification`. **Not available: a part number, a description, or a
part revision.** `Part.__init__` takes `units, material, name, registry,
color_hue` and nothing else. So a BOM today can carry name, quantity, source and
material, and cannot carry the two columns a vendor asks for first. That is Q3.

> ⚠️ **Corrected 2026-09-07 (kernel seat, PR #124).** Two thirds of that
> paragraph are now out of date: `Part.__init__` also takes keyword-only
> `part_number` and `description`, both optional, and `instance.part.part_number`
> / `instance.part.description` are readable off the tree like the columns above.
> A **part revision** is still not available. `examples/bracket.kenforma` and
> `examples/starfighter_wing.kenforma` declare both, so the BOM work has live
> rows to build against.

**A balloon is a `Note` with a leader and a circle** — the annotation ABC and
the leader machinery already exist, and the balloon is the smallest new
annotation in the phase. It resolves its anchor exactly like every other
annotation: through a view, on an instance-qualified face, with the same
`UnboundFaceError` skip path (`Backend.render`'s per-annotation guard) when it
cannot.

## 5. What the geometry hash means for an assembly

**Measured, and it is the thing to know: an instance's hash is its part's hash.
The pose is not in it.** `tests/test_geometry_hash.py::test_a_placement_is_not_geometry`
pins that the same bracket at three poses hashes three times identically, and the
starfighter's four wings share one hash at four different S-foil angles. That is
correct and deliberate — the hash answers "is this the same part", which is what
makes it usable as a cross-repo pin.

**The consequence for an assembly sheet: the part hashes alone cannot detect a
change the sheet is about.** Move `S_FOIL_ANGLE` from 30° to 45° and every part
hash is unchanged, while the assembly drawing — which is a picture of the
relationship — is stale. An assembly's identity needs the poses and the mates as
well as the parts.

**Proposal, following `part_geometry_hash`'s own shape** (`geometry/hashing.py:396`
— a versioned header, one canonical line per component, sorted where order is an
implementation detail and in declaration order where it is not):

```
kenforma-assembly-hash|v1
instance|<name>|<source stem>|<part_geometry_hash>|<pose, 12 significant digits>
mate|<name>|<type>|<instance a>|<instance b>|<parameters>
```

in insert order for instances and declaration order for mates. Then:

- **change detection** = the digest over all of it;
- **drawing relevance for an assembly sheet** = the digest over the instances
  and mates the sheet's annotations actually reference — the same
  digest-over-a-subset trick Andrew's Q1 answer made available for parts
  (`phase-d6-outline.md` §4), one level up.

Two properties this must have, both testable and both easy to get wrong: a
**re-solve that reproduces the same poses must not move the hash** (the solver
converges to floating-point noise, which is what `_SIGNIFICANT_DIGITS = 12` is
for), and **a pose change must move it** (or the whole exercise is pointless).

## 6. What this section does not propose

- **Exploded views, section views of an assembly, and assembly-level GD&T.**
  Each is real work and none is needed for a first assembly sheet.
- **Hidden-line removal *between* instances beyond what one HLR pass on the
  union gives.** Whether the union is a compound or a fused solid changes what
  OCC calls an internal edge; the seat will measure it rather than guess, and
  will report the result rather than pick quietly.
- **A change to `PartInstance.face`.** STATUS item 13 is the kernel seat's, and
  the accessor proposed in §3 is additive.

## 7. Questions — for Andrew

**Q1 — what makes two instances "the same BOM row"?** Three candidates, and they
differ on real assemblies: the **source path**, the **part name**, or the
**part geometry hash**. The hash is the most honest — two files that build
identical geometry *are* one part to a vendor — but it makes the BOM say
"1 row, QTY 2" where the author wrote two different filenames, which may be a
surprise rather than a service. **The seat's recommendation: source path**, with
the geometry hash reported as a warning when two rows share one hash, so the
sheet tells you rather than deciding for you.

**Q2 — does the assembly hash go in the same field as the part hash?**
`Drawing.load_part` produces a `PartRef` carrying `geometry_hash`, and
`PartHashMismatchError` / `PartGeometryChangedError` already fire on it. An
assembly sheet could reuse that field, or carry an `AssemblyRef` with its own.
Reusing it is less machinery; a separate field means a stale-assembly error can
say *why* it is stale (a part moved, versus a pose moved), which is the more
useful message. **Recommendation: a separate field**, on the grounds that the
error message is the product.

**Q3 — what does a BOM row have to carry?** A part number and a description are
the two columns a vendor asks for first, and `Part` has neither. Adding them is
a kernel-seat change to `Part.__init__` — small, but it touches every part file
that wants to use them. The alternative is that the assembly file supplies them
per instance, which keeps the kernel untouched and puts the part number
somewhere other than the part. **Recommendation: on the `Part`**, because a part
number that lives in the assembly file is a part number that two assemblies can
disagree about — the same argument D5-3 used to put datums on the part rather
than the drawing.

> ⚠️ **Resolved 2026-09-07 (kernel seat, PR #124).** Andrew took the
> recommendation — `docs/decisions.md`, "Phase D6 assembly drawings: BOM
> identity, the hash field, part number/description, one balloon per row" —
> and Q3 is closed: both fields are on `Part`, keyword-only, defaulting to
> `None`, refusing a blank string, and outside the geometry hash.
> A part *revision* was not added — nothing has asked for one yet, and a
> revision that is not tied to what actually changed is worse than none.

**Q4 — one balloon per instance, or one per BOM row?** Four wings, one row: four
balloons all reading "3", or one balloon on one wing? Ordinary drawing-office practice is one balloon per
row with the quantity in the BOM, and a duplicate balloon where the sheet reads
better. **Recommendation: one per row by default, with the author able to
balloon a second instance explicitly** — but the seat has not checked this
against a standard, and if there is a Y14 rule on find numbers Andrew's copy is
the authority, not the seat's memory.

## 8. Cost, and what lands first

The outline's 3–5 days for the type plus 1–2 for the BOM still looks right, with
the split as follows. Nothing here needs an answer to §7 to start:

| Step | Size | Blocked on |
|---|---|---|
| `AssemblyView` — evaluate, transform, union, one HLR pass, per-instance face index | 1.5–2 days | — |
| `PartInstance.named_face` + instance-qualified anchors through the existing annotation path | 0.5–1 day | — |
| `drawings/starfighter_wing.kendraw` — the **part** sheet, with the position frame on the hinge bore to datums A and B | 0.5 day | — |
| Balloon annotation | 0.5 day | Q4 |
| BOM table + roll-up | 1–2 days | Q1, Q3 |
| Assembly hash | 0.5–1 day | Q2 |

**`drawings/starfighter_wing.kendraw` is deliberately first among the drawings.**
It is a part sheet, not an assembly sheet, so it needs none of the above — and
PR #86 measured which of the wing's eight names bind, so the faces it dimensions
are known good: `WingRoot` (`Panel.side_3`) as datum A, `Panel.bottom` as datum
B, and the position frame `⌖ ⌀0.010 Ⓜ | A | B` on `HingeBore` (`HingeBore.wall`,
⌀0.700 in). PR #86 also records that `HingeBoss` (`Boss.lateral`) **does not
bind** — the panel splits the boss into two disjoint cylinders — so the sheet
dimensions the bore and not the boss, which is the right call on its own merits.

**One thing it needs that does not exist yet, and it is not the drawings seat's
file.** D5-3 puts datums on the *part*, so that two drawings of one part cannot
disagree about which face is datum A, and `Drawing.release()` refuses a frame
naming a datum the part never declared. `examples/starfighter_wing.kenforma`
declares none: it renames three faces (`starfighter_wing.kenforma:105-107`) and
stops there, where `examples/bracket.kenforma:98-100` ends with three
`as_datum()` calls. So `WingRoot.as_datum('A')` and
`part.named_face('Panel.bottom').as_datum('B')` have to be added to the wing
part before the sheet can carry the frame at all. Two lines, in the kernel
seat's file — raised here rather than reached for.
