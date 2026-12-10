# K1 — where does a fillet go in the feature tree?

**Status:** the viewport half was resolved 2026-09-09 (seam test, not adjacency). The build-order half was narrowed 2026-09-24: `_check_rounding_is_last` warns only when a later feature reaches that same seam. A rounding may set `later_features_ok=True` when that order is intentional (the castle inlet chamfer; the crenels cut the rim). The volume gap measured below is still real.
**Found:** 2026-09-08, kernel seat, trying to fillet a shipped example.
**Reproduce:** `python spikes/k1_fillet_ordering_probe.py` (needs pythonocc-core).

## The short version

The lead routed a small task: put one whole-face fillet on an existing
example so a shipped sheet can carry an `R` callout, since the drawings
seat's #314 proved the callout works and then found no filleted part to
hang it on.

The task cannot be done on `examples/bracket.kenforma` as things stand,
and the reason is worth more than the task. **Two parts of the tree
disagree about where a rounding belongs, each refuses the other's
answer, and the two answers are different solids.**

| | requires | on the bracket |
|---|---|---|
| `kenforma/ui/gl/compiler.py` (SDF viewport) | the rounding **immediately follows its host feature** | fillet must sit right after `Boss1` |
| `kenforma/build_order.py` (`_check_rounding_is_last`) | the rounding comes **last** | fillet must sit after `HolePattern` |

`Boss1` is followed by `Cut1` and `HolePattern`, so no position
satisfies both. Measured, on the bracket's own dimensions with an R1/16
edge break on `Boss1.top`:

```
fillet immediately after Boss1   96239.280714 mm3
    build_order: WARNING  "Rounding belongs last — move 'EdgeBreak' after 'Cut1'"
    viewport:    compiles, emits the rounded seam

fillet last (after HolePattern)  96169.726351 mm3
    build_order: no warnings
    viewport:    REFUSES — FeatureBuildError, "'EdgeBreak' does not
                 immediately follow 'Boss1' — 'HolePattern' stands
                 between them"

unfilleted (as it ships today)   96512.488223 mm3
```

**The two orders differ by 69.554363 mm³.** That is the number that
removes the easy way out. If they built the same solid, one of the two
rules could simply be relaxed and nothing would be at stake. They do
not: round-then-drill and drill-then-round are different parts, so each
rule is defending a real answer to "which part did the user mean?" —
and the two answers disagree.

## Why nothing caught this before

Both rules were written deliberately, each with its reasoning in place,
and each is right about its own tier:

* `_check_rounding_is_last` says, in its own docstring, *"A cut that
  crosses a rounded edge consumes the rounding and leaves a sharp one,
  and a cut that misses it still reorders the B-rep the fillet's edge
  indices were taken from. There is no 'far enough away' that makes
  rounding-before-bulk the intended order."* For a B-rep that is
  correct.
* The viewport's refusal (PR #283) exists because the SDF compiler
  unions each feature into one accumulator; once a later feature has
  been applied, the faces a rounding names are no longer separable and
  there is nothing left to round against. Emitting *something* anyway
  would be the silent-drop that Andrew's ruling on K1 question 2
  forbids.

They never met because **no shipped example is filleted**. Every
`fillet`/`chamfer` in `examples/` is prose in a comment. K1's own tests
fillet a bare box — one feature, so "immediately after its host" and
"last" are the same position, and the conflict is invisible. It takes a
part with a rounding *and* something after it, which is exactly what
this task was asking for.

That is the second time K1 step 5's assumptions have only broken on
contact with a real part (`docs/phase-k1-step5-sdf-design.md` was the
first). Both times the fixture was a single-feature box.

## What is and is not available today

Checked across every shipped example: a rounding can satisfy both rules
only when its host feature is the **last** feature. Of the parts that
have a shipped `.kendraw`, exactly one qualifies — `gusset_weldment`,
whose last feature is `Gusset`.

It is not a good answer. `Gusset.top` and `Gusset.bottom` are the two
faces the weld symbols anchor to (`GussetFar`, `GussetNear`), and a
whole-face rounding of either puts a blend along all three edges of one
triangular face — including the two that are welded joints, and only on
that one side of a symmetric plate. Measured: it **adds** 19.709 mm³
net, because two of the three edges are concave. A one-sided blend
across a weld joint is a wrong part, and putting a radius callout on it
would be the false instruction on a real drawing that #314 explicitly
refused to create.

So: no example is filleted in this PR, and the task stays open behind
the question below.

## The question

**When a whole-face rounding's host feature is followed by other
features, which solid does the user mean?**

Three answers, and they are not equivalent:

1. **Rounding is always last** — the B-rep's current rule. The user
   means "round the finished part". The viewport then has to learn to
   round an accumulator rather than a freshly-emitted primitive, which
   is a real piece of work in `ui/gl/compiler.py` and is seat 4's file.
2. **Rounding applies where it is written** — the viewport's current
   rule. The user means "round this feature, then carry on". The B-rep
   already builds this correctly; `_check_rounding_is_last` would have
   to stop warning about it, and its docstring's reasoning about edge
   indices would need answering.
3. **Refuse the ambiguity** — a rounding whose host is not the last
   feature is an error in both tiers, with the message saying to move
   it. Cheapest, consistent, and it makes the bracket un-filletable,
   which means the shipped-sheet task waits for (1) or (2).

My reading, for what it is worth: (1) matches what a machinist means by
a drawing that says R.06 on a finished part, and it is the one the
B-rep already implements. But it puts the work in another seat's file
and I would rather not route that by writing it.

## What this PR contains

The spike, this note, and nothing else. No behaviour changes: both rules
are left exactly as they are, because changing either one is the
decision above and not mine to take.

**For the drawings seat**, so #314's callout has a target the moment
this is answered: the face is `Boss1.top` on `examples/bracket.kenforma`
and the radius is **R 0.0625 in (1/16", 1.5875 mm)** — four rounding
faces, `Boss1.top.side_0.fillet` through `side_3`, which is the same
shape as your own fixture. R1/16 rather than anything larger because
datums B and C are the flanks `Boss1.side_3` and `Boss1.side_0`, and a
top-face fillet takes its radius out of their height; at R1/16 they keep
three quarters of it, at R1/8 they would keep half, which is a poor
locating surface on a part whose whole job is to be located.

Filleting the bracket also moves **five** geometry-hash rows, not one —
`bracket`, `angle_bracket:bracket_horiz`, `angle_bracket:bracket_vert`,
`engine_mount:bracket_1` and `rocker_arm:rocker` are one file placed
five ways. They move together to one new value, which is
`EXAMPLE_HASHES` doing its job: one edit to one example reaches three
assemblies.
