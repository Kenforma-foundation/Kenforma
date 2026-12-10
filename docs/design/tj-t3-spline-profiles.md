# TJ-T3: spline-edged profiles in solids

Spec for unit TJ-T3 (Kernel + OCC). Andrew asked for the work. Lead ordered it.

This fold is Kernel review `issuecomment-5847358373` and OCC review `5326343768`, both REQUEST CHANGES at `2319711a`, rebased onto `main` `f0789307`. The kernel half (Barry–Goldman law, hash line, closed-loop walker, centroid seam, `refuse_spline_on_wrap`) landed in `#2643`. This commit is OCC's follow-up: `kenforma/export/step.py` builds the B-spline edge, `hashing.py` and `step.py` call the shared correspondence helper, and the two authoring refusals are lifted. `#2648` is on `main` `292e5d73`. This unit does not rely on `#2648`'s 3-samples-per-edge crossing test. The spline-face integration restacks on `main`.

## Fold 1

OCC review 5326283096 at `bef8f9c3`.

| Id | What was wrong, or what was checked | Fold |
|---|---|---|
| R1 | Item 3 gated volume with default `brepgprop.VolumeProperties` and called the lateral face a B-spline surface. | Volume is `BRepBuilderAPI_NurbsConvert` then `VolumeProperties` with eps `1e-9`, or cap area times depth. Three faces. The lateral is a `SurfaceOfExtrusion` whose basis curve is the B-spline edge. |
| R2 | Same node count, start, and winding do not put nodes at corresponding parameters when each section keeps its own centripetal knots. | Knots at `k/n`, multiplicity 3, the same vector in every section. |
| R3 | Poles, knots, and multiplicities were unstated. | Degree 3, periodic, `3n` poles, knots `k/n` multiplicity 3. Superseded by Fold 2 for the handle formula and the knot count. |
| R4 | Degenerate inputs. | Superseded by Fold 2: an explicit zero-chord check, a `1e-6 m` minimum, and a self-intersection check. `BRepCheck_Analyzer` stays the exporter backstop. |
| R5 | A closed spline wire has one vertex. | Nesting belongs to `#2648`. Do not use its 3-samples-per-edge crossing test. OCC R1 adds a `BRepExtrema` wire-to-wire check. Restack on `main` (`#2648` is on `main` `292e5d73`). |
| R6 | A rotated start twists the loft. | Superseded by Fold 2. T3 owns the spline seam as a cyclic node shift, and `section_winding` in the same helper. This commit calls it from `step.py` and `hashing.py`. |
| (iii) | Fewer faces. | Holds for the solid, once the exporter builds it. Revolve is 1 `SurfaceOfRevolution` face. A 3-section smooth loft is 3 faces. The face drop is not a speed-up. See Fold 2 item E. |
| (iv) | Hunk overlap with #2637. | Holds. #2637 is on `main` `f0789307` (shell helpers). This commit edits `step.py` for the B-spline edge and the loft correspondence calls. |
| Order | #2642 also edits `_loft_wire`. | T5 #2642 lands first. T3's `_loft_wire` hunk rebases onto it. |

## Fold 2

Kernel `issuecomment-5847358373` and OCC `5326343768` at `2319711a`.

| Id | Item | Where it lives |
|---|---|---|
| A | Centripetal Barry–Goldman handles, matching `spline_polyline`. The finite-difference handles were 0.184 mm off on unequal chords. | Law below. `tests/test_sketch_spline_law.py::TestBarryGoldmanMatchesSplinePolyline` |
| B | Continuity is `G1, parametric C0`. The knot vector has `n+1` knots, including 1. | `TestKnotsAndContinuity` |
| C | Explicit zero-chord check, and a `1e-6 m` minimum span. | `TestSpanRefusals` |
| D | Self-intersection check. The thin trailing edge is refused. | `TestThinTrailingEdgeIsRefused` |
| E | 28 nodes. Spline wheel 84.06 s wall, polyline wheel 43.30 s. No speed claim. | `TestWheelReportMakesNoSpeedClaim` |
| F | A closed spline beside another loop raises. It is not dropped. | `TestProfileSentences::test_a_closed_spline_beside_a_polyline_raises` |
| G | Exact refusal sentences. `wrap_section` with a spline raises. | `TestProfileSentences` and `tests/test_profile_must_be_buildable.py` |
| H | Hash line `curve\|{name}\|points\|{closed\|open}\|[...]`, 12 digits. Version stays 1. | `TestHashLine` |
| I | Line edges attach to the spline end vertices. Closed-loop walker. | `tests/test_spline_loop_walker.py` |
| J | Cyclic shift of the node list. T5 caps with `MakeFace(surface, wire)`. | `TestCentroidSeam`. L107 of the previous text is replaced below. |
| Seam | T3 owns spline-section correspondence: the cyclic shift, T4's centroid rule, 90° seam test. | `TestCentroidSeam` |
| T1 | T1 does not assume a C2 periodic spline. Trailing-edge overshoot is 0.0004 mm. Metal angles come from a camber-line fit. | `TestT1DoesNotAssumeC2` |
| Stack | This commit edits `step.py`. `#2648` is on `main` `292e5d73`. Restack on `main`. Do not use the 3-samples-per-edge crossing test. | `test_this_fold_does_not_edit_the_exporter` |
| Lead | One OCC-free helper. `hashing.py` and `step.py` call `deterministic_start_point` and `centroid_shift`. | `tests/test_profile_correspondence.py::test_the_two_caller_signatures` |

## Survey (main, before this unit)

The #576 spline tool writes `sk.curve_points(...)` of the clicked nodes. The draft stroke is `spline_polyline` (`kenforma/ui/sketch_draw.py`): centripetal Catmull–Rom, α = 0.5, reflected phantoms on an open curve, periodic wrap on a closed curve, 12 samples per span. On main, `SketchCurve.evaluate()` for `form='points'` returned those nodes scaled to metres, so the committed overlay was the chord polyline.

`Part._require_profile` treated every curve as unbuildable. A polyline beside a curve was accepted and the curve ignored. `_sketch_to_face` has no curve branch. `_revolve` uses that function, so revolve is in scope. Sweep stays circle-only. `_loft` keeps `CheckCompatibility(False)`.

`_sketch_entities` raised `GeometryHashError` for any curve. `GEOMETRY_HASH_VERSION` is 1. The 67 `EXAMPLE_HASHES` pins have no curves.

## Row closes when

Moves: Polygon / slot / ellipse / spline

User-visible change: A closed `sk.curve_points` profile, and a mixed line-and-spline loop, author as solids. This commit lands the B-spline exporter and lifts those two refusals. `evaluate()` still draws the same centripetal Catmull–Rom the spline tool drafts. The GLSL solid stays T2.

Hardware quick run: pending (OCC tier; no GPU or shader change)

Shared registry touched: geometry-hash sketch lines gain `curve|{name}|points|{closed|open}|[...]` when a points-form curve is present. `GEOMETRY_HASH_VERSION` stays 1. No command spec, palette, toolbar, `TARGETED_SUBSET`, or example registry. The 67 example pins stay byte-identical.

### Profile correspondence

T3 owns the one OCC-free helper `kenforma/sketch/profile_correspondence.py`. `kenforma/geometry/hashing.py` and `kenforma/export/step.py` both call `deterministic_start_point`, `centroid_shift`, and `section_winding` from that module. T4 imports them and does not copy them. T4 does not add `kenforma/geometry/loft_correspondence.py`. This commit adds those calls. The module does not import OCC. Unequal edge counts stay in the loft build. Winding is `section_winding` in this helper.

These are the caller signatures. The return of `centroid_shift` is the restart index.

```python
def deterministic_start_point(
    profile: VertexLoop | Sequence[tuple[float, ...]] | CircleProfile | EllipseProfile,
) -> tuple[float, ...]: ...

def centroid_shift(
    section: Sequence[tuple[float, ...]],
    reference: Sequence[tuple[float, ...]],
) -> int | None: ...

def section_winding(
    section: Sequence[tuple[float, ...]],
    reference: Sequence[tuple[float, ...]],
) -> tuple[tuple[tuple[float, ...], ...], bool]: ...
```

`deterministic_start_point` returns the start coordinates, in the same dimension as a polygon vertex or the circle or ellipse centre (length 2 or 3). It does not return a vertex index. Creation order is not an argument. A polygon is a `VertexLoop(vertices)` or any sequence of vertices, including a spline node list. A circle is `CircleProfile(centre, normal, radius)`, not a bare tuple and not a sketch. An ellipse is `EllipseProfile(centre, normal, major, minor, rotation)`. `major` and `minor` are semi-axes. `rotation` is radians. `None` from `centroid_shift` keeps the authored start. Each point is a 2- or 3-sequence.

`circle_point(profile: CircleProfile, t: float) -> tuple[float, ...]` and `ellipse_point(profile: EllipseProfile, t: float) -> tuple[float, ...]` are the parametrisation inside that start. `t = 0` is `deterministic_start_point`. Callers do not import them.

A tie inside the gate raises `CorrespondenceError` (a `ValueError`) and the message is `ambiguous index`. The helper does not raise `FeatureBuildError`. `step.py` maps `CorrespondenceError` to `FeatureBuildError` at the loft build. `hashing.py` catches the same exception.

**Start of a vertex loop.** The centroid `C` is the arithmetic mean of the vertices. `n̂` is the Newell normal, flipped so its dominant component is positive. Components of the unit normal within `1e-9` of the largest magnitude tie, and the tie breaks on the lowest axis index, so a 45° datum (`n ∝ (1, −1, 0)`) does not flip under coordinate noise. A reversed loop uses the same frame. `û` is the unit projection of world +X onto that plane, or of world +Y when `|n̂ · x̂| ≥ 0.9`. That `0.9` switch is exact. `v̂ = n̂ × û`. The start vertex minimizes the folded polar angle `atan2(v̂·(P−C), û·(P−C))`. An angle within `tol / R` of `−π` folds to the high side of the cut, where `R` is the greatest distance from the centroid to a vertex and `tol = 1e-9 ×` the loop's bounding-box diagonal. Coordinates are not rounded. Vertices whose folded angles differ by an arc length of at most `tol` tie, and the tie breaks on the lowest vertex index in authored order.

**Circle.** `ProfileLoop.vertices` is empty. The start is `centre + radius · û` in the same frame, built from the circle's own normal. Parametrisation, counterclockwise about the normal:

`circle_point(profile, t) = centre + radius · (cos(t) û + sin(t) v̂)`, `t ∈ [0, 2π)`.

`t = 0` is the start.

**Ellipse.** `ProfileLoop.vertices` is empty. `rotation` is the major-axis angle from `û`, counterclockwise about the normal. `m̂ = cos(rotation) û + sin(rotation) v̂` and `b̂ = n̂ × m̂`. Parametrisation:

`ellipse_point(profile, t) = centre + major · cos(t) · m̂ + minor · sin(t) · b̂`.

The start is `t = 0`, the major-axis end in the direction of `rotation`, not the opposite end.

**Centroid shift.** `centroid_shift(section, reference)` scores `(vertex − that section's centroid)` against `(reference[0] − the reference centroid)` after both vectors are projected onto the reference section's canonical Newell plane. The error is `atan2(||a × b||, a · b)`, unsigned, not `acos`. The pitch is `π / n` with `n = len(section)`. The return is the index of the unique best vertex when the authored start's error is greater than `π / n` and the best error is at most `π / (2n)`. An error within `1e-9` rad of `π / (2n)` is inside that gate, the same tie as two vertices. Otherwise the return is `None` and the authored start stays. Vertices whose errors differ by less than `1e-9` rad tie. If index 0 is in the best tie, the return is `None`. If two or more other vertices tie for that best inside the gate, the helper raises `CorrespondenceError` and the message is `ambiguous index`. It does not reverse the vertex list. T4 raises `FeatureBuildError` with that reason when the loft build sees it. `section_winding(section, reference)` owns winding: the sign of the unit `Newell(section) · Newell(reference)`. A negative sign returns `[s0] + reversed(rest)` and `True`. A non-negative sign returns the section and `False`. If the absolute unit dot is `< 0.1`, or either loop leaves its Newell plane by more than `1e-9` m (`1e-6` mm), it raises `CorrespondenceError('winding is not defined')`. `cyclic_shift_to_centroid_seam` lives in this module and is this index applied as a roll, for a spline node list, on the same `k/n` knots. `kenforma/sketch/_catmull.py` calls that function and only wraps the array. It does not reverse winding. A cycled square restarts. A 2:1 rectangle rotated 90° about its centroid does not. A square rotated 45° is exactly half a pitch and stays. A square rotated 46° or 60° stays, because the best vertex is outside the quarter-pitch gate. At 67.5° (three-quarter pitch on a square) the band restarts.

Plain tests, no OCC, in `tests/test_profile_correspondence.py`:

- `test_reordering_line_creation_keeps_the_start_point` — the same square, lines created from each corner and in reverse, one start point.
- `test_circle_start_and_parametrisation` — `t = 0` is the start, `t = π/2` is `centre + radius · v̂`, and a distractor point created before or after the circle does not move it.
- `test_ellipse_start_is_the_major_axis_end` — `t = 0` and `t = π/2`.
- `test_cycled_square_restarts_and_a_ninety_degree_twist_does_not`.
- `test_half_pitch_stays_and_three_quarter_pitch_restarts` — 45°, 46°, 60°, 67.5°.
- `test_a_tie_inside_the_gate_is_ambiguous_index`.
- `test_the_helper_does_not_import_occ`.
- `test_the_two_caller_signatures` — parameter names `profile`, and `section, reference`; returns `tuple[float, ...]` and `int | None`.
- `test_start_point_is_stable_under_coordinate_noise` — 1e-15 and 1e-12 noise, 200/200, fixed seed, on the diamond, the +X hexagon, the 45° square, and the ellipse.
- `test_candidates_exactly_tol_apart_tie_on_authored_index` — arc length exactly `tol` ties; the lowest authored index wins.
- `test_section_winding_owns_the_reverse` — `[s0] + reversed(rest)`, and `winding is not defined`.

### The law

An interpolating centripetal Catmull–Rom (α = 0.5) through the nodes. Open curves use the reflected phantoms in `spline_polyline`. Closed curves use its periodic wrap. `GeomAPI_Interpolate` is a different curve.

`d_j = τ_{j+1} − τ_j = |P_{j+1} − P_j| ** 0.5`. Neighbours wrap as `spline_polyline`. The tangent at node `k` is

`m_k = (P_k − P_{k−1}) / d_{k−1} − (P_{k+1} − P_{k−1}) / (d_{k−1} + d_k) + (P_{k+1} − P_k) / d_k`

and the Bézier handles of the span are `B1 = P_k + d_k · m_k / 3` and `B2 = P_{k+1} − d_k · m_{k+1} / 3`. `B0 = P_k` and `B3 = P_{k+1}`. The periodic pole list stores `(P_k, B1, B2)`, `3n` poles. These handles match `spline_polyline`. The finite-difference tangent `(P_{k+1} − P_{k−1}) / (d_{k−1} + d_k)` does not, unless the chords are equal (0.184 mm off on an 8-node airfoil; up to 2.27 mm on `blade6`).

Continuity is geometrically G1, parametrically C0 at the nodes (`Continuity()` is C0). The derivative magnitude jumps by the chord-root ratio `d_k / d_{k−1}`. Do not assert C1 or C2. A multiplicity-2 fit is not this unit's curve.

The distinct knots of a closed curve are the `n+1` values `0, 1/n, …, 1`, including 1, each of multiplicity 3, identical for every loft section. Node `k` is at parameter `k/n`. The first knot is 0 at `points[0]`. Knots are dimensionless. Centripetal `τ` sizes the handles only. An open spline in a mixed loop uses the same handles, clamped: end multiplicity 4 (degree+1), pole count `3(n−1)+1`, interior knots at `k/(n−1)` of multiplicity 3.

`evaluate()` for three or more nodes returns that curve at 12 samples per span. A closed curve has `n·12+1` samples and the last sample is `points[0]`. Absolute error against `spline_polyline` is about `1e-17 m`; the test uses atol `1e-12 m`. One or two nodes stay the node list, so `tests/test_sketch_curve_units.py` can still index them. `start_point()` and `end_point()` read `evaluate()`, so a closed curve's end is `points[0]`. Consumers: `kenforma/ui/sketch_preview.py` (the start and end reads) and `kenforma/ui/sketch_overlay.py` (the curve stroke). This unit does not edit `kenforma/ui/`.

The kernel constant `MIN_SPAN_M` is `1e-6`, the same number as `kenforma.ui.sketch_draw.MIN_LENGTH_M`. The kernel does not import `kenforma.ui`.

### Refusals, quoted

Checked before any division. `ZeroDivisionError` is not caught. `evaluate()` of a bad curve with three or more nodes raises, including a sketch that only draws the curve. The `curve_points` constructor does not.

Zero chord, including a closing duplicate:

`Sketch.curve_points '{name}' has a zero-length span between nodes {i} and {j}. Consecutive nodes must be distinct, including the closing span of a closed curve.`

Span shorter than `1e-6 m`. The length is `format(length_m, '.6e')`:

`Sketch.curve_points '{name}' has a span of {length} m between nodes {i} and {j}, shorter than the 1e-6 m minimum.`

Node count. Closed needs 3, open needs 2:

`Sketch.curve_points '{name}' needs at least {need} nodes when closed={True|False}; got {n}.`

Self-intersection. The law is sampled at 64 or more samples per span. Bounding boxes prune pairs. A segment test then runs on the rest. Adjacent samples share a vertex and are not compared, so a crossing of span 0 against the closing span is still seen. The thin trailing edge, in metres,

`[(0.04, 0), (0.020327, 0.000181), (0.020304, 0.000401), (0.013241, 0.000576), (0, 0), (0.01911, -0.000354), (0.027978, -0.000649), (0.017439, -0.000195)]`

has a simple node polygon and a curve that crosses itself. `MakeFace` succeeds, `BRepCheck_Analyzer` says valid, and `ShapeAnalysis_Wire.CheckSelfIntersection` returns false. This check refuses it:

`Sketch.curve_points '{name}' is not a simple curve. A spline profile must not cross itself.`

That is a `ValueError`. Figure-8, bow-tie, three collinear nodes, and a closed two-node curve that reach the exporter still raise `FeatureBuildError` after `BRepCheck_Analyzer` on the face. A closed two-node curve also fails the three-node `ValueError` here, so it does not reach the exporter.

Callable form as the only boundary:

`Part.{method}({arg}=...) got sketch '{sketch}', whose boundary is only curve geometry of form '{form}'. A closed curve_points is a profile. curve_parametric, curve_explicit, and curve_implicit are not. Sample a callable curve into a polyline of chords — examples/starfighter_fuselage.kenforma does that for its ogive nose.`

Open `curve_points` as the only boundary:

`Part.{method}({arg}=...) got sketch '{sketch}', whose only boundary is open curve_points '{curve}'. Pass closed=True, or join the curve ends with lines into one loop.`

A points-form curve beside another closed loop (a polyline, a circle, an ellipse, a second closed points curve, or a closed cycle of `sk.line`). The other loop is never dropped:

A closed `curve_points` profile authors. The exporter builds one periodic B-spline edge. The hold below is lifted in this commit:

`Part.{method}({arg}=...) got sketch '{sketch}', whose boundary is closed curve_points '{curve}'. The exporter does not build a B-spline edge yet, so this feature would name faces the solid will not have. OCC's follow-up PR lands the B-spline exporter and lifts this refusal.`

`_require_profile` calls `walk_closed_spline_loop` on an open spline plus lines. One cycle is a mixed loop and authors: line edges share the spline end vertices. The hold below is lifted in this commit:

`Part.{method}({arg}=...) got sketch '{sketch}', whose boundary joins curve_points '{curve}' with lines into one loop. The exporter does not build a B-spline edge yet, so this feature would name faces the solid will not have. OCC's follow-up PR lands the B-spline exporter and lifts this refusal.`

Anything that is not one cycle within `1e-7` m, including one stray line, is refused:

`Part.{method}({arg}=...) got sketch '{sketch}', which holds open curve_points '{curve}' beside a line that does not close one loop with it within 1e-7 m. An open spline plus a stray line is not a profile.`

The beside-another-loop sentence stays, and now also covers a hole the old guard missed (a slot of lines and arcs, a circle made of arcs, a rounded-rect of lines and arcs). `_require_profile` refuses those before it returns the closed spline or the mixed walk. `_spline_profile_face` raises the same way if any non-construction entity is left unconsumed.

`Part.{method}({arg}=...) got sketch '{sketch}', which holds curve_points '{curve}' beside another closed loop. This build allows one spline loop only and will not drop the other loop. Nesting waits on the loop classifier.`

A leftover stray line or extra open spline is not a closed loop. That sentence is:

`Part.{method}({arg}=...) got sketch '{sketch}', which holds curve_points '{curve}' beside extra profile geometry. This build allows one spline loop only. Remove the extra entities or join them into that loop.`

On the export path the matching loft sentences are `'…' is a profile with a hole…` and `'…' has more than one outer profile…`.

`wrap_section` is T5's and is not on this tree. T5 calls `Part.refuse_spline_on_wrap` before building on-surface edges. A points-form spline raises:

`wrap_section got sketch '{sketch}', which holds curve_points '{curve}'. A wrapped section does not take a curve_points spline until the spline-wrap follow-up.`

A non-points curve still raises `GeometryHashError`:

`{where}: only a points-form curve is hashed. curve '{name}' has form '{form}'.`

Arcs keep the previous arc-only sentence.

### Hash line

`curve|{name}|points|{closed|open}|[({x},{y}),...]`

`x` and `y` are SI metres through `_length_to_si`, authored order, each coordinate `_num` (`format(v, '.12g')`, −0 collapsed). A construction curve emits this line and the existing `construction|` line. `GEOMETRY_HASH_VERSION` stays 1. The 67 `EXAMPLE_HASHES` pins stay byte-identical. The probe's polyline-only extrude stayed `sha256:a5b8d487a510c3a3756968da2e3096899e1c1a12ab0dcdd632cc1f09355ae558`.

### Mixed loop

`walk_closed_spline_loop` (`kenforma/sketch/_spline_loop.py`) is the closed walker. `_chain_mixed_open_edges` only walks an open chain and returns `None` on a closed loop; its grid key is not a `1e-4 mm` test.

Spline endpoints are the canonical vertices. A line end within `1e-7 m` (`1e-4 mm`) is that vertex. `5e-5 mm` (`5e-8 m`) joins. `2e-4 mm` (`2e-7 m`) does not. Line ends join each other only when they are the same point. Joins are G0 corners. The phantom rule makes the end tangent the end chord; on the probe those corners were 2.27° and 16.09°. A loop may hold more than one open spline (suction, pressure, and a trailing-edge line) when they form one cycle.

`_propagation` falls back to a consolidated `lateral` whenever `_curves` is non-empty. For a mixed loop that name spans the spline face plus one face per line. `FeatureEvaluator._solid_volume` still uses default `VolumeProperties`. On the spline wheel that read 15943.59 mm³ against 15892.48 exact. Volume gates use `NurbsConvert` plus eps `1e-9`, not `_solid_volume`.

### Section correspondence

The shared helper above is the seam. `centroid_shift` is the restart band (`π / n`, quarter pitch), not a second 1e-9 rad test. A cycled square restarts. A 90° twist of a 2:1 rectangle stays. A 46° or 60° square twist stays. `section_winding` is the one winding implementation. `cyclic_shift_to_centroid_seam` does not reverse a section.

`CheckCompatibility(False)` stays. Sections are added in `part.loft` argument order. A maker that does not finish still raises `FeatureBuildError`. A section face with more than one wire raises `FeatureBuildError` from `_loft_wire` once that hunk lands: count the wires. A holed spline face is a valid prism; lofting the outer wire alone would fill the hole. The multi-circle refusal stays. Until the classifier accepts a spline, the multi-loop sentence above is the refusal, including a holed section.

`_loft_section_nodes` takes the corresponded polygon or spline branch only when that section holds nothing else buildable. A polyline with a circle hole, a circle with an inner polyline, or a polyline beside a disjoint line triangle goes through `_loft_wire` and keeps main's hole / extra-profile sentences.

Winding compares each section to the previous corresponded section, not the first. A 0/45/90 bend that main builds with plain ThruSections is not `winding is not defined`. The helper is called in SI metres (OCC nodes are mm; divide by 1000).

A corresponded loft with unequal edge counts and at least one spline, including a mixed spline/polygon pair, is refused until T4 vertex correspondence: `mixed spline/polygon lofts need T4 vertex correspondence.` Polygon-to-circle stays on main's ThruSections path.

### The 28-blade wheel

`probe_blades.section` has 28 nodes: 15 per side, leading and trailing edge shared. Not 27.

The wheel is a disk revolve, a 3-section loft, `pattern_circular(28)`, and a `cut_revolve` tip trim.

| Wheel | Faces | Wall | CPU | Volume (exact) |
|---|---|---|---|---|
| Spline sections | 118 | 84.06 s | 82.91 s | 15892.48 mm³ |
| Polyline sections | 874 | 43.30 s | 36.57 s | 15871.68 mm³ |

Fewer faces built slower. There is no speed claim. T1's open-time gate is not helped by the face-count drop, and the polyline wheel is not replaced. T7's under-5 s 28-blade target is not reachable through T3. An OCC-direct fuse of the disk and 28 blades was 42.41 s CPU for splines and 9.60 s for polylines. The tip trim was 2.07 s against 3.86 s.

With the Barry–Goldman handles, the extrude volume gap against a 32-sample polyline is inside relative `1e-3` (about `2.15e-4` to `5.43e-4` on the probed sets). Default `VolumeProperties` still misses that gate by up to about `1e-2`.

### T1

T1 must not assume a C2 periodic spline. The continuity here is `G1, parametric C0`. The Catmull–Rom trailing edge overshoots the trailing-edge point by 0.0004 mm. Metal angles come from a camber-line fit, not from the spline tangent.

## Implementation plan

### Kernel (#2643)

- `kenforma/sketch/profile_correspondence.py`. The one OCC-free helper. `hashing.py` and `step.py` call `deterministic_start_point`, `centroid_shift`, and `section_winding` from this module. T4 does not copy them. This commit adds those calls. `cyclic_shift_to_centroid_seam` is the roll, in this file.
- `kenforma/sketch/_catmull.py`. Handles, knots, samples, span and simplicity checks, the wheel numbers, and the T1 flags. `cyclic_shift_to_centroid_seam` is a thin call into the helper.
- `kenforma/sketch/_spline_loop.py`. `walk_closed_spline_loop`. `_require_profile` calls it.
- `kenforma/sketch/_entities_curve.py`. `evaluate()` samples three or more nodes and validates them.
- `kenforma/part/__init__.py`. `_require_profile` accepts a closed spline and a mixed line-and-spline loop, and refuses an open spline plus a stray line. `refuse_spline_on_wrap` is what T5 calls.
- `kenforma/geometry/hashing.py`. The `curve|...|points|...` line. Version stays 1. Loft features call the shared correspondence helper; `CorrespondenceError` is caught.

### OCC (this commit)

`kenforma/export/step.py` builds the B-spline edge. `#2648` is on `main` `292e5d73`. This unit does not rely on the 3-samples-per-edge crossing test. The spline-face integration restacks on `main`, and onto T5 `#2642` for `_loft_wire`.

T5 builds on-surface `Geom2d` edges and caps with `MakeFace(surface, wire)`. It does not build a closed 3D polygon, and it does call `MakeFace`. The spline branch and the inner-wire refusal sit beside that wrapped branch.

The exporter builds one `Geom_BSplineCurve` edge per points-form curve from the pole list and the `k/n` knots (`periodic_poles` / `periodic_knot_vector` / `bezier_spans`). Poles go through `_project_to_3d`. A closed curve is one periodic edge with a single vertex at `points[0]`. Line edges are built on that edge's end vertex, using `walk_closed_spline_loop`. The face then goes through `BRepCheck_Analyzer`. `_loft` does not rotate or reverse sections; the seam shift has already rewritten the node list. `step.py` maps `CorrespondenceError` to `FeatureBuildError` at the loft build and checks that each loft feature contributed at least one solid. `CheckCompatibility(False)` stays. Sweep stays circle-only.

`_sketch_to_face` takes the curve branch first. A second loop beside a spline is refused at authoring rather than classified. Curves marked construction are not profile edges.

### Tests

- `tests/test_profile_correspondence.py` — the shared helper, plain tier, no OCC, including reordering line creation.
- `tests/test_sketch_spline_law.py` — items A through H, the seam roll, T1, the profile sentences, the wrap sentence, and the exporter-is-wired pin.
- `tests/test_spline_loop_walker.py` — item I.
- `tests/test_profile_must_be_buildable.py` — callable forms keep a full-string refusal; a closed `curve_points` authors; `test_base_behaviour_parity` pins that a closed spline now names faces the same way a polyline does.
- `tests/test_spline_exporter_occ.py` — extrude volume, revolve face count, loft correspondence, `BRepCheck` refusals, `CorrespondenceError` mapping, loft-contributed-solid, circle/ellipse loft pins, mixed plate named faces.

### Out of scope

- `kenforma/ui/` and `kenforma/ui/gl/` (T2).
- The micro-turbojet example (T1). The wheel numbers above are the measurement T1 was pointed at. They are not a speed-up.
- Sweep, loft guides, angled datum planes, and callable curves as solids.
- Shell code (#2637, already on `main`).
- The curve-aware classifier (`#2648`). This commit does not write it and does not call its 3-samples-per-edge crossing test. Restack on `main` (`#2648` is on `main` `292e5d73`).

### Other units

T3 does not wait on T1 or T2. `hashing.py` and `step.py` both call `deterministic_start_point`, `centroid_shift`, and `section_winding` from `kenforma/sketch/profile_correspondence.py`. T4 does not copy them. A tie is `CorrespondenceError('ambiguous index')`; `step.py` maps that to `FeatureBuildError` at the loft build. This commit lands the B-spline exporter, lifts the two authoring refusals, and checks that each loft feature contributed at least one solid. T5 `#2642` must call `refuse_spline_on_wrap` after this merges. Merge is Lead's.
