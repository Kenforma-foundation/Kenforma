# TJ-T5: angled datum planes and wrapped cylindrical / conical sections

Status: Phase 1 spec, fifth fold. No behaviour in this commit. Base: `main` `f0789307`. Kernel's phase-1 GO is issuecomment-5847747059 (APPROVE at `134afffb`). This revision folds OCC review 5326516893 (REQUEST CHANGES at `c9fdab67`). Code waits until OCC approves this text. Merge only by Lead.

This revision keeps OCC review 5326283474 (at `09180dce`), Kernel review 5847260846 (REQUEST CHANGES at `09180dce`), Kernel review 5847353767 (REQUEST CHANGES at `ae22f3dd`), OCC review 5326343379 (REQUEST CHANGES at `ae22f3dd`), and Kernel's four phase-2 conditions from 5847747059. Line citations were rechecked on `f0789307` (`kenforma/export/step.py` only, from #2637). There is no `kenforma/sketch/` hunk. Phase 2 seats are in **Seat split** below.

## Fold

| Item | Where it changed |
|---|---|
| OCC B1: uncapped `ThruSections(isSolid=True)` fails `BRepCheck`. Cap choice settled by Kernel K1: cylinder/cone caps (`MakeFace` on the surface), not filled patches | Items 8 and 10; OCC hunks |
| OCC B2: chord vs arc. Edges lie on the surface; gate edge midpoints and edge length | Items 5, 6, and 10 |
| OCC N1: direction string `-Y` (`+X` dots to `0.49999999999999994`) | Item 9 |
| OCC N2: start vertex and winding under `CheckCompatibility(False)` | Item 8 |
| OCC N3: T5 lands before T3 #2643; T3 rebases onto T5 | Form; Dependencies |
| OCC N4: ruled and smooth wrapped lofts both take the cap sew and `BRepCheck` | Items 8 and 10 |
| Kernel K1: construction C, analytic volume, non-planar fixture, `MakeFace(wire, True)` fails. Filled caps are ~10× slower and miss T7 | Items 8, 10, and 12; OCC hunks |
| Kernel K2: on-surface edge length (P10, P11); cone chart is `θ = s/r(z)`, not `s/r_ref` | Items 5 and 6 |
| Kernel K3: exact right-handed tangent frame. Do not call `axes_for_normal` | Item 3 |
| Kernel K4: degeneracy tolerances and the `\|a·X\| > 0.9` band for `u0` | Items 1 and 2 |
| Kernel K5: snap near-zero hash components; same snapped frame hashes equal; no `GEOMETRY_HASH_VERSION` bump; `first_hour` and `lifting_eye` stay | Item 4 |
| Kernel K6: `_extrude_axial_span`, `feature_extent`, `_xy_cap_host` read the frame or refuse. Do not make `sketch_plane_name` return `None` | Item 4; Kernel hunks |
| Kernel K7: full refusal sentences, raised in `Part`, including the cut variants. `step.py` is the backstop | Item 8 |
| Kernel K8: name `-Y` and the prism vector `+normal` | Item 9 |
| Kernel K9: vertex-count and winding errors. Main has no such check today | Item 8 |
| Kernel K10: closed polylines only in this unit; `wrap_section` and its hash are section-type agnostic. Return value, feature kind, and hash defined. Code `profile_kind` | Form; items 5 and 8 |
| Kernel K11: cone apex mm → m, signed `half_angle`, what `radius=` and a disagreeing `axis=` mean | Items 6 and 7 |
| Kernel K12: T7 budget (0.73 s × 28, not 7.21 s). `guides=` on a wrapped loft is refused | Items 8 and 10; Dependencies |
| Kernel nit: drop `kenforma/sketch/` from the owning-seat line; no sketch hunk | Status; Seat split |
| Kernel nit: write the `+X` zero frame (`ax_x=+Y`, `ax_y=+X`, `n=−Z`) | Item 1 |
| Kernel nit: a named-edge axis uses `EdgeFrame.direction` as the angle's sense | Item 1 |
| Kernel nit: datum-plane names and `wrap_section` names share one namespace | Items 1 and 5 |
| Kernel nit: the wrapped-section notice also fires for a mixed planar/wrapped loft | Item 12 |
| Kernel 5847353767 item 1: snap `\|offset\| < 1e-12` m to 0. The R9 pair hashes equal | Item 4 |
| Kernel 5847353767 item 2: `_world_box` sign follows the `_prism_sign` dot rule, not a leading `-` | Item 4; Kernel hunks |
| Kernel 5847353767 item 3: constant-`s` cone edge is the chart curve, length `30.529180` mm, not the generator | Item 6 |
| Kernel 5847353767 item 4: `BRepLib.BuildCurves3d(edge, 1e-7)` so the `1e-6` mm midpoint gate holds | Item 10; OCC hunks |
| Kernel 5847353767 item 5: winding is the world Newell sign. Count and winding apply only when a section is wrapped | Item 8 |
| Kernel 5847353767 item 6: refusal sentences open with `'`. Codes live on `WrapLoftError` in `geometry/wrap_sketch.py` | Item 8; Kernel hunks |
| OCC 5326343379: every cone edge with `Δz ≠ 0` is a chart B-spline (within `3.75e-8` mm) plus the midpoint chart gate. Cone house pins `6999.9324` | Items 6 and 10 |
| OCC 5326343379: `BuildCurves3d` tolerance `1e-7` (agrees with Kernel item 4) | Item 10; OCC hunks |
| OCC nit: sewing tolerance `BRepBuilderAPI_Sewing(1e-6)` | Item 8 |
| OCC nit: `±1` mm³ only for the smooth three-station house. A ruled loft pins `6997.8845` | Item 10 |
| OCC nit: the mixed loft's planar end is the plane `x = 40` mm | Item 10 |
| OCC nit: one winding convention, world space (Kernel item 5) | Item 8 |
| T1 review: wrapped sections are T5's on-cylinder edge-and-cap closure. T1 stays planar. Merge order is T2, then T5, then T3, then T1 | Form |
| Kernel 5847747059 (a): the `_world_box` line names `tests/test_datum_planes.py` | Item 4 |
| Kernel 5847747059 (b): the `3.75e-8` mm fidelity and the chart-midpoint gate are in `tests/test_datum_planes_occ.py`. The plain file keeps the chart length | Item 6; Tests |
| Kernel 5847747059 (c): the cone pcurve is `Geom2dAPI_Interpolate` at the segment parameter, 33 samples. OCC's default parameterisation misses the `1e-6` mm gate. 17 samples clear `3.75e-8` mm by only 5% | Item 6; OCC hunks |
| Kernel 5847747059 (d): `step.py` imports `WrapLoftError` inside the functions that raise it | OCC hunks |
| Kernel nit: `_loft` is `step.py:3973` | What already ships |
| OCC 5326516893: the `3.75e-8` mm gate is pcurve fidelity through the cone surface, on both the constant-`s` edge and the mixed edge. It is not the built 3D curve (`7.01e-8` mm on the mixed edge) | Item 6; Tests |
| OCC nit: mixed-house volume `6985.8254` mm³ within `0.001` mm³ (measured `6985.8255025`) | Item 10 |
| OCC nit: `+174.798` is the Newell figure at r = 60 mm | Item 8 |
| OCC nit: an angled-datum sweep reaches `MakePipeShell` with `with_correction=True`. At 30° off the spine, True is `6168.5028` mm³ and False is `5342.0801` mm³ | Item 4; Tests |
| OCC nit: tangents passed to `Geom2dAPI_Interpolate` use `Scale=False`. The import cycle is `step` → `wrap_sketch` → `step` directly | Item 6; Item 8 |

## What already ships

A sketch sits on a `ReferencePlane` (`kenforma/part/__init__.py:159-190`): a `SketchPlane` of `XY` / `XZ` / `YZ` (`kenforma/sketch/_base.py:24-28`), a scalar offset along that plane's normal, and an optional placed `SketchPlaneFrame`. The three constructors are:

- The principal planes, built in `_init_reference_geometry` (`part/__init__.py:583-596`), plus `part.axis.X` / `Y` / `Z`.
- `Part.offset_plane` (`:3007-3034`): same enum, new offset, optional `flip`. Not a feature-tree row.
- `Part.plane_from_face` (`:3036-3113`): a named **planar** face. A cylinder raises `FeatureBuildError` (`:3080-3086`).

`Part.sketch` (`:1740-1757`) documents only those three. The STEP comment at `kenforma/export/step.py:857-861` is the same map. `_project_to_3d` (`step.py:3015-3056`) and `_plane_normal` (`:3059-3075`) already apply a placed frame. An extrude on that frame is a prism along the frame normal. `_prism_sign` (`step.py:3413-3440`) follows a direction string whose dot with the normal exceeds 0.5; anything else warns and uses +normal.

`_loft_wire` (`step.py:3900-3935`) builds a **planar** face and takes its outer wire. `_loft` (`step.py:3973-4050`) uses `ThruSections(isSolid=True)` and treats `IsDone` as success. `CheckCompatibility(False)` is at `step.py:4026`. `Part.loft` (`part/__init__.py:2742-2815`) does not check vertex count, start vertex, or winding. The refusal house style, a message that opens with a single quote, is `step.py:3991`.

Kernel P12, on that path, for a wrapped `(s, z)` rectangle `s ∈ [−5, 5]` mm, `z ∈ [0, 20]` mm at r = 40 / 60 / 80 mm (analytic volume `10 · 20 · 40 = 8000` mm³): four vertices are coplanar, 6 faces, valid, volume 8020.623 mm³. The same rectangle with 10, 34, or 130 vertices is non-planar, comes back with lateral faces only, fails `BRepCheck`, and reports about 5341 mm³. The same invalid result is on pythonocc 7.9.0. OCC review 5326283474 saw the same failure mode on a hexagon at r = 50 / 60 / 70 mm (IsDone, 6 faces, no caps). A symmetric four-vertex wrapped rectangle hides it.

`axes_for_normal` (`kenforma/geometry/sketch_frame.py:269-295`) snaps to a canonical plane within `ALIGN_DEG` (5°) and, for tangents along ±Y, returns XZ's left-handed frame (`(ax_x × ax_y) · n = −1`). `sketch_frame_for_node` (`:464-488`) calls `sketch_plane_frame` when `sketch_plane_name` is not `None`, and otherwise falls back to the sketch's own `_plane`.

Three kernel readers trust that plane label. On a 30° plane that still carries a dummy XY enum they return an XY answer (Kernel P9):

- `_extrude_axial_span` (`kenforma/geometry/_propagation.py:2283-2316`) returned `('XY', -0.02, 0.0)`. It feeds consumed-face retirement (`_propagation.py:2506-2582` and `:4044-4061`, `rounding_select.py:324`).
- `feature_extent` (`kenforma/geometry/rounding_reach.py:165-244`) returned the historical XY box `(0,0,0)–(10,10,20)` mm. The true AABB for `direction='-Y'` is `(0, −17.3205, 0)–(18.6603, 5, 10)` mm, so the XY box is not an over-approximation. `_world_box` (`rounding_reach.py:85-106`) flips the axis whenever the direction string starts with `-`. On this 30° frame that yields `(−10, 0, 0)–(8.6603, 22.3205, 10)` mm for `'-Y'`, the wrong side. The same function with `'+Y'` yields the target box. `_prism_sign` builds the prism along +normal (the dot with `-Y` is `0.866`).
- `_xy_cap_host` (`rounding_reach.py:247-267`) returned `True`.

`FaceFrame` (`kenforma/geometry/face_frame.py:58-87`) is a plane or a cylinder. A cone from `expected_attrs` (`kenforma/drawing/binding/expected.py:2855-2858`) carries `apex` in millimetres, `axis`, and a signed `half_angle` (positive when the radius grows along `+axis`, the same sign as `gp_Cone.SemiAngle`). `named_face_frame` returns `None` for a cone (`face_frame.py:168-171`).

The geometry hash writes a `ReferencePlane` as `plane:{enum}@{offset}` and ignores `.frame` (`kenforma/geometry/hashing.py:283-286`). `_num` (`:148-164`) prints 12 significant digits. It turns `0.1+0.2` into `0.3` and does not turn `6.123233995736766e-17` into `0`. `tests/test_geometry_hash.py` pins `first_hour` `37790e53…3b01` and `lifting_eye` `1b6ad8fc…97ed0`. Both use `plane_from_face`. Appending the frame only when `placement` is set leaves both pins unchanged (Kernel P6). Appending whenever `.frame` is set moves both. `_sketch_entities` (`hashing.py:217-249`) writes entity lines and raises `GeometryHashError` on curves rather than omitting them. `_value` raises `GeometryHashError` on a type it does not know (`:297-301`).

The viewport draws only the three principal planes (`kenforma/ui/sketch_overlay.py:464-515`). The feature tree lists only those three (`kenforma/ui/feature_tree.py:1040-1046`). The SDF extrude emitter trusts the `SketchPlane` enum (`kenforma/ui/gl/compiler.py:2509-2523`). `_emit_loft` (`:1483-1508`) draws only a two-section XY loft of circles or axis-aligned rectangles. There is no datum-plane palette row.

## Form

**Wrapped sketch**, not sketch-on-face. Turbine and NGV stations include hub − bury and tip + overshoot, which are not an existing face.

**Scope.** This unit lofts closed polylines only: one closed polyline, or one closed line loop. Base is `main` `f0789307`. It does not stack on T3 (`cursor/tj-t3-spline-profiles`, PR #2643). Spline-edged wrapped sections are a follow-up after T3 lands.

**`wrap_section` and its hash are section-type agnostic.** It maps sketch points and curve samples through the chart. It does not take a polyline, it does not store a section-type tag, and the hash does not contain a wrapped-point list or any polyline-specific field. The T3 follow-up adds curve kinds with no API break and no `GEOMETRY_HASH_VERSION` bump. A polyline wrap's hash does not move when that follow-up lands.

**Merge order.** T2, then T5, then T3, then T1. T5's place is the on-cylinder edge-and-cap closure: surface edges, and caps by `MakeFace` on the cylinder or cone. Wrapped sections belong to that closure. T1 stays planar and does not take a wrapped section. T2 (`cursor/tj-t2-loft-viewport`) lands first; it must not project a wrapped section through `_sketch_plane_of`. T3 #2643 rebases onto T5, because both add a branch to `_loft_wire`. T5's branch is the on-surface wire and the cylinder/cone cap sew. T3's branch is the spline edge. This unit does not edit the T2 or T3 branches.

## Seat split

Phase 2, by directory:

| Seat | Paths |
|---|---|
| Kernel | `kenforma/geometry/`, `kenforma/part/` |
| OCC | `kenforma/export/step.py` only, the hunks named below |
| UI | `kenforma/ui/primary_chrome.py`, `kenforma/ui/datum_plane_emit.py`, `kenforma/ui/command_palette.py`, `kenforma/ui/feature_tree.py`, `kenforma/ui/sketch_overlay.py` |
| GPU | `kenforma/ui/gl/compiler.py` |

No hunk under `kenforma/sketch/`. No edit on `cursor/tj-t2-loft-viewport` or `cursor/tj-t3-spline-profiles`.

## Row closes when

1. **Plane through an axis.** `part.plane_through_axis(axis, angle, *, name, origin=None)` returns a `ReferencePlane` with `placement='through_axis'`. `axis` is `part.axis.X`, `Y`, or `Z`, or a straight named edge. `angle` is an angle Quantity, right-handed about the axis. Bare numbers raise `TypeError`. The frame is right-handed (`ax_x × ax_y == normal`, determinant `+1`), `ax_y` is the unit axis, and the origin lies on the axis.
   - Zero about `+Z`: origin `(0,0,0)`, `ax_x = +X`, `ax_y = +Z`, `normal = (0, −1, 0)`.
   - Zero about `+X`: `ax_x = +Y`, `ax_y = +X`, `normal = (0, 0, −1)`.
   - A named edge uses `EdgeFrame.direction` as `ax_y`. Positive angle is right-handed about that direction, not about the opposite traversal.
   - `u0` uses a band, not a vanishing test. Let `a` be the unit axis. If `|a · X| > 0.9`, `u0` is world `+Y` projected perpendicular to `a`. Otherwise `u0` is world `+X` projected perpendicular to `a`. `v0 = a × u0`. `ax_x = cos θ · u0 + sin θ · v0`, `ax_y = a`, `normal = ax_x × ax_y`. Axis `(1, +1e-13, 0)` and axis `(1, −1e-13, 0)` at `θ = 0` share one normal. An axis with `|a · X| = 0.89` still uses the `+X` projection.
   - `zero_axis`: the direction length is `< 1e-15`, or a named edge whose frame is not a line. A circular edge is `not_a_line`.
   - Default origin is the world origin when it lies on the axis within `1e-9` m, otherwise the closest point of the axis to the world origin (a named edge uses the edge start). `origin=` more than `1e-9` m off the axis raises `point_off_axis`.
   - Names share one namespace with wrapped-section names, feature names, and the reserved names `XY_plane`, `XZ_plane`, `YZ_plane`. A collision raises `PlaneConstructionError` with `code` `duplicate_name`.
   - Proved by `tests/test_datum_planes.py`: the `+Z` zero frame, the `+Z` frame at 30°, the `+X` zero frame written above, the near-X pair, and each named error including a direction of length `0`.

2. **Plane through three points.** `part.plane_through_points(p1, p2, p3, *, name)` sets `placement='through_points'`. Origin is `p1`, `ax_x` is the unit vector along `p2 − p1`, `normal` is the unit vector along `ax_x × (p3 − p1)`, `ax_y = normal × ax_x`.
   - `coincident_points` when any pair is closer than `1e-9` m. The test pair separated by `5e-10` m raises. A pair separated by `1e-8` m does not, when the third point is not collinear.
   - `collinear_points` when `|(p2−p1) × (p3−p1)| < 1e-9 · |p2−p1| · |p3−p1|`. The test triple `(0,0,0), (1,0,0), (2, 1e-15, 0)` raises. `(0,0,0), (1,0,0), (1,1,0)` does not.
   - Proved by `tests/test_datum_planes.py`.

3. **Plane normal to a curve.** `part.plane_normal_to_curve(curve, at, *, name)` sets `placement='normal_to_curve'`. `curve` is a sketch line, polyline, or arc. `normal` is the unit tangent exactly (the angle between the stored normal and the tangent is `0` within `1e-12`). The basis is the non-canonical branch, always, with no 5° snap and no canonical normal substituted:

   `hint = (0,0,1)` when `|n · Z| ≤ 0.9`, else `(1,0,0)`. `ax_x = normalize(hint × n)`. `ax_y = normalize(n × ax_x)`.

   `(ax_x × ax_y) · n = +1`. This does not call `axes_for_normal`. A tangent 3° off `+X` keeps that tangent: the stored normal is not `+X`. A tangent along `+Y` is `normal = (0,1,0)`, `ax_x = (−1,0,0)`, `ax_y = (0,0,1)`. A tangent along `−Y` is `normal = (0,−1,0)`, `ax_x = (1,0,0)`, `ax_y = (0,0,1)`. Both are right-handed.
   - On a line, the tangent is the line's direction, constant.
   - On a polyline, `t ∈ [0, 1]` is arc length. The tangent on an open segment is that segment's direction. At a vertex that is not the end of an open polyline, including `t = 0`, the tangent is the outgoing segment. At `t = 1` on an open polyline, the tangent is the incoming segment. A closed polyline treats `t = 0` and `t = 1` as the same vertex (start and end coincide); the tangent there is the first segment of non-zero length. A zero-length segment is skipped. If every segment has length `< 1e-15` m, the error is `zero_tangent`.
   - On an arc, increasing parameter follows the arc's stored sweep. The tangent is the circle tangent in that sense, lifted through the sketch frame.
   - `at` as a point uses the nearest point on the curve. Farther than `1e-9` m raises `point_off_curve`. `t` outside `[0, 1]` raises `parameter_out_of_range`. Any other curve kind raises `curve_kind`.
   - Proved by `tests/test_datum_planes.py`: an XY line at `t = 0.5` (normal equals the line, origin is the midpoint), a tangent 3° off `+X`, and tangents `+Y` and `−Y`.

4. **Each angled plane is a sketch plane.** `@part.sketch` accepts it. Extrude, loft, cut extrude, and revolve of a planar profile use the existing frame path in `_project_to_3d` / `_plane_normal`. A sweep of a planar profile drawn on an angled datum does reach `MakePipeShell`: `_sweep_along_spine` (`step.py:3805`) calls `Add(wire, False, True)` at `step.py:3924`, so `with_contact=False` and `with_correction=True`. This unit names `with_correction=True` for that caller. A Ø10 circle on a plane 30° off the spine measures `6168.5028` mm³ with the flag and `5342.0801` mm³ without it. The second solid is the section squashed by cos 30°. On this planar spine, contact only moves the tube along the binormal, so volume does not tell contact on from off. The start-cap centroid is `(50, 0, 0)` within `1e-6` mm. That pair, and the centroid, are pinned in `tests/test_datum_planes_occ.py`. A wrapped section does not reach `MakePipeShell`; a wrapped loft stays on `ThruSections`. The tagged plane still carries a `SketchPlane` enum: the canonical name when the normal lies within 5° of that plane's normal, otherwise the dummy `XY`. `offset` is `origin · normal` in metres. `sketch_plane_name` keeps returning that enum. It does not return `None` for a tagged plane, because `sketch_frame_for_node` would then ignore `plane_obj` and read the sketch's `_plane`.
   - **Hash.** The frame is appended only when `placement` is set. Untagged planes stay `plane:{enum}@{offset}`, so `first_hour` and `lifting_eye` do not move. There is no `GEOMETRY_HASH_VERSION` bump. Before `_num`, snap an axis component with `|c| < 1e-12` to `0`, an origin component with `|c| < 1e-12` m to `0`, and the plane offset (`origin · normal`) with `|offset| < 1e-12` m to `0`. The text is `plane:{enum}@{offset}|o={ox},{oy},{oz}|x={xx},{xy},{xz}|y={yx},{yy},{yz}|n={nx},{ny},{nz}` with each component through `_num`. The placement-tag string and the constructor inputs (axis, angle, points) are not in the text. The same snapped frame from `through_axis` and from `through_points` hashes equal. `through_axis(Z, 90°)` snaps `cos 90° = 6.123233995736766e-17` to `0` and matches `through_points((0,0,0), (0,1,0), (0,0,1))`, both `plane:YZ@0|o=0,0,0|x=0,1,0|y=0,0,1|n=1,0,0`. The equal-hash test also includes a plane that contains the world origin and whose frame origin is not the world origin: an edge starting at `(0.1, 0.1, 0)` along `+Z` at 45°, against `through_points((0.1, 0.1, 0), (0.2, 0.2, 0), (0.1, 0.1, 1))`. Without the offset snap those texts are `plane:XY@-9.47634626984e-18` and `plane:XY@4.40144153798e-18`. After the snap both offsets are `0` and the hashes are equal. Proved by `tests/test_datum_planes.py`.
   - **Enum readers, when `placement` is set.** `_extrude_axial_span` returns `None` (it does not report `'XY'`). `feature_extent` uses the frame box through `_world_box` (`rounding_reach.py:85-106`), not the historical XY box. For a tagged plane the extrude-axis sign follows `_prism_sign`'s dot rule: `+normal` when the direction's dot with the normal is `> 0.5`, `−normal` when it is `< −0.5`, and `+normal` otherwise. It does not follow a leading `-`. `_xy_cap_host` returns `False`. Proved on the 30° block: sketch square `(0,0)`, `(10 mm, 0)`, `(10 mm, 10 mm)`, `(0, 10 mm)`, `direction='-Y'`, depth 20 mm. The normal is `(0.5, −0.8660254037844387, 0)`. The dot with `-Y` is `0.866`, so the prism runs along `+normal`, and `feature_extent` matches `(0, −17.3205, 0)–(18.6603, 5, 10)` mm within `0.01` mm. It is not `(0,0,0)–(10,10,20)` mm. It is not the leading-`-` box `(−10, 0, 0)–(8.6603, 22.3205, 10)` mm, which is what main's `_world_box` returns for this `'-Y'` today (`'+Y'` on that code is the target box). The Kernel hunk in `rounding_reach.py` names `_world_box`. Proved by `tests/test_datum_planes.py`.

5. **Wrapped cylinder.** `part.wrap_section(sketch, *, radius, axis=part.axis.Z, origin=None, carrier=None, name)` returns a `WrappedSection` and registers a `FeatureNode` of kind `wrapped_section`. The arguments are the sketch and the placement. There is no section-type argument.
   - **Chart.** `(s, z)` are metres, `s` arc length along the parallel, `z` axial. With the angle-0 basis `(u0, v0, a)` from item 1, `point = origin + r (cos(s/r) u0 + sin(s/r) v0) + z a`. About `+Z` that is `(r cos(s/r), r sin(s/r), z)`. The map takes point samples and curve samples. It does not know which sketch entity produced them.
   - **Edges on the cylinder.** Each segment is a 2D line on `Geom_CylindricalSurface` in the `(θ, z)` chart, `θ = s / r`. That is an arc, a generator, or a helix. The built edge is that curve. The plain test measures its length. A constant-`z` edge has length `|Δs|`. A constant-`s` edge has length `|Δz|`. A helix has length `hypot(Δs, Δz)`. The parameter midpoint lies at radius `r`. At `r = 50` mm and `Δs = 20` mm the chord is `19.866933` mm and the chord midpoint is `0.996671` mm inside the cylinder. That chord is not the edge.
   - **Return, registration, hash.** `WrappedSection` holds `name`, `sketch_name`, `surface` (`cylinder` or `cone`), `radius` (metres), `half_angle` (`None` on a cylinder), `axis`, `origin`, and `carrier` (`None` when absent). The feature params are those plain fields plus `sketch` set to the source sketch name. They do not contain a point list. `sketch` stays a reference key, so the hash folds the source sketch's own feature digest, whose entity lines are `_sketch_entities`. `_value`, if it is handed a `WrappedSection`, writes those same placement fields and no points, and does not raise `GeometryHashError`. There is no `section_type` key, no wrapped-point list, and no schema version. Names use the namespace in item 1; a collision raises `WrapSketchError` with `code` `duplicate_name`.
   - `r <= 0` raises `WrapSketchError` with `code` `non_positive_radius`. `radius` is a length Quantity. Proved by `tests/test_wrap_sketch.py`.

6. **Wrapped cone.** The same `wrap_section` and the same `(s, z)` chart. `α` is the signed half-angle: positive when the radius grows along `+axis`. `r(z) = r_ref + z tan α`. `θ = s / r(z)`. It is not `s / r_ref`. A constant-`z` edge is a circular arc of length `|Δs|` at radius `r(z)`; its midpoint is at `r(z)`. Pins at `r_ref = 50` mm, `α = +10°`, `Δs = 20` mm, `z = 10` mm: `r = 51.763270` mm, arc length `20.000000` mm, and the chord (which is not the edge) would be `19.875828` mm. Using `θ = s / r_ref` at that station would make the arc `20.705308` mm, which is the wrong chart.

   Every cone edge with `Δz ≠ 0`, constant-`s` and mixed, is the chart image of the sketch segment as a B-spline pcurve on `Geom_ConicalSurface`. It is not a generator. It is not a straight line in `(u, v)`.

   The build is `Geom2dAPI_Interpolate` of 33 chart samples. The interpolation parameter is each segment's own parameter `t`. It is not OCC's default parameterisation. The call is `Geom2dAPI_Interpolate(points, parameters, False, 1e-9)`. `Load(parameters)` is not an overload. If tangents are ever passed, `Load` uses `Scale=False`. `Scale=True` rescales them against the `t` parameterisation: at 33 samples the constant-`s` parameter-to-point error is `6.2e-6` mm and the `3.75e-8` mm budget fails at `8.95e-8` mm.

   The `3.75e-8` mm gate is pcurve fidelity evaluated through the cone surface. With `S` the cone and `c2` the pcurve, it is `max_t |S(c2(t)) − chart(t)| ≤ 3.75e-8` mm, on both the constant-`s` edge and the mixed edge. It is not the built 3D curve after `BuildCurves3d`. That curve sits at `7.01e-8` mm on the mixed edge at 17, 33, and 65 samples, outside `3.75e-8` mm at every sample count. A check of the built 3D curve, if one is added, uses the `BuildCurves3d` tolerance `1e-7`, not `3.75e-8`.

   `Geom2dAPI_Interpolate` with its default parameters misses the chart midpoint by `1.191e-6` mm on the constant-`s` edge and `1.027e-5` mm on the mixed edge, so the `1e-6` mm gate fails. `Geom2dAPI_PointsToBSpline` defaults miss the chart by `2.39e-5` to `2.43e-5` mm. Seventeen samples, interpolated at `t`, clear the pcurve gate by only 5% (measured `3.549e-8` mm). On the built 3D curve those 17 samples are `5.728e-8` mm, so the 5% margin is a pcurve figure. This unit uses 33 samples. OCC measured the pcurve at `2.082e-9` mm (constant-`s`) and `2.017e-11` mm (mixed). The pcurve parameter midpoint misses by `0` and `3.6e-15` mm. On the built edge it misses by `1.481e-8` mm and `7.616e-12` mm, inside `1e-6` mm. `BuildCurves3d(edge, 1e-7)` worst sample on the cylinder roof helices is `2.329e-8` mm. The default tolerance puts those helices `7.5e-6` mm off.

   A constant-`s` edge twists, because `θ = s / r(z)`. From `s = 20` mm, `z = 0` to `z = 30` mm, `θ` moves from `0.400000` rad to `0.361730` rad. The curve length is `30.529180` mm. `|Δz| / cos α = 30.462798` mm is the generator length and is off by `0.0664` mm; that pin is dropped. A literal generator at `θ = 0.4` puts the top vertex `2.1` mm off in `s` (`0.4 · r(30) − 20`). A straight `(u, v)` line between the chart endpoints has length `30.529404` mm and a midpoint at `s = 20.050610` mm, `5.06e-2` mm off the chart. The plain test pins the chart length `30.529180` mm. The `3.75e-8` mm gate on this edge is the pcurve fidelity above (`2.082e-9` mm at 33 samples).

   A mixed edge `(5, 15) → (0, 20)` mm has chart length `7.155114` mm. The same pcurve gate applies: `2.017e-11` mm at 33 samples, inside `3.75e-8` mm. The built 3D curve after `BuildCurves3d(edge, 1e-7)` is `7.01e-8` mm off the chart, so `2.08e-8` mm is not this edge's figure. A straight `(u, v)` line on the same edge is `1.48e-2` mm off the chart. The cone chart is not isometric, so a mixed edge is not gated on `hypot(Δs, Δz)`.

   "Within `1e-9` m of the cone" passes every on-surface curve, including the straight `(u, v)` line, so it is not the gate. The midpoint gate is separate from the `3.75e-8` mm pcurve gate: the edge midpoint's `(s, z)` equals the chart midpoint within `1e-6` mm, on the pcurve or on the built edge.

   `r(z) <= 0` at a vertex raises `cone_radius_collapsed`. `tests/test_wrap_sketch.py` is plain tier. It pins the chart lengths (`30.529180` mm and `7.155114` mm) and the other pins in this item, and it does not build an OCC pcurve. `tests/test_datum_planes_occ.py` measures the `3.75e-8` mm gate as pcurve fidelity through the cone surface, on both edges. It does not apply `3.75e-8` mm to the built 3D curve. The cone house volume is in that same file (item 10).

7. **Carrier face.** `carrier` may be a named cylindrical face (`FaceFrame`: axis, point, radius, metres) or a named conical face. The cone reader uses `expected_attrs` and converts `apex` from millimetres to metres the way `face_frame` converts cylinder points. It does not widen `FaceFrame`. `half_angle` keeps its sign. `z` is measured along that axis.
   - An explicit `radius=` is `r_ref` at `origin`. `α` and the axis come from the carrier. The section need not use the face's own radius, so a buried or overshot station still wraps.
   - An explicit `axis=` must match the carrier axis in direction and sense: `1 − a · a_carrier > 1e-9` raises `WrapSketchError` with `code` `axis_disagrees`. Anti-parallel refuses. Omitted, the carrier axis wins.
   - Omitted `radius` on a cone: `r_ref = ((origin − apex) · axis) tan α` at the origin (default origin: the world origin projected onto the axis). `r_ref <= 0` raises `cone_radius_collapsed`.
   - Any other face kind raises `carrier_kind`. Proved by `tests/test_wrap_sketch.py` for a predicted cylinder frame and the cone apex conversion, and by the occ test for a real revolved cylinder. The carrier id is the hash field `carrier`. The face kind is not a second key; `surface` is `cylinder` or `cone`.

8. **Loft.** `Part.loft` accepts a `WrappedSection` or its feature name beside planar sketches. This unit's builder accepts one closed polyline or one closed line loop. Anything else on a wrapped section raises `WrapLoftError` with `code` `profile_kind` and this sentence (the message opens with a single quote):

   ```
   '{feature}': sketch '{name}' is a wrapped section whose profile is not a closed polyline or a closed line loop.
   ```

   A curve-only sketch still fails `_require_profile` first. `profile_kind` is the code T3 narrows; T3 does not rename it and does not add a wrap argument. `wrap_section` itself does not refuse a curve.
   - **Where the codes live.** `FeatureBuildError` (`kenforma/export/step.py:357`, OCC seat) is a `RuntimeError` and has no `code` attribute. This unit does not add `code` to that class. `profile_kind`, `vertex_count`, and `winding` live on `WrapLoftError`, a Kernel subclass of `FeatureBuildError` defined in `kenforma/geometry/wrap_sketch.py`. `Part` raises `WrapLoftError`. The `step.py` backstop raises the same class. `step.py` imports `WrapLoftError` inside the functions that raise it, the local-import pattern at `part/__init__.py:3058`. A top-level import cycles directly, `step` → `wrap_sketch` → `step`, because `wrap_sketch` imports `FeatureBuildError` from `step` in order to subclass it. `kenforma/geometry/format_spec.py:24` imports `step` and does not close that cycle. That local import is the OCC hunk, not a change to `FeatureBuildError`.
   - **Refusals, raised in `Part` before any OCC call**, and repeated as a backstop in `step.py` if a wrapped section reaches the builder. The sentence opens with a single quote:

   ```
   '{feature}': sketch '{name}' is a wrapped section; {verb} needs a planar profile. Loft wrapped sections instead.
   ```

   `{verb}` is `extrude`, `cut_extrude`, `revolve`, `cut_revolve`, `sweep`, or `cut_sweep`. Proved in `tests/test_wrap_sketch.py` by calling those `Part` methods and matching the full sentence, including the opening quote. The `step.py` backstop is the occ tier.
   - **`guides=`.** A loft that contains a wrapped section and a non-empty `guides=` raises `WrapLoftError` in `Part.loft`. The sentence opens with a single quote:

   ```
   '{feature}': a wrapped section does not take guides= in this unit. Remove guides= from '{feature}'.
   ```

   T4 owns guides. This unit does not attach them. This sentence has no `code`.
   - **Vertices and winding, only when the loft contains a wrapped section.** A planar-only loft is not checked and stays on today's `ThruSections(isSolid=True)` path. Main does not check vertex count today. Where the check applies, every section, planar or wrapped, has the same vertex count. The start vertex is index 0: the author's first polyline point, or the first point `_chain_lines_into_closed_loop` returns. The builder does not rotate or reverse (that is T4). A count mismatch raises `WrapLoftError` with `code` `vertex_count` and this sentence (it opens with a single quote):

   ```
   '{feature}': loft sections have {n0} and {n1} vertices ('{name0}', '{name1}'). Every section needs the same count, the same start vertex, and the same winding.
   ```

   Winding is in world space. It is the sign of each section's world Newell vector dotted with its neighbour's world Newell vector, or with the centroid-to-centroid direction (the loft direction). It is not the sign of the raw sketch area. XZ is left-handed (`sketch_frame.py:36`; the XZ axes are `:81`): `(ax_x × ax_y) · n = −1`. The same house has UV area `+175` everywhere, and equal sketch signs are opposite world windings. Wrapped at `θ = 90°` and r = 60 mm, Newell · `(+Y)` is `+174.798`. That figure is the r = 60 mm station (`174.545` at r = 40 mm, `174.886` at r = 80 mm). The same house on `XZ_plane` at offset 40 mm has Newell · `(+Y)` of `−175.000`. A planar section's world Newell is taken along the loft direction. Opposite world signs raise `WrapLoftError` with `code` `winding` and this sentence (it opens with a single quote):

   ```
   '{feature}': loft sections '{name0}' and '{name1}' wind opposite ways. Every section needs the same start vertex and the same winding.
   ```

   `BRepCheck` does not catch a pinch: OCC review 5326283474 measured 17640.56 mm³ against 38913.16 mm³ on an opposite winding that still passed the checker.
   - **Solid.** For any loft that contains a wrapped section, including a mix whose other end is planar, `ThruSections(isSolid=True)` is not the success path. Construction, the one Kernel measured:
     1. Edges are the surface curves from items 5 and 6 (lines in the cylinder's `(θ, z)` chart, or the cone B-spline pcurves from item 6: `Geom2dAPI_Interpolate`, 33 samples, at the segment parameter `t`). On each built edge, `BRepLib.BuildCurves3d(edge, 1e-7)`.
     2. Lateral shell: `ThruSections(isSolid=False)`.
     3. Each end cap is `BRepBuilderAPI_MakeFace(surface, wire)` on that section's cylinder or cone. An end that is a planar sketch, or a wrapped wire that really is planar, is capped with `MakeFace(wire)` instead.
     4. `BRepBuilderAPI_Sewing(1e-6)`, then `MakeSolid`. The sewing tolerance is `1e-6`. On the house, `1e-9`, `1e-7`, `1e-6`, and `1e-4` gave the same solid; the pin is `1e-6`. A ruled loft (two sections) reuses the end edges, and the sew merges 0 pairs. A smooth loft (three sections) does not reuse the section edges (the free boundary lies within `1.4e-14`), and the sew merges 10 pairs.
     5. `BRepCheck_Analyzer`. Failure, a null solid, or a sew that is not one solid raises `WrapLoftError`. The shape is not exported.
   - Filled caps are refused. `BRepFill_Filling` on an open shell measured valid and 8001.4205 mm³ at 10 vertices, and **257.6 ms per blade at 34 vertices (7.21 s × 28)**. OCC's chord `MakeFilling` measured 2067.552 mm³ on a different hexagon and is the chord construction item 5 refuses. Construction C measured **7999.9035 mm³** against the analytic 8000, edges exact with no densification, **26 ms per blade at 34 vertices (0.73 s × 28)**. A later probe of the same path measured 11.9–15.1 ms per blade, still inside the budget. That is the cap method, because it stays on the station radius and because 0.73 s is inside T7's 5 s budget while 7.21 s is not. Ruled (two sections) and smooth (three or more) both use this sew. A loft with no wrapped section stays on today's `ThruSections(isSolid=True)` path.
   - Proved by `tests/test_wrap_sketch.py` (the five sentences, including each opening quote, `vertex_count`, `winding`, `profile_kind`, `guides=`) and `tests/test_datum_planes_occ.py` (the solid, the sew at `1e-6`).

9. **Occ: angled extrude.** Sketch square `(0,0)`, `(10 mm, 0)`, `(10 mm, 10 mm)`, `(0, 10 mm)` on `plane_through_axis(part.axis.Z, 30 * degree)`, depth 20 mm, `direction='-Y'`. One valid solid of volume `2000.000000000` mm³ within `1e-6` mm³. The normal is `(0.5, −0.8660254037844387, 0)`. The prism vector is `+20 mm · normal`. The dot with `-Y` is `0.866`, so there is no non-axial warning, and the far corner of the origin vertex sits at `+20 mm · normal`. The dot with `+X` is `0.49999999999999994`; that string warns and falls back, and the test does not use it. Proved by `tests/test_datum_planes_occ.py`.

10. **Occ: wrapped loft.** The fixture is non-planar as a vertex set. It is not the symmetric four-vertex rectangle `s ∈ [−5, 5]`, `z ∈ [0, 20]`, whose vertices are coplanar and which passes the uncapped path by accident. The section is the closed house polyline, in millimetres, `(−5, 0), (5, 0), (5, 15), (0, 20), (−5, 15)`, area `175` mm², first vertex `(−5, 0)`, then that order. The same start and the same world winding are wrapped at r = 40, 60, and 80 mm. Analytic volume is `175 · (80 − 40) = 7000` mm³. The solid is `BRepCheck`-valid, has 7 faces (five lateral and two caps), and its volume is `7000` mm³ within `1` mm³. That `±1` mm³ gate is for this smooth three-station loft only. Construction C measured `6999.9215` mm³ (`|err|` `0.0785`). `1` mm³ is above that residual and far below the uncapped miss (5 faces, invalid, `4672.91` mm³ against `7000`, and about `5341` against the `8000` rectangle). A ruled loft from r = 40 mm to r = 80 mm is valid at `6997.8845` mm³, pin `6997.8845` within `1e-3` mm³, which is outside `±1` because the ruled generators are radial chords. `tests/test_datum_planes_occ.py` pins `6997.8845` and does not use the `±1` gate. `BRepBuilderAPI_MakeFace(wire, True)` fails on each end wire. Every vertex lies on its station radius. Every edge midpoint lies within `1e-6` mm of its station radius. That gate needs `BRepLib.BuildCurves3d(edge, 1e-7)` in the OCC `_loft_wire` hunk. The midpoint miss is `1.925e-8` mm. The worst of 21 samples per edge is `2.329e-8` mm, on the roof helices, and the solid stays valid at `6999.9216` mm³. The longer call `BuildCurves3d(edge, 1e-7, GeomAbs_C1, 14, 50)` matches that curve; `2.329e-8` mm is the sample metric, not a worse tolerance. The pinned call is the two-argument form, tolerance `1e-7`. The default tolerance puts the roof helices `7.5e-6` mm off (`7.534e-6` mm at r = 60, `3.179e-6` mm at r = 80), and the `1e-6` mm gate fails. The constant-`z` edge from `s = −5` mm to `s = 5` mm has curve length `10` mm within `1e-6` mm.
    The mixed loft in this test replaces the inner station with the same house drawn as a planar sketch on the plane `x = 40` mm, and keeps the wrapped sections at r = 60 mm and r = 80 mm. The planar end's `MakeFace(wire)` is done, the wrapped end's cap is the cylinder face, `BRepCheck` passes, there are 7 faces, and the volume pin is `6985.8254` mm³ within `0.001` mm³ (measured `6985.8255025`).
    The cone house is the same polyline, `r_ref` = 40 / 60 / 80 mm, `α = +10°`, chart volume again `7000` mm³. Chart B-spline edges give a valid solid, 7 faces, volume `6999.9324` mm³, pin `6999.9324` within `1e-3` mm³, inside `7000 ± 1`. Straight `(u, v)` edges on that house give `7006.9012` mm³, which fails the pin.
    The fixture loft's construction is C; the T7 budget it has to keep is 28 blades under 5 s, which this path met at `0.73` s for 34-vertex blades (and at `0.33` s on the densified house) and which filled caps missed at `7.21` s. Proved by `tests/test_datum_planes_occ.py`.

11. **User-visible entry.** The command palette has a Features row, key `datum_plane`, title `Datum plane…`. Choosing it inserts `part.plane_through_axis(part.axis.Z, 30 * degree, name='Datum_1')`. The feature tree lists each angled datum plane with an eye, default off. Eye on draws the quad `origin ± size·ax_x ± size·ax_y`. Eye on for a wrapped section draws samples of the surface edge, including the midpoint on the cylinder. Proved by `tests/test_datum_plane_command.py` and `tests/test_datum_plane_glyph.py`.

12. **Nothing vanishes silently.** The SDF compiler does not emit a principal-axis prism for a placement-tagged plane and does not emit an XY loft for a wrapped section, including a loft that mixes planar and wrapped sections. It emits `1e9` for that feature, so the viewport draws nothing. Export STEP builds the solid. The shared label names the feature:
    - angled extrude, or a loft of angled planar sections: `the viewport can't draw features on an angled datum plane yet; Export STEP builds the solid`;
    - a wrapped loft, **including one section planar and the others wrapped**: `the viewport can't draw a loft of wrapped sections yet; Export STEP builds the solid`.
    T2 owns planar multi-section loft shading. This PR does not edit that branch. T2 must not project a wrapped section through `_sketch_plane_of`. Proved by `tests/test_datum_plane_viewport_notice.py`, which includes the mixed loft.

`PlaneConstructionError` and `WrapSketchError` subclass `ValueError` and carry `code`. The item 8 loft refusals raise `WrapLoftError` (`kenforma/geometry/wrap_sketch.py`), a Kernel subclass of `FeatureBuildError`. `profile_kind`, `vertex_count`, and `winding` are attributes of that subclass. `FeatureBuildError` (`step.py:357`) stays without a `code` attribute.

## Implementation plan

Phase 2 waits until OCC approves this text. Kernel's phase-1 GO is issuecomment-5847747059. OCC review 5326516893 is folded here. This commit does not start code. Seats are the table above.

Kernel (`kenforma/geometry/`, `kenforma/part/`):

- `kenforma/geometry/datum_plane.py` — frame math, the `0.9` band, the exact tangent basis, `PlaneConstructionError`.
- `kenforma/geometry/wrap_sketch.py` — `WrappedSection`, the chart for point and curve samples, `WrapSketchError`, `WrapLoftError(FeatureBuildError)` with `profile_kind`, `vertex_count`, and `winding`, cone apex conversion. No section-type parameter.
- `kenforma/geometry/hashing.py` — frame suffix only when `placement` is set, with the axis, origin, and offset snap in item 4. `_value` on a `WrappedSection` writes the placement fields and no points. No `GEOMETRY_HASH_VERSION` change.
- `kenforma/geometry/_propagation.py` — `_extrude_axial_span` returns `None` when `placement` is set.
- `kenforma/geometry/rounding_reach.py` — `feature_extent` uses `_world_box` when `placement` is set, and the axis sign follows the `_prism_sign` dot rule. `_xy_cap_host` returns `False`.
- `kenforma/part/__init__.py` — the three plane constructors, `wrap_section`, `sketch` accepting a tagged plane, `loft` accepting a wrapped section and enforcing `profile_kind`, `vertex_count`, and `winding` only when a section is wrapped, and the `guides=` refusal. `extrude`, `cut_extrude`, `revolve`, `cut_revolve`, `sweep`, and `cut_sweep` raise the item 8 sentence as `WrapLoftError`. `ReferencePlane.placement` defaults to `None`.

OCC (`kenforma/export/step.py` only):

- `_loft_wire`, wrapped branch: 2D lines on `Geom_CylindricalSurface`, or the cone chart B-spline pcurves from item 6. Each cone edge with `Δz ≠ 0` is `Geom2dAPI_Interpolate` of 33 samples whose parameter is the segment parameter `t`. That is not OCC's default parameterisation, and it is not `Geom2dAPI_PointsToBSpline` defaults. The `3.75e-8` mm gate is pcurve fidelity through the cone surface, on both the constant-`s` edge and the mixed edge. Seventeen samples clear that pcurve gate by only 5%, so the count is 33. The built 3D curve is not under that gate: the mixed edge is `7.01e-8` mm after `BuildCurves3d`. The constructor is `Geom2dAPI_Interpolate(points, parameters, False, 1e-9)`. `Load(parameters)` is not an overload. If tangents are passed, `Scale=False`. `BRepLib.BuildCurves3d(edge, 1e-7)` on each edge. Not a chord polygon. Not a straight `(u, v)` line on a cone. Not `MakeFace` of a non-planar polygon. This is the branch T3 rebases onto.
- `_loft`, when any section is wrapped: `ThruSections(isSolid=False)`, caps as in item 8, `BRepBuilderAPI_Sewing(1e-6)`, `MakeSolid`, `BRepCheck_Analyzer`. Failure raises `WrapLoftError`. A planar loft with no wrapped section is unchanged.
- Import `WrapLoftError` from `kenforma.geometry.wrap_sketch` inside the functions that raise it, as `part/__init__.py:3058` imports `FeatureBuildError`. No top-level import. The cycle a top-level import would make is `step` → `wrap_sketch` → `step` directly. Do not add `code` to `FeatureBuildError`.
- Angled-datum sweep: keep `Add(wire, False, True)` in `_sweep_along_spine` (`with_contact=False`, `with_correction=True`). The pinned case is item 4. The start-cap centroid is `(50, 0, 0)` within `1e-6` mm.
- Backstop: the same item 8 sentence, as `WrapLoftError`, if a wrapped section reaches extrude, revolve, sweep, or a cut.

UI:

- `kenforma/ui/primary_chrome.py` — `PALETTE_COMMANDS` row `datum_plane`.
- `kenforma/ui/datum_plane_emit.py` — the inserted line.
- `kenforma/ui/command_palette.py` — wire the row.
- `kenforma/ui/feature_tree.py` — an eye row per datum plane.
- `kenforma/ui/sketch_overlay.py` — the quad, the surface-edge samples, the notices.

GPU:

- `kenforma/ui/gl/compiler.py` — skip a placement-tagged plane and a wrapped section, including a mixed loft, and record the notice. Do not shade the nearest XY / XZ / YZ stand-in.

Tests: the files named above. Plain tier is `pytest tests -n 4 -m "not occ and not gpu and not display and not latex"`. Occ tier is `tests/test_datum_planes_occ.py`, and that is the only occ file. That file measures the `3.75e-8` mm gate as pcurve fidelity through the cone surface, `max_t |S(c2(t)) − chart(t)|`, on both the constant-`s` edge and the mixed edge. It also holds the `1e-6` mm chart midpoint, and the angled-datum sweep pin: `with_correction=True` gives `6168.5028` mm³ and `False` gives `5342.0801` mm³ for a Ø10 circle 30° off the spine, with the start-cap centroid at `(50, 0, 0)` within `1e-6` mm. The ruled cylinder house pins `6997.8845` mm³. `tests/test_wrap_sketch.py` stays on the plain tier and does not build an OCC edge. `tests/test_helper_call_arity.py` stays green. `TARGETED_SUBSET` is not edited. Re-run `tests/test_primary_chrome.py` because `PALETTE_COMMANDS` changes.

Dependencies: merge order is T2, then T5, then T3, then T1. T5's place is the on-cylinder edge-and-cap closure. T1 stays planar. T3 #2643 rebases onto T5. T7's 28-blade row under 5 s is the reason construction C is required: measured `0.73` s at 34 vertices, against `7.21` s for filled caps. `guides=` on a wrapped section waits for T4. T6 can pass a later path into `plane_normal_to_curve` once that path reports a point and a unit tangent. No example part (that is T1, and it stays planar). No matrix edit in this spec commit. Phase 2 updates **3D sketch** from `missing` to Partial (wrapped section wires, not a free 3D sketch) and the note on **Sketch on plane / planar face**. The planar-face row stays shipped.

The notice sentences are the two item 12 lines. The glyph, the surface-edge samples, and the notice ship in the implementation PR.

Phase 2 box proofs, when implementation lands: plain tier head against this base, head-only failure ids (target zero); `tests/test_helper_call_arity.py`; `-m occ` counts on `tests/test_datum_planes_occ.py` (new file, base count 0); `ruff` 0.15.8, exit 0. The implementation touches `kenforma/ui/` and `kenforma/ui/gl/`, so an offscreen box run is not the hardware proof. `Hardware quick run` stays pending until Lead runs the display tier on the laptop.
