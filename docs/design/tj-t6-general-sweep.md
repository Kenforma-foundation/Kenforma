# TJ-T6 general sweep

Acceptance spec for unit TJ-T6. #2649 is merged. `main` is `96c3e86f` (`96c3e86f7bbeae25c218c8ff3f8d6c52333ce2ce`), which also carries #2608, #2612, and #2636. This commit does not edit the circle block's `Add` flags. #2649 owns that line.

Owners: Kernel (`kenforma/part/`, `kenforma/geometry/`) and OCC (`kenforma/export/step.py`). Rule 4 and rule 8 add UI and GPU hunks, listed under those seats. Lead merges.

Line numbers below were rechecked after merging `main` `4571f0d8`. `_sweep` is `kenforma/export/step.py:5400`. `_sweep_along_spine` is `5505–5672`. #2685 moved the circle `Add` into module-level `_pipe_shell` (`step.py:7793`); the call is `step.py:7810`, `maker.Add(wire, False, True)`, after `SetMode(True)` at `7806`. T6 does not edit that call. `_open_wire` is `5674`. `_loft_wire` starts at `5844`. `Part.sweep` is `kenforma/part/__init__.py:3435–3589`. `cut_sweep` is `3591`. The unknown-kind warning is `step.py:1695`. `SweepNoVolume` is `step.py:388`.

This commit lands the pure contract in `kenforma/geometry/sweep_path.py`, adds `path_feature` to `_REFERENCE_KEYS`, and locks both with `tests/test_sweep_general.py`. The solid, the dialog, and the viewport walk are phase 2. Phase 2 `Part.sweep` and the MakePipeShell helper will call this module. Neither calls it at this head. They do not invent a second encoding.

## What already ships

`Part.sweep` is a circle section. Both the start sketch and the end sketch must pass `profile_has_circle` (`_circle_radius_si` on each end today). Without `spine=` the solid is `BRepPrimAPI_MakeCone` / `MakeCylinder` along +Z. With `spine=` the spine is one planar sketch: a line, an open line chain, a polyline, an arc, or lines plus arcs (`_open_wire`). The build is `BRepOffsetAPI_MakePipeShell` with `SetMode(True)` (Frenet) and `Add(wire, False, True)`. Contact stays off: it was translating an already-centred circle until the path start sat on the profile edge, one tube radius off the sketched path. Correction stays on: #2649 turned it on so a circle drawn in the arc's own plane is swept on the path instead of collapsing to a zero-volume solid. T6 does not edit that `Add` line. #2649 also refuses a non-positive volume on that block, with its own `FeatureBuildError` sentence. The general helper uses `SweepNoVolume` and does not rewrite the circle sentence.

`cut_sweep` is the same kind with `hollow=True` and the same circle requirement (`part/__init__.py:3591`). A sketch with no circle raises `ValueError` (`has no circle`).

A sketch spine is stored as `params['spine']` (the sketch name). That key is not in `geometry/hashing.py` `_REFERENCE_KEYS`. Adding `spine` would move every existing spine-sweep hash. This unit leaves `spine` as a plain string. A helix or polyline path uses a new key, `path_feature`, which is new in `_REFERENCE_KEYS`. Kernel ack on that key is pending. `GEOMETRY_HASH_VERSION` stays 1. No feature on this base stores `path_feature`, and no production writer stores it yet: only `extension_params` and the fake nodes in `tests/test_sweep_general.py`. No existing hash moves in this delta. `path` is not the key: `import_step` already stores a file path under that name. `SweepNoVolume` has no hash effect.

Feature hashes, whole-part `part_geometry_hash`. The two below are new pins on this PR, not moves of an existing pin:

| Fixture | Hash |
|---|---|
| 90° circle elbow, 0.25 in tube on a 1 in XY arc (`elbow()` in `tests/test_loft_guides_sweep_spine.py`). Imported here as `_ELBOW_PARAM_HASH`. | `sha256:bb02d38163abb54bf715ff652980d4b0041a2c50caa795a3c5b39eccb2ec7387` |
| Straight circle sweep `Stub`, 1 in → 0.5 in over 2 in, no spine. `STRAIGHT_SWEEP_HASH`, first pinned in `tests/test_sweep_general.py`. | `sha256:cb808e6f7c245330b524d9cf2611bc55225f49815d23f58fc7012e0135403398` |

`sha256:dffe02ed9d9883c94db91f7c3adfc7653efbc4e471e086dfba3f9f168a00c79a` is `_REDUCER_PARAM_HASH` in `tests/test_loft_guides_sweep_spine.py`. That is #2649's loft pin. It is not this PR's straight sweep.

Elbow keys, and any sketch-spine circle sweep including a line chain and a two-circle taper: `hollow`, `r_end`, `r_start`, `sketch_end`, `sketch_start`, `spine`, `z_offset`. Straight sweep keys: `hollow`, `length_si`, `r_end`, `r_start`, `sketch_end`, `sketch_start`, `z_offset`. No `orientation`, `twist_rad`, `twist_law`, `scale`, `binormal`, or `path_feature`.

Changing the elbow spine arc from 1 in to 1.5 in moves the part hash and leaves `Elbow.lateral` unchanged, because `spine` is not a reference. That stays. A helix pitch edit must move `<sweep>.lateral`, because `path_feature` is a reference.

The viewport draws a circle spine as a torus sector, oriented frustums, or a line+arc mix (`ui/gl/compiler.py:1170`). Anything else is left out of the shader. If `current_var` stays `NONE` and the part has an active solid, compile emits `sdf_box(p, vec3(0.05, 0.05, 0.05))` (`compiler.py:3274–3276`). An undrawn sweep-only part must not take that box.

There is no Sweep command. `PALETTE_COMMANDS` (`ui/primary_chrome.py`) has no `sweep` row. `PRIMARY_TOOLBAR` is at main's 12-slot `PRIMARY_TOOLBAR_LIMIT`. Sweep is not a toolbar verb. The Features menu (`mainwindow.py:10027`) is Hole, Fillet, Chamfer, Draft, Shell, then Paint, Name, Edit Feature, Rename, Move Up, Move Down. Extrude is a toolbar verb, not a Features row, on this base. Edit Feature rewrites sweep length only (`ui/sweep_dialog.py`).

## Probe record

pythonocc 7.9.3 (`OCC.VERSION` prints `7.9.0`, OCCT 7.9.3) and 8.0.1. Numbers matched on both wraps unless a line says otherwise. Units in the probe tables are mm and mm³.

`SetMode(True)` is Frenet. `SetMode(False)` is corrected Frenet. OCC's default trihedron, when `SetMode` is not called, is corrected Frenet and matches `SetMode(False)`. Every MakePipeShell branch calls `SetMode`. `SetMode(gp_Dir)` is a fixed binormal. `SetMode(gp_Ax2)` and `SetDiscreteMode` stay unused. `SetLaw` is homothetic scale, not twist. Do not `Add` and `SetLaw` the same wire. `Law_Linear.Set(0, start, 1, end)` is `(Pdeb, Valdeb, Pfin, Valfin)` on the arc-length fraction `u` in `[0, 1]`. On a 10 mm square along an 80 mm line, `Set(0, 1, 1, 2)` produced volume `18666.666…` = `area · L · 7/3`, end size doubled, angle change 0. The homothety centre is the spine point, so an off-centre profile moves.

Helix construction on both wraps: `Geom_CylindricalSurface`, a `Geom2d_TrimmedCurve` in `(θ, z)`, then `BRepLib.BuildCurve3d(edge, 1e-7, GeomAbs_C2, 14)`. Before `BuildCurve3d` the 3D curve is null and `SetMode` raises `Standard_NullObject`. The same call, with `Geom_ConicalSurface`, builds a conical helix. There is no wrapped `HelixGeom` / `HelixBRep`.

Constant-radius helix, R = 20, pitch = 15, 2 turns. Length `N · hypot(2π R, pitch)` = `253.11157256627342`. Start `(20, 0, 0)`. End `(20, 0, 30)`. Right-hand at a quarter turn `(0, +20, 3.75)`. Left-hand `(0, −20, 3.75)`. A 10 mm square centred in the normal plane, contact off, correction off: Frenet `25311.137`, corrected Frenet `25311.161`, binormal along +Z `25311.137`. `area · L` is `25311.157`. The pin is `25311.14` within `0.05` mm³, inside relative `1e-5` of `area · L`. WithCorrection does not move that perpendicular section on a Frenet or corrected-Frenet frame. On a binormal it does. OCC's trihedron tangent is the path tangent projected perpendicular to the binormal, so correction on tilts the normal-plane square by the helix angle and the volume is `25132.72` (`area · cos γ · L`) on both 7.9 and 8.0.1. The helix default is the binormal, so its correction is off and the normal-plane square stays `25311.14`. `Add(True, True)` is about 16–25% high, because contact slides the section until the spine lies on the wire. A square hides orientation: corrected Frenet rotates an asymmetric 10×4 rectangle by 88.22° over this helix; Frenet and binormal-along-axis rotate it 0.00°. The integrated torsion is about 85°.

A 10 mm square on the XZ plane at the start, binormal +Z, contact off, volume `25132.72` with correction either way, which is `area · cos γ · L` (`25132.7412`), not `area · L`. `γ` is the angle between the start tangent and the XZ normal +Y, so `cos γ = |T · Y|`. A user can draw on a principal plane today. An angled start plane waits on T5 #2642. The default helix frame is that binormal, so the derived correction is off and the XZ square stays tilted. The same square on a Frenet frame is corrected into the normal plane, because Frenet correction is on. Omitted correction is derived from the frame and is not a stored key. A caller can still pass `correction=False` into `pipe_shell_builder`, and that is the flag the builder receives. A profile meant to be perpendicular, drawn in the path's plane by mistake, collapses when its frame's correction is off: volume 0, and `BRepCheck` still says valid. OCC's P3 on #2649 is a circle drawn in the arc's own plane. That block's correction is on, and the solid is `5054.182` on the path. `SetLaw` defaults correction off. A coplanar 10 mm square on a 40 mm line, `Law_Linear` 1→1, is volume 0 with `(False, False)` and `4000` mm³ with `(False, True)`. The scale path passes the derived flag explicitly.

Conical helix, R0 = 20, R1 = 10, pitch = 15, N = 2. Semi-angle `atan((R1−R0)/H)`, `H = N · pitch`, 2D line from `(0, 0)` to `(2π N, hypot(H, R1−R0))` on `Geom_ConicalSurface`. The end is `(10, 0, 30)`. The length matches the taper integral within `2e-9`. That construction is exact. This landing does not sample a B-spline for the taper. The integral, Simpson with 64 steps, is `191.230337414`. The start tangent is `((R1−R0)/(2π N), ±R0, pitch/(2π))`. Left-hand flips only the Y component. `helix_start_tangent` is the constant-radius case and does not carry that radial term. An end radius equal to the radius is refused: `Geom_ConicalSurface` raises `Standard_ConstructionError`. The sentence is `Helix end radius must differ from the radius. Omit it for a cylinder.`

Twist is `SetMode(aux, CurvilinearEquivalence=False, BRepFill_NoContact)`. Positive is counter-clockwise about the path tangent. `u` is the spine arc-length fraction. Stations are 33 samples at `u = i/32`, interpolated with `GeomAPI_Interpolate` (C2 cubic). On a straight 100 mm spine the 60° airfoil landmark is 60.000000° at the end and 30° at `u = 0.5`. A law `θ = 60° · u²` matches the same way when the stations are equal arc length. `CurvilinearEquivalence=True` is not shipped: it follows the auxiliary curve's own arc length, and on the u² law it is off by up to 0.32° partway along. The earlier `PipeNotDone` claim for `CE=True` does not reproduce and is dropped. Helix R20/p15/N2, 10 mm square, 90° twist, auxiliary offset 3 mm in the helix frame: volume `25311.1674` against `area · L` `25311.1572` (relative `4e-7`), both checks true. Twist plus scale 1→2 on a straight path: volume `28000.0224` against `area · L · 7/3` = `28000` (relative `8e-7`).

`CE=True` with `BRepFill_NoContact` on a circle and a straight guide is the one version split: volume `7853.982` on 7.9 and `7131.351` on 8.0.1. Twist does not use that pair. A guide rail, which is T4's, is `(CE=True, ContactOnBorder)` and is not a T6 mode.

3D polyline `(0,0,0) → (40,0,15) → (40,30,40) → (10,30,70)`, 8 mm square centred in the start normal plane, corrected Frenet, contact off, `RightCorner`: volume `7948.65`, which is `area · Σ length` (`7948.651`). That section is perpendicular on a Frenet frame, so WithCorrection does not move it. `Transformed` measured `2172.28` and `BRepAlgoAPI_Check` was false. That number is a probe record, not a plain-test constant compared with itself. The old `7636.10` figure was contact on, and it is not the gate.

`BRepCheck_Analyzer` stays true on the transformed polyline and on a tight helix (R = 8, pitch = 6, 2 turns, 30 mm square). `BRepAlgoAPI_Check` is false on both. `IsDone` is true. The self-intersection gate is `BRepAlgoAPI_Check` after `MakeSolid`, on general sweeps only. It costs about 0.4–1.7 s. The circle block does not pay it. T7 #2645 edits `_fuse` / `_cut` only and does not depend on this check.

`MakeSolid()` returns false when the profile wire is not closed. An inner wire is a hole; sweeping the outer wire alone would drop it. That raises.

A profile whose face is farther than `1e-4` m from the path-start vertex raises. The distance is to the face, not the wire: a centred square is 0 from its face and 5 mm from its wire. There is no 45 mm threshold.

On planar sketch spines (two-arc S, and line+arc+line) Frenet and corrected Frenet gave the same end section. The Frenet flip that reverses a thin rectangle happens inside one inflected edge, such as a B-spline. That is a T3 follow-up, not a sketch-spine claim. The unpinned volumes `4200.93` / `4308.60` are withdrawn. Pin the frame coordinates when T3's curve is the path. Once T3 makes a B-spline a sketch spine, that flip would change the solid without a hash move unless the T3 path stores an orientation key. This landing does not add that key.

## Row closes when

1. **Orientation follows the path kind, never the section.** No spine, or a sketch `spine`, with no explicit `orientation=`, stores no `orientation` key and uses Frenet (`SetMode(True)`) for every section, including one that is not a circle. A circle section with no new arguments stays on today's call: straight is `MakeCone` / `MakeCylinder`; a sketch spine is the #2649 block (`SetMode(True)`, `Add(wire, False, True)`). The plan records that `True`. It does not derive it, and the helper does not build that line. A helix stores `orientation='binormal'` and `binormal` equal to the helix axis. This landing's axis is +Z, so the stored triple is `(0, 0, 1)`, and a later non-Z axis is what gets stored. A 3D polyline stores `orientation='corrected_frenet'`. An explicit `orientation=` is stored whenever it is passed. `binormal=` is required only when the caller passes `orientation='binormal'`. An omitted orientation on a helix resolves to binormal and stores the axis; it does not require `binormal=`, and it accepts one when given. Every resolved mode other than binormal refuses it with `binormal= is only valid when orientation is 'binormal'.` A binormal whose angle to a tangent is under 1° (`sin θ < sin 1°`) raises `ValueError` with `A binormal parallel to the path tangent is refused.` The samples are the 33 arc-length stations plus every edge endpoint. A sketch arc also refuses a binormal that lies in the arc's plane. That check is deliberately conservative: a short arc that never reaches the parallel tangent is still refused. Phase 2 calls this at `Part.sweep` time, through a `binormal_check_tangents` helper in `sweep_path` that this landing does not add yet. `extension_params` does not. `orientation='auxiliary'` is not a user mode; twist owns the auxiliary spine, and that spelling raises `orientation 'auxiliary' is not a sweep mode.`

   The asymmetric helix gate uses a 10×4 rectangle whose long axis starts radial. With the default binormal and correction off, both hands, the long axis is still radial within 0.5° at the end and the end-cap normal stays parallel to the tangent. An explicit `corrected_frenet` on that helix remains legal and rotates the long axis by 88.217°. The occ test asserts `BRepCheck_Analyzer.IsValid()`, a volume strictly above `1e-6` mm³, and outward face normals.

   Proved by `tests/test_sweep_general.py::test_orientation_defaults`, `test_helix_default_binormal_is_the_axis`, `test_binormal_rules`, `test_orientation_twist_matrix`, the occ test `test_helix_rectangle_orientation`, and phase 2 `tests/test_sweep_general_occ.py::test_asymmetric_helix_stays_radial`.

2. **Correction is `section_correction` of the stored frame when the caller omits it.** It is not a stored key. A caller passes `correction=False` through `pipe_shell_plan`, and `pipe_shell_builder(contact, correction)` forwards that pair to `Add` and to `SetLaw`. Neither builder argument has a default, so the helper cannot fill one in. On a Frenet frame the derived flag is `True`; `correction=False` is still the flag the builder receives. T6 passes `section_correction(stored_frame)`. T4's polygon guide-as-spine passes `guide_spine_correction()`, which is `False`. `extension_params` does not take `correction`. Identical stored params and hashes therefore still build the same solid. The circle block refuses `correction=`: its `Add` stays #2649's. Frenet and corrected Frenet are `True`. A binormal, the fixed-direction frame, is `False`. Twist does not change it: the auxiliary spine is the rotation, and the flag stays the base frame's. WithContact stays off on an `Add`. A scale uses `SetLaw(wire, law, law_contact, law_correction)` and does not also `Add` that wire. Both law flags are explicit booleans. OCC's `SetLaw` default is correction off, which is the wrong solid on a Frenet frame (volume 0 instead of `4000` mm³ on the coplanar 10 mm square). `profile_has_circle` is required and has no default. Phase 2 computes it with `profile_has_circle(sketch, path_kind)`, today's circle acceptance for that path kind. The helper takes one sketch. Both the start sketch and the end sketch must pass: phase 2 calls `profile_has_circle` on `sketch_start` and on `sketch_end`. Today `Part.sweep` runs `_circle_radius_si` on both, and `_sweep_along_spine` requires exactly one circle on each named end. Only `sk.circle` entities, the `_circles` collection, count. A line, a polyline, an ellipse, an arc, and a curve do not, and there is no geometric tolerance: equal ellipse axes and a full-turn arc stay non-circles. Straight (no spine) follows `Part.sweep`'s `circles[0]`: one or more circles, so a circle beside a polyline is still a cone (`legacy='cone'`, `extension_params` `{}`). A sketch spine follows `_sweep_along_spine`: exactly one circle. Zero, or two or more, is not the circle block. Helix and polyline are not that acceptance, so the flag is false. The circle SDF (`sdf_torus`, oriented `sdf_frustum`) is a perpendicular tube; its sketch-spine block records #2649's `True` and the helper does not build that line. On a Frenet frame, correction does not move a section that is already perpendicular, so the polyline fixture with `RightCorner` stays `7948.65`, which is `area · L`. The plain test pins that formula. The measured `Transformed` failure (`2172.28`, `BRepAlgoAPI_Check` false) is a probe record, so a fallback to `Transformed` cannot pass. A profile drawn in the path's plane but meant as that tube collapses when correction is off. The P3 circle in the arc's plane is `5054.182` once correction is on. That volume is #2649's occ test, not a constant compared with itself. After `MakeSolid`, and before `BRepAlgoAPI_Check`, a volume that is not strictly above `1e-6` mm³ (the same idea as `_CUT_VOLUME_EPS_MM3`) returns `'{name}': the sweep produced a solid with no volume.` A NaN volume is refused. The comparison is `not (volume > epsilon)`. Phase 2 raises `SweepNoVolume` with that sentence. `sweep_path` returns the sentence or `None` and does not import the exporter. A degenerate solid of `3.7e-13` mm³ is refused. The circle block's `Add` stays #2649's `False, True` on its own line, and its empty-solid sentence stays #2649's. No existing hash moves.

   The default helix is the binormal, so a normal-plane 10 mm square is `Add(profile, False, False)` and the volume is `25311.14` within `0.05` mm³. Correction on that frame tilts it to `25132.72`. The XZ square on that same binormal stays `area · cos γ · L` (`25132.75`). T4's polygon guide-as-spine is not a T6 frame. `guide_spine_correction()` returns `False`. On OCCT 7.9 and 8.0.1, correction moves those sections off the guide by 0.39–2.0 mm.

   Proved by `test_circle_beside_a_polyline_stays_a_straight_cone`, `test_polyline_volume_is_area_times_length`, `test_volume_at_or_under_the_epsilon_is_refused`, `test_a_tilted_section_on_the_default_helix_keeps_correction_off`, `test_helix_twist_plan`, `test_twist_and_scale_plan`, `test_general_sweeps_pass_add_flags_explicitly`, `test_correction_false_reaches_the_builder`, `test_circle_block_add_flags_stay_on_the_placement_fix`, `test_circle_sweep_hashes`, the occ tests `test_binormal_helix_keeps_a_normal_square_at_area_times_length`, `test_xz_square_with_twist_stays_tilted_on_the_binormal`, and `test_scale_law_passes_correction_explicitly`, and phase 2 `test_3d_polyline_path`.

3. **Stored keys, and `GEOMETRY_HASH_VERSION` stays 1.** Omitted keys are absent, not stored as a default.

   | Key | When stored | Encoding |
   |---|---|---|
   | `twist_rad` | a total angle was passed, and it is not zero | one finite float, radians, rounded with `hashing._num` (12 significant digits). `numbers.Real` is accepted, including a `Decimal` or a numpy float. A bool or a Quantity is a `TypeError`: `twist_rad is a float in radians, not a Quantity.` NaN and inf are `A twist angle must be finite.`, not `GeometryHashError`. Zero writes nothing and hashes as absent. |
   | `twist_law` | a callable was passed, and the samples are not all zero | 33 floats, radians, at arc-length fraction `u = i/32`, each through `_num`. The callable is never stored. Not together with `twist_rad`. An all-zero law writes nothing and hashes as absent. A NaN or inf sample, including `f(0)`, is `A twist angle must be finite.`, not `GeometryHashError`. |
   | `scale` | scale was passed, and it is not identically 1 | `(start, end)` for `Law_Linear.Set(0, start, 1, end)`, or 33 samples for `Law_Interpol`, same rounding. Every value is finite and `> 0`. `Scale must be greater than 0.`, `Scale must be finite.`, and `Scale must be a number greater than 0.` Unit scale writes nothing and hashes as absent. A two-circle taper does not store `scale` and does not call `SetLaw`. |
   | `binormal` | resolved orientation is binormal | 3 hash-rounded floats, normalised first with `math.hypot`. Squaring a component past about `1e154` overflows, so `(1e200, 1e200, 0)` used to store `(0, 0, 0)`; `hypot` keeps it the unit vector of `(1, 1, 0)`. The helix default stores the axis. A NaN or inf triple is `A binormal must be finite.`, not `GeometryHashError`, and it fails the parallel check. |
   | `orientation` | a helix, a polyline, or an explicit mode | `frenet`, `corrected_frenet`, or `binormal` |
   | `path_feature` | the path is a helix or polyline feature | the feature's name. The key is in `_REFERENCE_KEYS`. |
   | `spine` | the path is a sketch, as today | the sketch name. Not a reference key. |

   `Part.helix` stores `radius_si`, `pitch_si`, `turns`, `hand` (`right` or `left`), and `end_radius_si` only when the rounded radii differ. All of those lengths are metres. Radius, pitch, turns, and end radius are finite numbers greater than 0, and a bool is refused with `Helix radius, pitch, turns, and end radius must be numbers, not bools.` A value that is not a number names its type, so a `str` is `Helix radius, pitch, turns, and end radius must be numbers, not str.` `True` must not pass as 1. Radius, pitch, and end radius are also at least `1e-7` m (`HELIX_MIN_M`, the same value as `POINT_GAP_M`). That floor sits above OCC `Precision::Confusion` (`1e-7` mm, which is `1e-10` m), so a subnormal or a `1e-15` m radius is `Helix radius, pitch, and end radius must be at least 1e-7 m.` Turns is dimensionless and has no metre floor. The curve length `turns · hypot(2π R, pitch)` must be at least `1e-7` m. That is the constant-radius length on the start radius, including when an end radius is set; it is not `taper_length`. A shorter helix is `Helix length must be at least 1e-7 m.` `turns=1e-15` on radius `0.02` m and pitch `0.015` m is about `1.3e-16` m, which OCC 7.9 and 8.0.1 otherwise build as an edge. The comparison of an end radius is on the hash-rounded radii, with a relative `1e-9` band, not exact equality of those stored floats. Radii that round apart but differ by less than `1e-9` relative (`0.02` and `0.02 * (1 + 0.9e-9)`, either order) are refused with `Helix end radius must differ from the radius. Omit it for a cylinder.` `0.02 * (1 + 1.1e-9)` is accepted. `0.02` and `0.0200000000000001` both store as `0.02` and are refused. `Part.polyline_path` stores `points_si`, a tuple of `(x, y, z)` metres, at least two points, each coordinate through `round_hash_float` (`hashing._num`, 12 significant digits). A NaN or inf coordinate is refused with `'{name}': the path has a non-finite point.` Consecutive points closer than `1e-7` m are refused with `'{name}': the path repeats a point.` A leg within 1° of the reverse of the previous leg is refused with `'{name}': the path reverses on itself.` A path whose ends meet is closed, has no `.top` or `.bottom`, and is refused with `'{name}': a closed sweep path is refused.` A closed sketch spine is already refused by `_open_wire`: a closed line chain at `step.py:5754`, and a closed mix of lines and arcs at `step.py:5791`. The axis is not a parameter in this landing.

   A line-chain spine sweep and a two-circle spine taper keep the elbow key set. A pitch edit on the referenced helix moves `<sweep>.lateral`. Changing the elbow spine arc's radius moves the part hash and leaves `Elbow.lateral` unchanged, because `spine` is not a reference.

   Proved by `test_key_encodings`, `test_hash_version_stays_1_and_path_feature_is_the_reference`, `test_circle_sweep_hashes`, `test_path_feature_moves_lateral`, `test_a_sketch_spine_radius_change_does_not_move_the_face_hash`, `test_degenerate_paths_and_scales_are_refused`, `test_end_radius_relative_band_is_not_exact_equality`, `test_helix_lengths_have_a_floor_and_reject_bools`, `test_a_helix_shorter_than_the_point_gap_is_refused`, `test_a_non_number_helix_names_its_type`, `test_a_huge_binormal_normalises_without_overflow`, `test_non_finite_path_binormal_and_twist_are_sweep_errors`, `test_circle_beside_a_polyline_stays_a_straight_cone`, `test_twist_and_scale_plan`.

4. **Twist.** `CurvilinearEquivalence=False`, `BRepFill_NoContact`. Correction stays the base frame's: off for the default helix binormal, on for Frenet and corrected Frenet, including when a scale sends that pair to `SetLaw`. `u` is the spine arc-length fraction, including on a polyline whose legs differ. Positive is counter-clockwise about the tangent. `|f(0)| > 1e-9` raises `ValueError` with `A twist law must be 0 at the start of the path.` The auxiliary curve is `GeomAPI_Interpolate` through the 33 samples, at a fixed offset of 3 mm in the base frame from `sweep_path`. A linear total angle on a straight path may use an exact cylindrical helix auxiliary instead, and it has to hit the same angles. The 60° gate uses an asymmetric landmark profile, not a rectangle: `60° ± 0.05°` at the end and `30° ± 0.05°` at `u = 0.5`. The sign check is −60°. Helix plus twist and twist plus scale are both legal. A square's volume does not move when twist is added, because the flag did not flip. A one-edge path may carry twist. A multi-edge polyline or sketch spine refuses `twist_rad` / `twist_law` with `TWIST_MULTI_EDGE` rather than building an untwisted solid.

   Proved by `test_twist_samples_are_arc_length_and_start_at_zero`, `test_helix_twist_plan`, `test_twist_and_scale_plan`, `test_orientation_twist_matrix`, `test_non_finite_path_binormal_and_twist_are_sweep_errors`, and phase 2 `test_airfoil_twist_60`, `test_helix_twist`, `test_twist_and_scale`, `test_twist_law_samples`, `test_polyline_twist_is_refused`.

5. **Helix.** Start `(R0, 0, 0)`, axis +Z through the origin for this landing, right-hand toward +Y on the first quarter turn, left-hand toward −Y. Constant-radius start tangent `(0, ±R, pitch / 2π)`. Conical start tangent `((R1−R0)/(2π N), ±R0, pitch / 2π)`. The profile a user can draw sits on XZ; on the default binormal the volume gate is `area · cos γ · L` within relative `1e-5`, with `cos γ = |T · Y|`. A profile built in the normal plane, which this landing does not ask the user to draw, is `area · L`, pinned at `25311.14` within `0.05` mm³ with correction off. The conical helix is the `Geom_ConicalSurface` UV construction above, then `BuildCurve3d` at `(1e-7, C2, 14)`, and its length matches `taper_length` within relative `1e-8`. Validation failures use `Helix radius, pitch, turns, and end radius must be greater than 0.`, `Helix radius, pitch, turns, and end radius must be numbers, not bools.` (bools only; a `str` is `Helix radius, pitch, turns, and end radius must be numbers, not str.`), `Helix radius, pitch, and end radius must be at least 1e-7 m.`, `Helix length must be at least 1e-7 m.`, `hand must be 'right' or 'left'.`, and `Helix end radius must differ from the radius. Omit it for a cylinder.`

   Proved by `test_helix_length_and_hand`, `test_helix_lengths_have_a_floor_and_reject_bools`, `test_a_helix_shorter_than_the_point_gap_is_refused`, `test_a_non_number_helix_names_its_type`, `test_end_radius_relative_band_is_not_exact_equality`, `test_xz_volume_is_area_cos_gamma_l`, `test_conical_helix_length_matches_the_integral`, `test_conical_start_tangent_has_a_radial_component`, `test_buildcurve3d_pin`, the occ test `test_binormal_helix_keeps_a_normal_square_at_area_times_length`, and phase 2 `test_square_helix_volume`, `test_xz_profile_volume`, `test_conical_helix_end`.

6. **Errors.** Subclasses of `FeatureBuildError`. The sentences are exactly these, and the tests use `==`.

   | Class | When | Exception sentence | Status sentence |
   |---|---|---|---|
   | `SweepProfileNotClosed` | `MakeSolid()` is false, or the line/arc chain does not close | `'{name}': the sweep profile is not closed.` | `The sweep profile is not closed. Close the sketch, then sweep.` |
   | `SweepProfileFarFromPath` | `BRepExtrema_DistShapeShape` from the path-start vertex to the profile **face** is greater than `1e-4` m | `'{name}': the profile face is farther than 0.0001 m from the path start.` | `The profile is farther than 0.0001 m from the path start. Move it onto the path, then sweep.` |
   | `SweepSelfIntersection` | `BRepAlgoAPI_Check` is false after `MakeSolid`, general sweeps only. Self-interference and small-edge stay at the analyzer defaults, both on. | `'{name}': the sweep intersects itself.` | `The sweep intersects itself.` |
   | `SweepProfileHasHole` | the profile face has an inner wire | `'{name}': the sweep profile has a hole.` | `The sweep profile has a hole. Remove the inner profile, then sweep.` |
   | `SweepNoVolume` | after `MakeSolid`, and before `BRepAlgoAPI_Check`, the solid's volume is not strictly above `1e-6` mm³. That includes a volume at or under the epsilon and a NaN volume. A collapsed solid can fail both checks. The volume check comes first so the error is stable. | `'{name}': the sweep produced a solid with no volume.` | `The sweep produced a solid with no volume.` |

   The orientation post-check, general sweeps only, samples at most 4 points per section (`ORIENTATION_SAMPLE_CAP`). `orientation_postcheck_samples(tilt_axis_deg)` is that set: the tilt axis, the opposite direction, and the two ±90° points from the axis. It refuses only a collapsed section (`|n · T| < 1e-6`); a finite tilt is not refused. The plain pin is `test_orientation_postcheck_samples_the_right_angles`. Phase 2's solid check is `test_orientation_sample_cap`.

   The circle block does not grow the distance check or `BRepAlgoAPI_Check`. Its own empty-solid `FeatureBuildError` stays the sentence #2649 wrote. `SweepNoVolume` is the general helper's class. The pure module returns the sentence. Phase 2 raises the class. `cut_sweep` stays circular. A curve-only profile still fails `_require_profile` (`only curve`). `Part.sweep` of that sketch raises `ValueError` today at the circle check; phase 2 still refuses it through `_require_profile` and does not build a solid. `sk.polyline` ignoring `closed`, and extrude closing a polyline, stay as they are. Path rules in item 3 are `ValueError`s, not these classes.

   Proved by `test_error_sentences`, `test_volume_at_or_under_the_epsilon_is_refused`, `test_orientation_postcheck_samples_the_right_angles`, `test_degenerate_paths_and_scales_are_refused`, `test_cut_sweep_stays_circular`, `test_curve_profile_still_refused`, and phase 2 `test_profile_not_closed`, `test_profile_far_from_path`, `test_self_intersection`, `test_profile_with_hole_raises`, `test_orientation_sample_cap`.

7. **One MakePipeShell helper.** T6 owns it. T4 #2644 adopts it later. It lives on `FeatureEvaluator` immediately before `_open_wire` (`step.py:5674` on this stack), not at the `_open_wire` / `_loft_wire` seam (`5843` / `5844`). The helper takes the frame from the stored keys and passes `(wire, WithContact, WithCorrection)` with both flags explicit. `pipe_shell_plan` takes an optional `correction`. Omitted, `section_correction` chooses it from the stored frame. Passed, including `correction=False` on a Frenet frame, that value is the plan's flag. `pipe_shell_builder(contact, correction)` is the pair the helper hands to the builder. Neither argument has a default. WithContact on an `Add` is `False`. `profile_has_circle` is a required bool. The orientation post-check samples at most 4 points per section and includes the ±90° points from the tilt axis (`orientation_postcheck_samples`).

   | `frame` | Call |
   |---|---|
   | `frenet` | `SetMode(True)` |
   | `corrected_frenet` | `SetMode(False)` |
   | `binormal` | `SetMode(gp_Dir(axis or binormal))` |
   | `aux` | `SetMode(wire, CurvilinearEquivalence=False, BRepFill_NoContact)` |

   Optional `Law_*` and `SetTransitionMode(RightCorner)` for a polyline. `SetLaw` receives the `pipe_shell_builder` pair, `law_contact=False` and `law_correction` explicit, never omitted. T6's `law_correction` is `section_correction(base_frame)` unless the caller passed `correction=False`. `Build`, then `MakeSolid`. `Standard_Failure` becomes `FeatureBuildError`. Post-checks are the errors above, general sweeps only. The volume check is `no_volume_reason` and runs before `BRepAlgoAPI_Check`. The circle block is not moved into the helper in this landing, so #2649's `Add(wire, False, True)` line stays as that PR wrote it. `_open_wire(role='guide')` and `_require_path` do not change. New helix and polyline wires are new helpers next to the pipe helper, not edits of `_open_wire`.

   Proved by `test_general_sweeps_pass_add_flags_explicitly`, `test_correction_false_reaches_the_builder`, `test_orientation_postcheck_samples_the_right_angles`, `test_explicit_setmode_false_for_corrected_frenet`, `test_circle_block_add_flags_stay_on_the_placement_fix`.

8. **UI.** Palette and menu only, the same shape as Chamfer. Not a `PRIMARY_TOOLBAR` verb. `'sweep' not in primary_keys()` and `len(PRIMARY_TOOLBAR) == PRIMARY_TOOLBAR_LIMIT` (main's 12-slot limit). An Extrude / Sweep / Loft flyout is backlog, like the Fillet / Chamfer flyout.

   Features menu, solid-creating prefix: `Extrude`, `Sweep…`, separator, `Hole`, `Fillet`, `Chamfer`, `Draft`, `Shell`. Paint this face, Name this face, Edit Feature, Rename Feature, the separator, Move Up, and Move Down stay after Shell in today's order. `Sweep…` is immediately after `Extrude` because both create solids.

   `drawing_buckets.py`: one hide-tier row for the part context (`DRAWING_TIER == 'hide'`), palette key `sweep`, no toolbar key. Update the tier counts. Leave it out of the Drawing, sketch, and mate palette shortlists.

   In an assembly the status text is `Sweeps belong on a part. Open the part, then place one.`

   Palette title `Sweep…`, stem `Sweep`, description `Sweep a closed profile along a sketch path, a helix, or a 3D polyline.` Keywords are `helix`, `twist`, `spine`, `orientation`, `path`, `pipe`, `spring`, `coil`. Each of those strings is `==` against `sweep_path`.

   The form:

   - **Profile:** one closed profile sketch.
   - **Path:** one of Sketch path, Helix, or 3D polyline. Only that choice's fields are shown.
   - **Helix:** Radius, Pitch (rise per turn), Turns, Hand as Right-hand / Left-hand with Right the default. End radius optional and blank. The form states that the axis is +Z through the origin. Lengths are document units, with the unit suffix on each field.
   - **3D polyline:** an x, y, z table with at least two rows. Same units.
   - **Orientation:** `Auto` writes no `orientation=`. `Keep section upright` is `corrected_frenet`. `Follow curvature` is `frenet`. `Fixed direction` is `binormal` and shows the direction field only then. `auxiliary` is not a choice.
   - **Twist:** degrees, default 0, and 0 writes no `twist_rad`. `twist_law` is code-only and the form says so.
   - **Scale:** end scale, default 1, and 1 writes no `scale`. Disabled, with a tooltip, for a two-circle taper.

   A circle profile, a sketch path, and every field at its default write exactly today's `part.sweep(...)` call: no `orientation`, `twist_rad`, or `scale`. The whole-part hash equals the elbow pin.

   Writes go through `KenformaEditor.replace_spans` (#2638) as one undo step. `_run_now()` runs only when Auto is off.

   The three build errors, plus a hole, map to the status sentences in item 6 with `==`. Edit Feature on a general sweep reopens this form with Profile, Path, Orientation, Twist, and Scale filled from the stored params. A sweep that stores `twist_law` refuses with `This sweep uses a twist law written in code. Edit the script.`

   Proved by `test_sweep_not_on_primary_toolbar`, `test_ui_sentences`, and phase 2 `tests/test_ui_sweep_command.py` (menu order, hide-tier row, assembly refusal, default call text `==` the shipped call, one undo, the status sentences, Edit Feature).

9. **Viewport.** Share T2's `last_undrawn` list and the one GL label. T2 is #2640 at `1d292b93`. The list is cleared once, at the start of `compile`, in the same block as `self._last_shell_seed = None` (`compiler.py:2379`). Whichever of T2 and T6 lands first adds the list, the reset, and the label. The other appends. Do not create a second list or a second label. Do not put sweep drawing on T2. General sweep drawing is a later GPU unit.

   An undrawn general sweep appends `(name, kind, reason)` and the label text is `Sweep '<name>' built, but the 3D view can't draw it yet.` The unit code stays in this spec, not in the label. A part whose only solid is that sweep shows the notice on the empty field (`EMPTY_FIELD`, `1e9`), not the 100 mm / 0.05 m box. The compiler still spells `1e9` in its own literals. The GPU phase imports `EMPTY_FIELD` from `sweep_path` rather than adding another copy. This commit does not edit `compiler.py`. Circle spines that the compiler already draws do not append and do not show the label. `compile_part_field` copies `last_undrawn` onto the returned callable, the same way T2 specifies.

   Proved by `test_viewport_notice_and_empty_field` and phase 2 `tests/test_gl_sweep_notice.py::test_sweep_notice_label`, `test_undrawn_sweep_is_empty_field`, `test_shares_last_undrawn`.

10. **Named faces** stay `.top`, `.bottom`, `.lateral`, the three names `propagate_sweep` registers. This landing does not add per-side names.

   Proved by `test_sweep_faces_are_top_bottom_and_lateral`.

11. **`cut_sweep`** stays a circle bore. Phase 2 does not grow it.

12. **Splines** wait on T3 #2643. T3's curve is centripetal Catmull–Rom. A `GeomAPI_Interpolate` or control-polygon fit is a different curve, so the spline-path follow-up uses T3's law, not `PointsToBSpline`. The branch-404 note is withdrawn. Non-spline work does not wait on T3. An angled profile plane waits on T5 #2642.

### Orientation × twist

`base` is the frame the auxiliary samples are built in. `SetMode` is what the helper calls. The Add column is `section_correction` of that stored frame when `correction` is omitted, with contact off. `pipe_shell_plan(..., correction=False)` replaces that column, and `pipe_shell_builder` passes the pair through with no default. A binormal row is `False, False`. A Frenet row is `False, True`. Twist does not change the column. A scale row uses `SetLaw` with the same pair and does not also `Add`. `legacy` rows are not the helper. The circle-block row records #2649's flags. The helper does not build it. Every row that builds a solid then refuses a volume that is not strictly above `1e-6` mm³, including NaN.

| Path | Arguments | Stored | SetMode | Add | Transition |
|---|---|---|---|---|---|
| straight, circle, nothing else | legacy cone | no orientation key | none (`MakeCone`) | none | none |
| sketch spine, circle, nothing else | legacy circle block (#2649), recorded not derived | no orientation key | `SetMode(True)` | `False, True` | none |
| straight or sketch, non-circle, no explicit orientation, no twist | general | no orientation key (resolved Frenet) | `SetMode(True)` | `False, True` | none |
| helix, no explicit orientation, no twist | general | `binormal` + axis | `SetMode(gp_Dir(axis))` | `False, False` | none |
| polyline, no explicit orientation, no twist | general | `corrected_frenet` | `SetMode(False)` | `False, True` | `RightCorner` |
| any general path, explicit `orientation=` | general | that mode | the matching `SetMode` | the mode's correction, contact off | `RightCorner` only for a polyline |
| any general path, with twist | aux on the row's base frame | the row's orientation key, unchanged | `SetMode(aux, False, NoContact)` | the base frame's correction, or that pair on `SetLaw` when scale is set | unchanged |
| T4 polygon guide used as a spine | not a T6 path kind | T4's | T4's | `False, False` | T4's |

A sketch spine with a non-circle profile and no new arguments stores no orientation key. That is `extension_params('sketch', profile_has_circle=False) == {}`. Zero twist and unit scale stay out of that dict. Correction is not in it.

## Implementation plan

Phase 2 will call `sweep_path`. It does not re-encode keys, sentences, or flags. Nothing in production calls this module at this head.

### Kernel

- `kenforma/geometry/sweep_path.py` — landed in this commit.
- `kenforma/geometry/hashing.py` — `path_feature` is in `_REFERENCE_KEYS`. `spine` is not. Landed in this commit.
- `kenforma/part/__init__.py`. `Part.helix`, `Part.polyline_path`. `Part.sweep` accepts a closed non-circle profile and a path feature, plus `orientation`, `twist_rad`, `twist_law`, `scale`, and `binormal`, and stores `extension_params`. The circle call with none of those set writes the same params it writes today. Both `sketch_start` and `sketch_end` must pass `profile_has_circle`; the helper takes one sketch, so the call is once per end. The docstring drops "circular section" and names the path-kind default. `cut_sweep` is unchanged. `_require_path` is unchanged.
- NaN and inf tangents (the parallel-check samples) and NaN and inf plane normals are phase-2 inputs. This landing does not refuse them. They have no `GeometryHashError` path.
- `kenforma/part/active.py`. Add `helix` and `polyline_path` to `_NON_SOLID_KINDS` (`:51–58`).
- `kenforma/geometry/_propagation.py`. No-op propagators, same as `sketch`.
- `tests/test_sweep_general.py` — landed in this commit.

### OCC

- `kenforma/export/step.py`.
  - The four error classes next to `FeatureBuildError`, using the sentences in item 6.
  - Evaluate skips `helix` and `polyline_path` the way it skips `sketch`, with no "Unknown feature kind" warning.
  - Circle + planar sketch spine: the existing `Add` at `step.py:7810`, untouched.
  - `_make_pipe_shell` before `_open_wire`, as item 7. Helix and polyline wire helpers beside it.
  - Helix wire: cylinder or cone UV, then `BuildCurve3d` at `(1e-7, GeomAbs_C2, 14)`.
  - 3D polyline: `MakePolygon`, `SetTransitionMode(RightCorner)`.
  - Twist: `GeomAPI_Interpolate` on `twist_samples`, auxiliary spine. `pipe_shell_builder(contact=False, correction=section_correction(base))` then `Add`, or the same pair on `SetLaw` when scale is set. A caller may pass `correction=False`; that is the flag the builder receives. Then `no_volume_reason`, and `SweepNoVolume` when it returns a sentence, before `BRepAlgoAPI_Check`. The orientation post-check uses `orientation_postcheck_samples` (at most 4, including ±90° from the tilt axis).
  - `tests/test_sweep_general_occ.py` for the phase 2 names in items 1–6. Also `test_line_arc_loop_sweeps`, `test_ellipse_sweeps`, `test_scale_law_is_homothety` (`area · L · 7/3` within relative `1e-6`).

### UI (rule 4)

- `kenforma/ui/primary_chrome.py`, `mainwindow.py`, `sweep_dialog.py`, `feature_edit.py`, `drawing_buckets.py`.
- Import the sentences from `kenforma.geometry.sweep_path`. Do not spell them again.
- `tests/test_ui_sweep_command.py`.
- `kenforma/ui/feature_rename.py` `_REFERENCE_KEYWORDS` (`:288–291` on this stack: `up_to`, `openings`, `neutral`, `face`, `faces`, `feature`, `selector`, `spine`, `guides`). Phase 2 adds the sweep path keyword there. #2608 owns that list. This commit does not edit the file. Without the keyword, renaming a helix leaves the sweep's `path_feature` hashing as `ref:<old>@unresolved`. That edit is the UI seat's.

### GPU (rule 8)

- `kenforma/ui/gl/compiler.py`, `kenforma/ui/gl/viewport.py`, and `compile_part_field` copying `last_undrawn`.
- Append with `sweep_notice`. Empty field `EMPTY_FIELD` (`1e9`). No second mechanism.
- `tests/test_gl_sweep_notice.py`.

`tests/ci_targeted_subset.py` stays as it is. The new tests read code, not docs.

`examples/pipe_reducer.kenforma` and `examples/pipe_expansion_loop.kenforma` still build. `tests/test_loft_guides_sweep_spine.py::test_the_elbow_exports` stays at relative `5e-2` against the quarter-torus volume. `tests/test_gl_compiler_sweep_spine.py` still emits the same circle-spine shader.

Hardware quick run waits on the UI and GPU hunks. This commit does not touch them.

## Review map

Kernel review A (required 1–10 and the nits) and Kernel review C (B1, B2, S1–S8, N1–N11) are the items above, together with the earlier OCC and UI notes. OCC review 5326820740 (a) is `correction=False` through `pipe_shell_builder`, (b) is the O2 four-sample cap including the ±90° points, and (c) is `test_helix_rectangle_orientation`. Review C's N15 (a short polyline's own sentence) and N20 (`binormal_check_tangents`) stay phase 2. Correction is derived from the stored frame: off for a binormal, on for Frenet and corrected Frenet, unchanged by twist, and passed explicitly on `SetLaw`. The 45 mm offset is not a threshold. The circle path's `Add` is #2649's `maker.Add(wire, False, True)` at `step.py:7810`. T6 does not edit that line. The plan records that `True` and the helper does not build the line. A volume that is not strictly above `1e-6` mm³, including NaN, is `SweepNoVolume` in phase 2. The comparison is `not (volume > epsilon)`. No existing hash moves. `path_feature` is new in `_REFERENCE_KEYS` and `GEOMETRY_HASH_VERSION` stays 1. S16 refuses a helix whose curve length `turns · hypot(2π R, pitch)` is under `HELIX_MIN_M`. N19 states that both end sketches pass `profile_has_circle`. N20 normalises with `math.hypot`. N21 names the non-number type, and leaves NaN and inf tangents and plane normals as phase-2 inputs.
