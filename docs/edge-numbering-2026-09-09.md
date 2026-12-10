# `edge_<N>` is decided by the geometry now

**Seat 1 (geometry kernel), 2026-09-09.** Implements the fix the GPU
seat proposed in #433 (`docs/gpu-edge-pick-route2-2026-09-09.md` §1)
and measures what it costs, which is not what that write-up expected.

---

## The change

`NamedFace.edges` sorted on the **3D start point rounded to 1 µm**.
Every edge meeting another at a vertex shares that key with it, so
**621 of 788 shipped faces tied** — all 142 cylinders, all 192 cones,
239 of 406 planes. Python's sort is stable, so a tie fell through to
`TopExp_Explorer` order: on four faces in five, `edge_<N>`'s index came
from OCC's traversal rather than from the rule the docstring named.

It now sorts on the `(start, midpoint, end)` triple the same function
already computed for de-duplication, with the two endpoints ordered so
traversal direction does not enter the key. Both halves are real:

| | faces whose numbering moves |
|---|---|
| triple instead of start point | 654 of 1,134 |
| ordering the endpoints, on top of that | 551 of 1,134 |

The rule moved out of a closure to module level as `edge_sort_key`, so
a test can put an edge through the function the code uses rather than
through its own copy of the arithmetic. That mattered: see below.

## What the ordering is *not* for

The obvious test — key an edge, key `edge.Reversed()`, assert they
agree — passes however `edge_sort_key` is written, so it is a test of
nothing. `Reversed()` flips the edge's **orientation**, and
`BRepAdaptor_Curve` reads the underlying curve, which orientation does
not touch. The direction that matters is between two *different* edges
that are one curve walked opposite ways. The first draft of this PR had
the vacuous version; it survived a mutant that dropped the ordering
entirely, and was replaced by the shipped-set measurement above.

## The cost, measured — and it is not the cost #433 predicted

**Predicted: "52 references in six test files and no user file."**

**52 test references, and none of them needed changing.** All six files
pass unmodified: they either name faces whose numbering did not move or
assert index-independent properties, so the textual count overstated
that part of the work by all of it.

**A seventh file did**, and the grep could not have found it, because
what it pinned was the *rule* rather than an index:
`test_geometry_split_face_edges.py::test_the_order_is_still_by_start_point`
asserted `starts == sorted(starts)` on four split surfaces. Its subject
— that gathering edges from several pieces of one surface returns a
single sorted run rather than several traversals concatenated — is
unchanged and still worth pinning; it now checks that against
`edge_sort_key` itself instead of restating the rule, and is renamed
for what it is about. Found by running the OCC tier, not by reading.

**Three shipped `.kendraw` files did need changing**, which the
write-up missed because it grepped for the string `edge_<N>`. The same
number is also spelled `.edges[N]`, and twelve references use that
spelling:

| drawing | references | moved |
|---|---|---|
| `coffee_mug.kendraw` | 2 | 0 |
| `sae_manifold.kendraw` | 4 | 0 |
| `starfighter_wing.kendraw` | 6 | **4** |

**A renumbering does not break these; it silently re-aims them.** The
index still exists, so the dimension still resolves — to a different
edge. `starfighter_wing`'s span and both chord dimensions were anchored
on `WingRoot.edges[0]`/`[1]` and `WingTip.edges[0]`, which are now
`[1]`, `[2]` and `[1]`. Updated, and verified the only way that means
anything: the 3D midpoint each of the twelve references resolved to
**before** the sort changed is pinned as a literal in
`TestTheShippedDrawingsStillNameTheSameEdges`, and all twelve still
resolve to it.

## Does a drawing annotation path read the index at runtime?

**Yes, and it writes one.** `kenforma/drawing/autodim/_rules.py:732`
emits `part.named_face(<id>).edges[<N>]` as **generated source text**,
and `kenforma/drawing/autodim/_layout.py:616` parses it back with a
regex. So an autodimensioned drawing carries a positional edge index
into a user file, and the index is not merely a test convenience.
Nothing is checked in from that path today, but a drawing generated
before this change and kept would be re-aimed by it exactly as
`starfighter_wing` was.

`kenforma/drawing/view/assembly.py:319`'s `.edges[2]` is inside a
docstring example, not a runtime read.

## What is pinned

`tests/test_edge_numbering_is_derivable.py`. The discriminating test is
**not** "does one build equal another" — one process gives one
traversal, so that passed under the old rule too, and it is labelled as
such. It is *"would a different arrival order have given a different
answer"*: each face's edge list is permuted and re-sorted, and the
result compared **by geometry**, which is what makes the residual ties
acceptable — a cylinder's seam appears twice as the same curve, so
swapping the two copies is a difference nothing can observe. A tie
between two different curves would fail it.

Mutation-checked against both halves of the key: a start-only key fails
four tests, an unordered triple fails two.
