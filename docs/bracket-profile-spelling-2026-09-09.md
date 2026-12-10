# Re-spelling `flange_profile`: what moves and what does not

**Measured by seat 1 (geometry kernel), 2026-09-09**, on `main` at
`669520e`, in a `micromamba` OCC environment (`docs/STATUS.md` §4's
recipe, pythonocc-core 7.9.3).

**Why:** `docs/handoffs/seat-kernel-2026-09-09.md` §7 item 2. The
bracket has no fillet because the SDF viewport draws a constrained-line
host as its sketch's *bounding box* and refuses to round that. Two ways
out: seat 4 teaches the viewport to read a line chain, or
`flange_profile` is rewritten as one `sk.polyline`. The note flagged the
second as needing a confirmation before anybody attempts it — *"needs
someone to confirm `side_0..3` keeps its order, since datums B and C
point at `side_3` and `side_0`"*.

This document is that confirmation and nothing more. **It does not
propose the rewrite**, which is the lead's call and depends on what seat
4 does; it removes the unknown that was blocking the call.

> **Updated 2026-09-09 (PR #379), after the lead approved the rewrite
> and it was attempted.** The confirmation below stands unchanged. What
> the attempt found is that the rewrite **does not unblock the fillet**
> — a second blocker the handoff note does not mention — and that it
> costs more than this document knew. Both are in the two new sections
> at the end, and the row count here was wrong. The rewrite was **not
> shipped**; the reasoning is back with the lead.

---

## The answer: the order holds

All four side faces predict to the **same point and the same normal at
the same index** under both spellings.

| Face | point (mm) | normal | lines | polyline |
|---|---|---|---|---|
| `Boss1.side_0` | (76.2, 0.0, 3.175) | (0, −1, 0) | ✅ | ✅ |
| `Boss1.side_1` | (152.4, 50.8, 3.175) | (+1, 0, 0) | ✅ | ✅ |
| `Boss1.side_2` | (76.2, 101.6, 3.175) | (0, +1, 0) | ✅ | ✅ |
| `Boss1.side_3` | (0.0, 50.8, 3.175) | (−1, 0, 0) | ✅ | ✅ |

So **datum B stays on the −X face and datum C on the −Y face**
(`drawings/bracket_gdt.kendraw:89-90` declares A = `Boss1.bottom`,
B = `Boss1.side_3`, C = `Boss1.side_0`). The reference frame does not
rotate. The registry is identical too — the same 14 identifiers, in the
same order.

**Why it could have gone either way, and why the answer is not
obvious.** The names and the positions come from two derivations, and
`expected.py` picks the position one *by profile kind*:
`resolve_extrude_side_plane` handles line chains and refuses polylines
outright (`if not lines or polylines: return None`), so a polyline
profile is answered by a different code path. Verified directly: on the
rectangle, that function answers for all four sides under `lines` and
returns `None` for all four under `polyline`, and `expected_attrs`
answers correctly either way. Two independent walks of one polygon,
agreeing about which side is index 0. Nothing asserted that before.

`tests/test_side_order_survives_the_profile_spelling.py` now does, on a
rectangle and on a six-sided L — index by index rather than as a set,
because a set comparison passes on a profile whose sides rotated by one,
which is precisely the failure that would put datum B on datum C's face.

## The thing that does move: five hash rows, on an unchanged solid

> **⚠️ Corrected, 2026-09-09 (PR #379).** This section said **four**
> rows and named three placements. It is **five**: besides
> `angle_bracket:bracket_horiz` and `angle_bracket:bracket_vert`, the
> bracket is also `engine_mount:bracket_1` and `rocker_arm:rocker`. The
> count came from `EXAMPLE_HASHES`' own comment, which names three; the
> drift test names five when you run it, which is how this was caught.
> The handoff note's *"four rows with it"* was right — four **others**.

`bracket` moves from `sha256:abf9381d…` to `sha256:a596c686…`, and it
takes `angle_bracket:bracket_horiz`, `angle_bracket:bracket_vert`,
`engine_mount:bracket_1` and `rocker_arm:rocker` with it — the same file
placed five ways — for five rows in total.

**The part is unchanged.** Same names, same side planes, same solid.
What moved is `feature_geometry_hash` for `flange_profile` and,
downstream of it, `Boss1` and every face derived from `Boss1`. The
sketch's *entities* changed — four `SketchLine`s and five constraints
became one `SketchPolyline` — and the hash covers those.

**Whether that is right is a question, not a defect, and it is not seat
1's to settle.** `EXAMPLE_HASHES`' own note argues *"a pose is not
geometry"* — `bracket` and its four placements hash identically
because placing a part does not change it. An argument that
a *re-spelling* of the same profile is not geometry either would be the
same argument, and would make this hash stable across the rewrite. The
argument the other way is that the feature tree is what a `.kenforma`
file *is*, the hash's job is to answer "which drawings does this change
affect", and answering conservatively costs a re-check while answering
loosely misses one.

Either way it is a decision about what the geometry hash means, which
touches every consumer of `EXAMPLE_HASHES` and `geometry_hash_components`
— so it goes to the lead, and to Andrew if the lead judges it his.
**The lead ruled on this, 2026-09-09**: let the rows move, record next
to them that the solid is unchanged, and **do not** add canonicalisation
that would make a re-spelling hash-stable — that is a policy question
going to Andrew, and a separate task if he decides re-spellings must not
move the hash. The ruling stands whenever the rewrite happens; it has
not happened yet, so no row has moved.

## What is still blocking the fillet: a second blocker, not the viewport

**The re-spelling does what it was for, and it is not enough.** Compiling
a `Boss1.top` fillet through `GlslSdfCompiler`:

| profile | viewport |
|---|---|
| four `sk.line` calls | `FeatureBuildError` — *"draws `Boss1` as the bounding box of its sketch"* |
| one `sk.polyline` | compiles, emits `sdf_round_intersect` |

Blocker 1 clears. **Blocker 2 does not, and the handoff note does not
mention it.** Whole-face rounding takes every edge of the named face,
and the bracket's four bolt holes go *through* the plate — so
`Boss1.top` and `Boss1.bottom` each carry four hole rims as well as the
four outline edges. Measured under *both* spellings, at R1/16″ and
R0.03″ alike:

| face | named | rounding faces built |
|---|---|---|
| `Boss1.top` | 4 | **8** — 4 cylinders + 4 **toruses** |
| `Boss1.bottom` | 4 | **8** — 4 cylinders + 4 **toruses** |
| `Boss1.side_1` | 0 | 4 — and the viewport refuses a lateral face |

The counts are identical with and without the re-spelling, because the
rims come from the holes and not from how the outline is spelled.

`side_<i>` has no name for a torus. That case is already decided, in
`tests/test_example_sae_manifold_fillet.py`'s own reason for picking
`Block.bottom` over `Block.top`: *"shipping an example that reintroduces
it would be worse than shipping no example"*, and its
`test_built_and_named_agree` asserts `rounded == len(named)`.
`sae_manifold` had a rim-free cap to choose. **The bracket has none** —
a through-hole pierces both — so no whole-face cap fillet on this part
meets the standard the repo already holds itself to.

To be exact about the kind of gap: the four names are *correct*, and
each binds to its own cylinder (checked). Four real faces simply have no
name. That is the opposite of the #302/#322/#374 family, where a name
existed for geometry that did not — a gap, not a lie. It is still not
shippable under the rule above.

## What the re-spelling costs, now that it buys nothing

Measured on the shipped bracket against the same file re-spelled:

| | lines (shipped) | polyline |
|---|---|---|
| draggable sketch dimensions | **2** — 101.6, 152.4 mm | **0** |
| viewport SDF | `sdf_box`, **exact** for a rectangle | 4 `_sdPolygonEdge` per ray step |
| `resolve_extrude_side_plane` example coverage | 8 side faces | 4 |
| `EXAMPLE_HASHES` rows | — | 5 move |

The first row is the one that matters. `WIDTH` and `HEIGHT` reach the UI
as `sk.length` constraints, which is what seat 5's dimension drag reads;
`SketchPolyline` holds points and not segments, so **there is no entity
for `sk.length` to constrain** and the loss cannot be designed around.
The flagship example goes from two draggable dimensions to none.

The second is smaller but points the same way: the bracket is a plain
rectangle, so `sdf_box` is *exact* for it and the polygon walk buys no
fidelity at all — only cost, in the term `docs/STATUS.md` records as the
viewport's dominant one. (Direction only; no frame time is claimed —
this sandbox has no GPU.)

**So the recommendation is to defer**, and it is a recommendation, not a
decision. Every cost above is worth paying for a bracket that carries a
fillet; none of it is worth paying for a bracket that still cannot. The
order that pays for itself is: name the rounded rims first, then
re-spell and fillet in one change.

**What naming a rim needs.** A spelling — something like
`Boss1.top.HolePattern.instance_2.Cut1.rim.fillet`. The propagator has
the inputs already: `propagate_all` walks features in build order, so the
cuts are propagated before the rounding, and `linear_pattern_extent` is
the shared definition of how many instances there are. What it does not
have is the decision about the spelling, which is the same
replace-or-add-alongside question the standards-helper role names are
waiting on. It would unblock `sae_manifold`'s `Block.top` too.

`tests/test_bracket_is_not_filletable.py` pins all of the above against
the shipped example, so none of it has to be re-derived.
