# Seat 1 (geometry kernel) — handoff, 2026-09-09

Third kernel session. Every claim below was re-checked against the tree
while writing, not carried from memory; where a check changed a number
the corrected one is here.

Merged this session: #283, #285, #290, #294, #296, #298, #302, #303,
#310, #315, #320, #322, #331, #335, #346. Open at rollover: **#360**,
the filleted example (§5). This note is the last of them — the lead
archives the session once it merges.

*(Both landed. All fifteen numbers resolve to merge commits on `main`
after `git fetch --unshallow` — #283 at `72657e6` through #346 at
`451502f` — #360 merged at `68f6815`, and this note is #362 at
`669520e`. So §5 is shipped as written, not pending.)*

---

**Checked against the tree by the replacement session, 2026-09-09**, per
`docs/team-plan.md` §7 step 2/4, at `main` `669520e`. Every checkable
claim was re-grepped or re-run, none read. Verdicts are the italic notes
below, beside the claim each answers.

**Twenty-two claims: twenty hold as written, two are wrong in a way that
would mislead — §1 item 4's outcome and §2's "both sides read".** The
note is unusually accurate for a handoff; both errors are in the
*consequence* drawn from a mechanism the note describes correctly, which
is a narrower failure than the last two rounds of note-checking found.

What that took, so it can be re-run: `git log` over the unshallowed
history for every PR number and every branch claim; a `micromamba`
OCC environment (`docs/STATUS.md` §4's recipe, pythonocc-core 7.9.3)
to build the solids §1 and §7 reason about; a direct probe of
`propagate_mirror` against `FeatureEvaluator` for §7 item 3; both suite
tiers. Nothing here rests on reading.

**One finding outside this note and outside seat 1's directories**, for
the lead to route: `kenforma/ui/gl/compiler.py`'s module docstring lists
`mirror → coordinate reflection in GLSL` among its supported features,
and the file has no `mirror` branch — `mirror` appears in it exactly
once, on that line. So all **three** places that claim to handle a
mirror do not: the propagator names faces (§7 item 3), the STEP
evaluator warns and skips, and the viewport's docstring advertises a
path it never had. Reported rather than fixed; `ui/gl/` is seat 4's.

---

## 1. Phase K1 is complete, and the seam rule is the part authors meet

`part.fillet(face, radius)` / `part.chamfer(face, distance)` build a
real B-rep, emit a rounded seam in the SDF viewport, and reach a STEP
file as analytic `CYLINDRICAL_SURFACE` entities. Whole-face only, and a
rounding that cannot build raises rather than skipping — both Andrew's,
2026-09-08.

*(Holds. `export/step.py`'s `_apply_feature` routes `fillet`/`chamfer`
to `_apply_rounding` above the stub list, and every path out of it that
is not a rounded solid raises `FeatureBuildError` — confirmed by
provoking one: see item 4 below.)*

**What an author has to know, and what nothing in the API tells them:**

1. **A rounding must be the last feature.** `kenforma/build_order.py`
   warns otherwise, because a later feature changes the solid the
   rounding was applied to. Measured on a bracket-shaped part: rounding
   before the holes and after them differ by **69.554363 mm³** — they
   are different parts, not two spellings.
   *(Holds. `build_order.py`'s `_check_rounding_is_last` is the warning,
   and the 69.554363 mm³ is `docs/k1-fillet-ordering-2026-09-09.md`
   line 42.)*
2. **The viewport refuses a rounding whose seam an intervening feature
   reaches** (#345, seat 4). It finds the host by name and only objects
   when something between them comes within the cap edge's radius. This
   replaced an adjacency rule that made (1) and the viewport
   contradictory — measured, reported in #331, resolved by the lead.
3. **The host's profile must be one `sk.polyline` or `sk.circle`.**
   Otherwise the viewport draws the host as its sketch's *bounding box*
   and refuses to round that. This is why `examples/bracket.kenforma`
   still has no fillet: its `flange_profile` is four constrained
   `sk.line` calls.
   *(Holds exactly — `bracket.kenforma:44-55`, four `sk.line` calls plus
   the constraint block, and `grep -c fillet` on the file is 0.)*
4. **Whole-face means every edge of that face.** Rounding a face that a
   hole passes through rounds the hole's rim too — into a **torus**,
   which `side_<i>` has no name for. That is why the shipped fillet is
   on `sae_manifold`'s `Block.bottom` and not `Block.top`: the top has
   the SAE-08 port's rim, and would have built five rounding faces and
   named four.

   > **⚠️ Corrected, 2026-09-09.** The arithmetic is right and the
   > outcome is not. Re-run with `Block.top` substituted for
   > `Block.bottom`: at the shipped **R1/8 the fillet does not build at
   > all** — `FeatureBuildError: OpenCASCADE could not fillet the 5
   > edges of 'Block.top' at radius 3.175 mm`. Five edges, as the note
   > says; five faces, never. Drop the radius to R0.01" and it does
   > build, and *then* the note's count is exactly right: the solid
   > gains four cylinders and **one torus**, and the registry names
   > `Block.top.side_0..3.fillet` — five built, four named.
   >
   > Worth the correction because the two failures are opposite. "Built
   > five, named four" is the §2 defect — a name missing for a face
   > that exists. What actually happens at R1/8 is the K1 ruling
   > working: a rounding that cannot build refuses the export. A reader
   > deciding whether `Block.top` is *safe to try* gets the wrong
   > answer from the note as written.

Rounding faces are `<face>.side_<i>.fillet` / `.chamfer`, derived from
the profile, so a tier without OpenCASCADE names them identically.

## 2. The pattern work — four defects, one shape

All four were the same failure: **naming and building disagreed about
which instances exist.** Each is now closed by one shared definition
that both sides read, in `kenforma/geometry/_propagation.py`.

> **⚠️ Corrected, 2026-09-09.** The four definitions are all there, and
> the four defects are all closed. *"Both sides read"* is true of
> **one** of the three: `export/step.py:993` imports
> `circular_pattern_step` and calls it. The other two the evaluator
> **restates** — `linear_pattern_extent`'s two conditions are spelled
> out again at `step.py:895-896`, and `circular_pattern_skips`' set is
> rebuilt as `set(params.get('skip') or [])` at `step.py:968`. Both
> restatements are deliberate and documented in place, and a test pins
> each against the solid rather than against a number, so the defects
> stay closed.
>
> The distinction is the whole lesson of this section, which is why it
> is worth being exact about: a definition *called* from both sides
> cannot drift; a definition *restated* on one side and pinned by a
> test can, and stays closed only for as long as the test does. If you
> add a pattern parameter, prefer the `circular_pattern_step` shape —
> it is the only one of the three that makes the next disagreement
> impossible rather than merely detectable.

| Defect | Was | Definition now shared |
|---|---|---|
| 2-D linear patterns named one axis (#302) | 3×2 plate built 6 holes, named 3 | `linear_pattern_extent` |
| Second axis unreachable alone (#310) | `count=1, count_2=3` built 1 of 3 | same |
| Circular `skip` named what it never cut (#322) | 6-hole ring, `skip=[1,3]`: 4 cut, 6 named | `circular_pattern_skips` |
| Partial sweeps placed instances differently (#335) | 180°×4 built at 60°, predicted at 45° | `circular_pattern_step` |

**The lesson worth carrying:** an extent worked out independently in two
places is an extent those places will eventually disagree about. #302
found three call sites disagreeing; the later three were each caught by
looking for the same shape somewhere else. If you add a pattern
parameter, put its interpretation in `_propagation.py` and have the
evaluator and the drawings binder read it.

`part.pattern('P').instance(2).face('wall')` (#315) is D1 Commit 5,
fifteen months late. It resolves through `Part.named_face`, so aliases
and not-ACTIVE diagnostics are unchanged — addressing, not a second
lookup path.

## 3. What I know that the docs do not

- **`_pattern_propagate` accepts a plural `features` key** that no
  constructor writes. `PatternRef.features` reads both. The ambiguity
  branch in `_resolve` is reachable the moment a multi-feature pattern
  exists.
  *(Holds. `'features'` appears in no `Part` constructor — the only
  writers of the string in `kenforma/` are snapshot/serialisation code
  and the two readers themselves — and `pattern_ref.py:305-308` is the
  same two-key read as `_propagation.py:1225-1230`.)*
- **Instance 0's empty prefix is a trap.** A bare role name goes to a
  registry that resolves *aliases first*, so a face aliased `'wall'`
  anywhere on the part would answer. Every candidate is
  ownership-checked; keep that if you touch `_resolve`.
  *(Holds. `pattern_ref.py:_resolve` gates both probes and every
  feature-qualified candidate on `self._owns(...)`, and
  `test_an_alias_cannot_shadow_a_role_on_instance_zero` pins it.)*
- **`skip` does not renumber.** Instance 4 stays at index 4, which is
  what lets the drawings binder position by `instance_idx` without
  knowing `skip` exists.
- **Role names for the standards helpers are feasible in pure Python.**
  The helpers do not emit their own node kind — `oring_groove` returns
  a plain `revolve` — but they stamp their own params on it
  (`groove_bore_dia_si`, `groove_depth_si`), so a propagator can
  recognise one, and `revolve_segments` already separates the segments.
  *(Holds, with one detail for whoever picks this up. `oring_groove`
  calls `cut_revolve`, which sets `node.kind = 'revolve'` and leans on
  the `hollow` flag — so "a plain `revolve`" is right about the kind.
  `groove_depth_si` is stamped by **both** groove helpers
  (`part/_oring.py:211` and `:370`); `groove_bore_dia_si` only by the
  axial one — the radial helper writes `groove_seal_dia_si` and
  `groove_gland_type` instead. A recogniser keyed on
  `groove_bore_dia_si` alone would see half the grooves.)*
  Two decisions block it, not feasibility: replace the primitive names
  or add alongside (aliases are **not** a third option — part-global and
  single-valued, so two grooves collide), and what the names should be.
- **`mirror` names faces for geometry that is never built** — see §7,
  item 3. Measured, latent, and the most extreme instance of §2's shape.
  *(Holds, and re-measured — see §7 item 3.)*
- **The example sweep hides tier-specific breakage.** Three SPLIT
  references survived a clean cloud run in display-marked tests and
  docs. Grep every file type, not just what the tier you ran collects.

## 4. Constraints, `bolt_stack`, and the STEP guard

- **`ConstraintExpr.__eq__` threw away the second entity** (#290).
  `sk.distance(a, b) == 5*inch` produced **no equation at all** and the
  solver still reported CONVERGED; `sk.angle(a, b) == 45*degree`
  silently constrained a different thing. `rhs` is now filled only when
  empty.
  *(Holds. `sketch/_base.py:86` — `ConstraintExpr.__eq__`, whose
  docstring states the two families and the conditional fill.)*
- **Fixing it made `_angle`'s two-line branch reachable for the first
  time, and it was wrong twice** — `cross - dot*tan(t)` is ~1.6e16·dot
  at a 90° target, and with `cross` built as `b × a` its root is
  θ = −target, so asking for +45° settled at −45°. Both fixed.
- **The `bolt_stack` parity failure was two causes at once** (#294),
  not the environment sensitivity the flake register recorded: #261's
  grounding fix had stopped a re-derivation that was making the
  comparison vacuous, which exposed that dense and sparse solvers
  converge to different residuals (4.2e-9 vs 1.2e-15) under one 1e-8
  tolerance. Fixed by raising the *test's* tolerance one decade, not by
  touching solver behaviour.
  *(Holds. `tests/test_gpu_sparse_mate_solver.py:114` —
  `'bolt_stack.kenforma': 1e-7` — with the 4.2e-9 / 1.2e-15 residuals
  and the reasoning in the comment block above it.)*
- **`test_step_rounded_solids.py` had the `occ` marker and no guard**
  (#320): 11 failures on a pip-only checkout. The two that *passed*
  were worse — the export-control tests, green only because the ITAR
  gate refuses before the tree is evaluated, which is the ordering they
  exist to pin. A marker selects a tier; it does not skip anything.
  *(Holds. `tests/test_step_rounded_solids.py:49` is
  `pytestmark = pytest.mark.occ` and `:69` is the
  `pytest.importorskip('OCC.Core', ...)` the file lacked.)*

## 5. Examples

`sae_manifold` gains an R1/8 edge break on `Block.bottom` — the first
shipped part carrying a rounding, closing the gap
`test_drawing_radial_on_fillet.py` named. **For the drawings seat:** the
faces are `Block.bottom.side_0.fillet` through `side_3`, radius
3.175 mm. One hash row moved, and alone — that file is instanced
nowhere else, unlike `bracket`, which would take four rows with it.

*(Holds, all of it. `examples/sae_manifold.kenforma:105-111` is the
`EDGE_BREAK = 0.125 * inch` fillet on `Block.bottom`, and 0.125 in is
3.175 mm exactly. `tests/test_geometry_hash.py:357-362` records the
single moved row and gives the same reason for its being single.)*

## 6. Open questions, with owners

| Question | Owner |
|---|---|
| Should the seven other stub kinds raise rather than warn? **`mirror` is one of the seven**, and §7 item 3 shows it also *names* faces it never builds — so this question is less abstract than it looks, and answering it settles half of that finding | Andrew |
| STATUS §4 item 13 — `face()`'s canonical point | Andrew |
| Role names: replace or add alongside, and what names? | Andrew, via the lead |
| `seat/kernel-k1-sdf-rounding`, `seat/kernel-k1-prediction` — stale remote branches, `git push --delete` refused by this sandbox's proxy | Andrew |

*(Still open: both branches are on the remote at
`669520e` — `origin/seat/kernel-k1-sdf-rounding` and
`origin/seat/kernel-k1-prediction`. The other three rows are questions
rather than tree claims; the first of them is what makes §7 item 3 a
"stop naming" fix rather than a "build it" one.)*

## 7. The first three things I would do next

1. **Role names for the standards helpers** — the only unblocked seat 1
   item, once the two decisions in §6 are answered. §3 has the
   mechanism; eight examples call the five helpers, so expect a hash row
   each.
   *(Holds: eight `.kenforma` files call one of the five —
   `b165_flange`, `b165_rtj_flange`, `m8_hex_bolt`, `oring_endcap`,
   `oring_housing`, `oring_piston`, `sae_manifold`, `tapped_flange`.
   Note that this item is **blocked**, not unblocked: its own sentence
   says "once the two decisions in §6 are answered", and they are not.)*
2. **Fillet the bracket**, after seat 4 teaches the viewport to read a
   constrained-line profile — or decide that rewriting `flange_profile`
   as a polyline is acceptable, which needs someone to confirm
   `side_0..3` keeps its order, since datums B and C point at
   `side_3` and `side_0`.
   *(Holds, and the datum claim is exact:
   `drawings/bracket_gdt.kendraw:89-90` — "bracket.kenforma declares
   A = Boss1.bottom, B = Boss1.side_3, C = Boss1.side_0". So a
   re-ordering would move two of the three datums of a shipped GD&T
   sheet, which is the reason the note gives for wanting it confirmed
   first.)*
3. **`mirror` is the same defect as §2, and worse.** I looked for the
   shape once more before writing this and found it: `propagate_mirror`
   clones every face of the mirrored feature into a `<Mir>.` namespace,
   while `FeatureEvaluator` lists `mirror` among its **stubs** — it
   warns *"not yet supported by STEP export — skipped"* and returns the
   solid unchanged. Measured on a mirrored boss: **6 faces named, no
   geometry built at all.** Not 6-vs-3 like the 3×2 plate; 6-vs-0.
   Latent, because no shipped example calls `.mirror(` — the same reason
   circular `skip` sat unnoticed. Either give the evaluator a real
   mirror or stop the propagator naming one; naming faces for a body
   that does not exist is what #302, #310, #322 and #335 were each
   about.

   *(**Confirmed, re-measured, and fixed.** A plate with a boss
   mirrored about `YZ` names `Mir.Boss.bottom`, `.top` and
   `.side_0..3` — six — and `FeatureEvaluator.warnings` is
   `["Feature 'Mir' (kind=mirror) not yet supported by STEP export —
   skipped."]`. The solid measures 204838.3 mm³, which is the plate
   plus **one** boss to the last digit: not a reduced mirror, no
   mirror. `grep -rl '\.mirror(' examples/ drawings/` is empty, so
   latent holds too.*

   *The fix follows in its own PR, in the direction the note's "or"
   allows and the §6 question forces: the propagator refuses to name
   what the evaluator will not build, the same shape as the circular
   `skip` fix. Giving the evaluator a real mirror is the better answer
   and is not this seat's to choose while the warn-versus-raise
   question for the seven stub kinds is with Andrew.)*
