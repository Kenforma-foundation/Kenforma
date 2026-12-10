# G30 — AIDL hierarchical sketch solver (phase 1 spec)

**Status:** Path A landed (#2977, `cbd7ca6b41d3e66da64e65a3ecc884a0e823985f`; live membership #2998; review nits #3009, `c5397308fc2a03d62ebefb7508c32a7605bfb0f6`). 2026-10-01 STATUS fold starts L261 with `shipped`. Foundation approved licence and
interchange at `ea2d7ed3` (review 5372714502). Lead approved Path A at
`035735b1` (issuecomment-5920889122; approval carries over this fold).
**Branch:** `cursor/g30-aidl-spec-03f5`
**Base:** `main` `1975d091`
**Moves:** G30 AIDL (spec)
**Seat:** Foundation (licence / interchange). Kernel builds the later
code PR after Lead approves this spec.
**Launched-by:** Planner (Lead 2 / Andrew ruling 2026-09-30 5:21 PM CT)
**Review folded in:** Foundation comment on #2973 (APPROVED, licence
R1–R4; Path A vs Path B is Lead's call under §11; nit §5.2 "an invented").
Lead issuecomment-5920889122: Path A for Oct 13 and it counts toward
credit; TransverselyAligned stays unknown; `emit_aidl` stays emit-only;
R1–R4 stand; code PR is Kernel Review A then QA; STATUS fold may mark
L261 shipped after the code PR, subject to rescore.

Andrew, via Lead 2 on 2026-09-30, staffed the unowned G30 row for the
Oct 13 release: spec first, then a separate code PR.

This spec does not edit `docs/competitive-feature-matrix.md`. A later
rescore may start the cell with `shipped` only after the code PR lands
and Lead confirms the close path.

## 1. What AIDL is here

AIDL is Jones, Hähnlein, Zhang, Ahmad, Kim, and Schulz, *A Solver-Aided
Hierarchical Language for LLM-Driven CAD Design*, arXiv:2502.09819,
Computer Graphics Forum 2025. The paper's name is AI Design Language: a
solver-aided hierarchical CAD DSL. Models are a tree of `Structure`
nodes (`Assembly`, `Solid`, `Hole`) plus geometry and constraints. A
recursive solver walks that tree. Code from the authors lives at
[deGravity/aidl](https://github.com/deGravity/aidl) (no SPDX licence on
that repository as of this writing).

Kenforma already ships an **independent** AIDL-ish interchange in
`kenforma.solver.aidl` (promoted 2026-09-15; cite the paper). The public
entries are:

| Direction | Entry | What it does today |
|---|---|---|
| Emit | `emit_aidl(obj)` | Walk a Kenforma sketch / `Part` / `Assembly` / `Drawing` → AIDL text |
| Parse | `parse_aidl(text)` | `ast` only — no `exec`, no live LLM |
| Consume | `sketch_from_aidl(text)` | Reconstruct a `Sketch` |
| Consume | `assembly_from_aidl(text)` | Reconstruct placement mates |
| Solve | `solve_aidl(obj)` | Solid → `ConstraintSolver`; Assembly → `solve_assembly` |

The hierarchical loop behind Kenforma sketch residuals already shipped
(`kenforma.solver.hierarchical`, arXiv:2502.09819). Overlay under / over
/ well chrome reads Jacobian-rank `ConstraintSystemStatus`. That is not
G30 credit.

A `.kenforma` file stays the source of truth. AIDL is interchange, not
a second kernel and not a language a user types instead of Python.

## 2. What the G30 row needs

| Doc | What it says |
|---|---|
| `docs/roadmap.md` G30 | AIDL hierarchical sketch solver (L261). Missing: `solve_aidl` solves one named residual, or Abutting+ closed honestly. Seat: Kernel. State on this tip: **unowned**. |
| `docs/competitive-feature-matrix.md` L261 | Partial. Hierarchical loop + rank chrome + DSL emit + `solve_aidl` consume or honest refuse through Wave 206 and named Waves 207–243 through OnFront. Wave 379 (#2500) is honest empty abutting 219+220 and does not add a constructor. #2531 / #2532 / #2537 retired leftover sentinels; that cleanup is not a new consume. TransverselyAligned stays unknown. `emit_aidl` still does not solve. No AABB invent. `entity_dof` (#2511) is per-entity rank, not an AIDL solve. Drawing consume walks Solid / Assembly children (no sheet residual). |
| `docs/backlog.md` | Proposed: `solve_aidl` solves one named residual, or the Abutting+ family is closed honestly. No new empty slot. `emit_aidl` stays emit-only until a solve fork says otherwise. |
| Matrix "Suggested next 5" #2 | A real residual **or** an honest close of the Abutting+ family. Not a redo of OnFront / CenteredWith / the Wave 206 set. Not an invented constructor. Overlay "N DOF left" is named there as Feel work; that chip is G1 / G18, not G30. |

A row scores only when its Kenforma cell starts with `shipped`. There
are no half points.

**Honest empty leftover is not credit.** The leftover-slot-after-after
ladder in `kenforma/solver/aidl.py` and STATUS already records that
specialized first-class Abutting+ names are exhausted. That is Partial.
#2531 / #2532 / #2537 deleted sentinels and did not move the cell.

**Honest close** (the Oct 13 recommendation) is a named, tested close of
the Abutting+ family: enumerate the constructors, refuse unknown
leftover-slot / invented names with a stable "family is closed"
sentence, pin the closed set, and stop adding leftover-slot comments.
That is not another empty slot.

**One named residual** (the other credit path) is a `solve_aidl` consume
that drives geometry for a constructor that is not already in the Wave
206 set and not OnFront / CenteredWith. It must map onto an existing
Kenforma residual or mate. It must not invent AABB geometry and must
not invent TransverselyAligned.

## 3. Goals

1. Write down what G30 credit is, so a later Kernel PR can land one
   slice and a rescore can start the cell with `shipped`.
2. Keep `.kenforma` as the authoring source. AIDL stays interchange.
3. Keep `emit_aidl` emit-only unless Lead names a solve fork.
4. Close the leftover-slot ladder. No new empty constructor. No AABB
   invent. TransverselyAligned stays unknown.
5. Record the Foundation licence line: cite the paper; do not vendor
   unlicensed `deGravity/aidl`.
6. Name the acceptance tests the code PR must add or keep green.

## 4. Non-goals (this spec and the Oct 13 code PR)

- Product code in this PR.
- Overlay "N DOF left" chip, per-entity colour, jump, or conflicting vs
  redundant split (G1 / G18; `docs/sc-u2-dof-feedback.md`).
- JARVIS / `ToolLoop` / the removed AI dock (G29, never).
- CADENA, CADFS train, DualBrep.
- A new first-class `sk.*` factory. Sketch constrain methods end at
  `centered`.
- A Drawing sheet residual.
- Making `emit_aidl` solve.
- Inventing TransverselyAligned, AlignedWith, or any leftover-slot name.
- Rescoring the matrix in this PR.
- Vendoring, linking, or copying `deGravity/aidl`.

## 5. User-facing surface and language shape

A user does not write AIDL. They write a `.kenforma` file. F5 / 
`kenforma run` / `kenforma check` execute that file. The sketch solver
is `ConstraintSolver`. AIDL text is an optional interchange a later
tool, test, or (parked) look-loop can emit or consume.

### 5.1 Kenforma source (the thing a user writes)

```python
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='bar',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def bar_profile(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(1.0 * inch, 0.0 * inch, name='B')
    l = sk.line(a, b, name='L')
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l),
        sk.length(l) == 5.0 * inch,
    )
    return sk

part.extrude(bar_profile, depth=0.25 * inch, name='Bar')
```

Lengths stay pint quantities. A bare number is a `TypeError`. Counts
stay integers. That is the Kenforma writing contract (`DESIGN.md`).

### 5.2 AIDL text Kenforma already emits for that sketch

`emit_aidl` of the sketch is AIDL-ish text. Goldens in
`tests/test_aidl_emit.py` (`TestGoldenEmit`) pin the shape. The length
plus horizontal case is:

```text
Solid("sketch")
A = Point((0.0 * inch, 0.0 * inch), fixed=True)
B = Point((1.0 * inch, 0.0 * inch))
L = Line(A, B)
AddConstraint(Horizontal(L))
AddConstraint(Length(L, 5.0 * inch))
```

Distance emit uses the paper's equation form, not an invented
`Distance` constructor on emit:

```text
AddConstraint(Equation(Distance(A, B) == 5.0 * inch))
```

`sk.fixed_point` is Geometry `fixed=True`, not `AddConstraint(Fixed)`.
`sk.radius` on a circle emits `Diameter` (value is 2r). Two or more
disjoint emittable groups nest as `Structure` children.

### 5.3 Authored AIDL consume (interchange in, Kenforma residual out)

`solve_aidl` parses authored text (`ast` only) and, when the constructor
has a residual, drives `ConstraintSolver` or `solve_assembly`. A length
that is off target moves:

```text
Solid("sketch")
A = Point((0.0 * inch, 0.0 * inch), fixed=True)
B = Point((4.0 * inch, 0.0 * inch))
L = Line(A, B)
AddConstraint(Length(L, 5.0 * inch))
```

After `solve_aidl`, B is at 5 inch. `emit_aidl` of the same off-target
sketch does **not** move B (`TestSolveHonestScope.test_emit_does_not_solve_length`).

A constructor without a Kenforma residual refuses. Sketch `Centered`
with a third argument stays put and warns (`not invented`). Mixed /
point / line-circle Above is an honest refuse. Width / Height / Depth
are unary AABB sizes and refuse. No AABB is invented from pose.

### 5.4 Assembly placement (Abutting+ today)

Authored assembly `AbuttingRight(a, b)` consumes as AIDL Abutting+
horizontal: the same `+X` / `-X` faces as `RightOf`. Two-arg is a flush
coincident mate. A third argument is authored `mate_distance` and is
never invented. `OnRight` is the paper's alias of `AbuttingRight`.
`AbuttingTop` / `OnTop` / `Atop` are the vertical family (same `+Z` /
`-Z` as `Above`). `AbuttingFront` / `OnFront` are the longitudinal
family (same `+Y` / `-Y` as `InFront`).

Kenforma **emit** of a mate-derived `LeftOf` stays `LeftOf`. It does
not invent `AbuttingRight` from AABB (`TestAbuttingRightHonesty`).
Emit of `Above` does not invent `Atop`. Emit of `InFront` does not
invent `OnFront`.

Sketch Abutting+ names refuse: there is no XY residual. They are not
turned into a bbox hinge.

### 5.5 Closed Abutting+ constructor set

These are the first-class Abutting+ names Kenforma already consumes
or honestly refuses. The Oct 13 close enumerates this set and stops.

| Axis | Constructors | Same faces as | Sketch |
|---|---|---|---|
| Horizontal | `AbuttingRight`, `OnRight` | `RightOf` (`+X` / `-X`) | honest refuse |
| Vertical | `AbuttingTop`, `OnTop`, `Atop` | `Above` (`+Z` / `-Z`) | honest refuse |
| Longitudinal | `AbuttingFront`, `OnFront` | `InFront` (`+Y` / `-Y`) | honest refuse |

After `OnFront`, STATUS and AIDL list no further first-class leftover
name. `TransverselyAligned` is not in this set and is not invented.

## 6. Map onto `.kenforma` and the kernel

```
.kenforma source
      │
      ▼
execute_kenforma_source()          kenforma.units / kenforma.runner
      │
      ▼
Part / Assembly                    kenforma.part / kenforma.assembly
      │
      ├─► @part.sketch             kenforma.sketch
      │         │
      │         ▼
      │   ConstraintSolver         kenforma.solver
      │   hierarchical loop        kenforma.solver.hierarchical
      │   emit_aidl / solve_aidl   kenforma.solver.aidl   (interchange)
      │
      └─► solve_assembly           kenforma.assembly.solver
```

Rules the code PR must keep:

1. **Source of truth.** A user edits Python. `solve_aidl` may reconstruct
   a sketch or mates from authored AIDL text. It does not replace
   `@part.sketch` or `Assembly.mate_*`.
2. **No `exec`.** Parse is `ast` only. No live LLM.
3. **Units.** AIDL literals use the same pint tokens Kenforma emit
   already writes (`inch`, `mm`, `degree`, …). Consume does not wrap a
   bare number as a length.
4. **Residuals, not AABB.** A consume maps onto a named Kenforma
   residual or mate, or it refuses. Pose boxes are not measured to
   invent a size, a gap, or a constructor.
5. **`emit_aidl` does not solve.** Emit walks authored constraints and
   mate-derived compositional names. It does not run `ConstraintSolver`
   and it does not invent Abutting+ from AABB.
6. **Drawing.** Consume walks Solid / Assembly / nested Drawing
   children. There is no sheet residual. Views and annotations are not
   reconstructed.
7. **`entity_dof` is not this row.** Per-entity rank (#2511) stays on
   G1 / G18.

Pointer for readers: `docs/how-the-kernel-works.md` §2.

## 7. Licensing and Foundation

Kenforma's split is locked 2026-09-20 (`LICENSE`, `GOVERNANCE.md`):
AGPL-3.0 for the geometry kernel, SDF renderer, and drawings engine;
Apache-2.0 for the format specification, parser, CLI, conformance
suite, and desktop app. Contributions are DCO 1.1. There is no sitting
foundation TSC. Andrew is BDFL.

AIDL touches four licence questions. Foundation ruled on them at
`ea2d7ed3` (review 5372714502). The answers below are locked for G30.
Path A vs Path B, and whether Path A is credit, stay Lead's call
(§11). Nothing here needs Andrew.

**R1. Do not vendor `deGravity/aidl`.** Foundation confirmed. The
GitHub API reports `license: null` on
[deGravity/aidl](https://github.com/deGravity/aidl) (checked
2026-09-30). A public repo with no licence grants no rights, so it is
not an approved dependency. Kenforma stays an independent
implementation. Using the paper's constructor names as an interchange
vocabulary (`AbuttingRight`, `OnRight`, `Atop`, …) is fine. Do not
copy the authors' source, their examples verbatim, or the paper's
figures. The later code PR does not copy files, link, or submodule
that repo.

**R2. Citing the paper is allowed.** Foundation confirmed. Keep citing
arXiv:2502.09819 / CGF 2025 wherever it is already cited
(`ROADMAP.md`, `docs/decisions.md` 2026-09-15 promote,
`kenforma/solver/aidl.py`). Ideas from a paper are not a code import.

**R3. Stay on the existing Kenforma licence map.** Foundation
confirmed for G30. The G30 code PR does not remap SPDX identifiers or
move `aidl.py`. `kenforma/solver/` is part of the geometry kernel
under locked Decision 2, so it is AGPL-3.0. `GOVERNANCE.md` names
only `geometry`, `gpu`, and `drawing`; that wording gap is a separate
licence-map PR when the Foundation seat is active again, and it does
not block this spec or the code PR. Splitting AIDL text into an
Apache format is not planned. That would need Andrew and is not G30
work.

**R4. No new dependency.** Foundation confirmed. The code PR does not
add a PyPI package for AIDL. Pint, sympy, and the existing solver
stay.

Company products (hosted registry, controlled / ITAR tier) are out of
this repository and out of this spec.

## 8. Oct 13 close: Path A (honest family close)

Lead approved Path A at `035735b1` (issuecomment-5920889122). Path A
meets matrix L261's "honest close of Abutting+" wording, so it counts
toward credit; the next rescore confirms it. Path B is post-release.

### Path A — honest close of Abutting+

Kernel, one PR, after this spec:

1. Name the closed set from §5.5 in `kenforma/solver/aidl.py` as a
   single frozen collection (not a leftover-slot comment ladder).
2. Unknown leftover-slot names and invented constructors
   (`TransverselyAligned`, `AlignedWith`, `leftover-slot`, and any
   name not in the closed set and not already a first-class consume
   or refuse) refuse with one stable sentence that includes
   `Abutting+ family is closed`. Positions / mates are unchanged.
3. Collapse the leftover-slot-after-after comments in `aidl.py` to
   that closed-set statement. Do not add another "after OnFront is
   empty" paragraph.
4. Do not add a constructor. Do not invent AABB. Do not make
   `emit_aidl` solve.
5. Existing consume of authored `AbuttingRight` / `OnRight` /
   `AbuttingTop` / `OnTop` / `Atop` / `AbuttingFront` / `OnFront`
   stays. Existing honesty tests stay green.

This is credit because it **closes** the family. It is not another
honest-empty leftover.

### Path B — one named residual (post-release)

Lead parked Path B after Oct 13. A later solve fork, only if Lead
names the constructor. Rules:

- Not a redo of Length / Angle / Diameter / Radius / Arc / Equal /
  EqualLength / EqualRadius / EqualAngle / OnCurve / Concentric /
  Distance / Fixed / AtMidpoint / Coincident / Tangent / Symmetric /
  H/V/Perp/Parallel / Hole Diameter / OnFront / CenteredWith.
- Not TransverselyAligned (unknown; do not invent).
- Must map onto an existing Kenforma residual or mate.
- `emit_aidl` still does not solve unless that fork explicitly says so.

No constructor on this list is proposed here. Asking Kernel to invent
one is how the leftover ladder started.

## 9. Acceptance tests (later Kernel code PR)

`tests/test_cited_test_names_exist.py` scans `kenforma/` and `tests/`,
not `docs/`. Names below are for the code PR. This spec PR adds no
test stub.

### 9.1 New tests (Path A)

File: `tests/test_aidl_abutting_family_closed.py`. Class:
`TestAidlAbuttingFamilyClosed`.

1. `test_closed_constructor_set`. The frozen set equals
   `{AbuttingRight, OnRight, AbuttingTop, OnTop, Atop, AbuttingFront,
   OnFront}`. A first-class alias already consumed is in the set. A
   leftover-slot name is not.
2. `test_unknown_name_refuses_family_closed`. `solve_aidl` of authored
   `AddConstraint(TransverselyAligned(a, b))` (and one leftover-slot
   spelling if parse reaches it) does not move geometry, does not add
   a mate, and a warning or error contains the exact substring
   `Abutting+ family is closed`.
3. `test_emit_does_not_invent_abutting`. Mate-derived `LeftOf` /
   `Above` / `InFront` emit stays those names. The emitted text does
   not contain `AbuttingRight`, `Atop`, `OnFront`, or
   `TransverselyAligned`. This is the same honesty
   `TestAbuttingRightHonesty` / `TestAtopHonesty` / `TestOnFrontHonesty`
   already pin; the new test pins the closed-set sentence next to them
   so a later leftover cannot reopen the family.
4. `test_authored_abutting_right_still_consumes`. Authored assembly
   `AbuttingRight` still consumes as the `+X` / `-X` flush (two-arg)
   already pinned in `tests/test_aidl_solve_consume.py` /
   `tests/test_aidl_solve_mates.py`. Closing the family does not
   retire a shipped consume.
5. `test_emit_still_does_not_solve`. Off-target `Length` emit leaves
   the free point unmoved (`TestSolveHonestScope.test_emit_does_not_solve_length`
   stays). The new file may call the same fixture; it must not invert it.

### 9.2 Tests that stay green (no rewrite)

- `tests/test_aidl_emit.py`: `TestGoldenEmit`, `TestAbuttingRightHonesty`,
  `TestAtopHonesty`, `TestOnFrontHonesty`, `TestEmitScope`
- `tests/test_aidl_solve_honesty.py`: `TestAidlMixedKindHonesty` and
  the per-kind honesty classes
- `tests/test_aidl_solve_consume.py`: `TestSolveLength`, `TestSolveAngle`,
  `TestSolveHonestScope`, `TestSolveAssemblyPlacement`
- `tests/test_aidl_solve_mates.py`
- `tests/test_aidl_solve_compare.py`
- `tests/test_cited_test_names_exist.py` (plain tier)

### 9.3 Path B tests (only if Lead names a residual)

A consume test that the named constructor moves geometry or mates, plus
the matching honesty refuse for mixed / unary / invented AABB. Do not
write those tests until Lead names the constructor.

### 9.4 Matrix cell after the code PR

The code PR's `Moves:` line is `G30 AIDL`. Its `User-visible change:`
is `none` (interchange close, not a GUI). The cell stays Partial until
a rescore finds it starting with `shipped`. Prefer Partial over a false
shipped if Path A lands and Lead later wants Path B instead.

## 10. Phasing before 13 October 2026

Today is 2026-09-30. The release is 2026-10-13.

| When | Who | What |
|---|---|---|
| This PR | Foundation + Lead approved | Spec approved. Limit: 2 review rounds. |
| Next gate after approval | Planner launches Kernel | One code PR: Path A unless Lead named Path B in review. |
| Code PR CI | Kernel | Plain-tier AIDL tests + `test_cited_test_names_exist`. No hardware full dispatch. Docs-only this PR; the code PR touches `kenforma/solver/` and `tests/`, so ci / pr-tier / hardware quick apply then. |
| After merge | Planner | Point `docs/roadmap.md` G30 and `docs/backlog.md` at the merge. Do not rescore here. The next STATUS fold whose number is divisible by 25 may start the cell with `shipped` if Lead agrees Path A is credit. |

There is no time before Oct 13 for a leftover ladder, a new `sk.*`
factory, or an overlay chip. Path A is sized as one Kernel PR. Path B
needs a named constructor first and may miss the release if that
ruling comes late.

## 11. Open questions for Lead

Answered by Lead at `035735b1` (issuecomment-5920889122):

1. **Is Path A credit?** Yes. Path A for Oct 13. It meets L261's
   "honest close of Abutting+" wording, so it counts toward credit, and
   the next rescore confirms it. Path B is post-release.
2. **TransverselyAligned.** Stays unknown and refuses. Do not invent it.
3. **`emit_aidl` stays emit-only** through Oct 13.
4. **Licence R1–R4.** Foundation's rulings stand. No vendoring,
   linking, or copying of `deGravity/aidl`.
5. **Who reviews the code PR?** Kernel Review A, then QA. Review B
   only if residuals change, which Path A must not do.
6. **Rescore.** After the code PR merges, a STATUS fold may mark L261
   `shipped`, subject to the normal rescore.

## 12. Implementation plan (code PR, after approval)

Kernel (`kenforma/solver/aidl.py`, tests):

- Add the frozen closed-set constant next to the Abutting+ consume
  tables. One name, used by parse / solve refuse and by the test.
- Refuse unknown Abutting+ / leftover-slot / invented names with the
  exact substring `Abutting+ family is closed`.
- Replace the leftover-slot-after-after comment block with a short
  pointer to that constant and to this spec.
- Do not touch `kenforma/ui/`, `kenforma/gpu/`, or overlay chrome.
- Tests as §9.1. Shared registry: none. No command spec, palette row,
  or schema version.

Out of the code PR: `docs/competitive-feature-matrix.md` rescore,
`entity_dof` chrome, JARVIS, CADENA.

Hardware quick run: not this spec PR (docs-only; hardware.yml path
filter skips `docs/**`). The code PR records its own hardware line.

User-visible change (planned for the code PR): none. Interchange
honesty. A user still writes `.kenforma`.
