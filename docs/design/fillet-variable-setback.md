# Variable-radius and setback fillet — Kernel spec

Seat: Kernel. Launched-by: Planner. Status: kernel shipped in #2972
(merge `8774ed2a`); UI Edit Feature radii and the stale error panel
are the #2989 follow-up. Fold r3 of KR-A 5863048831 + KR-B 5863059274 +
Lead 2 ruling 2026-09-27 (final). Base: `origin/main` at `7017f487`.
Written 2026-09-28 against issue #2761.

Matrix rows this later build moves (spec phase, **no points until the
build**): **Fillet (edge / face)** and the parked CADFS 15-op **Fillet**
cross-check. See [CADFS](#8-cadfs-cross-check-row). The later-priority
row **Variable / face fillet setbacks** does not move with this project.

Refs: [docs/competitive-feature-matrix.md](../competitive-feature-matrix.md),
[docs/backlog.md](../backlog.md),
[docs/phase-k1-fillet-chamfer-outline.md](../phase-k1-fillet-chamfer-outline.md),
[docs/phase-k1-step5-sdf-design.md](../phase-k1-step5-sdf-design.md),
[docs/phase-d1-named-faces-design.md](../phase-d1-named-faces-design.md).
Editing a computed pair (`R_START`, `R_END`) stays a refusal; the
scope note is
[fillet-computed-radius-edit.md](fillet-computed-radius-edit.md).

---

## 0. Survey — what already ships

K1 already records a fillet as a `FeatureNode` (`kind='fillet'`),
resolves the selector late, and builds it with
`BRepFilletAPI_MakeFillet`. Outline §6 deferred variable-radius
explicitly: *"OCC supports them; nothing else here would."* Setback
was never specified. The matrix cell is still
`Partial — K1 whole-face and named-edge; no variable/setback`.

### 0.1 Authoring — `Part.fillet`

`kenforma/part/__init__.py` (`fillet` at `:4463`, shared body
`_round_edges_of_face` at `:4518`).

- One feature kind. A named face means every edge of that face. A
  named edge, `<face>.edge_N`, or a list of those selects those edges
  only.
- Stores identifiers, not OCC edges (K1 §1). Face half of an edge id
  is validated now; the index is checked when the evaluator can see
  the solid.
- Size is a pint Quantity in SI as `radius_si`. Auto-name prefix
  `Fillet`. `later_features_ok=True` opts out of the §7 seam warning.

Authoring refusals already pinned in
`tests/test_part_fillet_chamfer.py`:

| Input | Error | Sentence fragment |
|---|---|---|
| empty collection | `TypeError` | needs a named face, a named edge, or a non-empty list |
| nested collection | `TypeError` | not a nested collection |
| not a face / edge / id | `TypeError` | requires a NamedFace, a NamedEdge, or an identifier string |
| face and edges in one call | `TypeError` | takes a face *or* named edges, not both |
| more than one face | `TypeError` | takes one face, not a collection |
| missing `radius=` | `TypeError` | requires radius= |
| bare number | `TypeError` | requires a length Quantity |
| `radius<=0` | `ValueError` | must be positive |
| unknown face (or the face half of an edge id) | `KeyError` | `named_face` |

There is no `NamedVertex`. There is no setback argument. `radius=`
is a single Quantity.

### 0.2 OCC mapping — `FeatureEvaluator`

`kenforma/export/_step/evaluator.py` (`_rounding`, `_build_rounding`
at `:2293`).

Today the builder is constant-radius only:

```python
builder = BRepFilletAPI_MakeFillet(solid)
for edge in edges:
    builder.Add(size_mm, edge)
builder.Build()
```

`size_mm` is `radius_si * 1000`. Failures become `FeatureBuildError`
and travel through `evaluate`'s broad `except Exception` uncaught
(Andrew, Q2: a part exported without the fillet is wrong). Messages
name the feature, the selector, the size, and the usual cause (radius
larger than the shorter neighbour, or neighbouring rounds that
intersect). Pinned in `tests/test_part_fillet_brep_occ.py` and the
authoring-channel tests in `test_part_fillet_chamfer.py`.

Build refusals already named:

- no solid yet — rounding cannot create a body
- `'…' is not an edge identifier of the form '<face>.edge_<N>'`
- `'…' is out of range — <face> has N edges`
- OCC exception / `IsDone()` false / empty shape
- any unexpected exception on the rounding path

Imported-face leftovers (Offset of revolution / torus / …) are
rewritten to fillet-safe analytics before the edge walk. That path
stays. Variable radius does not reopen it.

### 0.3 Names — `propagate_rounding`

`kenforma/geometry/_propagation.py` (`:3783`). Andrew, 2026-09-08:
the rail is `<face>.side_<i>.fillet`, where `i` is the profile index
of the `side_<i>` on the far side of that edge, from
`_resolve_sketch_n_sides`. Not the outline's `<face>.edge_N.fillet`
(`edge_N` is an OCC walk; this registry is pure-Python).

Emitted only for the top or bottom of a polygonal extrude. A
`lateral`, or a profile this module cannot count, gets no names
rather than guesses. Neighbours keep their names. A 3-edge corner's
vertex-blend face is unclaimed today. Whole-face also names hole rims
as `<cap>.<hole>.rim.fillet`.

`tests/test_propagation_fillet.py` asserts the six box names still
bind after a whole-face top fillet and that the new rails are the
`.side_i.fillet` spellings.

### 0.4 Expected attributes and the hash

`kenforma/drawing/binding/expected.py` `_rounding_attrs` (`:494`)
predicts a **cylinder** of `radius_si` along the shared edge, or a
torus / 45° cone for a rim. A variable-radius rail is not a
cylinder (see §6).

`feature_geometry_hash` hashes kind, name, every param key, and
`suppressed|true`. `GEOMETRY_HASH_VERSION` is **1**
(`kenforma/geometry/hashing.py:129`). A new key on an existing
constant-radius node would move every fillet pin. The version must
not bump; no existing pin may move.

### 0.5 Viewport

`kenforma/ui/gl/compiler.py` `_roundings_by_host` (`:919`) and
`_rounded_extrude_ops` (`:2245`; `sdf_round_intersect` at `:2297`).
The exact field is
`sdf_round_intersect(a, b, r)` with **one** `r`. Named-edge rounding
is a convex `max()` of per-side planes (1-Lipschitz). The compiler
refuses rather than approximates: not a plain extrude, not
top/bottom, two roundings on one extrude, rounding before its host,
`size_si >= depth`, named-edge on a non-polygonal cap. Andrew's
ruling in the other direction: a viewport that shows the unrounded
part while STEP has the round is also wrong, so the refuse is a
`FeatureBuildError`, not a drop.

Native parts are not tessellated. `kenforma/geometry/step_tessellate.py`
is the S1 import path.

### 0.6 UI

`kenforma/ui/fillet_dialog.py` — one radius field plus chrome for the
selector. `FilletEdit` is `{name, radius, selector}`. Place writes
`part.fillet(<id>, radius=<qty>)` via `rounding_emit`. Edit rewrites
that `radius=`. JARVIS `_fillet` (`kenforma/ai/_tools.py:6006`)
wraps the same API.

---

## 1. API

Same method, same feature kind, same late-resolve selector. The new
arguments are optional and omitted on a constant-radius call, so a
file that already fillets stays byte-identical.

```python
part.fillet('Box.top.edge_0', radius=2.0 * mm)              # unchanged
part.fillet('Box.top.edge_0', radius=(1.0 * mm, 3.0 * mm))  # S-shaped two-radius
part.fillet('Box.top', radius=2.0 * mm)                     # unchanged whole-face
```

Full signature (once):

```python
def fillet(self, face, radius=None, name: str = None, *, later_features_ok: bool = False, setback=None)
```

`radius` stays positional-or-keyword, so `part.fillet(e, (1*mm, 3*mm))`
is valid. `setback=` is keyword-only (L2).

### 1.1 Variable radius — OCC's S-shaped two-radius law

`radius=` is either:

1. a positive length Quantity — today's constant form; or
2. a 2-tuple of positive length Quantities — **OCC's S-shaped
   two-radius law** from the first vertex of the named edge to the
   second.

This is the law `BRepFilletAPI_MakeFillet.Add(R1, R2, E)` actually
builds. It is **not** a linear interpolation of radius along the
edge. Fold r1 chose this call and this name throughout. The
alternative — keep the word "linear" and realise it as a 21-station
`(u, r)` array — is not this build (reserved, §1.1 last paragraph
and §9).

On the 20 mm cube edge with 1→3 mm, OCC's section radii are 1.1177,
1.3929, 2.0000 mm at z = 2, 5 (L/4), 10 (L/2). A linear law would
read 1.2, 1.5, 2.0. The slope dr/dz is 0.044 at the ends and 0.129
at mid-length: an S-shaped blend, maximum 0.110 mm off linear.
Volume already separates the S-shaped law from linear; the build
also measures r(L/4) and r(L/2) (§7 test 1).

"First" and "second" in the `.kenforma` are the two endpoints of
that edge after `edge_sort_key` orders them
(`kenforma/geometry/face.py:248`): the lexicographically smaller
3-D endpoint is the start of the stored pair (`radius_si`).
Traversal direction drops out of that key, which is why `edge_N`
is derivable. The evaluator then maps that pair onto OCC so that
**R1 is always `TopExp.FirstVertex(E)` with the default
`CumOri=False`** (the `BRepAdaptor_Curve` start), whatever
`E.Orientation()` is, and R2 is `LastVertex`. It reverses
`(R1, R2)` when OCC's first vertex is the other end. The
`.kenforma` does not store OCC's orientation. A cube edge cannot
catch a missing swap: lex-min and OCC-first coincide on all 12
box edges. The build tests a clockwise square prism, where four
of the twelve edges have OCC's first vertex at the
lexicographically larger end (§7 test 12). An upstream edit that
reorders the endpoints (for example an extrude flipped to `-Z`,
or a mirrored sketch) reverses the law. The start point's
coordinates are named in the §2 build-error sentences.

The two ends are converted to SI with `_to_si_length`. When they
are equal at the geometry hash's precision,
`format(r0, '.12g') == format(r1, '.12g')` (the `_num` form, 12
significant digits), the node is stored as today's constant node
with `radius_si = r0` and no `radius_end_si`. Otherwise both are
stored. The evaluator's two-radius path runs only when
`radius_end_si` is present.

v1 is **one named edge** that is open and not part of a tangent
chain. "One named edge" means `selector_kind == 'edge'` after
the existing dedup: `['Box.top.edge_0']` and
`['Box.top.edge_0', 'Box.top.edge_0']` are that kind. A list of
two distinct edges, or a whole-face selector, with a 2-tuple
`radius=` is refused at authoring: each edge has its own start
vertex, and a single pair cannot name them all without inventing
an order the file does not have. Evaluate then refuses the two
cases OCC would otherwise honour silently (§2.2, §2.3):

- a tangent-continuous chain (`NbEdges(Contour(E)) > 1` after
  `Add`) — OCC spreads the law, and invented radii, over every
  tangent neighbour;
- a closed edge (`FirstVertex(E).IsSame(LastVertex(E))`) — OCC
  builds a constant-R1 torus, and the start-to-end rule is
  undefined.

A multi-station law — `((u, r), …)` with `u` in `[0, 1]` — is
reserved. OCC accepts `TColgp_Array1OfPnt2d` of `(u, r)` pairs
(measured, §6). A dense 21-station array is how a true linear law
would be built (deviation 0.0018 mm from linear; volume
7981.400439 mm³ against the 7981.401174 closed form). This build
does not take that form. Accept a tuple only. A list
`[1*mm, 3*mm]`, a tuple that is not length 2, or whose elements
are themselves tuples, is a `TypeError`.

### 1.2 Setback

`setback=` is a **refusal-only** parameter: keyword-only, fillet
only (not on `chamfer`), and not exposed through JARVIS `_fillet`.
It is accepted at the signature so the dialog can name it, and is
**refused** at authoring. There is no `NamedVertex`. OCC has no
setback-distance API (measured, §6). Storing a distance the solid
will not honour is the Q2 failure: a fillet somebody asked for
that is not the fillet they got.

Named refusal, verbatim:

> Part.fillet cannot apply a vertex setback: OpenCASCADE's
> BRepFilletAPI_MakeFillet has no setback-distance API. The vertex
> blend, when three filleted edges meet, is computed from the incoming
> radii only. See the Later row Variable/face fillet setbacks.

That sentence is the authoring error (`TypeError`) whenever
`setback=` is not `None`, including `setback=(0*mm, 0*mm)`. The
value's shape is not specified in this phase; any non-`None` value
is refused. Do not store the key. Do not wait for evaluate.

### 1.3 Stored params

Constant (today, and the equal-tuple collapse):

```
selector, selector_kind, whole_face, radius_si
# plus selectors when named-edge; plus later_features_ok when set
```

S-shaped two-radius (`R1 != R2`):

```
…the constant keys…
radius_si      # start, SI metres — still present
radius_end_si  # end, SI metres — only when different from radius_si
```

`radius_si` stays the start so every existing reader that only
knows that key still sees a positive radius. New readers that must
not treat the fillet as constant look for `radius_end_si`.
Never write `radius_end_si: None`: `_scalar(None)` hashes as
`null` and would move every constant pin. The key is omitted.

Every reader of a fillet's `radius_si` is listed with its
two-radius behaviour: `export/_step/evaluator.py` `_rounding`/`_build_rounding`
(two-radius path, section 2); `drawing/binding/expected.py`
`_rounding_attrs` (`unknown`, section 3.2); `ui/gl/compiler.py`
`_roundings_by_host` (omit, section 4); `ui/feature_edit.py`
`fillet_edit_from_feature` (section 5); `build_order.py` rounding
seam check, which calls `rounding_reach.seam_offenders` and uses
`max(radius_si, radius_end_si)`; and `ai/_tools.py` `_fillet`
read-back (`:6034`), which returns `radius_end_si` when present.
A reader not on this list must not see a two-radius node as
constant.

No `radius_law`, no `setback_si`, no `GEOMETRY_HASH_VERSION` bump.

### 1.4 Validation (authoring)

In addition to today's table:

| Input | Error | Sentence fragment |
|---|---|---|
| `setback=` present | `TypeError` | the named setback sentence in §1.2 |
| `radius=(a, b, c)` or a 1-tuple | `TypeError` | two-radius is a 2-tuple of length Quantities, start then end |
| `radius=[1*mm, 3*mm]` (a list) | `TypeError` | two-radius is a 2-tuple of length Quantities, start then end |
| `radius=(1, 3) * mm` or any Quantity whose magnitude is not a scalar | `TypeError` | `Part.fillet(radius=...)` two-radius is a 2-tuple of length Quantities, start then end, e.g. `radius=(1*mm, 3*mm)`; got an array Quantity. |
| `radius=(1*mm, 2)` or a nested law | `TypeError` | each end of the two-radius pair requires a length Quantity |
| either end a non-length Quantity (for example `2*degree`) | `TypeError` | each end of the two-radius pair requires a length Quantity — this kenforma sentence, not pint's `DimensionalityError` text |
| either end `<= 0` | `ValueError` | must be positive |
| either end (or the constant radius) not finite | `ValueError` | `Part.fillet(radius=...)` must be a finite length |
| 2-tuple on a whole-face selector | `TypeError` | a two-radius fillet is a named-edge fillet, not a whole-face fillet |
| 2-tuple on two distinct edges | `TypeError` | a two-radius pair applies to one named edge |

Authoring refusal order: `setback`, then the selector checks
(today's §0.1 table), then `radius=` shape, finiteness and sign,
then the two-radius selector rules.

Check non-finite radii with `math.isfinite` before `_auto_name`.
No pin moves: no shipped file carries a non-finite radius.

Every check in this table, including the setback refusal, runs
before `_auto_name` and `_register_feature`. A refused call leaves
`part.n_features`, the feature list and the next auto-name
unchanged.

Chamfer is unchanged by this fillet law. `chamfer(distance=(a, b))`
keeps today's `Part.chamfer(distance=...) requires a length Quantity
(e.g. 1.0 * inch), got tuple.` sentence (`_to_si_length` at
`kenforma/part/__init__.py:4654`) and never reaches the two-radius
parser. Chamfer's second value stays U3's `distance2=` keyword
(#2634). `setback=` is not a `chamfer` parameter.

Interaction with U3 (#2634): the 2-tuple is accepted only as the
top-level `radius=`; a 2-tuple inside `sets=` is a `TypeError` (a
two-radius pair applies to one named edge, not to a set).
`tangent_chain=True` with a 2-tuple is refused at authoring with
the §2.2 sentence's reason. Chamfer's second value stays U3's
`distance2=` keyword. The fillet uses a 2-tuple because a law runs
start to end along one edge, and stores `radius_end_si`.

---

## 2. OCC mapping

`_build_rounding` keeps `BRepFilletAPI_MakeFillet`. Constant radius
keeps `Add(size_mm, edge)`.

S-shaped two-radius, after the evaluator has the OCC edge and has
aligned `(R1, R2)` so R1 is `TopExp.FirstVertex(E)` with
`CumOri=False` and R2 is `LastVertex`:

```python
builder.Add(R1_mm, R2_mm, edge)   # preferred — OCC's S-shaped law
# equivalent on a single-edge contour, measured equal:
# builder.Add(edge); builder.SetRadius(R1_mm, R2_mm, 1, 1)
# builder.Add(TColgp_Array1OfPnt2d of (0, R1), (1, R2), edge)
```

`R1` / `R2` are for the OCC calls only. Every sentence in §2 and
§4 prints the stored ends, `r_start = radius_si * 1000` and
`r_end = radius_end_si * 1000` (mm), in that order, never the
OCC-aligned `R1`/`R2`. `r_start` is the radius at the start point
the sentence names.

The start point is the lex-min triple from `edge_sort_key`, already
rounded to `EDGE_KEY_PLACES` (1 µm, model millimetres;
`kenforma/geometry/face.py:222`), printed with `.3f` after
`v + 0.0` so `-0.0` prints as `0.000`. Example: Start of the law
is (0.000, 0.000, 0.000) mm. No sentence uses `.6g`.

Evaluate refusal order on the two-radius path: closed edge (before
`Add`), then `Add`, then tangent chain, then two adjacent faces,
then face-fit (and the not-planar refuse), then `Build`, then
exception / `IsDone`, then `BRepCheck`.

Do **not** use `Law_Linear` on this mapping. On pythonocc-core 7.9.0
and 8.0.1 / OCCT of the same versions, `Add(Law_Linear)` and
`SetRadius(Law_Linear, 1, 1)` raised `Standard_NoSuchObject`
(`NCollection_Sequence::First`), which surfaces in Python as
`KeyError`, for law ranges `[0, 1]` and `[0, 20]`. `SetLaw` raised
`Standard_DomainError` (`ChFiDS_FilSpine::ChangeLaw : the limits
are not up-to-date`) before a Build, which surfaces as
`ValueError`; after a Build it raises "no law on constant edges".
Marked measured-fail. The two-radius and `(u, r)`-array overloads
are the ones that built. The 2-point array is the S-shaped law,
not a linear one.

Failure handling stays §3a: every OCC exception, every
`IsDone() is false`, every `BRepCheck_Analyzer(result).IsValid()
is false`, and every face-fit miss (§2.4) is a `FeatureBuildError`
that names the feature, the selector, **both stored radii**
(`{r_start:g}` then `{r_end:g}`), the start point's coordinates
(the lex-min `edge_sort_key` triple, `.3f` millimetres), and the
usual cause. Today's message prints one `{size_mm:g}`; the
two-radius path must print both stored ends, and the start point.
A two-radius fillet that does not build must not export as a
constant one, must not export an invalid or clamped solid, and
must not become a warning.

Exception or `IsDone()` false, verbatim:

> '{name}': OpenCASCADE could not build the two-radius fillet of
> {r_start:g} mm to {r_end:g} mm on {selector!r} — {detail}. The
> usual cause is an end radius larger than an adjacent face
> allows. Start of the law is ({x:.3f}, {y:.3f}, {z:.3f}) mm.

Here `{detail}` is `{type(exc).__name__}: {exc}` or `it reports
no reason beyond failure`.

Imported leftover rewrites run before the edge walk, as today. They
do not learn a radius law.

### 2.1 Setback — OCC does not honour it

Probed on pythonocc-core **7.9.0** and **8.0.1** / `OCC.VERSION`
**7.9.0** and **8.0.1**. Every OCC figure in this spec is identical
on both to 1e-6 mm³. `dir(BRepFilletAPI_MakeFillet)` has no
`SetBack`, `SetSetback`, or `SetVertexSetback`. `SetParams` is the
existing tolerance tuple (`Tang`, `Tesp`, `T2d`, `TApp3d`,
`TolApp2d`, `Fleche`), not a setback. `SetRadius(Radius, IC,
Vertex)` sets a **radius station at that vertex**, which is the
variable-radius form, not a setback distance. `ChFi3d_FilBuilder`
exposes the same surface: `SetRadius`, `SetLaw`, `SetParams`. No
setback.

A three-edge corner at constant 2 mm **does** build: OCC computes a
spherical vertex blend from the incoming radii (measured, §6). That
is today's multi-edge fillet, not a user setback. There is no public
way to push those rails back a named distance. Unequal-radius
corners (1/2/3, 1/3/5, 0.5/2/6) also build, with a BSpline patch.
A GeomPlate G1 stand-in for the r 2 sphere sews to a valid solid
0.0365 mm³ below the sphere; a naive 6 mm setback (cut all three
rails, one patch over the 15-edge hole) does not close (1 free
edge, invalid) at G1 or G0. A real setback is a construction
project, not an API call.

Therefore the named refusal in §1.2. Do not trim the edge and
pretend the leftover is a setback. That construction does not
close and is out of scope.

### 2.2 Tangent chain — named refuse

OCC always propagates a two-radius `Add` across tangent-continuous
edges. After `Add`, if `builder.NbEdges(builder.Contour(E)) > 1`,
raise the named `FeatureBuildError` below. Do not `Build`.
`Contour(E)` is the contour index for that edge.
`BRepFilletAPI_MakeFillet` has no `Contains` in pythonocc on 7.9.0
or 8.0.1 (`AttributeError`). On a 20×10 stadium prism the named
top line is `NbEdges(Contour(E)) = 5`: the law runs over that line
(1.04→1.99 mm) and the arcs and far line get 0.93–1.52 mm. On the
common "verticals first, then top" sequence — a constant-radius
vertical then a top edge at 1→3 —
`NbEdges(Contour(E)) > 1`, and the tangent neighbours get 1 mm.
That also breaks the one-rail naming in §3.1. `SetRadius(1, 2, 1,
i)` on each edge of a 4-edge tangent chain silently builds a
**constant 1 mm** fillet (valid, 2770.373360 mm³).

Named refusal, verbatim:

> '{name}': Part.fillet cannot apply a two-radius law of
> {r_start:g} mm to {r_end:g} mm on {selector!r}: the edge is
> part of a tangent-continuous chain, and OpenCASCADE's
> BRepFilletAPI_MakeFillet spreads the law, and invented radii,
> over every tangent neighbour. Start of the law is ({x:.3f},
> {y:.3f}, {z:.3f}) mm.

### 2.3 Closed edge — named refuse

If `TopExp.FirstVertex(E).IsSame(TopExp.LastVertex(E))`, raise the
named `FeatureBuildError` below. Do not `Add`. On a cylinder of
R 10 mm and height 20 mm, the rim is one closed edge whose single
vertex sits on the seam: `Add(1, 2, rim)` is `IsDone`, valid, and
a **torus** of volume 6270.002662 mm³ — the constant r 1 mm Pappus
value, so R2 is dropped. Start equals end, so the lex start rule
is undefined. Filleting the seam edge itself raises
`Standard_Failure` "no suitable edges" (`RuntimeError`), which is
already a `FeatureBuildError` today.

Named refusal, verbatim:

> '{name}': Part.fillet cannot apply a two-radius law of
> {r_start:g} mm to {r_end:g} mm on {selector!r}: the edge is
> closed, OpenCASCADE's BRepFilletAPI_MakeFillet silently builds
> a constant-radius torus at the first radius, and the
> start-to-end rule is undefined when the first vertex is the
> last vertex. Start of the law is ({x:.3f}, {y:.3f}, {z:.3f}) mm.

### 2.4 Two-radius checks (face-fit before Build; BRepCheck after)

`IsDone()` is not enough. `_build_rounding` today checks only
exceptions, `IsDone()`, and a null shape (`step.py:2310-2339`).
OCC reports `IsDone` on solids that must not export:

- **1→500 mm** on the 20 mm cube: `IsDone`, 8 faces,
  `BRepCheck_Analyzer.IsValid() == False`. (With face-fit before
  `Build()`, face-fit refuses this one first; test 8.)
- **1→19 mm** on the 20 mm cube with a through slot
  (−1, 5, 8)–(21, 21, 12) notching face x=0, edge
  (0,0,0)–(0,0,20): both end stations fit, `IsDone`, 12 faces,
  `BRepCheck` invalid. This is the case the post-build
  `BRepCheck` exists for (test 8).
- **1→25 mm** on the 20 mm cube: `IsDone` and *valid*, but the
  contact line is clamped at the 20 mm face edge and face x=0
  keeps 154.853 of 400 mm²; the 25 mm radius cannot exist there.
- **1→25 mm** on the L-prism concave vertical edge at (10, 10)
  (10 mm legs, 30 mm long, 20 mm high; adjacent faces extend
  20 mm): `IsDone`, `BRepCheck` valid, 9 faces, but the bbox
  grows 30 to 40.534 mm (padded `Bnd_Box`; the tight box stays
  30×30×20), face y=10 keeps 154.853 of 400 mm²,
  and the leg-end face is 201.287 vs 200 mm² (KR-A, 7.9.0 and
  8.0.1). The old `r·cot(θ/2)` rule gave −25 mm and never
  fired.
- `Add(-1, 3)` is `IsDone` and invalid (authoring already refuses
  a non-positive end).

On the two-radius path only, after `Add` and **before** `Build()`
(the face-fit check does not need `Shape()`, so it fails fast;
OCC n2 / N2):

1. **Two adjacent faces, then face-fit — one rule.** Evaluated
   on the input solid, the two faces adjacent to E. Not an
   alternative contact-offset check, and not "max R < face
   width" (that is 90°-only and lets a clamped solid through).
   The measure does not use the built rail.

```python
# F1, F2: the two faces adjacent to E.
# MapShapesAndAncestors(solid, TopAbs_EDGE, TopAbs_FACE, map)
# Use Size()/First()/Last(), as export/step.py:5113
# _two_adjacent_faces does (or call that helper).
faces = map.FindFromKey(E)          # do not pass a temporary
if faces.Size() != 2:
    raise FeatureBuildError(
        f"'{name}': Part.fillet cannot apply a two-radius law "
        f"of {r_start:g} mm to {r_end:g} mm on {selector!r}: "
        f"the named edge does not have exactly two adjacent "
        f"faces. Start of the law is ({x:.3f}, {y:.3f}, "
        f"{z:.3f}) mm."
    )
F1, F2 = faces.First(), faces.Last()
# (the reference `faces` is kept alive while F1, F2 are used)

# Not planar: in_face_extent_from_edge is a planar
# construction (the in-face perpendicular span from E).
# Refuse rather than sample 21 stations: a 21-station walk
# still would not define that span on a curve, and this
# phase does not invent one. On a planar face the extent at
# a mid-edge station is the nearest in-face ray hit
# perpendicular to E. At an edge end, "sampled just inside
# the corner" means: inset along E by min(0.25·L,
# max(0.0025·L, min(0.05 mm, 0.25·L))), then clamped at
# 0.5·min(f, 0.25)·L so the station sits closer to the
# vertex than the runoff sample (#2893 item 5, #3461
# KR-A N1) — literal 0.05 mm at L = 20 mm, expressed
# as a multiple of the 1e-6 mm FaceClassifier
# tolerance (0.05 / 1e-6 == 5e4; #3461 / KR-A S2);
# the 0.25·L cap binds for L < 0.2 mm; the 0.5·min(f,
# 0.25)·L clamp binds for L < 1 mm — and probe
# 0.2× that inset (0.01 mm at L = 20 mm). Hits on edges
# that share the end vertex (TopoDS IsSame, or
# BRep_Tool.Tolerance when matching the station xyz to a
# vertex) are dropped. A remaining far hit is the width
# (trapezoid, rectangle, L-bracket). No far hit — an acute
# corner, or a 90° end whose only hit is a vertex-sharing
# neighbour (the D-profile chord) — uses the local width
# at f·L, f = 0.10, including those sharing hits. That is
# not the neighbour's full inward reach H = L_N·sinθ (the
# global "max R < face width" rule this section rejects).
# f = 0.10. Resolved: Kernel comment 5897744989 @ 2b7e5364,
# confirmed by Lead 2. Refuse if s > w(0.10·L); f·L
# clamped at 0.25·L (retune guard; never binds at
# f = 0.10). Refusal-only; no hash bump. Fold #2893
# clamps the small inset at 0.5·min(f, 0.25)·L. L is the curve length
# (GCPnts_AbscissaPoint), equal to the chord on a line.
# 1→3 on the 20 mm 60° triangle has run-off x* =
# 3·cot(60°) = 1.732 mm = 8.66% of L, so f must be ≥
# 0.087; 0.10 is the smallest one-significant-figure
# value above that. OUT at the
# small inset (θ ≲ 11.3°) resamples at f·L with the same
# inside check; still-OUT is width 0. There is no
# require_inside=False path. A zero-length edge is
# FeatureBuildError. Dropping sharing hits can take a far
# hit across a gap after a short acute neighbour — the
# same necessary-not-sufficient class as notches. For a
# non-convex planar face (a notch or hole) the three
# stations below are necessary, not sufficient: a mid-edge
# notch falls to IsDone / BRepCheck after Build (test 8's
# slotted cube).
for face in (F1, F2):
    if not is_planar(face):
        raise FeatureBuildError(
            f"'{name}': Part.fillet cannot apply a "
            f"two-radius law of {r_start:g} mm to {r_end:g} mm "
            f"on {selector!r}: an adjacent face is not planar, "
            f"so in-face extent from the edge is undefined. "
            f"Start of the law is ({x:.3f}, {y:.3f}, "
            f"{z:.3f}) mm."
        )

# Stations: both OCC ends and the law's max. All three, both
# faces. R1/R2 here are OCC-aligned (FirstVertex / LastVertex).
#   R1 at FirstVertex(E)
#   R2 at LastVertex(E)
#   r_max = max of the law along E, at the point where it is
#   attained. For Add(R1, R2, E) that is max(R1, R2) at that end.
# α = angle between the two OUTWARD face normals of F1 and F2
#     at the station. One formula for convex and concave.
#     α = acos(clamp(n̂1·n̂2, −1, 1)) with orientation-corrected
#     normals, so α ∈ [0°, 180°]. Never a signed angle (a value
#     past 180° gives a negative tan).
# setback = r * tan(α/2)
# For a convex interior dihedral θ, tan(α/2) == cot(θ/2).
# On a concave edge (interior θ > 180°) cot(θ/2) is negative
# and the old check never fired. tan(α/2) stays positive
# (L-prism Add(1, 25) at (10,10): α = 90°, setback = 25 mm
# on a 20 mm face).
# That equals r only when α == 90°.
# extent = that face's extent from E, measured in the face
#          perpendicular to E at the station. At an edge
#          end: inset _end_inset_mm(L) (0.25/0.0025/0.05
#          formula, then 0.5·min(f, 0.25)·L); drop hits on edges
#          sharing the end vertex (IsSame / vertex
#          tolerance); far hit is the width. No far hit:
#          local width at f·L (f = 0.10. Resolved:
#          Kernel comment 5897744989 @ 2b7e5364,
#          confirmed by Lead 2; f·L clamped at
#          0.25·L), not H = L_N·sinθ. A
#          missing ray at the vertex is not width 0.
for r, station in ((R1, first_vertex), (R2, last_vertex),
                   (r_max, at_law_max)):
    alpha = outward_normal_angle(F1, F2, station)
    setback = r * math.tan(alpha / 2.0)   # r·tan(α/2)
    for face in (F1, F2):
        extent = in_face_extent_from_edge(face, E, station)
        if setback > extent - 1e-6:   # Precision::Confusion()
            raise FeatureBuildError(
                f"'{name}': Part.fillet cannot apply a "
                f"two-radius law of {r_start:g} mm to "
                f"{r_end:g} mm on {selector!r}: "
                f"r*tan(alpha/2) does not fit an adjacent "
                f"face within 1e-6 mm. Start of the law is "
                f"({x:.3f}, {y:.3f}, {z:.3f}) mm."
            )
```

Then `Build()`. After `Shape()`:

2. `BRepCheck_Analyzer(result).IsValid()` must be true. False is
   a `FeatureBuildError` naming both stored radii and that the
   solid is invalid.

Named refusals, verbatim.

Two adjacent faces:

> '{name}': Part.fillet cannot apply a two-radius law of
> {r_start:g} mm to {r_end:g} mm on {selector!r}: the named
> edge does not have exactly two adjacent faces. Start of the
> law is ({x:.3f}, {y:.3f}, {z:.3f}) mm.

Not planar (chosen definition of `in_face_extent_from_edge`):

> '{name}': Part.fillet cannot apply a two-radius law of
> {r_start:g} mm to {r_end:g} mm on {selector!r}: an adjacent
> face is not planar, so in-face extent from the edge is
> undefined. Start of the law is ({x:.3f}, {y:.3f}, {z:.3f}) mm.

Face-fit:

> '{name}': Part.fillet cannot apply a two-radius law of
> {r_start:g} mm to {r_end:g} mm on {selector!r}:
> r*tan(alpha/2) does not fit an adjacent face within 1e-6 mm.
> Start of the law is ({x:.3f}, {y:.3f}, {z:.3f}) mm.

BRepCheck invalid:

> '{name}': OpenCASCADE built an invalid solid for the
> two-radius fillet of {r_start:g} mm to {r_end:g} mm on
> {selector!r} (BRepCheck_Analyzer reports it invalid), so it
> is not exported. Start of the law is ({x:.3f}, {y:.3f},
> {z:.3f}) mm.

`1e-6` mm is `Precision::Confusion()`. Measured (OCC 5333716634
and KR-A 5863048831, both versions): 90° cube `Add(1, 3)`
setbacks equal r (`α = 90°`); 60° equilateral-triangle prism,
20 mm faces, `Add(1, 3)` setbacks 1.7321 and 5.1962 mm
(`α = 120°`, `tan(α/2) = cot(θ/2)` for convex `θ = 60°`); same
prism `Add(1, 19.9)` is `IsDone`, `BRepCheck` valid, **5 faces
instead of 6**, contact offset 0.0000 mm at the 19.9 end (true
setback 34.47 mm on a 20 mm face) — this rule raises, the old
"max R < width" rule did not (19.9 < 20); 120° hexagonal prism
`Add(1, 3)` setbacks 0.5774 and 1.7321 mm (`α = 60°`); L-prism
concave edge `Add(1, 25)` setback 25 mm on a 20 mm face (`α = 90°`).

A constant r ≥ 20 on the same cube is `IsDone` false with
`NbFaultyContours 1` and `StripeStatus 3` (StartsolFailure); a
constant r −2 gives status 1. Those stay on today's `IsDone`
path.

---

## 3. Identity, naming, geometry hash

### 3.1 New faces

A single-edge two-radius fillet on an open, non-tangent edge
still creates **one** rail face. Measured on the 20 mm cube,
r 1→3 mm: 7 unique faces = 6 planes + 1 BSpline rail. Neighbours
shrink and keep their names. No `SPLIT`.

The rail joins the existing NamedFace scheme:

- polygonal extrude top/bottom, named-edge: `<face>.side_<i>.fillet`,
  same `i` as today (`selected_side_indices`). One name, one rail.
- `lateral` / uncountable profile: no name, as today.
- 3-edge vertex blend (sphere): still unclaimed. Variable radius on
  one edge does not create that face.
- patterned / mirrored identifiers compose as they already do.

Do not introduce `<face>.edge_N.fillet`. Do not invent
`<face>.vertex_<i>.fillet` without a pure-Python derivation — the
same rule that refuses a guessed `lateral` name. A two-radius
`Add` that would create more than one rail (tangent chain, §2.2)
is refused before `Build`.

An alias set with `rename_face` on `<face>.side_<i>.fillet`
survives a constant to two-radius edit (same identifier). The
face hash moves with the feature digest.

### 3.2 Expected attributes

`_rounding_attrs` today returns a cylinder of `radius_si`. A
variable rail is a BSpline (measured). If `radius_end_si` is
present, return `kind='unknown'` with a reason that names the
S-shaped two-radius law. Do not score a cylinder of the start
radius against a BSpline canal. Rim torus prediction is unchanged
(whole-face + hole; variable radius is named-edge only).

### 3.3 Geometry hash

`GEOMETRY_HASH_VERSION` stays **1**. Constant-radius nodes keep
exactly today's keys. `radius_end_si` is written only when the two
ends differ (never `radius_end_si: None`). Existing fillet pins do
not move. The hash-freeze test is §7 test 4: `EXAMPLE_HASHES` for
every example that fillets or chamfers, plus new unit pins of
main's `feature_geometry_hash` for a constant named-edge node, a
constant whole-face node, and one with `later_features_ok=True`.
`tests/test_geometry_hash.py` pins fillets only through
`EXAMPLE_HASHES` at l.481.

A variable node hashes `radius_si` and `radius_end_si`. Swapping
the two ends is a different part (the law runs the other way), even
though the 20 mm cube volume is the same (measured: `Add(1, 3)` and
`Add(3, 1)` both 7981.04747 mm³, mirrored profiles). The hash
follows the stored ends, not the volume.

---

## 4. Viewport / tessellation — GPU note

The current exact field is a constant-`r` rounded intersection. The
measured variable rail is a BSpline, not a cylinder. There is no
1-Lipschitz `sdf_round_intersect` of an S-shaped two-radius law in
`kenforma/ui/gl/compiler.py` or `kenforma/gpu/glsl_eval.py`. Native
parts are not sent through `BRepMesh_IncrementalMesh`.

**GPU note.** This Kernel spec does not add a variable-radius SDF
and does not tessellate authored solids. The S1 tessellation path
stays import-only. A later GPU ticket may propose a tessellated
overlay or an exact field.

A two-radius fillet whose B-rep builds takes U3's omission
channel (#2634). The fillet behaves the same as U3's
chamfer/fillet spec on that PR (Lead 2 ruling 2026-09-27, decided
now, not at build time). The phase-2 build depends on #2634's
omission channel being on main.

U3 (`docs/scorecard-u3-fillet-chamfer.md` on
`cursor/sc-u3-fillet-chamfer`): "The viewport never raises for a
feature whose OCC solid builds." An edge the compiler cannot
express "renders sharp. The part stays visible. The solid is
exact." The compiler records the feature through
`GlslSdfCompiler.record_viewport_omit(feature_name)` in
`kenforma/ui/gl/compiler.py`, which appends the name to
`self.viewport_omissions`. The tree marker is
`FeatureTree.set_viewport_omit_marks`. U3's generic tooltip and
status-line text is exactly `Shown without the fillet or chamfer
in the viewport. The solid is exact.`

This spec uses that same channel and those same keyword names.
The host is drawn sharp. The tree row and the status line carry
**this section's sentence** in place of U3's generic omission
text. It NEVER draws `max(r_start, r_end)` or `r_start`. The
viewport never raises for a feature whose OCC solid builds. The
old `FeatureBuildError` for a fillet that builds is gone.

Named viewport sentence, verbatim (tree tooltip and status line;
asserted with `==`):

> '{name}': the viewport can only draw a constant-radius fillet, and
> this feature is a two-radius fillet from {r_start:g} mm to {r_end:g} mm. The
> B-rep still builds; drawing a constant radius would disagree with
> the solid.

STEP export and `FeatureEvaluator` are unaffected: they do not run
the GLSL compiler. A two-radius fillet that does not build is
still a `FeatureBuildError` from evaluate (§2), not an omission.

Pixel cost of a tessellated rail is **unverified** (no GPU run in
this sandbox; OCC RC 5333637160 did not measure it).

---

## 5. UI entry point — UI note

**UI note.** Kernel does not edit Qt in the spec phase. The PR
that accepts a 2-tuple lands with the §4 viewport handling, the
`expected.py` `unknown`, and the seam check (§9a). UI and JARVIS
may follow later so the dialog cannot write a call the kernel
will not accept.

`FilletDialog` today: one `Radius ({unit})` `QLineEdit`, selector
chrome, optional name. Additions for the build's UI follow-up:

| Field | Object name | Behaviour |
|---|---|---|
| End radius ({unit}) | `filletEndRadius` | Optional. Blank keeps the constant form. A value writes `radius=(start*unit, end*unit)`. |
| Setback (not available) | `filletSetback` | One row, present and **disabled**, with no start/end split (the later meaning of setback is per-vertex, §1.2). Tooltip and the note label carry the §1.2 sentence. The dialog will not emit `setback=`. Renamed only when a build defines setback. |

`FilletEdit` grows an optional `radius_end`. `fillet_edit_from_feature`
reads `radius_end_si`. The rewrite in `feature_edit.py` writes the
2-tuple when `radius_end` is set and different, and today's
`radius=` otherwise. Place (`RoundingPlacement`) same optional
magnitude. Selector stays chrome. JARVIS `_fillet` is a follow-up:
it may pass the 2-tuple once the kernel accepts it; it reads
back `radius_end_si` when present (`:6034`); it must not grow a
setback argument.

A whole-face Place still offers only the constant radius field. The
end-radius row is hidden or disabled unless the selector is one
named edge.

---

## 6. Probe results

Probed 2026-09-28 in this sandbox on pythonocc-core **8.0.1**, then
re-run by OCC RC 5333637160 on **7.9.0** and **8.0.1**. Every OCC
figure below is identical on both versions to 1e-6 mm³. Interpreter
here: `/tmp/micromamba_root/envs/occ/bin/python` (Python 3.12).
OCC's project conda env (`envs/kenforma`) is **7.9.0**. Direct
`BRepPrimAPI_MakeBox` + `BRepFilletAPI_MakeFillet`; kenforma has
no variable API yet, so `FeatureEvaluator` was not on this path.

Solid: `BRepPrimAPI_MakeBox(20, 20, 20)` mm, origin at a corner.
Target edge: `(0,0,0) → (0,0,20)`, length 20 mm, unique-edge index 0.
Also probed: a clockwise square prism, a 20×10 stadium prism, a
cylinder of R 10 mm and height 20 mm, a square pyramid. Volumes
from `brepgprop.VolumeProperties(shape, props, 1e-7)`. Face counts
from a `TopTools_IndexedMapOfShape` unique-face walk. Validity:
`BRepCheck_Analyzer.IsValid()`.

| Case | Volume (mm³) | Unique faces | Valid | OCC.VERSION | Notes |
|---|---:|---:|---|---|---|
| Plain cube | 8000.000000 | 6 | — | 7.9.0 / 8.0.1 | raw 7999.999999999998 |
| One edge, constant r = 2 mm | 7982.831853 | 7 | yes | 7.9.0 / 8.0.1 | matches `(1 − π/4) r² L` exactly |
| One edge, S-shaped r = 1 → 3 mm, `Add(R1, R2, E)` | **7981.04747** | **7** | yes | 7.9.0 / 8.0.1 | rail is BSpline; 15 unique edges, 10 unique vertices; r(L/4) = 1.3929, r(L/2) = 2.0000 |
| Same, `Add(E)` + `SetRadius(R1, R2, 1, 1)` | 7981.04747 | 7 | yes | 7.9.0 / 8.0.1 | bit-equal volume to the row above (single-edge contour) |
| Same, `Add(Array1OfPnt2d{(0,1),(1,3)}, E)` | 7981.04747 | 7 | yes | 7.9.0 / 8.0.1 | same S-shaped law, not linear |
| Same, `Add(3, 1, E)` (reversed) | 7981.04747 | 7 | yes | 7.9.0 / 8.0.1 | volume symmetric; stored ends still differ |
| True linear, 21-station `(u, r)` array | 7981.400439 | 7 | yes | 7.9.0 / 8.0.1 | **not this build**; 0.0018 mm off linear; closed form 7981.401174 |
| `Add(Law_Linear)` / `SetRadius(Law_Linear)` | — | — | — | 7.9.0 / 8.0.1 | **failed**: `Standard_NoSuchObject` → Python `KeyError` |
| `SetLaw(Law_Linear)` | — | — | — | 7.9.0 / 8.0.1 | **failed**: `Standard_DomainError` → Python `ValueError` |
| Three unique edges at one vertex, constant r = 2 mm | 7949.834794 | 10 | yes | 7.9.0 / 8.0.1 | 6 planes + 3 cylinders + 1 **sphere** (automatic vertex blend) |
| `SetRadius(4 mm, IC, Vertex)` on that corner | 7925.757946 | 10 | yes | 7.9.0 / 8.0.1 | radius station, not a setback |
| User-specified setback vertex blend | — | — | — | 7.9.0 / 8.0.1 | **does not build**: no public setback API; naive trim-and-fill does not close |
| 1→500 mm on the 20 mm cube | — | 8 | **no** | 7.9.0 / 8.0.1 | `IsDone` true; `BRepCheck` invalid. Face-fit refuses first (setback 500 > 20) |
| Slotted cube (slot (−1,5,8)–(21,21,12)), edge (0,0,0)–(0,0,20), `Add(1, 19)` | — | 12 | **no** | 7.9.0 / 8.0.1 | passes face-fit; `IsDone` true; `BRepCheck` invalid (same for `Add(19, 1)`). BRepCheck sentence must raise (test 8) |
| 1→25 mm on the 20 mm cube | — | — | yes | 7.9.0 / 8.0.1 | `IsDone` true; contact clamped; face x=0 keeps 154.853 / 400 mm² |
| Cylinder rim, `Add(1, 2, rim)` | 6270.002662 | — | yes | 7.9.0 / 8.0.1 | **torus**, constant r 1 mm Pappus; R2 dropped. Refused, §2.3 |
| Stadium / verticals-then-top two-radius | — | — | yes | 7.9.0 / 8.0.1 | `NbEdges(Contour(E))` = 5 (stadium) / **>1** (verticals-then-top). Refused, §2.2 |
| 60° triangle prism, 20 mm faces, `Add(1, 3)` | — | — | yes | 7.9.0 / 8.0.1 | setbacks 1.7321 and 5.1962 mm = r·tan(α/2), α = 120° |
| 60° triangle prism, `Add(1, 19.9)` | — | **5** (not 6) | yes | 7.9.0 / 8.0.1 | `IsDone`; contact 0.0000 at 19.9 end. Face-fit must raise |
| 120° hex prism, `Add(1, 3)` | — | — | yes | 7.9.0 / 8.0.1 | setbacks 0.5774 and 1.7321 mm = r·tan(α/2), α = 60° |
| L-prism concave vertical at (10,10), `Add(1, 25)` | — | **9** | yes | 7.9.0 / 8.0.1 | padded bbox 30→40.534 mm (tight box stays 30×30×20); face y=10 keeps 154.853/400 mm². Old cot negative; tan(α/2) = 25 mm. Face-fit must raise |

The 1→3 mm volume is the figure the build pins: **7981.04747 mm³**
within **0.01 mm³**, **7** faces, valid, section radii
**r(L/4) = 1.3929 mm** and **r(L/2) = 2.0000 mm** within
**1e-3 mm**, keyed on `OCC.VERSION` in
`{'7.9.0', '8.0.1'}`. Integrating `(1 − π/4) ∫ r²` over the
measured S-shaped law gives 7981.047474 mm³, against OCC's
7981.04747. The closed-form linear integral
`(1 − π/4) ∫ r(s)² ds` gives 7981.401174 mm³ and is **not** the
pin — the gap is the law shape (S-shaped vs linear), not rolling-ball
end conditions.

Setback: a vertex blend **builds** when three edges are filleted
(automatic sphere; "computed from the incoming radii only" is
accurate). A **setback** vertex blend — user distances along each
edge — **does not build**.

---

## 7. Acceptance tests (build phase)

All OCC figures below were measured on 7.9.0 and 8.0.1 (OCC RC
5333637160 / 5333716634) and agree to 1e-6 mm³. Authoring and
hash rules need no OCC. The GPU pixel-cost figure was not
measured. Tests 1, 2, 8, 10, 11, 12, 14 and 17 build B-rep and are
marked `occ`. They run in the `-m occ` merge gate on both
pythonocc-core 7.9.0 and 8.0.1 (`OCC.VERSION` pins keyed as in
test 1; any other version uses `rel=1e-5` and does not raise).

1. **Measured solid.** 20 mm cube, one named edge, `radius=(1*mm, 3*mm)`.
   `FeatureEvaluator` volume **7981.04747 mm³** within 0.01 mm³, **7**
   faces, one solid, `BRepCheck` valid, warnings empty. Section
   radii **r(L/4) = 1.3929 mm** and **r(L/2) = 2.0000 mm** within
   1e-3 mm. Volume already separates the S-shaped law from linear
   (7981.047 vs 7981.401); r(L/4) separates it from the reversed
   3→1 law (2.6071 mm). Pin keyed on `OCC.VERSION` in
   `{'7.9.0', '8.0.1'}`. Any other version: same face count, volume
   `pytest.approx(..., rel=1e-5)`, do not raise. Test marked `occ`.
2. **Constant control.** Same cube, `radius=2*mm` on that edge:
   **7982.831853 mm³**, 7 faces. Already the shape of
   `test_part_fillet_brep_occ.py`; keep it so a mapping that always
   applies a 1–3 law cannot hide. Test marked `occ`.
3. **Authoring table.** Every new row in §1.4, plus today's table still
   green. `setback=1*mm` raises with the §1.2 sentence. A 2-tuple on
   `'Box.top'` or on two distinct edges raises. `radius=(2*mm, 2*mm)`
   stores no `radius_end_si`. `radius=(0.1*mm + 0.2*mm, 0.3*mm)`
   stores no `radius_end_si`, and its `feature_geometry_hash` equals
   that of a same-named `radius=0.3*mm` node (the digest includes the name, `hashing.py:440`). A list `[1*mm, 3*mm]` and a
   `2*degree` end raise the §1.4 kenforma sentence (not pint's
   `DimensionalityError` text). `radius=(1, 3) * mm` (an array
   Quantity) raises `Part.fillet(radius=...) two-radius is a 2-tuple
   of length Quantities, start then end, e.g. radius=(1*mm, 3*mm);
   got an array Quantity.` `chamfer(distance=(1*mm, 3*mm))` raises
   today's `Part.chamfer(distance=...) requires a length Quantity
   (e.g. 1.0 * inch), got tuple.` and never reaches the two-radius
   parser. `float('nan')*mm` and
   `float('inf')*mm` raise the finite-length sentence. Every
   refused call leaves `part.n_features`, the feature list and
   the next auto-name unchanged. Test 3 asserts all three for
   each new row.
4. **Hash freeze.** `GEOMETRY_HASH_VERSION == 1`. The
   `EXAMPLE_HASHES` rows for every example that fillets or chamfers
   (`filleted_block`, `open_box`, `sae_manifold`, `castle_dice_tower`
   for fillet, and `chamfered_block`, `castle_dice_tower` for
   chamfer) are unchanged. A new unit pin records main's
   `feature_geometry_hash` of a constant named-edge fillet node, a
   constant whole-face node, and one with `later_features_ok=True`;
   the build must reproduce those digests exactly.
   `radius=(2*mm, 2*mm)` produces the constant digest. A 1-to-3
   node moves when either end moves, and `(1*mm, 3*mm)` differs
   from `(3*mm, 1*mm)`. (`tests/test_geometry_hash.py` pins fillets
   only through `EXAMPLE_HASHES` at l.481.)
5. **Names.** Named-edge 1→3 on a polygonal extrude cap still emits
   exactly one `<face>.side_<i>.fillet`. Neighbour ids unchanged. No
   new vertex name. An alias set with `rename_face` on that
   identifier survives a constant to two-radius edit; the face
   hash moves with the feature digest.
6. **Expected attrs.** That rail is `kind='unknown'` while
   `radius_end_si` is set. A constant rail on the same edge stays a
   cylinder.
7. **Viewport omit.** Compiling the 1→3 part does **not** raise.
   The host is drawn sharp through U3's `record_viewport_omit`
   channel (#2634). The tree row (`set_viewport_omit_marks`) and
   the status line, on select and on hover, equal this spec's §4
   sentence with `==` — not U3's generic `Shown without the fillet
   or chamfer in the viewport. The solid is exact.` The compiler
   never emits `max(r_start, r_end)` or `r_start`. Compiling
   `examples/filleted_block.kenforma` still succeeds, with no omit
   mark.
8. **Q2 channel.** All three of the following cases are
   `FeatureBuildError`, not a warning, and do not pass through
   `evaluate`'s broad catch. **All three must raise.** Tests 8 and
   10–12 assert the exact verbatim strings. Test marked `occ`.
   - `radius=(1*mm, 500*mm)` on the 20 mm cube: face-fit sees
     setback 500·tan(45°) = 500 mm against a 20 mm extent and
     raises the §2.4 **face-fit** sentence exactly, before
     `Build()`. (OCC alone would report `IsDone` true, 8 faces,
     `BRepCheck` invalid; face-fit now catches it first.)
   - **BRepCheck case (passes face-fit).** The 20 mm cube minus the
     box (−1, 5, 8)–(21, 21, 12), a through slot that leaves face
     x=0 planar but notched. Edge (0,0,0)–(0,0,20),
     `radius=(1*mm, 19*mm)`. Both end stations fit (19 < 20,
     α = 90°). `NbEdges(Contour(E)) = 1`, `IsDone` true, 12 faces,
     `BRepCheck_Analyzer.IsValid()` is false (KR-A, 7.9.0 and
     8.0.1, identical, and identical for `Add(19, 1)`). The §2.4
     **BRepCheck** sentence raises exactly. This is the only test
     of the post-build `BRepCheck` guard.
   - `radius=(1*mm, 25*mm)` on the 20 mm cube: `IsDone()` is true
     and the solid is valid, but r·tan(α/2) at 25 mm on 90° faces (`α = 90°`) is
     25 mm against a 20 mm extent (contact clamped; face x=0
     keeps 154.853 of 400 mm²). The §2.4 face-fit sentence raises
     exactly.
9. **Setback does not sneak in.** `grep` the production tree for
   `setback_si` / `SetBack` on the fillet path: no store, no OCC call.
   The dialog, when UI lands, is disabled. JARVIS `_fillet` has no
   setback argument.
10. **Tangent-chain refuse.** A box with verticals filleted at
    constant r 2 mm, then the top edge at `radius=(1*mm, 3*mm)`,
    raises the §2.2 sentence exactly (`NbEdges(Contour(E)) > 1`).
    A 20×10 stadium top edge at 1→3 raises the same sentence
    exactly (`NbEdges(Contour(E)) = 5`). Neither exports.
    Test marked `occ`.
11. **Closed-edge refuse.** Cylinder of R 10 mm and height 20 mm,
    two-radius fillet on the rim, raises the §2.3 sentence exactly.
    `FirstVertex(rim).IsSame(LastVertex(rim))`. Must not export the
    6270.002662 mm³ constant-R1 torus. Test marked `occ`.
12. **FirstVertex pin.** Clockwise square prism. Pick an edge whose
    `TopExp.FirstVertex(E)` (default `CumOri=False`) is the
    lexicographically larger end — four of the twelve edges are.
    `radius=(1*mm, 3*mm)` stores 1 mm at the lex-min vertex. After
    the required swap, a section at `FirstVertex` is 3 mm within
    1e-3 mm, not 1 mm. The cube edge in test 1 never exercises the
    swap. On a 20 mm clockwise square prism, `radius=(1*mm, 25*mm)`
    on the same swapped edge fails face-fit; the §2.4 face-fit
    sentence is asserted as an exact string with `1 mm to 25 mm`
    (never `25 mm to 1 mm`) and the lex-min start in `.3f`. Test marked `occ`.
13. **Seam reach.** A two-radius 1-to-3 mm fillet followed by a
    same-plane cut inset 2 mm from the rounded cap edge warns
    (`build_order` / `rounding_reach.seam_offenders` uses
    `max(radius_si, radius_end_si)`). The same cut after a
    constant 1 mm fillet does not.
14. **Suppress.** A suppressed two-radius fillet compiles in the
    viewport without the section 4 sentence, hashes with
    `suppressed|true`, and is skipped by `FeatureEvaluator`;
    unsuppressing restores the two-radius build (marked `occ`).
15. **Undo.** Edit `radius=2*mm` to `(1*mm, 3*mm)` in an
    `undo_group`, then undo; `part_geometry_hash` equals the
    original and the node has no `radius_end_si`.
16. **One named edge.** `['Box.top.edge_0']` and
    `['Box.top.edge_0', 'Box.top.edge_0']` (deduped, so
    `selector_kind == 'edge'`) accept a 2-tuple; two distinct
    edges refuse.
17. **Face-fit, acute and concave.** Test marked `occ`. Must raise
    the §2.4 face-fit sentence exactly in both cases.
    - Equilateral-triangle prism, 20 mm faces, 60° edge,
      `radius=(1*mm, 19.9*mm)`. `IsDone` is true and `BRepCheck`
      is valid, but the solid has 5 faces instead of 6 and the
      contact offset at the 19.9 mm end is 0.0000 mm. True
      setback is 19.9·tan(α/2) = 34.47 mm (`α = 120°`) on a
      20 mm face. The old "max R < width" rule does not catch
      this (19.9 < 20).
    - L-prism, 10 mm legs, 30 mm long and 20 mm high, concave
      vertical edge at (10, 10), adjacent faces extending 20 mm,
      `radius=(1*mm, 25*mm)`. `Add(1, 25)` is `IsDone`,
      `BRepCheck` valid, 9 faces, but the padded bbox grows 30
      to 40.534 mm (the tight box stays 30×30×20), face y=10
      keeps 154.853 of 400 mm², and the leg-end face is 201.287
      vs 200 mm². The old `r·cot(θ/2)` rule gives −25 mm and
      never fires. `r·tan(α/2)` is 25 mm on a 20 mm face
      (`α = 90°`). Also: L-bracket inner top `L.top.edge_4`
      (10,10,20)–(30,10,20) at `radius=(1*mm, 12*mm)` (inward
      is `n_out × t`, never the centroid), and a trapezoid
      prism outline (0,0),(20,0),(20,5),(0,20) height 20, top
      edge (0,0,20)–(20,0,20) at `radius=(1*mm, 6*mm)` (extent
      is the nearest in-face ray hit, not the farthest vertex).
      Both raise the face-fit sentence.

ruff 0.15.8 `ruff check .` stays 0. No skip token in any commit.

---

## 8. CADFS cross-check row

The parked 15-op row **Fillet**
(`docs/competitive-feature-matrix.md`, "Model depth cross-check")
is not a second fillet project. [docs/backlog.md](../backlog.md):
it moves when **Fillet (edge / face)** moves (variable radius or
setback).

- **This spec PR:** neither Kenforma cell is rewritten. No shipped /
  Partial / missing count changes. The PR body says so on line 1.
- **The build that lands §1.1:** rewrite both Kenforma cells to name
  whole-face, named-edge, **and** OCC's S-shaped two-radius law on
  one named edge. They stay **Partial** while setback is the §1.2
  refusal. Points accrue then, not now.
- **Variable / face fillet setbacks** (priority later, currently
  `missing`) does **not** move. Face fillet, full-round, and a working
  setback are that row or a later one.

---

## 9. Out of scope

- Production code in the spec PR.
- Chamfer two-distance / angle (matrix Chamfer).
- Face fillet, full-round, tangent-chain / edge propagation
  (outline §6). Two-radius on a tangent chain is the §2.2 refuse,
  not a propagation feature.
- Multi-station `(u, r)` laws, including the 21-station linear
  alternative OCC offered. Fold r1 kept `Add(R1, R2, E)`.
- Implementing setback, trimming an edge to fake one, or a
  `NamedVertex` API.
- Rewriting the matrix, ROADMAP, or backlog status in this PR.
- Bumping `GEOMETRY_HASH_VERSION`, moving a pin, or retessellating
  native parts.
- A variable-radius SDF, a GPU fps number, or a skill / JARVIS
  change (follow-ups).
- Drawings radius-callout work beyond the `unknown` expected-attr
  rule. `GeomAbs_G1` tangent edges stay seat 2.

---

## 9a. Phase-2 files and seats

The spec PR touches this file only. The later build that lands
§1.1 splits like this.

The PR that makes `Part.fillet` accept a 2-tuple must also land
the §4 viewport handling (test 7), the `expected.py` `unknown`
(test 6) and the seam `max(r_start, r_end)` (test 13). Until then
authoring refuses a 2-tuple. UI and JARVIS may follow later. The
phase-2 build depends on #2634's omission channel being on main.

| File | Change | Seat |
|---|---|---|
| `kenforma/part/__init__.py` (`fillet`, `_round_edges_of_face`) | 2-tuple, collapse, finite check, setback refusal | Kernel |
| `kenforma/build_order.py`, `kenforma/geometry/rounding_reach.py` | seam radius `max(r_start, r_end)` (K3) | Kernel |
| `kenforma/geometry/_propagation.py` | none (names unchanged); test only | Kernel |
| `kenforma/export/_step/evaluator.py` (`_rounding`, `_build_rounding`) | two-radius `Add`, FirstVertex swap, sections 2.2-2.4 refusals | OCC |
| `kenforma/drawing/binding/expected.py` | `unknown` for two-radius | Drawings |
| `kenforma/ui/gl/compiler.py` | section 4 omission (`record_viewport_omit`); depends on #2634 | GPU |
| `kenforma/ui/fillet_dialog.py`, `feature_edit.py`, `rounding_place.py` | UI follow-up (section 5) | UI |
| `kenforma/ai/_tools.py` | read-back of `radius_end_si`; 2-tuple later | JARVIS follow-up |

---

## 10. Reviewers

1. **OCC** — mapping (`Add(R1, R2, E)` / `SetRadius` / array; no
   `Law_Linear`; no setback API), the §6 table, and the 7.9.0 /
   8.0.1 pin. Fold r1 of 5333637160 and fold r2 of 5333716634
   are in this file.
2. **Kernel** — comment 5862919028 on `c867d1a6`. K1–K7, L1, L2
   and nits 1–7 are in this file.
3. **KR-A and KR-B** — API shape, the named refusals, hash freeze,
   NamedFace spelling, viewport sentence.
4. **Lead** — merge only. L1 and L2 confirmed by Lead 2
   (2026-09-27). Fold r3 applies the Lead 2 ruling of
   2026-09-27 (U3/#2634 parity decided now).

Next: KR-A delta check of the r3 lines only. Anything left
parks for Andrew.
Merge only by Lead.

---

## 11. Folds

### Fold r1 (OCC RC 5333637160)

OCC review 5333637160 on `ddb39946`. Everything feasible; the
setback refusal is right; 7.9.0 and 8.0.1 agree to 1e-6 mm³. Six
required changes, folded here.

| # | Required change | Resolution |
|---|---|---|
| 1 | `Add(R1, R2, E)` is OCC's S-shaped two-radius law, not linear | Chose that law and that name throughout (§1.1, §2, §6, §7). Not the 21-station linear array. Section pins r(L/4) = 1.3929 and r(L/2) = 2.0000 mm within 1e-3. Closed-form gap is the law shape, not rolling-ball ends. |
| 2 | Refuse two-radius on a tangent chain | Named `FeatureBuildError`, §2.2. After `Add`, `NbEdges(Contour(E)) > 1`. Test 10: verticals-first then top 1→3 (`NbEdges` > 1), and the stadium top edge (`NbEdges` = 5). |
| 3 | Refuse two-radius on a closed edge | Named `FeatureBuildError`, §2.3. `FirstVertex.IsSame(LastVertex)`. Test 11: cylinder rim; must not export the 6270.002662 mm³ torus. |
| 4 | Post-build `BRepCheck` plus adjacent-face fit | §2.4. `IsDone` is not enough. Test 8 requires 1→500 (face-fit), 1→25 (valid but clamped; face-fit) and the slotted-cube 1→19 (passes face-fit; BRepCheck invalid) to raise. Face-fit rewritten in fold r2. |
| 5 | Pin R1 to `TopExp.FirstVertex(E)` (`CumOri=False`) | §1.1, §2. Test 12: clockwise square prism, first vertex is the lex-larger end. |
| 6 | Pin 7.9.0 and 8.0.1; drop 'unverified' where OCC measured | Pinned within 0.01 mm³ and 1e-3 mm on both versions (§6, test 1). GPU pixel cost stays unverified (OCC did not measure it). |

### Fold r2 (OCC 5333716634 + Kernel 5862919028)

OCC delta review 5333716634 and Kernel comment 5862919028, both
on `c867d1a6`. Final fold. OCC A/B done once (Kernel agreed).
Lead 2 calls L1 and L2 confirmed by Lead 2 (2026-09-27).

| # | Required change | Resolution |
|---|---|---|
| A | `Contains` is not on `MakeFillet` | `NbEdges(Contour(E))` at L226, L403, L787–789, L918. |
| B | Face-fit one rule | §2.4 L445–536: two adjacent faces; r·cot(θ/2); R1, R2, and r_max; extent − 1e-6 mm. `FindFromKey` at L474. Test 17 L818–825. |
| K1 | Equal-ends collapse at hash precision | §1.1 L208–214. Test 3 L740–742. |
| K2 | Non-finite radii | §1.4 L311, L316. `math.isfinite` before `_auto_name`. |
| K3 | `radius_si` readers; seam uses `max(R1, R2)` | §1.3 L286–297. Test 13 L802–806. |
| K4 | Hash-freeze names `EXAMPLE_HASHES` | §3.3 L577–587. Test 4 L749–761. |
| K5 | Refused calls do not register | §1.4 L319–322. Test 3 L745–748. |
| K6 | `occ` gate, suppress, undo, one-edge dedup | §7 L719–722; tests 14–16 L807–817. "One named edge" = `selector_kind == 'edge'` after dedup, §1.1 L217–219. |
| K7 | Phase-2 files and seats | §9a L871–887. |
| L1 | KEEP lex-min start; name the reverse | §1.1 L204–206. Start coords in §2 sentences L361–368, L422, L442, L511, L520. |
| L2 | KEEP `setback=` refusal-only | §1.2 L244–246: keyword-only, fillet only, not on JARVIS `_fillet`. |
| N1 | Line refs | `propagate_rounding` `:3783` L98; `_roundings_by_host` `:919` L129; `_rounded_extrude_ops` `:2245` / `sdf_round_intersect` `:2297` L130. |
| N2 | Volume digit | Pin written **7981.04747** L678, L696, L725 (within 0.01). |
| N3 | Non-length Quantity | §1.4 L309; test 3 L742–744. Kenforma sentence, not pint's text. |
| N4 | Tuple only | §1.1 L238–240; §1.4 L307; test 3 L742. |
| N5 | Alias survives constant ↔ two-radius | §3.1 L564–566; test 5 L763–765. |
| N6 | `FindFromKey` with OCC B | §2.4 L474. |
| N7 | Never write `radius_end_si: None` | §1.3 L283–285; §3.3 L579. |

**Fold D (Kernel delta 5863010668; Lead 2 narrow path, not a new round).** D1 swaps the nonexistent `TopTools_ListIteratorOfShape` for `Size() != 2` plus `First()`/`Last()`, as `export/step.py:5113` does. D2 adds the start of the law to the two-adjacent-faces refusal. D3 records that Lead 2 confirmed L1 and L2. D4 marks test 14 `occ`. D5 makes test 3 compare same-named nodes. D6 corrects the N2 pin row to L678. All edits keep line numbers unchanged above this paragraph.

### Fold r3 (KR-A 5863048831, KR-B 5863059274, Lead 2 ruling 2026-09-27)

Final fold. Settled and not reopened: lex-min start (L1),
`setback=` keyword-only / fillet-only / refusal-only (L2),
`Add(R1, R2, E)` with the S-shaped law, one named edge, the
12-significant-digit collapse, K1–K7, D1–D6, and the hash freeze.

| # | Item | Resolution |
|---|---|---|
| A | Concave-edge face-fit (KR-A B1 = KR-B N6 = OCC n1) | §2.4: `setback = r·tan(α/2)`, α = angle of the two outward face normals. One formula for convex and concave; equals `r·cot(θ/2)` for convex θ. Test 17 L-prism `radius=(1*mm, 25*mm)` must raise the face-fit sentence exactly. §6 L-prism row. |
| B | Landing order (KR-A B2, adjusted by H) | §9a: the 2-tuple PR must also land §4 viewport handling (test 7), `expected.py` unknown (test 6) and seam `max(r_start, r_end)` (test 13). Until then authoring refuses a 2-tuple. UI and JARVIS may follow later. |
| C | Radius order (KR-B B1) | §2: `R1`/`R2` for OCC calls only. Sentences print stored `r_start` / `r_end`. Test 12 asserts the face-fit string with `1 mm to 25 mm` on a 20 mm clockwise prism and the lex-min start. |
| D | One coordinate format (KR-B S1, Lead ruling) | §2: lex-min `edge_sort_key` triple, already rounded to `EDGE_KEY_PLACES` (`face.py:222`), printed `({x:.3f}, {y:.3f}, {z:.3f})` after `v + 0.0`. No `.6g`. |
| E | Verbatim sentences (KR-A S1 + KR-B S2) | §2.2, §2.3, §2.4 BRepCheck, exception/`IsDone`, face-fit — all use C and D. Tests 8 and 10–12 assert exact strings. |
| F | Face extent (KR-A S2) | Refuse two-radius when an adjacent face is not planar, with the §2.4 not-planar sentence. Reason: in-face perpendicular extent is a planar construction; a 21-station sample still would not define that span on a curve, and this phase does not invent one. |
| G | Array Quantity (KR-B S3) | §1.4 row for `radius=(1, 3) * mm`. Test 3, no-register assertions. |
| H | U3/#2634 parity (Lead 2, 2026-09-27) | §4: a two-radius fillet whose B-rep builds takes U3's `record_viewport_omit` channel. Host drawn sharp; tree row and status line carry this spec's §4 sentence, not U3's generic `Shown without the fillet or chamfer in the viewport. The solid is exact.` Never draws `max(r_start, r_end)` or `r_start`. Viewport never raises for a feature whose OCC solid builds. Phase-2 depends on #2634's omission channel being on main. §1.4 U3 interaction; chamfer second value is `distance2=`. Test 7 rewritten. |
| N1 | Full signature (both) | §1: `def fillet(self, face, radius=None, name: str = None, *, later_features_ok: bool = False, setback=None)`. `radius` positional-or-keyword. |
| N2 | Refusal order (KR-B) | §1.4: setback, then selector checks, then `radius=` shape, finiteness and sign, then two-radius selector rules. §2: closed edge (before `Add`), then `Add`, then tangent chain, then two adjacent faces, then face-fit, then `Build`, then exception/`IsDone`, then `BRepCheck`. |
| N5 | Chamfer 2-tuple (KR-B) | §1.4 and test 3: `chamfer(distance=(a, b))` keeps today's `requires a length Quantity (e.g. 1.0 * inch), got tuple.` and never reaches the two-radius parser. |
| N4 | Setback value shape (KR-B) | §1.2: the value's shape is not specified in this phase; any non-`None` value is refused. |
| OCC n2 | Face-fit before `Build` | §2.4: the check does not need `Shape()`, so it runs after `Add` and before `Build()`. |
| D7 | Iterator comment (Kernel) | §2.4: `# Use Size()/First()/Last(), as export/step.py:5113 _two_adjacent_faces does (or call that helper).` |

**Delta r3 (KR-A 5863292132; direct commit under Lead 2's standing rule, not a round).** B1: fold r3 moved face-fit before `Build()`, so test 8's 1→500 case now raises face-fit; test 8 asserts that, and adds the slotted-cube `radius=(1*mm, 19*mm)` case that passes face-fit and is `BRepCheck` invalid (the only `BRepCheck` test); §2.4 bullet and §6 row added. N1: α pinned as `acos(clamp(n̂1·n̂2, −1, 1))`, α ∈ [0°, 180°]. N2: notched planar faces reworded (stations necessary, not sufficient; mid-edge notches fall to `IsDone`/`BRepCheck`). N4: test 12's face-fit assertion uses `(1*mm, 25*mm)` on a 20 mm clockwise prism. N5 (KR-B N4 label): the dialog's setback row is one disabled `Setback (not available)` field, `filletSetback`, not a start/end pair. N3 (per-feature §4 text through U3's fixed-literal channel) is left for the phase-2 build: either a stated `reason` extension (plus `ui/feature_tree.py` in §9a) or U3's generic text; both are acceptable to KR-A.

**Delta #2797 (acute-corner face-fit, round 1).** §2.4: at an edge end, "sampled just inside the corner" is the inset `_end_inset_mm(L)` = `min(0.25·L, max(0.0025·L, min(0.05 mm, 0.25·L)))`, probe 0.2× inset. Hits on edges sharing the end vertex (`IsSame` / `BRep_Tool.Tolerance`) are dropped. A far hit is the width. No far hit (acute corner, or a 90° end whose only hit is a vertex-sharing neighbour — D-profile chord): local width at **f·L, f = 0.10**. Resolved: Kernel comment 5897744989 @ 2b7e5364, confirmed by Lead 2. Refuse if s > w(0.10·L); f·L clamped at 0.25·L. Refusal-only; no hash bump; retune after #2893. Not the neighbour's full inward reach H = L_N·sinθ. L is the curve length (`GCPnts_AbscissaPoint`), equal to the chord on a line. Derivation: 1→3 on the 20 mm 60° triangle has x* = 3·cot(60°) = 1.732 mm = 8.66% of L; f must be ≥ 0.087; 0.10 is the smallest one-significant-figure value that keeps that must-build. Triangle top 1→15 and D-chord 1→9.5 then refuse. OUT at the small inset resamples at f·L with the same inside check; still-OUT is width 0. No `require_inside=False`. Zero-length edge is `FeatureBuildError`. A non-positive inward probe is `FeatureBuildError`. Must-build: triangle-prism top 1→3, parallelogram 1→3, drafted face, D-profile straight top 1→3. Test 17 L-bracket and trapezoid refusals stay.

**Fold #2893 (end-station follow-ups).** The #2797 "retune after #2893" is this fold. `_end_inset_mm(L)` is the #2797 formula then clamped at `0.5·min(f, 0.25)·L` (#3461 KR-A N1), so the small inset sits closer to the vertex than the runoff sample. The runoff station is the same `min(f, 0.25)·L` `_inset_station_along_edge` already walks; raw `f·L` would invert the stations again if f were retuned above 0.25. At the shipping f = 0.10 the two forms match. Without the clamp, the 0.25·L cap (L < 0.2 mm) and the 0.05 mm absolute ceiling `min(0.05, 0.25·L)` (binds for L < 1 mm) sit farther in than f·L. Measured: L = 0.1 mm inset is 0.005 mm, not 0.025 mm. The 0.05 mm term is the literal 0.05, expressed as a multiple of the 1e-6 mm `BRepClass_FaceClassifier` tolerance (`0.05 / 1e-6 == 5e4`); do not store `5e4 * 1e-6` (1 ULP below 0.05). The 0.2× inset probe is 0.01 mm at the 20 mm calibration body (#3461 / KR-A S2). It remains a length scale (#3311) on 1–20 mm edges. Items 1–4 of #2893 already landed in #2880 @ `352e96de`: the f = 0.10 ruling citation, S-law pin `rel=1e-5` on pinned OCC 7.9.0 / 8.0.1 (test 1 still duplicated the inverted `abs=1e-3` pin; this fold routes it through `_assert_s_law_sections`), `GCPnts_AbscissaPoint` curve length, and a non-positive probe as `FeatureBuildError`. A failed abscissa walk raises `the abscissa walk along the named edge failed.` (not zero-length). Closed-edge walk direction stays undefined; two-radius refuses closed edges before face-fit. The f·L 0.25·L cap stays as a retune guard (never binds at f = 0.10). Scale pins: triangle 1→3 must-build and 1→15 face-fit refusal at L = 2 mm, 20 mm, and 1 m, plus the 0.2 mm triangle on a 20 mm extrusion so the named base edge binds (#3461). Geometric pin for the clamp (fails on pre-#3456): KR-A `step_end` prism, low step of 0.05·L for x < 0.12·L at the start vertex, `r_start = 0.08·L`, `r_end = 0.1·L` — face-fit refuses at L = 0.02 mm, 0.1 mm and 0.2 mm through the Part API on a 20 mm body, plus one raw all-small L-cube at L = 0.2 mm (`_stepped_start_prism`). Calibration: 13-point face-fit grid; OCC first-fail is refined at 0.25 mm inside the coarse cell. D-chord first refuse ≈ 6.01 mm (grid 6.0) and 60° triangle ≈ 3.47 mm (grid 3.5), plus 30° / 45° / 75° wedges. Metre plate: unfilleted valid, end width the far hit on the slanted wall, runoff width ≈ 200 mm, 1→15 builds, 1→250 face-fit. Sawtooth is a non-overlapping C-shape; far-hit width ≈ 6 mm at (20, 0), 1→12 face-fit. Hook end-only isolation stays. No `GEOMETRY_HASH_VERSION` bump.
