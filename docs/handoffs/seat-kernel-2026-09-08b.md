# Seat 1 (geometry kernel) — handoff, 2026-09-08 (second of the day)

**This is the §7 rollover note.** The session is done after this merges;
the earlier `seat-kernel-2026-09-08.md` is my predecessor's, not a
duplicate of this one. Written against `main` at **5d79065**, with three
of my PRs still open (#275, #258, #261) — read their bodies before
assuming the tree matches this note.

*(Overtaken. All three merged: #258 as `fc8b914`, #261 as `edc2b85`,
#275 as `d199864`, which is `main`'s tip. Nothing in this note waits on
a PR any more.)*

Everything below was checked against the tree while writing.

---

> **Checked by the successor session, 2026-09-08** (team-plan §7 steps 2
> and 4). Every claim below was re-grepped or re-run against `main` at
> `d199864`, not read. Verdicts are inline, in italics, beside the claim
> they judge. **Sixteen claim groups: fifteen hold as written, one is
> overtaken by three merges**, and none is left unchecked — the OCC
> claim in §2 was checked after building a conda-forge environment here.
> The one non-verdict is the `Size()`/`Extent()` anecdote in §2, a
> historical account the tree can neither confirm nor deny, marked as
> such rather than as checked. Two things the
> note *asked for* have not happened, and are called out where they
> belong: the flake register still carries the superseded diagnosis (§4),
> and the units design doc still presents a file that does not exist as
> live code (§3).
>
> *Not a claim of the note's, but measured while checking and worth
> recording:* the cloud tier on `main` at `d199864` is **6,806 passed, 70
> skipped** (`pytest tests -m "not occ and not gpu and not display and
> not latex" -n 8`, Python 3.12).

---

## 1. Phase K1 — where it actually is

Andrew's two answers, relayed 11:17: **v1 is whole-face fillets and
chamfers only**, so the SDF viewport and the exported solid stay exact
and agree; and **a rounding that fails to build is an error, never a
warn-and-skip**.

| step | what | state |
|---|---|---|
| 1 | `part.named_edge()`, the selector D1 deferred | merged (#223) |
| 2 | text API, feature tree, build-order rule, `FeatureBuildError` | merged (#228) |
| 3 | the OCC B-rep build | merged (#241) |
| 4a | propagator registered, neighbours pinned, kinds reserved | merged (#254) |
| 4b | the faces a rounding creates, named and bound | ~~open (#275)~~ **merged** |

*(Checked. The five merge commits exist after `git fetch --unshallow`:
#223 `2ebbf76`, #228 `71b45ce`, #241 `4923858`, #254 `0b3ffef`, #275
`d199864`. `Part.named_edge` is at `kenforma/part/__init__.py:1015`;
`FeatureBuildError` at `kenforma/export/step.py:84`. Step 4b's row is the
one line of this note the tree has moved past.)*

**Andrew ruled on the naming, and the spelling is load-bearing.** A
rounding face is `<face>.side_<i>.fillet` / `.chamfer` — `i` indexes the
`side_<i>` on the far side of the edge, and it comes from the profile
(`_resolve_sketch_n_sides`), the same source `side_<i>` itself comes
from. The outline's `<face>.edge_<N>.fillet` was rejected because
`NamedEdge`'s `edge_<N>` is lexicographic by 3D start point — an OCC
walk — so on a tier without OpenCASCADE those names would mean
different faces than on a laptop.

*(Checked. The naming and its rationale are in
`kenforma/geometry/_propagation.py:1211-1218`; the index comes from
`_resolve_sketch_n_sides` (defined at `_propagation.py:137`, called for
rounding at `:1254`), the same function the `side_<i>` propagators at
`:598`, `:846` and `:1067` call. `tests/test_rounding_face_names.py` and
`tests/test_propagation_fillet.py` pass — 73 passed, 16 skipped across
the K1 files, the skips all "needs the built solid" / "needs the OCC
evaluator".)*

A wrinkle the next seat will meet: a name under the rounded face
decomposes to the *extrude*, so `expected_attrs`'s per-kind dispatch
would hand `Boss1.top.side_0.fillet` to `_extrude_attrs`, which knows
nothing about rounding. #275 intercepts before the dispatch rather than
adding an arm.

*(Checked, and it is the shape the note describes:
`kenforma/drawing/binding/expected.py:117` tests
`suffix.endswith(('.fillet', '.chamfer'))` and returns `_rounding_attrs`
before the `kind == 'extrude'` chain at `:126`, with the pattern
transform still applied to the result.)*

**Step 5 onward is the SDF viewport** (outline §3b) and **STEP export**
(§4). Neither is started. §3b is where Andrew's whole-face answer pays
off: the round-by-offset identity is exact for *every* edge of a
primitive, which is precisely the case v1 allows, so the viewport can
match the B-rep rather than approximate it. A selective fillet is the
case that would diverge, and it stays deferred.

*(Checked, and worth stating more sharply than the note does.
`GlslSdfCompiler.compile` (`kenforma/ui/gl/compiler.py`) branches on
`extrude`, `cut_extrude`, `pattern_linear`, `revolve`, `sweep` and
`pattern_circular`, and has no final `else`, so a `fillet` node is not
skipped-with-a-warning — it is **silently dropped**. `grep -rn
'fillet\|chamfer' kenforma/gpu/ kenforma/ui/gl/` returns exactly one
hit, an unrelated roughness comment at `shaders.py:449`. So the answer to
the note's own §7 item 2 — "start by checking whether `GlslSdfCompiler`
even sees the `fillet` node" — is no, and the viewport today draws an
unrounded part with nothing saying it did.)*

Also unbuilt, and worth knowing before anyone plans: the chamfer's
second form (two distances, or a distance and an angle). `distance=`
alone means 45° and nothing else is accepted.

*(Checked. `Part.chamfer(self, face, distance=None, name=None)` —
`kenforma/part/__init__.py` — with "Chamfer every edge of a named face,
at 45°" as its first docstring line and the second form named as
deferred. No angle or second-distance parameter exists.)*

## 2. What I know that the docs do not

**The broad `except Exception` in `FeatureEvaluator.evaluate` is still
there, and it still wraps seven other stub kinds.** `union`,
`difference`, `intersection`, `smooth_union`, `mirror`, `shell` and
`loft` warn and leave the solid unchanged, exactly as `fillet` and
`chamfer` did before K1. `FeatureBuildError` is the escape hatch —
`evaluate` re-raises it rather than warning — but *only rounding raises
it*. Andrew ruled about fillets; widening that to the other seven is a
decision nobody has taken, and it is the single highest-value thing
left in this file. Until then, any of those seven can still hand
someone a solid missing a feature their file asked for.

*(Checked, exactly as written. `FeatureEvaluator.evaluate`
(`kenforma/export/step.py`) re-raises `FeatureBuildError` and warns on
everything else; `_apply_feature` routes `('fillet', 'chamfer')` to
`_apply_rounding`, and the tuple immediately below it is `('union',
'difference', 'intersection', 'smooth_union', 'mirror', 'shell',
'loft')` — the same seven kinds, no more and no fewer. The "only rounding
raises it" half holds too: every `raise FeatureBuildError` in the file
sits between lines 603 and 823, which is `_apply_rounding` through
`_build_rounding` and nothing else.)*

The reason this matters more than it looks: while writing step 3 a
plain `AttributeError` in my own code (`TopTools_IndexedMapOfShape`
exposes `Size()`, not `Extent()`) was caught by that broad `except`,
reported as a warning nobody reads, and produced a part with **identical
volume, identical face count, and no error**. The forbidden outcome
arrived through a typo, not a design decision. That is why
`_apply_rounding` converts *any* unexpected exception into
`FeatureBuildError`, and why every rounding test measures volume or
counts faces instead of asserting on the call.

*(The story is recorded in `_apply_rounding`'s own docstring
(`step.py:618-631`), and the shipped code does call `unique.Size()`
(`step.py:774`), so the account is at least self-consistent. The
historical failure itself is not checkable from the tree, and I am not
claiming to have checked it.)*

**Declaring PMI on a face makes the feature that created it
un-suppressible.** `validate_datum_table` and `validate_tolerance_table`
run on every registry rebuild and raise when a declared face is gone —
and a suppressed feature's faces *are* gone. Measured on unmodified
main: suppressing `Boss1` on `bracket` already raised
`DatumFaceConsumedError` because it carries datums A/B/C. #258 extends
the same constraint to `Cut1`. So MBD annotation and the
feature-suppression workflow are mutually exclusive on any annotated
feature, which is a real question for a *reversible* operation.
Drawings seat's module; flagged, not changed.

*(Checked by re-running it, not by reading. On `main` at `d199864`,
suppressing each feature of `examples/bracket.kenforma` on a freshly
loaded part: `Boss1` → `DatumFaceConsumedError` ("Datum A was declared on
'Boss1.bottom'…"); `Cut1` → `ToleranceFaceConsumedError` ("A POSITION
tolerance was declared on 'Cut1.wall'…"), which is #258's extension
landing exactly as the note says; `HolePattern` → no error, so the
constraint is confined to annotated features rather than blanket.
`DatumFaceConsumedError` is `kenforma/geometry/datum.py:123`, raised from
`validate_datum_table` at `:296` and `:318`; the tolerance twin is
`kenforma/geometry/tolerance.py:112`/`:229`.)*

**Binding a named face mid-build must not go through
`NamedFace.edges` or `_matched_occ_faces`.** They walk back to the Part
and evaluate it *whole*, so calling them from inside `_apply_feature`
re-enters `evaluate()` on a feature list containing the node being
applied. Step 3 binds against `current_solid` with the binder's own
pieces (`expected_attrs`, `occ_face_attrs`, `seam_split_groups`,
`assign_matches_multi`) for exactly this reason.

*(Checked. `NamedFace._matched_occ_faces` (`kenforma/geometry/face.py:395`)
says so itself — "Walks to the part through the registry, evaluates (and
caches on the registry) the OCC compound, and asks the matcher" — and
`NamedFace.edges` at `:302` goes through it. `_apply_rounding` binds
against `current_solid` via `_matched_faces_on` (`step.py:695`), as
claimed.)*

**`BRepFilletAPI_MakeFillet.Add` and `MakeChamfer.Add` take edges only.**
There is no whole-face overload in pythonocc 7.9.3, so even a
whole-face rounding must enumerate the matched faces' edges. `Add(E)`
also builds a contour of *tangent* edges, so edges added ≠ edges passed.

*(Checked, after building a conda-forge environment in this sandbox.
`BRepFilletAPI_MakeFillet.Add` has exactly three overloads — `(E)`,
`(Radius, E)` and `(R1, R2, E)` — and every one takes a `TopoDS_Edge`;
there is no face overload, and the first's own docstring says "builds a
contour of tangent edges" in as many words. `MakeChamfer.Add` is the
same. One correction of detail: the OCC that installs here reports
version **7.9.0**, not the 7.9.3 the note names, so the claim is
confirmed for 7.9.0 and the version number is the note's rather than
measured.)*

## 3. Strict units

`curve_points` and the data-taking curve constructors require pint
Quantities, as `polyline` always did (#216). **The callable forms —
`curve_parametric`, `curve_explicit`, `curve_implicit` — are the
documented exemption**, recorded in
`docs/tier-1.5-strict-units-design.md` under "Exemption: the callable
curve forms", because `x(t)` returns a float and a function cannot
carry a unit. Their range tuples stay bare with them. The split is
drawn where the language forces it, not by curve form.

*(Checked. All five constructors are in `kenforma/sketch/_sketch.py`
(`polyline:249`, `curve_parametric:339`, `curve_explicit:357`,
`curve_implicit:374`, `curve_points:457`), the exemption is
`docs/tier-1.5-strict-units-design.md` §"Exemption: the callable curve
forms" at line 151, and `tests/test_sketch_curve_units.py` passes.)*

`kenforma/_units_contract.py`, which that design doc presents as the
live registry, **does not exist**. The table in the doc is
documentation, not code. Worth knowing before anyone tries to import it.

*(Checked — the file is absent — and this one is still live.
`docs/tier-1.5-strict-units-design.md:74` still reads "Maintained as a
registry: `kenforma/_units_contract.py`", which is the sentence that
misleads. `docs/` is the planner seat's, so this PR flags it rather than
editing it.)*

## 4. The warm-start "flake" was not a flake

Reported as `TestWarmStart::test_warm_start_flag_set[dense]` failing
under `-n 8`, with `_GLOBAL_CACHE` and process-shared state suspected.
Neither is involved. It reproduces **serially**, and the cache was
correct throughout.

`solve_assembly` infers the ground by asking which instances are still
at identity — reading `inst.transform`, which the same function
*writes*. So the next solve asks the question of different poses and
gets a different answer: on `engine_mount`, 2 free instances then 1,
and the free vector went from 12 numbers to 6. The cache checks
`len(cached) == len(x_cold)`, correctly refused a wrong-length vector,
and fell back to cold. Warm-starting had silently stopped happening on
the second solve of **every assembly with no `FIXED` mate**, not just
the one the test names. Fixed in #261 by inferring once and remembering
it. QA's register entry needs correcting.

*(Checked. The fix is `kenforma/assembly/solver.py:544-586` —
`assembly._inferred_fixed_names`, remembered even when empty — with the
whole account in the comment there, and
`tests/test_assembly_grounding_is_stable.py` passes. **The correction the
note asks for has not happened.** `docs/flake-register.md` still carries
the entry under §1 "Open" (lines 137-207), still attributing it to
`_GLOBAL_CACHE` and still calling the mechanism unproven — "does not yet
close the loop into a proven cause" — when #261 closed it and the cache
was never at fault. QA's file, so this PR does not edit it; the lead
should route it.)*

## 5. Examples added

- `examples/gusset_weldment.kenforma` (#244) — base plate, upright web,
  gusset; one groove weld, two fillet welds, for the drawings seat's
  weld sheet. Five aliased faces are the weld-symbol anchors.
- `examples/bracket.kenforma` (#258) — now declares its two geometric
  tolerances, so `bracket_gdt.kendraw` draws a view of them rather than
  a second definition.

**Every alias in a shipped example must be measured, not guessed.**
`side_N` is ordered by geometry, not by the order the profile was
written. The first draft of the weldment had `Web.side_0` down as the
web's −X flank; it is the underside. A weld symbol anchored there would
have pointed at the wrong face on a real drawing and nothing would have
complained.

*(Checked. `examples/gusset_weldment.kenforma` exists and renames exactly
five faces, at lines 136-140 — and none of them is `Web.side_0`; the web
flanks it aliases are `side_1` and `side_3`, consistent with the
correction the note describes. `examples/bracket.kenforma` declares two
tolerances, at lines 135 and 145. `examples/` now holds 32 `.kenforma`
files, not the 26 `docs/team-plan.md` §1 still reports.)*

## 6. Open questions, with owners

| question | owner | state |
|---|---|---|
| **STATUS item 13** — is `face()`'s canonical point on the bounding face or at the origin? | Andrew | Unanswered all round. `face('+Z')` sets `point_local = (0,0,0)` while promising "the part's bounding face". Shipped `engine_mount` solves fully interpenetrating — plate top 9.525 mm past bracket bottom — where the file says "flush"; four assemblies affected, largest 101.6 mm (`angle_bracket`). Fix built and validated, then reverted: it changes `mate_distance` from origin-to-origin to face-to-face and breaks 13 tests that encode the current convention deliberately, citing #113. |
| Should the other seven stub kinds raise rather than warn? | Andrew, via the lead | Not asked yet. See §2. |
| Should PMI annotation block feature suppression? | drawings seat | Flagged on #258. |
| Chamfer's two-distance form | Andrew | Deferred in the outline; nobody has revisited it. |

*(Checked, all four still open. STATUS item 13 is `docs/STATUS.md:370`,
worded as the note quotes it and still marked "Open, kernel seat". The
seven stub kinds still warn (§2 above). PMI-vs-suppression is reproduced
above and unchanged. The chamfer's second form does not exist in
`Part.chamfer`.)*

## 7. The first three things I would do next

1. **Land #275, #258, #261**, then re-read this note against the tree.
   *(Done — all three merged, and the annotations above are that
   re-read.)*
2. **K1 step 5 — the SDF viewport** (outline §3b). Whole-face rounding
   is exactly the case the round-by-offset identity does exactly, so
   this is the step where the viewport and the B-rep can be made to
   agree rather than merely coexist. Start by checking whether
   `GlslSdfCompiler` even sees the `fillet` node — it did not need to
   before step 3.
3. **Put the seven stub kinds to Andrew**, with the step-3 story from §2
   as the argument. It is the same ruling, one file, and the case is
   already made.

If Andrew answers item 13 instead, that is the higher priority: it is a
wrong-geometry bug in four shipped assemblies, and both branches of the
answer have their work written out in the table above.

---

*Written by seat 1 at rollover. Tree claims checked against `main` at
`5d79065`; PR numbers and test counts are from the PRs' own bodies,
each of which states the baseline it was measured against.*
