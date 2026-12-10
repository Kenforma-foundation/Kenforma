# Build-and-look: every example with a pattern or mirror

**Measured by seat 1 (geometry kernel), 2026-09-09**, on `main` at
`2de0599` in a clean worktree, in a `micromamba` OCC environment
(`docs/STATUS.md` §4's recipe, pythonocc-core 7.9.3). Requested by the
lead: *"report anything the names promise that the solid does not
carry."*

Twenty parts across the shipped examples carry a `pattern_linear`,
`pattern_circular` or `mirror`. Each was built, evaluated through
`FeatureEvaluator`, and every named face put through the drawings
binder against the faces OpenCASCADE actually produced.

---

## The finding: a pattern of a pattern builds nothing

**Five shipped parts ask for a 2 × 2 bolt pattern and get two holes.**

```
Feature 'BoltPattern' (kind=pattern_linear): seed feature 'RowPattern'
has no cached shape — pattern skipped.
```

`mount_plate.kenforma` patterns `Cut1` along +X as `RowPattern`, then
patterns **`RowPattern`** along +Y as `BoltPattern`.
`_apply_pattern_linear` looks the seed up in the shape cache, which
only ever holds *primitive* features — `_cache_seed_shape` is called
from the extrude, revolve and sweep branches, and never from a pattern
branch — so the second pattern finds nothing, warns, and returns the
solid unchanged.

| part | intended | built | named |
|---|---|---|---|
| `mount_plate` | 4 | **2** | **3** |
| `bolt_stack:plate_bottom` | 4 | **2** | **3** |
| `bolt_stack:plate_top` | 4 | **2** | **3** |
| `engine_mount:plate_1` | 4 | **2** | **3** |
| `rocker_arm:base_plate` | 4 | **2** | **3** |

*(Built = cylindrical faces on the B-rep, which for these plates are
the hole walls. Named = registry identifiers ending `.wall`.)*

**Three different numbers, and every one of them is reachable.** This is
the shape of #302, #310, #322, #335 and #374 — naming and building
disagreeing about which instances exist — with a third party joining in:
the author's own file, which asks for something neither of them
produces.

**Why 3 and not 4**, because the naming is independently wrong.
`_pattern_propagate` collects every face whose identifier starts with
the patterned feature's name. For `BoltPattern` that is
`RowPattern.instance_1.Cut1.*` — and **not** `Cut1.*`, the seed, which
does not carry the `RowPattern` prefix. So it clones one hole's worth of
names and not two. A correct 2 × 2 would need
`BoltPattern.instance_1.Cut1.wall` as well; nothing emits it.

**Worse than the mirror finding in the way that matters.** `mirror` was
latent — no shipped example called it (#374). This is in five shipped
parts, on the flagship `bolt_stack` and `engine_mount` assemblies. Those
solids render in the viewport, export to STEP, and are what a drawing
projects. **A file that says "four bolt holes" produces a part with
two**, and that is the failure the K1 rounding ruling was written
against: a part exported without a feature somebody asked for is wrong,
and it goes to a vendor as wrong.

### What would fix it, and what each costs

1. **Teach the evaluator to pattern a pattern.** The honest fix: the
   five parts gain the two holes their authors asked for. It is real
   feature work in `_apply_pattern_linear` / `_apply_pattern_circular`
   — a pattern would have to cache its *accumulated* result as a seed
   shape, or nested patterns be flattened into one instance list before
   evaluation. **Five solids change, so five `EXAMPLE_HASHES` rows
   move**, and every drawing of those plates gains two holes. The
   propagator's own seed-cloning gap has to be closed in the same
   change, or naming lands at 3 against a built 4.
2. **Stop naming what is not built** — the #374 shape, and a stopgap
   rather than a fix. Naming drops 3 → 2 and agrees with the solid; the
   parts stay wrong. Five hash rows move for the name change alone.
   Cheap, honest about the geometry, and leaves the wrong part shipped.
3. **Refuse the tree.** `mirror`'s warn-versus-raise question, which is
   Andrew's, applies here too: a pattern whose seed has no shape could
   raise rather than warn, so a nested pattern fails loudly at build
   instead of silently exporting half a part.

**Recommended: 1, and 3 for whatever remains unbuildable afterwards.**
2 alone should not ship on its own — it would make the tree
self-consistent about a part that is still not the part the file
describes, which is a worse place to stop than where we are, because it
removes the last signal that anything is wrong.

Not attempted here: this is a report, and which of the three to take is
the lead's call, with 3 needing Andrew.

---

## The rest of the sweep, and what it is *not* evidence of

157 named faces across the twenty parts are **unbound** — predictable by
`expected_attrs`, and matched to no OCC face. It would be wrong to
report that as 157 names the solid does not carry.

**Unbound is not the same as non-existent.** A name goes unbound either
because the face is absent or because the binder could not score it,
and separating the two needs the per-face provenance work the OCC seat
owns (`docs/face-binding-status.md`). The population is dominated by
classes that look like binder reach rather than naming lies:

| count | class |
|---|---|
| 65 | `revolve` `.lateral_N` |
| 58 | a cut's `.bottom` |
| 19 | `.top` or an extrude's `.side_N` |
| 15 | other |

The nested-pattern finding above is separated out precisely because it
does **not** rest on the binder: the evaluator says in its own warning
that it built nothing, and the cylinder count on the B-rep confirms it.
That is the standard the rest of this table does not meet, and it is why
only the one finding is reported as a finding.

One class is worth the OCC seat's attention when it next picks up
binding: **a through cut's `.bottom`**. A blind hole's bottom is a real
face and a through hole's is not, and the propagator names it either
way — the same condition-not-checked shape as the findings above, and
checkable in pure Python with `_extrude_axial_span`, which
`kenforma/geometry/_propagation.py` already uses to decide whether a cut
reaches a cap. It is listed here rather than fixed because telling a
genuinely absent `.bottom` from one the binder merely missed needs a
measurement this sweep did not make.

## Everything else is clean

`mirror` names nothing anywhere, as #374 left it. Every single-level
pattern — linear and circular, including `spur_gear`'s 58-name tooth
ring and `turbine_vane`'s two nested-in-sequence rings — names exactly
as many instances as the evaluator builds, which is what #302, #310,
#322 and #335 bought.
