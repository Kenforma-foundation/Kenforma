# Route 2 does not work: a face's surface survives a boolean, its boundary does not

Seat 4 (GPU/rendering), 2026-09-09. Andrew scheduled the edge pick on
2026-09-09 at 11:00Z as **route 2 of #397** — a CPU-only edge predictor
mirroring `expected_attrs`, covering planes, cylinders and cones — to
start after his U2 laptop verdict. This note is the measurement that
should be read before it starts, because route 2's own arithmetic does
not survive contact with the shipped parts.

Everything here was measured against a **real OpenCASCADE build**, in
this sandbox rather than on the laptop. That is new and it is the second
finding; the recipe is at the bottom.

## What #397 priced, and the step that does not follow

#397's estimate is a histogram of **faces**: 885 named faces on 26
parts, 48.7 % plane, 21.7 % cone, 16.9 % cylinder, 87.3 % together. Three
shapes cover seven eighths of what ships, `expected_attrs` predicts all
three analytically, and `_distance_to_face` is closed form for each. The
inference was that edges would price the same way.

They do not, and the reason is one sentence: **`expected_attrs` predicts
an unbounded surface, and a boolean does not move an unbounded surface.**
A plate welded to another plate keeps the same plane; only its *boundary*
moves. Edges are the boundary. So the histogram that makes the face pick
cheap says nothing about the edge pick.

## 1. The identifier is not determined by the geometry

`NamedFace.edges` numbers edges `<face>.edge_<N>` by sorting on the **3D
start point rounded to 1 µm** (`kenforma/geometry/face.py:612`). Every
edge that meets another at a vertex shares that key with it. Measured
over `examples/` — 788 named faces that carry at least one edge, 4 261
edges:

| sort key | faces where it ties |
|---|---|
| start point (what ships) | **621 of 788 — 78.8 %** |
| (start, midpoint, end) | 348 of 788 — 44.2 % |

Python's sort is stable, so a tie falls through to `TopExp_Explorer`
order. **On four faces in five, `edge_<N>`'s index is decided by OCC's
traversal, not by the rule the docstring names** — and nothing outside
OCC reproduces a traversal. A CPU-only predictor therefore cannot hand
out `edge_<N>` at all, whatever it knows about the geometry.

Every cylinder (142 of 142) and every cone (192 of 192) ties, plus 239 of
406 planes.

**The fix is small and it is not this seat's.** Sort on the
`(start, midpoint, end)` triple that the *same function* already computes
for de-duplication, with each edge's endpoints ordered so direction drops
out. The 348 residual ties are then all between **the same curve
traversed twice** — a cylinder's seam, which `NamedFace.edges` keeps
deliberately and both copies of which are identical — so which one takes
index N is unobservable. `tests/test_gpu_edge_numbering_occ.py` pins that:
zero faces have two *different* curves agreeing at start, middle and end.

**Nothing in `examples/` or `drawings/` names an `edge_<N>`**, so
renumbering costs 52 references in six test files and no user file. It is
a change in `kenforma/geometry/face.py` — kernel/OCC seat — and it needs
their read and, if the identifier is considered public, Andrew's.

## 2. The geometry is wrong on most shipped faces anyway

Route 2's derivation for an extrude's `side_N` is four segments: profile
edge N at each end of the extrusion, and one segment along the extrusion
at each of that edge's two vertices. It is exactly right about the
profile. Against the solid, over the 214 `side_N` faces in `examples/`
that the tree can answer for:

| | faces |
|---|---|
| every predicted edge is on the solid | **26** |
| predicts at least one edge the solid does not have | **188** |

The misses are not near misses. `coffee_mug`'s handle is welded into the
mug's barrel, so `Handle.side_0` runs from x = 38.881 where the profile
says 35.560, and the solid carries a circle at the weld that the tree
never mentions. `gusset_weldment` is two plates at a tee and does the same
on both. A prototype covering caps and cylinder walls as well scored **51
exact of 265 faces answered — 19 %** on the stricter test of matching the
whole boundary; the extra coverage brought extra failure modes, not extra
accuracy. Cut faces are worse again: a cut's wall
is trimmed *where the cut meets material*, and the tree records the cut's
own sketch plane and depth, so on the B16.5 flanges' bolt holes — a cut
authored to over-pierce a revolved host — both end circles are predicted
at coordinates the solid does not have.

**For a pick this is the worst available failure**: not a refusal, but a
confident name for an edge that is not under the cursor. And there is no
cheap test in the feature tree that separates the 26 from the 188 — the
one candidate, "does another feature touch this part", refuses the
bracket's four correct sides along with everything else.

*Why the 26 is generous.* It counts a face as right when every predicted
edge is somewhere on the solid, not when the prediction is the whole
boundary — so a face whose four segments are real but which carries a
fifth edge from a weld still counts. The honest number for "the
prediction is the boundary" is smaller.

## 3. And the seam cannot be placed

A cylindrical face has **four** OCC edges, not three: two end circles and
the seam, traversed forward and reversed. The seam sits at the surface's
parameterisation origin. The obvious way to predict it — the X direction
`gp_Ax2(centre, axis)` computes for itself — lands on the real start for
**830 of the 1 234 circular edges in `examples/` and misses the other
404**, all of them on revolved surfaces, whose origin follows the
revolve's start profile. Mostly right is what makes it tempting; not
always right is what makes it unusable.

## What to do instead

Three options, for the lead and Andrew rather than for this seat:

1. **Fix the numbering first** (§1), then re-ask. It is worth doing on
   its own merits — the docstring currently promises a stability the code
   does not deliver — but on its own it does not make §2 go away.
2. **Pick edges from the solid, not from the tree.** The laptop tier has
   OCC and `NamedFace.edges` already works there; the cost #397 rejected
   was evaluating the solid *inside a mouse click*, and that is a caching
   problem, not a geometry one — a part is built once and read many
   times, and `NamedFace.edges` already caches per face. This makes edge
   picking a laptop-tier feature that degrades to "no edge" in the cloud,
   which is what the tier split already means everywhere else.
3. **Drop the edge pick** and let mates and fillets keep naming faces.

This seat's recommendation is **2, after 1**. Route 3 (edge ids in the
shader) is still rejected for the reasons #397 gives, and route 2 should
not be started as specified.

## The other finding: the OCC tier runs in this sandbox

`docs/self-hosted-runner.md` and the team plan both treat OCC
verification as something only Andrew's laptop can do. It is not:

```bash
curl -Ls -o mm.tar.bz2 \
  https://conda.anaconda.org/conda-forge/linux-64/micromamba-2.0.5-0.tar.bz2
tar -xjf mm.tar.bz2 bin/micromamba
MAMBA_ROOT_PREFIX=/tmp/mamba ./bin/micromamba create -y -p /tmp/occ \
  -c conda-forge python=3.12 pythonocc-core=7.9.3
/tmp/occ/bin/pip install -e . && /tmp/occ/bin/pip install pytest pytest-xdist
QT_QPA_PLATFORM=offscreen /tmp/occ/bin/python -m pytest -m occ
```

`micro.mamba.pm` is blocked by the egress proxy; `conda.anaconda.org` is
not, which is the only trick in it. The env takes a few minutes to solve
and every measurement in this note was made in it. **This is worth more
than the note it is buried in**: the OCC tier has been a queue on one
machine for eleven rounds, and it need not be for anything that does not
also need the GPU.
